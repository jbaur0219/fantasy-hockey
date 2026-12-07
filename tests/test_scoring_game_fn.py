"""The shown matchup projection counts tonight's games that haven't started, even after the day's first puck
(2026-12-06: "Projected 120" equalled the 119.8 score at 7:31 PM with WPG-ANA still to play)."""
import streams as STR

ABBR = {1: "PIT", 2: "SJS", 3: "WPG", 4: "ANA"}
SP, NOW = 70, 1_000_000
GAMES = {1: {"70": [{"date": NOW - 3600_000, "homeProTeamId": 1, "awayProTeamId": 2}]},
         2: {"70": [{"date": NOW - 3600_000, "homeProTeamId": 1, "awayProTeamId": 2}]},
         3: {"70": [{"date": NOW + 1800_000, "homeProTeamId": 4, "awayProTeamId": 3}]},
         4: {"70": [{"date": NOW + 1800_000, "homeProTeamId": 4, "awayProTeamId": 3}]}}


def test_adds_lock_the_whole_day():
    g = STR.make_game_fn(ABBR, GAMES, SP, NOW)
    assert g("ANA", 0) is None and g("PIT", 0) is None


def test_scoring_counts_unstarted_games_only():
    g = STR.make_game_fn(ABBR, GAMES, SP, NOW, scoring=True)
    assert g("ANA", 0) == ("WPG", True)
    assert g("WPG", 0) == ("ANA", False)
    assert g("PIT", 0) is None          # already started: its points are in the score
