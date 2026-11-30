#!/usr/bin/env python3
"""
WEEKLY RECAP (READ-ONLY): the week's final score, its MVP and the move that won it, for a card on Today and a
shareable picture for the group chat.

When it shows: from the moment every game of a matchup is over (the Sunday post-game build) through the first three
days of the next matchup (Mon-Wed). Then it goes away until the next week ends.

Where the numbers come from:
  - Score and result: ESPN's matchup totals (the same totals ESPN shows). Once the next matchup has started, ESPN's
    final for the week is read again, so a late stat correction is picked up.
  - MVP: ESPN's rosterForMatchupPeriod, each player's points that COUNTED for your team that week (bench points don't
    count). Its entries add up exactly to the team total (checked on the Nov 20 snapshot). Dropped players are in it.
  - The move: the track record's score for moves you made that week (record.py): points the added player scored minus
    the dropped player, from the move's day to the end of the week. "The move that won it" only when you won and that
    one move's points are at least the margin; otherwise "Best move". Moves you skipped are never shown here.
  - Pictures: small copies of both logos and the MVP's headshot are put in the data (data: URLs), so the phone can
    draw the share picture without asking another site for them (a picture from another site would block the save).

Saved in history/recaps.json (on the volume), one entry per matchup, so last week's recap survives into Monday even
though ESPN only sends per-player matchup points for the current week. Never fails the build.

  {"mp": 9, "dates": ["2026-11-23", "2026-11-29"], "res": "W" | "L" | "T", "final": true,
   "me": {"id", "name", "pts"}, "op": {"id", "name", "pts"},
   "mvp": {"id", "n", "pos", "tm", "pts"} | None,
   "mv": {"add": {...}, "drop": {...}, "pts", "won": bool} | None, "mvn": moves made, "mvt": their points,
   "img": {"me": data url, "op": data url, "mvp": data url}}     (each picture optional)
"""
import base64
import io
import json
from pathlib import Path

import analyze as A
import dashboard as D

FILE = Path(__file__).with_name("history") / "recaps.json"
SHOW_DAYS = 3                                    # Mon, Tue, Wed of the next matchup


def _load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(store):
    try:
        FILE.parent.mkdir(exist_ok=True)
        keep = dict(sorted(store.items(), key=lambda kv: int(kv[0]))[-30:])
        FILE.write_text(json.dumps(keep, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"  recap not saved ({type(e).__name__}: {e})")


def _r1(x):
    return round(float(x or 0), 1)


def _mine(league, mp, me):
    """(your side, their side, matchup) of matchup mp, or None."""
    for m in league.get("schedule") or []:
        if m.get("matchupPeriodId") != mp or not m.get("home") or not m.get("away"):
            continue
        h, a = m["home"], m["away"]
        if h.get("teamId") == me:
            return h, a, m
        if a.get("teamId") == me:
            return a, h, m
    return None


def _result(mine, theirs, m):
    w = m.get("winner")
    if w in ("HOME", "AWAY"):
        home_me = (m.get("home") or {}).get("teamId") == mine.get("teamId")
        return "W" if (w == "HOME") == home_me else "L"
    if w == "TIE":
        return "T"
    a, b = D.side_points(mine), D.side_points(theirs)
    return "W" if a > b else "L" if b > a else "T"


def _mvp(side, season, abbr):
    """Your player whose points counted most for the week, from ESPN's per-matchup totals."""
    best = None
    for e in ((side.get("rosterForMatchupPeriod") or {}).get("entries") or []):
        pe = e.get("playerPoolEntry") or {}
        pts = pe.get("appliedStatTotal")
        pl = pe.get("player") or {}
        if pts is None or not pl:
            continue
        if best is None or pts > best[0]:
            best = (pts, pl)
    if not best:
        return None
    q = A.parse_player(best[1], season)
    return {"id": best[1].get("id"), "n": q.get("name") or best[1].get("fullName", "?"), "pos": q.get("pos", ""),
            "tm": abbr.get(q.get("team_id"), ""), "pts": _r1(best[0])}


def _moves(mp, rows, margin, res):
    made = [r for r in rows or [] if r.get("mp") == mp and r.get("result") == "done" and r.get("actual") is not None]
    if not made:
        return None, 0, 0.0
    tot = _r1(sum(r["actual"] for r in made))
    best = max(made, key=lambda r: r["actual"])
    mv = None
    if best["actual"] > 0:
        mv = {"add": {k: best["add"].get(k) for k in ("id", "n", "pos", "tm")},
              "drop": {k: best["drop"].get(k) for k in ("id", "n", "pos", "tm")},
              "pts": _r1(best["actual"]), "won": res == "W" and best["actual"] >= margin}
    return mv, len(made), tot


def _dates(games, start, length, now_ms):
    try:
        ds = D.day_clock_games(games, start, length, now_ms)["dates"]
        return [ds[0], ds[-1]] if ds else None
    except Exception:
        return None


def _pic(url, size, get=None):
    """A small copy of a picture as a data: URL (SVG logos are passed through as they are), or None."""
    if not url:
        return None
    try:
        import requests
        r = (get or requests.get)(url, timeout=6)
        if r.status_code != 200 or not r.content:
            return None
        body, ct = r.content, (r.headers.get("content-type") or "").lower()
        if "svg" in ct or url.lower().split("?")[0].endswith(".svg"):
            return "data:image/svg+xml;base64," + base64.b64encode(body).decode() if len(body) < 80000 else None
        from PIL import Image
        im = Image.open(io.BytesIO(body)).convert("RGBA")
        im.thumbnail(size)
        out = io.BytesIO()
        im.save(out, "WEBP", quality=82)
        return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode()
    except Exception:
        return None


def headshot_url(pid):
    return f"https://a.espncdn.com/combiner/i?img=/i/headshots/nhl/players/full/{pid}.png&w=300&h=218&scale=crop"


def make(league, mp, me, season, abbr, games, now_ms, rows, logos, final, get=None):
    """The recap of matchup mp read out of one ESPN league answer, or None when it can't be read."""
    got = _mine(league, mp, me)
    if not got:
        return None
    mine, theirs, m = got
    res = _result(mine, theirs, m)
    a, b = _r1(D.side_points(mine)), _r1(D.side_points(theirs))
    start, end = D.matchup_periods(m, mp, D.matchup_length(league, mp))
    mv, n, tot = _moves(mp, rows, abs(a - b), res)
    out = {"mp": mp, "dates": _dates(games, start, end - start + 1, now_ms), "res": res, "final": bool(final),
           "me": {"id": me, "pts": a}, "op": {"id": theirs.get("teamId"), "pts": b},
           "mvp": _mvp(mine, season, abbr), "mv": mv, "mvn": n, "mvt": tot}
    img = {}
    for k, tid in (("me", me), ("op", theirs.get("teamId"))):
        p = _pic(logos.get(tid), (160, 160), get)
        if p:
            img[k] = p
    if out["mvp"]:
        p = _pic(headshot_url(out["mvp"]["id"]), (300, 218), get)
        if p:
            img["mvp"] = p
    out["img"] = img
    return out


def build(cfg, league, sb, data, now_ms, rows, teams, fetch=None, get=None, write=True):
    """The recap to show right now, or None. sb is the league scoreboard (scoreboard.build) for this matchup."""
    if not sb:
        return None
    me, season = cfg["team"], cfg["season"]
    abbr, games = D.schedule_maps(data["schedules"])
    logos = {t.get("id"): t.get("logo") for t in teams or []}
    cur = sb.get("mp")
    store = _load()
    rc = None
    if sb.get("done"):                               # every game this week is over: this week's recap, live from ESPN
        rc = make(league, cur, me, season, abbr, games, now_ms, rows, logos, final=False, get=get)
        if rc and write:
            store[str(cur)] = rc
            _save(store)
    elif sb.get("today", 99) < SHOW_DAYS and cur and cur > 1:
        prev = cur - 1
        rc = store.get(str(prev))
        if not (rc and rc.get("final")):
            fresh = None
            try:                                         # ESPN's final for last week, read as of its last day
                fetch = fetch or A.espn_get
                base = (f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}/segments/0/"
                        f"leagues/{cfg['league']}")
                js = fetch(base, cfg["cookies"], params=[("view", "mMatchup"), ("view", "mMatchupScore"),
                                                         ("view", "mSettings"), ("scoringPeriodId", sb["sp0"] - 1)])
                fresh = make(js, prev, me, season, abbr, games, now_ms, rows, logos, final=True, get=get)
                if fresh and not fresh.get("mvp") and rc and rc.get("mvp"):
                    fresh["mvp"] = rc["mvp"]             # ESPN left out last week's players: keep Sunday's MVP
                    if (rc.get("img") or {}).get("mvp"):
                        fresh["img"]["mvp"] = rc["img"]["mvp"]
            except (Exception, SystemExit) as e:
                print(f"  last week's final not read ({type(e).__name__}: {e})")
            if fresh:
                rc = fresh
                if write:
                    store[str(prev)] = rc
                    _save(store)
            elif rc:                                 # couldn't read ESPN: Sunday's copy, with this answer's final score
                got = _mine(league, prev, me)
                if got:
                    rc = dict(rc, res=_result(*got), me=dict(rc["me"], pts=_r1(D.side_points(got[0]))),
                              op=dict(rc["op"], pts=_r1(D.side_points(got[1]))))
                    if rc.get("mv"):                 # the margin may have moved with the final score
                        rc["mv"] = dict(rc["mv"], won=rc["res"] == "W" and rc["mv"]["pts"] >= abs(rc["me"]["pts"] - rc["op"]["pts"]))
    if rc:                                           # the track record may have moved since the recap was saved
        mv2, n2, t2 = _moves(rc["mp"], rows, abs(rc["me"]["pts"] - rc["op"]["pts"]), rc["res"])
        if n2:
            rc = dict(rc, mv=mv2, mvn=n2, mvt=t2)
    return rc
