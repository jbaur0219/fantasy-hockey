#!/usr/bin/env python3
"""
PROJECTION TRACKER (READ-ONLY, OWNER ONLY): how close were the app's projections to what really happened?

The one-off replay in docs/projection-check-2026-12-09.md rebuilt old projections from old games. This keeps a live
record instead, so the check never leans on numbers that knew the future:

  1. Every build before a day's first puck drop, the server saves what the app projects for that day (the last save
     before puck drop wins, so it is exactly what you saw):
       - every player with a game that day (all 12 rosters + the free agents the app tracks): the app's points per
         game (`out`), ESPN's projection (`proj`) and his season average (`ppg`) as baselines; goalies also their start
         chance, so a goalie's expected points = out x start chance;
       - every fantasy team: its lineup's projected points for that day (counting spots, players with a game);
       - on the matchup's first day, every team's projected final and win chance for the week.
  2. Later builds fill in what really happened: each player's points from the game log, each team's points that day
     from ESPN, and each week's final score.

Files on the volume: accuracy/<YYYY-MM-DD>.json (one per day) and accuracy/weeks.json.
Owner pages: /admin/accuracy (the summary) and /admin/accuracy.csv (every player-game, for a spreadsheet).
Never shown in the app; nothing here changes advice. It tells us where the model is off, so a fix can be tested.
"""
import csv
import io
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:                                     # pragma: no cover
    ET = timezone(timedelta(hours=-5))

COUNTED = {"F", "D", "G", "UTIL", "C", "LW", "RW", "W", "SK"}
GIVE_UP_DAYS = 4          # a day still without game logs after this many days is left unscored


def _date_of(ms):
    return datetime.fromtimestamp(ms / 1000, ET).strftime("%Y-%m-%d")


def _read(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _write(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)


def _r(x, n=3):
    return None if x is None else round(float(x), n)


# ---------------------------------------------------------------------------------------------------------------
# 1. What the app projects for a day
# ---------------------------------------------------------------------------------------------------------------
def snapshot(site, now_ms):
    """The projections for today, or None when today's first puck has dropped (or today isn't in this week)."""
    sb = site.get("sb") or {}
    dates = sb.get("dates") or []
    day = _date_of(now_ms)
    if day not in dates:
        return None
    i = dates.index(day)
    ws = sb.get("ws") or {}
    pucks = [r[i][0] for r in ws.values() if isinstance(r, list) and i < len(r) and r[i]]
    if not pucks or now_ms >= min(pucks):
        return None
    lineups = (sb.get("fa") or {}).get(str(i)) or {}

    players, teams = {}, {}
    owners = [(t.get("id"), t.get("players") or []) for t in site.get("teams") or []]
    owners.append((0, site.get("fas") or []))
    for tid, ps in owners:
        lu = lineups.get(str(tid)) if tid else None
        tp, n = 0.0, 0
        for p in ps:
            row = ws.get(p.get("tm")) or []
            if i >= len(row) or not row[i] or p.get("out") is None or str(p.get("id")) in players:
                continue
            slot = (lu or {}).get(str(p["id"]), p.get("slot")) if tid else "FA"
            out = float(p["out"])
            sp = p.get("sp") if p.get("grp") == "G" else None
            exp = out * (sp if sp is not None else 0.5) if p.get("grp") == "G" else out
            players[str(p["id"])] = {"n": p.get("n"), "g": p.get("grp"), "tm": p.get("tm"), "t": tid, "s": slot,
                                     "out": _r(out), "sp": _r(sp), "exp": _r(exp), "proj": _r(p.get("proj")),
                                     "ppg": _r(p.get("ppg")), "inj": p.get("inj"),
                                     "ret": p.get("ret")}   # ESPN's expected return, to measure core.RET_BACK
            if tid and slot in COUNTED and p.get("inj") not in ("OUT", "INJURY_RESERVE", "SUSPENSION"):
                tp += exp
                n += 1
        if tid:
            teams[str(tid)] = {"proj": _r(tp, 2), "n": n, "lu": bool(lu)}
    me = next((t.get("id") for t in site.get("teams") or [] if t.get("me")), None)
    return {"date": day, "mp": sb.get("mp"), "i": i, "at": now_ms, "me": me, "players": players, "teams": teams}


def week_snapshot(site, now_ms):
    """On the matchup's first day, before its first puck: each team's projected final and win chance."""
    sb = site.get("sb") or {}
    snap_day = snapshot(site, now_ms)
    if not snap_day or snap_day["i"] != 0:
        return None
    out = {}
    for g in sb.get("games") or []:
        out[str(g["a"])] = {"proj": g.get("ap"), "win": g.get("pa"), "opp": g["b"]}
        out[str(g["b"])] = {"proj": g.get("bp"), "win": _r(1 - (g.get("pa") or 0.5)), "opp": g["a"]}
    return {"mp": sb.get("mp"), "start": snap_day["date"], "at": now_ms, "teams": out}


# ---------------------------------------------------------------------------------------------------------------
# 2. What really happened
# ---------------------------------------------------------------------------------------------------------------
def score_day(rec, gamelog):
    """Fill in actual points. Returns True when the day is complete (game logs had that date)."""
    day = rec["date"]
    logs = (gamelog or {}).get("p") or {}
    by = {}
    for pid, rows in logs.items():
        for r in rows or []:
            if r and _date_of(r[0]) == day:
                by[pid] = float(r[3] or 0)
    if not by:
        return False
    for pid, p in rec["players"].items():
        if pid in by:
            p["act"], p["dnp"] = _r(by[pid], 2), 0
        elif pid in logs or p["g"] == "G":
            p["act"], p["dnp"] = 0.0, 1          # had a game, didn't play (scratched, hurt, or the goalie who sat)
    rec["scored"] = True
    return True


def team_actuals(rec, site):
    """Each team's real points that day, from ESPN (only while that day is in the current matchup). True if changed."""
    sb = site.get("sb") or {}
    dates = sb.get("dates") or []
    if rec["date"] not in dates or sb.get("mp") != rec.get("mp"):
        return False
    i, ch = dates.index(rec["date"]), False
    for g in sb.get("games") or []:
        for tid, d in ((g["a"], g.get("ad")), (g["b"], g.get("bd"))):
            t = rec["teams"].get(str(tid))
            if t is not None and d and i < len(d) and d[i] is not None and t.get("act") != d[i]:
                t["act"], ch = d[i], True
    return ch


def update(folder, site, gamelog, now_ms):
    """Called after every published build. Saves today's projections (until puck drop) and scores earlier days."""
    folder = Path(folder)
    snap = snapshot(site, now_ms)
    if snap:
        _write(folder / f"{snap['date']}.json", snap)
    wk = week_snapshot(site, now_ms)
    weeks = _read(folder / "weeks.json", {})
    if wk:
        weeks[str(wk["mp"])] = wk
    sb = site.get("sb") or {}
    w = weeks.get(str(sb.get("mp")))
    if w:                                      # the week's score so far; final once the week is over
        for g in sb.get("games") or []:
            for tid, s in ((g["a"], g.get("as")), (g["b"], g.get("bs"))):
                if str(tid) in w["teams"]:
                    w["teams"][str(tid)]["final"] = s
        w["done"] = bool(sb.get("over"))
    if wk or w:
        _write(folder / "weeks.json", weeks)

    today = _date_of(now_ms)
    if sb.get("over"):                         # Sunday night, every game final: that day's team scores are in
        f = folder / f"{today}.json"
        rec = _read(f, None)
        if rec and team_actuals(rec, site):
            _write(f, rec)
    scored = 0
    for f in sorted(folder.glob("20*.json")):
        if f.stem >= today:
            continue
        rec = _read(f, None)
        if not rec:
            continue
        if team_actuals(rec, site) and (rec.get("scored") or rec.get("gave_up")):
            _write(f, rec)
        if rec.get("scored") or rec.get("gave_up"):
            continue
        if score_day(rec, gamelog):
            scored += 1
        elif (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(f.stem, "%Y-%m-%d")).days > GIVE_UP_DAYS:
            rec["gave_up"] = True
        else:
            continue
        _write(f, rec)
    return {"logged": snap["date"] if snap else None, "scored": scored}


# ---------------------------------------------------------------------------------------------------------------
# 3. The owner pages
# ---------------------------------------------------------------------------------------------------------------
def _days(folder):
    return [r for r in (_read(f, None) for f in sorted(Path(folder).glob("20*.json"))) if r and r.get("scored")]


def rows(folder):
    """One row per player-game with a result: (date, name, group, team, owner, slot, app, espn, avg, actual, dnp)."""
    out = []
    for d in _days(folder):
        for pid, p in d["players"].items():
            if p.get("act") is None:
                continue
            k = (p.get("sp") if p.get("sp") is not None else 0.5) if p["g"] == "G" else 1.0   # goalies: per start x chance
            sc = lambda v: None if v is None else round(v * k, 3)
            out.append({"date": d["date"], "id": pid, "player": p["n"], "pos": p["g"], "nhl": p["tm"],
                        "owner": p["t"] or "FA", "slot": p["s"], "app": p["exp"], "espn": sc(p["proj"]), "avg": sc(p["ppg"]),
                        "start_chance": p.get("sp"), "actual": p["act"], "dnp": p.get("dnp", 0)})
    return out


def csv_text(folder):
    buf = io.StringIO()
    cols = ["date", "player", "pos", "nhl", "owner", "slot", "app", "espn", "avg", "start_chance", "actual", "dnp", "id"]
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows(folder))
    return buf.getvalue()


def _stats(rs, key):
    """bias (projected minus actual) and mean absolute error for one projection source."""
    rs = [r for r in rs if r.get(key) is not None]
    if not rs:
        return None
    n = len(rs)
    bias = sum(r[key] - r["actual"] for r in rs) / n
    mae = sum(abs(r[key] - r["actual"]) for r in rs) / n
    return n, bias, mae


def _line(label, rs):
    a, e, v = _stats(rs, "app"), _stats(rs, "espn"), _stats(rs, "avg")
    if not a:
        return f"  {label:<14} no games yet"
    s = f"  {label:<14} {a[0]:>5} games  off by {a[2]:.2f}/game  bias {a[1]:+.2f}"
    if e:
        s += f"  | ESPN {e[2]:.2f}"
    if v:
        s += f"  | season avg {v[2]:.2f}"
    return s


def report(folder, now_ms=None):
    folder = Path(folder)
    days = _days(folder)
    if not days:
        n = len(list(folder.glob("20*.json")))
        return ("Projection tracker: nothing scored yet. " +
                (f"{n} day(s) logged; the first is scored the morning after its games." if n else
                 "Today's projections are saved by the next build before puck drop."))
    allr = rows(folder)
    last = days[-1]["date"]
    cut7 = (datetime.strptime(last, "%Y-%m-%d") - timedelta(days=6)).strftime("%Y-%m-%d")
    cut30 = (datetime.strptime(last, "%Y-%m-%d") - timedelta(days=29)).strftime("%Y-%m-%d")
    L = [f"PROJECTION TRACKER  ({days[0]['date']} to {last}, {len(days)} days)",
         "Off by = average miss in fantasy points per game (lower is better). Bias + = projected too high.",
         "Skaters count games they played; goalies count every game their team played (expected = per start x start chance).",
         "Compared with ESPN's projection and the player's season average on the same games.", ""]
    played = [r for r in allr if not (r["dnp"] and r["pos"] != "G")]
    for label, lo in (("Last 7 days", cut7), ("Last 30 days", cut30), ("Season", "")):
        rs = [r for r in played if r["date"] >= lo]
        L.append(label.upper())
        L.append(_line("All", rs))
        for g, nm in (("F", "Forwards"), ("D", "Defense"), ("G", "Goalies")):
            L.append(_line(nm, [r for r in rs if r["pos"] == g]))
        L.append("")
    L.append("BY PROJECTION (skaters, last 30 days): does a 2-point projection score about 2?")
    rs = [r for r in played if r["date"] >= cut30 and r["pos"] != "G"]
    for lo, hi in ((0, 1), (1, 1.5), (1.5, 2), (2, 2.5), (2.5, 99)):
        b = [r for r in rs if lo <= r["app"] < hi]
        if b:
            pa = sum(r["app"] for r in b) / len(b)
            ac = sum(r["actual"] for r in b) / len(b)
            L.append(f"  {('%.1f+' % lo) if hi == 99 else ('%.1f-%.1f' % (lo, hi)):<9} {len(b):>5} games  "
                     f"projected {pa:.2f}  scored {ac:.2f}  ({ac - pa:+.2f})")
    L.append("")
    sk = [r for r in allr if r["pos"] != "G" and r["date"] >= cut30]
    if sk:
        dnp = sum(1 for r in sk if r["dnp"])
        L.append(f"SKATERS WHO HAD A GAME BUT DIDN'T PLAY (last 30 days): {dnp} of {len(sk)} ({100 * dnp / len(sk):.1f}%)")
        L.append("")

    tr = [(d["date"], tid, t) for d in days for tid, t in d["teams"].items() if t.get("act") is not None]
    if tr:
        rec = [x for x in tr if x[0] >= cut30]
        if rec:
            bias = sum(t["proj"] - t["act"] for _, _, t in rec) / len(rec)
            mae = sum(abs(t["proj"] - t["act"]) for _, _, t in rec) / len(rec)
            L.append(f"TEAM DAYS (last 30 days): {len(rec)} team-days  lineup projection off by {mae:.1f} pts/day  "
                     f"bias {bias:+.1f}")
            L.append("")

    weeks = [w for w in _read(folder / "weeks.json", {}).values() if w.get("done")]
    if weeks:
        n = hit = 0
        err, brier = [], []
        for w in weeks:
            for tid, t in w["teams"].items():
                if t.get("final") is None or t.get("proj") is None:
                    continue
                err.append(t["proj"] - t["final"])
                o = w["teams"].get(str(t["opp"]))
                if o and o.get("final") is not None and t["final"] != o["final"] and t.get("win") is not None:
                    won = 1.0 if t["final"] > o["final"] else 0.0
                    brier.append((t["win"] - won) ** 2)
                    n += 1
                    hit += (t["win"] > 0.5) == (won == 1.0)
        if err:
            L.append(f"WEEKS ({len(weeks)} finished): Monday's projected final off by "
                     f"{sum(abs(e) for e in err) / len(err):.1f} pts  bias {sum(err) / len(err):+.1f}")
        if n:
            L.append(f"  favorite on Monday won {hit} of {n} ({100 * hit / n:.0f}%)  "
                     f"Brier {sum(brier) / len(brier):.3f} (0.25 = coin flip, lower is better)")
        L.append("")

    rs = sorted((r for r in played if r["date"] >= cut7), key=lambda r: -abs(r["app"] - r["actual"]))[:8]
    if rs:
        L.append("BIGGEST MISSES (last 7 days)")
        for r in rs:
            L.append(f"  {r['date']}  {r['player']:<24} {r['pos']}  projected {r['app']:.1f}  scored {r['actual']:.1f}")
    L.append("")
    L.append("Every player-game as a spreadsheet: /admin/accuracy.csv")
    return "\n".join(L)


def main(argv):
    """python accuracy.py --update OUT   (GitHub Action: after build.py, reads site/data.json + site/gamelog.json)
       python accuracy.py [FOLDER]        print the summary for a folder of day files"""
    import time
    if len(argv) > 2 and argv[1] == "--update":
        out = Path(argv[2])
        site = _read("site/data.json", None)
        if not isinstance(site, dict):
            print("projection tracker: no site/data.json")
            return 1
        res = update(out / "days", site, _read("site/gamelog.json", {}), int(time.time() * 1000))
        out.mkdir(parents=True, exist_ok=True)  # a run that logs nothing new still writes the summary
        (out / "report.md").write_text(report(out / "days").replace(
            "/admin/accuracy.csv", "tracker.csv (this branch) or /admin/accuracy.csv (live server)") + "\n", encoding="utf-8")
        (out / "tracker.csv").write_text(csv_text(out / "days"), encoding="utf-8")
        print(f"projection tracker: logged {res['logged'] or '-'}, scored {res['scored']} day(s)")
        return 0
    print(report(argv[1] if len(argv) > 1 else "data/accuracy"))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv))
