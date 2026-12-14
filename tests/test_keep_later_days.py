"""A lineup change to one day must not undo the days after it (user, 2026-12-14: "I have already pressed set lineup for
the week like three times and it wasn't showing but now it's asking me to do this again"). ESPN copies a day's whole new
lineup onto every later day (seen live 2026-12-07), so the server puts each later day back as it was. Also: the
matchup's last day ("upto") must survive check_request, or the later days are never read back at all."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import espn_write as W
from test_espn_write import CFG, FakeESPN, roster, nosleep


class CopyForwardESPN(FakeESPN):
    """Like ESPN: after a lineup change on day d, every later day gets day d's whole lineup."""

    def post(self, cfg, body):
        r = super().post(cfg, body)
        if body["type"] in ("ROSTER", "FUTURE_ROSTER") and self.apply:
            d0 = body["scoringPeriodId"]
            for d in [d for d in self.days if d > d0]:
                for pid, (slot, n, el) in self.days[d0].items():
                    if pid in self.days[d]:
                        self.days[d][pid] = (slot, n, el)
        return r


def week():
    days = {d: roster() for d in range(63, 70)}
    for d in range(66, 70):                     # Thu-Sun already set: Borgen in for D11
        days[d][11] = (7,) + days[d][11][1:]
        days[d][20] = (4,) + days[d][20][1:]
    return days


class KeepLaterTest(unittest.TestCase):
    def test_upto_survives_check_request(self):
        r = W.check_request({"kind": "day", "sp": 63, "upto": 69, "moves": [{"start": 20, "bench": 11}]})
        self.assertEqual(r["upto"], 69)
        r = W.check_request({"kind": "lineup", "sp": 63, "upto": 69, "start": 20, "bench": 11})
        self.assertEqual(r["upto"], 69)
        self.assertIsNone(W.check_request({"kind": "lineup", "sp": 63, "upto": 99, "start": 20, "bench": 11})["upto"])

    def test_today_change_keeps_thursday_to_sunday(self):
        E = CopyForwardESPN(week(), now=63)
        r = W.run(CFG, {"kind": "lineup", "sp": 63, "upto": 69, "start": 22, "bench": 1}, E.get, E.post, nosleep)
        self.assertTrue(r["ok"])
        self.assertEqual(E.days[63][22][0], 3)
        for d in range(66, 70):                  # still as set: Borgen in, D11 out, Bench F still on the bench
            self.assertEqual((E.days[d][20][0], E.days[d][11][0], E.days[d][22][0], E.days[d][1][0]), (4, 7, 7, 3), d)
        self.assertIn(66, r["kept"])                # each day put back copies forward too, so they go in order
        self.assertEqual(r["fl"]["66"]["20"], "D")

    def test_day_change_keeps_later_days(self):
        E = CopyForwardESPN(week(), now=63)
        r = W.run(CFG, {"kind": "day", "sp": 64, "upto": 69, "moves": [{"start": 22, "bench": 1}]}, E.get, E.post, nosleep)
        self.assertTrue(r["ok"])
        self.assertEqual(E.days[64][22][0], 3)
        for d in range(66, 70):
            self.assertEqual((E.days[d][20][0], E.days[d][22][0]), (4, 7), d)

    def test_without_upto_nothing_extra_is_sent(self):
        E = CopyForwardESPN(week(), now=63)
        W.run(CFG, {"kind": "lineup", "sp": 63, "start": 22, "bench": 1}, E.get, E.post, nosleep)
        self.assertEqual(len(E.sent), 1)


if __name__ == "__main__":
    unittest.main()
