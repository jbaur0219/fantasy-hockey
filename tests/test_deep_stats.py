"""Deep stats tab (player card, help levels 2026-12-18): opponent defense ranks and power-play share."""
import unittest

import dashboard as D
import enrich as E


class DeepStats(unittest.TestCase):
    def test_defense_ranks_fewest_goals_first_in_espn_abbrevs(self):
        st = {"LAK": {"pct": .6, "gp": 30, "ga": 2.4}, "BOS": {"pct": .5, "gp": 30, "ga": 3.1},
              "MIN": {"pct": .6, "gp": 30, "ga": 2.1}, "SJS": {"pct": .4, "gp": 30}}
        self.assertEqual(D.defense_ranks(st), {"MIN": [1, 2.1], "LA": [2, 2.4], "BOS": [3, 3.1]})
        self.assertEqual(D.defense_ranks({}), {})

    def test_pp_share_is_his_part_of_the_teams_power_play(self):
        # team PP time a game = sum of skaters' PP seconds / 5 = (240*5 + 120*5) / 5 = 360 s
        sk = {i: {"teams": "DAL", "gp": 10, "pp": 240 if i < 5 else 120} for i in range(10)}
        sk[99] = {"teams": "TOR, DAL", "gp": 10, "pp": 0}
        E._pp_share(sk)
        self.assertAlmostEqual(sk[0]["pps"], 240 / 360)
        self.assertAlmostEqual(sk[7]["pps"], 120 / 360)
        self.assertEqual(sk[99]["pps"], 0)


if __name__ == "__main__":
    unittest.main()
