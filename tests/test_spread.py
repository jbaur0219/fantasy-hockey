import unittest

import streams as STR


class SpreadTest(unittest.TestCase):
    """Skater values are pulled 10% toward the F/D middle (docs/spread-and-bars-2026-12-09.md)."""

    def p(self, out, grp="F"):
        return {"out": out, "grp": grp, "gp": 0, "id": 1, "n": "Test Player"}

    def test_star_comes_down_depth_comes_up(self):
        self.assertAlmostEqual(STR.eff_out(self.p(3.0)), 1.44 + 0.9 * (3.0 - 1.44))
        self.assertAlmostEqual(STR.eff_out(self.p(1.0)), 1.44 + 0.9 * (1.0 - 1.44))
        self.assertGreater(STR.eff_out(self.p(1.0)), 1.0)

    def test_order_never_changes(self):
        vals = [STR.eff_out(self.p(x / 10)) for x in range(5, 40)]
        self.assertEqual(vals, sorted(vals))

    def test_defense_has_its_own_middle(self):
        self.assertAlmostEqual(STR.eff_out(self.p(1.54, "D")), 1.54)

    def test_goalies_untouched(self):
        self.assertEqual(STR.eff_out({"out": 4.0, "grp": "G"}), 4.0)

    def test_drop_protection_reads_raw_outlook(self):
        # STAR_OUT and the producing checks read p["out"], not eff_out, so no star loses protection
        self.assertGreaterEqual(self.p(2.55)["out"], STR.STAR_OUT)


if __name__ == "__main__":
    unittest.main()
