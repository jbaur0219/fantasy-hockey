import unittest
from unittest import mock

import edge as EDG


def _g(home, away):
    return [{"homeProTeamId": home, "awayProTeamId": away, "date": 0}]


class TiredOpponent(unittest.TestCase):
    """Schedule advantage marks an opponent that played the night before (ob=1), including the day before the window."""

    def test_ob_flag(self):
        # day 10 is the day before the window; team 3 plays then, and again on day 11 against team 1
        sched = {"settings": {"proTeams": [
            {"id": 1, "abbrev": "AAA", "proGamesByScoringPeriod": {"11": _g(1, 3), "12": _g(2, 1)}},
            {"id": 2, "abbrev": "BBB", "proGamesByScoringPeriod": {"12": _g(2, 1)}},
            {"id": 3, "abbrev": "CCC", "proGamesByScoringPeriod": {"10": _g(3, 2), "11": _g(1, 3)}},
        ]}}
        clock = {"labels": ["Mon 1", "Tue 2"]}
        with mock.patch.object(EDG.D, "day_clock_games", return_value=clock), \
             mock.patch.object(EDG.STR, "_mult", return_value=(1.0, "avg")):
            w = EDG._window({"schedules": sched}, {}, 11, 2, [], "Rest of this week", "")
        rows = {r["tm"]: r for r in w["rows"]}
        a = {o["d"]: o for o in rows["AAA"]["opps"]}
        self.assertEqual(a["Mon"].get("ob"), 1)    # CCC played on day 10, the day before the window
        self.assertEqual(a["Tue"].get("ob"), None)  # BBB was off on day 11
        b = {o["d"]: o for o in rows["BBB"]["opps"]}
        self.assertEqual(b["Tue"].get("ob"), 1)    # AAA played on day 11


class PastDaysDropped(unittest.TestCase):
    """ESPN's scoring period can still be yesterday's in the morning (user, 2026-12-17: Thursday showed Wednesday).
    The rest-of-week window starts on today's Eastern date."""

    def test_skips_yesterday(self):
        from datetime import datetime
        et = EDG.D.et_zone()
        def ms(d, h):
            return int(datetime(2026, 12, d, h, tzinfo=et).timestamp() * 1000)
        def gm(h, a, d):
            return [{"homeProTeamId": h, "awayProTeamId": a, "date": ms(d, 19)}]
        sched = {"settings": {"proTeams": [
            {"id": 1, "abbrev": "AAA", "proGamesByScoringPeriod": {"70": gm(1, 2, 16), "71": gm(1, 2, 17)}},
            {"id": 2, "abbrev": "BBB", "proGamesByScoringPeriod": {"70": gm(1, 2, 16), "71": gm(1, 2, 17)}},
        ]}}
        data = {"schedules": sched, "roster": {"scoringPeriodId": 70}}
        site = {"matchup": {"days_left": 5}, "fas": []}
        with mock.patch.object(EDG.STR, "_mult", return_value=(1.0, "avg")):
            out = EDG.build({}, data, {}, {}, ms(17, 10), site)
        w = out[0]
        self.assertEqual(w["dates"][0], "2026-12-17")
        self.assertNotIn("Wed", w["days"])
        self.assertEqual(len(w["days"]), 4)
        self.assertEqual({r["tm"]: r["g"] for r in w["rows"]}, {"AAA": 1, "BBB": 1})


if __name__ == "__main__":
    unittest.main()
