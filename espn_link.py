#!/usr/bin/env python3
"""
CONNECT YOUR OWN ESPN (2026-12-10): each account links its own ESPN login, so the app can read that person's leagues
and make changes in their own team (Do it in ESPN, Autopilot) with their login, never the operator's.

How a person connects (the page is /connect/espn, server.py):
  - ESPN has no sign-in for other apps, and its password login is behind a captcha. What ESPN's own site keeps after you
    sign in is two cookies, espn_s2 and SWID, and both can be read by a script on an espn.com page (checked live
    2026-12-10). So the page gives the person a "Connect to Ryft" bookmark: they open ESPN Fantasy (already
    signed in on their phone or computer), tap the bookmark, and ESPN's page sends them straight back to /connect/espn
    with the two values after the '#' (never sent to any server but ours, never in a server log).
  - The bookmark carries a connect token (connect_token) that names the account, because on an iPhone the home-screen
    app and Safari don't share sign-ins: the page in Safari knows who you are from the token alone.
  - The server checks the login with ESPN's fan API (which lists every fantasy team the login owns), saves it
    encrypted, and the page lists the person's hockey teams to pick from.

Storage: DATA_DIR/espn_links.json  {account: {"c": <Fernet token of {"s2","swid"}>, "at": seconds, "swid": "{..}"}}.
The key is CREDS_KEY (Railway Variables, a Fernet key) or, without it, DATA_DIR/creds.key made on first use (0600).
With the key in Railway a copy of the volume alone can't be used to sign in to anyone's ESPN. Adding CREDS_KEY after
creds.key was made keeps logins (and connect bookmarks) made with creds.key working: they still open with the old key,
and anything saved from then on uses CREDS_KEY.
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
    """Why a league's scoring isn't supported ("" when it is). Head-to-head points and head-to-head categories leagues
    work (categories since 2026-12-17: cats.py, checked against the open-source ESPN reader's shapes); roto and
    total-points leagues wait for their own check."""
    sc = str(scoring or "").upper()
    if "ROTO" in sc:
        return "roto league"
    if sc.startswith("TOTAL"):
        return "total-points league"
    return ""


def supported(t):
    return not unsupported_why((t or {}).get("scoring"))


# ------------------------------------------------------------ public leagues: no sign-in at all (iPhone app, 2026-12-16)
# A league its manager made public (ESPN: League Manager > Basic settings > "Make league viewable to public") can be read
# with no login. The person pastes the league's link (or its number) and picks which team is theirs. The app can read
# and advise; making changes in ESPN still needs Sign in with ESPN.
LEAGUE_URL = ("https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}/segments/0/leagues/{league}"
              "?view=mTeam&view=mSettings")
LEAGUE_ID_RE = re.compile(r"(?:leagueId=|/leagues?/)(\d{3,12})|^\s*(\d{3,12})\s*$")


def league_id_from(text):
    """The ESPN league number in a pasted link like https://fantasy.espn.com/hockey/league?leagueId=123456, or None."""
    m = LEAGUE_ID_RE.search(str(text or "").strip())
    return (m.group(1) or m.group(2)) if m else None


def public_league(text, season, get=None):
    """The teams of a public ESPN hockey league: [{platform, league, season, team, team_name, league_name, scoring,
    why, public}]. LinkError when the link isn't a league, the league is private, or ESPN doesn't answer."""
    league = league_id_from(text)
    if not league:
        raise LinkError("Paste your league’s link from ESPN. It has leagueId= in it.")
    if get is None:
        import requests
        get = requests.get
    try:
        r = get(LEAGUE_URL.format(season=int(season), league=league), timeout=20, headers={"Accept": "application/json"})
    except Exception:
        raise LinkError("ESPN didn’t answer. Try again in a minute.")
    if r.status_code in (401, 403):
        raise LinkError("That league is private. Use Sign in with ESPN instead, or ask your league manager to make "
                        "it viewable to the public.")
    if r.status_code == 404:
        raise LinkError("ESPN doesn’t have a hockey league with that number this season.")
    if r.status_code >= 400:
        raise LinkError("ESPN didn’t answer. Try again in a minute.")
    try:
        j = r.json()
    except ValueError:
        raise LinkError("ESPN sent something unexpected. Try again in a minute.")
    st = j.get("settings") or {}
    name = str(st.get("name") or f"League {league}")[:60]
    sc = ((st.get("scoringSettings") or {}).get("scoringType") or "")
    why = unsupported_why(sc)
    out = []
    for t in j.get("teams") or []:
        tid = t.get("id")
        if tid is None:
            continue
        nm = t.get("name") or " ".join(x for x in (t.get("location"), t.get("nickname")) if x) or f"Team {tid}"
        out.append({"platform": "espn", "league": str(league), "season": str(int(season)), "team": str(tid),
                    "team_name": str(nm).strip()[:60], "league_name": name, "scoring": str(sc), "why": why,
                    "public": True})
    if not out:
        raise LinkError("ESPN didn’t list any teams in that league.")
    out.sort(key=lambda x: x["team_name"].lower())
    return out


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

    def _old_key(self):
        """The volume's own creds.key when CREDS_KEY took over from it: logins saved before still open (2026-12-11)."""
        p = self.dir / "creds.key"
        if os.environ.get("CREDS_KEY", "").strip() and p.exists():
            k = p.read_bytes().strip()
            return k if k and k != self._key() else None
        return None

    def fernet(self):
        if self._f is None:
            from cryptography.fernet import Fernet, MultiFernet
            old = self._old_key()
            self._f = MultiFernet([Fernet(self._key()), Fernet(old)]) if old else Fernet(self._key())
        return self._f

    def _mac_key(self, key=None):
        return hashlib.sha256(b"fh-connect-token|" + (key or self._key())).digest()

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
            keys = [self._mac_key()] + ([self._mac_key(self._old_key())] if self._old_key() else [])
            if not any(hmac.compare_digest(sig, hmac.new(k, msg, hashlib.sha256).digest()[:18]) for k in keys):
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
# Looks like a current iOS onboarding flow (onboard.py; user 2026-12-10: the old settings-style list "looks antiquated"):
# a hero screen, then one step per screen with the tap path drawn as chips and one big button. Back and the left-edge
# swipe step back through the steps (window.pnBack). The step you're on survives a reload (sessionStorage), because
# making the bookmark sends you into Safari's menus and back.
CONNECT_PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="referrer" content="no-referrer"><meta name="color-scheme" content="light dark"><title>Connect ESPN</title>
<style>__OBCSS__
.prog{display:flex;gap:6px;width:150px;margin:0 auto 22px}.prog i{flex:1;height:4px;border-radius:2px;background:var(--fill);transition:background .3s}.prog i.on{background:var(--acc)}
.path{list-style:none;padding:4px 0;margin:0 0 8px;counter-reset:p;text-align:left}
.path li{display:flex;align-items:center;gap:14px;min-height:50px;padding:6px 18px;position:relative;counter-increment:p}
.path li+li:after{content:"";position:absolute;top:0;left:58px;right:0;height:.5px;background:var(--sep)}
.path li:before{content:counter(p);flex:none;width:26px;height:26px;border-radius:13px;background:var(--acc);color:#fff;font:600 14px/26px -apple-system,system-ui;text-align:center}
.path b{font-weight:600}.path span{color:var(--mut)}.path svg{width:19px;height:19px;color:var(--acc);vertical-align:-3px;margin-left:6px}
a.bm{display:inline-flex;align-items:center;gap:8px;margin:0 auto;padding:0 22px;border-radius:999px;background:var(--fill);color:var(--acc);font:600 17px/50px -apple-system,system-ui;cursor:grab;border:1.5px dashed var(--acc)}
.ctr{text-align:center}
.ob-body.mid{display:flex;flex-direction:column;justify-content:center;padding-bottom:6vh}
.ob-body.fw,.dock.fw{animation:obIn .38s cubic-bezier(.2,.8,.2,1)}.ob-body.bw,.dock.bw{animation:obBk .38s cubic-bezier(.2,.8,.2,1)}
@keyframes obIn{from{opacity:0;transform:translateX(36px)}to{opacity:1;transform:none}}
@keyframes obBk{from{opacity:0;transform:translateX(-36px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){.ob-body.fw,.dock.fw,.ob-body.bw,.dock.bw{animation:none}}
__NAVCSS__</style></head><body>__NAV__<main class="ob" id="app"><div class="ob-body"></div></main><script>
(function(){
__OBJS__
var A=document.getElementById('app'),Q=new URLSearchParams(location.search),T=Q.get('t')||'',S={},cur='',step=0;
var ios=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
var NAT=!!(window.RYFT&&RYFT.native);   /* the App Store iPhone app (native/): ESPN's own sign-in opens inside the app */
var LOCK='<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 10V7.5a5 5 0 0 1 10 0V10h.5A1.5 1.5 0 0 1 19 11.5v8a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19.5v-8A1.5 1.5 0 0 1 6.5 10zm2 0h6V7.5a3 3 0 0 0-6 0z"/></svg>';
var SHARE='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M8 7l4-4 4 4"/><path d="M8 10H6.5A1.5 1.5 0 0 0 5 11.5v8A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5v-8a1.5 1.5 0 0 0-1.5-1.5H16"/></svg>';
var BOOK='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 6.5C10 5 7 4.5 4 5v13.5c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5V5c-3-.5-6 0-8 1.5zM12 6.5V20"/></svg>';
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function api(path,body){return fetch(path,body?{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:JSON.stringify(Object.assign({t:T},body))}:{credentials:'same-origin',cache:'no-store'})
  .then(function(r){return r.json().catch(function(){return {error:'The server didn’t answer properly.'};}).then(function(j){j._s=r.status;return j;});})
  .catch(function(){return {error:'No connection. Try again.'};});}
/* one screen: what scrolls, and the buttons pinned at the bottom; dir 1 slides in from the right, -1 from the left */
function show(name,body,dock,dir){cur=name;A.innerHTML='<div class="ob-body'+(/^(pick|manual|pub|pubpick)$/.test(name)?'':' mid')+(dir>0?' fw':dir<0?' bw':'')+'">'+body+'</div>'
  +(dock?'<div class="dock'+(dir>0?' fw':dir<0?' bw':'')+'">'+dock+'<div class="msg" id="m" role="alert"></div></div>':'');window.scrollTo(0,0);}
function msg(t){var m=document.getElementById('m');if(m)m.textContent=t||'';}
function on(id,f){var e=document.getElementById(id);if(e)e.onclick=f;return e;}
function chip(t,ic){return '<b>'+t+'</b>'+(ic||'');}
function q(t){return '<span>'+t+'</span>';}
function path(a){return '<ol class="path card"><li>'+a.join('</li><li>')+'</li></ol>';}
function save(){try{sessionStorage.setItem('cx',JSON.stringify({c:cur,s:step,at:Date.now()}));}catch(e){}}
function signin(){show('signin',H('lock','Sign in first','Sign in to the app, then come back here to connect ESPN.'),
  '<a class="btn" href="/login?next='+encodeURIComponent('/connect/espn')+'">Sign In</a>');}
/* iPhone app: one tap opens ESPN's real sign-in page in a sheet; the app picks up the sign-in by itself (no bookmark) */
function natIntro(dir,err){
  show('intro',H('link','Add your ESPN team','Sign in to ESPN like you always do. Then pick your team.'),
    '<button class="btn" id="es">Sign in with ESPN</button><button class="lk" id="pub">Public league? Use its link</button>'
    +'<a class="lk" href="/connect/yahoo">Use Yahoo instead</a>'
    +'<p class="note">'+LOCK+'Ryft reads your ESPN league with your permission. Your password goes to ESPN, never to Ryft, and nothing changes in ESPN unless you say so.</p>',dir);
  on('es',function(){msg('');RYFT.espnSignIn().then(function(c){if(c&&c.s2&&c.swid)send(c.s2,c.swid);},
    function(e){if(!/cancel/i.test(e&&(e.code||e.message)||''))msg('ESPN sign-in didn’t finish. Try again.');});});
  on('pub',function(){pub(1);});
  if(err)msg(err);
}
/* A public league (its manager made it viewable to the public) reads with no sign-in at all: paste its link, pick your team */
function pub(dir,err){
  show('pub',H('list','Use a public league','Paste your league’s link from ESPN. It works when your league is viewable to the public.')
    +'<div class="card"><label><input id="lkv" placeholder="League link or number" autocapitalize="none" autocorrect="off" spellcheck="false" inputmode="url" enterkeyhint="go"></label></div>',
    '<button class="btn" id="pf">Find My League</button>',dir);
  var b=on('pf',function(){var v=document.getElementById('lkv').value;if(!v.trim()){msg('Paste the link first.');return;}
    b.disabled=true;msg('');
    api('/api/connect/espn/public',{link:v}).then(function(j){if(j._s===401)return signin();
      if(j.error){b.disabled=false;msg(j.error);return;}pubPick(v,j);});});
  if(err)msg(err);
}
function pubPick(link,j){
  var ts=j.teams||[],have={},sel='',first=true;(j.have||[]).forEach(function(t){have[t.league+'-'+t.team]=1;});
  function draw(){
    var h=H('list','Which team is yours?',esc(ts[0].league_name),'blue',true)+'<div class="card">';
    ts.forEach(function(t){var in_=have[t.league+'-'+t.team];
      h+='<button class="row'+(sel===t.team||in_?' on':'')+(t.why?' off':'')+'" data-k="'+esc(t.team)+'"'+(in_||t.why?' disabled':'')+'><span class="ck"></span><div class="m"><div class="t">'+esc(t.team_name)+'</div>'+(t.why?'<div class="s">'+esc(t.why)+', not supported yet</div>':'')+'</div>'+(in_?'<span class="tag">Added</span>':'')+'</button>';});
    h+='</div><p class="note">Ryft can read a public league but not change it. To make moves from Ryft, sign in with ESPN anytime.</p>';
    var sy=window.pageYOffset;
    show('pubpick',h,'<button class="btn" id="go"'+(sel?'':' disabled')+'>Add My Team</button>',first?1:0);
    if(!first)window.scrollTo(0,sy);first=false;
    [].forEach.call(A.querySelectorAll('[data-k]'),function(x){x.onclick=function(){sel=x.getAttribute('data-k');draw();};});
    var g=on('go',function(){g.disabled=true;
      api('/api/connect/espn/public/teams',{link:link,team:sel}).then(function(r){if(r.error){g.disabled=false;msg(r.error);return;}done(r.added||0,true);});});
  }
  draw();
}
function intro(dir,err){
  if(S.linked&&!NAT)return linked(dir);
  if(NAT)return S.linked&&!err?linked(dir):natIntro(dir,err);
  var app=navigator.standalone;
  show('intro',H('link','Connect ESPN','Let the app set your lineup and make moves in your ESPN team. It takes a minute, once.'),
    (app?'<a class="btn" href="'+esc(S.page)+'" target="_blank" rel="noopener">Continue in Safari</a>'
        :'<button class="btn" id="go">Get Started</button>')
    +(ios?'<button class="lk" id="sh">Use a computer instead</button>':'')
    +'<button class="lk" id="mn">Enter sign-in values instead</button>'
    +'<button class="lk" id="pub">Public league? Use its link</button>'
    +'<p class="note">'+LOCK+(app?'Setup uses Safari bookmarks, so it opens there. ':'')+'Your ESPN sign-in is encrypted. Nothing changes in ESPN unless you say so.</p>',dir);
  on('go',function(){go(0,1);});on('mn',function(){manual(1);});on('pub',function(){pub(1);});
  on('sh',function(){var d={title:'Connect ESPN',text:'Open this on your computer to connect ESPN:',url:S.page};
    if(navigator.share)navigator.share(d).catch(function(){});else if(navigator.clipboard)navigator.clipboard.writeText(S.page).then(function(){msg('Link copied.');});});
  if(err)msg(err);save();
}
function steps(){return ios?[
  {g:'copy',t:'Copy the connect code',s:'It’s a tiny bookmark that only reads your ESPN sign-in.',b:'<button class="btn" id="cp">Copy Code</button><button class="lk" id="nx">I already copied it</button>'},
  {g:'bookmark',t:'Save it as a bookmark',s:'In Safari:',x:path([chip('Share',SHARE),chip('Add Bookmark'),q('Name it <b>Connect</b>'),chip('Save')]),b:'<button class="btn" id="nx">Next</button>'},
  {g:'paste',t:'Paste the code into it',s:'Swap the bookmark’s address for the code.',x:path([chip('Bookmarks',BOOK),chip('Edit'),chip('Connect'),q('Paste over the address'),chip('Done')]),b:'<button class="btn" id="nx">Next</button>'},
  {g:'tap',t:'Tap it on ESPN',s:'Sign in to ESPN Fantasy, type <b>Connect</b> in the address bar and tap the bookmark. You’ll land right back here.',b:'<a class="btn" href="https://fantasy.espn.com/hockey/" target="_blank" rel="noopener">Open ESPN Fantasy</a>'}
]:[
  {g:'bookmark',t:'Drag this to your bookmarks bar',s:'No bookmarks bar? Press Ctrl+Shift+B, or Cmd+Shift+B on a Mac.',x:'<div class="ctr"><a class="bm" id="bm" href="#" draggable="true">'+BOOK+'Connect to Ryft</a></div>',b:'<button class="btn" id="nx">Next</button>'},
  {g:'tap',t:'Click it on ESPN',s:'Sign in to ESPN Fantasy, then click the bookmark. You’ll land right back here.',b:'<a class="btn" href="https://fantasy.espn.com/hockey/" target="_blank" rel="noopener">Open ESPN Fantasy</a>'}
];}
function go(i,dir){var L=steps();step=Math.max(0,Math.min(i,L.length-1));var st=L[step],pr='<div class="prog">';
  for(var k=0;k<L.length;k++)pr+='<i'+(k<=step?' class="on"':'')+'></i>';
  show('step',pr+'</div>'+H(st.g,st.t,st.s)+(st.x||''),st.b,dir);
  on('nx',function(){go(step+1,1);});
  var bm=document.getElementById('bm');if(bm){bm.href=S.bookmarklet;bm.onclick=function(e){e.preventDefault();msg('Drag the button to your bookmarks bar instead of clicking it here.');};}
  var cp=on('cp',function(){(navigator.clipboard?navigator.clipboard.writeText(S.bookmarklet):Promise.reject()).then(function(){
      cp.className='btn done';cp.textContent='Copied';setTimeout(function(){if(cur==='step'&&step===0)go(1,1);},700);},
    function(){msg('Couldn’t copy. Try again.');});});
  save();
}
function linked(dir){
  show('linked',H('check','ESPN is connected','Since '+esc(new Date(S.at*1000).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}))+'. If ESPN ever signs you out, connect again.','green'),
    '<button class="btn" id="pick">Pick Your Teams</button><button class="lk" id="again">Connect Again</button><button class="lk bad" id="fg">Disconnect ESPN</button>',dir);
  on('pick',function(){check(api('/api/connect/espn/teams'+(T?'?t='+encodeURIComponent(T):'')));});
  on('again',function(){if(NAT)natIntro(1);else go(0,1);});
  var fg=on('fg',function(){if(fg.dataset.c!=='1'){fg.dataset.c='1';fg.textContent='Tap again to disconnect';return;}
    api('/api/connect/espn/forget',{}).then(function(){S.linked=false;intro(-1);});});
  save();
}
function manual(dir){
  show('manual',H('list','Enter sign-in values','Copy <b>espn_s2</b> and <b>SWID</b> from your browser’s cookies on espn.com.')
    +'<div class="card"><label><input id="s2" placeholder="espn_s2" autocapitalize="none" spellcheck="false"></label>'
    +'<label><input id="sw" placeholder="SWID" autocapitalize="none" spellcheck="false"></label></div>',
    '<button class="btn" id="ps">Connect</button>',dir);
  on('ps',function(){send(document.getElementById('s2').value,document.getElementById('sw').value);});
}
window.pnBack=function(){if(cur==='step'){if(step>0)go(step-1,-1);else intro(-1);return true;}
  if(cur==='pubpick'){pub(-1);return true;}
  if(cur==='manual'||cur==='pub'||cur==='pick'&&S.linked&&!S.fromBm){intro(-1);return true;}return false;};
function send(s2,sw){S.fromBm=true;show('wait',H('link','Checking with ESPN…',''),'');check(api('/api/connect/espn',{s2:s2,swid:sw}));}
function check(p){p.then(function(j){
  if(j._s===401)return signin();
  if(j.error){intro(0,j.error);return;}
  S.linked=true;S.at=j.at||S.at;try{sessionStorage.removeItem('cx');}catch(e){}pick(j);});}
function pick(j){
  var ts=j.teams||[],have={};(j.have||[]).forEach(function(t){have[t.league+'-'+t.team]=1;});
  var cur_=ts.length?ts[0].season:'',now=ts.filter(function(t){return t.season===cur_;}),sel={},first=true;
  if(!now.length){show('none',H('warn','No hockey team found','ESPN doesn’t show a fantasy hockey team for this sign-in. If yours is under another ESPN account, sign in to that one'+(NAT?' instead.':' and tap the bookmark again.'),'orange'),
    '<a class="btn" href="/">Back to the App</a>',1);return;}
  now.forEach(function(t){if(!have[t.league+'-'+t.team]&&!t.why)sel[t.league+'-'+t.team]=1;});
  function draw(){
    var n=Object.keys(sel).length,h=H('list','Pick your teams','Switch between them anytime in Settings.','blue',true)+'<div class="card">';
    now.forEach(function(t){var k=t.league+'-'+t.team,in_=have[k];
      h+='<button class="row'+(sel[k]||in_?' on':'')+(t.why?' off':'')+'" data-k="'+esc(k)+'"'+(in_||t.why?' disabled':'')+'><span class="ck"></span><div class="m"><div class="t">'+esc(t.team_name)+'</div><div class="s">'+esc(t.league_name)+(t.why?' · '+esc(t.why)+', not supported yet':'')+'</div></div>'+(in_?'<span class="tag">Added</span>':'')+'</button>';});
    h+='</div>'+(now.some(function(t){return t.why;})?'<p class="note">Only head-to-head points leagues work for now, because every bit of advice is built on points.</p>':'');
    var sy=window.pageYOffset;
    show('pick',h,'<button class="btn" id="go"'+(n?'':' disabled')+'>'+(n?'Add '+n+' Team'+(n>1?'s':''):'Nothing New to Add')+'</button><a class="lk" href="/">Skip for Now</a>',first?1:0);
    if(!first)window.scrollTo(0,sy);first=false;
    [].forEach.call(A.querySelectorAll('[data-k]'),function(b){b.onclick=function(){var k=b.getAttribute('data-k');if(sel[k])delete sel[k];else sel[k]=1;draw();};});
    on('go',function(){var go_=this;go_.disabled=true;
      api('/api/connect/espn/teams',{teams:now.filter(function(t){return sel[t.league+'-'+t.team];})}).then(function(r){
        if(r.error){go_.disabled=false;msg(r.error);return;}done(r.added||0);});});
  }
  draw();
}
function done(n,pubOnly){show('done',H('check','You’re all set',(n?'Added '+n+' team'+(n>1?'s':'')+'. ':'')
  +(pubOnly?'Ryft reads your league and builds your plan. To make moves in ESPN from Ryft, sign in with ESPN anytime in Settings.'
    :'The app can now make changes in your ESPN team when you tap one, and Autopilot can set your lineup.')
  +(ios&&!navigator.standalone&&!NAT?' Open Ryft from your Home Screen to carry on.':''),'green'),'<a class="btn" href="/">Open the App</a>',1);}
var hs=new URLSearchParams(location.hash.replace(/^#/,''));
if(hs.get('s2')&&hs.get('swid')){var s2=hs.get('s2'),sw=hs.get('swid');history.replaceState(null,'',location.pathname+location.search);send(s2,sw);}
else{show('wait',H('link','Connect ESPN',''),'');
  api('/api/connect/espn'+(T?'?t='+encodeURIComponent(T):'')).then(function(j){if(j._s===401)return signin();
    if(j.error){show('err',H('warn','Connect ESPN',esc(j.error),'orange'),'<a class="btn" href="/">Back to the App</a>');return;}
    S=j;if(j.t)T=j.t;var sv=null;try{sv=JSON.parse(sessionStorage.getItem('cx')||'null');}catch(e){}
    if(sv&&sv.c==='step'&&Date.now()-sv.at<30*60e3)go(sv.s,0);else intro(0);});}
})();
</script></body></html>"""
import pagenav as _PN  # noqa: E402  (the Back bar: the Home Screen app has no browser bar)
import onboard as _OB  # noqa: E402  (the shared look of the setup pages)
CONNECT_PAGE = (CONNECT_PAGE.replace("__OBCSS__", _OB.CSS).replace("__OBJS__", _OB.js_kit())
                .replace("__NAVCSS__", _PN.CSS).replace("__NAV__", _PN.bar("/")))
