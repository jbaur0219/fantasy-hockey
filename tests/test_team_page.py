import unittest

import site_builder as SB


class LeagueSchedule(unittest.TestCase):
    def test_rows_for_played_and_future_weeks_skip_byes(self):
        lg = {"schedule": [
            {"matchupPeriodId": 1, "winner": "HOME", "home": {"teamId": 1, "totalPoints": 101.25}, "away": {"teamId": 2, "totalPoints": 90}},
            {"matchupPeriodId": 1, "winner": "TIE", "home": {"teamId": 3, "totalPoints": 80}, "away": {"teamId": 4, "totalPoints": 80}},
            {"matchupPeriodId": 2, "winner": "UNDECIDED", "home": {"teamId": 2, "totalPoints": 12}, "away": {"teamId": 1, "totalPoints": 30}},
            {"matchupPeriodId": 2, "winner": "UNDECIDED", "home": {"teamId": 3}},            # bye
        ]}
        self.assertEqual(SB.league_schedule(lg), [[1, 1, 2, 101.25, 90, 1], [1, 3, 4, 80, 80, 3], [2, 2, 1, None, None, 0]])

    def test_no_schedule(self):
        self.assertEqual(SB.league_schedule({}), [])


if __name__ == "__main__":
    unittest.main()
