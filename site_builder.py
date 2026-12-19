#!/usr/bin/env python3
"""
SITE DATA + PAGE (READ-ONLY): turns the players and teams into the compact data the page reads, and drops that data
into the page files in web/ (page.html, app.css, app.js). build.py runs it; it never changes anything in ESPN.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import analyze as A
import dashboard as D
import logocolor as LC


def r3(x):
    return None if x is None else round(float(x), 3)


def slim(p, standings):
    """Keep only what the web page needs (short keys keep the page small)."""
    d = {"id": p["id"], "n": p["name"], "pos": p["pos"], "grp": p["group"], "tm": p.get("team", "?"),
         "slot": "FA" if p.get("slot") is None else A.slot_name(p["slot"]),
         "gp": int(p["gp"]), "tot": round(float(p.get("applied") or 0), 1), "ppg": r3(p["ppg"]), "exp": r3(p["exp_ppg"]), "proj": r3(p["proj_ppg"]),
         "out": r3(p["outlook"]), "rec": r3(p.get("recent_ppg")), "rgp": int(p.get("recent_gp") or 0), "g7": p.get("g7", 0),
         "own": r3(p.get("own")), "own_chg": r3(p.get("own_chg")), "pst": r3(p.get("start")), "inj": p["injury"], "fl": p["flags"], "st": p.get("status")}
    if p["group"] == "G":
        d.update({"svp": r3(p.get("svp")), "gaa": r3(p.get("gaa")), "w": int(p.get("wins", 0)), "ga": int(p.get("ga", 0)),
                  "sp": r3(D.start_prob(p, standings))})
    else:
        d.update({"g": int(p.get("g", 0)), "a": int(p.get("a", 0)), "sog": int(p.get("sog", 0)),
                  "hit": int(p.get("hit", 0)), "blk": int(p.get("blk", 0)), "ppp": int(p.get("ppp", 0)),
                  "shp": r3(p.get("sh_pct"))})
    if p["group"] == "F" and p.get("el"):
        d["el"] = p["el"]            # C / LW / RW spots he can fill
    if p.get("ps"):
        d["ps"] = p["ps"]            # the C / LW / RW spot he is in today
    if p.get("cr") is not None:
        d["cr"] = p["cr"]            # categories / roto leagues only: each category per game (cats.py)
        if p.get("cw") is not None:
            d["cw"] = r3(p["cw"])    # ...and this week's value of one game, on the advice's scale
    if p.get("ret"):
        d["ret"] = p["ret"]          # ESPN's expected return (injured players only)
    if p.get("inj_type"):
        d["ity"] = p["inj_type"]     # "Lower Body", "Shoulder"...
    return d


def build_site_data(cfg, data, league, standings, now_ms):
    ctx = D.build_context(cfg, data, league, standings, now_ms)
    sp = data["roster"].get("scoringPeriodId", 1)
    abbr, g7map = A.team_info(data["schedules"], sp, A.DAYS_AHEAD)
    meta = {t.get("id"): t for t in league.get("teams", [])}

    # one color per team, read from its logo; every matchup card in the app tints itself with it
    logos = {}
    for t in data["roster"].get("teams", []):
        lg = (meta.get(t.get("id"), {}).get("logo") or t.get("logo") or "")
        if isinstance(lg, str) and lg.startswith("https://"):
            logos[t.get("id")] = lg
    with ThreadPoolExecutor(max_workers=6) as ex:
        hues = dict(zip(logos, ex.map(LC.hue_for_logo, logos.values())))

    teams = []
    for t in data["roster"].get("teams", []):
        tid = t.get("id")
        players = D.roster_players(t, cfg["season"], abbr)
        for p in players:
            p["g7"] = g7map.get(p["team_id"], 0)
        m = meta.get(tid, {})
        w, l, ti, pf = D.record_of(m)
        tb = (t.get("tradeBlock") or m.get("tradeBlock") or {}).get("players") or {}
        block = [int(k) for k, v in tb.items() if v == "ON_THE_BLOCK"]      # NORMAL = not actually offered
        logo = m.get("logo") or t.get("logo") or ""
        logo = logo if isinstance(logo, str) and logo.startswith("https://") else ""   # ESPN's team picture; blank -> initials
        teams.append({"id": tid, "name": D.team_label(m) if m else f"Team {tid}", "logo": logo, "hue": hues.get(tid), "rec": f"{w}-{l}-{ti}",
                      "w": w, "pf": r3(pf), "me": tid == cfg["team"], "block": block,
                      "players": [slim(p, standings) for p in players]})

    return {
        "league": ctx["league_name"], "me": ctx["my_name"], "rec": ctx["my_rec"], "updated": ctx["updated"],
        "matchup": ctx["matchup"],
        **({"roto": ctx["roto"]} if ctx.get("roto") else {}),
        "goalies": [{"p": slim(g["p"], standings), "rows": g["rows"]} for g in ctx["goalies"]],
        "moves": [{"add": slim(m["add"], standings), "drop": slim(m["drop"], standings),
                   "gain": r3(m["gain"]), "wk": r3(m["week_gain"])} for m in ctx["moves"]],
        "alerts": [dict({"k": a[0], "t": a[1]}, **(a[2] if len(a) > 2 else {})) for a in ctx["alerts"]],
        "mine": [slim(p, standings) for p in ctx["mine"]],
        "fas": [slim(p, standings) for p in ctx["fas"]],
        "teams": teams,
        "lsch": league_schedule(league),
    }


def league_schedule(league):
    """Every head-to-head week of the season for the team page (form, streak, results versus you, next meeting):
    [week, home id, away id, home pts, away pts, result] with result 1 home won, 2 away won, 3 tie, 0 not played yet.
    Read from the league fetch the build already makes, so no new request."""
    res = {"HOME": 1, "AWAY": 2, "TIE": 3}
    out = []
    for m in league.get("schedule") or []:
        h, a = m.get("home"), m.get("away")
        if not isinstance(h, dict) or not isinstance(a, dict) or h.get("teamId") is None or a.get("teamId") is None:
            continue                                   # byes, roto and total-points leagues
        w = res.get(m.get("winner"), 0)
        out.append([m.get("matchupPeriodId"), h["teamId"], a["teamId"],
                    r3(h.get("totalPoints") or 0) if w else None, r3(a.get("totalPoints") or 0) if w else None, w])
    return out


WEB = Path(os.environ.get("FH_WEB_DIR") or Path(__file__).with_name("web"))


def _web():
    return tuple((WEB / f).read_text(encoding="utf-8") for f in ("page.html", "app.css", "app.js"))


def render_site(site_data):
    """One self-contained page (styles, script and data inline). Used by the test tools (replay, compare, smoke)."""
    page, css, js = _web()
    blob = json.dumps(site_data, separators=(",", ":"), ensure_ascii=True).replace("</", "<\\/")
    return page.replace("__CSS__", css).replace("__JS__", js).replace("__DATA__", blob)


# The published app is split in two so it opens instantly and updates itself:
#   - the app (index.html + app.<code>.js/.css): changes only when the code changes. The phone keeps it, so it opens
#     straight away. The file names carry a fingerprint of the code, so a new version is never mixed with an old one.
#   - the data (data.json): changes with every build.
#   - version.json says which code and which data are live. The open app checks it every 15 s and when it comes back to
#     the screen, and reloads itself (keeping your tab and scroll) when either changed. Just before that reload it puts the
#     data the new page needs in sessionStorage ('fh_pre'); the loader below uses it, so the reload needs no network.
LOADER = r"""<script>window.FH_CODE='__CODE__';(function(){
var el=document.getElementById('data'),K='fh_boot',st='data',err='',shown=0,vis=0,t0=Date.now();
/* Boot watchdog (2026-11-28: after Snapchat and back, the app sat on an empty shell with only the footer). The app sets
   window.FH_UP once it has drawn. If it hasn't, while you're looking at it: the app file failed, the app crashed while
   starting, or the data never came. Reload from the network (at most twice in 2 minutes, never while hidden, since iOS
   can freeze a page that reloads in the background); after that, say so plainly with a Try again button. */
window.addEventListener('error',function(e){if(window.FH_UP)return;var t=e&&e.target;
  if(t&&t.tagName==='SCRIPT'){if(/app\./.test(t.src||'')){st='file';err='app file';}return;}
  if(t&&t.tagName)return;                                   /* a picture that didn't load is not a broken app */
  if(!err&&e&&e.message)err=String(e.message).slice(0,120);},true);
function tries(){try{var o=JSON.parse(sessionStorage.getItem(K)||'null');if(o&&Date.now()-o.t<120000)return o.n;}catch(e){}return 0;}
function fail(){if(shown)return;shown=1;var w=document.querySelector('.wrap');if(!w)return;
  var net=st==='data'||st==='dfail'||st==='file';
  /* a small hero like the setup pages (2026-12-16): orange symbol tile, short title, one line, a capsule Try again;
     inline styles too, so it still looks right if the stylesheet is what failed */
  var ic=net?'<path d="M4 11.5a14.5 14.5 0 0 1 20 0M7.6 15.2a9.4 9.4 0 0 1 12.8 0M11.2 18.9a4.3 4.3 0 0 1 5.6 0" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/><circle cx="14" cy="22.4" r="1.8" fill="#fff"/>'
    :'<path d="M14 8v7.5M14 19.6v.1" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/>';
  w.insertAdjacentHTML('afterbegin','<div class="card" id="fhfail" style="margin:calc(env(safe-area-inset-top) + 24px) 0 12px"><div class="emh" style="display:flex;flex-direction:column;align-items:center;text-align:center;padding:22px 14px 18px">'
    +'<span class="emh-t wn" style="width:52px;height:52px;border-radius:15px;display:grid;place-items:center;margin-bottom:12px;background:linear-gradient(180deg,#ffb340,#ff9500)"><svg viewBox="0 0 28 28" width="28" height="28">'+ic+'</svg></span>'
    +'<b style="font-size:19px;font-weight:700;letter-spacing:-.02em">'+(net?'Can’t reach Ryft':'Ryft couldn’t start')+'</b>'
    +'<span style="font-size:15px;line-height:20px;opacity:.7;margin-top:4px;max-width:290px">'+(net?'Check your signal, then try again.':'Try again. If it keeps happening, send a screenshot of this.')+(err&&!net?'<br><span style="font-size:12px">'+err.replace(/[<&]/g,'')+'</span>':'')+'</span>'
    +'<button type="button" onclick="try{sessionStorage.removeItem(\''+K+'\')}catch(e){}location.reload()" style="margin-top:16px;min-height:48px;padding:0 28px;border-radius:999px;border:0;background:linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee);color:#fff;font:inherit;font-size:17px;font-weight:700;box-shadow:0 10px 24px -8px rgba(26,120,255,.5)">Try again</button></div></div>');
  window.scrollTo(0,0);}
function recover(){if(window.FH_UP||shown)return;var n=tries();
  if(n<2){try{sessionStorage.setItem(K,JSON.stringify({n:n+1,t:Date.now()}));sessionStorage.removeItem('fh_pre');}catch(e){}shown=1;location.reload();}
  else fail();}
var wd=setInterval(function(){
  if(window.FH_UP){clearInterval(wd);var f=document.getElementById('fhfail');if(f)f.remove();return;}
  if(document.hidden){vis=0;return;}
  var now=Date.now();if(!vis)vis=now;
  var on=now-Math.max(vis,t0);
  if(((st==='file'||st==='dfail')&&on>300)||(st==='run'&&on>5000)||(st==='data'&&on>15000)||(err&&st==='run'&&on>800))recover();
},250);
function boot(txt){el.textContent=txt;st='run';t0=Date.now();var s=document.createElement('script');s.src='app.__CODE__.js';
  s.onerror=function(){st='file';err='app file';};document.body.appendChild(s);}
var pre=null;try{pre=sessionStorage.getItem('fh_pre');sessionStorage.removeItem('fh_pre');}catch(e){}
if(pre){window.FH_RELOAD=1;boot(pre);return;}
/* Instant open (2026-12-15, "make screens open instantly"): the phone's last copy of the data (kept by the service
   worker) is drawn at once, unless the newest arrives within GRACE ms. When the newest differs, the app takes it over
   (window.FHFresh in app.js: at once for another team, else at the next quiet moment, keeping tab and scroll). A copy
   older than 2 days is not shown. With no copy at all, skeleton placeholders stand in (#fhsk, app.css) until it draws. */
var GRACE=400,booted=null,sk=0,have=0;
function skShow(){if(booted||sk||have||!document.body||document.getElementById('fhwt'))return;sk=1;document.body.insertAdjacentHTML('beforeend','<div id="fhsk" aria-hidden="true"><div class="sk-nav"><i class="sk sk-c"></i><i class="sk sk-c"></i></div><i class="sk sk-e"></i><i class="sk sk-t"></i><i class="sk sk-s"></i><div class="sk-card"><i class="sk sk-h"></i><i class="sk sk-l"></i><i class="sk sk-l s2"></i></div><div class="sk-card"><i class="sk sk-h"></i><i class="sk sk-r"></i><i class="sk sk-r"></i><i class="sk sk-r"></i></div><div class="sk-card"><i class="sk sk-h"></i><i class="sk sk-r"></i><i class="sk sk-r"></i></div><div class="sk-bar"></div></div>');}
function start(txt,cached){if(booted)return;booted=txt;var w0=document.getElementById('fhwt');if(w0)w0.remove();if(cached)window.FH_CACHED=1;boot(txt);}
function fresh(txt){if(!booted){start(txt);return;}if(txt===booted)return;window.FH_FRESH=txt;if(window.FHFresh)window.FHFresh(txt);}
setTimeout(skShow,120);
/* the iPhone app (native/ryft.js) keeps its last copy itself: there is no service worker there */
function cached(txt,at){if(!txt||booted||!(at>Date.now()-2*864e5))return;have=1;var w=GRACE-(Date.now()-t0);if(w>0)setTimeout(function(){start(txt,1);},w);else start(txt,1);}
if(window.RYFT&&RYFT.native)RYFT.dataGet().then(function(o){if(o)cached(o.txt,o.at);}).catch(function(){});
else try{if(window.caches&&caches.match)caches.match(new URL('data.json',location.href).href).then(function(r){
  if(!r||!r.ok)return null;var d=Date.parse(r.headers.get('date')||'');if(!(d>Date.now()-2*864e5))return null;return r.text();
}).then(function(txt){if(!txt||booted)return;have=1;var w=GRACE-(Date.now()-t0);if(w>0)setTimeout(function(){start(txt,1);},w);else start(txt,1);}).catch(function(){});}catch(e){}
/* the iPhone app while a new team's first plan is built (about a minute), the same moment as the server's wait page:
   Ryft's mark breathing and the real steps ticking off; or, if that first build failed, a plain why and Try again
   (2026-12-19: it used to be skeleton bars with no word of what was happening, forever if the build failed) */
var wtT=0;function wt(j){if(booted)return;var b=document.body;if(!b)return;var o=document.getElementById('fhwt'),k=document.getElementById('fhsk');if(k)k.style.display='none';
  if(!o){o=document.createElement('div');o.id='fhwt';o.setAttribute('style','position:fixed;inset:0;z-index:50;display:flex;flex-direction:column;justify-content:center;padding:0 28px calc(env(safe-area-inset-bottom) + 40px);text-align:center;background:var(--bg,#f2f2f7);color:var(--label,#000);font:17px/1.35 -apple-system,system-ui,sans-serif');b.appendChild(o);}
  var orb='<div style="width:92px;height:92px;margin:0 auto 26px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:radial-gradient(circle at 34% 28%,#6fc3ff,#1a8cff 46%,#2f5bff 100%);box-shadow:0 18px 40px -14px rgba(26,120,255,.75),inset 0 1px 0 rgba(255,255,255,.45);animation:fhwtB 2.4s ease-in-out infinite"><span style="display:block;width:50px;height:50px">__RRMARK__</span></div>';
  var btn='style="margin:22px auto 0;min-height:50px;padding:0 30px;border-radius:999px;border:0;background:linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee);color:#fff;font:inherit;font-weight:700;box-shadow:0 10px 24px -8px rgba(26,120,255,.5)"';
  if(j&&j.why){o.innerHTML=orb+'<b style="font-size:26px;letter-spacing:-.4px;line-height:1.15">We can’t read this team yet</b><p style="opacity:.65;margin:10px auto 0;max-width:320px">'+String(j.why).replace(/[<&]/g,'')+'</p>'
    +(j.retry?'<button type="button" id="fhwtGo" '+btn+'>Try again</button>':'<a href="connect/espn" '+btn.replace('margin:22px auto 0;','margin:22px auto 0;display:inline-flex;align-items:center;text-decoration:none;')+'>Connect ESPN again</a>');
    var g=document.getElementById('fhwtGo');if(g)g.onclick=function(){g.disabled=true;g.textContent='Starting…';fetch('data.json?again=1&t='+Date.now(),{cache:'no-store'}).catch(function(){}).then(function(){location.reload();});};return;}
  if(o.getAttribute('data-k')==='w')return;o.setAttribute('data-k','w');if(!wtT)wtT=Date.now();
  var S=['Reading your league','Scoring every player your way','Lining up the week’s schedule','Writing your first brief'],T=[0,14,28,44];
  o.innerHTML='<style>@keyframes fhwtB{50%{transform:scale(1.05)}}@keyframes fhwtS{to{transform:rotate(360deg)}}#fhwt li{display:flex;align-items:center;gap:14px;min-height:50px;padding:6px 18px;text-align:left;opacity:.45;transition:opacity .4s}#fhwt li.on,#fhwt li.ok{opacity:1}#fhwt li i{flex:none;width:22px;height:22px;border-radius:11px;border:1.5px solid rgba(128,128,128,.35);box-sizing:border-box}#fhwt li.on i{border-color:transparent;border-top-color:#1a8cff;border-right-color:#1a8cff;animation:fhwtS .9s linear infinite}#fhwt li.ok i{border:0;background:linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee)}#fhwt li i{position:relative}#fhwt li.ok i:after{content:"";position:absolute;left:8px;top:4.5px;width:5px;height:10px;border:solid #fff;border-width:0 2.2px 2.2px 0;transform:rotate(45deg)}@media (prefers-reduced-motion:reduce){#fhwt *{animation:none!important}}</style>'
    +orb+'<b style="font-size:28px;letter-spacing:-.4px;line-height:1.15">Building your plan</b><p style="opacity:.65;margin:10px auto 24px;max-width:320px">I’m going through your league for the first time. It takes about a minute, and I’ll open it the moment it’s ready.</p>'
    +'<ol style="list-style:none;margin:0;padding:6px 0;border-radius:22px;background:rgba(128,128,128,.1)">'+S.map(function(x){return '<li><i></i>'+x+'</li>';}).join('')+'</ol>';
  var L=o.querySelectorAll('li');(function draw(){if(!document.getElementById('fhwt'))return;var t=(Date.now()-wtT)/1000;for(var i=0;i<L.length;i++){var n=i+1<T.length?T[i+1]:1e9;L[i].className=t>=n?'ok':(t>=T[i]?'on':'');}setTimeout(draw,500);})();}
var tries3=0;(function go(){fetch('data.json?t='+Date.now(),{cache:'no-store'}).then(function(r){if(r.status===401){location.replace('login');throw new Error('sign in');}
  /* the iPhone app: no team yet -> Add your team; the team's first build still running -> keep the skeleton and ask again */
  if(window.RYFT&&RYFT.native){if(r.status===403){location.replace('connect/espn');throw new Error('sign in');}
    if(r.status===503){st='wait';wt();setTimeout(go,5000);throw new Error('sign in');}
    if(r.status===409){st='wait';return r.json().then(function(j){wt(j);throw new Error('sign in');});}}
  if(!r.ok)throw new Error(r.status);return r.text();}).then(fresh).catch(function(e){if(e&&e.message==='sign in')return;if(booted)return;if(++tries3<3)setTimeout(go,800*tries3);else st='dfail';});})();
})();</script>"""


import onboard as _OB  # noqa: E402
LOADER = LOADER.replace("__RRMARK__", _OB.RR_MARK.replace("'", '"').replace("<svg ", '<svg width="50" height="50" '))


def code_version():
    """A short fingerprint of the app code: changes whenever page.html, app.css or app.js changes."""
    import hashlib
    page, css, js = _web()
    return hashlib.sha1((page + "\0" + css + "\0" + js + "\0" + LOADER).encode("utf-8")).hexdigest()[:10]


def write_shell(out="site"):
    """index.html + app.<code>.js/.css (no data). Returns the code version."""
    page, css, js = _web()
    code = code_version()
    out = Path(out)
    out.mkdir(exist_ok=True)
    for old in list(out.glob("app.*.js")) + list(out.glob("app.*.css")):
        old.unlink()
    (out / f"app.{code}.css").write_text(css, encoding="utf-8")
    (out / f"app.{code}.js").write_text(js, encoding="utf-8")
    shell = (page.replace("<style>__CSS__</style>", f'<link rel="stylesheet" href="app.{code}.css">')
                 .replace("__DATA__", "")
                 .replace("<script>__JS__</script>", LOADER.replace("__CODE__", code)))
    for k in ("__CSS__", "__JS__", "__DATA__"):
        if k in shell:
            raise RuntimeError(f"page.html no longer has the expected {k} slot")
    (out / "index.html").write_text(shell, encoding="utf-8")
    return code


def write_version(out="site", data_v=None):
    """version.json: the live code and data versions. data_v=None keeps the data version already in the folder."""
    out = Path(out)
    vf = out / "version.json"
    if data_v is None:
        try:
            data_v = json.loads(vf.read_text(encoding="utf-8")).get("data")
        except Exception:
            data_v = None
    v = {"code": code_version(), "data": data_v}
    vf.write_text(json.dumps(v), encoding="utf-8")
    return v


def write_site(site_data, out="site"):
    """The published app: the shell, data.json and version.json."""
    write_shell(out)
    blob = json.dumps(site_data, separators=(",", ":"), ensure_ascii=True)
    (Path(out) / "data.json").write_text(blob, encoding="utf-8")
    return write_version(out, site_data.get("v"))


if __name__ == "__main__":
    # python site_builder.py shell [site]  ->  republish just the app code next to the live data (code-only update)
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "shell":
        d = sys.argv[2] if len(sys.argv) > 2 else "site"
        write_shell(d)
        print("version:", write_version(d))
