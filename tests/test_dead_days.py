"""Dead days at the end of a matchup (Feb 4-7 2027 have no NHL games): once no game is left, the result is decided."""
import unittest

import dashboard as D

H = 3600_000


class DeadDays(unittest.TestCase):
    def setUp(self):
        self._slate = D._nhl_slate
        D._nhl_slate = lambda day, now: None            # no network in tests: a recent game counts as still on
        self.now = 1_800_000_000_000
        self.games = {1: {"10": [{"date": self.now - 30 * H}], "11": []}, 2: {"12": []}}

    def tearDown(self):
        D._nhl_slate = self._slate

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

    def test_last_game_final_closes_the_week(self):
        # Sunday night 2026-12-13: the week's last games ended ~10 minutes before the post-game build, inside the grace
        # window. The NHL says final, so the week is decided (100%, not 99%).
        t = self.now - 3 * H
        self.games[1]["11"] = [{"date": t}]
        D._SLATES.clear()
        D._nhl_slate = lambda day, now: [(t, "OFF"), (t + 5 * 60_000, "FINAL")]
        self.assertFalse(D.games_remaining(self.games, [11, 12], self.now))

    def test_one_game_at_that_start_still_on(self):
        t = self.now - 3 * H
        self.games[1]["11"] = [{"date": t}]
        D._nhl_slate = lambda day, now: [(t, "FINAL"), (t, "LIVE")]
        self.assertTrue(D.games_remaining(self.games, [11, 12], self.now))

    def test_nhl_feed_down_keeps_the_week_open(self):
        self.games[1]["11"] = [{"date": self.now - 3 * H}]
        D._nhl_slate = lambda day, now: None
        self.assertTrue(D.games_remaining(self.games, [11, 12], self.now))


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


    def test_morning_alert_names_the_leftover_moves(self):
        from datetime import datetime
        import build as B
        now = int(datetime(2027, 2, 5, 9, 0, tzinfo=D.et_zone()).timestamp() * 1000)
        clock = {"built": now, "dates": ["2027-02-05"], "labels": ["Fri Feb 5"], "lock": [None]}
        mv = {"t": 0, "day": "Mon Feb 8", "add": {"n": "Jared Spurgeon", "tm": "MIN"}, "drop": {"n": "Trevor Zegras"},
              "gain": 5.7, "now": True}
        site = {"clock": clock, "gameplan": {"moves": [], "moves_left": 2, "unlimited": False},
                "matchup": {"p_win": 0.0, "over": True, "me_now": 80.0, "opp_now": 88.0},
                "weekplan": {"preview": {"moves": [mv, {**mv, "now": None, "add": {"n": "Later Guy", "tm": "BOS"}}]}}}
        body = B.notify_texts(site, now)[0]["body"]
        self.assertIn("a loss", body)
        self.assertIn("leftover moves now for next week: add Jared Spurgeon (MIN), drop Trevor Zegras (+5.7 pts)", body)
        self.assertNotIn("Later Guy", body)


class LeftoverPlan(unittest.TestCase):
    """weekplan.next_week plans next week with this week's leftover moves on top, only for next week's first day."""

    def _run(self, over, moves_left, plans, days_left=3, lock0=None):
        import weekplan as WK
        from unittest import mock
        calls = []

        def fake_plan(*a, **k):
            calls.append(a[7])
            return plans[len(calls) - 1]
        site = {"matchup": {"days_left": days_left, "over": over}, "clock": {"lock": [lock0]}, "gameplan": {"moves_left": moves_left, "moves": []},
                "mine": [], "fas": [], "pending": []}
        data = {"roster": {"scoringPeriodId": 100}, "schedules": None}
        with mock.patch.object(WK.D, "schedule_maps", return_value=({}, {1: {str(100 + i): [{"date": 1}] for i in range(1, 8)}})), \
                mock.patch.object(WK.STR, "make_game_fn", return_value=None), \
                mock.patch.object(WK.D, "day_clock_games", return_value={"labels": ["Mon"] * 7}), \
                mock.patch.object(WK.D, "ir_free", return_value=0), \
                mock.patch("longterm.future_games", return_value={}), \
                mock.patch("core.plan", side_effect=fake_plan), mock.patch.object(WK.PL, "MOVE_LIMIT", 3):
            out = WK.next_week({}, data, {}, {}, 0, site)
        return out, calls

    @staticmethod
    def _p(ts):
        return {"base": 100, "total": 110, "gain": 10, "moves": [{"t": t, "net": 5 - i, "add": {}, "drop": {}} for i, t in enumerate(ts)]}

    def test_first_day_moves_use_the_leftovers(self):
        out, calls = self._run(True, 2, [self._p([0, 0, 2, 4])])
        self.assertEqual(calls, [5])
        self.assertEqual(out["now"], 2)
        self.assertEqual([m.get("now") for m in out["moves"]], [True, True, None, None])

    def test_falls_back_when_later_moves_need_more_than_next_weeks_limit(self):
        out, calls = self._run(True, 2, [self._p([0, 2, 3, 4, 5]), self._p([0, 2, 4])])
        self.assertEqual(calls, [5, 3])
        self.assertEqual(out["now"], 1)

    def test_sunday_night_after_the_games_gets_no_leftovers(self):
        out, calls = self._run(True, 2, [self._p([0, 2])], days_left=1, lock0=123)
        self.assertEqual(calls, [3])
        self.assertEqual(out["now"], 0)

    def test_last_game_day_night_with_dead_days_after_still_counts(self):
        out, calls = self._run(True, 2, [self._p([0, 2])], days_left=5, lock0=123)
        self.assertEqual(calls, [5])

    def test_normal_last_day_is_unchanged(self):
        out, calls = self._run(False, 2, [self._p([0, 2])])
        self.assertEqual(calls, [3])
        self.assertEqual(out["now"], 0)


if __name__ == "__main__":
    unittest.main()
