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


if __name__ == "__main__":
    unittest.main()
