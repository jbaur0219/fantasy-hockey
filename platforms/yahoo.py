"""
YAHOO ADAPTER (READ-ONLY): reads a Yahoo head-to-head points hockey league and hands the model the same shapes it gets
from ESPN, so a Yahoo team gets the same plan and advice. It never adds, drops or changes anything on Yahoo (the app's
Yahoo access is read-only anyway).

How it works
  Yahoo says WHO: the league's rules, every team's roster and lineup spots for today, the free agents and waiver players,
  this week's matchups and points, and the standings (Fantasy Sports API v2, format=json, the person's own sign-in).
  ESPN says HOW GOOD: each player's season, last-15 and projected stat lines, injury details and the NHL schedule, the
  same numbers the model uses for ESPN teams. Each Yahoo player is matched to ESPN's record by name (NHL team breaks a
  tie) and every stat line is re-scored with the Yahoo league's own points per stat. A player ESPN doesn't list keeps
  his Yahoo name, team and position with no stats, so the lineup counts stay right; the build log names him.

Yahoo requests (paths under https://fantasysports.yahooapis.com/fantasy/v2, see Yahoo's Fantasy Sports API guide):
  league/{key}/settings                 roster_positions, stat_categories, stat_modifiers, max_weekly_adds, max_adds,
                                        waiver_time, playoff_start_week, scoring_type
  league/{key}/standings                each team's outcome_totals (wins / losses / ties) and points_for
  league/{key}/scoreboard               this week's matchups: week, week_start, week_end, each team's team_points
  league/{key}/teams/roster             every team's players today, with selected_position
  league/{key}/teams/stats;type=date;date=YYYY-MM-DD    each team's points on one day (Points by day)
  league/{key}/players;status=FA|W;sort=AR;start=N;count=25   free agents / waiver players, best first
  game/{game key}/game_weeks            every fantasy week's start and end dates

Yahoo's JSON wraps records as lists of one-key dicts and collections as {"0": {...}, "count": n}; yahoo_link.flat and
yahoo_link.items unpack them.

Stats: Yahoo names each scored stat in the league settings (display_name G, A, PPP, SOG, HIT, BLK, W, SV ...). They are
translated to ESPN stat ids (YAHOO_STAT); "P" (points) counts as a goal plus an assist. A scored stat with no ESPN
equivalent (game-tying goals, save % ...) is left out and the app says so (LeagueSettings.approx).
"""
import copy
import re
import time
import unicodedata
from datetime import date, datetime, timedelta

import requests

from platforms.base import Platform
from platforms.espn import settings_from

API = "https://fantasysports.yahooapis.com/fantasy/v2"
ESPN_BASE = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}"
FA_MAX, WAIVER_MAX, PAGE = 200, 50, 25
POOL_LIMIT = 2500

# Yahoo stat (display name) -> ESPN stat ids. ESPN ids for G 13, A 14, SOG 29, HIT 31, BLK 32, PPP 38, SHP 39, GWG 22,
# W 1, L 2, SA 3, GA 4, SV 6, SO 7 are the ones this app already reads from ESPN (gamelog.py, analyze.py); +/- 15,
# PIM 17, PPG 18, PPA 19, SHG 20, SHA 21, FOW 23, FOL 24 follow ESPN's hockey stat table and are not yet checked
# against a real box score.
YAHOO_STAT = {"G": ("13",), "A": ("14",), "P": ("13", "14"), "+/-": ("15",), "PIM": ("17",), "PPG": ("18",),
              "PPA": ("19",), "PPP": ("38",), "SHG": ("20",), "SHA": ("21",), "SHP": ("39",), "GWG": ("22",),
              "SOG": ("29",), "FW": ("23",), "FL": ("24",), "HIT": ("31",), "BLK": ("32",),
              "W": ("1",), "L": ("2",), "GA": ("4",), "SA": ("3",), "SV": ("6",), "SHO": ("7",)}
# Yahoo's NHL stat ids, used when a stat comes without a display name
YAHOO_ID = {1: "G", 2: "A", 3: "P", 4: "+/-", 5: "PIM", 6: "PPG", 7: "PPA", 8: "PPP", 9: "SHG", 10: "SHA", 11: "SHP",
            12: "GWG", 14: "SOG", 16: "FW", 17: "FL", 19: "W", 20: "L", 22: "GA", 24: "SA", 25: "SV", 27: "SHO",
            31: "HIT", 32: "BLK"}
# Yahoo lineup spot -> ESPN lineup slot id (0 C, 1 LW, 2 RW, 3 F, 4 D, 5 G, 6 UTIL, 7 bench, 8 IR)
YAHOO_SLOT = {"C": 0, "LW": 1, "RW": 2, "F": 3, "W": 3, "D": 4, "G": 5, "UTIL": 6, "BN": 7, "IR": 8, "IR+": 8, "NA": 8}
YAHOO_POS = {"C": 1, "LW": 2, "RW": 3, "D": 4, "G": 5}               # ESPN defaultPositionId
YAHOO_INJ = {"DTD": "DAY_TO_DAY", "O": "OUT", "IR": "INJURY_RESERVE", "IR-LT": "INJURY_RESERVE",
             "IR-NR": "INJURY_RESERVE", "SUSP": "SUSPENSION", "NA": "OUT"}
# NHL team abbreviations written differently by the two sites -> one spelling
TEAM_ALIAS = {"TBL": "TB", "NJD": "NJ", "SJS": "SJ", "LAK": "LA", "WAS": "WSH", "MON": "MTL", "CLB": "CBJ",
              "UTA": "UTAH", "NAS": "NSH", "CAL": "CGY", "WIN": "WPG", "VEG": "VGK", "LV": "VGK", "ANH": "ANA",
              "PHO": "UTAH", "ARI": "UTAH"}


def _f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def _i(x, d=None):
    try:
        return int(x)
    except (TypeError, ValueError):
        return d


def team_abbr(a):
    a = str(a or "").upper()
    return TEAM_ALIAS.get(a, a)


def norm_name(n):
    n = unicodedata.normalize("NFKD", str(n or "")).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z ]", "", n.replace("-", " "))
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii"))


# ---------------------------------------------------------------- Yahoo's JSON
def _flat(x):
    import yahoo_link
    return yahoo_link.flat(x)


def _items(coll, key):
    import yahoo_link
    return yahoo_link.items(coll, key)


def _league_parts(js):
    """(league meta, {sub-resource name: value}) from a fantasy_content.league answer."""
    lg = (js.get("fantasy_content") or {}).get("league") or []
    if not isinstance(lg, list):
        return _flat(lg), {}
    meta, subs = _flat(lg[0] if lg else {}), {}
    for part in lg[1:]:
        if isinstance(part, dict):
            subs.update(part)
    return meta, subs


def _record(rec):
    """A Yahoo team or player record ([[meta pieces], {sub}, {sub}]) -> (meta dict, {sub name: value})."""
    rec = rec if isinstance(rec, list) else [rec]
    meta, subs = {}, {}
    for i, part in enumerate(rec):
        if i == 0 or isinstance(part, list):
            meta.update(_flat(part))
        elif isinstance(part, dict):
            subs.update(part)
    return meta, subs


def _teams(subs_or_coll):
    coll = subs_or_coll.get("teams") if isinstance(subs_or_coll, dict) and "teams" in subs_or_coll else subs_or_coll
    if isinstance(coll, list):                              # standings wraps the collection in a one-item list
        coll = next((c.get("teams") for c in coll if isinstance(c, dict) and "teams" in c), {})
    return [_record(t) for t in _items(coll or {}, "team")]


def _team_num(meta):
    n = _i(meta.get("team_id"))
    if n is None and ".t." in str(meta.get("team_key") or ""):
        n = _i(str(meta["team_key"]).rsplit(".t.", 1)[1])
    return n


def _players(coll):
    return [_record(p) for p in _items(coll or {}, "player")]


def _roster_players(subs):
    ro = subs.get("roster") or {}
    if isinstance(ro, list):
        ro = _flat(ro)
    for k, v in ro.items():
        if k.isdigit() and isinstance(v, dict) and "players" in v:
            return _players(v["players"])
    return _players(ro.get("players") or {})


def is_keeper(v):
    """Yahoo's is_keeper on a rostered player: 1 / "1", or {"status": ..., "kept": ...} with either set."""
    if isinstance(v, dict):
        return any(str(v.get(k) or "").lower() in ("1", "true") for k in ("status", "kept"))
    return str(v or "").lower() in ("1", "true")


def _logo(meta):
    for lg in meta.get("team_logos") or []:
        url = ((lg or {}).get("team_logo") or {}).get("url")
        if isinstance(url, str) and url.startswith("https://"):
            return url
    return ""


# ---------------------------------------------------------------- settings
def translate_scoring(settings):
    """(ESPN scoringItems, [notes]) from Yahoo's stat_categories + stat_modifiers."""
    names = {}
    for s in ((settings.get("stat_categories") or {}).get("stats") or []):
        st = (s or {}).get("stat") or {}
        if st.get("stat_id") is not None:
            names[_i(st["stat_id"])] = str(st.get("display_name") or st.get("abbr") or "").upper()
    pts, notes = {}, []
    for s in ((settings.get("stat_modifiers") or {}).get("stats") or []):
        st = (s or {}).get("stat") or {}
        sid, val = _i(st.get("stat_id")), _f(st.get("value"))
        if sid is None or not val:
            continue
        nm = names.get(sid) or YAHOO_ID.get(sid, "")
        if nm == "SV%":
            nm = "SVP"
        ids = YAHOO_STAT.get(nm)
        if not ids:
            notes.append(f"Yahoo scores {nm or f'stat {sid}'} ({val:g}); the model leaves it out")
            continue
        for e in ids:
            pts[e] = pts.get(e, 0.0) + val
    return [{"statId": int(k), "points": v, "pointsOverrides": {}} for k, v in sorted(pts.items(), key=lambda x: int(x[0]))], notes


def translate_slots(settings):
    counts, notes = {}, []
    for rp in settings.get("roster_positions") or []:
        r = (rp or {}).get("roster_position") or {}
        pos, n = str(r.get("position") or "").upper(), _i(r.get("count"), 0) or 0
        if not pos or n <= 0:
            continue
        sid = YAHOO_SLOT.get(pos)
        if sid is None:
            notes.append(f"Yahoo lineup spot {pos} counted as bench")
            sid = 7
        counts[str(sid)] = counts.get(str(sid), 0) + n
    return counts, notes


def _weeks_from(js):
    """{week number: (start date, end date)} from game/{key}/game_weeks."""
    g = (js.get("fantasy_content") or {}).get("game") or []
    coll = {}
    for part in (g if isinstance(g, list) else [g]):
        if isinstance(part, dict) and "game_weeks" in part:
            coll = part["game_weeks"]
    out = {}
    for w in _items(coll, "game_week"):
        w = _flat(w)
        try:
            out[int(w["week"])] = (date.fromisoformat(w["start"]), date.fromisoformat(w["end"]))
        except (KeyError, ValueError, TypeError):
            continue
    return out


# ---------------------------------------------------------------- the adapter

def yahoo_weekly(deadline):
    """Yahoo's weekly_deadline setting: empty / "intraday" for daily lineups (Daily - Tomorrow / Daily - Today), a day of
    the week (a number or name) or "weekly" when the league sets lineups once a week."""
    d = str(deadline or "").strip().lower()
    if not d or d in ("intraday", "daily", "0", "none", "null", "false"):
        return False
    return d.isdigit() or "week" in d or d[:3] in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

class Yahoo(Platform):
    name = "yahoo"

    def __init__(self, cfg, get=None, espn_get=None):
        super().__init__(cfg)
        self._get = get                    # tests: path -> Yahoo JSON
        self._espn = espn_get              # tests: (url, cookies, params, headers) -> ESPN JSON
        self._data = None
        self._league = None
        self.unmatched = []

    # -- network
    def y(self, path):
        if self._get:
            return self._get(path)
        tok = self.cfg.get("yahoo_token")
        if not tok:
            raise ValueError("no Yahoo sign-in for this build (Connect Yahoo again)")
        r = requests.get(f"{API}/{path}", params={"format": "json"}, headers={"Authorization": f"Bearer {tok}"},
                         timeout=30)
        if r.status_code in (401, 403):
            raise ValueError("Yahoo turned the sign-in down. Connect Yahoo again")
        r.raise_for_status()
        return r.json()

    def e(self, url, params=None, headers=None):
        if self._espn:
            return self._espn(url, self.cfg.get("cookies") or {}, params=params, headers=headers)
        import analyze as A
        return A.espn_get(url, self.cfg.get("cookies") or {}, params=params, headers=headers)

    def today(self):
        ms = self.cfg.get("now_ms") or time.time() * 1000
        return _et_date(ms)

    # -- the interface
    def fetch_all(self):
        if self._data is None:
            self._read()
        return self._data

    def fetch_league(self):
        if self._league is None:
            self._read()
        return self._league

    def settings(self, league):
        s = settings_from(league, self.cfg.get("league", ""))
        s.platform = "yahoo"
        notes = list(((league or {}).get("_yahoo") or {}).get("notes") or [])
        if s.approx:
            notes.insert(0, s.approx)
        s.approx = "; ".join(notes) or None
        return s

    # -- the work
    def _read(self):
        cfg, lk = self.cfg, self.cfg["league"]
        base = ESPN_BASE.format(season=cfg["season"])
        schedules = self.e(base, params=[("view", "proTeamSchedules_wl")])
        abbr_id = {team_abbr(t.get("abbrev")): t.get("id") for t in (schedules.get("settings") or {}).get("proTeams") or []}
        day_sp = _day_map(schedules)
        today = self.today()
        sp_today = _sp_for(day_sp, today)

        meta, subs = _league_parts(self.y(f"league/{lk}/settings"))
        st = _flat(subs.get("settings") or {})
        if str(st.get("scoring_type") or meta.get("scoring_type") or "") not in ("headpoint", ""):
            raise ValueError(f"Yahoo league scoring is {st.get('scoring_type')}: only head-to-head points is supported")
        scoring, notes = translate_scoring(st)
        if not scoring:
            raise ValueError("couldn't read the Yahoo league's points per stat")
        pts = {str(i["statId"]): i["points"] for i in scoring}
        counts, n2 = translate_slots(st)
        notes += n2
        cur_week = _i(meta.get("current_week"), 1) or 1

        # the fantasy weeks (game_weeks); the current week's dates also come with the scoreboard
        weeks = {}
        try:
            weeks = _weeks_from(self.y(f"game/{str(lk).split('.')[0]}/game_weeks"))
        except Exception as ex:                                     # the scoreboard still gives this week's dates
            print(f"  yahoo: week dates read from this week only ({type(ex).__name__})")
        _, sb = _league_parts(self.y(f"league/{lk}/scoreboard"))
        sbd = sb.get("scoreboard") or {}
        matchups = []
        for k, v in sbd.items():
            if k.isdigit() and isinstance(v, dict) and "matchups" in v:
                matchups = [_flat(m) if not isinstance(m, dict) else m for m in _items(v["matchups"], "matchup")]
        if matchups:
            m0 = matchups[0]
            try:
                weeks[_i(m0.get("week"), cur_week)] = (date.fromisoformat(m0["week_start"]),
                                                       date.fromisoformat(m0["week_end"]))
            except (KeyError, ValueError, TypeError):
                pass
        first = _i(meta.get("start_week"), 1) or 1
        last = _i(meta.get("end_week"), max(weeks or [cur_week])) or cur_week
        w_start, w_end = weeks.get(cur_week, (today - timedelta(days=today.weekday()),
                                              today - timedelta(days=today.weekday()) + timedelta(days=6)))
        mp_days = {str(w): (e - s).days + 1 for w, (s, e) in weeks.items()}
        mp_days.setdefault(str(cur_week), (w_end - w_start).days + 1)
        periods = {str(w): list(range(-(-int(mp_days.get(str(w), 7)) // 7))) for w in range(first, last + 1)}

        wk_adds, season_adds = _i(st.get("max_weekly_adds")), _i(st.get("max_adds"))
        acq = {"matchupAcquisitionLimit": wk_adds if wk_adds and wk_adds > 0 else -1,
               "acquisitionLimit": season_adds if season_adds and season_adds > 0 else -1,
               "matchupLimitPerScoringPeriod": False}
        if _i(st.get("waiver_time")) is not None:
            acq["waiverHours"] = 24 * _i(st.get("waiver_time"))
        weekly = yahoo_weekly(st.get("weekly_deadline"))
        if not weekly:
            notes.append("Yahoo locks each player at his own game; the plan still treats the day's first puck drop as the "
                         "deadline")

        # ESPN's numbers for every NHL player, re-scored in this league's points
        pool = self._espn_pool(base)
        index = _index(pool)

        def player(pm, status=None):
            """ESPN-shaped player record for one Yahoo player (meta dict)."""
            nm = (pm.get("name") or {}).get("full") if isinstance(pm.get("name"), dict) else pm.get("name")
            ab = team_abbr(pm.get("editorial_team_abbr"))
            pos = str(pm.get("primary_position") or str(pm.get("display_position") or "").split(",")[0]).upper()
            hit = _match(index, nm, ab, pos, abbr_id)
            ystat = YAHOO_INJ.get(str(pm.get("status") or "").upper())
            if hit:
                p = rescore(hit, pts)
                if ystat and p.get("injuryStatus") in (None, "ACTIVE"):
                    p["injuryStatus"] = ystat
                return p
            self.unmatched.append(nm)
            return {"id": -(_i(pm.get("player_id"), 0) or abs(hash(nm)) % 10 ** 6), "fullName": nm or "?",
                    "defaultPositionId": YAHOO_POS.get(pos, 1), "proTeamId": abbr_id.get(ab),
                    "injuryStatus": ystat or "ACTIVE", "stats": [], "ownership": {}}

        # standings: names, records, logos
        _, ss = _league_parts(self.y(f"league/{lk}/standings"))
        teams, names = [], {}
        for tm, tsubs in _teams(ss.get("standings") or {}):
            tid = _team_num(tm)
            if tid is None:
                continue
            ts = tsubs.get("team_standings") or {}
            ot = ts.get("outcome_totals") or {}
            names[tid] = str(tm.get("name") or f"Team {tid}")
            teams.append({"id": tid, "name": names[tid], "logo": _logo(tm),
                          "record": {"overall": {"wins": _i(ot.get("wins"), 0), "losses": _i(ot.get("losses"), 0),
                                                 "ties": _i(ot.get("ties"), 0),
                                                 "pointsFor": _f(ts.get("points_for"))}}})

        # every team's roster today
        _, rs = _league_parts(self.y(f"league/{lk}/teams/roster"))
        rteams, keepers = [], 0
        for tm, tsubs in _teams(rs):
            tid = _team_num(tm)
            if tid is None:
                continue
            entries, kept = [], 0
            for pm, psubs in _roster_players(tsubs):
                kept += 1 if is_keeper(pm.get("is_keeper")) else 0
                sel = _flat(psubs.get("selected_position") or {})
                slot = YAHOO_SLOT.get(str(sel.get("position") or "BN").upper(), 7)
                pl = player(pm)
                entries.append({"playerId": pl["id"], "lineupSlotId": slot, "playerPoolEntry": {"player": pl}})
            keepers = max(keepers, kept)
            rteams.append({"id": tid, "name": names.get(tid) or str(tm.get("name") or f"Team {tid}"),
                           "logo": _logo(tm), "roster": {"entries": entries}})
            if tid not in names:
                teams.append({"id": tid, "name": str(tm.get("name") or f"Team {tid}"), "logo": _logo(tm),
                              "record": {"overall": {}}})

        # free agents and waiver players, best first
        held = {e["playerId"] for t in rteams for e in t["roster"]["entries"]}
        fas, seen = [], set()
        for status, cap, tag in (("W", WAIVER_MAX, "WAIVERS"), ("FA", FA_MAX, "FREEAGENT")):
            for start in range(0, cap, PAGE):
                _, ps = _league_parts(self.y(f"league/{lk}/players;status={status};sort=AR;start={start};count={PAGE}"))
                got = _players(ps.get("players") or {})
                for pm, _ in got:
                    pl = player(pm)
                    if pl["id"] in held or pl["id"] in seen:
                        continue
                    seen.add(pl["id"])
                    fas.append({"player": pl, "status": tag})
                if len(got) < PAGE:
                    break

        # this week's matchups, with each team's points on every day played so far
        sp0 = _sp_for(day_sp, w_start)
        by_day = {}
        d = w_start
        while d <= min(today, w_end):
            try:
                _, ds = _league_parts(self.y(f"league/{lk}/teams/stats;type=date;date={d.isoformat()}"))
                for tm, tsubs in _teams(ds):
                    tp = tsubs.get("team_points") or {}
                    by_day.setdefault(_team_num(tm), {})[str(sp0 + (d - w_start).days)] = _f(tp.get("total"))
            except Exception as ex:                             # Points by day is an extra
                print(f"  yahoo: points by day unread for {d.isoformat()} ({type(ex).__name__})")
            d += timedelta(days=1)
        schedule = []
        for m in matchups:
            sides = []
            for k, v in m.items():
                if k.isdigit() and isinstance(v, dict) and "teams" in v:
                    for tm, tsubs in _teams(v):
                        tid = _team_num(tm)
                        tot = _f((tsubs.get("team_points") or {}).get("total"))
                        pbs = dict(by_day.get(tid) or {}) or {str(sp0): 0.0}
                        sides.append({"teamId": tid, "totalPoints": tot, "pointsByScoringPeriod": pbs})
            if len(sides) == 2:
                schedule.append({"matchupPeriodId": _i(m.get("week"), cur_week), "home": sides[0], "away": sides[1]})

        lname = str(meta.get("name") or "Yahoo league")
        self._league = {
            "id": lk, "settings": {
                "name": lname,
                "rosterSettings": {"lineupSlotCounts": counts, "lineupLocktimeType": "YAHOO_WEEKLY" if weekly else "YAHOO_PER_GAME"},
                "scoringSettings": {"scoringType": "H2H_POINTS", "scoringItems": scoring},
                "acquisitionSettings": acq,
                "draftSettings": {"keeperCount": keepers},       # Yahoo has no league setting: most keepers on a team
                "scheduleSettings": {"matchupPeriods": periods, "matchupPeriodDays": mp_days,
                                     "playoffStartWeek": _i(st.get("playoff_start_week"))}},
            "status": {"currentMatchupPeriod": cur_week, "latestScoringPeriod": sp_today},
            "teams": teams, "schedule": schedule, "_yahoo": {"notes": notes, "unmatched": list(self.unmatched)}}
        self._data = {"roster": {"scoringPeriodId": sp_today, "teams": rteams}, "schedules": schedules,
                      "free_agents": {"players": fas}}
        if self.unmatched:
            print(f"  yahoo: {len(self.unmatched)} player(s) not found in ESPN's stats: {', '.join(self.unmatched[:12])}")

    def _espn_pool(self, base):
        """Every NHL player ESPN lists, with season / last-15 / projected stat lines. Read through the league in
        cfg['pool_league'] (the operator's ESPN league; the numbers are re-scored, so its scoring doesn't matter)."""
        pl = self.cfg.get("pool_league")
        if not pl:
            raise ValueError("no ESPN league to read player stats from (ESPN_POOL_LEAGUE)")
        import json
        ff = {"players": {"filterStatus": {"value": ["FREEAGENT", "WAIVERS", "ONTEAM"]},
                          "filterSlotIds": {"value": list(range(0, 26))}, "limit": POOL_LIMIT,
                          "sortPercOwned": {"sortPriority": 1, "sortAsc": False}}}
        js = self.e(f"{base}/segments/0/leagues/{pl}", params=[("view", "kona_player_info")],
                    headers={"x-fantasy-filter": json.dumps(ff)})
        out = [(e.get("player") or {}) for e in js.get("players") or []]
        out = [p for p in out if p.get("id") is not None]
        if not out:
            raise ValueError("ESPN listed no players")
        return out


# ---------------------------------------------------------------- helpers
def _et_date(ms):
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(ms / 1000, ZoneInfo("America/New_York")).date()
    except Exception:
        return datetime.utcfromtimestamp(ms / 1000 - 5 * 3600).date()


def _day_map(schedules):
    """{date: ESPN scoring period} from the NHL schedule's game dates."""
    out = {}
    for t in (schedules.get("settings") or {}).get("proTeams") or []:
        for sp, gl in (t.get("proGamesByScoringPeriod") or {}).items():
            for g in gl or []:
                if g.get("date"):
                    d = _et_date(g["date"])
                    out[d] = min(out.get(d, 10 ** 6), int(sp))
    return out


def _sp_for(day_sp, d):
    """ESPN's scoring period for a date: exact when NHL games are played that day, else counted from the nearest day."""
    if d in day_sp:
        return day_sp[d]
    if not day_sp:
        return 1
    near = min(day_sp, key=lambda k: abs((k - d).days))
    return max(1, day_sp[near] + (d - near).days)


def _index(pool):
    idx = {}
    for p in pool:
        idx.setdefault(norm_name(p.get("fullName")), []).append(p)
    return idx


def _match(index, name, abbr, pos, abbr_id):
    c = index.get(norm_name(name)) or []
    if len(c) <= 1:
        return c[0] if c else None
    tid = abbr_id.get(abbr)
    same = [p for p in c if p.get("proTeamId") == tid] or c
    if len(same) > 1 and pos in YAHOO_POS:
        g = [p for p in same if (p.get("defaultPositionId") == 5) == (pos == "G")]
        same = g or same
    return same[0]


def rescore(pl, pts):
    """A copy of an ESPN player whose every stat line's appliedTotal is this league's points for that line."""
    p = copy.copy(pl)
    p["stats"] = []
    for s in pl.get("stats") or []:
        s2 = dict(s)
        raw = s.get("stats") or {}
        s2["appliedTotal"] = round(sum(_f(raw.get(k)) * v for k, v in pts.items()), 2)
        p["stats"].append(s2)
    return p
