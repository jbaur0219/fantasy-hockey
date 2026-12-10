"""Dead days at the end of a matchup (Feb 4-7 2027 have no NHL games): once no game is left, the result is decided."""
import unittest

import dashboard as D

H = 3600_000


class DeadDays(unittest.TestCase):
    def setUp(self):
        self.now = 1_800_000_000_000
        self.games = {1: {"10": [{"date": self.now - 30 * H}], "11": []}, 2: {"12": []}}

    def test_no_games_left(self):
        self.assertFalse(D.games_remaining(self.games, [11, 12], self.now))

    def test_game_still_to_play(self):
        self.games[2]["12"] = [{"date": self.now + 20 * H}]
        self.assertTrue(D.games_remaining(self.games, [11, 12], self.now))

    def test_game_in_progress_counts(self):
        self.games[1]["11"] = [{"date": self.now - 2 * H}]
        self.assertTrue(D.games_remaining(self.games, [11, 12], self.now))

    def test_long_finished_game_does_not(self):
        self.games[1]["11"] = [{"date": self.now - 7 * H}]
        self.assertFalse(D.games_remaining(self.games, [11, 12], self.now))


class DeadDayAlert(unittest.TestCase):
    def test_morning_alert_says_the_week_is_over(self):
        from datetime import datetime
        import build as B
        now = int(datetime(2027, 2, 5, 9, 0, tzinfo=D.et_zone()).timestamp() * 1000)
        clock = {"built": now, "dates": ["2027-02-05"], "labels": ["Fri Feb 5"], "lock": [None]}
        site = {"clock": clock, "gameplan": {"moves": [], "moves_left": 2, "unlimited": False},
                "matchup": {"p_win": 1.0, "over": True, "me_now": 101.24, "opp_now": 88.0, "opp_name": "Sam's Fellas"}}
        morning, reminder = B.notify_texts(site, now)
        self.assertIsNone(reminder)
        self.assertIn("No NHL games left this week", morning["body"])
        self.assertIn("101.2 to 88.0 against Sam's Fellas, a win", morning["body"])
        self.assertNotIn("Win chance", morning["body"])
        self.assertNotIn("moves left", morning["body"])


if __name__ == "__main__":
    unittest.main()
