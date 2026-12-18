#!/usr/bin/env python3
"""
PLAYOFFS PLANNER (READ-ONLY, roadmap #7): which players to trade for and which to trade away before the trade
deadline, based on how many NHL games each team plays in YOUR league's playoff weeks.

The user's rule (2026-11-27): never push playoff pickups early in the season. So this is built and published on every
build, but the app only shows it from Feb 1 of the season's last year until the league's trade deadline (`show_from`,
`until`); after the deadline no trade can be made, and the weekly plan covers each playoff week on its own. Nothing
here touches the weekly plan.

Everything comes from the league's own ESPN settings (mSettings), nothing is hard-coded:
  scheduleSettings.matchupPeriodCount     regular-season matchups (24 in this league)
  scheduleSettings.matchupPeriods         {matchup: [NHL weeks]}; the matchups after the regular season are the playoffs
  scheduleSettings.playoffTeamCount       teams that make it (7 -> 3 rounds, the top seed gets a bye)
  tradeSettings.deadlineDate              trade deadline (ms; this league: Fri Feb 26, 2027)
  teams[].playoffSeed                     where each team stands now
Dates come from the NHL schedule (proTeamSchedules_wl): the current matchup's first day plus each later matchup's length
(7 days per NHL week it maps to), the same way the rest of the app counts matchup days.

Value (the same simple estimate the Trade lab uses): a player's points per game with hot and cold streaks taken out
(longterm.true_pg; goalies x start chance) times his team's games in the playoff weeks. The schedule edge is that
minus the same player on a team with an average playoff schedule, so it shows what the calendar alone adds or costs.
  sell  your players (healthy, good enough to start) whose schedule costs EDGE+ points and GAP+ games: swap them for
        an equal player with more games while they still have normal value.
  buy   other managers' players good enough to start for you whose schedule adds EDGE+ points and GAP+ games; players on a
        manager's trading block are flagged.
  hold  your best schedules, so the Trade finder doesn't talk you out of them.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import analyze as A
import longterm as LT

ET = ZoneInfo("America/New_York")
EDGE = 1.5            # points over the playoffs the schedule must add or cost to make a list
GAP = 1.0             # ... and at least this many games more or fewer than an average team (9 vs 9.9 is noise)
TOP_SELL, TOP_BUY, TOP_HOLD = 3, 5, 3
START_SHARE = 0.75    # "good enough to start": at least this many of your players at his position are no better


def _et_date(ms):
    return datetime.fromtimestamp(ms / 1000, ET).date()


def sp_dates(games):
    """{scoring period: date} anchor from the NHL schedule: (sp, Eastern date of its first game) for the earliest day
    with a game. Every scoring period is one calendar day, so any other day is that date plus the difference."""
    best = None
    for per_team in games.values():
        for sp, lst in per_team.items():
            for g in lst or []:
                if g.get("date"):
                    k = (int(sp), g["date"])
                    if best is None or k < best:
                        best = k
    if best is None:
        return None
    return best[0], _et_date(best[1])


def current_start(league, fallback=None):
    """First scoring period of the current matchup: the lowest day ESPN has points for in it (dashboard does the same)."""
    mp = (league.get("status") or {}).get("currentMatchupPeriod")
    keys = [int(k) for m in league.get("schedule") or [] if m.get("matchupPeriodId") == mp
            for side in ((m.get("home") or {}), (m.get("away") or {}))
            for k in (side.get("pointsByScoringPeriod") or {})]
    return mp, (min(keys) if keys else fallback)


def playoff_weeks(league, start_sp=None):
    """[{mp, sp0, days}] for each playoff matchup, from the league's own settings. None if the league has no playoffs
    or the settings can't be read."""
    ss = (league.get("settings") or {}).get("scheduleSettings") or {}
    reg = ss.get("matchupPeriodCount")
    periods = {int(k): max(1, len(v or [1])) for k, v in (ss.get("matchupPeriods") or {}).items()}
    if not reg or not periods:
        return None
    po = sorted(mp for mp in periods if mp > reg)
    if not po:
        return None
    mp_now, sp_now = current_start(league, start_sp)
    if not mp_now or sp_now is None:
        return None
    out = []
    for mp in po:
        if mp < mp_now:
            continue
        sp0 = sp_now + sum(7 * periods.get(m, 1) for m in range(mp_now, mp))
        out.append({"mp": mp, "sp0": sp0, "days": 7 * periods[mp]})
    return out or None


def window_days(league, games, now_ms, season=None, sp_now=None):
    """Every scoring period of the playoff weeks while the long-term cost should count them: from Feb 1 (Eastern) of
    the season's last year until the playoffs start. [] otherwise (the user's rule: nothing about the playoffs before
    February), or when the league has no playoffs / can't be read."""
    weeks = playoff_weeks(league)
    if not weeks:
        return []
    yr = season or _et_date(now_ms).year
    if _et_date(now_ms).isoformat() < f"{yr}-02-01":
        return []
    if sp_now is not None and sp_now >= weeks[0]["sp0"]:
        return []
    return [d for w in weeks for d in range(w["sp0"], w["sp0"] + w["days"])]


def rounds_and_byes(n_teams):
    r = 1
    while 2 ** r < n_teams:
        r += 1
    return r, (2 ** r - n_teams if n_teams > 1 else 0)


def team_games(games, abbr, weeks):
    """{NHL team abbrev: [games in each playoff week]}."""
    out = {}
    for tid, per in games.items():
        ab = abbr.get(tid)
        if not ab or ab == "FA" or tid in (0, None):
            continue
        out[ab] = [sum(len(per.get(str(s)) or []) for s in range(w["sp0"], w["sp0"] + w["days"])) for w in weeks]
    return {k: v for k, v in out.items() if any(v)} or out


def _healthy(p):
    return p.get("inj") not in A.BAD_INJURY and p.get("slot") != "IR" and p.get("ret") != "season"


def _pg(p):
    return LT.true_pg(p)


def _bar(players):
    """Per-game value a player needs to start for you, by group: the value at START_SHARE of your roster's depth
    (e.g. with 13 healthy forwards, about your 10th best)."""
    bar = {}
    for g in ("F", "D", "G"):
        vals = sorted((_pg(p) for p in players if p.get("grp") == g and _healthy(p)), reverse=True)
        if vals:
            bar[g] = vals[min(len(vals) - 1, int(len(vals) * START_SHARE))]
    return bar


def _row(p, gm, avg, owner=None, block=False):
    g = gm.get(p.get("tm")) or [0] * len(avg)
    pg = _pg(p)
    tot, avt = sum(g), sum(avg)
    r = {"id": p["id"], "n": p["n"], "pos": p.get("pos"), "grp": p.get("grp"), "tm": p.get("tm"), "g": g,
         "gt": tot, "pg": round(pg, 2), "pts": round(pg * tot, 1), "edge": round(pg * (tot - avt), 1)}
    if owner is not None:
        r["team"] = owner
    if block:
        r["block"] = 1
    return r


def season_weeks(league, games, abbr, start_sp=None):
    """Every matchup week from next week to the end of the league's playoffs, with each NHL team's games in it, for the
    Trade lab's week-by-week chart (help levels, 2026-12-18: Scout gets "both sides charted week by week"):
    {"w": [[matchup, first day (ISO), playoff 0/1], ...], "t": {team: [games a week]}}. None if it can't be read."""
    ss = (league.get("settings") or {}).get("scheduleSettings") or {}
    reg = ss.get("matchupPeriodCount")
    periods = {int(k): max(1, len(v or [1])) for k, v in (ss.get("matchupPeriods") or {}).items()}
    mp_now, sp_now = current_start(league, start_sp)
    anchor = sp_dates(games)
    if not reg or not periods or not mp_now or sp_now is None or not anchor:
        return None
    a_sp, a_date = anchor
    weeks, sp0 = [], sp_now + 7 * periods.get(mp_now, 1)
    for mp in sorted(m for m in periods if m > mp_now):
        days = 7 * periods[mp]
        weeks.append({"mp": mp, "sp0": sp0, "days": days, "po": int(mp > reg)})
        sp0 += days
    if not weeks:
        return None
    gm = team_games(games, abbr, weeks)
    return {"w": [[w["mp"], (a_date + timedelta(days=w["sp0"] - a_sp)).isoformat(), w["po"]] for w in weeks],
            "t": gm}


def build(league, site_data, games, abbr, now_ms, me, start_sp=None, season=None):
    """The page data for the planner, or None when the league has no playoffs left to plan for."""
    weeks = playoff_weeks(league, start_sp)
    if not weeks:
        return None
    anchor = sp_dates(games)
    if not anchor:
        return None
    a_sp, a_date = anchor
    for w in weeks:
        d0 = a_date + timedelta(days=w["sp0"] - a_sp)
        w["d0"], w["d1"] = d0.isoformat(), (d0 + timedelta(days=w["days"] - 1)).isoformat()

    gm = team_games(games, abbr, weeks)
    n = len(gm) or 1
    avg = [round(sum(v[i] for v in gm.values()) / n, 2) for i in range(len(weeks))]

    ss = (league.get("settings") or {}).get("scheduleSettings") or {}
    spots = ss.get("playoffTeamCount")
    lteams = league.get("teams") or []
    rounds, byes = rounds_and_byes(spots or 0)
    seed = next((t.get("playoffSeed") for t in lteams if t.get("id") == me), None)
    seeds = {str(t["id"]): t["playoffSeed"] for t in lteams if t.get("id") is not None and t.get("playoffSeed")}

    dl = ((league.get("settings") or {}).get("tradeSettings") or {}).get("deadlineDate")
    dl = dl if isinstance(dl, (int, float)) and dl > 0 else None
    yr = season or _et_date(now_ms).year
    show_from = f"{yr}-02-01"
    until = _et_date(dl).isoformat() if dl else weeks[0]["d0"]

    teams = site_data.get("teams") or []
    mine = next((t for t in teams if t.get("me")), None)
    my_players = (mine or {}).get("players") or site_data.get("mine") or []
    bar = _bar(my_players)

    rows_mine = [_row(p, gm, avg) for p in my_players if _healthy(p) and _pg(p) >= bar.get(p.get("grp"), 0)]
    avt = sum(avg)
    light = lambda r: r["edge"] <= -EDGE and r["gt"] <= avt - GAP
    heavy = lambda r: r["edge"] >= EDGE and r["gt"] >= avt + GAP
    sell = sorted((r for r in rows_mine if light(r)), key=lambda r: r["edge"])[:TOP_SELL]
    hold = sorted((r for r in rows_mine if heavy(r)), key=lambda r: -r["edge"])[:TOP_HOLD]

    buy = []
    for t in teams:
        if t.get("me"):
            continue
        blk = set(t.get("block") or [])
        for p in t.get("players") or []:
            if not _healthy(p) or _pg(p) < bar.get(p.get("grp"), 99):
                continue
            r = _row(p, gm, avg, owner=t.get("id"), block=p["id"] in blk)
            if heavy(r):
                buy.append(r)
    buy.sort(key=lambda r: (-r["edge"], -r["pts"]))
    buy = buy[:TOP_BUY]

    return {"weeks": [{"mp": w["mp"], "d0": w["d0"], "d1": w["d1"], "days": w["days"]} for w in weeks],
            "avg": avg, "teams": gm, "spots": spots, "n": len(lteams), "rounds": rounds, "byes": byes, "seed": seed,
            "seeds": seeds,
            "deadline": dl, "from": show_from, "until": until,
            "sell": sell, "buy": buy, "hold": hold}


def summary(p):
    if not p:
        return "playoffs planner: no playoff weeks found"
    w = p["weeks"]
    best = sorted(p["teams"].items(), key=lambda kv: -sum(kv[1]))[:3]
    return (f"playoffs planner: weeks {w[0]['mp']}-{w[-1]['mp']} ({w[0]['d0']} to {w[-1]['d1']}), "
            f"avg {sum(p['avg']):.1f} games; best {', '.join(f'{k} {sum(v)}' for k, v in best)}; "
            f"sell {len(p['sell'])}, buy {len(p['buy'])}, hold {len(p['hold'])}; shown {p['from']} to {p['until']}")
