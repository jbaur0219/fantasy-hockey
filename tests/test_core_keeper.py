"""A widely rostered top-role regular is never a stream drop (user, 2026-12-15: the plan said drop Robert Thomas, STL
top line and PP1, 70% rostered, for Mattias Ekholm for one Sunday game: "This move is crazy I would definitely not drop
Thomas he is one of my better players he's been great")."""
import unittest

import streams as STR


def thomas(**kw):
    p = {"id": 9, "n": "Robert Thomas", "grp": "F", "slot": "C", "inj": "ACTIVE", "out": 1.77, "ppg": 1.7,
         "rec": 1.4, "rgp": 6, "gp": 24, "cls": "core", "rl": "F1 - PP1", "tr": -2.8, "own": 70.0, "rp": 1.9}
    p.update(kw)
    return p


class CoreKeeper(unittest.TestCase):
    def test_thomas_is_kept_even_with_ice_time_dip_and_no_games(self):
        self.assertTrue(STR.core_keeper(thomas()))
        self.assertEqual(STR.drop_rule(thomas(), 0, 1), (False, 0.0))     # light week, role-risk dip: still kept

    def test_cold_stretch_does_not_free_him(self):
        self.assertEqual(STR.drop_rule(thomas(rec=0.6, ppg=1.2), 3, 4), (False, 0.0))

    def test_injured_core_regular_kept_unless_out_for_season(self):
        self.assertEqual(STR.drop_rule(thomas(inj="OUT"), 0, 4), (False, 0.0))
        self.assertEqual(STR.drop_rule(thomas(inj="OUT", ret="season"), 0, 4), (True, STR.MIN_GAIN))

    def test_lightly_rostered_or_depth_players_still_streamable(self):
        self.assertFalse(STR.core_keeper(thomas(own=45.0)))
        self.assertFalse(STR.core_keeper(thomas(own=None)))               # no ESPN rostered % (e.g. Yahoo): old rules
        self.assertFalse(STR.core_keeper(thomas(cls="depth", rl="F3")))
        self.assertTrue(STR.drop_rule(thomas(cls="depth", rl="F3", own=45.0, ppg=1.2, rec=1.1), 0, 4)[0])

    def test_lost_role_or_fading_outlook_frees_him(self):
        self.assertFalse(STR.core_keeper(thomas(cls="watch")))            # off the lines or ice time down 3+ min
        self.assertFalse(STR.core_keeper(thomas(out=1.55)))               # barely above a free agent now

    def test_goalies_use_goalie_rule(self):
        self.assertFalse(STR.core_keeper(thomas(grp="G", cls=None)))


if __name__ == "__main__":
    unittest.main()
