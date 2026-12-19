/* Ryft iPhone app bridge (native/). Loaded first on every page bundled in the app, before the app's own code.

   The app's screens are built into the app (Apple guideline 4.2: not a website in a frame) and served from
   capacitor://localhost. Everything else comes from the Ryft server:
     - fetch('data.json'), fetch('api/...'), ... are sent to the server (RYFT.api) with the account's token
       (Authorization: Bearer). The token comes back from /api/login and /api/signup and lives in the Keychain.
     - navigator.vibrate becomes real iPhone haptics, navigator.setAppBadge the real icon badge.
     - RYFT.espnSignIn() opens ESPN's own sign-in inside the app and hands back the two ESPN cookies.
     - RYFT.push links the phone to Apple's push (the server sends alerts with apns.py).
     - RYFT.live keeps the newest app code from the server, so a fix that ships to the web app reaches the iPhone app
       without a new App Store build (index.html picks it on the next open; the built-in copy is the fallback).
   window.RYFT_SIM (tests only) stands in for the native side in a desktop browser. */
(function () {
  'use strict';
  if (window.RYFT) return;
  var C = window.Capacitor, X = window.capacitorExports, SIM = window.RYFT_SIM || null;
  var native = !!(C && C.isNativePlatform && C.isNativePlatform()) || !!SIM;
  if (!native) return;                                   /* opened in a normal browser: behave like the web app */
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var API = (SIM && SIM.api) || meta('ryft-api');
  var BUNDLE = meta('ryft-code');                        /* the app code built into this install */
  var reg = function (n) { return SIM ? SIM.plugins[n] : (X && X.registerPlugin ? X.registerPlugin(n) : null); };
  var RN = reg('RyftNative'), HAP = reg('Haptics'), PN = reg('PushNotifications'), APP = reg('App');
  var of = window.fetch.bind(window);

  /* ---------- small key-value store (IndexedDB): last data for instant open, newest app code ---------- */
  var dbP = null;
  function db() {
    if (!dbP) dbP = new Promise(function (ok, no) {
      try { var r = indexedDB.open('ryft', 1); r.onupgradeneeded = function () { r.result.createObjectStore('kv'); };
        r.onsuccess = function () { ok(r.result); }; r.onerror = function () { no(r.error); }; } catch (e) { no(e); }
    });
    return dbP;
  }
  function kv(mode, fn) {
    return db().then(function (d) { return new Promise(function (ok, no) {
      var t = d.transaction('kv', mode), s = t.objectStore('kv'), r = fn(s);
      t.oncomplete = function () { ok(r && r.result); }; t.onerror = function () { no(t.error); };
    }); });
  }
  var kvGet = function (k) { return kv('readonly', function (s) { return s.get(k); }); };
  var kvPut = function (k, v) { return kv('readwrite', function (s) { return s.put(v, k); }); };
  var kvDel = function (k) { return kv('readwrite', function (s) { return s.delete(k); }); };

  /* ---------- the account's token ---------- */
  var TOK = '';
  var ready = (RN ? RN.tokenGet().then(function (r) { TOK = (r && r.token) || ''; }) : Promise.resolve()).catch(function () {});
  function setTok(t) { TOK = t || ''; return (RN ? (t ? RN.tokenSet({ token: t }) : RN.tokenClear()) : Promise.resolve()).catch(function () {}); }

  /* ---------- requests: the server's paths go to the server, with the token ---------- */
  var SRV = /^\/(api\/|data\.json$|version\.json$|pool\.json$|gamelog\.json$)/;
  function route(u) {
    var x; try { x = new URL(u, location.href); } catch (e) { return null; }
    if (x.origin !== location.origin || !SRV.test(x.pathname)) return null;
    return { url: API + x.pathname + x.search, path: x.pathname };
  }
  function srv(url, init) {                              /* a request to the server, signed in */
    init = Object.assign({}, init || {});
    return ready.then(function () {
      var h = new Headers(init.headers || {});
      if (TOK) h.set('Authorization', 'Bearer ' + TOK);
      init.headers = h; init.credentials = 'omit'; init.mode = 'cors';
      return of(url, init);
    });
  }
  window.fetch = function (input, init) {
    var url = typeof input === 'string' ? input : (input && input.url) || String(input);
    var to = route(url);
    if (!to) return of(input, init);
    if (typeof input !== 'string' && input && input.method && !(init && init.method)) init = Object.assign({ method: input.method }, init || {});
    return srv(to.url, init).then(function (r) {
      var p = to.path;
      if ((p === '/api/login' || p === '/api/signup') && r.ok)        /* keep the token before the page moves on */
        return r.clone().json().then(function (j) { return setTok(j && j.token); }).then(function () { return r; }, function () { return r; });
      if ((p === '/api/logout' || p === '/api/account/delete') && r.ok) { kvDel('data').catch(function () {}); return setTok('').then(function () { return r; }); }
      if (p === '/data.json' && r.ok) r.clone().text().then(function (t) { kvPut('data', { txt: t, at: Date.now() }); }).catch(function () {});
      return r;
    });
  };

  /* ---------- haptics and the icon badge ---------- */
  navigator.vibrate = function (p) {
    if (!HAP) return false;
    var many = Array.isArray(p) && p.length > 1, ms = +(Array.isArray(p) ? p[0] : p) || 0;
    try { if (many) HAP.notification({ type: 'SUCCESS' }); else if (ms) HAP.impact({ style: ms >= 12 ? 'MEDIUM' : 'LIGHT' }); } catch (e) {}
    return true;
  };
  /* the selection tick of an iOS picker, for each page or bar the finger crosses (the Game log chart, app.js glcTick) */
  var tickOn = false;
  function tick() {
    if (!HAP) return;
    try { if (!tickOn) { tickOn = true; quiet(HAP.selectionStart()); } quiet(HAP.selectionChanged()); } catch (e) {}
  }
  /* every haptic the app asks for, by name (app.js hap()): 'sel' a picker's tick, 'tap' a light impact,
     'ok' / 'warn' / 'err' Apple's success, warning and error */
  var NOTE = { ok: 'SUCCESS', warn: 'WARNING', err: 'ERROR' };
  function quiet(p) { if (p && p.catch) p.catch(function () {}); }
  function hap(k) {
    if (!HAP) return;
    try {
      if (k === 'sel') tick();
      else if (NOTE[k]) quiet(HAP.notification({ type: NOTE[k] }));
      else quiet(HAP.impact({ style: 'LIGHT' }));
    } catch (e) {}
  }
  navigator.setAppBadge = function (n) { return RN ? RN.setBadge({ count: Math.max(0, n | 0) }).catch(function () {}) : Promise.resolve(); };
  navigator.clearAppBadge = function () { return navigator.setAppBadge(0); };

  /* ---------- alerts: Apple push ---------- */
  var info = RN ? RN.info().catch(function () { return {}; }) : Promise.resolve({});
  var linked = false, pendingOpen = null, onOpen = null;
  var push = {
    last: '',
    state: function () {
      if (!PN) return Promise.resolve('denied');
      return PN.checkPermissions().then(function (p) { push.last = p.receive; return p.receive === 'granted' ? 'granted' : p.receive === 'denied' ? 'denied' : 'prompt'; });
    },
    ask: function () {
      return PN.requestPermissions().then(function (p) { push.last = p.receive; if (p.receive !== 'granted') return false; push.link(); return true; });
    },
    link: function () {                                  /* asks Apple for this phone's token; 'registration' sends it */
      if (linked || !PN) return; linked = true;
      PN.register().catch(function () { linked = false; });
    }
  };
  if (PN) {
    PN.addListener('registration', function (t) {
      info.then(function (i) {
        fetch('api/subscribe', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ apns: t.value, env: i.apnsEnv || 'production' }) }).catch(function () {});
      });
    });
    PN.addListener('pushNotificationActionPerformed', function (a) {
      var url = (a && a.notification && a.notification.data && a.notification.data.url) || '';
      if (onOpen) onOpen(url); else pendingOpen = url;
    });
  }

  /* ---------- newest app code from the server (see index.html) ---------- */
  var live = {
    fetch: function (code) {
      if (!/^[0-9a-f]{6,40}$/.test(code)) return Promise.reject(new Error('bad code'));
      var get = function (p) { return srv(API + p, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error(p + ' ' + r.status); return r.text(); }); };
      return Promise.all([get('/'), get('/app.' + code + '.js'), get('/app.' + code + '.css')]).then(function (x) {
        if (x[0].indexOf('app.' + code + '.js') < 0) throw new Error('page and code differ');
        return kvPut('live', { code: code, base: BUNDLE, html: x[0], js: x[1], css: x[2], at: Date.now(), fails: 0 });
      });
    },
    get: function () { return kvGet('live').then(function (o) { return o && o.base === BUNDLE ? o : null; }); },
    put: function (o) { return kvPut('live', o); },
    drop: function () { return kvDel('live'); }
  };

  window.RYFT = {
    native: true, api: API, code: BUNDLE, push: push, live: live, tick: tick, hap: hap,
    srv: srv,
    dataGet: function () { return kvGet('data'); },
    signOut: function () { kvDel('data').catch(function () {}); return setTok(''); },
    /* Live Activity (Settings): iPhone's permission and what's on the Lock Screen now; end it; Ryft's iPhone Settings page */
    lact: {
      status: function () { return RN ? RN.liveStatus() : Promise.reject(new Error('no plugin')); },
      end: function () { return RN ? RN.liveEnd().catch(function () {}) : Promise.resolve(); },
      settings: function () { return RN ? RN.openSettings().catch(function () {}) : Promise.resolve(); }
    },
    setIcon: function (k) { return RN ? RN.setIcon({ name: k === 'ice' ? '' : k }).catch(function () {}) : Promise.resolve(); },
    espnSignIn: function () { return RN.espnSignIn(); },                  /* -> {s2, swid}; rejects if cancelled */
    authSession: function (url) { return RN.authSession({ url: url, scheme: 'ryft' }); },
    set onPushOpen(f) { onOpen = f; if (f && pendingOpen != null) { var u = pendingOpen; pendingOpen = null; setTimeout(function () { f(u); }, 400); } },
    get onPushOpen() { return onOpen; }
  };
  /* signed out, the sign-in page is the app's first screen: no Back (it would only come straight back here) */
  if (/^\/(login|join)/.test(location.pathname)) ready.then(function () {
    var go = function () { var b = document.getElementById('pn'); if (b && !TOK) b.remove(); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go); else go();
  });
  if (APP) APP.addListener('appUrlOpen', function () {});    /* ryft:// links just bring the app forward */
})();
