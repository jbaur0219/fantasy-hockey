"""Weekly projections keep tonight's games after the day's first puck drop (scaled to what is left of each game)."""
import streams as STR

DAY = 24 * 3600 * 1000
T0 = 1_800_000_000_000          # first puck drop of the day


def _fn(now):
    abbr = {1: "BOS", 2: "TOR", 3: "VAN", 4: "SEA"}
    games = {1: {"10": [{"date": T0, "homeProTeamId": 1, "awayProTeamId": 2}]},
             2: {"10": [{"date": T0, "homeProTeamId": 1, "awayProTeamId": 2}]},
             3: {"10": [{"date": T0 + 3 * 3600000, "homeProTeamId": 3, "awayProTeamId": 4}]},
             4: {"10": [{"date": T0 + 3 * 3600000, "homeProTeamId": 3, "awayProTeamId": 4}]}}
    return STR.make_game_fn(abbr, games, 10, now)


def test_add_lock_unchanged():
    g = _fn(T0 + 60_000)
    assert g("BOS", 0) is None and g("VAN", 0) is None      # nobody can be added for today once it has started


def test_projection_keeps_later_and_running_games():
    g = _fn(T0 + 30 * 60_000)                                  # 30 minutes into the 7 PM game
    assert g.proj("VAN", 0) == ("SEA", True) and g.left("VAN", 0) == 1.0     # 10 PM game: all of it still to come
    assert g.proj("BOS", 0) == ("TOR", True) and 0.75 < g.left("BOS", 0) < 0.85
    assert g.proj.line("BOS", 0) is None                       # pre-game line no longer used once it started


def test_projection_drops_finished_games():
    g = _fn(T0 + 4 * 3600000)
    assert g.proj("BOS", 0) is None and g.left("BOS", 0) == 0.0
    assert g.proj("VAN", 0) is not None
