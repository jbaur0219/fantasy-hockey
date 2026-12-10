"""The projection tracker saves the pre-puck projections and scores them against what happened (accuracy.py)."""
import csv
import io
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import accuracy as AC   # noqa: E402


def ms(s):
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=AC.ET).timestamp() * 1000)


DATES = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"]


def site(over=False, ad=None):
    puck = [[ms(d + " 19:00"), "BOS", 1] for d in DATES]
    p = lambda i, g, tm, out, **k: dict({"id": i, "n": f"P{i}", "grp": g, "tm": tm, "out": out, "proj": out + 0.1,
                                         "ppg": out - 0.1, "slot": "F" if g != "G" else "G", "inj": "ACTIVE"}, **k)
    return {
        "teams": [{"id": 1, "me": True, "players": [p(10, "F", "EDM", 2.0), p(11, "D", "EDM", 1.0, slot="BN"),
                                                   p(12, "G", "EDM", 4.0, sp=0.5), p(13, "F", "SEA", 1.5)]},
                  {"id": 2, "players": [p(20, "F", "EDM", 3.0)]}],
        "fas": [p(30, "F", "EDM", 1.2, slot="FA")],
        "sb": {"mp": 9, "dates": DATES, "today": 0, "over": over, "ws": {"EDM": puck, "SEA": [0] * 7},
               "fa": {"0": {"1": {"10": "F", "11": "BN", "12": "G"}}},
               "games": [{"a": 1, "b": 2, "ap": 80.0, "bp": 70.0, "pa": 0.7, "as": 0, "bs": 0,
                          "ad": ad or [None] * 7, "bd": ad or [None] * 7}]},
    }


class Tracker(unittest.TestCase):
    def test_snapshot_before_puck_only(self):
        s = AC.snapshot(site(), ms("2026-12-07 10:00"))
        self.assertEqual(s["date"], "2026-12-07")
        self.assertEqual(set(s["players"]), {"10", "11", "12", "20", "30"})      # SEA has no game: 13 left out
        self.assertEqual(s["players"]["12"]["exp"], 2.0)                         # goalie: 4.0 a start x 50%
        self.assertEqual(s["players"]["30"]["t"], 0)
        self.assertEqual(s["teams"]["1"]["proj"], 4.0)                           # 2.0 + goalie 2.0; bench 11 left out
        self.assertIsNone(AC.snapshot(site(), ms("2026-12-07 19:05")))           # after puck drop: nothing new

    def test_log_then_score(self):
        with tempfile.TemporaryDirectory() as d:
            AC.update(d, site(), {}, ms("2026-12-07 10:00"))
            self.assertTrue((Path(d) / "2026-12-07.json").exists())
            self.assertIn("9", AC._read(Path(d) / "weeks.json", {}))
            gl = {"p": {"10": [[ms("2026-12-07 19:00"), "BOS", 1, 3.5]],
                        "11": [[ms("2026-12-05 19:00"), "BOS", 1, 1.0]],               # in the log, no game on the 7th
                        "20": [[ms("2026-12-07 19:00"), "BOS", 1, 1.0]]}}
            ad = [6.0] + [None] * 6
            res = AC.update(d, site(ad=ad), gl, ms("2026-12-08 09:00"))
            self.assertEqual(res["scored"], 1)
            rec = AC._read(Path(d) / "2026-12-07.json", {})
            self.assertEqual(rec["players"]["10"]["act"], 3.5)
            self.assertEqual(rec["players"]["11"]["dnp"], 1)                        # scratched
            self.assertEqual(rec["players"]["12"]["act"], 0.0)                      # goalie who sat
            self.assertNotIn("act", rec["players"]["30"])                           # no log at all: unknown, not 0
            self.assertEqual(rec["teams"]["1"]["act"], 6.0)
            rows = list(csv.DictReader(io.StringIO(AC.csv_text(d))))
            self.assertEqual(len(rows), 4)
            txt = AC.report(d)
            self.assertIn("PROJECTION TRACKER", txt)
            self.assertIn("ESPN", txt)

    def test_gives_up_without_logs(self):
        with tempfile.TemporaryDirectory() as d:
            AC.update(d, site(), {}, ms("2026-12-07 10:00"))
            AC.update(d, site(), {}, ms("2026-12-09 10:00"))
            self.assertFalse(AC._read(Path(d) / "2026-12-07.json", {}).get("gave_up"))
            AC.update(d, site(), {}, ms("2026-12-12 10:00"))
            self.assertTrue(AC._read(Path(d) / "2026-12-07.json", {}).get("gave_up"))

    def test_cli_writes_summary_and_sheet(self):
        import json
        import os
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(Path(d) / "site")
            (Path(d) / "site" / "data.json").write_text(json.dumps(site()))
            cwd = os.getcwd()
            try:
                os.chdir(d)
                self.assertEqual(AC.main(["accuracy.py", "--update", "out"]), 0)
            finally:
                os.chdir(cwd)
            self.assertTrue((Path(d) / "out" / "report.md").exists())
            self.assertTrue((Path(d) / "out" / "tracker.csv").exists())

    def test_empty_report(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIn("nothing scored yet", AC.report(d))


if __name__ == "__main__":
    unittest.main()
