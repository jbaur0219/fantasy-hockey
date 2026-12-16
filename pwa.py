"""
Turns the site into an installable phone app (home-screen icon, opens full screen) and powers the push alerts.

  - write_files(): copies the icons and writes manifest.webmanifest + sw.js next to index.html
  - the install hint and the alert switch live in web/app.js (they use VAPID_PUBLIC below)
  - the service worker handles pushes and taps, and makes the app open instantly: the page comes from the phone and is
    refreshed in the background; the data is shown from the phone's last copy while the newest comes in (the loader in
    site_builder.py decides that, see "Instant open" there).

The public key below is safe to publish. The matching private key lives only in the PUSH_CONFIG secret.
"""
import json
import shutil
from pathlib import Path

VAPID_PUBLIC = "BIUUEZQFmDcAdIOkdRLbYzUa0dwE69zLw65PNAYcu_K_j1Hi70WwzW8yXtJG3MtBN0_qC1rZ408ec5U1ETWG0kU"

MANIFEST = {
    "name": "Ryft",
    "short_name": "Ryft",
    "description": "Daily streams, move plan and lineup help for my ESPN hockey team",
    "start_url": "./",
    "scope": "./",
    "display": "standalone",
    "orientation": "portrait",
    "background_color": "#0b1d3a",
    "theme_color": "#0b1d3a",
    "icons": [
        {"src": "icon-192-v5.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "icon-512-v5.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "icon-512-v5.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}

SW = r"""/* Ryft service worker: push alerts, an instant-opening app, and an offline copy.
   - app.<code>.js / .css and the icons never change under the same name, so they come straight from the phone.
   - the page itself (opening the app) comes straight from the phone too, and is refreshed in the background for next
     time (2026-12-15, "make screens open instantly"). It only names the app files, which change only with new code, and
     the open app reloads itself when new code is live (and fetches the new page first, see updPrep in app.js).
     A redirect (to sign in) or an error page is never kept as the page.
   - gamelog.json / pool.json carry their version in the address (?v=), so a copy with that version never changes:
     straight from the phone, older versions dropped.
   - the data is network first, so you always get the newest when online; the loader shows the phone's last copy
     first while it comes in. The saved copy is also used with no signal (or if the network takes more than 4 seconds).
   - version.json is never cached: the open app asks it every 15 s whether anything new is live. */
var CACHE = 'fh-v2';
function keyOf(u) { return u.split('?')[0].split('#')[0]; }
function save(key, resp) { if (resp && resp.ok) { var c = resp.clone(); caches.open(CACHE).then(function (k) { k.put(key, c); }); } return resp; }
function fromCache(key) { return caches.match(key).then(function (m) { return m || caches.match(self.registration.scope); }); }
self.addEventListener('fetch', function (e) {
  var r = e.request, u = new URL(r.url);
  if (r.method !== 'GET' || u.origin !== self.location.origin) return;
  if (/version\.json$/.test(u.pathname) || /\/api\//.test(u.pathname)) return;
  var key = keyOf(r.url);
  if (u.pathname === new URL(self.registration.scope).pathname) {
    var home = self.registration.scope;
    var fresh = fetch(r, { cache: 'no-store' }).then(function (resp) {
      if (resp && resp.ok && !resp.redirected && /text\/html/.test(resp.headers.get('content-type') || '')) {
        var c = resp.clone(), t = resp.clone();          /* only the app's own page (it names FH_CODE), never a notice page */
        t.text().then(function (h) { if (h.indexOf('FH_CODE') >= 0) caches.open(CACHE).then(function (k) { k.put(home, c); }); });
      }
      return resp;
    });
    if (r.mode !== 'navigate') { e.respondWith(fresh); return; }    /* the open app asking for the new page (updPrep) */
    e.waitUntil(fresh.catch(function () {}));
    e.respondWith(caches.match(home).then(function (m) {
      if (!m) return fresh;
      return m.clone().text().then(function (h) { return h.indexOf('FH_CODE') >= 0 ? m : fresh; });   /* an old sign-in page kept by mistake */
    }).catch(function () { return fresh; }));
    return;
  }
  if (/\/(gamelog|pool)\.json$/.test(u.pathname) && u.searchParams.get('v')) {
    e.respondWith(caches.match(r.url).then(function (m) {
      return m || fetch(r).then(function (resp) {
        if (resp && resp.ok) {
          var c = resp.clone();
          caches.open(CACHE).then(function (k) { k.keys().then(function (ks) { ks.forEach(function (q) {
            var qu = new URL(q.url); if (qu.pathname === u.pathname && q.url !== r.url) k.delete(q); }); }); k.put(r.url, c); });
        }
        return resp;
      });
    }));
    return;
  }
  if (/\/app\.[0-9a-f]+\.(js|css)$|\.png$/.test(u.pathname)) {
    e.respondWith(caches.match(key).then(function (m) {
      return m || fetch(r).then(function (resp) {
        if (resp && resp.ok && /\/app\./.test(u.pathname)) {          /* a new app version: drop the old one's files */
          var ext = u.pathname.split('.').pop();
          caches.open(CACHE).then(function (k) { k.keys().then(function (ks) { ks.forEach(function (q) {
            var qp = new URL(q.url).pathname; if (/\/app\.[0-9a-f]+\./.test(qp) && qp.split('.').pop() === ext && qp !== u.pathname) k.delete(q); }); }); });
        }
        return save(key, resp);
      });
    }));
    return;
  }
  e.respondWith(new Promise(function (resolve) {
    var done = false;
    var net = fetch(r, { cache: 'no-store' }).then(function (resp) { return save(key, resp); });
    var t = setTimeout(function () { fromCache(key).then(function (m) { if (m && !done) { done = true; resolve(m); } }); }, 4000);
    net.then(function (resp) { if (!done) { done = true; clearTimeout(t); resolve(resp); } })
       .catch(function () { clearTimeout(t); fromCache(key).then(function (m) { if (!done) { done = true; resolve(m || Response.error()); } }); });
  }));
});
self.addEventListener('install', function (e) { self.skipWaiting(); });
self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (ks) {
    return Promise.all(ks.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener('push', function (e) {
  var d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { body: e.data ? e.data.text() : '' }; }
  // the Home Screen icon count of today's to-do (build.py puts "badge" on the morning push and the pre-game reminder);
  // other pushes leave it alone. iPhone needs alerts allowed, which a push already means.
  if (typeof d.badge === 'number') {
    try { var b = d.badge > 0 ? self.navigator.setAppBadge && self.navigator.setAppBadge(d.badge) : self.navigator.clearAppBadge && self.navigator.clearAppBadge();
          if (b && b.catch) b.catch(function () {}); } catch (x) {}
  }
  e.waitUntil(self.registration.showNotification(d.title || 'Ryft', {
    body: d.body || '', icon: 'icon-192-v5.png', badge: 'icon-192-v5.png', tag: d.tag || 'fh-daily', data: { url: d.url || './' }
  }));
});
self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  var target = new URL((e.notification.data && e.notification.data.url) || './', self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (list) {
    for (var i = 0; i < list.length; i++) {
      if (list[i].url.indexOf(self.registration.scope) === 0 && 'focus' in list[i]) {
        var c = list[i], open = /[?&]open=(\w+)/.exec(target);
        if (open) { try { c.postMessage({ fh: 'open', what: open[1] }); } catch (x) {} }   // e.g. the matchup update opens your matchup
        return c.focus();
      }
    }
    return self.clients.openWindow(target);
  }));
});
"""

def write_files(site_dir="site"):
    out = Path(site_dir)
    out.mkdir(exist_ok=True)
    src = Path(__file__).parent / "pwa"
    # the icon-*-180 files are the other Home Screen icons you can pick in Settings > Appearance (ALT_ICONS in web/app.js)
    for name in ("apple-touch-icon-v5.png", "icon-192-v5.png", "icon-512-v5.png",
                 "icon-midnight-180.png", "icon-light-180.png", "icon-chrome-180.png", "icon-gold-180.png"):
        shutil.copyfile(src / name, out / name)
    (out / "manifest.webmanifest").write_text(json.dumps(MANIFEST, indent=2), encoding="utf-8")
    (out / "sw.js").write_text(SW, encoding="utf-8")
