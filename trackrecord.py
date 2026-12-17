#!/usr/bin/env python3
"""
RYFT'S PUBLIC TRACK RECORD (/record): did Ryft's moves work, week by week, for every team on Ryft.

Jack approved the "Ryft winning plan" (2026-12-16 11:20 PM ET, "Love it! Let's do it"); item 4 is a public page that
proves the advice works, shareable as a Ryft-branded picture with a link for later marketing. He picked "C · Best pick
each week" from the mockups (/mnt/project-files/screens/track-record/): one hero number, then a calm weekly list with
one number a row and that week's best pick on the muted line; tap a week for its picks.

How it is scored (the same numbers the Today "Track record" card uses, never new ones)
  Ryft     every move Ryft put in front of a manager (made or skipped; never the small ones it left off the list),
           scored as the added player's points minus the dropped player's, from the move's day to the end of that week.
           That is the two-player number, so the page says "vs the player it replaced", never "points for your team"
           (product rule). For a move the manager made, record.py keeps that number as `pair`.
  Managers what the moves managers really made added to their teams (record.counted_score: only games in the lineup).
  A week     one number per team-week, averaged over the teams on Ryft; the hero is that average over finished weeks.

Privacy: each team's build writes only weeks, NHL player names and points (history/record.json in its own state folder).
No team, league or manager name is ever written, so merging every team's file can't show another league's private info.
Never fails the build or the server: any problem just leaves the page empty.
"""
import json
import time
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import paths

FILE = "record.json"
ET = ZoneInfo("America/New_York")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MAX_PICKS = 12                      # picks listed under a week (best first); the counts still cover all of them


def _r(x):
    return round(x + 0.0, 1)


def ryft_pts(r):
    """The two-player score of one move: what Ryft's pick did against the player it replaced."""
    if r.get("result") == "done":
        return r.get("pair") if r.get("pair") is not None else None
    return r.get("actual")


def _day(r):
    """A move's calendar date from its day label ("Sat Nov 21") and the year it was logged."""
    try:
        y = datetime.fromtimestamp(r["logged"] / 1000, tz=ET).year
        lab = (r.get("day") or "").split()
        m, d = MONTHS.index(lab[1]) + 1, int(lab[2])
        out = date(y, m, d)
        if out.month == 12 and datetime.fromtimestamp(r["logged"] / 1000, tz=ET).month == 1:
            out = date(y - 1, m, d)
        return out
    except Exception:
        return None


def _span(days):
    """'Nov 16–22' / 'Nov 30–Dec 6': Monday of the first move's week to Sunday of the last."""
    days = [d for d in days if d]
    if not days:
        return ""
    a = min(days) - timedelta(days=min(days).weekday())
    b = max(days) + timedelta(days=6 - max(days).weekday())
    return f"{MONTHS[a.month - 1]} {a.day}\u2013" + (f"{b.day}" if a.month == b.month else f"{MONTHS[b.month - 1]} {b.day}")


def team_weeks(rows, cur):
    """One team's weeks from record.STATE['rows'] (oldest first). Only moves Ryft showed, only scored ones count."""
    weeks = {}
    for r in rows:
        if r.get("result") == "hidden" or r.get("mp") is None:
            continue
        weeks.setdefault(r["mp"], []).append(r)
    out = []
    for mp in sorted(weeks):
        w = weeks[mp]
        picks = []
        for r in w:
            p = ryft_pts(r)
            if p is None:
                continue
            picks.append({"add": r["add"].get("n"), "drop": r["drop"].get("n"), "pts": _r(p),
                          "made": r.get("result") == "done"})
        if not picks:
            continue
        made = [r["actual"] for r in w if r.get("result") == "done" and r.get("actual") is not None]
        picks.sort(key=lambda p: -p["pts"])
        out.append({"week": mp, "span": _span([_day(r) for r in w]), "live": cur is not None and mp >= cur,
                    "picks": len(picks), "ahead": sum(1 for p in picks if p["pts"] > 0),
                    "ryft": _r(sum(p["pts"] for p in picks)), "did": _r(sum(made)), "made": len(made),
                    "moves": picks[:MAX_PICKS]})
    return out


def write(rows, cur, now_ms=None):
    """This team's history/record.json (players and points only). Returns the weeks written."""
    wk = team_weeks(rows or [], cur)
    p = paths.state("history") / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"updated": now_ms or int(time.time() * 1000), "cur": cur, "weeks": wk},
                            separators=(",", ":")), encoding="utf-8")
    return wk


def merge(teams):
    """Every team's weeks ([[week, ...], ...]) into the public page's numbers. A week's number is the average over the
    teams that had scored picks that week; the hero is the average over every finished team-week."""
    by = {}
    done = []
    for wk in teams:
        for w in wk or []:
            by.setdefault(w["week"], []).append(w)
            if not w.get("live"):
                done.append(w)
    weeks = []
    for k in sorted(by, reverse=True):
        ws = by[k]
        moves = {}
        for w in ws:
            for m in w.get("moves") or []:
                key = (m["add"], m["drop"])
                if key not in moves or m["pts"] > moves[key]["pts"]:
                    moves[key] = {"add": m["add"], "drop": m["drop"], "pts": m["pts"]}
        mv = sorted(moves.values(), key=lambda m: -m["pts"])
        weeks.append({"week": k, "span": max((w.get("span") or "" for w in ws), key=len),
                      "live": any(w.get("live") for w in ws), "teams": len(ws),
                      "picks": sum(w["picks"] for w in ws), "ahead": sum(w["ahead"] for w in ws),
                      "ryft": _r(sum(w["ryft"] for w in ws) / len(ws)), "did": _r(sum(w["did"] for w in ws) / len(ws)),
                      "best": mv[0] if mv else None, "moves": mv[:MAX_PICKS]})
    base = done or [w for wk in teams for w in (wk or [])]
    picks = sum(w["picks"] for w in base)
    return {"weeks": weeks, "n_weeks": len({w["week"] for w in base}), "picks": picks,
            "ahead_pct": round(100 * sum(w["ahead"] for w in base) / picks) if picks else None,
            "per_week": _r(sum(w["ryft"] for w in base) / len(base)) if base else None,
            "did_week": _r(sum(w["did"] for w in base) / len(base)) if base else None,
            "so_far": not done and bool(base)}


def collect(files):
    """Read every team's record.json (missing or broken files are skipped) and merge them."""
    teams = []
    for f in files:
        try:
            teams.append(json.loads(Path(f).read_text(encoding="utf-8")).get("weeks") or [])
        except Exception:
            continue
    return merge(teams)


def sgn(x):
    return ("+" if x > 0 else "\u2212" if x < 0 else "") + f"{abs(x):.1f}"


def _cls(x):
    return "p" if x > 0 else "m" if x < 0 else "z"


def body(S):
    """The page's content (str) for merged numbers S."""
    if not S.get("weeks"):
        return ("<h1>Track record</h1><div class='hero empty'><b>The first week is still being scored</b>"
                "<small>Every move Ryft suggests is scored once its games are played. Check back after the next game day."
                "</small></div>")
    pw, dw = S["per_week"], S["did_week"]
    h = ["<h1>Track record</h1><div class='hero'><div class='eye'>Ryft\u2019s moves added</div>",
         f"<div class='big'>{escape(sgn(pw))}<small> pts</small></div>",
         "<div class='hl'>a week" + (" so far" if S.get("so_far") else ", every week Ryft has run") + "</div>",
         "<div class='hs'>" + (f"Managers who made them banked {escape(sgn(dw))}." if dw else
                               "Each pick against the player it replaced, through the end of that week.") + "</div>",
         "<div class='strip'>"
         f"<div><b>{S['n_weeks']}</b><span>Week{'s' if S['n_weeks'] != 1 else ''}</span></div>"
         f"<div><b>{S['picks']}</b><span>Picks</span></div>"
         f"<div><b>{'' if S['ahead_pct'] is None else S['ahead_pct']}%</b><span>Came out ahead</span></div></div></div>",
         "<div class='sec'><span>By week</span><span>Ryft</span></div><div class='list'>"]
    for w in S["weeks"]:
        k = f"w{w['week']}"
        b = w.get("best")
        sub = (f"Best: {escape(_last(b['add']))} for {escape(_last(b['drop']))} {escape(sgn(b['pts']))}" if b else
               escape(w["span"]))
        h.append(f"<div class='it'><button type='button' class='row' data-k='{k}' aria-expanded='false'>"
                 f"<div class='t'><b>Week {w['week']}" + ("<span class='live'>LIVE</span>" if w["live"] else "")
                 + f"</b><i>{sub}</i></div><span class='n {_cls(w['ryft'])}'>{escape(sgn(w['ryft']))}</span>"
                 "<svg class='chev' viewBox='0 0 8 13' aria-hidden='true'><path d='m1.5 1.5 5 5-5 5'/></svg></button>"
                 f"<div class='xp' id='{k}'><div class='xi'><div class='meta'>{escape(w['span'])} \u00b7 "
                 f"{w['ahead']} of {w['picks']} ahead" + (f" \u00b7 managers {escape(sgn(w['did']))}" if w["did"] else "")
                 + "</div>")
        for m in w["moves"]:
            h.append(f"<div class='mv'><span>{escape(m['add'])} <em>for</em> {escape(m['drop'])}</span>"
                     f"<b class='{_cls(m['pts'])}'>{escape(sgn(m['pts']))}</b></div>")
        h.append("</div></div></div>")
    h.append("</div><p class='foot'>Every pick counts, the bad weeks too: the added player\u2019s points minus the "
             "dropped player\u2019s, from that day to the end of the week. Players only, never a team, league or "
             "manager.</p>")
    return "".join(h)


def _last(n):
    n = n or ""
    return n.split(" ", 1)[1] if " " in n else n


CSS = """
:root{--tint:#1463ff;--glow:rgba(26,120,255,.35);--grad:linear-gradient(120deg,#2f5bff 0%,#1a8cff 52%,#17b2ee 100%);
 --bg:#f2f2f7;--card:#fff;--label:#000;--l2:rgba(60,60,67,.6);--l3:rgba(60,60,67,.3);--sep:rgba(60,60,67,.18);
 --good:#1f9d4c;--bad:#e5372d;--hi:rgba(0,0,0,.05);color-scheme:light}
@media (prefers-color-scheme:dark){:root{--tint:#4aa3ff;--glow:rgba(40,140,255,.42);--bg:#000;--card:#1c1c1e;--label:#fff;
 --l2:rgba(235,235,245,.6);--l3:rgba(235,235,245,.3);--sep:rgba(84,84,88,.6);--good:#30d158;--bad:#ff453a;
 --hi:rgba(255,255,255,.07);color-scheme:dark}}
*{box-sizing:border-box;margin:0}
html{background:var(--bg);-webkit-text-size-adjust:100%;overflow-x:hidden}
body{background:var(--bg);color:var(--label);font:400 17px/1.3 -apple-system,BlinkMacSystemFont,system-ui,sans-serif;
 position:relative;overflow-x:hidden;padding:calc(44px + env(safe-area-inset-top)) 0 calc(36px + env(safe-area-inset-bottom));
 -webkit-user-select:none;user-select:none;-webkit-tap-highlight-color:transparent;--acc:var(--tint)}
body:before{content:"";position:absolute;left:-30%;right:-30%;top:-160px;height:420px;pointer-events:none;
 background:radial-gradient(closest-side,var(--glow),transparent);opacity:.55}
.wrap{position:relative;max-width:430px;margin:0 auto}
.top{display:flex;align-items:center;justify-content:space-between;padding:0 16px 0 20px;height:36px}
.wm{display:flex;gap:7px;align-items:center;text-decoration:none;color:var(--label)}
.wm img{width:22px;height:22px;border-radius:6px;box-shadow:0 3px 8px -2px var(--glow)}
.wm b{font:italic 800 17px/1 -apple-system,system-ui;letter-spacing:.06em}
.sh{width:34px;height:34px;border-radius:17px;border:0;display:flex;align-items:center;justify-content:center;cursor:pointer;
 background:color-mix(in srgb,var(--tint) 12%,transparent);transition:opacity .35s}
.sh:active{opacity:.4;transition:none}
.sh svg{width:17px;height:17px;stroke:var(--tint);stroke-width:2.2;fill:none;stroke-linecap:round;stroke-linejoin:round}
h1{font:700 34px/1.1 -apple-system,system-ui;letter-spacing:-.02em;padding:8px 20px 0}
.hero{margin:14px 16px 0;padding:20px 20px 16px;border-radius:24px;background:var(--card);position:relative;overflow:hidden;
 box-shadow:0 0 0 .5px var(--sep),0 14px 32px -18px var(--glow)}
.hero:before{content:"";position:absolute;inset:-40% -20% auto;height:200px;background:radial-gradient(closest-side,var(--glow),transparent);
 opacity:.5;pointer-events:none}
.hero>*{position:relative}
.hero.empty b{display:block;font:700 20px/1.2 -apple-system,system-ui}.hero.empty small{display:block;color:var(--l2);font-size:15px;margin-top:6px}
.eye{font:600 12px -apple-system,system-ui;letter-spacing:.12em;text-transform:uppercase;color:var(--l2)}
.big{font:italic 800 76px/1 -apple-system,BlinkMacSystemFont,"SF Pro Display",system-ui;letter-spacing:-.03em;margin:8px 0 2px;
 font-variant-numeric:tabular-nums;background:var(--grad);-webkit-background-clip:text;background-clip:text;color:transparent;
 padding-right:8px;display:inline-block}
.big small{font-size:30px;letter-spacing:-.01em}
.hl{font:600 17px/1.3 -apple-system,system-ui}
.hs{font-size:14px;line-height:1.35;color:var(--l2);margin-top:3px}
.strip{display:grid;grid-template-columns:repeat(3,1fr);margin-top:16px;border-top:.5px solid var(--sep);padding-top:14px}
.strip div{text-align:center;min-width:0}.strip div+div{border-left:.5px solid var(--sep)}
.strip b{display:block;font:italic 800 22px/1 -apple-system,system-ui;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.strip span{display:block;font:600 10.5px -apple-system,system-ui;letter-spacing:.1em;text-transform:uppercase;color:var(--l2);margin-top:5px}
.sec{display:flex;justify-content:space-between;padding:24px 54px 7px 36px;font:600 12px -apple-system,system-ui;
 letter-spacing:.08em;text-transform:uppercase;color:var(--l2)}
.list{margin:0 16px;border-radius:16px;background:var(--card);overflow:hidden;box-shadow:0 0 0 .5px var(--sep)}
.it{position:relative}.it+.it:before{content:"";position:absolute;left:16px;right:0;top:0;border-top:.5px solid var(--sep);z-index:1}
.row{display:flex;align-items:center;width:100%;min-height:58px;padding:10px 16px;border:0;background:none;color:inherit;
 font:inherit;text-align:left;cursor:pointer;transition:background-color .35s}
.row:active{background:var(--hi);transition:none}
.t{flex:1;min-width:0}
.t b{display:block;font:600 16px/1.25 -apple-system,system-ui}
.t i{font-style:normal;display:block;font-size:13.5px;line-height:1.3;color:var(--l2);margin-top:1px;white-space:nowrap;
 overflow:hidden;text-overflow:ellipsis}
.n{min-width:64px;text-align:right;font:600 17px -apple-system,system-ui;font-variant-numeric:tabular-nums}
.p{color:var(--good)}.m{color:var(--bad)}.z{color:var(--l2)}
.live{display:inline-block;font:700 10px -apple-system,system-ui;letter-spacing:.08em;color:#fff;background:var(--grad);
 border-radius:5px;padding:2px 5px 1px;margin-left:6px;vertical-align:2px}
.chev{width:8px;height:13px;flex:none;margin-left:12px;stroke:var(--l3);stroke-width:2.4;fill:none;stroke-linecap:round;
 stroke-linejoin:round;transition:transform .35s cubic-bezier(.2,.8,.2,1)}
.row[aria-expanded=true] .chev{transform:rotate(90deg)}
.xp{display:grid;grid-template-rows:0fr;transition:grid-template-rows .38s cubic-bezier(.2,.8,.2,1)}
.xp.on{grid-template-rows:1fr}
.xi{overflow:hidden;padding:0 16px}
.meta{font-size:13px;color:var(--l2);padding:0 0 6px}
.mv{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-top:.5px solid var(--sep);font-size:15px}
.mv:last-child{margin-bottom:8px}
.mv span{min-width:0}.mv em{font-style:normal;color:var(--l2)}
.mv b{font-weight:600;font-variant-numeric:tabular-nums;flex:none}
.foot{padding:12px 36px 0;font-size:12.5px;line-height:1.4;color:var(--l2)}
.tag{text-align:center;padding:26px 0 0;font:600 11px -apple-system,system-ui;letter-spacing:.14em;color:var(--l3);text-transform:uppercase}
@media (prefers-reduced-motion:reduce){.xp,.chev{transition:none}}
"""

_JS = r"""(function(){
var S=__DATA__;
document.querySelectorAll('.row[data-k]').forEach(function(b){b.onclick=function(){
  var x=document.getElementById(b.getAttribute('data-k')),on=!x.classList.contains('on');
  x.classList.toggle('on',on);b.setAttribute('aria-expanded',on?'true':'false');};});
/* Share: the Ryft story picture (1080 x 1920) plus the link; a browser that can't share files gets the link only */
function rr(g,x,y,w,h,r){g.beginPath();g.moveTo(x+r,y);g.arcTo(x+w,y,x+w,y+h,r);g.arcTo(x+w,y+h,x,y+h,r);g.arcTo(x,y+h,x,y,r);g.arcTo(x,y,x+w,y,r);g.closePath();}
function sg(x){return (x>0?'+':x<0?'\u2212':'')+Math.abs(x).toFixed(1);}
function draw(icon){var c=document.createElement('canvas');c.width=1080;c.height=1920;var g=c.getContext('2d'),F='-apple-system,BlinkMacSystemFont,"SF Pro Display",system-ui,sans-serif';
  g.fillStyle='#06080d';g.fillRect(0,0,1080,1920);
  var r=g.createRadialGradient(540,-60,0,540,-60,1050);r.addColorStop(0,'rgba(40,130,255,.55)');r.addColorStop(1,'rgba(40,130,255,0)');g.fillStyle=r;g.fillRect(0,0,1080,1920);
  r=g.createRadialGradient(1000,1900,0,1000,1900,620);r.addColorStop(0,'rgba(23,178,238,.28)');r.addColorStop(1,'rgba(23,178,238,0)');g.fillStyle=r;g.fillRect(0,0,1080,1920);
  if(icon){g.save();rr(g,78,84,96,96,26);g.clip();g.drawImage(icon,78,84,96,96);g.restore();}
  g.fillStyle='#fff';g.font='italic 800 62px '+F;g.fillText('RYFT',196,154);
  g.fillStyle='rgba(235,235,245,.6)';g.font='600 36px '+F;g.fillText('T R A C K   R E C O R D',78,330);
  var gr=g.createLinearGradient(70,0,900,0);gr.addColorStop(0,'#6f8dff');gr.addColorStop(.5,'#3aa0ff');gr.addColorStop(1,'#5fd6ff');
  g.fillStyle=gr;g.font='italic 800 300px '+F;g.fillText(sg(S.per_week),62,620);
  g.fillStyle='#fff';g.font='600 58px '+F;g.fillText('points a week from Ryft\u2019s moves',78,720);
  g.fillStyle='rgba(235,235,245,.6)';g.font='400 38px '+F;g.fillText('Every pick scored against the player it replaced.',78,790);g.fillText('The bad weeks count too.',78,842);
  var T=[[String(S.n_weeks),S.n_weeks===1?'WEEK':'WEEKS'],[String(S.picks),'PICKS'],[(S.ahead_pct==null?'':S.ahead_pct)+'%','AHEAD']];
  T.forEach(function(t,i){var x=66+i*322;g.fillStyle='rgba(255,255,255,.07)';rr(g,x,930,300,170,40);g.fill();
    g.fillStyle='#fff';g.font='italic 800 76px '+F;g.fillText(t[0],x+34,1022);g.fillStyle='rgba(235,235,245,.6)';g.font='600 28px '+F;g.fillText(t[1],x+34,1070);});
  var W=S.weeks.filter(function(w){return !w.live;}).slice(0,5);if(!W.length)W=S.weeks.slice(0,5);
  g.fillStyle='rgba(255,255,255,.05)';rr(g,66,1150,948,40+W.length*112,40);g.fill();
  W.forEach(function(w,i){var y=1170+i*112;if(i){g.fillStyle='rgba(255,255,255,.1)';g.fillRect(102,y,876,2);}
    g.fillStyle='rgba(235,235,245,.8)';g.font='500 40px '+F;g.textAlign='left';g.fillText('Week '+w.week,102,y+70);
    g.fillStyle=w.ryft>0?'#4cd964':w.ryft<0?'#ff6b61':'rgba(235,235,245,.6)';g.font='600 40px '+F;g.textAlign='right';g.fillText(sg(w.ryft),978,y+70);g.textAlign='left';});
  g.fillStyle='rgba(235,235,245,.45)';g.font='600 30px '+F;g.textAlign='center';g.fillText('T H E   H O C K E Y   A P P   T H A T   D O E S   I T   F O R   Y O U',540,1840);
  return new Promise(function(ok){c.toBlob(ok,'image/png');});}
var sh=document.getElementById('share');if(!sh||!S.weeks.length){if(sh)sh.remove();return;}
var url=location.origin+'/record',text='Ryft\u2019s moves added '+sg(S.per_week)+' pts a week.';
sh.onclick=function(){var im=new Image();im.onload=im.onerror=function(){draw(im.naturalWidth?im:null).then(function(b){
  var f=b&&new File([b],'ryft-track-record.png',{type:'image/png'});
  if(f&&navigator.canShare&&navigator.canShare({files:[f]}))return navigator.share({files:[f],text:text+' '+url}).catch(function(){});
  if(navigator.share)return navigator.share({title:'Ryft track record',text:text,url:url}).catch(function(){});
  if(b){var a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='ryft-track-record.png';a.click();}});};im.src='/icon-192-v5.png';};
})();"""

SHARE_SVG = "<svg viewBox='0 0 24 24'><path d='M12 15V3M7 8l5-5 5 5M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6'/></svg>"


def page(S):
    """The whole public page (str). Opened from the app it has a Back bar; opened from a link it stands alone."""
    import pagenav
    t = (f"Ryft\u2019s moves added {sgn(S['per_week'])} pts a week" if S.get("weeks") else "Ryft track record")
    meta = (f"<meta property='og:title' content='{escape(t, True)}'>"
            "<meta property='og:description' content='Every pick Ryft makes, scored against the player it replaced. "
            "The bad weeks count too.'><meta property='og:site_name' content='Ryft'>")
    data = json.dumps({k: S.get(k) for k in ("per_week", "n_weeks", "picks", "ahead_pct")}
                      | {"weeks": [{"week": w["week"], "ryft": w["ryft"], "live": w["live"]} for w in S.get("weeks", [])]})
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            "<meta name='apple-mobile-web-app-capable' content='yes'>"
            "<meta name='apple-mobile-web-app-status-bar-style' content='black-translucent'>"
            "<meta name='color-scheme' content='light dark'>" + meta +
            f"<title>{escape(t)}</title><style>" + CSS + pagenav.CSS + "</style></head><body>"
            + pagenav.bar("/", "Back", only_from_app=True)
            + "<div class='wrap'><div class='top'><a class='wm' href='/'><img src='/icon-192-v5.png' alt=''><b>RYFT</b></a>"
            + f"<button type='button' class='sh' id='share' aria-label='Share'>{SHARE_SVG}</button></div>"
            + body(S) + "<div class='tag'>The hockey app that does it for you</div></div>"
            + "<script>" + _JS.replace("__DATA__", data.replace("</", "<\\/")) + "</script></body></html>")
