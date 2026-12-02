#!/usr/bin/env python3
"""
TRACK RECORD (READ-ONLY): did the advice work?

How a move is scored
  - While a planned move's day is still open, every build saves both players' season fantasy points ("base").
    The last save before that day's first puck drop is the starting line.
  - From then on: points the added player scored minus points the dropped player scored, over the same days,
    through the end of that matchup week. Made moves and skipped moves are scored the same way, so you can see
    what following the advice was worth either way.
  - A week's numbers are final once the next matchup week starts (saved in history/results.json).
  - Small moves the plan left off your list are logged as "hidden" and scored the same way. They stay out of the
    app's numbers (you never saw them); the private ledger (ledger.py) reports them separately.

It compares the two players, not your lineup slots: a player who sat on your bench still counts.

Moves you MADE in the current matchup are scored on what really happened to your team (2026-12-01; the user: "Timmins'
first game for my team was tonight and drysdale didnt play so there should have only been gain"): the added player's
points that counted for you (ESPN's lineup for each day: in a counting spot, only while on your team), minus what the
dropped player scored after he left your team. A move made after a day's lock takes effect the next day, so the
planned day no longer charges the move for games the dropped player played for you before it took effect. See
counted_score. Skipped moves keep the two-player comparison ("what they would have added").
Never fails the build: any problem just leaves the card out.
"""
import json
from pathlib import Path

import analyze as A

LOG_FILE = Path(__file__).with_name("history") / "moves.jsonl"
RESULTS_FILE = Path(__file__).with_name("history") / "results.json"
STATE = {"tot": {}, "rows": []}


def install(data, season):
    """Season fantasy points and games for every player this build can see (all rosters + free agents)."""
    tot = {}

    def take(pl):
        by_id = {s.get("id"): s for s in pl.get("stats", [])}
        cur = by_id.get(f"00{season}", {})
        gp = A.num(cur.get("stats", {}), A.S_GP)
        if pl.get("id") is not None:
            tot[pl["id"]] = [round(float(cur.get("appliedTotal", 0) or 0), 2), int(gp)]

    for t in (data.get("roster") or {}).get("teams", []):
        for e in (t.get("roster") or {}).get("entries", []):
            take((e.get("playerPoolEntry") or {}).get("player") or {})
    for e in (data.get("free_agents") or {}).get("players", []):
        take(e.get("player") or {})
    STATE["tot"] = tot
    return tot


def fill_missing(cfg, mp, fetch=None):
    """Season totals for players in this matchup's made moves that the build couldn't see (a dropped player on
    waivers is often in no roster and not in the free-agent feed). Without him a made move can't be scored on your
    real days, and the card used to fall back to a stale two-player number (2026-12-02: Timmins for Drysdale showed
    negative). Never raises."""
    want = set()
    for e in _read_log():
        if e.get("result") == "done" and e.get("mp") == mp:
            for side in ("add", "drop"):
                pid = (e.get(side) or {}).get("id")
                if pid is not None and pid not in STATE["tot"]:
                    want.add(pid)
    if not want:
        return 0
    if fetch is None:
        import gamelog
        fetch = gamelog.fetch
    season = cfg["season"]
    n = 0
    for rec in fetch(cfg, sorted(want)) or []:
        pl = rec.get("player") if isinstance(rec.get("player"), dict) else rec
        by_id = {x.get("id"): x for x in pl.get("stats", [])}
        cur = by_id.get(f"00{season}")
        if pl.get("id") in want and cur is not None:
            gp = A.num(cur.get("stats", {}), A.S_GP)
            STATE["tot"][pl["id"]] = [round(float(cur.get("appliedTotal", 0) or 0), 2), int(gp)]
            n += 1
    return n


def snap(add_id, drop_id, now_ms):
    a, d = STATE["tot"].get(add_id), STATE["tot"].get(drop_id)
    if not a or not d:
        return None
    return {"a": a, "d": d, "at": now_ms}


def _key(e):
    return f"{e.get('mp')}|{e['add']['id']}|{e['drop']['id']}"


def _read_log():
    out = []
    try:
        for line in LOG_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
    except FileNotFoundError:
        pass
    return out


def _score(e):
    b = e.get("base")
    if not b:
        return None
    a, d = STATE["tot"].get(e["add"]["id"]), STATE["tot"].get(e["drop"]["id"])
    if not a or not d:
        return None
    return {"actual": round((a[0] - b["a"][0]) - (d[0] - b["d"][0]), 1),
            "ga": a[1] - b["a"][1], "gd": d[1] - b["d"][1]}


ACTIVE = ("F", "D", "UTIL", "G")


def counted_score(e, sb, me, today_slots):
    """A made move in the current matchup, scored on your team's real days (see the module notes), or None.
    sb: the page's scoreboard (dp = each finished day's ESPN lineup with points, pt = today's points, labels, today).
    today_slots: {player id (str): slot} for your lineup today."""
    if not sb or e.get("result") != "done" or e.get("mp") != sb.get("mp") or not e.get("base"):
        return None
    labels = sb.get("labels") or []
    if e.get("day") not in labels:
        return None
    d0, today = labels.index(e["day"]), sb.get("today") or 0
    add, drop, me = str(e["add"]["id"]), str(e["drop"]["id"]), str(me)
    dp = sb.get("dp") or {}
    if any(str(i) not in dp for i in range(0, today)):
        return None                                    # a finished day couldn't be read: keep the old score
    gain, kept = 0.0, 0.0
    for i in range(0, today):
        for r in dp[str(i)].get(me, []):               # [player id, slot, points, ...]; bench + 0 pts is left out
            pid, slot, pts = str(r[0]), r[1], r[2] or 0
            if pid == add and slot in ACTIVE:
                gain += pts
            if pid == drop and i >= d0:
                kept += pts                            # he was still yours that day: not a cost of the move
    pt = sb.get("pt") or {}
    if today_slots.get(add) in ACTIVE:
        gain += pt.get(add) or 0
    if drop in today_slots:
        kept += pt.get(drop) or 0
    d = STATE["tot"].get(e["drop"]["id"])
    if not d:
        return None
    lost = (d[0] - e["base"]["d"][0]) - kept           # what he scored after he left your team
    a = STATE["tot"].get(e["add"]["id"])
    return {"actual": round(gain - lost, 1), "ga": (a[1] - e["base"]["a"][1]) if a else None,
            "gd": d[1] - e["base"]["d"][1], "how": "counted",
            "pair": (_score(e) or {}).get("actual")}    # the two-player comparison, kept for the private backtest


def build(mp, write=True, sb=None, me=None, today_slots=None):
    """The track-record card: made vs skipped, each move's expected vs actual."""
    log = _read_log()
    if not log:
        return None
    try:
        results = json.loads(RESULTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        results = {}
    changed = False
    rows = []
    seen = set()
    # One row per pair a week. A pair can be logged twice (skipped Tuesday, made Sunday; or left off the list, then
    # planned): what you did counts, so a made move beats a skip, and a skip beats a hidden one.
    rank = {"done": 0, "missed": 1, "hidden": 2}
    pick = {}
    for e in log:
        k = _key(e)
        if k not in pick or rank.get(e.get("result"), 3) < rank.get(pick[k].get("result"), 3):
            pick[k] = e
    prov = results.get("_inweek")
    if not isinstance(prov, dict):
        prov = results["_inweek"] = {}           # latest score seen during the week, until the week is frozen
    for e in log:
        k = _key(e)
        if k in seen or pick.get(k) is not e:
            continue
        seen.add(k)
        final = results.get(k)
        sc = final
        if not final:
            sc = None
            try:
                sc = counted_score(e, sb, me, today_slots or {})
            except Exception as ex:                      # never fail the card over it
                print(f"  track record: counted score skipped ({type(ex).__name__}: {ex})")
            if sc is None and (prov.get(k) or {}).get("how") == "counted":
                sc = prov.get(k)                         # the week moved on: keep the last score from your team's real days
            if sc is None and e.get("result") == "done" and sb and e.get("mp") == sb.get("mp"):
                rows.append({"mp": e.get("mp"), "day": e.get("day"), "logged": e.get("logged"), "result": e.get("result"),
                             "add": e["add"], "drop": e["drop"],
                             "expected": e.get("net") if e.get("net") is not None else e.get("expected_gain"),
                             "conf": e.get("conf"), "why1": e.get("why1"), "actual": None, "pair": None, "ga": None,
                             "gd": None, "final": False, "tracked": bool(e.get("base"))})
                continue                                 # a made move this week is never shown as the two-player number
            if sc is None:
                sc = _score(e)
            if sc is None:
                sc = prov.get(k)                 # a player fell out of ESPN's free-agent feed: keep the last score seen
            if sc and mp is not None and e.get("mp") is not None and e["mp"] < mp:
                results[k] = sc               # the week is over: freeze it
                prov.pop(k, None)
                changed = True
                final = sc
            elif sc and prov.get(k) != sc:
                prov[k] = sc
                changed = True
        rows.append({"mp": e.get("mp"), "day": e.get("day"), "logged": e.get("logged"), "result": e.get("result"),
                     "add": e["add"], "drop": e["drop"],
                     "expected": e.get("net") if e.get("net") is not None else e.get("expected_gain"),
                     "conf": e.get("conf"), "why1": e.get("why1"),
                     "actual": sc["actual"] if sc else None, "pair": sc.get("pair") if sc else None, "ga": sc["ga"] if sc else None, "gd": sc["gd"] if sc else None,
                     "final": bool(final), "tracked": bool(e.get("base"))})
    if changed and write:
        RESULTS_FILE.parent.mkdir(exist_ok=True)
        RESULTS_FILE.write_text(json.dumps(results, indent=1, sort_keys=True), encoding="utf-8")

    def summary(kind):
        rs = [r for r in rows if r["result"] == kind and r["actual"] is not None]
        return {"n": len(rs), "pts": round(sum(r["actual"] for r in rs), 1),
                "wins": sum(1 for r in rs if r["actual"] > 0), "expected": round(sum(r["expected"] or 0 for r in rs), 1)}

    def by_conf(c):
        rs = [r for r in rows if r["conf"] == c and r["result"] != "hidden" and r["actual"] is not None]
        return {"n": len(rs), "pts": round(sum(r["actual"] for r in rs), 1), "wins": sum(1 for r in rs if r["actual"] > 0)}

    STATE["rows"] = list(rows)                        # every move, oldest first: the lifetime stats (ledger.py) read these
    rows.reverse()                                    # newest first
    shown = [r for r in rows if r["result"] != "hidden"]              # moves you were shown (the app's own numbers)
    return {"made": summary("done"), "skipped": summary("missed"),
            "strong": by_conf("strong"), "lean": by_conf("lean"), "optional": by_conf("optional"),
            "hidden": summary("hidden"),
            "untracked": sum(1 for r in shown if not r["tracked"]), "moves": shown[:30]}
