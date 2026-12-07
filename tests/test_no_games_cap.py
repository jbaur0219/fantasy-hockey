"""A skater with no games this season is valued at no more than a typical free agent (user, 2026-12-07: Tarasenko,
signed Dec 5 with 0 games, was called the better player per game than Barron)."""
import analyze as A
import core


def test_cap_no_games_skater():
    p = {"group": "F", "gp": 0, "outlook": 1.86}
    A.cap_no_games(p)
    assert p["outlook"] == 1.45


def test_players_with_games_untouched():
    p = {"group": "F", "gp": 12, "outlook": 1.86}
    A.cap_no_games(p)
    assert p["outlook"] == 1.86
    g = {"group": "G", "gp": 0, "outlook": 3.0}
    A.cap_no_games(g)
    assert g["outlook"] == 3.0


def test_low_projection_kept():
    p = {"group": "D", "gp": 0, "outlook": 0.9}
    A.cap_no_games(p)
    assert p["outlook"] == 0.9


def test_headline_says_he_hasnt_played():
    xp = {"n": "Vladimir Tarasenko", "grp": "F", "tm": "NYR", "gp": 0, "inj": "ACTIVE", "rl": "F1 - PP1"}
    yp = {"n": "Morgan Barron", "grp": "F", "tm": "WPG", "gp": 25, "inj": "ACTIVE"}
    mv = {"ga": 4, "gd": 3, "ca": 4, "cd": 2}
    h = core.headline(mv, xp, yp)
    assert "hasn't played a game this season" in h
