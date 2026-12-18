"""Pushes per help level (user, 2026-12-18: Scout is for "the diehards that dont want ryft to do everything for them";
Coach and Autopilot get the accommodating features). Same moments and the same times (PR 192 set them), a different job:
Scout hears facts and never a pick, Coach is unchanged, Autopilot hears what it already did and only the asks."""
import importlib
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import build as B
import dashboard as D
from test_matchup_update import mv, site

FIX = "Start Borgen (has a game today) in place of Hintz (no game)."


def morning(s, now):
    s["alerts"] = [{"k": "warn", "t": FIX}]
    with mock.patch.object(D, "day_locked", return_value=False):
        return B.notify_texts(s, now)[0]


class BuildTexts(unittest.TestCase):
    def test_coach_is_unchanged_and_carries_the_other_levels(self):
        now, s = site(moves=[mv()])
        m = morning(s, now)
        self.assertIn("Add Kartye for Nazar", m["body"])
        self.assertIn("Start Borgen over Hintz", m["body"])
        self.assertEqual(set(m["lv"]), {"scout", "auto"})

    def test_scout_hears_facts_and_no_pick(self):
        now, s = site(moves=[mv()])
        sc = morning(s, now)["lv"]["scout"]
        self.assertEqual(sc["title"], "Up 113.1\u201391.8 \u00b7 74% to win")
        self.assertNotIn("Kartye", sc["body"])
        self.assertNotIn("Start Borgen", sc["body"])
        self.assertEqual(sc["body"].split("\n")[0], "Hintz has no game today; Borgen, on your bench, does")
        self.assertIn("last night 35.0\u201312.0", sc["body"])

    def test_autopilot_asks_only_for_the_moves_and_leaves_the_fix_to_itself(self):
        now, s = site(moves=[mv()])
        au = morning(s, now)["lv"]["auto"]
        self.assertEqual(au["body"].split("\n")[0], "Needs your OK: add Kartye for Nazar by 7 PM (+2.1)")
        self.assertNotIn("Start Borgen", au["body"])
        self.assertEqual(au["fix"], ["Start Borgen over Hintz by 7 PM, Hintz has no game"])
        now, s = site()                                    # no move: the fix line goes, nothing dangles
        au = morning(s, now)["lv"]["auto"]
        self.assertNotIn("Borgen", au["body"])
        self.assertNotRegex(au["body"], r"Today[^\n]*:\s*(\n|$)")

    def test_lineup_fact(self):
        self.assertEqual(B.lineup_fact(FIX), "Hintz has no game today; Borgen, on your bench, does")
        self.assertEqual(B.lineup_fact("Connor Hellebuyck is not starting today (Eric Comrie is in net). Swap in Adin Hill, who is listed to start."),
                         "Hellebuyck isn't starting today; Comrie is in net")
        self.assertEqual(B.lineup_fact("Something else."), "Something else.")

    def test_injury_push_for_scout_has_no_pickup(self):
        now, s = site(moves=[mv(drop="Mark Stone")])
        s["mine"] = [{"id": 8, "n": "Mark Stone", "inj": "OUT", "slot": "F", "gl": 3, "tm": "VGK"}]
        s["gameplan"]["moves"][0]["drop"]["id"] = 8
        a = B.injury_alerts(s, now)["8"]
        self.assertIn("Kartye", a["body"])
        self.assertEqual(a["lv"]["scout"]["body"], "Mark Stone is out. VGK plays 3 more games this week.")

    def test_next_week_facts_for_scout(self):
        s = {"mine": [{"tm": "MIN", "slot": "F"}, {"tm": "MIN", "slot": "D"}, {"tm": "LA", "slot": "IR"}],
             "edge": [{"label": "Next week", "days": ["Mon", "Tue", "Wed"],
                       "rows": [{"tm": "MIN", "opps": [{"d": "Mon"}, {"d": "Wed"}]}]}]}
        self.assertEqual(B.week_facts(s), "Your roster has 4 games next week. Monday is the busiest night (2), Tuesday "
                                          "the quietest (0). Every team's nights are on the Schedule tab.")


class ServerSends(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        os.environ["DATA_DIR"] = str(self.tmp)
        import server
        self.S = importlib.reload(server)
        self.S.SEND_ALERTS = True
        self.sent = []
        self.S.notify = lambda f, team=None: self.sent.append(json.loads(Path(f).read_text()))
        self.alerts = []
        self.S.alert = lambda t, b, tag="x", team=None: self.alerts.append((t, b, tag))
        now, s = site(moves=[mv()])
        self.m = morning(s, now)
        work = self.tmp / "work"
        work.mkdir()
        (work / "notify_payload.json").write_text(json.dumps(self.m))
        self.S.daily_keep(work)
        self.at = datetime(2026, 12, 17, 11, 0, tzinfo=D.et_zone())

    def prefs(self, **kw):
        (self.tmp / "alert_prefs.json").write_text(json.dumps(kw))

    def test_level_comes_from_the_phone_and_autopilot(self):
        self.assertEqual(self.S.alert_level(), "coach")
        self.prefs(lvl="scout")
        self.assertEqual(self.S.alert_level(), "scout")
        self.S.autopilot_save({"on": True, "runs": []})
        self.assertEqual(self.S.alert_level(), "auto")
        self.prefs(lvl="nonsense")
        self.S.autopilot_save({"on": False, "runs": []})
        self.assertEqual(self.S.alert_level(), "coach")

    def test_daily_update_per_level_same_time(self):
        self.prefs(lvl="scout")
        self.assertFalse(self.S.daily_send(None, now=self.at.replace(hour=9)))   # timing unchanged (PR 192)
        self.assertTrue(self.S.daily_send(None, now=self.at))
        got = self.sent[-1]
        self.assertNotIn("lv", got)
        self.assertNotIn("Kartye", got["body"])
        self.assertIn("Hintz has no game today", got["body"])
        self.assertEqual(got["tag"], "fh-daily")

    def test_autopilot_update_carries_its_receipt(self):
        self.S.autopilot_save({"on": True, "runs": [{"day": "2026-12-17", "ok": True, "what": "Start Borgen for Hintz"}]})
        with mock.patch.object(self.S, "ESPN_WRITES", True):
            self.assertTrue(self.S.daily_send(None, now=self.at))
        body = self.sent[-1]["body"].split("\n")
        self.assertEqual(body[1], "Done for you: Start Borgen for Hintz.")
        self.assertTrue(any(x.startswith("Needs your OK") for x in body))
        self.assertNotIn(FIX, self.sent[-1]["body"])

    def test_autopilot_that_could_not_fix_says_so(self):
        self.assertEqual(self.S.auto_receipt(None, [FIX], self.at), "Still to fix: " + FIX)

    def test_scout_gets_no_move_reminder(self):
        self.prefs(lvl="scout")
        rem = self.tmp / "rem.json"
        rem.write_text(json.dumps({"title": "Add Kartye", "body": "b"}))
        with mock.patch.object(self.S, "alerts_open", lambda team=None, now=None: True):
            self.assertFalse(self.S.move_reminder(rem, now=self.at.replace(hour=15)))
        self.assertEqual(self.sent, [])

    def test_lineup_push_per_level(self):
        work = self.tmp / "w2"
        work.mkdir()
        today = self.S.et_now().strftime("%Y-%m-%d")
        st = {"lineup": {"date": today, "deadline": "7:00 PM",
                         "items": [{"key": FIX, "text": FIX, "fact": B.lineup_fact(FIX)}]}}
        (work / "alerts_state.json").write_text(json.dumps(st))
        with mock.patch.object(self.S, "alerts_open", lambda team=None, now=None: True):
            self.prefs(lvl="scout")
            self.S.extra_alerts_for(work)
            self.assertEqual(self.alerts[-1][:2], ("Lineup check", "Hintz has no game today; Borgen, on your bench, "
                                                                   "does. Lineups lock at 7 PM."))
            (self.tmp / "alerts_seen.json").unlink()
            self.S.autopilot_save({"on": True, "runs": []})
            with mock.patch.object(self.S, "ESPN_WRITES", True):
                self.S.extra_alerts_for(work)                         # Autopilot makes it: no "Fix your lineup"
            self.assertEqual(len(self.alerts), 1)

    def test_injury_push_uses_the_level(self):
        pl = {"title": "Stone is out", "body": "Stone is out. Add Kartye.", "tag": "t",
              "lv": {"scout": {"body": "Stone is out."}}}
        self.assertEqual(self.S.lv_payload(pl, "scout"), {"title": "Stone is out", "body": "Stone is out.", "tag": "t"})
        self.assertEqual(self.S.lv_payload(pl, "coach")["body"], "Stone is out. Add Kartye.")
        self.assertEqual(self.S.lv_payload(pl, "auto")["body"], "Stone is out. Add Kartye.")


if __name__ == "__main__":
    unittest.main()
