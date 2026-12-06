#!/usr/bin/env python3
"""
DAILY SELF-CHECK (READ-ONLY): does the app agree with ESPN?

After the morning build is published, the server reads ESPN again (GET requests only; nothing is ever sent to ESPN)
and compares what the app is showing with what ESPN says right now, for your team:

  - who is on your roster                      (important)
  - moves left this week                       (important)
  - each player's points that counted          (important)
  - each day's lineup from today to Sunday
  - pending waiver claims
  - the matchup score

Every difference is kept in selfcheck.json on the volume and shown on the owner page /admin/selfcheck. When something
important is off, it is logged for the owner page only. It is NEVER pushed to the phone (user, 2026-12-06: annoying).
A part ESPN would not answer is listed as "not checked", never as a difference.

Run by hand against a published data.json:  python selfcheck.py site/data.json
"""
import json
import sys
import time

import analyze as A
import pending as PN

KEEP_RUNS = 30
PTS_TOL = 0.05          # points are rounded to 0.1 on both sides
SCORE_TOL = 0.15


def _base(cfg):
    return f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{cfg['season']}/segments/0/leagues/{cfg['league']}"


def _sid(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


# ---------------------------------------------------------------------------------------------------------------
# What the app shows (the published data.json)
# ---------------------------------------------------------------------------------------------------------------
def app_view(site):
    sb = site.get("sb") or {}
    me = next((t.get("id") for t in site.get("teams") or [] if t.get("me")), None)
    mine = site.get("mine") or []
    n = len(sb.get("dates") or [])
    today = sb.get("today") if isinstance(sb.get("today"), int) else None
    fl = sb.get("fl") or {}
    days = {}
    if today is not None and not sb.get("done"):
        for d in range(today, n):
            v = fl.get(str(d))
            days[d] = {_sid(k): s for k, s in v.items()} if isinstance(v, dict) else None
    gp = site.get("gameplan") or {}
    g = next((x for x in sb.get("games") or [] if me is not None and x.get("a") == me), None)
    pw = dict(sb.get("pw") or {})
    pw.update(sb.get("pwm") or {})                       # your team's own numbers win: pw holds whichever team ESPN listed last
    ids = {p["id"] for p in mine} | {pid for v in days.values() if v for pid in v}
    ids |= {_sid(k) for k in (sb.get("pwm") or {})}      # players you dropped this week still scored for you
    return {
        "me": me, "mp": sb.get("mp"), "sp0": sb.get("sp0"), "today": today, "ndays": n, "done": bool(sb.get("done")),
        "roster": {p["id"] for p in mine},
        "days": days,
        "pending": {(c.get("add"), c.get("drop")) for c in site.get("pending") or []},
        "moves": None if gp.get("moves_left") is None else {
            "left": gp.get("moves_left"), "limit": gp.get("limit"), "used": gp.get("moves_used"),
            "unlimited": bool(gp.get("unlimited")), "pending": sum(1 for c in site.get("pending") or [] if c.get("this_week"))},
        "score": (g.get("as"), g.get("bs")) if g else None,
        "pts": {pid: pw[str(pid)] for pid in ids if str(pid) in pw},
        "names": {p["id"]: p.get("n") for p in mine + (site.get("fas") or [])},
    }


# ---------------------------------------------------------------------------------------------------------------
# What ESPN says right now (read-only GETs)
# ---------------------------------------------------------------------------------------------------------------
def _entries(js, me):
    for t in (js or {}).get("teams") or []:
        if t.get("id") == me:
            return (t.get("roster") or {}).get("entries") or []
    return None


def espn_view(cfg, app, fetch=None, fetch_pending=None):
    """The same things, read fresh from ESPN. Each part that can't be read is None (reported as not checked)."""
    fetch = fetch or A.espn_get
    base, me = _base(cfg), cfg["team"]
    out = {"roster": None, "days": {}, "pending": None, "used": None, "score": None, "pts": None, "names": {}, "errors": []}

    def get(params, what):
        try:
            return fetch(base, cfg["cookies"], params=params)
        except (Exception, SystemExit) as e:            # SystemExit: espn_get quits on a 401/403
            out["errors"].append(f"{what}: {type(e).__name__}: {e}")
            return None

    def names(es):
        for e in es or []:
            pl = (e.get("playerPoolEntry") or {}).get("player") or {}
            if e.get("playerId") is not None and pl.get("fullName"):
                out["names"][e["playerId"]] = pl["fullName"]

    es = _entries(get([("view", "mRoster"), ("forTeamId", me)], "roster"), me)
    if es is not None:
        out["roster"] = {e.get("playerId") for e in es if e.get("playerId") is not None}
        names(es)
    sp0 = app.get("sp0")
    for d in (app.get("days") or {}):
        if not isinstance(sp0, int):
            break
        es = _entries(get([("view", "mRoster"), ("forTeamId", me), ("scoringPeriodId", sp0 + d)], f"day {d + 1} lineup"), me)
        if es is not None:
            out["days"][d] = {e["playerId"]: A.slot_name(e.get("lineupSlotId")) for e in es
                              if e.get("playerId") is not None and e.get("lineupSlotId") is not None}
            names(es)
    lg = get([("view", "mTeam"), ("view", "mMatchup"), ("view", "mMatchupScore")], "matchup")
    if isinstance(lg, dict):
        mp = app.get("mp") or (lg.get("status") or {}).get("currentMatchupPeriod")
        team = next((t for t in lg.get("teams") or [] if t.get("id") == me), None)
        tc = (team or {}).get("transactionCounter") or {}
        tot = tc.get("matchupAcquisitionTotals") or {}
        if team is not None and "matchupAcquisitionTotals" in tc:
            try:
                out["used"] = int(tot.get(str(mp)) or 0)
            except (TypeError, ValueError):
                pass
        for m in lg.get("schedule") or []:
            if m.get("matchupPeriodId") != mp:
                continue
            sides = [m.get("home") or {}, m.get("away") or {}]
            mine = next((s for s in sides if s.get("teamId") == me), None)
            if mine is None:
                continue
            opp = next(s for s in sides if s is not mine)
            pts = lambda s: float(s.get("totalPointsLive", s.get("totalPoints", 0)) or 0)
            out["score"] = (round(pts(mine), 1), round(pts(opp), 1))
            es = (mine.get("rosterForMatchupPeriod") or {}).get("entries")
            if es:
                out["pts"] = {}
                for e in es:
                    v = (e.get("playerPoolEntry") or {}).get("appliedStatTotal")
                    if e.get("playerId") is not None and v is not None:
                        out["pts"][e["playerId"]] = round(float(v), 1)
                names(es)
    try:
        raw = (fetch_pending or PN.fetch)(cfg)
        if raw is not None:
            have = out["roster"] or set()
            out["pending"] = {(c["add"], c["drop"]) for c in PN.parse(raw, me) if c["add"] not in have}
    except Exception as e:
        out["errors"].append(f"pending claims: {type(e).__name__}: {e}")
    return out


# ---------------------------------------------------------------------------------------------------------------
# The comparison (pure; tested on the replayed snapshot with made-up differences)
# ---------------------------------------------------------------------------------------------------------------
def compare(app, espn):
    """[{"part", "important", "what"}] for every difference, plus [part] that couldn't be checked."""
    diffs, skipped = [], []
    nm = dict(espn.get("names") or {})
    nm.update({k: v for k, v in (app.get("names") or {}).items() if v})

    def who(ids):
        ns = sorted(nm.get(i) or f"player {i}" for i in ids)
        return ", ".join(ns[:3]) + (f" and {len(ns) - 3} more" if len(ns) > 3 else "")

    def add(part, important, what):
        diffs.append({"part": part, "important": important, "what": what})

    # roster
    if espn.get("roster") is None:
        skipped.append("roster")
    else:
        extra, missing = app["roster"] - espn["roster"], espn["roster"] - app["roster"]
        if extra:
            add("roster", True, f"the app still has {who(extra)} on your roster; ESPN doesn't")
        if missing:
            add("roster", True, f"ESPN has {who(missing)} on your roster; the app doesn't")
    # moves left
    mv = app.get("moves")
    if mv is None or espn.get("used") is None or mv.get("limit") is None:
        skipped.append("moves left")
    elif not mv.get("unlimited"):
        last = app.get("today") is not None and app["today"] >= (app.get("ndays") or 0) - 1
        npend = 0 if last or espn.get("pending") is None else len(espn["pending"])
        want = max(0, mv["limit"] - espn["used"] - npend)
        if mv["left"] != want:
            add("moves", True, f"moves left this week: the app says {mv['left']}, ESPN's count gives {want}"
                f" ({espn['used']} used of {mv['limit']}" + (f", {npend} claim{'s' if npend != 1 else ''} pending" if npend else "") + ")")
    # points that counted
    if espn.get("pts") is None:
        skipped.append("player points")
    else:
        for pid in sorted(set(app.get("pts") or {}) | set(espn["pts"]), key=str):
            a, e = (app.get("pts") or {}).get(pid), espn["pts"].get(pid)
            if e is None or (a is None and e == 0):
                continue
            if a is None or abs(a - e) > PTS_TOL:
                add("points", True, f"{who([pid])}'s points this week: the app says "
                    + ("nothing" if a is None else f"{a:.1f}") + f", ESPN {e:.1f}")
    # each day's lineup
    for d, av in sorted((app.get("days") or {}).items()):
        ev = (espn.get("days") or {}).get(d)
        if ev is None:
            skipped.append(f"day {d + 1} lineup")
            continue
        if av is None:
            add("lineup", False, f"day {d + 1}: the app couldn't read ESPN's lineup and shows the current one")
            continue
        moved = sorted((p for p in set(av) & set(ev) if av[p] != ev[p]), key=str)
        gone, new = set(av) - set(ev), set(ev) - set(av)
        bits = []
        if moved:
            bits.append("; ".join(f"{who([p])} {av[p]} in the app, {ev[p]} in ESPN" for p in moved[:3]))
        if gone:
            bits.append(f"{who(gone)} only in the app")
        if new:
            bits.append(f"{who(new)} only in ESPN")
        if bits:
            add("lineup", False, f"day {d + 1} lineup: " + "; ".join(bits))
    # pending claims
    if espn.get("pending") is None:
        skipped.append("pending claims")
    else:
        for a, dr in espn["pending"] - app["pending"]:
            add("claims", False, f"ESPN has a pending claim for {who([a])}" + (f" (drop {who([dr])})" if dr else "") + " the app doesn't show")
        for a, dr in app["pending"] - espn["pending"]:
            add("claims", False, f"the app shows a pending claim for {who([a])} that ESPN no longer has")
    # matchup score
    if espn.get("score") is None or app.get("score") is None:
        skipped.append("matchup score")
    else:
        (a1, a2), (e1, e2) = app["score"], espn["score"]
        if abs((a1 or 0) - e1) > SCORE_TOL or abs((a2 or 0) - e2) > SCORE_TOL:
            add("score", False, f"matchup score: the app says {a1:.1f}-{a2:.1f}, ESPN {e1:.1f}-{e2:.1f}")
    return diffs, skipped


def push_text(diffs):
    imp = [d["what"] for d in diffs if d["important"]]
    if not imp:
        return None
    s = imp[0] + (f" (+{len(imp) - 1} more)" if len(imp) > 1 else "")
    return "App and ESPN disagree: " + s


def run(site, cfg, fetch=None, fetch_pending=None, now=None):
    app = app_view(site)
    espn = espn_view(cfg, app, fetch=fetch, fetch_pending=fetch_pending)
    diffs, skipped = compare(app, espn)
    return {"at": int((now or time.time()) * 1000), "data_built": (site.get("clock") or {}).get("built"),
            "ok": not diffs, "diffs": diffs, "skipped": skipped, "errors": espn["errors"][:5]}


def record(runs, res, today):
    """Add a run to the log (newest first, KEEP_RUNS kept) and say whether to push: only for an important difference,
    and at most once per Eastern day. Returns (runs, push text or None)."""
    runs = [res] + [r for r in runs or [] if isinstance(r, dict)][:KEEP_RUNS - 1]
    txt = push_text(res["diffs"])
    pushed = next((r.get("pushed") for r in runs[1:] if r.get("pushed")), None)
    if txt and pushed != today:
        res["pushed"] = today
        return runs, txt
    return runs, None


def report(runs):
    """The owner page: plain text, newest run first."""
    if not runs:
        return "No self-check yet. It runs after each morning build."
    from datetime import datetime, timezone, timedelta
    out = ["Daily self-check: the app's data compared with a fresh read of ESPN (read-only).", ""]
    for r in runs:
        t = datetime.fromtimestamp(r["at"] / 1000, timezone(timedelta(hours=-5))).strftime("%a %b %d %I:%M %p ET")
        out.append(f"{t}: " + ("everything matches" if r.get("ok") else f"{len(r['diffs'])} difference(s)")
                   + (" (push sent)" if r.get("pushed") else ""))
        for d in r.get("diffs") or []:
            out.append(("  ! " if d["important"] else "  - ") + d["what"])
        if r.get("skipped"):
            out.append("  not checked: " + ", ".join(r["skipped"]))
        for e in r.get("errors") or []:
            out.append("  ESPN read failed: " + e)
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    res = run(json.loads(open(sys.argv[1], encoding="utf-8").read()), A.get_config())
    print(report([res]))
