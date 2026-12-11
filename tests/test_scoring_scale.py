"""Advice cut-offs follow each league's scoring scale (2026-12-11); the home league's advice is unchanged."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core as C            # noqa: E402
import league as L          # noqa: E402
import longterm as LT       # noqa: E402
import roles as R           # noqa: E402
import streams as STR       # noqa: E402
from platforms.base import LeagueSettings   # noqa: E402

HOME = {"13": 2.0, "14": 1.0, "38": 0.5, "32": 0.5, "29": 0.1, "31": 0.1, "1": 4.0}


def snapshot():
    return (dict(STR.REPLACEMENT), STR.MIN_GAIN, STR.STAR_OUT, STR.CORE_GAIN, STR.DEPTH_GAIN, STR.PROTECT_GOALIE,
            dict(STR.SPREAD_MID), R.KEEP_PPG, R.KEEP_REC, dict(R.HIT_ADJ), dict(LT.REPLACEMENT), C.SHOW_NET, C.LATE_NET,
            C.HOLD_SLACK, C.STICKY, C.LT_EDGE, C.HOT_MIN)


class Scale(unittest.TestCase):
    def tearDown(self):
        L.reset()

    def test_home_league_is_exactly_unchanged(self):
        L.reset()
        before = snapshot()
        L.install(LeagueSettings(scoring=dict(HOME)))
        self.assertEqual(L.scale(), {"sk": 1.0, "g": 1.0})
        self.assertEqual(snapshot(), before)
        self.assertEqual(STR.REPLACEMENT, {"F": 1.45, "D": 1.5, "G": 1.0})
        self.assertEqual(STR.STAR_OUT, 2.5)
        self.assertEqual(C.SHOW_NET, 1.0)

    def test_small_extras_do_not_move_the_bars(self):
        L.install(LeagueSettings(scoring=dict(HOME, **{"22": 1.0, "39": 0.5})))   # GWG and SHP bonuses
        self.assertEqual(L.scale(), {"sk": 1.0, "g": 1.0})

    def test_half_points_league_halves_the_bars(self):
        L.install(LeagueSettings(scoring={k: v / 2 for k, v in HOME.items()}))
        self.assertEqual(L.scale(), {"sk": 0.5, "g": 0.5})
        self.assertAlmostEqual(STR.STAR_OUT, 1.25)
        self.assertAlmostEqual(STR.MIN_GAIN, 0.5)
        self.assertAlmostEqual(STR.REPLACEMENT["F"], 0.725)
        self.assertAlmostEqual(STR.REPLACEMENT["G"], 0.5)
        self.assertAlmostEqual(LT.REPLACEMENT["D"], 0.75)
        self.assertAlmostEqual(C.SHOW_NET, 0.5)
        self.assertAlmostEqual(R.KEEP_PPG, 0.95)
        L.reset()                                    # back to the home values exactly
        self.assertEqual(STR.STAR_OUT, 2.5)
        self.assertEqual(C.SHOW_NET, 1.0)

    def test_goalie_scale_on_its_own(self):
        g = dict(HOME, **{"6": 0.2, "4": -1.0})      # saves and goals against
        L.install(LeagueSettings(scoring=g))
        k = L.scale()
        self.assertEqual(k["sk"], 1.0)
        self.assertGreater(k["g"], 1.5)
        self.assertAlmostEqual(STR.REPLACEMENT["G"], 1.0 * k["g"])
        self.assertEqual(STR.REPLACEMENT["F"], 1.45)

    def test_unread_settings_keep_home_values(self):
        L.install(None, known=False)
        self.assertEqual(L.scale(), {"sk": 1.0, "g": 1.0})

    def test_role_averages_use_the_leagues_points(self):
        s = {"gamesPlayed": 10, "goals": 3, "assists": 5, "powerplayPoints": 2, "blocks": 7, "shots": 25}
        L.install(LeagueSettings(scoring=dict(HOME)))
        self.assertAlmostEqual(R._df_ppg(s), 1.8)
        L.install(LeagueSettings(scoring={"13": 6.0, "14": 4.0, "38": 2.0, "29": 0.9, "32": 1.0}))
        self.assertAlmostEqual(R._df_ppg(s), (18 + 20 + 4 + 7 + 22.5) / 10)

    def test_page_data_carries_scale_and_positions(self):
        L.install(LeagueSettings(scoring=dict(HOME), fwd_pos={"C": 2, "LW": 2, "RW": 2}))
        d = L.page_data()
        self.assertEqual(d["scale"], {"sk": 1.0, "g": 1.0})
        self.assertEqual(d["pos"], {"C": 2, "LW": 2, "RW": 2})


if __name__ == "__main__":
    unittest.main()
