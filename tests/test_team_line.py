"""Friends' teams build in their own line (never holding up the owner's build), a friend's Refresh rebuilds only their
team, and a watchdog restarts a dead worker and reports a stalled update loop."""
import importlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def make_live(d, age_min):
    site = d / "sites" / "1"
    site.mkdir(parents=True)
    (site / "index.html").write_text("<!doctype html>")
    (site / "health.json").write_text(json.dumps({"at": (time.time() - age_min * 60) * 1000}))
    (d / "live").symlink_to(site)


class TeamLine(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"DATA_DIR": str(self.tmp)})
        self.env.start()
        import server
        self.S = importlib.reload(server)
        self.S.log = lambda m: None
        self.started = []
        self.S.request_build = lambda reason, keep="", settle=True: self.started.append(reason) or "started"

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_owner_build_queues_teams_and_frees_its_slot(self):
        S = self.S
        with mock.patch.object(S, "friend_teams", return_value=[5, 8]), \
                mock.patch.object(S, "other_teams", return_value=[("999-4", {}, "amy")]):
            S.queue_teams("morning 2026-12-16")
        self.assertEqual(S.ST["team_q"], [5, 8, "999-4"])
        S.ST["building"] = "on-open"                       # an owner build always goes first
        self.assertIsNone(S.team_next())
        S.ST["building"] = None
        self.assertEqual(S.team_next(), (5, False, "morning 2026-12-16"))
        self.assertEqual(S.ST["team_building"], 5)

    def test_a_team_in_the_line_is_never_doubled_and_a_tap_moves_it_up(self):
        S = self.S
        for t in (5, 8, 9):
            S.queue_team(t, "auto-fresh")
        self.assertEqual(S.queue_team(8, "auto-fresh"), "queued")
        self.assertEqual(S.ST["team_q"], [5, 8, 9])
        S.queue_team(9, "refresh", front=True, fresh=True)
        self.assertEqual(S.ST["team_q"], [9, 5, 8])
        self.assertEqual(S.team_next(), (9, True, "refresh"))

    def test_a_scheduled_name_survives(self):
        S = self.S
        S.queue_team(5, "pre-game 2026-12-16")
        S.queue_team(5, "auto-fresh")
        self.assertEqual(S.team_next()[2], "pre-game 2026-12-16")

    def test_a_team_building_gets_one_more_turn_when_asked(self):
        S = self.S
        S.ST["team_building"] = 5
        self.assertEqual(S.queue_team(5, "auto-fresh"), "building")     # an ordinary pass: no second build
        self.assertEqual(S.ST["team_q"], [])
        S.queue_team(5, "checked-off", front=True, fresh=True)        # a change just made: one more after it
        self.assertEqual(S.ST["team_q"], [5])

    def test_friend_refresh_builds_only_their_team(self):
        S = self.S
        make_live(self.tmp, 5)
        r = S.request_refresh("checked-off", None, True, 5)
        self.assertEqual(self.started, [])                  # the owner's team is not rebuilt
        self.assertEqual(r["state"], "started")
        self.assertEqual(S.ST["team_q"], [5])
        self.assertIn(5, S.ST["team_fresh"])                # read straight from ESPN
        self.assertTrue(S.status(5)["building"])
        self.assertFalse(S.status(None)["building"])
        S.team_next()
        with mock.patch.object(S, "do_team_build", return_value=True) as b:
            S.build_team(5, True, "checked-off")
        self.assertIsNone(b.call_args[0][2])                # no shared answers
        S.ST["team_building"] = None
        self.assertEqual(S.request_refresh("pull", None, True, 5)["state"], "recent")   # just built: not again

    def test_friend_keep_always_goes_through(self):
        S = self.S
        S.ST["team_started"][5] = time.time()
        r = S.request_refresh("keep", "123,456", False, 5)
        self.assertNotEqual(r["state"], "recent")
        self.assertEqual(S.ST["team_keep"][5], "123,456")

    def test_friend_on_open_uses_the_owners_fresh_answers(self):
        S = self.S
        make_live(self.tmp, 3)
        (self.tmp / "last_snapshot.json.gz").write_bytes(b"x")
        r = S.request_refresh("", None, False, 5)            # their page doesn't exist yet: stale
        self.assertEqual(self.started, [])
        self.assertEqual(S.ST["team_q"], [5])
        self.assertNotIn(5, S.ST["team_fresh"])
        self.assertEqual(r["state"], "started")

    def test_friend_on_open_with_old_owner_data_asks_for_an_owner_build(self):
        S = self.S
        make_live(self.tmp, 90)
        S.request_refresh("", None, False, 5)
        self.assertEqual(len(self.started), 1)
        self.assertIn(5, S.ST["team_want"])                 # queued after that build (queue_teams)

    def test_home_friend_builds_on_the_newest_snapshot(self):
        S = self.S
        with mock.patch.object(S, "do_team_build", return_value=True) as b:
            S.build_team(8, False, "morning")
        self.assertEqual(b.call_args[0][2], self.tmp / "last_snapshot.json.gz")

    def test_team_loop_runs_the_line_and_survives_a_crash(self):
        S = self.S
        done = []

        def fake(key, fresh, reason):
            done.append(key)
            if key == 5:
                raise RuntimeError("boom")
        S.build_team = fake
        S.queue_team(5, "x")
        S.queue_team(8, "x")
        threading.Thread(target=S.team_loop, daemon=True).start()
        for _ in range(50):
            if len(done) == 2 and S.ST["team_building"] is None:
                break
            time.sleep(0.05)
        self.assertEqual(done, [5, 8])
        self.assertIsNone(S.ST["team_building"])


class Watchdog(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"DATA_DIR": str(self.tmp)})
        self.env.start()
        import server
        self.S = importlib.reload(server)
        self.S.log = lambda m: None
        self.said = []
        self.S.MON.message = lambda msg, **kw: self.said.append(msg)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_dead_worker_is_started_again(self):
        S = self.S
        ran = []
        S.start_worker("teams", lambda: ran.append(1))
        S.WORKERS["teams"][0].join(2)
        S.watchdog()
        S.WORKERS["teams"][0].join(2)
        self.assertEqual(len(ran), 2)
        self.assertEqual(self.said, ["Server worker stopped: teams"])

    def test_a_stalled_loop_is_reported_once_and_health_says_503(self):
        S = self.S
        S.WORKERS["loop"] = (mock.Mock(is_alive=lambda: True), None)
        S.ST["tick_at"] = time.time() - 20 * 60
        self.assertTrue(S.watchdog())
        S.watchdog()
        self.assertEqual(self.said, ["Update loop stalled"])
        self.assertTrue(S.loop_stalled())
        S.ST["tick_at"] = time.time()
        self.assertFalse(S.watchdog())


if __name__ == "__main__":
    unittest.main()
