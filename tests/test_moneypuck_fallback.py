import os
import tempfile
import unittest
from unittest import mock

import enrich as E

CSV = "playerId,situation,I_F_xGoals,onIce_xGoalsPercentage,xGoals,goals,junk\n1,all,3.2,0.55,,,x\n1,5on5,2.0,0.5,,,x\n"


class Resp:
    text = CSV


class MoneyPuckFallback(unittest.TestCase):
    """A failed MoneyPuck download uses the last good copy (2026-12-09: Today showed "Check the data")."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"DATA_DIR": self.dir.name})
        self.env.start()
        E.STATE["mp"] = {}

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_good_download_is_saved_and_used(self):
        with mock.patch.object(E, "_get", return_value=Resp()):
            rows = E.moneypuck("skaters", 2026)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["I_F_xGoals"], "3.2")
        self.assertNotIn("junk", rows[0])
        self.assertEqual(E.STATE["mp"]["skaters"], 0.0)
        self.assertTrue(E._mp_path("skaters", 2026).exists())

    def test_failed_download_falls_back_to_saved_copy(self):
        with mock.patch.object(E, "_get", return_value=Resp()):
            E.moneypuck("skaters", 2026)
        with mock.patch.object(E, "_get", return_value=None) as g:
            rows = E.moneypuck("skaters", 2026)
        self.assertEqual(g.call_count, 2)                      # tried twice first
        self.assertEqual(rows[0]["I_F_xGoals"], "3.2")
        self.assertLess(E.STATE["mp"]["skaters"], 1)

    def test_no_copy_and_no_download_is_empty(self):
        with mock.patch.object(E, "_get", return_value=None):
            self.assertEqual(E.moneypuck("goalies", 2026), [])
        self.assertIsNone(E.STATE["mp"]["goalies"])


if __name__ == "__main__":
    unittest.main()
