"""An injured star or producing player is never a drop candidate (user, 2026-12-02: Mark Stone, OUT, suggested as the
drop for D'Astous). Only out for the season frees him; an injured depth player can still go for a normal gain."""
import unittest

import streams as STR


def pl(**kw):
    p = {"id": 1, "n": "Mark Stone", "grp": "F", "slot": "RW", "inj": "OUT", "out": 2.1, "ppg": 2.3, "rec": None,
         "rgp": 0, "gp": 20, "cls": "core", "rp": 2.0}
    p.update(kw)
    return p


class InjuredStar(unittest.TestCase):
    def test_producing_player_out_is_not_droppable(self):
        self.assertEqual(STR.drop_rule(pl(), 4, 4), (False, 0.0))

    def test_star_outlook_on_ir_is_not_droppable(self):
        self.assertFalse(STR.drop_rule(pl(inj="INJURY_RESERVE", out=2.8, ppg=1.5), 4, 4)[0])

    def test_out_for_season_can_go(self):
        self.assertEqual(STR.drop_rule(pl(ret="season"), 4, 4), (True, STR.MIN_GAIN))

    def test_injured_depth_player_can_go(self):
        self.assertEqual(STR.drop_rule(pl(out=1.3, ppg=1.2, cls="depth", rp=1.3), 4, 4), (True, STR.MIN_GAIN))


if __name__ == "__main__":
    unittest.main()
