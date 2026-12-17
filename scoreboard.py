#!/usr/bin/env python3
"""
LEAGUE SCOREBOARD (READ-ONLY): every matchup in the league this week, for the Matchups tab.

For each matchup: both teams' points so far, their points on each day, the projected final and the win chance
(same model as your own matchup on Today), and how many player-games each side has left. Also tonight's NHL game for
every team, so the page can show who plays tonight on each roster. If ESPN sends per-player points for today or this
week (rosterForCurrentScoringPeriod / rosterForMatchupPeriod), those are passed on too; the page works without them.

  {"mp": 7, "sp0": ESPN scoring period of the first day, "dates": ["2026-11-16", ...], "labels": ["Mon Nov 16", ...], "today": 4,
   "games": [{"a": team id, "b": team id, "as": pts, "bs": pts, "ap": proj, "bp": proj, "pa": win chance of a,
              "ad": [pts per day], "bd": [...], "al": games left a, "bl": games left b}],
   "tn": {"EDM": [puck drop ms, "CAR", 0 = away / 1 = home]},
   "ws": {"EDM": [[puck drop ms, "CAR", 0/1] or 0, ...]}    every team's game on each day of the matchup (0 = no game)
   "pt": {player id: points today}, "pw": {player id: points this week},
   "dp": {day index: {team id: [[player id, slot, points, name, "POS", "TM"], ...]}},   each past day's real lineup
   "fl": {day index: {player id: slot}},      your own lineup today and on each later day (ESPN keeps one per day)
   "fa": {day index: {team id: {player id: slot}}}}   every team's lineup today and on each later day (matchup sheet)
slot is F / D / G / UTIL (counted) or BN / IR (did not count). A player is listed when he scored or was in the lineup.
"""
import math

import analyze as A
import dashboard as D
import league as L


def _r1(x):
    return round(float(x or 0), 1)


def _player_pts(side, key):
    out = {}
    for e in ((side.get(key) or {}).get("entries") or []):
        pid = e.get("playerId")
        pe = e.get("playerPoolEntry") or {}
        v = pe.get("appliedStatTotal")
        if pid is not None and v is not None:
            out[str(pid)] = _r1(v)
    return out


def _entry_row(e, season, abbr):
    """[player id, slot, points, name, position, team] for one roster entry of one past day, or None."""
    pe = e.get("playerPoolEntry") or {}
    pl = pe.get("player") or {}
    pid = e.get("playerId", pl.get("id"))
    if pid is None:
        return None
    slot = A.slot_name(e.get("lineupSlotId"))
    v = pe.get("appliedStatTotal")
    pts = _r1(v)
    if not pts and slot in ("BN", "IR"):
        return None                                  # sat on the bench and scored nothing: not worth listing
    q = A.parse_player(pl, season, slot=slot) if pl else {"name": "?", "pos": "?", "team_id": None}
    return [pid, slot, pts, q.get("name", "?"), q.get("pos", "?"), abbr.get(q.get("team_id"), "?")]


def past_lineups(cfg, league, mp, start, today, abbr, fetch=None):
    """Each finished day of this matchup week: every team's real lineup that day (who was in a counting slot, who was
    on the bench) and what each player scored. One ESPN request per day. A day that cannot be read is left out and the
    page falls back to game logs for it."""
    fetch = fetch or A.espn_get
    base = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{cfg['season']}/segments/0/leagues/{cfg['league']}"
    out = {}
    for i in range(0, today):
        try:
            js = fetch(base, cfg["cookies"], params=[("view", "mMatchup"), ("view", "mMatchupScore"), ("scoringPeriodId", start + i)])
        except (Exception, SystemExit) as e:         # an extra: one bad day never breaks the build
            print(f"  lineup for day {i + 1} skipped ({type(e).__name__}: {e})")
            continue
        day = {}
        for m in (js.get("schedule") or []):
            if m.get("matchupPeriodId") != mp:
                continue
            for side in (m.get("home") or {}, m.get("away") or {}):
                ents = (side.get("rosterForCurrentScoringPeriod") or {}).get("entries") or []
                rows = [r for r in (_entry_row(e, cfg["season"], abbr) for e in ents) if r]
                if side.get("teamId") is not None and ents:
                    day[str(side["teamId"])] = rows
        if day:
            out[str(i)] = day
    return out


def future_lineups(cfg, start, today, length, fetch=None, every=False, keep=None, pos=None):
    """Lineups on today and each later day of this matchup. ESPN keeps a separate lineup for every day (you can set
    Wednesday's on Monday), so the current roster's slots are only right for the current day. One ESPN request per day
    (the same view ESPN's own roster page loads when you move to another date).
    every=False: your own lineup, {day index: {player id: "F" | "D" | "UTIL" | "G" | "BN" | "IR"}}.
    every=True: every team in the league, {day index: {team id: {player id: slot}}}, so the matchup sheet can show who
    each side has playing on a later day. A day (or team) that cannot be read is left out, and the page then says it is
    showing the current lineup for that day (and the Roster tab gives no lineup fixes for it).
    keep: a dict to fill with {team id: {player id: roster entry}} for every player seen on any day, so players who are
    only on a later day's lineup (added after a lock, or a lag in ESPN's current day) can still be shown.
    pos: a dict to fill with {day index: {team id: {player id: "C" | "LW" | "RW"}}} for players in a separate C / LW / RW
    spot (those spots are "F" in the lineup above), so lineup tips can respect them."""
    fetch = fetch or A.espn_get
    base = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{cfg['season']}/segments/0/leagues/{cfg['league']}"
    me = cfg["team"]
    out = {}
    for i in range(max(0, today), length):
        params = [("view", "mRoster"), ("scoringPeriodId", start + i)]
        if not every:
            params.insert(1, ("forTeamId", me))
        try:
            js = fetch(base, cfg["cookies"], params=params)
        except (Exception, SystemExit) as e:         # an extra: one bad day never breaks the build
            print(f"  lineups for day {i + 1} skipped ({type(e).__name__}: {e})")
            continue
        teams = {}
        for t in (js.get("teams") or []):
            if t.get("id") is None or (not every and t.get("id") != me):
                continue
            day = {}
            for e in ((t.get("roster") or {}).get("entries") or []):
                pid = e.get("playerId")
                if pid is not None and e.get("lineupSlotId") is not None:
                    day[str(pid)] = A.slot_name(e.get("lineupSlotId"))
                    if pos is not None and e.get("lineupSlotId") in A.POS_SLOT:
                        pos.setdefault(str(i), {}).setdefault(str(t["id"]), {})[str(pid)] = A.POS_SLOT[e["lineupSlotId"]]
                    if keep is not None and (e.get("playerPoolEntry") or {}).get("player"):
                        keep.setdefault(t["id"], {})[pid] = e
            if day:
                teams[str(t["id"])] = day
        if every:
            if teams:
                out[str(i)] = teams
        elif str(me) in teams:
            out[str(i)] = teams[str(me)]
    return out


def tonight(data, sp):
    abbr, games = D.schedule_maps(data["schedules"])
    tn = {}
    for tid, gl in games.items():
        for g in gl.get(str(sp), []):
            if not g.get("date"):
                continue
            home = g.get("homeProTeamId") == tid
            opp = g.get("awayProTeamId") if home else g.get("homeProTeamId")
            tn[abbr.get(tid, "?")] = [g["date"], abbr.get(opp, "?"), 1 if home else 0]
            break
    return tn


def week_games(games, abbr, start, end):
    """Each NHL team's game on every day of the matchup, for the Roster tab's day view: [ms, opponent, home] or 0."""
    ws = {}
    for tid, by in games.items():
        ab = abbr.get(tid, "?")
        if ab == "?" or ab == "FA":
            continue
        row = []
        for s in range(start, end + 1):
            gl = [g for g in by.get(str(s), []) if g.get("date")]
            if gl:
                g = gl[0]
                home = g.get("homeProTeamId") == tid
                opp = g.get("awayProTeamId") if home else g.get("homeProTeamId")
                row.append([g["date"], abbr.get(opp, "?"), 1 if home else 0])
            else:
                row.append(0)
        ws[ab] = row
    return ws


def build(cfg, data, league, standings, now_ms):
    season = cfg["season"]
    abbr, games = D.schedule_maps(data["schedules"])
    sp = data["roster"].get("scoringPeriodId", 1)
    mp = (league.get("status") or {}).get("currentMatchupPeriod")
    rosters = {t.get("id"): D.roster_players(t, season, abbr) for t in data["roster"].get("teams", [])}
    cur = [m for m in league.get("schedule", []) if m.get("matchupPeriodId") == mp and m.get("home") and m.get("away")]
    if not cur:
        return None
    length = D.matchup_length(league, mp)
    start, end = D.matchup_periods(cur[0], mp, length)
    clock = D.day_clock_games(games, start, length, now_ms)
    left_periods = list(range(max(sp, start), end + 1))

    def games_left(tid):
        n = 0
        for p in rosters.get(tid, []):
            if D.A.slot_name(p["slot"]) == "IR" or p["injury"] in D.A.BAD_INJURY:
                continue
            n += sum(len(D.games_on(games, p["team_id"], s, now_ms)) for s in left_periods)
        return n

    over = not left_periods or not D.games_remaining(games, left_periods, now_ms)   # no NHL games left: scores are final
    out, pt, pw, pwm, pwt = [], {}, {}, {}, {}
    cat = L.mode() in ("each", "most") and bool(L.cats())

    def cat_game(pa_, pb_, a, b):
        """A categories game: categories won so far, projected category score, win chance and every category's
        now / projected / chance, from side a (dashboard.category_game, the same model as Today's card)."""
        _, summ, _ = D.category_game(pa_, pb_, a, b, left_periods, games, now_ms, standings, sp - start, over)
        wa, wb, tie = D.cat_score(a, b)
        p = summ["p_win"] if not over else (1.0 if wa > wb else 0.0 if wb > wa else 0.5)
        rows = [[r["id"], r["now_me"], r["now_opp"], r["me"], r["opp"], r["p"]] for r in summ["cats"]]
        return {"as": wa, "bs": wb, "t": tie, "ap": summ["proj_w"], "bp": summ["proj_l"], "pa": round(p, 3),
                "c": rows, "ad": [None] * length, "bd": [None] * length}
    for m in cur:
        a, b = m["home"], m["away"]
        ta, tb = a.get("teamId"), b.get("teamId")
        mu_a, var_a = D.expected_remaining(rosters.get(ta, []), left_periods, games, now_ms, standings)
        mu_b, var_b = D.expected_remaining(rosters.get(tb, []), left_periods, games, now_ms, standings)
        sa, sb = D.side_points(a), D.side_points(b)
        sd = math.sqrt(var_a + var_b) or 1.0
        pa = D.clamp(D.norm_cdf((sa + mu_a - sb - mu_b) / sd), 0.01, 0.99) if not over else (1.0 if sa > sb else 0.0 if sb > sa else 0.5)

        def daily(side):
            by = side.get("pointsByScoringPeriod") or {}
            return [_r1(by.get(str(s))) if str(s) in by else None for s in range(start, end + 1)]

        g = {"a": ta, "b": tb, "as": _r1(sa), "bs": _r1(sb), "ap": _r1(sa + mu_a), "bp": _r1(sb + mu_b),
             "pa": round(pa, 3), "ad": daily(a), "bd": daily(b), "al": games_left(ta), "bl": games_left(tb)}
        if cat:
            try:
                g.update(cat_game(rosters.get(ta, []), rosters.get(tb, []), a, b))
            except Exception as e:                       # the tile keeps ESPN's category score without odds
                print(f"  category odds for {ta} v {tb} skipped ({type(e).__name__}: {e})")
                wa, wb, tie = D.cat_score(a, b)
                g.update({"as": wa, "bs": wb, "t": tie, "ap": None, "bp": None, "pa": 0.5, "c": [],
                          "ad": [None] * length, "bd": [None] * length})
        out.append(g)
        for side in (a, b):
            pt.update(_player_pts(side, "rosterForCurrentScoringPeriod"))
            pw.update(_player_pts(side, "rosterForMatchupPeriod"))
            pwt[str(side.get("teamId"))] = _player_pts(side, "rosterForMatchupPeriod")   # per team: a player on two teams this week scored different points for each
            if side.get("teamId") == cfg["team"]:
                pwm.update(_player_pts(side, "rosterForMatchupPeriod"))   # yours, dropped players included

    me = cfg["team"]
    for i, g in enumerate(out):      # your team is always the left side ("a"), like on the Today card; ESPN's home/away order doesn't matter
        if g["b"] == me:
            out[i] = {"a": g["b"], "b": g["a"], "as": g["bs"], "bs": g["as"], "ap": g["bp"], "bp": g["ap"],
                      "pa": round(1 - g["pa"], 3), "ad": g["bd"], "bd": g["ad"], "al": g["bl"], "bl": g["al"]}
            if "c" in g:
                out[i].update(t=g.get("t"), c=[[r[0], r[2], r[1], r[4], r[3], round(1 - r[5], 3)] for r in g["c"]])
    out.sort(key=lambda g: (0 if me in (g["a"], g["b"]) else 1, abs(g["pa"] - 0.5)))    # yours first, then closest
    today = max(0, min(sp - start, length - 1))
    try:
        dp = past_lineups(cfg, league, mp, start, today, abbr)
    except Exception as e:
        print(f"  past lineups skipped ({type(e).__name__}: {e})")
        dp = {}
    seen, fpos = {}, {}
    try:
        fa = future_lineups(cfg, start, today, length, every=True, keep=seen, pos=fpos)
    except Exception as e:
        print(f"  league lineups skipped ({type(e).__name__}: {e})")
        fa = {}
    fl = {d: v[str(me)] for d, v in fa.items() if str(me) in v}
    fp = {d: v[str(me)] for d, v in fpos.items() if str(me) in v}     # your C / LW / RW spots per day (those leagues only)
    if any(str(i) not in fl for i in range(today, length)):       # fall back to the one-team request for days the league call missed
        try:
            for d, v in future_lineups(cfg, start, today, length).items():
                fl.setdefault(d, v)
        except Exception as e:
            print(f"  future lineups skipped ({type(e).__name__}: {e})")
    # players on a day's ESPN lineup who are not on the current roster (2026-12-01: the user dropped Sissons, Drysdale and
    # D'Astous after Monday's lock and added three players; ESPN filed it for Tuesday, but the sheet still showed the old
    # three because it listed the current roster). The page shows them only on days whose ESPN lineup has them.
    have = {tid: {p["id"] for p in ps} for tid, ps in rosters.items()}
    xe = {tid: [e for pid, e in es.items() if pid not in have.get(tid, set())] for tid, es in seen.items()}
    xe = {tid: es for tid, es in xe.items() if es}
    tn_sp = start if sp < start else sp           # ESPN's current day can lag past midnight into the new week
    return {"cat": L.mode() if cat else None, "mp": mp, "sp0": start, "dates": clock["dates"], "labels": clock["labels"], "today": today,
            "games": out, "tn": tonight(data, tn_sp), "ws": week_games(games, abbr, start, end), "pt": pt, "pw": pw, "pwm": pwm, "pwt": pwt, "done": not left_periods, "over": over, "dp": dp, "fl": fl, "fa": fa, "fp": fp, "_xe": xe}
