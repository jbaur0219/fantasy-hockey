#!/usr/bin/env python3
"""
LEAGUE CONTEXT (READ-ONLY): the matchup, schedule helpers, the daily add-lock clock, team strength, win chance
inputs, lineup alerts and standings. build.py uses it through site_builder.py. It never changes anything in ESPN.
"""
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import analyze as A
import league as L

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
HOME_ICE = 0.03          # home-ice edge in win probability
SKATER_SD = 2.3          # typical game-to-game swing for a skater (fantasy points)
GOALIE_SD = 6.0          # typical swing for a goalie start
DEFAULT_TEAM_GP = 19     # used if NHL standings can't be loaded
GOALIE_DAYS = 3          # how many days ahead to show goalie calls (build_context uses the whole matchup)
CUR_DAYS = GOALIE_DAYS   # days left in the current matchup (set by build_context)
MAX_DAYS = 14            # longest matchup the planner handles (ESPN can merge two weeks, e.g. around a break)
NHL_ABBR = {"NJ": "NJD", "TB": "TBL", "SJ": "SJS", "LA": "LAK"}   # ESPN -> NHL names


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def norm_cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def log5(a, b):
    """Chance team A beats team B given their strengths a and b (0-1)."""
    d = a * (1 - b) + b * (1 - a)
    return a * (1 - b) / d if d else 0.5


def et_zone():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/New_York")
    except Exception:
        return timezone.utc


def fmt_game(ms):
    d = datetime.fromtimestamp(ms / 1000, et_zone())
    return d.strftime("%a %b %d").replace(" 0", " "), d.strftime("%I:%M %p").lstrip("0")


def day_clock(schedules, sp, ndays, now_ms):
    """Same as day_clock_games, reading the games out of ESPN's schedule JSON."""
    return day_clock_games(schedule_maps(schedules)[1], sp, ndays, now_ms)


def day_clock_games(games, sp, ndays, now_ms):
    """The days the site plans for, and when each one locks.

    In this league nobody can add a player once the first game of the day has started, so a day is "locked"
    from the first puck drop of ANY NHL game that day. Returns {"built", "dates", "labels", "lock"} with one entry
    per day: the ET date (YYYY-MM-DD), its label ("Sat Nov 14") and the first puck drop in ms (None on an off day).
    Dates come from the real schedule for each scoring period, so they stay right even if ESPN has not rolled
    over to the new scoring period yet (late games, early morning).
    """
    tz = et_zone()
    firsts = []
    for i in range(ndays):
        starts = [g.get("date") for gl in games.values() for g in gl.get(str(sp + i), []) if g.get("date")]
        firsts.append(min(starts) if starts else None)
    # anchor: the first day with a known first game, else today
    anchor = None
    for i, ms in enumerate(firsts):
        if ms:
            anchor = datetime.fromtimestamp(ms / 1000, tz).date() - timedelta(days=i)
            break
    if anchor is None:
        anchor = datetime.fromtimestamp(now_ms / 1000, tz).date()
    dates = [anchor + timedelta(days=i) for i in range(ndays)]
    import league as L
    if L.weekly() and L.WEEK.get("lock"):
        # weekly-lineup league: every day of this matchup week locks at the week's first puck drop
        for i in range(ndays):
            w = L.week_of(sp + i)
            if w is not None and w[0] == 0:
                firsts[i] = L.WEEK["lock"]
    return {"built": int(now_ms),
            "dates": [d.isoformat() for d in dates],
            "labels": [d.strftime("%a %b %d").replace(" 0", " ") for d in dates],
            "lock": firsts}


def today_index(games, sp, now_ms, ndays=MAX_DAYS):
    """Which day index (scoring period sp + i) has its games on today's Eastern date: the day Daily Faceoff's starting
    goalies are for. Usually 0, but between midnight and ESPN's overnight rollover yesterday is still period sp."""
    today = datetime.fromtimestamp(now_ms / 1000, et_zone()).date()
    for i in range(ndays):
        st = [g.get("date") for gl in games.values() for g in gl.get(str(sp + i), []) if g.get("date")]
        if st:
            d = datetime.fromtimestamp(min(st) / 1000, et_zone()).date()
            if d == today:
                return i
            if d > today:
                break
    return 0


def day_locked(clock, i, now_ms):
    """True once day i can no longer take adds (its first puck has dropped, or the day is over)."""
    ms = clock["lock"][i] if i < len(clock["lock"]) else None
    if ms:
        return now_ms >= ms
    return clock["dates"][i] < datetime.fromtimestamp(now_ms / 1000, et_zone()).date().isoformat()


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def load_nhl_standings():
    """{NHL abbrev: {'pct': points%, 'gp': games}}  -  {} if unavailable."""
    try:
        r = requests.get("https://api-web.nhle.com/v1/standings/now", timeout=20)
        r.raise_for_status()
        rows = r.json().get("standings", [])
    except Exception as e:  # never crash because of the NHL feed
        print(f"(NHL standings unavailable: {e}; using neutral team strength)")
        return {}
    out = {}
    for s in rows:
        ab = (s.get("teamAbbrev") or {}).get("default")
        gp = s.get("gamesPlayed") or 0
        pct = s.get("pointPctg")
        if pct is None and gp:
            pct = (s.get("points") or 0) / (2 * gp)
        if ab and gp and pct is not None:
            out[ab] = {"pct": float(pct), "gp": gp}
            if s.get("goalAgainst") is not None:
                out[ab]["ga"] = s["goalAgainst"] / gp      # goals against a game: the Deep stats tab ranks defenses by it
    return out


def defense_ranks(standings):
    """{ESPN abbrev: [rank, goals against a game]}; rank 1 = fewest goals against. For the player card's Deep stats
    (splits vs top-10 defenses, next 7 opponents). {} when the standings have no goals against."""
    inv = {v: k for k, v in NHL_ABBR.items()}
    rows = sorted(((v["ga"], k) for k, v in (standings or {}).items() if v.get("ga") is not None))
    return {inv.get(k, k): [i + 1, round(ga, 2)] for i, (ga, k) in enumerate(rows)}


def team_strength(abbrev, standings):
    """0.5 = average team. Built from NHL points %, shifted so the league average is 0.5."""
    if not standings:
        return 0.5
    mean = sum(v["pct"] for v in standings.values()) / len(standings)
    row = standings.get(NHL_ABBR.get(abbrev, abbrev))
    return clamp(0.5 + (row["pct"] - mean), 0.3, 0.7) if row else 0.5


def team_games_played(abbrev, standings):
    row = standings.get(NHL_ABBR.get(abbrev, abbrev))
    return row["gp"] if row else DEFAULT_TEAM_GP


def schedule_maps(schedules):
    abbr, games = {}, {}
    for t in schedules.get("settings", {}).get("proTeams", []):
        abbr[t.get("id")] = t.get("abbrev", "?")
        games[t.get("id")] = t.get("proGamesByScoringPeriod") or {}
        for sp, lst in games[t.get("id")].items():
            if lst:
                GAME_SPS.add(int(sp))
    return abbr, games


GAME_SPS = set()    # scoring periods (days) with at least one NHL game, filled by schedule_maps


def matchup_game_days(league, mp, length=None):
    """Days in matchup mp that have NHL games. ESPN's per-day add limit counts only these (e.g. no games on
    Thanksgiving 2026 made that week's cap 6, not 7). Falls back to the calendar length when the schedule is unknown."""
    length = length or matchup_length(league or {}, mp)
    if not GAME_SPS:
        return length
    start = None
    for m in (league or {}).get("schedule", []):
        if m.get("matchupPeriodId") == mp:
            keys = [int(k) for side in (m.get("home") or {}, m.get("away") or {})
                    for k in (side.get("pointsByScoringPeriod") or {})]
            if keys:
                start = min(keys) if start is None else min(start, min(keys))
    if start is None:
        return length
    return max(1, sum(1 for sp in range(start, start + length) if sp in GAME_SPS))


def games_on(games, team_id, sp, now_ms=None):
    """Games for a pro team on scoring period sp. If now_ms is given, only games not yet started."""
    lst = games.get(team_id, {}).get(str(sp), [])
    if now_ms is not None:
        lst = [g for g in lst if g.get("date", 0) > now_ms]
    return lst


def games_remaining(games, periods, now_ms, grace_h=5):
    """True while any NHL game in these scoring periods hasn't started or could still be in progress (started within
    the last `grace_h` hours and not known to be final). False on the dead days at the end of a matchup (Feb 4-7 2027:
    no NHL games after Feb 3): nothing can change the score, so the result is decided even though ESPN's week has days
    left. False too once the week's last games are final (user, 2026-12-13 11:46 PM ET, every game of the week over:
    "I have sealed the win. The app should say 100%"): the post-game build runs ~10 minutes after the last final, well
    inside the grace window, so the window alone kept the week open and the chance stuck at 99%."""
    now_ms = now_ms or 0
    cut = now_ms - grace_h * 3600_000
    recent = []
    for gl in games.values():
        for sp in periods:
            for g in gl.get(str(sp), []):
                t = g.get("date", 0)
                if t > now_ms:
                    return True                              # not started yet
                if t > cut:
                    recent.append(t)
    return any(not game_final(t, now_ms) for t in set(recent))


NHL_FINAL = {"FINAL", "OFF"}          # api-web.nhle.com gameState once a game is over (OFF = official)
_SLATES = {}                          # ET date -> (read at ms, [(start ms, state)] or None)


def _nhl_slate(day, now_ms):
    """[(start ms, gameState)] for one ET date from the NHL's score feed; None if it can't be read. Kept 2 minutes."""
    hit = _SLATES.get(day)
    if hit and abs(now_ms - hit[0]) < 120_000:
        return hit[1]
    out = None
    try:
        r = requests.get(f"https://api-web.nhle.com/v1/score/{day}", timeout=15)
        r.raise_for_status()
        out = []
        for g in r.json().get("games", []):
            st = datetime.fromisoformat(str(g["startTimeUTC"]).replace("Z", "+00:00"))
            out.append((int(st.timestamp() * 1000), str(g.get("gameState", "")).upper()))
    except Exception as e:                                   # never crash on the NHL feed: the game counts as open
        print(f"(NHL scores for {day} unavailable: {e}; a recent game counts as still on)")
        out = None
    _SLATES[day] = (now_ms, out)
    return out


def game_final(start_ms, now_ms):
    """True when the NHL says every game that dropped the puck at start_ms (within 10 minutes) is final. Several games
    share a 7 PM start and ESPN's schedule has no state, so all of them have to be over: unsure = still on."""
    day = datetime.fromtimestamp(start_ms / 1000, et_zone()).date().isoformat()
    slate = _nhl_slate(day, now_ms)
    same = [st for t, st in slate or [] if abs(t - start_ms) <= 600_000]
    return bool(same) and all(st in NHL_FINAL for st in same)


def roster_players(team_json, season, abbr):
    out = []
    for e in team_json.get("roster", {}).get("entries", []):
        p = A.parse_player(e["playerPoolEntry"]["player"], season, slot=e.get("lineupSlotId"))
        p["team"] = abbr.get(p["team_id"], "?")
        out.append(p)
    return out


def team_label(t):
    return t.get("name") or f"{t.get('location', '')} {t.get('nickname', '')}".strip() or f"Team {t.get('id')}"


def record_of(t):
    o = (t.get("record") or {}).get("overall") or {}
    return o.get("wins", 0), o.get("losses", 0), o.get("ties", 0), o.get("pointsFor", 0)


# ---------------------------------------------------------------------------
# Matchup + win probability
# ---------------------------------------------------------------------------
def find_matchup(league, team_id):
    mp = (league.get("status") or {}).get("currentMatchupPeriod")
    for m in league.get("schedule", []):
        if not isinstance(m.get("home"), dict) or not isinstance(m.get("away"), dict):
            continue                                     # a bye, or a roto / total-points league (no opponents)
        if m.get("matchupPeriodId") == mp and team_id in (m["home"].get("teamId"), m["away"].get("teamId")):
            mine, theirs = (m["home"], m["away"]) if m["home"].get("teamId") == team_id else (m["away"], m["home"])
            return mp, m, mine, theirs
    return mp, None, None, None


def matchup_length(league, mp):
    """Days in matchup mp: 7 per NHL week ESPN maps to it (usually one week, sometimes two around a break). A league
    whose weeks aren't whole NHL weeks (Yahoo's first week, platforms/yahoo.py) gives the days itself (matchupPeriodDays)."""
    try:
        days = ((league.get("settings") or {}).get("scheduleSettings") or {}).get("matchupPeriodDays") or {}
        if int(days.get(str(mp)) or 0) > 0:
            return int(days[str(mp)])
    except (AttributeError, TypeError, ValueError):
        pass
    try:
        weeks = ((league.get("settings") or {}).get("scheduleSettings") or {}).get("matchupPeriods", {}).get(str(mp))
        return 7 * max(1, len(weeks or [1]))
    except Exception:
        return 7


DEFAULT_MOVE_LIMIT = 7      # used only when the league's settings can't be read (the app then says so)
NO_LIMIT = 99               # stands in for "no weekly limit" in the planner


def move_limit_info(league, days):
    """This league's add limit for one matchup of `days` days, from its own ESPN settings.
    {"limit": adds allowed, "unlimited": no weekly cap, "known": read from the settings (not the fallback),
     "season_limit": adds allowed all season or None}"""
    acq = ((league or {}).get("settings") or {}).get("acquisitionSettings")
    if not isinstance(acq, dict) or acq.get("matchupAcquisitionLimit") is None:
        return {"limit": DEFAULT_MOVE_LIMIT, "unlimited": False, "known": False, "season_limit": None}
    try:
        lim = int(acq.get("matchupAcquisitionLimit"))
    except (TypeError, ValueError):
        return {"limit": DEFAULT_MOVE_LIMIT, "unlimited": False, "known": False, "season_limit": None}
    try:
        sl = int(acq.get("acquisitionLimit")) if acq.get("acquisitionLimit") is not None else -1
    except (TypeError, ValueError):
        sl = -1
    season = sl if sl >= 0 else None
    if lim < 0:
        return {"limit": NO_LIMIT, "unlimited": True, "known": True, "season_limit": season}
    if acq.get("matchupLimitPerScoringPeriod"):
        # the limit is per day: that many each day, and a day that has gone by can't be used any more
        return {"limit": lim * max(1, days), "unlimited": False, "known": True, "season_limit": season, "per_day": lim}
    return {"limit": lim, "unlimited": False, "known": True, "season_limit": season}


IR_OK = {"OUT", "INJURY_RESERVE"}   # injury statuses ESPN lets you put in an IR spot


def ir_free(league, mine):
    """Open IR spots on your roster: the league's IR slot count (ESPN slot ids 8-10 here) minus players already there."""
    counts = (((league or {}).get("settings") or {}).get("rosterSettings") or {}).get("lineupSlotCounts") or {}
    total = 0
    for k, v in counts.items():
        try:
            if int(k) in A.IR_SLOTS:
                total += int(v or 0)
        except (TypeError, ValueError):
            pass
    used = sum(1 for p in mine or [] if p.get("slot") == "IR")
    return max(0, total - used)


def move_limit(league, days):
    """Adds allowed this matchup, from the league's settings (NO_LIMIT when the league has no weekly cap)."""
    return move_limit_info(league, days)["limit"]


def move_budget(league, my_id, days=None, days_left=None, pending=0):
    """How many adds you can still make this matchup, by this league's own rules. `pending`: waiver claims already in
    with ESPN that process this matchup; ESPN only counts a claim once it processes, so they are added to `used` here.
    {"limit", "used", "left", "unlimited", "known", "used_known", "season_left"}. `left` also respects a season cap."""
    mp = ((league or {}).get("status") or {}).get("currentMatchupPeriod")
    if days is None:
        days = matchup_game_days(league or {}, mp)
    info = move_limit_info(league, days)
    team = next((t for t in (league or {}).get("teams", []) if t.get("id") == my_id), {}) or {}
    tc = team.get("transactionCounter") or {}
    used = None
    try:
        v = (tc.get("matchupAcquisitionTotals") or {}).get(str(mp))
        used = int(v) if v is not None else (0 if "matchupAcquisitionTotals" in tc else None)
    except (TypeError, ValueError):
        used = None
    if pending and used is not None:
        used += pending
    left = max(0, info["limit"] - (used or 0) - (pending if used is None else 0))
    # A per-day limit is pooled across the matchup (1/day x 6 game days = 6 for the week, usable any day), which is
    # how ESPN counts it ("Matchup Acq. Limits 6/6"), so `left` is simply limit - used.
    season_left = None
    if info["season_limit"] is not None:
        try:
            season_left = max(0, info["season_limit"] - int(tc.get("acquisitions") or 0) - (pending or 0))
            left = min(left, season_left)
        except (TypeError, ValueError):
            season_left = None
    return {"limit": info["limit"], "used": used, "left": left, "unlimited": info["unlimited"],
            "known": info["known"], "used_known": used is not None, "season_left": season_left,
            "per_day": None,            # pooled: no separate cap on any one day (ESPN lets you use the week's adds any day)
            "per_game_day": info.get("per_day")}


def matchup_periods(m, mp, length=7):
    keys = [int(k) for side in (m["home"], m["away"]) for k in (side.get("pointsByScoringPeriod") or {})]
    start = min(keys) if keys else 7 * (mp - 1)
    return start, start + length - 1


def side_points(side):
    return float(side.get("totalPointsLive", side.get("totalPoints", 0)) or 0)


def start_prob(p, standings):
    """Rough chance a goalie starts a given team game."""
    gp_team = team_games_played(p["team"], standings)
    w = (p["gp"] / gp_team) if p["gp"] else 0.2
    return clamp(w, 0.2, 0.9)


# Back-to-backs (backtest 2026-12-11, docs/goalie-b2b-and-assists-2026-12-11.md): a goalie almost never starts both
# nights (2 of 88 this season), so on the second night the usual starter is usually resting. Season share is right for
# every other game.
B2B_A, B2B_B = 0.82, 0.75          # second night, first night's starter unknown: chance = A - B x season share
B2B_REST, B2B_FRESH = 0.05, 0.85   # second night when we know who starts the first: he rests, the other goalie starts


def b2b_start(base, second_night, started_first=None):
    """Start chance for one game. base = his season share (start_prob); second_night = his team also played the day
    before; started_first = True / False when we know whether he starts that first night (Daily Faceoff), else None."""
    if not second_night:
        return base
    if started_first is True:
        return B2B_REST
    if started_first is False:
        return B2B_FRESH if base >= 0.25 else 0.6
    return clamp(B2B_A - B2B_B * base, 0.15, 0.9)


def _slots():
    import league as L
    return L.SLOTS


def set_week(league, my_id, games):
    """Weekly-lineup leagues: tell league.py this matchup's scoring periods and its first puck drop (the week's lock)."""
    import league as L
    if not L.weekly():
        return None
    mp, m, _, _ = find_matchup(league, my_id)
    if not m:
        return None
    start, end = matchup_periods(m, mp, matchup_length(league, mp))
    starts = [g.get("date") for gl in games.values() for s in range(start, end + 1) for g in gl.get(str(s), [])
              if g.get("date")]
    L.set_week(start, end, min(starts) if starts else None)
    return L.WEEK


def _weekly_remaining(players, periods, games, now_ms, standings):
    """expected_remaining for a weekly-lineup league: one lineup for the whole week. Once the week is locked only the
    players in a starting spot score; before that, the best lineup picked once from each player's weekly total."""
    import league as L
    S_ = _slots()
    locked = L.week_locked(now_ms)
    tot = {}
    for p in players:
        slot = A.slot_name(p["slot"])
        if slot == "IR" or p["injury"] in A.BAD_INJURY or (locked and slot not in ("F", "D", "G", "UTIL")):
            continue
        n = sum(1 for sp in periods if games_on(games, p["team_id"], sp, now_ms))
        if n:
            per = p["outlook"] * (start_prob(p, standings) if p["group"] == "G" else 1.0)
            tot[id(p)] = (p, n, per * n)
    rows = sorted(tot.values(), key=lambda r: -r[2])
    fwd = [r for r in rows if r[0]["group"] == "F"]
    dfn = [r for r in rows if r[0]["group"] == "D"]
    gks = [r for r in rows if r[0]["group"] == "G"][:S_["G"]]
    rest = sorted(fwd[S_["F"]:] + dfn[S_["D"]:], key=lambda r: -r[2])
    used = fwd[:S_["F"]] + dfn[:S_["D"]] + rest[:S_["UTIL"]]
    mu = sum(r[2] for r in used + gks)
    var = sum(r[1] for r in used) * SKATER_SD ** 2 + sum(r[1] * start_prob(r[0], standings) for r in gks) * GOALIE_SD ** 2
    return mu, var


def expected_remaining(players, periods, games, now_ms, standings):
    """Expected points + variance for the rest of the week, using the best lineup each day (weekly-lineup leagues:
    one lineup for the week, _weekly_remaining)."""
    import league as L
    if L.weekly() and L.WEEK:
        return _weekly_remaining(players, periods, games, now_ms, standings)
    mu = var = 0.0
    for sp in periods:
        avail = [p for p in players
                 if A.slot_name(p["slot"]) != "IR" and p["injury"] not in A.BAD_INJURY
                 and games_on(games, p["team_id"], sp, now_ms)]
        gsp = [(p, b2b_start(start_prob(p, standings), bool(games_on(games, p["team_id"], sp - 1))))
               for p in avail if p["group"] == "G"]
        gks = sorted(((p["outlook"] * w, w) for p, w in gsp), reverse=True)[:_slots()["G"]]
        for ev, w in gks:
            mu += ev
            var += w * GOALIE_SD ** 2
        fwd = sorted([p for p in avail if p["group"] == "F"], key=lambda p: -p["outlook"])
        dfn = sorted([p for p in avail if p["group"] == "D"], key=lambda p: -p["outlook"])
        S_ = _slots()
        used = fwd[:S_["F"]] + dfn[:S_["D"]]
        rest = sorted(fwd[S_["F"]:] + dfn[S_["D"]:], key=lambda p: -p["outlook"])
        used += rest[:S_["UTIL"]]                                      # UTIL slot(s)
        for p in used:
            mu += p["outlook"]
            var += SKATER_SD ** 2
    return mu, var


# ---------------------------------------------------------------------------
# Goalie decisions
# ---------------------------------------------------------------------------
def goalie_decisions(mine, sp, games, abbr, standings, now_ms):
    """Start / bench calls for every day left in the matchup (see goalies.py)."""
    import goalies
    return goalies.build(mine, sp, games, abbr, standings, now_ms, CUR_DAYS, slots=_slots()["G"])


# ---------------------------------------------------------------------------
# Lineup alerts
# ---------------------------------------------------------------------------
def lineup_alerts(mine, sp, games, now_ms):
    alerts = []
    starters = [p for p in mine if A.slot_name(p["slot"]) in ("F", "D", "G", "UTIL")]
    bench = [p for p in mine if A.slot_name(p["slot"]) == "BN"]
    for p in starters:
        if p["injury"] in A.BAD_INJURY:
            alerts.append(("bad", f"{p['name']} is in your lineup but listed {p['injury'].replace('_', ' ').title()}."))
    idle = [p for p in starters if p["injury"] not in A.BAD_INJURY and not games_on(games, p["team_id"], sp)]
    ready = [p for p in bench if p["injury"] not in A.BAD_INJURY and games_on(games, p["team_id"], sp, now_ms)]
    used = set()
    for b in sorted(ready, key=lambda p: -p["outlook"]):
        for s in sorted(idle, key=lambda p: p["outlook"]):
            if id(s) in used:
                continue
            same = (s["group"] == b["group"]) or (A.slot_name(s["slot"]) == "UTIL" and b["group"] != "G")
            if same:
                used.add(id(s))
                alerts.append(("warn", f"Start {b['name']} (has a game today) in place of {s['name']} (no game)."))
                break
    back = ir_back_alerts(mine, sp, games)
    swapped = {a[2]["sn"] for a in back if len(a) > 2 and a[2].get("sn")}     # the swap alert already covers him
    alerts = back + [a for a in alerts if not (a[0] == "bad" and any(a[1].startswith(n + " is in your lineup") for n in swapped))]
    return alerts


def ir_back_alerts(mine, sp, games):
    """A player sitting in an IR spot who is no longer OUT / IR / suspended is healthy and scores nothing there; ESPN
    also blocks every add until he leaves IR (user, 2026-12-04: Benson and Carlsson came back and the app said
    nothing). One alert per player, naming the lowest-projected player of the same kind to drop to make room."""
    back = [p for p in mine if A.slot_name(p["slot"]) == "IR" and p["injury"] not in A.BAD_INJURY]
    WORD = {'F': 'forward', 'D': 'defenseman', 'G': 'goalie'}
    IRW = {"OUT": "out", "INJURY_RESERVE": "on injured reserve"}
    # an injured player outside IR swaps places with a returning one: nobody is dropped (user, 2026-12-04: "now mark
    # stone is out. it should know to swap one of them with stone"). Same position first, then any.
    hurt = sorted([q for q in mine if A.slot_name(q["slot"]) != "IR" and q["injury"] in IRW], key=lambda q: -q["outlook"])
    taken, out = set(), []
    for p in sorted(back, key=lambda p: -p["outlook"]):
        when = "He plays today, so do it before puck drop. " if games_on(games, p["team_id"], sp) else ""
        h = next((q for q in hurt if q["group"] == p["group"]), None) or next((q for q in hurt if (q["group"] == "G") == (p["group"] == "G")), None)
        if h:
            hurt.remove(h)
            out.append(("bad", f"{p['name']} is healthy but still in an IR spot, and {h['name']} is {IRW[h['injury']]}. "
                        f"{when}Swap them: {h['name']} to IR, {p['name']} into his spot. Nobody is dropped.",
                        {"back": p["id"], "bn": p["name"], "swap": h["id"], "sn": h["name"]}))
            continue
        pool = [q for q in mine if A.slot_name(q["slot"]) != "IR" and q["group"] == p["group"] and id(q) not in taken
                and q["outlook"] < p["outlook"]]
        cut = min(pool, key=lambda q: q["outlook"], default=None)
        if cut:
            taken.add(id(cut))
            act = f"Drop {cut['name']} (your lowest-projected {WORD.get(p['group'], 'player')}) and move him into your lineup."
        else:
            act = "Move him into your lineup."
        ex = {"back": p["id"], "bn": p["name"]}
        if cut:
            ex.update(drop=cut["id"], dn=cut["name"])
        out.append(("bad", f"{p['name']} is healthy but still in an IR spot. {when}{act} ESPN blocks adds until he's out of IR.", ex))
    return out


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def _cat_rec(p):
    """A raw player record in the shape cats.team_week reads."""
    return {"grp": p["group"], "cr": p.get("cr") or {}, "inj": p.get("injury"),
            "slot": "IR" if A.slot_name(p.get("slot")) == "IR" and p.get("slot") is not None else "", "_raw": p}


def _score_by_stat(side):
    out = {}
    for sid, v in (((side or {}).get("cumulativeScore") or {}).get("scoreByStat") or {}).items():
        sc = (v or {}).get("score") if isinstance(v, dict) else v
        if sc is not None:
            try:
                out[str(sid)] = float(sc)
            except (TypeError, ValueError):
                pass
    return out


def category_game(a_pl, b_pl, a_side, b_side, periods, games, now_ms, standings, elapsed, over):
    """One head-to-head categories game seen from side a: (odds, summary, odds over the whole week). No side effects,
    so League > Matchups can run it for every game (scoreboard.py)."""
    import cats as CT
    cats = L.cats()
    S_ = _slots()

    def dg(p):
        tid = p["_raw"]["team_id"]
        return [i for i, spx in enumerate(periods) if games_on(games, tid, spx, now_ms)]

    sprob = lambda p: start_prob(p["_raw"], standings)
    me, op = [_cat_rec(p) for p in a_pl], [_cat_rec(p) for p in b_pl]
    nm = CT.norms(me + op, cats)
    rest_me = CT.team_week(me, dg, S_, cats, nm, sprob)
    rest_op = CT.team_week(op, dg, S_, cats, nm, sprob)
    now_me, now_op = _score_by_stat(a_side), _score_by_stat(b_side)
    est = max(0, elapsed) * S_["G"] * CT.EST_START
    odds = CT.category_odds(cats, now_me, now_op, rest_me, rest_op, (est, est))
    if over:                                             # nothing left to play: each category is what it is now
        for o in odds:
            o["sd"] = 0.0
            o["p"] = 1.0 if o["p"] > 0.5 else 0.0 if o["p"] < 0.5 else 0.5
    summ = CT.summary(odds, L.mode())
    for r in summ["cats"]:
        r["now_me"], r["now_opp"] = now_me.get(r["id"]), now_op.get(r["id"])
    return odds, summ, (me, op, nm, sprob, S_)


def cat_score(a_side, b_side):
    """Categories won so far this week by each side, and tied, from ESPN's cumulativeScore (shown like ESPN: 6-4-2)."""
    ca, cb = (a_side or {}).get("cumulativeScore") or {}, (b_side or {}).get("cumulativeScore") or {}
    wa = float(ca.get("wins") or 0)
    wb = float(cb.get("wins") or ca.get("losses") or 0)
    return wa, wb, float(ca.get("ties") or cb.get("ties") or 0)


def category_matchup(mine, opp_players, my_side, opp_side, periods, games, now_ms, standings, elapsed, over):
    """A categories league's matchup: categories won so far, each category's projection and chance, the
    projected category score and the chance to win the matchup (cats.py). Also leaves the weights the advice
    uses in CAT_STATE."""
    import cats as CT
    cats = L.cats()
    odds, summ, (me, op, nm, sprob, S_) = category_game(mine, opp_players, my_side, opp_side, periods, games, now_ms,
                                                        standings, elapsed, over)
    allg = lambda p: [i for i, spx in enumerate(range(periods[0] - max(0, elapsed), periods[-1] + 1))
                      if games_on(games, p["_raw"]["team_id"], spx)] if periods else []
    full = CT.category_odds(cats, {}, {}, CT.team_week(me, allg, S_, cats, nm, sprob),
                            CT.team_week(op, allg, S_, cats, nm, sprob))
    odds0 = CT.neutral_odds(full)                        # an even week: values that look past this one
    CAT_STATE.update(odds0=odds0, w0=CT.weights(odds0, L.mode()))
    CAT_STATE.update(odds=odds, w=CT.weights(odds, L.mode()), norm=nm)
    won, lost, tied = cat_score(my_side, opp_side)
    return {"me_now": won, "opp_now": lost, "tied": tied, "proj_me": summ["proj_w"], "proj_opp": summ["proj_l"],
            "p_win": summ["p_win"] if not over else (1.0 if won > lost else 0.0 if lost > won else 0.5),
            "cats": summ}


def solo_week(mine, games, sp, now_ms, standings, league, my_id):
    """Roto and total-points leagues have no weekly opponent, but moves still come in weekly batches: plan the rest
    of this Monday-Sunday week. `solo` tells every screen there is no opponent (no win chance to show)."""
    global CUR_DAYS
    wd = datetime.fromtimestamp(now_ms / 1000, et_zone()).weekday()      # Monday 0
    n = 7 - wd
    periods = list(range(sp, sp + n))
    CUR_DAYS = n
    mu, _ = expected_remaining(mine, periods, games, now_ms, standings)
    me = next((t for t in league.get("teams") or [] if t.get("id") == my_id), {})
    _, _, _, pf = record_of(me)
    return {"solo": True, "me_now": float(pf or 0), "opp_now": 0.0, "proj_me": float(pf or 0) + mu, "proj_opp": 0.0,
            "p_win": 0.5, "over": not games_remaining(games, periods, now_ms), "days_left": n, "days_total": 7,
            "move_limit": move_limit(league, sum(1 for spx in periods if spx in GAME_SPS) or n),
            "opp_name": None, "opp_rec": None, "opp_id": None}


def roto_context(league, my_id, sp):
    """A roto league's standings: every team's season totals (ESPN's valuesByStat), projected to the end of the
    season at each team's pace so far, roto points per category and the weight of one more unit (cats.roto)."""
    import cats as CT
    cats = L.cats()
    totals = {}
    for t in league.get("teams") or []:
        vb = t.get("valuesByStat") or {}
        if vb:
            totals[t.get("id")] = {str(k): float(v or 0) for k, v in vb.items()}
    if my_id not in totals or len(totals) < 2:
        return None
    played = max(1, sp - min(GAME_SPS or {sp}))
    left = max(0, max(GAME_SPS or {sp}) - sp + 1)
    pace, var = {}, {}
    for tid, tot in totals.items():
        pace[tid] = {}
        for c in cats:
            cid = c["id"]
            if cid in CT.RATIO:
                pace[tid][cid] = tot.get(cid)
            else:
                pace[tid][cid] = tot.get(cid, 0.0) / played * left
    for c in cats:
        cid = c["id"]
        if cid in CT.RATIO:
            v = abs(totals[my_id].get(cid) or 0.0)
            var[cid] = (0.004 if cid == CT.SV_PCT else 0.15 * max(v, 1.0)) ** 2 * min(1.0, left / max(played + left, 1))
        else:
            var[cid] = max(abs(pace[my_id].get(cid) or 0.0), 1.0) * CT._disp(cid)
    out = CT.roto(cats, totals, my_id, pace, var)
    ratio = []                                           # the ratio categories' current level and weight, per start
    for c in cats:
        if c["id"] in CT.RATIO:
            starts = (played + left) * _slots()["G"] * CT.EST_START
            den = starts * (CT.SA_PER_START if c["id"] == CT.SV_PCT else 1.0)
            ratio.append({"id": c["id"], "me": totals[my_id].get(c["id"]), "den_me": den, "p": 0.5, "sd": 1.0,
                          "rev": bool(c.get("rev"))})
    CAT_STATE.update(w=out.pop("w"), odds=ratio, odds0=ratio, roto=True)
    CAT_STATE["w0"] = CAT_STATE["w"]
    out["days_left"] = left
    return out


CAT_STATE = {"odds": [], "w": {}, "norm": {}}       # the live matchup's category weights, for the advice (cats.py)


def install_categories(mine, fas, others=()):
    """Hand this build's category weights to the advice (cats.install) and value every player read so far in
    categories (cats.revalue). Players read later (other rosters) are valued as they are read."""
    import cats as CT
    CT.reset()
    if not CAT_STATE.get("w"):
        return None
    k = CT.install(L.cats(), CAT_STATE["w"], CAT_STATE.get("odds") or [], CAT_STATE.get("w0") or CAT_STATE["w"],
                   CAT_STATE.get("odds0"), fas)
    import roles as R
    for p in list(mine) + list(fas) + list(others):
        CT.revalue(p)
        p.pop("role_prior", None)                        # role priors are in points: not used in categories
        p.pop("outlook_before_role", None)
        if p["group"] != "G" and ("ev" in p or p.get("rl") == "Off lines"):
            p["cls"] = R.classify(p)                     # "producing" now reads the category values
        p["flags"] = A.make_flags(p)
    return k


def build_context(cfg, data, league, standings, now_ms):
    season, my_id = cfg["season"], cfg["team"]
    import cats as CT
    CT.reset()                                           # a build for another league may have run in this process
    CAT_STATE.clear()
    CAT_STATE.update(odds=[], w={}, norm={})
    abbr, games = schedule_maps(data["schedules"])
    sp = data["roster"].get("scoringPeriodId", 1)
    mine, fas = A.build_players(data, cfg)
    # ESPN's free-agent list can lag its rosters for a moment after an add (user 2026-12-09: Wennberg stayed on To do
    # after he was added). A player on any team's roster is never a free agent, so never suggested as an add.
    held = {e.get("playerId") for t in data["roster"].get("teams", []) for e in (t.get("roster") or {}).get("entries", [])}
    held |= {p["id"] for p in mine}
    if any(p["id"] in held for p in fas):
        print(f"  free agents: left out {sum(1 for p in fas if p['id'] in held)} already on a roster (ESPN lag)")
        fas = [p for p in fas if p["id"] not in held]
    moves = []                                   # move suggestions come from core.py (Game plan)

    teams = {t.get("id"): t for t in league.get("teams", [])}
    me_t = teams.get(my_id, {})
    w, l, t_, _ = record_of(me_t)

    matchup = None
    mp, m, my_side, opp_side = find_matchup(league, my_id)
    if m:
        opp_id = opp_side.get("teamId")
        opp_json = next((t for t in data["roster"].get("teams", []) if t.get("id") == opp_id), None)
        length = matchup_length(league, mp)
        global CUR_DAYS
        start, end = matchup_periods(m, mp, length)
        periods = list(range(max(sp, start), end + 1))
        CUR_DAYS = max(1, len(periods))
        mu_me, var_me = expected_remaining(mine, periods, games, now_ms, standings)
        opp_players = roster_players(opp_json, season, abbr) if opp_json else []
        mu_opp, var_opp = expected_remaining(opp_players, periods, games, now_ms, standings)
        me_now, opp_now = side_points(my_side), side_points(opp_side)
        sd = math.sqrt(var_me + var_opp) or 1.0
        z = (me_now + mu_me - opp_now - mu_opp) / sd
        ow, ol, ot, _ = record_of(teams.get(opp_id, {}))
        over = not games_remaining(games, periods, now_ms)
        p_win = (1.0 if me_now > opp_now else 0.0 if opp_now > me_now else 0.5) if over else clamp(norm_cdf(z), 0.01, 0.99)
        matchup = {"me_now": me_now, "opp_now": opp_now, "proj_me": me_now + mu_me, "proj_opp": opp_now + mu_opp,
                   "p_win": p_win, "over": over, "days_left": len(periods),
                   "days_total": length, "move_limit": move_limit(league, matchup_game_days(league, mp, length)),
                   "opp_name": team_label(teams.get(opp_id, {})), "opp_rec": f"{ow}-{ol}-{ot}", "opp_id": opp_id}
        if L.mode() in ("each", "most") and L.cats():      # categories league: the score is categories, not points
            try:
                matchup.update(category_matchup(mine, opp_players, my_side, opp_side, periods, games, now_ms,
                                                 standings, sp - start, over))
            except Exception as e:                       # the page shows the platform's score without projections
                print(f"  category projection skipped ({type(e).__name__}: {e})")

    if matchup is None and L.mode() in ("roto", "total"):
        matchup = solo_week(mine, games, sp, now_ms, standings, league, my_id)

    roto = None
    if L.mode() == "roto" and L.cats():                  # roto: the whole league's season totals, not one opponent
        try:
            roto = roto_context(league, my_id, sp)
        except Exception as e:
            print(f"  roto standings skipped ({type(e).__name__}: {e})")

    if L.cats():                                         # categories / roto: value every player in categories
        if not (matchup and matchup.get("cats")) and not roto:
            CAT_STATE.update(w={}, w0={})
        try:
            k = install_categories(mine, fas, opp_players if m else ())
            if k:
                print(f"  category values on (scale {k:.2f})")
        except Exception as e:
            print(f"  category values skipped ({type(e).__name__}: {e})")

    standings_rows = []
    for tid, t in teams.items():
        tw, tl, tt, pf = record_of(t)
        standings_rows.append({"name": team_label(t), "rec": f"{tw}-{tl}-{tt}", "pf": pf, "w": tw, "me": tid == my_id})
    standings_rows.sort(key=lambda s: (-s["w"], -s["pf"]))

    return {
        "league_name": (league.get("settings") or {}).get("name", "Fantasy Hockey League"),
        "my_name": team_label(me_t) if me_t else "My Team",
        "my_rec": f"{w}-{l}-{t_}",
        "updated": datetime.now(et_zone()).strftime("%a %b %d, %I:%M %p ET").replace(" 0", " "),
        "matchup": matchup,
        "roto": roto,
        "goalies": goalie_decisions(mine, sp, games, abbr, standings, now_ms),
        "moves": moves,
        "alerts": lineup_alerts(mine, sp, games, now_ms),
        "standings": standings_rows,
        "mine": mine,
        "fas": fas,
    }
