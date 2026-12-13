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

    def test_title_is_the_score_and_chance(self):
        now, s = site()
        m = self.morning(now, s)
        self.assertEqual(m["title"], "You're up 113.1–91.8 · 74% to win")
        self.assertEqual(m["url"], "./?open=matchup")       # tapping opens your matchup
        self.assertEqual(m["tag"], "fh-daily")              # replaces the morning alert: still one push a day

    def test_your_own_players_not_the_league(self):
        now, s = site()
        body = self.morning(now, s)["body"]
        self.assertIn("You won last night 35.0–12.0", body)
        self.assertIn("Thompson 15.0 and Hellebuyck 12.4 led you.", body)
        self.assertIn("Stone was blanked.", body)
        self.assertNotIn("Off Night", body)                 # no game last night: not blanked, just off
        self.assertNotIn("Bench Guy", body)                 # bench points don't count
        self.assertNotIn("Kucherov", body)                  # their best was below yours: not news

    def test_their_star_when_he_beat_yours(self):
        now, s = site(theirs=[[9, "F", 18.5, "Nikita Kucherov", "RW", "TBL"]])
        self.assertIn("Kucherov had 18.5 for them.", self.morning(now, s)["body"])

    def test_games_left_edge_and_projection(self):
        now, s = site()
        self.assertIn("Games left: 18 to 14 (+4). Projected 168–141.", self.morning(now, s)["body"])

    def test_win_chance_movement(self):
        now, s = site()
        body = self.morning(now, s, {"mp": 10, "days": {"2026-12-16": 0.61}})["body"]
        self.assertIn("Up from 61%.", body)
        body = self.morning(now, s, {"mp": 10, "days": {"2026-12-16": 0.73}})["body"]
        self.assertNotIn("from 73%", body)                  # a point or two isn't news
        body = self.morning(now, s, {"mp": 9, "days": {"2026-12-16": 0.30}})["body"]
        self.assertNotIn("from 30%", body)                  # last week's number never counts

    def test_todays_moves_come_second_so_they_show_unexpanded(self):
        now, s = site(moves=[mv()])
        last = self.morning(now, s)["body"].split("\n")[1]
        self.assertIn("Make this move today before 7:00 PM: add Jordan Kartye (SEA), drop Frank Nazar", last)
        self.assertIn("4 moves left this week", last)
        self.assertNotIn("Win chance", self.morning(now, s)["body"])   # the title has it

    def test_ease_off_when_safely_ahead_late(self):
        now, s = site(p=0.93, days_left=3)
        self.assertIn("No move needed today: you're safely ahead.", self.morning(now, s)["body"])
        now, s = site(p=0.93, days_left=3, moves=[mv(ahead="You're 93% to win already, so this one is optional.")])
        self.assertIn("You're safely ahead, so that's optional.", self.morning(now, s)["body"])
        now, s = site(p=0.93, days_left=5)                   # early in the week 93% isn't safe
        self.assertIn("No move to make today.", self.morning(now, s)["body"])

    def test_trailing_and_monday(self):
        now, s = site(me=80.0, them=95.5, p=0.31)
        self.assertEqual(self.morning(now, s)["title"], "You're down 80.0–95.5 · 31% to win")
        now, s = site(today=0, me=0.0, them=0.0, p=0.58)
        m = self.morning(now, s)
        self.assertEqual(m["title"], "New week vs DeAngelos Desciples · 58% to win")
        self.assertNotIn("led you", m["body"])

    def test_push_stays_short(self):
        now, s = site(moves=[mv(), mv("Second Guy", "Other Guy")], theirs=[[9, "F", 18.5, "Nikita Kucherov", "RW", "TBL"]])
        m = self.morning(now, s, {"mp": 10, "days": {"2026-12-16": 0.61}})
        self.assertLessEqual(len(m["body"].split("\n")), 4)
        self.assertLessEqual(len(m["title"]), 45)

    def test_no_update_for_categories_or_dead_days(self):
        now, s = site()
        with mock.patch.object(B.L, "cats", return_value=True):
            self.assertIsNone(B.matchup_update(s, now))
        s["matchup"]["over"] = True
        self.assertIsNone(B.matchup_update(s, now))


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
