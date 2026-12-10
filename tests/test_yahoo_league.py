#!/usr/bin/env python3
"""Advice for Yahoo teams (2026-12-10): platforms/yahoo.py reads a Yahoo head-to-head points league into the shapes the
model reads from ESPN. Yahoo's answers below follow the JSON layout of Yahoo's Fantasy Sports API (records as lists of
one-key dicts, collections as {"0": ..., "count": n}); no real Yahoo points league was available to record yet.
Run:  python -m unittest discover tests"""
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze as A  # noqa: E402
import dashboard as D  # noqa: E402
import platforms  # noqa: E402
from platforms import yahoo as Y  # noqa: E402

LK = "465.l.777"
SEASON = 2027
NOW = int(datetime(2026, 12, 9, 17, 0, tzinfo=timezone.utc).timestamp() * 1000)   # Wed Dec 9, noon ET


def ms(day):                       # 7 PM ET on Dec <day> 2026
    return int(datetime(2026, 12, day + 1, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)


# ---------------------------------------------------------------- ESPN: NHL schedule + player stats
EDM, TOR, CAR, NYI = 6, 21, 7, 12
SCHED = {"settings": {"proTeams": [
    {"id": EDM, "abbrev": "Edm", "proGamesByScoringPeriod": {str(60 + i): [{"date": ms(7 + i), "homeProTeamId": EDM,
                                                                             "awayProTeamId": TOR}] for i in (0, 2, 4)}},
    {"id": TOR, "abbrev": "Tor", "proGamesByScoringPeriod": {str(60 + i): [{"date": ms(7 + i), "homeProTeamId": EDM,
                                                                             "awayProTeamId": TOR}] for i in (0, 2, 4)}},
    {"id": CAR, "abbrev": "Car", "proGamesByScoringPeriod": {"61": [{"date": ms(8), "homeProTeamId": CAR,
                                                                     "awayProTeamId": NYI}]}},
    {"id": NYI, "abbrev": "NYI", "proGamesByScoringPeriod": {"61": [{"date": ms(8), "homeProTeamId": CAR,
                                                                     "awayProTeamId": NYI}]}},
]}}


def esp(pid, name, pos, team, season_stats, applied=999.0):
    return {"id": pid, "fullName": name, "defaultPositionId": pos, "proTeamId": team, "injuryStatus": "ACTIVE",
            "ownership": {"percentOwned": 50.0},
            "stats": [{"id": f"00{SEASON}", "appliedTotal": applied, "stats": season_stats},
                      {"id": f"10{SEASON}", "appliedTotal": applied, "stats": {k: v * 3 for k, v in season_stats.items()}}]}


SK = lambda g, a, sog, hit, blk, gp: {"13": g, "14": a, "29": sog, "31": hit, "32": blk, "38": 0, "30": gp}
POOL = [esp(1, "Connor McDavid", 1, EDM, SK(10, 20, 80, 10, 5, 25)),
        esp(2, "Auston Matthews", 1, TOR, SK(15, 10, 100, 20, 10, 25)),
        esp(3, "Darnell Nurse", 4, EDM, SK(2, 8, 40, 30, 40, 25)),
        esp(4, "Joseph Woll", 5, TOR, {"1": 8, "4": 30, "6": 400, "3": 430, "7": 1, "30": 14}),
        esp(5, "Sebastian Aho", 1, CAR, SK(9, 12, 60, 10, 10, 25)),
        esp(6, "Sebastian Aho", 4, NYI, SK(1, 5, 30, 20, 30, 25)),
        esp(7, "Leon Draisaitl", 1, EDM, SK(14, 16, 70, 10, 5, 25)),
        esp(8, "Tim Stützle", 1, 14, SK(8, 14, 60, 10, 5, 25))]


def espn_get(url, cookies, params=None, headers=None):
    if "proTeamSchedules_wl" in str(params):
        return SCHED
    assert url.endswith("/leagues/557638258"), url          # player stats come only through the pool league
    return {"players": [{"player": p} for p in POOL]}


# ---------------------------------------------------------------- Yahoo answers
def league(meta, *subs):
    return {"fantasy_content": {"league": [meta, *subs]}}


META = {"league_key": LK, "name": "College Buddies", "season": "2026", "current_week": "9", "start_week": "1",
        "end_week": "24", "scoring_type": "headpoint"}


def stat(sid, name, pt="P"):
    return {"stat": {"stat_id": sid, "enabled": "1", "name": name, "display_name": name, "position_type": pt}}


def mod(sid, v):
    return {"stat": {"stat_id": sid, "value": str(v)}}


SETTINGS = league(META, {"settings": [{
    "scoring_type": "headpoint", "max_weekly_adds": "4", "max_adds": "", "waiver_time": "2", "playoff_start_week": "22",
    "roster_positions": [{"roster_position": {"position": p, "position_type": "P", "count": n}}
                         for p, n in (("C", 2), ("LW", 2), ("RW", 2), ("D", 4), ("Util", 1), ("G", 2), ("BN", 4),
                                      ("IR+", 2))],
    "stat_categories": {"stats": [stat(1, "G"), stat(2, "A"), stat(3, "P"), stat(14, "SOG"), stat(31, "HIT"),
                                  stat(32, "BLK"), stat(13, "GTG"), stat(19, "W", "G"), stat(22, "GA", "G"),
                                  stat(25, "SV", "G"), stat(27, "SHO", "G")]},
    "stat_modifiers": {"stats": [mod(1, 3), mod(2, 2), mod(3, 0.5), mod(14, 0.5), mod(31, 0.25), mod(32, 0.5),
                                 mod(13, 1), mod(19, 4), mod(22, -2), mod(25, 0.2), mod(27, 3)]}}]})


def team(n, name):
    return [{"team_key": f"{LK}.t.{n}"}, {"team_id": str(n)}, {"name": name},
            {"team_logos": [{"team_logo": {"size": "large", "url": f"https://s.yimg.com/logo{n}.png"}}]}]


def coll(key, recs):
    out = {str(i): {key: r} for i, r in enumerate(recs)}
    out["count"] = len(recs)
    return out


STANDINGS = league(META, {"standings": [{"teams": coll("team", [
    [team(1, "Puck Yeah"), {"team_standings": {"rank": "2", "outcome_totals": {"wins": "5", "losses": "3", "ties": "0"},
                                               "points_for": "812.5"}}],
    [team(2, "Cat Team"), {"team_standings": {"rank": "1", "outcome_totals": {"wins": "6", "losses": "2", "ties": "0"},
                                              "points_for": "850.0"}}]])}]})


def yp(pid, name, abbr, pos, status=None):
    meta = [{"player_key": f"465.p.{pid}"}, {"player_id": str(pid)}, {"name": {"full": name}},
            {"editorial_team_abbr": abbr}, {"display_position": pos}, {"primary_position": pos.split(",")[0]}]
    if status:
        meta.append({"status": status})
    return meta


def rp(meta, slot):
    return [meta, {"selected_position": [{"coverage_type": "date", "date": "2026-12-09"}, {"position": slot}]}]


ROSTERS = league(META, {"teams": coll("team", [
    [team(1, "Puck Yeah"), {"roster": {"coverage_type": "date", "date": "2026-12-09", "0": {"players": coll("player", [
        rp(yp(6743, "Connor McDavid", "Edm", "C"), "C"),
        rp(yp(5500, "Darnell Nurse", "Edm", "D"), "D"),
        rp(yp(7001, "Joseph Woll", "Tor", "G"), "G"),
        rp(yp(6400, "Sebastian Aho", "NYI", "D"), "BN"),
        rp(yp(9999, "Nobody Knows", "Tor", "LW", "IR"), "IR+")])}}}],
    [team(2, "Cat Team"), {"roster": {"0": {"players": coll("player", [
        rp(yp(6000, "Auston Matthews", "Tor", "C"), "C")])}}}]])})

SCOREBOARD = league(META, {"scoreboard": {"week": "9", "0": {"matchups": coll("matchup", [{
    "week": "9", "week_start": "2026-12-07", "week_end": "2026-12-13", "status": "midevent",
    "0": {"teams": coll("team", [[team(1, "Puck Yeah"), {"team_points": {"coverage_type": "week", "total": "41.5"}}],
                                 [team(2, "Cat Team"), {"team_points": {"coverage_type": "week", "total": "38"}}]])}}])}}})


def day_stats(a, b):
    return league(META, {"teams": coll("team", [[team(1, "Puck Yeah"), {"team_points": {"total": str(a)}}],
                                                [team(2, "Cat Team"), {"team_points": {"total": str(b)}}]])})


WEEKS = {"fantasy_content": {"game": [{"game_key": "465", "code": "nhl"}, {"game_weeks": coll("game_week", [
    {"week": "1", "start": "2026-10-07", "end": "2026-10-18"},
    {"week": "9", "start": "2026-12-07", "end": "2026-12-13"}])}]}}


def players(*recs):
    return league(META, {"players": coll("player", [[r] for r in recs])})


ANSWERS = {
    f"league/{LK}/settings": SETTINGS, f"league/{LK}/standings": STANDINGS, f"league/{LK}/teams/roster": ROSTERS,
    f"league/{LK}/scoreboard": SCOREBOARD, "game/465/game_weeks": WEEKS,
    f"league/{LK}/teams/stats;type=date;date=2026-12-07": day_stats(20, 18),
    f"league/{LK}/teams/stats;type=date;date=2026-12-08": day_stats(10.5, 20),
    f"league/{LK}/teams/stats;type=date;date=2026-12-09": day_stats(11, 0),
    f"league/{LK}/players;status=W;sort=AR;start=0;count=25": players(yp(8888, "Tim Stutzle", "Ott", "C")),
    f"league/{LK}/players;status=FA;sort=AR;start=0;count=25": players(
        yp(6600, "Leon Draisaitl", "Edm", "C"), yp(5501, "Darnell Nurse", "Edm", "D")),   # lag: Nurse is rostered
}


def adapter(answers=ANSWERS):
    cfg = {"platform": "yahoo", "league": LK, "team": 1, "season": SEASON, "pool_league": "557638258",
           "cookies": {}, "now_ms": NOW}
    return platforms.get(cfg).__class__(cfg, get=lambda path: answers[path], espn_get=espn_get)


class Reading(unittest.TestCase):
    def setUp(self):
        self.y = adapter()
        self.data = self.y.fetch_all()
        self.league = self.y.fetch_league()

    def test_scoring_translated_to_espn_stats(self):
        pts = {str(i["statId"]): i["points"] for i in self.league["settings"]["scoringSettings"]["scoringItems"]}
        self.assertEqual(pts["13"], 3.5)              # a goal: G 3 + P 0.5
        self.assertEqual(pts["14"], 2.5)              # an assist: A 2 + P 0.5
        self.assertEqual((pts["29"], pts["31"], pts["32"]), (0.5, 0.25, 0.5))
        self.assertEqual((pts["1"], pts["4"], pts["6"], pts["7"]), (4.0, -2.0, 0.2, 3.0))
        s = self.y.settings(self.league)
        self.assertEqual(s.platform, "yahoo")
        self.assertIn("GTG", s.approx)                # scored by Yahoo, no ESPN stat: the app says so

    def test_rules(self):
        s = self.y.settings(self.league)
        self.assertEqual(s.lineup, {"F": 6, "D": 4, "UTIL": 1, "G": 2})
        self.assertEqual((s.bench, s.ir), (4, 2))
        self.assertEqual(s.moves["weekly"], 4)
        self.assertIsNone(s.moves["season"])
        self.assertEqual(s.waiver_hours, 48)
        self.assertEqual(D.matchup_length(self.league, 9), 7)
        self.assertEqual(D.matchup_length(self.league, 1), 12)     # Yahoo's long first week, exactly

    def test_players_matched_and_rescored(self):
        me = next(t for t in self.data["roster"]["teams"] if t["id"] == 1)
        by = {e["playerPoolEntry"]["player"]["fullName"]: e for e in me["roster"]["entries"]}
        mcd = by["Connor McDavid"]
        self.assertEqual(mcd["playerId"], 1)                         # ESPN's id: game logs, NHL stats, roles all work
        self.assertEqual(mcd["lineupSlotId"], 0)
        self.assertEqual(mcd["playerPoolEntry"]["player"]["stats"][0]["appliedTotal"],
                         10 * 3.5 + 20 * 2.5 + 80 * 0.5 + 10 * 0.25 + 5 * 0.5)
        self.assertEqual(by["Sebastian Aho"]["playerId"], 6)         # same name: the Islanders defenseman, by team
        self.assertEqual(by["Sebastian Aho"]["lineupSlotId"], 7)
        woll = by["Joseph Woll"]["playerPoolEntry"]["player"]["stats"][0]["appliedTotal"]
        self.assertAlmostEqual(woll, 8 * 4 - 30 * 2 + 400 * 0.2 + 3)
        nk = by["Nobody Knows"]                                      # not on ESPN: kept, no stats, on IR
        self.assertLess(nk["playerId"], 0)
        self.assertEqual(nk["lineupSlotId"], 8)
        self.assertEqual(nk["playerPoolEntry"]["player"]["injuryStatus"], "INJURY_RESERVE")
        self.assertIn("Nobody Knows", self.league["_yahoo"]["unmatched"])

    def test_free_agents(self):
        fas = {e["player"]["fullName"]: e["status"] for e in self.data["free_agents"]["players"]}
        self.assertEqual(fas, {"Tim Stützle": "WAIVERS", "Leon Draisaitl": "FREEAGENT"})   # accents matched; Nurse held

    def test_matchup_and_days(self):
        self.assertEqual(self.data["roster"]["scoringPeriodId"], 62)        # Wed Dec 9 = ESPN day 62
        self.assertEqual(self.league["status"]["currentMatchupPeriod"], 9)
        m = self.league["schedule"][0]
        self.assertEqual((m["home"]["teamId"], m["home"]["totalPoints"]), (1, 41.5))
        self.assertEqual(m["home"]["pointsByScoringPeriod"], {"60": 20.0, "61": 10.5, "62": 11.0})
        self.assertEqual(D.matchup_periods(m, 9, 7), (60, 66))
        t = {t["id"]: t for t in self.league["teams"]}
        self.assertEqual(D.record_of(t[1]), (5, 3, 0, 812.5))
        self.assertTrue(t[2]["logo"].startswith("https://"))

    def test_the_model_reads_it(self):
        cfg = {"league": LK, "team": 1, "season": SEASON}
        import league as L
        try:
            L.install(self.y.settings(self.league))
            with mock.patch.object(D, "start_prob", lambda p, st: 0.6):     # another test file swaps it for its own
                ctx = D.build_context(cfg, self.data, self.league, {}, NOW)
        finally:
            L.reset()
        self.assertEqual(ctx["league_name"], "College Buddies")
        self.assertEqual(ctx["my_name"], "Puck Yeah")
        self.assertEqual(ctx["matchup"]["opp_name"], "Cat Team")
        self.assertEqual(ctx["matchup"]["me_now"], 41.5)
        self.assertEqual(ctx["matchup"]["days_left"], 5)                    # Wed through Sun
        self.assertEqual(ctx["matchup"]["move_limit"], 4)
        names = {p["name"] for p in ctx["mine"]}
        self.assertIn("Connor McDavid", names)
        self.assertGreater(next(p for p in ctx["mine"] if p["name"] == "Connor McDavid")["ppg"], 5)


class Refusals(unittest.TestCase):
    def test_categories_league_refused(self):
        bad = dict(ANSWERS)
        bad[f"league/{LK}/settings"] = league(META, {"settings": [{"scoring_type": "head"}]})
        with self.assertRaises(ValueError):
            adapter(bad).fetch_all()

    def test_no_espn_league_reads_for_a_yahoo_team(self):
        env = {"PLATFORM": "yahoo", "LEAGUE_ID": LK, "TEAM_ID": "1", "SEASON": "2026", "YAHOO_TOKEN": "t",
               "ESPN_POOL_LEAGUE": "557638258", "ESPN_S2": "", "SWID": ""}
        try:
            with mock.patch.dict(os.environ, env):
                cfg = A.get_config()
            self.assertEqual((cfg["platform"], cfg["season"], cfg["yahoo_season"]), ("yahoo", 2027, 2026))
            with self.assertRaises(ValueError):                             # lineups, claims... skip themselves
                A.espn_get(f"https://x/seasons/2027/segments/0/leagues/{LK}", {})
            with mock.patch.object(A.requests, "get") as g:                 # the stats read still goes through
                g.return_value.status_code = 200
                g.return_value.json.return_value = {}
                A.espn_get("https://x/seasons/2027/segments/0/leagues/557638258", {})
                A.espn_get("https://x/seasons/2027", {})
                self.assertEqual(g.call_count, 2)
        finally:
            A.ESPN_GUARD.update(on=False, pool="")


if __name__ == "__main__":
    unittest.main()
