"""The daily matchup update that leads the morning push (user, 2026-12-13: ESPN's version "isn't very helpful")."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import build as B
import dashboard as D

ME, OPP = 3, 7


def site(today=3, me=113.1, them=91.8, p=0.74, days_left=4, moves=None, mine=None, theirs=None):
    et = D.et_zone()
    now = int(datetime(2026, 12, 17, 9, 0, tzinfo=et).timestamp() * 1000)
    lock = int(datetime(2026, 12, 17, 19, 0, tzinfo=et).timestamp() * 1000)
    clock = {"built": now, "dates": ["2026-12-17"], "labels": ["Thu Dec 17"], "lock": [lock]}
    mine = mine if mine is not None else [[1, "G", 15.0, "Logan Thompson", "G", "WSH"],
                                          [2, "G", 12.4, "Connor Hellebuyck", "G", "WPG"],
                                          [3, "F", 0.0, "Mark Stone", "RW", "VGK"],
                                          [4, "F", 0.0, "Off Night", "C", "SJS"],
                                          [5, "BN", 3.0, "Bench Guy", "C", "WSH"]]
    theirs = theirs if theirs is not None else [[9, "F", 6.0, "Nikita Kucherov", "RW", "TBL"]]
    ws = {"WSH": [0, 0, 1, 0], "WPG": [0, 0, 1, 0], "VGK": [0, 0, 1, 0], "SJS": [1, 0, 0, 0], "TBL": [0, 0, 1, 0]}
    ad, bd = [30.0, 25.0, 35.0, None], [28.0, 30.0, 12.0, None]
    return now, {
        "clock": clock,
        "gameplan": {"moves": moves or [], "moves_left": 4, "unlimited": False},
        "matchup": {"me_now": me, "opp_now": them, "proj_me": 168.2, "proj_opp": 141.0, "p_win": p,
                    "days_left": days_left, "opp_name": "DeAngelos Desciples", "opp_id": OPP},
        "sb": {"mp": 10, "today": today, "ws": ws,
               "games": [{"a": ME, "b": OPP, "ad": ad, "bd": bd, "al": 18, "bl": 14}],
               "dp": {str(today - 1): {str(ME): mine, str(OPP): theirs}} if today else {}},
    }


def mv(name="Jordan Kartye", drop="Frank Nazar", gain=2.1, ahead=None):
    return {"t": 0, "day": "Thu Dec 17", "add": {"n": name, "tm": "SEA"}, "drop": {"n": drop}, "gain": gain,
            "waiver": False, "ahead": ahead}


class MatchupUpdate(unittest.TestCase):
    def morning(self, now, s, pulse=None):
        with mock.patch.object(D, "day_locked", return_value=False):
            return B.notify_texts(s, now, pulse)[0]

    def test_three_short_lines(self):
        now, s = site(moves=[mv()])
        m = self.morning(now, s, {"mp": 10, "days": {"2026-12-16": 0.61}})
        # one Lock Screen line (user, 2026-12-18: "80% to win (w..." was cut off): the move rides on the night line
        self.assertEqual(m["title"], "Up 113.1\u201391.8 \u00b7 74% to win")
        self.assertEqual(m["body"].split("\n"), [
            "Last night 35.0\u201312.0 (61% \u2192 74%) \u00b7 Thompson 15.0, Hellebuyck 12.4",
            "Today before 7:00 PM: add Kartye, drop Nazar (+2.1).",
            "Games left 18\u201314 \u00b7 projected 168\u2013141 \u00b7 4 moves left"])
        self.assertEqual(m["url"], "./?open=matchup")       # tapping opens your matchup
        self.assertEqual(m["tag"], "fh-daily")              # replaces the morning alert: still one push a day
        self.assertEqual(m["day"], "2026-12-17")            # the server sends it at 11 AM that day
        self.assertTrue(m["lock"])

    def test_lineup_fix_rides_in_the_update(self):
        # user, 2026-12-18: "Fix your lineup" came at 9:20 on its own; it belongs in the update
        now, s = site(moves=[mv()])
        s["alerts"] = [{"k": "warn", "t": "Adin Hill is not starting today (Carter Hart is in net)."}]
        m = self.morning(now, s)
        self.assertIn("Today before 7:00 PM: add Kartye, drop Nazar (+2.1). Adin Hill is not starting today "
                      "(Carter Hart is in net).", m["body"])
        self.assertEqual(m["fix"], ["Adin Hill is not starting today (Carter Hart is in net)."])
        now, s = site()
        s["alerts"] = [{"k": "warn", "t": "Start A (has a game today) in place of B (no game)."}]
        self.assertIn("\nToday before 7:00 PM: Start A (has a game today) in place of B (no game).\n",
                      self.morning(now, s)["body"])

    def test_only_counting_players(self):
        now, s = site()
        body = self.morning(now, s)["body"]
        self.assertNotIn("Bench Guy", body)                 # bench points don't count
        self.assertNotIn("Kucherov", body)                  # their best was below yours: not news

    def test_their_star_when_he_beat_yours(self):
        now, s = site(theirs=[[9, "F", 18.5, "Nikita Kucherov", "RW", "TBL"]])
        self.assertIn("\u00b7 their Kucherov 18.5", self.morning(now, s)["body"])

    def test_win_chance_movement(self):
        now, s = site()
        self.assertNotIn("was", self.morning(now, s, {"mp": 10, "days": {"2026-12-16": 0.73}})["title"])  # not news
        self.assertNotIn("was", self.morning(now, s, {"mp": 9, "days": {"2026-12-16": 0.30}})["title"])   # last week

    def test_several_moves_one_line(self):
        now, s = site(moves=[mv(), mv("Connor Brown", "Zach Benson", 1.6)])
        self.assertIn("Today before 7:00 PM: add Kartye, drop Nazar; add Brown, drop Benson (+3.7).",
                      self.morning(now, s)["body"])

    def test_ease_off_when_safely_ahead_late(self):
        now, s = site(p=0.93, days_left=3)
        self.assertIn("Today: nothing to do, you're safely ahead.", self.morning(now, s)["body"])
        now, s = site(p=0.93, days_left=3, moves=[mv(ahead="You're 93% to win already, so this one is optional.")])
        self.assertIn("Optional, you're safely ahead.", self.morning(now, s)["body"])
        now, s = site(p=0.93, days_left=5)                   # early in the week 93% isn't safe
        self.assertIn("Today: nothing to do.", self.morning(now, s)["body"])
        self.assertNotIn("safely", self.morning(now, s)["body"])

    def test_quiet_day_reads_the_moment(self):
        # user, 2026-12-18: used his last move and the app still talked like nothing happened. The push reads it.
        now, s = site()
        s["gameplan"].update(moves_left=0, limit=7)
        body = self.morning(now, s)["body"]
        self.assertIn("All 7 moves are in, so it's down to who plays.", body)
        self.assertIn("all 7 moves used", body)
        self.assertNotIn("0 moves left", body)
        now, s = site()
        s["gameplan"].update(moves_left=1, limit=7)
        body = self.morning(now, s)["body"]
        self.assertIn("holding your last move", body)
        self.assertIn("last move left", body)
        now, s = site(moves=[mv()])
        s["gameplan"].update(moves_left=1, limit=7)
        self.assertIn("That's your last move this week.", self.morning(now, s)["body"])

    def test_trailing_and_monday(self):
        now, s = site(me=80.0, them=95.5, p=0.31)
        self.assertEqual(self.morning(now, s)["title"], "Down 80.0\u201395.5 \u00b7 31% to win")
        now, s = site(today=0, me=0.0, them=0.0, p=0.58)
        m = self.morning(now, s)
        self.assertEqual(m["title"], "New week vs DeAngelos Desciples \u00b7 58% to win")
        self.assertNotIn("Last night", m["body"])

    def test_no_update_for_categories_or_dead_days(self):
        now, s = site()
        with mock.patch.object(B.L, "cats", return_value=True):
            self.assertIsNone(B.matchup_update(s, now))
        s["matchup"]["over"] = True
        self.assertIsNone(B.matchup_update(s, now))


class SendsAt11(unittest.TestCase):
    """The morning push goes out at 11 AM Eastern (user, 2026-12-13: "make it for like 11am"), once a day."""
    def setUp(self):
        import importlib, os, shutil
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        os.environ["DATA_DIR"] = str(self.tmp)
        import server
        self.S = importlib.reload(server)
        self.sent = []
        self.S.notify = lambda f, team=None: self.sent.append(json.loads(Path(f).read_text())["title"])

    def keep(self, lock_h=19):
        et = D.et_zone()
        work = self.tmp / "work"
        work.mkdir(exist_ok=True)
        lock = int(datetime(2026, 12, 17, lock_h, 0, tzinfo=et).timestamp() * 1000)
        (work / "notify_payload.json").write_text(json.dumps({"title": "Up 1", "body": "b", "day": "2026-12-17",
                                                              "lock": lock}))
        self.S.daily_keep(work)

    def at(self, h, m=0):
        return datetime(2026, 12, 17, h, m, tzinfo=D.et_zone())

    def test_waits_for_11_then_sends_once(self):
        self.keep()
        self.assertFalse(self.S.daily_send(None, now=self.at(9, 5)))
        self.assertTrue(self.S.daily_send(None, now=self.at(11, 0)))
        self.assertFalse(self.S.daily_send(None, now=self.at(11, 1)))   # once a day
        self.assertEqual(self.sent, ["Up 1"])
        sent = json.loads((self.tmp / "daily_send.json").read_text())
        self.assertNotIn("day", sent)

    def test_early_game_moves_it_up(self):
        self.keep(lock_h=12)                                 # 12 PM puck drop: due at 10:30
        self.assertFalse(self.S.daily_send(None, now=self.at(10, 29)))
        self.assertTrue(self.S.daily_send(None, now=self.at(10, 30)))

    def test_a_pre_game_build_never_sends_it_early(self):
        # user, 2026-12-18: picked 11 AM, got the update at 9:20 with the 1 PM game's pre-game build
        self.keep(lock_h=13)
        self.assertFalse(self.S.daily_send(None, now=self.at(9, 3)))
        self.assertFalse(self.S.alerts_open(None, self.at(9, 3)))
        self.assertTrue(self.S.daily_send(None, now=self.at(11, 0)))
        self.assertTrue(self.S.alerts_open(None, self.at(11, 0)))

    def test_move_reminder_waits_for_the_update(self):
        self.keep(lock_h=13)
        rem = self.tmp / "rem.json"
        rem.write_text(json.dumps({"title": "Add Hartman", "body": "b"}))
        self.assertFalse(self.S.move_reminder(rem, now=self.at(9, 3)))      # the 11 AM update carries the moves
        self.assertFalse(self.S.move_reminder(rem, now=self.at(9, 40)))     # and it stays down for the day
        self.assertEqual(self.sent, [])

    def test_move_reminder_after_the_update(self):
        self.keep(lock_h=19)                                 # 7 PM game: update at 11, reminder with the 3 PM build
        self.assertTrue(self.S.daily_send(None, now=self.at(11, 0)))
        self.S.ST["morning_at"] -= 4 * 3600
        rem = self.tmp / "rem.json"
        rem.write_text(json.dumps({"title": "Add Hartman", "body": "b"}))
        self.assertTrue(self.S.move_reminder(rem, now=self.at(15, 0)))
        self.assertEqual(self.sent, ["Up 1", "Add Hartman"])

    def test_lineup_fix_rides_in_the_update(self):
        et = D.et_zone()
        work = self.tmp / "work"
        work.mkdir(exist_ok=True)
        lock = int(datetime(2026, 12, 17, 13, 0, tzinfo=et).timestamp() * 1000)
        (work / "notify_payload.json").write_text(json.dumps({"title": "Up 1", "body": "b", "day": "2026-12-17",
                                                              "lock": lock, "fix": ["k1"]}))
        self.S.daily_keep(work)
        self.assertTrue(self.S.daily_send(None, now=self.at(11, 0)))
        self.assertNotIn("fix", json.loads((self.tmp / "daily_send.json").read_text()))
        seen = json.loads((self.S.tdir(None) / "alerts_seen.json").read_text())
        self.assertEqual(seen["lineup"], {"date": "2026-12-17", "keys": ["k1"]})

    def test_not_yesterdays_and_not_at_night(self):
        self.keep()
        nxt = datetime(2026, 12, 18, 11, 0, tzinfo=D.et_zone())
        self.assertFalse(self.S.daily_send(None, now=nxt))
        self.assertFalse(self.S.daily_send(None, now=self.at(18, 30)))

    def test_hour_picked_in_settings(self):
        # Settings > Alerts > Daily update (user, 2026-12-16): the push waits for the chosen hour instead of 11 AM
        (self.tmp / "alert_prefs.json").write_text(json.dumps({"hour": 9}))
        self.assertEqual(self.S.alert_prefs()["hour"], 9)
        self.keep()
        self.assertFalse(self.S.daily_send(None, now=self.at(8, 59)))
        self.assertTrue(self.S.daily_send(None, now=self.at(9, 0)))

    def test_late_hour_still_comes_before_an_early_game(self):
        (self.tmp / "alert_prefs.json").write_text(json.dumps({"hour": 14}))
        self.keep(lock_h=13)                                 # 1 PM puck drop: due at 11:30, not 2 PM
        self.assertFalse(self.S.daily_send(None, now=self.at(11, 29)))
        self.assertTrue(self.S.daily_send(None, now=self.at(11, 30)))

    def test_bad_hour_falls_back_to_11(self):
        (self.tmp / "alert_prefs.json").write_text(json.dumps({"hour": 3}))
        self.assertEqual(self.S.alert_prefs()["hour"], 11)

    def test_settings_says_why_it_did_not_come(self):
        """Settings > Alerts explains a missed daily update (user, 2026-12-16: "i still havent gotten one")."""
        self.assertEqual(self.S.daily_status(None, self.at(10, 0))["state"], "waiting")
        self.S.SEND_ALERTS = False
        self.assertIn("SEND_ALERTS", self.S.daily_status(None, self.at(11, 5))["why"])
        self.S.SEND_ALERTS = True
        self.S.subs_for = lambda team=None: [{"endpoint": "https://x"}]
        self.S.ST["last_error"] = "morning: build failed (exit 1)"
        st = self.S.daily_status(None, self.at(11, 5))         # no build today
        self.assertEqual(st["state"], "missed")
        self.assertIn("hasn't been built", st["why"])
        self.assertIn("exit 1", st["why"])
        self.keep()
        self.S.daily_tick.__globals__["et_now"] = lambda: self.at(11, 5)
        self.S.daily_tick()
        self.assertEqual(self.sent, ["Up 1"])
        self.assertEqual(self.S.daily_status(None, self.at(11, 6))["state"], "sent")

    def test_a_bad_friend_file_never_stops_the_owner(self):
        bad = self.S.TEAMS / "1-5"
        bad.mkdir(parents=True)
        (bad / self.S.DAILY_FILE).write_text("[1, 2]")       # not a dict
        self.keep()
        self.S.et_now = lambda: self.at(11, 5)
        self.S.daily_tick()
        self.assertEqual(self.sent, ["Up 1"])


class Pulse(unittest.TestCase):
    def test_keeps_the_last_number_before_puck_drop(self):
        now, s = site()
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "pulse.json"
            with mock.patch.object(D, "day_locked", return_value=False):
                B.record_pulse(s, now, f)
                s["matchup"]["p_win"] = 0.8
                B.record_pulse(s, now, f)
            with mock.patch.object(D, "day_locked", return_value=True):
                s["matchup"]["p_win"] = 0.2                 # games under way: not a baseline
                rec = B.record_pulse(s, now, f)
            self.assertEqual(json.loads(f.read_text())["days"], {"2026-12-17": 0.8})
            self.assertEqual(rec["mp"], 10)
            s["sb"]["mp"] = 11                              # a new week starts fresh
            with mock.patch.object(D, "day_locked", return_value=False):
                rec = B.record_pulse(s, now, f)
            self.assertEqual(rec, {"mp": 11, "days": {"2026-12-17": 0.2}})


if __name__ == "__main__":
    unittest.main()
