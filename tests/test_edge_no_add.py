import unittest
from unittest import mock

import edge as EDG


def _g(home, away):
    return [{"homeProTeamId": home, "awayProTeamId": away, "date": 0}]


def _fa(pid, n, tm, out, **kw):
    p = {"id": pid, "n": n, "tm": tm, "grp": "D", "pos": "D", "out": out, "inj": "ACTIVE", "rl": "D3", "ev": "D3", "ppu": 0}
    p.update(kw)
    return p


class NoAddWorthAMove(unittest.TestCase):
    """A team with no free agent worth a move still answers a tap (user, 2026-12-18: tapping VGK did nothing).
    The row carries its best skaters left (fx) with a few words on why none is worth it."""

    def setUp(self):
        self.sched = {"settings": {"proTeams": [
            {"id": 1, "abbrev": "VGK", "proGamesByScoringPeriod": {"11": _g(1, 2)}},
            {"id": 2, "abbrev": "NYI", "proGamesByScoringPeriod": {"11": _g(1, 2)}},
        ]}}

    def _run(self, fas):
        ok = lambda p: p.get("rl") == "D1"
        with mock.patch.object(EDG.D, "day_clock_games", return_value={"labels": ["Mon 1"]}), \
             mock.patch.object(EDG.STR, "_mult", return_value=(1.0, "avg")), \
             mock.patch.object(EDG.STR, "add_ok", side_effect=ok):
            w = EDG._window({"schedules": self.sched}, {}, 11, 1, fas, "Next week", "")
        return {r["tm"]: r for r in w["rows"]}

    def test_reasons(self):
        rows = self._run([
            _fa(1, "Jeremy Lauzon", "VGK", 1.28),
            _fa(2, "Brett Howden", "VGK", 1.32, grp="F", inj="INJURY_RESERVE", rl="Off lines", ev=None),
            _fa(3, "Carter Hart", "VGK", 1.52, grp="G"),          # goalies never count here
            _fa(4, "Logan Stanley", "NYI", 1.4, rl="D1", ev="D1"),
        ])
        self.assertEqual(rows["VGK"]["fa"], [])
        self.assertEqual([(p["n"], p["why"]) for p in rows["VGK"]["fx"]],
                         [("Brett Howden", "hurt"), ("Jeremy Lauzon", "third pair")])
        self.assertNotIn("fx", rows["NYI"])                        # a team with an add has no note

    def test_nobody_left(self):
        rows = self._run([])
        self.assertEqual(rows["VGK"]["fx"], [])

    def test_why_not(self):
        self.assertEqual(EDG._why_not({"inj": "SUSPENSION"}), "suspended")
        self.assertEqual(EDG._why_not({"inj": "ACTIVE", "rl": "F3", "ev": "F3", "ppu": 2}), "third line, PP2")
        self.assertEqual(EDG._why_not({"inj": "ACTIVE", "rl": "Off lines"}), "off the lines")


if __name__ == "__main__":
    unittest.main()
