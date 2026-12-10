#!/usr/bin/env python3
"""
CONNECT YOUR OWN ESPN (2026-12-10): each account links its own ESPN login, so the app can read that person's leagues
and make changes in their own team (Do it in ESPN, Autopilot) with their login, never the operator's.

How a person connects (the page is /connect/espn, server.py):
  - ESPN has no sign-in for other apps, and its password login is behind a captcha. What ESPN's own site keeps after you
    sign in is two cookies, espn_s2 and SWID, and both can be read by a script on an espn.com page (checked live
    2026-12-10). So the page gives the person a "Connect to Fantasy Hockey" bookmark: they open ESPN Fantasy (already
    signed in on their phone or computer), tap the bookmark, and ESPN's page sends them straight back to /connect/espn
    with the two values after the '#' (never sent to any server but ours, never in a server log).
  - The bookmark carries a connect token (connect_token) that names the account, because on an iPhone the home-screen
    app and Safari don't share sign-ins: the page in Safari knows who you are from the token alone.
  - The server checks the login with ESPN's fan API (which lists every fantasy team the login owns), saves it
    encrypted, and the page lists the person's hockey teams to pick from.

Storage: DATA_DIR/espn_links.json  {account: {"c": <Fernet token of {"s2","swid"}>, "at": seconds, "swid": "{..}"}}.
The key is CREDS_KEY (Railway Variables, a Fernet key) or, without it, DATA_DIR/creds.key made on first use (0600).
With the key in Railway a copy of the volume alone can't be used to sign in to anyone's ESPN.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote

HOCKEY = 4                                   # ESPN's gameId for fantasy hockey (fhl)
TOKEN_DAYS = 90                              # a connect bookmark works this long
FAN_URL = ("https://fan.api.espn.com/apis/v2/fans/{swid}?displayEvents=true&displayNow=true&displayRecs=false"
           "&recLimit=5&context=fantasy&source=espncom-fantasy-lm&lang=en&section=espn&region=us")
SWID_RE = re.compile(r"^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$")
S2_RE = re.compile(r"^[A-Za-z0-9%+/=_.-]{60,2000}$")


class LinkError(Exception):
    """Something the person can fix; the message is shown as is."""


def clean(s2, swid):
    """The two values as ESPN wants them back, or LinkError. Accepts SWID with or without braces, any case."""
    s2, swid = str(s2 or "").strip().strip('"'), str(swid or "").strip().strip('"')
    if swid and not swid.startswith("{"):
        swid = "{" + swid.strip("{}") + "}"
    swid = swid.upper()
    if not S2_RE.match(s2) or not SWID_RE.match(swid):
        raise LinkError("That doesn’t look like an ESPN sign-in. Open ESPN Fantasy, make sure you’re signed in, "
                        "and tap the bookmark again.")
    return s2, swid


def teams_from(fan):
    """Every fantasy hockey team in ESPN's fan record: [{platform, league, season, team, team_name, league_name}],
    newest season first."""
    out, seen = [], set()
    for p in (fan or {}).get("preferences") or []:
        ty = p.get("type") or {}
        if ty.get("code") != "fantasy" and ty.get("id") != 9:
            continue
        e = ((p.get("metaData") or {}).get("entry")) or {}
        parts = str(p.get("id") or "").split(":")             # "<team>:<league>:<gameId>:<season>"
        try:
            team, league, game, season = (int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])) \
                if len(parts) == 4 else (int(e.get("entryId")), int(((e.get("groups") or [{}])[0]).get("groupId")),
                                         int(e.get("gameId")), int(e.get("seasonId")))
        except (TypeError, ValueError, IndexError):
            continue
        if game != HOCKEY and str(e.get("abbrev") or "").upper() != "FHL":
            continue
        try:
            meta = json.loads(e.get("entryMetadata") or "{}") if isinstance(e.get("entryMetadata"), str) \
                else (e.get("entryMetadata") or {})
        except ValueError:
            meta = {}
        g = (e.get("groups") or [{}])[0] if isinstance(e.get("groups"), list) and e.get("groups") else {}
        key = (league, season, team)
        if key in seen:
            continue
        seen.add(key)
        out.append({"platform": "espn", "league": str(league), "season": str(season), "team": str(team),
                    "team_name": str(meta.get("teamName") or e.get("entryNickname") or f"Team {team}")[:60],
                    "league_name": str(g.get("groupName") or e.get("name") or f"League {league}")[:60],
                    "scoring": str(meta.get("scoringTypeName") or ""),
                    "why": unsupported_why(meta.get("scoringTypeName"))})
    out.sort(key=lambda t: (-int(t["season"]), t["league_name"].lower(), int(t["team"])))
    return out


def discover(s2, swid, get=None):
    """Ask ESPN which fantasy hockey teams this login owns. LinkError if ESPN turns the login down."""
    if get is None:
        import requests
        get = requests.get
    try:
        r = get(FAN_URL.format(swid=quote(swid, safe="")), cookies={"espn_s2": s2, "SWID": swid}, timeout=20,
                headers={"Accept": "application/json"})
    except Exception:
        raise LinkError("ESPN didn’t answer. Try again in a minute.")
    if r.status_code in (401, 403, 404):
        raise LinkError("ESPN didn’t accept that sign-in. Sign in to ESPN again, then tap the bookmark.")
    if r.status_code >= 400:
        raise LinkError("ESPN didn’t answer. Try again in a minute.")
    try:
        fan = r.json()
    except ValueError:
        raise LinkError("ESPN sent something unexpected. Try again in a minute.")
    if fan.get("anon") or not fan.get("id"):
        raise LinkError("ESPN says you’re not signed in. Sign in to ESPN, then tap the bookmark again.")
    return teams_from(fan)


def unsupported_why(scoring):
    """Why a league's scoring isn't supported ("" when it is). The app only advises head-to-head points leagues."""
    sc = str(scoring or "").upper()
    if "CATEG" in sc:
        return "categories league"
    if "ROTO" in sc:
        return "roto league"
    if sc.startswith("TOTAL"):
        return "total-points league"
    return ""


def supported(t):
    return not unsupported_why((t or {}).get("scoring"))


class Links:
    def __init__(self, data_dir, now=time.time):
        self.dir = Path(data_dir)
        self.now = now
        self.lock = threading.Lock()
        self._f = None

    # ------------------------------------------------------------ the key
    def _key(self):
        k = os.environ.get("CREDS_KEY", "").strip()
        if k:
            return k.encode()
        p = self.dir / "creds.key"
        with self.lock:
            if not p.exists():
                from cryptography.fernet import Fernet
                self.dir.mkdir(parents=True, exist_ok=True)
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(Fernet.generate_key())
            return p.read_bytes().strip()

    def fernet(self):
        if self._f is None:
            from cryptography.fernet import Fernet
            self._f = Fernet(self._key())
        return self._f

    def _mac_key(self):
        return hashlib.sha256(b"fh-connect-token|" + self._key()).digest()

    # ------------------------------------------------------------ connect tokens (name the account in the bookmark)
    def token(self, name):
        day = int(self.now() // 86400)
        msg = f"{name}.{day}"
        sig = hmac.new(self._mac_key(), msg.encode(), hashlib.sha256).digest()[:18]
        return base64.urlsafe_b64encode(f"{msg}.".encode() + sig).decode().rstrip("=")

    def token_name(self, tok):
        """The account a connect token names, or None (bad, or older than TOKEN_DAYS)."""
        try:
            tok = str(tok or "")
            if not tok or len(tok) > 200:
                return None
            raw = base64.urlsafe_b64decode(tok + "=" * (-len(tok) % 4))
            msg, sig = raw[:-19], raw[-18:]
            if raw[-19:-18] != b".":
                return None
            want = hmac.new(self._mac_key(), msg, hashlib.sha256).digest()[:18]
            if not hmac.compare_digest(sig, want):
                return None
            name, day = msg.decode().rsplit(".", 1)
            if self.now() // 86400 - int(day) > TOKEN_DAYS:
                return None
            return name
        except Exception:
            return None

    # ------------------------------------------------------------ storage
    def _read(self):
        try:
            return json.loads((self.dir / "espn_links.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write(self, obj):
        self.dir.mkdir(parents=True, exist_ok=True)
        p = self.dir / "espn_links.json"
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(obj, indent=1, sort_keys=True), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, p)

    def save(self, name, s2, swid):
        blob = self.fernet().encrypt(json.dumps({"s2": s2, "swid": swid}).encode()).decode()
        with self.lock:
            d = self._read()
            d[name] = {"c": blob, "at": int(self.now()), "swid": swid}
            self._write(d)

    def cookies_for(self, name):
        """{"espn_s2", "SWID"} for an account that connected ESPN, else None."""
        r = self._read().get(str(name or ""))
        if not r:
            return None
        try:
            v = json.loads(self.fernet().decrypt(r["c"].encode()))
            return {"espn_s2": v["s2"], "SWID": v["swid"]}
        except Exception:
            return None

    def info(self, name):
        r = self._read().get(str(name or ""))
        return {"linked": bool(r), "at": int(r.get("at") or 0)} if r else {"linked": False}

    def forget(self, name):
        with self.lock:
            d = self._read()
            if d.pop(str(name or ""), None) is None:
                return False
            self._write(d)
        return True


_DEFAULT = None


def cookies_for(name):
    """{"espn_s2", "SWID"} for an account that connected ESPN, else None (the store in DATA_DIR). Used by the build of
    a team outside the operator's league (server.team_login)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Links(os.environ.get("DATA_DIR") or Path(__file__).resolve().parent / "data")
    return _DEFAULT.cookies_for(name)


def bookmarklet(origin, token):
    """The bookmark's address: run on an ESPN page, it sends the two sign-in values back to /connect/espn."""
    dest = f"{origin}/connect/espn?t={token}"
    js = ("(function(){var c=document.cookie,g=function(n){var m=c.match(new RegExp('(?:^|; )'+n+'=([^;]*)'));"
          "return m?m[1]:''};if(!/(^|\\.)espn\\.com$/.test(location.hostname)){alert('Open fantasy.espn.com first, "
          "then tap this bookmark again.');return}var s=g('espn_s2'),w=g('SWID');if(!s||!w){alert('Sign in to ESPN "
          "first, then tap this bookmark again.');return}location.href=" + json.dumps(dest) + "+'#s2='+"
          "encodeURIComponent(s)+'&swid='+encodeURIComponent(w)})()")
    return "javascript:" + js


# ------------------------------------------------------------ the connect page (served by server.py at /connect/espn)
CONNECT_PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="referrer" content="no-referrer"><meta name="color-scheme" content="light dark"><title>Connect ESPN</title>
<style>
:root{--bg:#f2f2f7;--card:#fff;--tx:#000;--mut:#8e8e93;--sep:rgba(60,60,67,.29);--acc:#007aff;--bad:#ff3b30;--ok:#34c759}
@media (prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--tx:#fff;--mut:#8e8e93;--sep:rgba(84,84,88,.65);--acc:#0a84ff;--bad:#ff453a;--ok:#30d158}}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;background:var(--bg);color:var(--tx);font:17px/1.35 -apple-system,BlinkMacSystemFont,"SF Pro Text",system-ui,sans-serif;-webkit-text-size-adjust:100%}
main{max-width:430px;margin:0 auto;padding:calc(env(safe-area-inset-top) + 52px) 16px calc(env(safe-area-inset-bottom) + 32px)}
h1{font-size:34px;font-weight:700;letter-spacing:.37px;margin:0 4px 6px}
p.sub{color:var(--mut);font-size:15px;margin:0 4px 22px}
.hd{font-size:13px;color:var(--mut);text-transform:uppercase;letter-spacing:-.08px;margin:0 16px 7px}
.ft{font-size:13px;color:var(--mut);margin:7px 16px 0}
.grp{background:var(--card);border-radius:12px;overflow:hidden;margin-bottom:24px}
.row{display:flex;align-items:center;gap:12px;min-height:44px;padding:11px 16px;position:relative;width:100%;border:0;background:none;color:inherit;font:inherit;text-align:left}
.row+.row:before{content:"";position:absolute;top:0;left:16px;right:0;height:.5px;background:var(--sep)}
.n{flex:none;width:24px;height:24px;border-radius:12px;background:var(--acc);color:#fff;font:600 14px/24px -apple-system,system-ui;text-align:center}
.m{flex:1;min-width:0}.t{overflow-wrap:break-word}.s{font-size:15px;color:var(--mut);margin-top:2px;overflow-wrap:break-word}
.lnk{color:var(--acc);text-decoration:none}
button.big,a.big{display:block;width:100%;min-height:50px;border:0;border-radius:12px;background:var(--acc);color:#fff;font:600 17px/50px -apple-system,system-ui,sans-serif;text-align:center;text-decoration:none;transition:opacity .2s}
button.big:active,a.big:active,.row:active{opacity:.6}button.big[disabled]{opacity:.45}
a.bm{display:inline-block;padding:0 18px;border-radius:12px;background:var(--acc);color:#fff;font:600 17px/44px -apple-system,system-ui;text-decoration:none;cursor:grab}
.ck{flex:none;width:22px;height:22px;border-radius:11px;border:1.5px solid var(--mut);display:flex;align-items:center;justify-content:center}
.on .ck{background:var(--acc);border-color:var(--acc)}.on .ck:after{content:"";width:6px;height:11px;border:solid #fff;border-width:0 2px 2px 0;transform:translateY(-1px) rotate(45deg)}
.v{color:var(--mut);font-size:15px;flex:none}
.msg{min-height:20px;color:var(--bad);font-size:15px;margin:12px 4px 0;text-align:center}
.okc{width:56px;height:56px;border-radius:28px;background:var(--ok);margin:0 4px 16px;display:flex;align-items:center;justify-content:center}
.okc:after{content:"";width:14px;height:26px;border:solid #fff;border-width:0 4px 4px 0;transform:translateY(-3px) rotate(45deg)}
details{margin:0 0 24px}summary{color:var(--acc);list-style:none;margin:0 16px 10px;cursor:pointer}summary::-webkit-details-marker{display:none}
.grp input{flex:1;min-width:0;border:0;background:transparent;color:var(--tx);font:inherit;outline:none}
.hide{display:none}
__NAVCSS__</style></head><body>__NAV__<main id="app"><h1>Connect ESPN</h1><p class="sub">Loading…</p></main><script>
(function(){
var A=document.getElementById('app'),Q=new URLSearchParams(location.search),T=Q.get('t')||'',S={};
var ios=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function api(path,body){return fetch(path,body?{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:JSON.stringify(Object.assign({t:T},body))}:{credentials:'same-origin',cache:'no-store'})
  .then(function(r){return r.json().catch(function(){return {error:'The server didn’t answer properly.'};}).then(function(j){j._s=r.status;return j;});})
  .catch(function(){return {error:'No connection. Try again.'};});}
function page(h){A.innerHTML=h;window.scrollTo(0,0);}
function head(t,s){return '<h1>'+t+'</h1><p class="sub">'+s+'</p>';}
function step(n,t,s){return '<div class="row"><span class="n">'+n+'</span><div class="m"><div class="t">'+t+'</div>'+(s?'<div class="s">'+s+'</div>':'')+'</div></div>';}
function signin(){page(head('Connect ESPN','Sign in to the app first, then come back here.')+'<a class="big" href="/login?next='+encodeURIComponent('/connect/espn')+'">Sign In</a>');}
function setup(){
  var h=head('Connect ESPN','So the app can set your lineup and make moves in your own ESPN team, and find all your leagues. You do this once.');
  if(S.linked)h+='<div class="hd">Connected</div><div class="grp"><div class="row"><div class="m"><div class="t">Your ESPN is connected</div><div class="s">Since '+esc(new Date(S.at*1000).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}))+'. Do the steps again if ESPN signs you out.</div></div></div>'
    +'<button class="row" id="pick"><div class="m"><div class="t lnk">Pick your teams</div></div></button><button class="row" id="fg"><div class="m"><div class="t" style="color:var(--bad)">Disconnect ESPN</div></div></button></div>';
  if(ios){
    h+='<div class="hd">On this iPhone, in Safari</div><div class="grp">'
      +step(1,'<button class="lnk" id="cp" style="border:0;background:none;padding:0;font:inherit">Copy the connect code</button> <span class="v" id="cpm"></span>','It’s a tiny bookmark that only reads your ESPN sign-in.')
      +step(2,'Make the bookmark','In Safari, tap Share, then Add Bookmark, name it <b>Connect</b> and Save. Then tap the Bookmarks button, Edit, tap Connect, replace its address with the code you copied (tap the address, Select All, Paste), and tap Done.')
      +step(3,'<a class="lnk" href="https://fantasy.espn.com/hockey/" target="_blank" rel="noopener">Open ESPN Fantasy</a>','Sign in to ESPN if it asks.')
      +step(4,'Tap the address bar and type <b>Connect</b>','Tap the Connect bookmark in the list. You come straight back here with your teams.')
      +'</div>'
      +(navigator.standalone?'<p class="ft" style="margin:-14px 16px 24px">You’re in the Home Screen app: do these steps in Safari. <a class="lnk" href="'+esc(S.page)+'" target="_blank" rel="noopener">Open this page in Safari</a></p>':'')
      +'<div class="hd">Have a computer nearby? It’s quicker</div><div class="grp">'
      +'<button class="row" id="sh"><div class="m"><div class="t lnk">Send this page to your computer</div><div class="s">Open it there, drag one button to your bookmarks, click it on ESPN.</div></div></button></div>';
  }else{
    h+='<div class="hd">Three steps</div><div class="grp">'
      +step(1,'Drag this button to your bookmarks bar','<a class="bm" id="bm" href="#" draggable="true">Connect to Fantasy Hockey</a><br><span style="font-size:13px">No bookmarks bar? Press Ctrl+Shift+B (Windows) or Cmd+Shift+B (Mac).</span>')
      +step(2,'<a class="lnk" href="https://fantasy.espn.com/hockey/" target="_blank" rel="noopener">Open ESPN Fantasy</a>','Sign in to ESPN if it asks.')
      +step(3,'Click the bookmark on the ESPN page','You come straight back here with your teams.')+'</div>';
  }
  h+='<details><summary>Or paste the two values yourself</summary><div class="grp">'
    +'<label class="row"><input id="s2" placeholder="espn_s2" autocapitalize="none" spellcheck="false"></label>'
    +'<label class="row"><input id="sw" placeholder="SWID" autocapitalize="none" spellcheck="false"></label></div>'
    +'<button class="big" id="ps">Connect</button><p class="ft">From your browser’s cookies on espn.com.</p></details>'
    +'<p class="ft">The app keeps your ESPN sign-in encrypted and only uses it for your own teams. Nothing changes in ESPN unless you tap a change or turn on Autopilot.</p><div class="msg" id="m"></div>';
  page(h);
  var bm=document.getElementById('bm');if(bm){bm.href=S.bookmarklet;bm.onclick=function(e){e.preventDefault();msg('Drag the button to your bookmarks bar instead of clicking it here.');};}
  var cp=document.getElementById('cp');if(cp)cp.onclick=function(){var m=document.getElementById('cpm');
    (navigator.clipboard?navigator.clipboard.writeText(S.bookmarklet):Promise.reject()).then(function(){m.textContent='Copied';},function(){m.textContent='Couldn’t copy';});};
  var sh=document.getElementById('sh');if(sh)sh.onclick=function(){var d={title:'Connect ESPN',text:'Open this on your computer to connect ESPN:',url:S.page};
    if(navigator.share)navigator.share(d).catch(function(){});else if(navigator.clipboard)navigator.clipboard.writeText(S.page).then(function(){msg('Link copied.');});};
  var ps=document.getElementById('ps');if(ps)ps.onclick=function(){send(document.getElementById('s2').value,document.getElementById('sw').value);};
  var pk=document.getElementById('pick');if(pk)pk.onclick=function(){check(api('/api/connect/espn/teams'+(T?'?t='+encodeURIComponent(T):'')));};
  var fg=document.getElementById('fg');if(fg)fg.onclick=function(){if(fg.dataset.c!=='1'){fg.dataset.c='1';fg.querySelector('.t').textContent='Tap again to disconnect';return;}
    api('/api/connect/espn/forget',{}).then(function(){S.linked=false;setup();});};
}
function msg(t){var m=document.getElementById('m');if(m)m.textContent=t||'';}
function send(s2,sw){page(head('Connect ESPN','Checking with ESPN…'));check(api('/api/connect/espn',{s2:s2,swid:sw}));}
function check(p){p.then(function(j){
  if(j._s===401)return signin();
  if(j.error){setup();msg(j.error);return;}
  S.linked=true;S.at=j.at||S.at;pick(j);});}
function pick(j){
  var ts=j.teams||[],have={};(j.have||[]).forEach(function(t){have[t.league+'-'+t.team]=1;});
  var cur=ts.length?ts[0].season:'',now=ts.filter(function(t){return t.season===cur;}),sel={};
  if(!now.length){page(head('Connected','ESPN doesn’t show a fantasy hockey team for this sign-in. If your team is under another ESPN account, sign in to that one on ESPN and tap the bookmark again.')+'<a class="big" href="/">Back to the App</a>');return;}
  now.forEach(function(t){if(!have[t.league+'-'+t.team]&&!t.why)sel[t.league+'-'+t.team]=1;});
  function draw(){
    var n=Object.keys(sel).length,h=head('Your teams','Pick the teams you want in the app. You can switch between them in Settings.')+'<div class="grp">';
    now.forEach(function(t){var k=t.league+'-'+t.team,in_=have[k];
      h+='<button class="row'+(sel[k]||in_?' on':'')+'" data-k="'+esc(k)+'"'+(in_||t.why?' disabled':'')+(t.why?' style="opacity:.5"':'')+'><span class="ck"></span><div class="m"><div class="t">'+esc(t.team_name)+'</div><div class="s">'+esc(t.league_name)+(t.why?' &middot; '+esc(t.why)+', not supported yet':'')+'</div></div>'+(in_?'<span class="v">Added</span>':'')+'</button>';});
    h+='</div>'+(now.some(function(t){return t.why;})?'<p class="ft" style="margin:-14px 16px 24px">Only head-to-head points leagues work for now. Every bit of advice is built on points, so other kinds of leagues aren’t supported yet.</p>':'')+'<button class="big" id="go"'+(n?'':' disabled')+'>'+(n?'Add '+n+' team'+(n>1?'s':''):'Nothing new to add')+'</button>'
      +'<p class="ft" style="text-align:center;margin-top:16px"><a class="lnk" href="/">Skip for now</a></p><div class="msg" id="m"></div>';
    page(h);
    [].forEach.call(A.querySelectorAll('[data-k]'),function(b){b.onclick=function(){var k=b.getAttribute('data-k');if(sel[k])delete sel[k];else sel[k]=1;draw();};});
    document.getElementById('go').onclick=function(){var go=this;go.disabled=true;
      api('/api/connect/espn/teams',{teams:now.filter(function(t){return sel[t.league+'-'+t.team];})}).then(function(r){
        if(r.error){go.disabled=false;msg(r.error);return;}done(r.added||0);});};
  }
  draw();
}
function done(n){page('<div class="okc"></div>'+head('You’re connected',(n?'Added '+n+' team'+(n>1?'s':'')+'. ':'')+'The app can now make changes in your own ESPN team when you tap a change, and Autopilot can set your lineup.'
  +(ios&&!navigator.standalone?' Open Fantasy Hockey from your Home Screen to carry on.':''))+'<a class="big" href="/">Back to the App</a>');}
var hs=new URLSearchParams(location.hash.replace(/^#/,''));
if(hs.get('s2')&&hs.get('swid')){var s2=hs.get('s2'),sw=hs.get('swid');history.replaceState(null,'',location.pathname+location.search);send(s2,sw);}
else api('/api/connect/espn'+(T?'?t='+encodeURIComponent(T):'')).then(function(j){if(j._s===401)return signin();if(j.error){page(head('Connect ESPN',esc(j.error)));return;}S=j;if(j.t)T=j.t;setup();});
})();
</script></body></html>"""
import pagenav as _PN  # noqa: E402  (the Back bar: the Home Screen app has no browser bar)
CONNECT_PAGE = CONNECT_PAGE.replace("__NAVCSS__", _PN.CSS).replace("__NAV__", _PN.bar("/"))
