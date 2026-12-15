"""Injury watch: a new OUT on ESPN starts a build within a minute instead of waiting for the next scheduled one
(user, 2026-12-15: Robert Thomas was OUT on ESPN while the app still had him healthy)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import injwatch as IW  # noqa: E402


def league(statuses, team=1):
    """A minimal mRoster answer: {player id: (name, injuryStatus or None)} on one team."""
    return {"teams": [{"id": team, "roster": {"entries": [
        {"playerId": pid, "playerPoolEntry": {"player": {"id": pid, "fullName": n, **({"injuryStatus": s} if s else {})}}}
        for pid, (n, s) in statuses.items()]}}]}


class ChangesTest(unittest.TestCase):
    def test_new_out_is_found(self):
        es = IW.espn_statuses(league({1: ("Robert Thomas", "OUT"), 2: ("Mark Stone", "ACTIVE")}))[1]
        page = [{"id": 1, "n": "Robert Thomas", "inj": "ACTIVE"}, {"id": 2, "n": "Mark Stone", "inj": "ACTIVE"}]
        self.assertEqual(IW.changes(es, page), [("Robert Thomas", "ACTIVE", "OUT")])

    def test_missing_status_means_healthy_and_nothing_changes(self):
        es = IW.espn_statuses(league({1: ("A", None), 2: ("B", "DAY_TO_DAY")}))[1]
        self.assertEqual(IW.changes(es, [{"id": 1, "inj": "ACTIVE"}, {"id": 2, "inj": "DAY_TO_DAY"}]), [])

    def test_back_from_injury_is_found_too(self):
        es = IW.espn_statuses(league({1: ("A", "ACTIVE")}))[1]
        self.assertEqual(IW.changes(es, [{"id": 1, "inj": "OUT"}]), [("A", "OUT", "ACTIVE")])

    def test_roster_moves_are_left_to_the_normal_build(self):
        es = IW.espn_statuses(league({9: ("New guy", "OUT")}))[1]
        self.assertEqual(IW.changes(es, [{"id": 1, "inj": "ACTIVE"}]), [])


class ServerWatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(cls.tmp)
        import importlib
        import server
        cls.S = importlib.reload(server)
        cls.S.SEND_ALERTS = False
        site = cls.tmp / "sites" / "1"
        site.mkdir(parents=True)
        (site / "data.json").write_text(json.dumps({"mine": [{"id": 1, "n": "Robert Thomas", "inj": "ACTIVE"}]}))
        (cls.tmp / "live").symlink_to(site)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        import analyze as A
        self._cfg = A.get_config
        A.get_config = lambda: {"league": "1", "team": 1, "season": 2027, "platform": "espn", "cookies": {}}
        self.addCleanup(setattr, A, "get_config", self._cfg)
        S = self.S
        S.INJ.update(last=0.0, seen={})
        S.ST.update(building=None, queued=None, pending={}, last_start=0.0, login=False)
        S.et_now = lambda: datetime(2026, 12, 15, 12, 0)
        self.builds = []
        S.request_build = lambda reason, keep="", settle=True: self.builds.append(reason) or "started"

    def test_out_on_espn_starts_a_build_once(self):
        S = self.S
        get = lambda url, cookies, params=None, headers=None: league({1: ("Robert Thomas", "OUT")}, S.OWNER_TEAM)
        self.assertEqual(S.injury_watch(get, now=1000.0), [("Robert Thomas", "ACTIVE", "OUT")])
        self.assertEqual(len(self.builds), 1)
        self.assertTrue(self.builds[0].startswith("injury news"))
        self.assertIsNone(S.injury_watch(get, now=1010.0))          # too soon to read again
        S.injury_watch(get, now=1100.0)                               # same news a minute later: no second build
        self.assertEqual(len(self.builds), 1)

    def test_no_change_no_build(self):
        S = self.S
        get = lambda url, cookies, params=None, headers=None: league({1: ("Robert Thomas", None)}, S.OWNER_TEAM)
        self.assertEqual(S.injury_watch(get, now=2000.0), [])
        self.assertEqual(self.builds, [])

    def test_quiet_overnight_and_espn_errors_are_harmless(self):
        S = self.S
        S.et_now = lambda: datetime(2026, 12, 15, 3, 0)
        self.assertIsNone(S.injury_watch(lambda *a, **k: 1 / 0, now=3000.0))
        S.et_now = lambda: datetime(2026, 12, 15, 12, 0)

        def boom(*a, **k):
            raise ConnectionError("ESPN down")
        self.assertIsNone(S.injury_watch(boom, now=4000.0))
        self.assertEqual(self.builds, [])


if __name__ == "__main__":
    unittest.main()
