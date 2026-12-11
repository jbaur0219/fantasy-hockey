#!/usr/bin/env python3
"""Projection check, step 2 (offline, back end only): how well did the app's per-game projection predict what skaters
actually scored the next week? Uses proj_data.json.gz from tools/proj_fetch.py (the "Projection check data" workflow).

For every Monday-Sunday week and every skater, the projection is rebuilt from only the games before that Monday, the
same way the app builds it (analyze.parse_player outlook -> streams.eff_out), and compared with his real points per game
that week. Reports bias (does it run high or low, and for whom) and tests a few changes one at a time.

  python tools/proj_check.py proj_data.json.gz

Known limit: ESPN's season projection (part of the outlook) is today's, not the one ESPN showed that week, so it
knows a little about the future. Changes that lean harder on it look a bit better here than they would live.
"""
import gzip
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analyze as A   # noqa: E402
import streams as STR  # noqa: E402

ET = timezone(timedelta(hours=-5))
DAY = 86400000


def games_of(pl, season, gi, by_tp, abbr):
    out = {}
    for s in pl.get("stats") or []:
        if s.get("statSplitTypeId") != 5 or s.get("seasonId") not in (None, season):
            continue
        st = s.get("stats") or {}
        if float(st.get("30") or 0) < 1:
            continue
        tid = s.get("proTeamId") or pl.get("proTeamId")
        gid = str(s.get("externalId") or "") or by_tp.get((tid, str(s.get("scoringPeriodId"))), "")
        g = gi.get(gid) or gi.get(by_tp.get((tid, str(s.get("scoringPeriodId"))), ""))
        if not g:
            continue
        date, home, away = g
        is_home = home == tid
        out[gid] = {"d": date, "pts": float(s.get("appliedTotal") or 0), "g": float(st.get("13") or 0),
                    "sog": float(st.get("29") or 0), "toi": float(st.get("26") or 0), "a": float(st.get("14") or 0), "home": is_home,
                    "tm": tid, "opp": away if is_home else home}
    return sorted(out.values(), key=lambda r: r["d"])


def proj_ppg(pl, season):
    for s in pl.get("stats") or []:
        if s.get("id") == f"10{season}":
            gp = float((s.get("stats") or {}).get("30") or 0)
            return float(s.get("appliedTotal") or 0) / gp if gp else None
    return None


def goal_value(players):
    """League points for a skater goal, from the data (median of applied - everything-but-goals is not available, so
    compare games with and without a goal for the same player: crude but stable)."""
    diffs = []
    for p in players:
        gs = p["games"]
        w = [g["pts"] for g in gs if g["g"] == 1]
        wo = [g["pts"] for g in gs if g["g"] == 0]
        if len(w) >= 3 and len(wo) >= 5:
            diffs.append(sum(w) / len(w) - sum(wo) / len(wo))
    diffs.sort()
    return diffs[len(diffs) // 2] if diffs else 2.0


def outlook(prior_games, pj, gv, games_prior=A.GAMES_PRIOR_SKATER, shot_prior=A.SHOT_PRIOR, luck=True, assists=True,
            grp="F"):
    gp = len(prior_games)
    if not gp:
        return pj or 0.0
    applied = sum(g["pts"] for g in prior_games)
    g = sum(x["g"] for x in prior_games)
    sog = sum(x["sog"] for x in prior_games)
    if luck:
        exp_g = (g + shot_prior * A.LEAGUE_SHOOTING_PCT) / (sog + shot_prior) * sog if sog or g else 0
        base = (applied - gv * (g - exp_g)) / gp
        if assists:                                   # lucky assists (analyze.assist_luck); assists are 1 pt here
            base -= A.assist_luck(sum(x["a"] for x in prior_games), sum(x["toi"] for x in prior_games), gp, grp) / gp
    else:
        base = applied / gp
    if pj is None:
        return base
    return (gp * base + games_prior * pj) / (gp + games_prior)


def eff(prior_games, out, t0, form_w=STR.FORM_WEIGHT):
    gp = len(prior_games)
    if gp < STR.MIN_GP:
        return out
    ppg = sum(g["pts"] for g in prior_games) / gp
    rec = [g["pts"] for g in prior_games if g["d"] >= t0 - 15 * DAY]
    form = 0.5 * ppg + 0.5 * (sum(rec) / len(rec)) if len(rec) >= STR.REC_GP else ppg
    return (1 - form_w) * out + form_w * form


def weeks(players):
    d0 = min(g["d"] for p in players for g in p["games"])
    d1 = max(g["d"] for p in players for g in p["games"])
    dt = datetime.fromtimestamp(d0 / 1000, ET).replace(hour=0, minute=0, second=0, microsecond=0)
    dt -= timedelta(days=dt.weekday())
    out = []
    while dt.timestamp() * 1000 <= d1:
        out.append(int(dt.timestamp() * 1000))
        dt += timedelta(days=7)
    return out[2:]                                   # skip the first two weeks: too little data before them


def rows(players, gv, **kw):
    """One row per (player, week with games): projection from games before Monday, actual that week."""
    fw = kw.pop("form_w", STR.FORM_WEIGHT)
    out = []
    for t0 in weeks(players):
        for p in players:
            prior = [g for g in p["games"] if g["d"] < t0]
            wk = [g for g in p["games"] if t0 <= g["d"] < t0 + 7 * DAY]
            if not wk or len(prior) < 3:
                continue
            o = outlook(prior, p["pj"], gv, grp=p["grp"], **kw)
            e = eff(prior, o, t0, fw)
            out.append({"t0": t0, "p": p, "proj": e, "act": sum(g["pts"] for g in wk) / len(wk), "n": len(wk),
                        "wk": wk, "prior": prior, "own": p["own"] or 0, "grp": p["grp"]})
    return out


def err(rs):
    n = sum(r["n"] for r in rs)
    mse = sum(r["n"] * (r["act"] - r["proj"]) ** 2 for r in rs) / n
    bias = sum(r["n"] * (r["act"] - r["proj"]) for r in rs) / n
    return mse, bias, n


def bucket_table(rs, key, edges, label):
    lines = [f"| {label} | games | projected | actual | actual - projected |", "|---|---|---|---|---|"]
    for lo, hi in zip(edges, edges[1:]):
        b = [r for r in rs if lo <= key(r) < hi]
        if not b:
            continue
        n = sum(r["n"] for r in b)
        pj = sum(r["n"] * r["proj"] for r in b) / n
        ac = sum(r["n"] * r["act"] for r in b) / n
        se = math.sqrt(sum(r["n"] * (r["act"] - r["proj"] - (ac - pj)) ** 2 for r in b) / n / max(1, len(b)))
        lines.append(f"| {lo}-{hi} | {n} | {pj:.2f} | {ac:.2f} | {ac - pj:+.2f} (±{1.64 * se:.2f}) |")
    return "\n".join(lines)


def game_ratio(rs, pick):
    """Per game: actual / projected for games where pick(game, row) is True vs False."""
    a = [0.0, 0.0, 0]
    b = [0.0, 0.0, 0]
    for r in rs:
        for g in r["wk"]:
            t = a if pick(g, r) else b
            t[0] += g["pts"]
            t[1] += r["proj"]
            t[2] += 1
    return (a[0] / a[1] if a[1] else 0, a[2]), (b[0] / b[1] if b[1] else 0, b[2])


def load(path):
    with gzip.open(path, "rt") as f:
        d = json.load(f)
    season = d["season"]
    gi, abbr, by_tp = __import__("gamelog").game_index(d["schedules"])
    own = {int(k): v for k, v in (d.get("own") or {}).items()}
    players = []
    for pl in d["players"]:
        pos = A.POS.get(pl.get("defaultPositionId"), "?")
        if pos == "G":
            continue
        gs = games_of(pl, season, gi, by_tp, abbr)
        if len(gs) < 5:
            continue
        players.append({"id": pl["id"], "n": pl.get("fullName"), "grp": "D" if pos == "D" else "F", "games": gs,
                        "pj": proj_ppg(pl, season), "own": own.get(pl["id"])})
    return players, abbr


def b2b(players):
    """Mark each game that is his team's second night in a row."""
    for p in players:
        prev = None
        for g in p["games"]:
            g["b2b"] = prev is not None and 0 < g["d"] - prev < 1.5 * DAY
            prev = g["d"]


def opp_index(players, rs):
    """Point-in-time: how many fantasy points per game skaters scored against each team before that Monday, relative
    to the league (1.0 = average). Attached to each game as g['oi']."""
    allg = sorted(((g["d"], g["opp"], g["pts"]) for p in players for g in p["games"]))
    for r in rs:
        pass
    cache = {}
    for r in rs:
        t0 = r["t0"]
        if t0 not in cache:
            tot, cnt = defaultdict(float), defaultdict(int)
            for d, o, pts in allg:
                if d >= t0:
                    break
                tot[o] += pts
                cnt[o] += 1
            lg = sum(tot.values()) / max(1, sum(cnt.values()))
            cache[t0] = {o: (tot[o] / cnt[o]) / lg for o in tot if cnt[o] >= 60}
        for g in r["wk"]:
            g["oi"] = cache[t0].get(g["opp"], 1.0)


STANDINGS = {}


def stand_at(t0):
    """Standings as of the Monday on or before t0."""
    day = datetime.fromtimestamp(t0 / 1000, ET).date()
    keys = sorted(k for k in STANDINGS if k <= day.isoformat())
    return {k: v for k, v in (STANDINGS[keys[-1]] if keys else {}).items() if v.get("pct") is not None and v.get("gp")}


def per_game_tests(rs, abbr, standings):
    import dashboard as D
    games = []
    for r in rs:
        st = stand_at(r["t0"])
        for g in r["wk"]:
            m, _ = STR._mult(abbr.get(g["tm"], "?"), abbr.get(g["opp"], "?"), g["home"], st)
            games.append((g["pts"], r["proj"], m, g["b2b"], g["grp"] if "grp" in g else r["grp"]))

    def mse(fn):
        return sum((a - fn(p, m, b)) ** 2 for a, p, m, b, _ in games) / len(games)

    base = mse(lambda p, m, b: p)
    out = [f"- projection alone: {base:.4f}"]
    for sc in (0.0, 0.25, 0.5, 0.75, 1.0, 1.25):
        e = mse(lambda p, m, b, sc=sc: p * (1 + sc * (m - 1)))
        out.append(f"- opponent factor x{sc} (app = x1.0): {e:.4f} ({e - base:+.4f})")
    for bf in (1.0, 0.97, 0.95, 0.93):
        e = mse(lambda p, m, b, bf=bf: p * m * (bf if b else 1))
        out.append(f"- app opponent factor + back-to-back x{bf}: {e:.4f} ({e - base:+.4f})")
    # shrink toward the group average: is the projection too spread out?
    mu = {grp: sum(p for _, p, _, _, gg in games if gg == grp) / max(1, sum(1 for *_, gg in games if gg == grp))
          for grp in "FD"}
    for k in (1.0, 0.9, 0.85, 0.8, 0.7):
        e = sum((a - (mu[gg] + k * (p - mu[gg])) * m) ** 2 for a, p, m, b, gg in games) / len(games)
        out.append(f"- app factor + spread x{k} toward the F/D average (app = 1.0): {e:.4f} ({e - base:+.4f})")
    return out


def main(path):
    players, abbr = load(path)
    with gzip.open(path, "rt") as f:
        STANDINGS.update(json.load(f).get("standings") or {})
    b2b(players)
    gv = goal_value(players)
    base = rows(players, gv)
    mse0, bias0, n0 = err(base)
    out = [f"# Projection check ({len(players)} skaters, {n0} games, {len(weeks(players))} weeks; goal = {gv:.2f} pts)",
           "", f"App today: error {mse0:.3f} per game (mean squared), bias {bias0:+.3f} (actual - projected).", ""]
    out += ["## By projection", bucket_table(base, lambda r: r["proj"], [0, 1, 1.5, 2, 2.5, 3, 4, 9], "Projected/g"), ""]
    out += ["## By ownership", bucket_table(base, lambda r: r["own"], [0, 5, 20, 50, 80, 101], "% owned"), ""]
    for grp in "FD":
        m, b, n = err([r for r in base if r["grp"] == grp])
        out.append(f"{grp}: bias {b:+.3f} over {n} games")
    out += ["", "## One change at a time (error, lower is better; bias)"]
    tests = [("app today", {}),
             ("no luck adjustment", {"luck": False}),
             ("no assist luck adjustment", {"assists": False}),
             ("shot prior 40", {"shot_prior": 40}), ("shot prior 160", {"shot_prior": 160}),
             ("ESPN projection weight 8 games", {"games_prior": 8}),
             ("ESPN projection weight 25 games", {"games_prior": 25}),
             ("ESPN projection weight 40 games", {"games_prior": 40}),
             ("form weight 0", {"form_w": 0.0}), ("form weight 0.1", {"form_w": 0.1}),
             ("form weight 0.3", {"form_w": 0.3})]
    for name, kw in tests:
        m, b, n = err(rows(players, gv, **kw))
        out.append(f"- {name}: {m:.4f} ({m - mse0:+.4f}), bias {b:+.3f}")
    out += ["", "## Game situations (actual / projected per game)"]
    (h, nh), (a, na) = game_ratio(base, lambda g, r: g["home"])
    out.append(f"- home {h:.3f} ({nh} games) vs away {a:.3f} ({na})   (app: +2% / -2% inside its opponent factor)")
    (x, nx), (y, ny) = game_ratio(base, lambda g, r: g["b2b"])
    out.append(f"- second night of a back-to-back {x:.3f} ({nx}) vs other games {y:.3f} ({ny})   (app: no adjustment)")
    opp_index(players, base)
    for lo, hi in ((0, 0.9), (0.9, 0.97), (0.97, 1.03), (1.03, 1.1), (1.1, 9)):
        (x, nx), _ = game_ratio(base, lambda g, r: lo <= g.get("oi", 1) < hi)
        out.append(f"- opponent allowed {lo}-{hi}x league fantasy pts before that week: {x:.3f} ({nx} games)")
    out += ["", "## Per-game factors, tested on top of the projection (error per game, lower is better)"]
    out += per_game_tests(base, abbr, STANDINGS)
    txt = "\n".join(out)
    print(txt)
    return txt


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "proj_data.json.gz")
