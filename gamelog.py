#!/usr/bin/env python3
"""
GAME LOGS (READ-ONLY): each player's recent games, for the Game log tab on the player card and for Compare.

Source: ESPN's own per-game stats (the same numbers ESPN's game log shows), so the fantasy points per game are
exactly this league's scoring. One request per batch of players (view=kona_playercard). The opponent and date of
each game come from the NHL schedule ESPN already gave us.

Writes site/gamelog.json (loaded by the page only when a card or Compare needs it, so the main page stays small):
  {"v": built_ms, "nx": {team: [date_ms, opp, home]},       next game for every NHL team
   "p": {player id: [[date_ms, opp, home, pts, ...], ...]}}  newest game first
  skater row: [date, opp, home, pts, G, A, SOG, HIT, BLK, TOI seconds, PPP]
  goalie row: [date, opp, home, pts, W(1/0), GA, SV, SA, SO(1/0), TOI seconds]
  Either row may end with {stat id: count} for the scoring stats the columns don't carry (EXTRA), so a score breakdown
  can name every line ("Overtime loss", "Game-winning goals") instead of lumping them into "Other scoring".
If ESPN does not answer, the build carries on and the page says the game log is unavailable.
"""
import json
import threading
import time

import requests

PERIODS = 40          # most recent scoring days asked for (ESPN may include last season's; those are dropped)
KEEP = 15             # games kept per player
SEASON_PERIODS = 220  # the whole season, for one player's full log (swiping back through his chart, on demand only)
BATCH = 50
# ESPN stat ids (per-game split, statSplitTypeId 5)
SK = {"g": "13", "a": "14", "sog": "29", "hit": "31", "blk": "32", "ppp": "38", "toi": "26", "gp": "30"}
GK = {"w": "1", "ga": "4", "sv": "6", "sa": "3", "so": "7", "toi": "8", "gp": "30"}
# Scoring stats with no column of their own. Meanings checked on the Nov 20 snapshot (2026-11-28): 9 only on goalies who
# lost with no W/L "2" (overtime/shootout loss); 22 at most 1, always with a goal (game-winner); 39 with or without a goal
# (short-handed points); 2 = regulation loss. The labels live in web/app.js (BD_EX).
EXTRA = {"G": ("2", "9"), "S": ("22", "39")}


def _n(stats, k):
    try:
        return float(stats.get(k) or 0)
    except (TypeError, ValueError):
        return 0.0


def _r1(x):
    x = round(float(x), 2)
    return int(x) if x == int(x) else x


def _variants(season, part, periods=None):
    """Request formats to try, most specific first (ESPN does not document this view)."""
    periods = periods or PERIODS
    top = {"value": periods, "additionalValue": [f"00{season}", f"10{season}"]}
    return [
        ("kona_playercard", {"players": {"filterIds": {"value": part}, "filterStatsForTopScoringPeriodIds": top}}),
        ("kona_playercard", {"players": {"filterIds": {"value": part},
                                         "filterStatsForTopScoringPeriodIds": {"value": periods, "additionalValue": [f"00{season}"]}}}),
        ("kona_player_info", {"players": {"filterIds": {"value": part}, "limit": len(part),
                                          "filterStatsForTopScoringPeriodIds": top}}),
    ]


def fetch(cfg, ids, periods=None):
    """Raw ESPN player records (with per-game stats) for these ESPN player ids. Never raises.
    periods: how many recent scoring days to ask for (PERIODS when None; SEASON_PERIODS for a full season)."""
    season, league = cfg["season"], cfg.get("pool_league") or cfg["league"]   # a Yahoo team: through the ESPN pool league
    url = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}/segments/0/leagues/{league}"
    out = _fetch(cfg, ids, season, url, periods)
    if cfg.get("pool_league"):                      # that league scores its own way: re-score in this team's league
        import league as L
        from platforms.yahoo import rescore
        out = [rescore(pl, L.settings().scoring) for pl in out]
    return out


def _fetch(cfg, ids, season, url, periods=None):
    out, fails, pick = [], 0, None
    ids = list(dict.fromkeys(int(i) for i in ids if i is not None))
    for k in range(0, len(ids), BATCH):
        part = ids[k:k + BATCH]
        tries = _variants(season, part, periods)
        tries = [tries[pick]] if pick is not None else list(enumerate(tries))
        ok = False
        for item in tries:
            i, (view, flt) = item if pick is None else (pick, item)
            try:
                r = requests.get(url, params=[("view", view)], cookies=cfg.get("cookies"),
                                 headers={"x-fantasy-filter": json.dumps(flt)}, timeout=30)
                if r.status_code >= 400:
                    if pick is None:
                        print(f"  game logs: format {i} ({view}) -> HTTP {r.status_code}: {r.text[:160]!r}")
                    continue
                js = r.json()
                got = 0
                for it in (js.get("players") if isinstance(js, dict) else js) or []:
                    pl = it.get("player") if isinstance(it, dict) and "player" in it else it
                    if isinstance(pl, dict):
                        out.append(pl)
                        got += 1
                if pick is None:
                    n5 = sum(1 for pl in out for s in pl.get("stats") or [] if s.get("statSplitTypeId") == 5)
                    print(f"  game logs: format {i} ({view}) works: {got} players, {n5} single-game entries")
                pick, ok = i, True
                break
            except Exception as e:
                if pick is None:
                    print(f"  game logs: format {i} ({view}) failed ({type(e).__name__}: {str(e)[:80]})")
        if not ok:
            fails += 1
            if fails >= 2 and not out:              # ESPN is not answering: stop asking
                break
    return out


def game_index(schedules):
    """{game id: (date_ms, home team id, away team id)} and {team id: abbrev}."""
    gi, abbr, by_tp = {}, {}, {}
    for t in (schedules.get("settings") or {}).get("proTeams", []):
        abbr[t.get("id")] = t.get("abbrev", "?")
        for sp, lst in (t.get("proGamesByScoringPeriod") or {}).items():
            for g in lst or []:
                gi[str(g.get("id"))] = (g.get("date") or 0, g.get("homeProTeamId"), g.get("awayProTeamId"))
                by_tp[(t.get("id"), str(sp))] = str(g.get("id"))
    return gi, abbr, by_tp


def parse_player(pl, gi, abbr, by_tp, season=None, now_ms=None, live=None, keep=KEEP):
    """Rows for one ESPN player record, newest first (only games he actually played this season).
    live = start times (ms) of games still being played: those rows are left out, because a build that runs during a
    game (the lock build at first puck) would otherwise save a half-played game as if it were final (2026-12-06:
    Barron's 12/6 row said 0.0, 0 G, 0:51 TOI while the game page showed his goal). The page fills tonight's games in
    from the live box score instead."""
    goalie = pl.get("defaultPositionId") == 5
    rows = {}
    for s in pl.get("stats") or []:
        if s.get("statSplitTypeId") != 5:
            continue
        if season is not None and s.get("seasonId") not in (None, season):    # ESPN also sends last season's games
            continue
        st = s.get("stats") or {}
        if _n(st, "30") < 1:                      # no game played that day
            continue
        tid = s.get("proTeamId") or pl.get("proTeamId")
        gid = str(s.get("externalId") or "") or by_tp.get((tid, str(s.get("scoringPeriodId"))), "")
        g = gi.get(gid) or gi.get(by_tp.get((tid, str(s.get("scoringPeriodId"))), ""))
        if not g:
            continue
        date, home, away = g
        if now_ms is not None and date > now_ms:          # never match a played game to a future date
            continue
        if live and any(abs(date - t) <= LIVE_TOL for t in live):     # still being played: not a final line yet
            continue
        is_home = 1 if home == tid else 0
        opp = abbr.get(away if is_home else home, "?")
        pts = _r1(s.get("appliedTotal") or 0)
        if goalie:
            row = [date, opp, is_home, pts, 1 if _n(st, GK["w"]) >= 1 else 0, int(_n(st, GK["ga"])),
                   int(_n(st, GK["sv"])), int(_n(st, GK["sa"])), 1 if _n(st, GK["so"]) >= 1 else 0, int(_n(st, GK["toi"]))]
        else:
            row = [date, opp, is_home, pts] + [int(_n(st, SK[k])) for k in ("g", "a", "sog", "hit", "blk")] \
                  + [int(_n(st, SK["toi"])), int(_n(st, SK["ppp"]))]
        ex = {k: int(_n(st, k)) for k in EXTRA["G" if goalie else "S"] if _n(st, k)}
        if ex:
            row.append(ex)
        rows[gid or f"{date}"] = row
    out = sorted(rows.values(), key=lambda r: -r[0])
    return out[:keep] if keep else out


def next_games(schedules, now_ms):
    """{team abbrev: [date_ms, opp abbrev, home]} for each team's next game that has not started."""
    gi, abbr, _ = game_index(schedules)
    nx = {}
    for date, home, away in gi.values():
        if not date or date <= now_ms:
            continue
        for tid, oid, h in ((home, away, 1), (away, home, 0)):
            a = abbr.get(tid)
            if a and (a not in nx or date < nx[a][0]):
                nx[a] = [date, abbr.get(oid, "?"), h]
    return nx


LIVE_TOL = 10 * 60 * 1000      # an ESPN game date and the NHL's start time agree within this
LIVE_FALLBACK = 4 * 3600 * 1000  # if the NHL can't be read, a game that started this recently counts as not final
NOT_OVER = {"FUT", "PRE", "LIVE", "CRIT"}


def live_starts(now_ms, get_day=None):
    """Start times (ms) of games that have begun but aren't over (today and yesterday, Eastern), from the NHL's
    score feed (the same one scheduler.py uses). None when it can't be read."""
    from datetime import datetime, timedelta, timezone
    if get_day is None:
        def get_day(day):
            r = requests.get(f"https://api-web.nhle.com/v1/score/{day}", timeout=15,
                             headers={"User-Agent": "fantasy-hockey-gamelog"})
            r.raise_for_status()
            return r.json()
    et = datetime.fromtimestamp(now_ms / 1000, timezone(timedelta(hours=-5)))
    out = []
    try:
        for d in (et.date(), et.date() - timedelta(days=1)):
            for g in (get_day(d.isoformat()) or {}).get("games", []):
                st = datetime.fromisoformat(str(g["startTimeUTC"]).replace("Z", "+00:00"))
                ms = int(st.timestamp() * 1000)
                if ms <= now_ms and str(g.get("gameState", "")).upper() in NOT_OVER:
                    out.append(ms)
    except Exception as e:
        print(f"  game logs: couldn't read NHL game states ({type(e).__name__}); recent games treated as not final")
        return None
    return out


def _live_or_guess(gi, now_ms, get_day=None):
    lv = live_starts(now_ms, get_day)
    if lv is None:                               # be safe: anything that started in the last 4 h waits for the next build
        lv = sorted({d for d, _, _ in gi.values() if d and now_ms - LIVE_FALLBACK < d <= now_ms})
    return lv


LAST_RAW = []


def build(cfg, data, site_data, now_ms, players=None):
    """The gamelog.json content. players = raw ESPN records (fetched here when None)."""
    ids = [p["id"] for p in site_data.get("mine", []) + site_data.get("fas", [])]
    for t in site_data.get("teams", []):
        ids += [p["id"] for p in t.get("players", [])]
    if players is None:
        players = fetch(cfg, ids)
    LAST_RAW[:] = players or []           # build.py reads ESPN's expected return dates from these (analyze.attach_returns)
    gi, abbr, by_tp = game_index(data["schedules"])
    live = _live_or_guess(gi, now_ms)
    logs = {}
    for pl in players:
        try:
            rows = parse_player(pl, gi, abbr, by_tp, cfg.get("season"), now_ms, live)
        except Exception:
            continue
        if rows and pl.get("id") is not None:
            logs[str(pl["id"])] = rows
    print(f"  game logs: {len(logs)} of {len(set(ids))} players")
    return {"v": now_ms, "nx": next_games(data["schedules"], now_ms), "p": logs}


# ---------------------------------------------------------------------------------------------------------------
# ON DEMAND: one player's log when his card opens and the build didn't fetch him (deep free agents from search,
# e.g. a 0%-rostered player). The build only asks ESPN for rostered players and the top free agents, so without this
# the card said "No games played" for a player who had played every night (Mangiapane, 2026-11-30).
# Served by GET /api/gamelog?ids=1,2 (server.py). Cached per player for OD_TTL; the NHL schedule for SCHED_TTL.
# ---------------------------------------------------------------------------------------------------------------
OD_TTL = 15 * 60
SCHED_TTL = 3 * 3600
OD_MAX = 10
_OD = {"sched": (0.0, None), "rows": {}}
_OD_LOCK = threading.Lock()


def _schedules(cfg, now_s, get):
    t, sched = _OD["sched"]
    if sched is None or now_s - t > SCHED_TTL:
        url = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{cfg['season']}"
        sched = get(url, cfg["cookies"], params=[("view", "proTeamSchedules_wl")])
        _OD["sched"] = (now_s, sched)
    return sched


def on_demand(cfg, ids, now_s=None, get=None, fetch_players=None, full=False):
    """{player id: rows} for these ids. A player ESPN didn't return is left out (the app says it couldn't load him,
    never "no games"). Raises when ESPN gives nothing at all.
    full: every game he played this season (one player only), for swiping back through the Game log chart (2026-12-17).
    Cached apart from the short logs, so a full log never stands in for a recent one or the other way round."""
    now_s = time.time() if now_s is None else now_s
    if get is None:
        import analyze as A
        get = A.espn_get
    ids = list(dict.fromkeys(int(i) for i in ids))[:1 if full else OD_MAX]
    key = (lambda i: ("f", i)) if full else (lambda i: i)
    with _OD_LOCK:
        out, need = {}, []
        for i in ids:
            c = _OD["rows"].get(key(i))
            if c and now_s - c[0] < OD_TTL:
                out[str(i)] = c[1]
            else:
                need.append(i)
        if not need:
            return out
        gi, abbr, by_tp = game_index(_schedules(cfg, now_s, get))
        live = _live_or_guess(gi, int(now_s * 1000))
        raw = ((fetch_players or fetch)(cfg, need, SEASON_PERIODS) if full else (fetch_players or fetch)(cfg, need)) or []
        if not raw:
            raise RuntimeError("ESPN didn't return the player")
        for pl in raw:
            pid = pl.get("id")
            if pid is None or int(pid) not in need:
                continue
            rows = parse_player(pl, gi, abbr, by_tp, cfg.get("season"), int(now_s * 1000), live, None if full else KEEP)
            _OD["rows"][key(int(pid))] = (now_s, rows)
            out[str(pid)] = rows
        if len(_OD["rows"]) > 3000:                 # keep the cache small
            _OD["rows"] = dict(sorted(_OD["rows"].items(), key=lambda kv: -kv[1][0])[:1500])
        return out
