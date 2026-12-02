"""2026-12-02: Timmins for Drysdale showed negative because Drysdale (on waivers) was in no feed, so the made move
fell back to a stale two-player number. A made move this week is never shown that way, and the missing player is fetched."""
import json, unittest
from unittest import mock
import record as RC


def _e():
    return {"mp": 8, "day": "Tue", "result": "done", "add": {"id": 1, "n": "Timmins"}, "drop": {"id": 2, "n": "Drysdale"},
            "base": {"a": [10.0, 5], "d": [12.0, 6]}, "net": 1.0}


class T(unittest.TestCase):
    def test_no_stale_pair_for_made_move(self):
        RC.STATE["tot"] = {1: [11.5, 6]}                     # Drysdale missing
        sb = {"mp": 8, "labels": ["Mon", "Tue", "Wed"], "today": 2, "dp": {"0": {}, "1": {}}, "pt": {}}
        stale = {"_inweek": {"8|1|2": {"actual": -0.7, "ga": 1, "gd": 0}}}
        with mock.patch.object(RC, "_read_log", return_value=[_e()]), \
             mock.patch.object(RC.RESULTS_FILE.__class__, "read_text", return_value=json.dumps(stale)):
            out = RC.build(8, write=False, sb=sb, me=5, today_slots={})
        row = next(r for r in RC.STATE["rows"] if r["add"]["id"] == 1)
        self.assertIsNone(row["actual"])

    def test_fill_missing_fetches_dropped_player(self):
        RC.STATE["tot"] = {1: [11.5, 6]}
        rec = {"id": 2, "stats": [{"id": "002027", "appliedTotal": 12.0, "stats": {}}]}
        with mock.patch.object(RC, "_read_log", return_value=[_e()]):
            n = RC.fill_missing({"season": 2027}, 8, fetch=lambda cfg, ids: [rec])
        self.assertEqual(n, 1)
        self.assertEqual(RC.STATE["tot"][2][0], 12.0)


if __name__ == "__main__":
    unittest.main()
