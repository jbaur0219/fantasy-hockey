"""Opponent factor uses standings pulled toward .500 by games played (streams.STAND_PRIOR, projection check
2026-12-09)."""
import unittest

import streams as STR


class Steady(unittest.TestCase):
    def test_early_season_standings_barely_move_the_factor(self):
        early = {"BOS": {"pct": 0.8, "gp": 4}, "SJS": {"pct": 0.2, "gp": 4}}
        late = {"BOS": {"pct": 0.8, "gp": 60}, "SJS": {"pct": 0.2, "gp": 60}}
        m_early, _ = STR._mult("BOS", "SJS", True, early)
        m_late, _ = STR._mult("BOS", "SJS", True, late)
        self.assertLess(m_early - 1, 0.06)
        self.assertGreater(m_late, m_early)

    def test_half_weight_at_the_prior(self):
        st = {"A": {"pct": 0.6, "gp": STR.STAND_PRIOR}, "B": {"pct": 0.4, "gp": STR.STAND_PRIOR}}
        out = STR._steady(st)
        self.assertAlmostEqual(out["A"]["pct"], 0.55)
        self.assertAlmostEqual(out["B"]["pct"], 0.45)
        self.assertEqual(st["A"]["pct"], 0.6)                      # the caller's standings are untouched

    def test_no_standings(self):
        self.assertEqual(STR._mult("A", "B", True, {})[0], 1.02)


if __name__ == "__main__":
    unittest.main()
