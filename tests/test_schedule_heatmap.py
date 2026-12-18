"""Schedule heatmap (2026-12-18, Jack picked "A · Heat grid"): Scout's starters-by-night strip comes from edge._nights,
and next week's opponent from edge._opp_in."""
import unittest

import edge as E
import league as L


def _p(group, tid, slot=0, inj="ACTIVE"):
    return {"group": group, "team_id": tid, "slot": slot, "injury": inj}


class Nights(unittest.TestCase):
    def setUp(self):
        self.slots = dict(L.SLOTS)
        L.SLOTS.update({"F": 9, "D": 5, "UTIL": 1, "G": 2})

    def tearDown(self):
        L.SLOTS.clear()
        L.SLOTS.update(self.slots)

    def test_fills_spots_and_counts_open_and_bench(self):
        games = {1: {"10": [{}], "11": [{}]}, 2: {"11": [{}]}}
        players = [_p("F", 1) for _ in range(12)] + [_p("D", 2) for _ in range(3)]
        players += [_p("F", 2, slot=8), _p("D", 1, inj="OUT"), _p("G", 1)]      # IR, injured and goalies never count
        night = E._nights(players, games, 10, 3)
        # day 10: 12 F play -> 9 F + 1 UTIL start, 2 sit, 5 D spots open
        self.assertEqual(night[0], [10, 5, 2])
        # day 11: 12 F + 3 D -> 9 F + 3 D + UTIL, 2 D spots open, 2 F sit
        self.assertEqual(night[1], [13, 2, 2])
        # day 12: nobody plays
        self.assertEqual(night[2], [0, 15, 0])

    def test_next_weeks_opponent(self):
        league = {"schedule": [{"matchupPeriodId": 9, "home": {"teamId": 1}, "away": {"teamId": 5}},
                               {"matchupPeriodId": 10, "home": {"teamId": 15}, "away": {"teamId": 1}},
                               {"matchupPeriodId": 10, "home": {"teamId": 3}}]}
        self.assertEqual(E._opp_in(league, 1, 10), 15)
        self.assertEqual(E._opp_in(league, 1, 9), 5)
        self.assertIsNone(E._opp_in(league, 1, 11))


if __name__ == "__main__":
    unittest.main()
