#!/usr/bin/env python3
"""Lucky assists (2026-12-11): assists per 60 minutes are pulled toward the league rate for his position, the way goals
are pulled toward expected goals. Backtest on this season's games: docs/goalie-b2b-and-assists-2026-12-11.md."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze as A   # noqa: E402
import league as L    # noqa: E402
from platforms.base import LeagueSettings  # noqa: E402


def pl(a, toi_min, gp=20, pts=30.0):
    st = {"14": a, "29": 0, "30": gp, "26": toi_min * 60}
    return {"id": 1, "fullName": "Playmaker", "defaultPositionId": 1, "proTeamId": 1, "injuryStatus": "ACTIVE",
            "stats": [{"id": "002027", "stats": st, "appliedTotal": pts}]}


class AssistLuck(unittest.TestCase):
    def setUp(self):
        L.install(LeagueSettings(scoring={"13": 2.0, "14": 1.0, "1": 4.0}))

    def tearDown(self):
        L.reset()

    def test_hot_assists_cool_off_and_cold_ones_rise(self):
        mins = 20 * 18                                        # 20 games at 18 minutes
        usual = 1.28 * mins / 60                              # the league rate for that ice time
        hot = A.parse_player(pl(usual + 6, mins), 2027)
        cold = A.parse_player(pl(usual - 4, mins), 2027)
        avg = A.parse_player(pl(usual, mins), 2027)
        self.assertGreater(hot["ax"], 0)
        self.assertLess(cold["ax"], 0)
        self.assertAlmostEqual(avg["ax"], 0.0, places=6)
        self.assertLess(hot["exp_ppg"], 30.0 / 20)
        self.assertGreater(cold["exp_ppg"], 30.0 / 20)

    def test_more_minutes_more_trust(self):
        few = A.assist_luck(10, 200 * 60, 10, "F")
        many = A.assist_luck(10 * 4, 800 * 60, 40, "F")
        self.assertLess(many / 4, few)                        # same rate, but more ice time behind it: less pulled back

    def test_no_ice_time_falls_back_to_per_game(self):
        self.assertAlmostEqual(A.assist_luck(3.4, 0, 10, "F"), 0.0, places=6)
        self.assertGreater(A.assist_luck(8, 0, 10, "D"), 0)

    def test_leagues_that_dont_score_assists_are_untouched(self):
        L.install(LeagueSettings(scoring={"13": 2.0, "1": 4.0}))
        p = A.parse_player(pl(20, 360), 2027)
        self.assertAlmostEqual(p["exp_ppg"], 30.0 / 20)


if __name__ == "__main__":
    unittest.main()
