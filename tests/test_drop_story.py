"""Drop reasons lead with the specific story (user, 2026-12-18: Simashev dropped after Sergachev came back)."""
import unittest

import dropwhy as DW
import roles as R

DAY = 86400 * 1000
T0 = 1_797_000_000_000            # a December 2026 morning


def row(day, toi_min, pts=1.0):
    return [T0 + day * DAY, "OPP", 1, pts, 0, 0, 2, 1, 2, int(toi_min * 60), 0]


def sim(**kw):
    p = {"id": 1, "n": "Dmitri Simashev", "tm": "UTA", "grp": "D", "ev": "D2", "ppu": 2, "slot": "D",
         "ppg": 1.42, "rec": 1.3, "rgp": 6}
    p.update(kw)
    return p


class DropStory(unittest.TestCase):
    def setUp(self):
        self.saved = dict(R.STATE["teams"])
        R.STATE["teams"] = {"UTA": {"mikhail sergachev": {"name": "Mikhail Sergachev", "ev": "D1", "pp": 1}}}

    def tearDown(self):
        R.STATE["teams"] = self.saved

    def install(self, logs, who):
        DW.STATE.update(logs=logs, who=who, now=T0 + 9 * DAY)

    def test_teammate_back_and_ice_time_down(self):
        simashev = [row(d, 21.0 if d <= 5 else 17.5) for d in range(8, 0, -1)]
        serg = [row(d, 23.0) for d in (8, 7, 6, 1)]                     # missed days 2 to 5
        self.install({"1": simashev, "2": serg},
                     {"1": ("Dmitri Simashev", "UTA", "D"), "2": ("Mikhail Sergachev", "UTA", "D")})
        s = DW.story(sim())
        self.assertIn("Sergachev came back", s)
        self.assertIn("Simashev slid to the second pair and PP2 while Sergachev has PP1.", s)
        self.assertIn("His ice time is down to 17.5 min a night from 21.0.", s)

    def test_forward_teammate_or_old_return_is_ignored(self):
        simashev = [row(d, 21.0) for d in range(30, 0, -1)]
        fwd = [row(d, 18.0) for d in (8, 7, 6, 1)]
        old = [row(d, 18.0) for d in (30, 29, 10)]                      # came back 20 days ago
        self.install({"1": simashev, "2": fwd, "3": old},
                     {"1": ("Dmitri Simashev", "UTA", "D"), "2": ("Clayton Keller", "UTA", "F"),
                      "3": ("Old Return", "UTA", "D")})
        self.assertIsNone(DW.story(sim()))

    def test_ice_time_slide_without_a_return(self):
        self.install({"1": [row(d, 16.0 if d >= 6 else 20.0) for d in range(8, 0, -1)]},
                     {"1": ("Dmitri Simashev", "UTA", "D")})
        self.assertIn("His ice time has dropped: 16.0 min", DW.story(sim()))

    def test_cooled_off(self):
        self.install({}, {})
        self.assertIn("cooled off: 0.90", DW.story(sim(rec=0.9, ppg=1.6)))

    def test_goalies_and_no_data(self):
        self.install({}, {})
        self.assertIsNone(DW.story(sim(grp="G")))
        self.assertIsNone(DW.story(sim()))

    def test_back_before_his_first_game(self):
        """Activated today (Sergachev, 2026-12-17): on the lines again, no game since the gap yet."""
        simashev = [row(d, 20.0) for d in range(8, 0, -1)]
        serg = [row(d, 23.0) for d in (2, 1)]                           # last played day 2
        self.install({"1": simashev, "2": serg},
                     {"1": ("Dmitri Simashev", "UTA", "D", "ACTIVE", None),
                      "2": ("Mikhail Sergachev", "UTA", "D", "INJURY_RESERVE", "2026-12-17")})
        DW.STATE["now"] = DW._ret_ms("2026-12-17") + 3600 * 1000
        s = DW.story(sim())
        self.assertTrue(s.startswith("Sergachev came back Dec 17, and Simashev slid to the second pair"), s)
        DW.STATE["now"] = DW._ret_ms("2026-12-16")
        self.assertIn("Sergachev is due back Dec 17, and Simashev slides to", DW.story(sim()))

    def test_still_hurt_teammate_is_not_back(self):
        simashev = [row(d, 20.0) for d in range(8, 0, -1)]
        self.install({"1": simashev, "2": [row(1, 23.0)]},
                     {"1": ("Dmitri Simashev", "UTA", "D", "ACTIVE", None),
                      "2": ("Mikhail Sergachev", "UTA", "D", "INJURY_RESERVE", "2027-01-20")})
        self.assertIsNone(DW.story(sim()))


    def test_add_moves_up_when_a_teammate_goes_out(self):
        hart = [row(d, 19.5 if d >= 6 else 16.0) for d in range(8, 0, -1)]
        boldy = [row(d, 20.0) for d in (5, 4, 3)]                       # last played day 5, now hurt
        self.install({"5": hart, "6": boldy},
                     {"5": ("Ryan Hartman", "MIN", "F", "ACTIVE", None),
                      "6": ("Matt Boldy", "MIN", "F", "INJURY_RESERVE", "2027-01-10")})
        s = DW.add_story({"id": 5, "n": "Ryan Hartman", "tm": "MIN", "grp": "F", "ev": "F2", "ppu": 1})
        self.assertTrue(s.startswith("Boldy went out"), s)
        self.assertIn("Boldy went out Dec 16, and Hartman moved up to the second line and PP1. His ice time is up to 19.5 min a night from 16.0.", s)
        self.assertNotIn(" is on the ", s)

    def test_power_play_unit_is_a_whole_number(self):
        """The page data stores ppu as a float: the card said "PP2.0" (2026-12-18)."""
        self.assertEqual(DW._role(sim(ppu=2.0))[2], "the second pair and PP2")
        self.assertEqual(DW._role(sim(ev=None, ppu=1.0))[2], "PP1")
        self.assertIsNone(DW._role(sim(ev=None, ppu=0.0))[2])
        simashev = [row(d, 20.0) for d in range(8, 0, -1)]
        self.install({"1": simashev, "2": [row(d, 23.0) for d in (2, 1)]},
                     {"1": ("Dmitri Simashev", "UTA", "D", "ACTIVE", None),
                      "2": ("Mikhail Sergachev", "UTA", "D", "ACTIVE", None)})
        s = DW.story(sim(ppu=2.0))
        self.assertEqual(s, "Sergachev is back, and Simashev has slid to the second pair and PP2 while Sergachev has PP1.")
        self.assertNotIn(".0 ", s.replace("min", ""))

    def test_add_heating_up_and_nothing(self):
        self.install({}, {})
        p = {"id": 5, "n": "Ryan Hartman", "tm": "MIN", "grp": "F", "ev": "F2", "ppu": 1, "ppg": 1.6, "rec": 2.3, "rgp": 6}
        self.assertIn("heating up: 2.30", DW.add_story(p))
        self.assertIsNone(DW.add_story(dict(p, rec=1.7)))


if __name__ == "__main__":
    unittest.main()
