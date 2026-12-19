#!/usr/bin/env python3
"""
SCHEDULE EDGE (READ-ONLY): the weekly "who plays how much, against whom" matrix, per NHL team, with the best free
agent skaters on each team. Two windows: the rest of this matchup week, and next week (when the schedule is out).

Per team: games, home games, each opponent (with weak/avg/strong tag, and ob=1 when that opponent played the night
before), and an edge score = sum over the games of the
same opponent/home multiplier the planner uses (so 3 easy games beat 3 average ones, and 4 games beat 3).
Never fails the build: any problem just skips the card.
"""
from datetime import datetime

import analyze as A
import dashboard as D
import league as L
import roles as R
import streams as STR


def _nights(players, games, sp, ndays):
    """Each night of the window for one fantasy roster: [skaters who start, open skater spots, skaters left on the bench],
    filling this league's F / D / UTIL spots from the healthy skaters whose NHL team plays (scout._fill's rule).
    Scout's heatmap shows yours next to your opponent's (user, 2026-12-18, picked the Heat grid)."""
    import scout as SC
    out = []
    ok = [p for p in players if A.slot_name(p["slot"]) != "IR" and p["injury"] not in A.BAD_INJURY and p["group"] != "G"]
    for i in range(ndays):
        nf = sum(1 for p in ok if p["group"] == "F" and games.get(p["team_id"], {}).get(str(sp + i)))
        nd = sum(1 for p in ok if p["group"] == "D" and games.get(p["team_id"], {}).get(str(sp + i)))
        st, op, _, _, _ = SC._fill(nf, nd, 0, L.SLOTS)
        out.append([st, op, nf + nd - st])
    return out


def _rosters(data, season, abbr):
    return {t.get("id"): D.roster_players(t, season, abbr) for t in data["roster"].get("teams", [])}


def _opp_in(league, my_id, mp):
    """Your opponent's team id in matchup period mp (None for a bye or a league with no head-to-head)."""
    for m in league.get("schedule", []):
        if m.get("matchupPeriodId") != mp or not isinstance(m.get("home"), dict) or not isinstance(m.get("away"), dict):
            continue
        h, a = m["home"].get("teamId"), m["away"].get("teamId")
        if my_id in (h, a):
            return a if h == my_id else h
    return None


def _why_not(p):
    """Why a team's best free agent isn't worth a move, in a few words ("third pair", "hurt", "off the lines")."""
    if p.get("inj") == "SUSPENSION":
        return "suspended"
    if p.get("inj") in A.BAD_INJURY:
        return "hurt"
    if p.get("rl") in (None, "Off lines", "Not listed"):
        return "off the lines"
    t = R.TIER.get(p.get("ev"))
    if not t:
        return "not in a set role"
    return t + (", PP2" if (p.get("ppu") or 0) == 2 else "")


def _window(data, standings, sp, ndays, fas, label, first_day, nights=None):
    abbr, games = D.schedule_maps(data["schedules"])
    if not any(gl.get(str(sp + i)) for gl in games.values() for i in range(ndays)):
        return None
    clock = D.day_clock_games(games, sp, ndays, 0)
    best, rest = {}, {}
    for p in fas:
        if p["grp"] == "G":
            continue
        (best if STR.add_ok(p) else rest).setdefault(p["tm"], []).append(p)
    rows = []
    for tid, ab in abbr.items():
        gl_total, home_n, edge, opps = 0, 0, 0.0, []
        for i in range(ndays):
            for g in games.get(tid, {}).get(str(sp + i), [])[:1]:
                home = g.get("homeProTeamId") == tid
                otid = g.get("awayProTeamId") if home else g.get("homeProTeamId")
                opp = abbr.get(otid, "?")
                m, tag = STR._mult(ab, opp, home, standings)
                gl_total += 1
                home_n += 1 if home else 0
                edge += m
                o = {"d": clock["labels"][i].split()[0], "o": opp, "h": 1 if home else 0, "t": tag}
                # the opponent played the night before (second night of its back-to-back): it usually starts its
                # backup goalie, a softer game for your players. Checked against the full schedule, so the day
                # before the window counts too.
                if games.get(otid, {}).get(str(sp + i - 1)):
                    o["ob"] = 1
                opps.append(o)
        if not gl_total:
            continue
        fa = sorted(best.get(ab, []), key=lambda p: -(p["out"] or 0))[:2]
        rows.append({"tm": ab, "g": gl_total, "home": home_n, "edge": round(edge, 2), "opps": opps,
                     "fa": [{"id": p["id"], "n": p["n"], "pos": p["pos"], "o": round(p["out"] or 0, 1),
                             "w": 1 if p.get("st") == "WAIVERS" else 0} for p in fa]})
        if not fa:
            # no add worth a move on this team: say why with the best skaters left (user, 2026-12-18, VGK row did nothing)
            left = sorted(rest.get(ab, []), key=lambda p: -(p["out"] or 0))[:2]
            rows[-1]["fx"] = [{"id": p["id"], "n": p["n"], "why": _why_not(p)} for p in left]
    rows.sort(key=lambda r: (-r["edge"], r["tm"]))
    out = {"label": label, "first": first_day, "days": [l.split()[0] for l in clock["labels"]],
           "dates": clock.get("dates", []), "rows": rows,
           # NHL games each night (the off nights, when few teams play, are the streaming edge)
           "nhl": [sum(1 for gl in games.values() if gl.get(str(sp + i))) // 2 for i in range(ndays)]}
    if nights:
        mine, opp, oname = nights
        if mine is not None:
            out["me"] = _nights(mine, games, sp, ndays)
        if opp is not None:
            out["op"] = _nights(opp, games, sp, ndays)
            out["opn"] = oname
    return out


def build(cfg, data, league, standings, now_ms, site_data):
    m = site_data.get("matchup")
    if not m:
        return None
    sp = data["roster"].get("scoringPeriodId", 1)
    left = max(1, min(int(m["days_left"]), D.MAX_DAYS))
    # ESPN's scoring period can still be yesterday's (it rolls over late, user 2026-12-17: Thursday morning the grid
    # still showed Wednesday). The rest of this week starts today: drop the days whose Eastern date has passed.
    _, games = D.schedule_maps(data["schedules"])
    today = datetime.fromtimestamp(now_ms / 1000, D.et_zone()).date().isoformat()
    past = sum(1 for d in D.day_clock_games(games, sp, left, now_ms)["dates"] if d < today)
    past = min(past, left - 1)
    # your skaters and your opponent's, night by night (Scout's heatmap); never stops the table if it can't be read
    n1 = n2 = None
    try:
        abbr, _ = D.schedule_maps(data["schedules"])
        ros = _rosters(data, cfg["season"], abbr)
        me = ros.get(cfg["team"])
        mp = (league.get("status") or {}).get("currentMatchupPeriod")
        o1, o2 = m.get("opp_id"), _opp_in(league, cfg["team"], (mp or 0) + 1)
        name = lambda tid: D.team_label(next((t for t in league.get("teams", []) if t.get("id") == tid), {})) if tid else None
        n1 = (me, ros.get(o1), m.get("opp_name") or name(o1))
        n2 = (me, ros.get(o2), name(o2))
    except Exception as e:
        print(f"  schedule nights skipped ({type(e).__name__}: {e})")
    out = []
    w1 = _window(data, standings, sp + past, left - past, site_data["fas"], "Rest of this week", "", n1)
    if w1:
        out.append(w1)
    w2 = _window(data, standings, sp + left, 7, site_data["fas"], "Next week", "", n2)
    if w2:
        out.append(w2)
    return out or None
