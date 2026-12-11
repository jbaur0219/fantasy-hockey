#!/usr/bin/env python3
"""Back-to-back goalie starts (2026-12-11). This season a goalie started both nights of a back-to-back 2 times in 88,
so on the second night the usual starter usually rests and the backup usually starts. dashboard.b2b_start turns his
season share into the second night's start chance; streams (plan, pickups, streams) and goalies.py (start calls) use it.
Evidence: docs/goalie-b2b-and-assists-2026-12-11.md."""
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dashboard as D     # noqa: E402
import odds as O          # noqa: E402
import streams as STR     # noqa: E402

ET = ZoneInfo("America/New_York")


def ms(*a):
    return int(datetime(*a, tzinfo=ET).timestamp() * 1000)


def goalie(name, sp):
    return {"id": name, "n": name, "grp": "G", "pos": "G", "tm": "ANA", "out": 3.0, "inj": "ACTIVE", "sp": sp,
            "gp": 10, "svp": None, "slot": "G", "ppg": 3.0, "rec": None}


class B2BStart(unittest.TestCase):
    def test_other_games_keep_the_season_share(self):
        self.assertEqual(D.b2b_start(0.7, False), 0.7)
        self.assertEqual(D.b2b_start(0.3, False, True), 0.3)

    def test_second_night_flips_starter_and_backup(self):
        self.assertLess(D.b2b_start(0.75, True), 0.3)           # usual starter mostly rests
        self.assertGreater(D.b2b_start(0.3, True), 0.55)        # the backup mostly plays
        self.assertGreater(D.b2b_start(0.3, True), D.b2b_start(0.75, True))

    def test_known_first_night_starter(self):
        self.assertEqual(D.b2b_start(0.75, True, True), D.B2B_REST)
        self.assertEqual(D.b2b_start(0.3, True, False), D.B2B_FRESH)


class PlanValues(unittest.TestCase):
    def setUp(self):
        O.install({})
        abbr = {25: "ANA", 8: "LA"}
        g = lambda d: [{"date": ms(2026, 12, d, 19), "homeProTeamId": 25, "awayProTeamId": 8}]
        # ANA plays Dec 12 (day 0) and Dec 13 (day 1): a back-to-back; then Dec 15 (day 3)
        self.games = {25: {"70": g(12), "71": g(13), "73": g(15)}}
        self.games[8] = self.games[25]
        self.game = STR.make_game_fn(abbr, self.games, 70, ms(2026, 12, 12, 9))
        self.st = {"ANA": {"pct": 0.5, "gp": 30}, "LAK": {"pct": 0.5, "gp": 30}}

    def test_starter_rests_on_second_night(self):
        v = STR._base_values(goalie("Starter", 0.75), self.game, 4, self.st, {})
        self.assertGreater(v[0], 0)
        self.assertLess(v[1], v[0] / 2)                          # second night: he likely rests
        self.assertAlmostEqual(v[3], v[0], places=6)             # an ordinary game: season share again

    def test_backup_gets_the_second_night(self):
        v = STR._base_values(goalie("Backup", 0.3), self.game, 4, self.st, {})
        self.assertGreater(v[1], v[0] * 1.5)

    def test_tonights_starter_known(self):
        dfo = {"ANA": {"name": "Backup", "status": "Confirmed"}}
        s = STR._base_values(goalie("Starter", 0.75), self.game, 2, self.st, dfo)
        b = STR._base_values(goalie("Backup", 0.3), self.game, 2, self.st, dfo)
        self.assertEqual(s[0], 0.0)                              # not in net tonight
        self.assertGreater(s[1], b[1] * 5)                       # so he starts tomorrow
        self.assertGreater(b[0], 0)


if __name__ == "__main__":
    unittest.main()
