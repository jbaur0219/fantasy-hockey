"""Hot recent form only counts once it rests on enough games (user, 2026-11-30: Colton Sissons was protected as a
"producing" player because of 5.4 pts in 2 games, while Will Smith, with more games and a higher projection, was dropped)."""
import streams as STR


def _sissons(rgp):
    return {"n": "Colton Sissons", "grp": "F", "slot": "F", "inj": "ACTIVE", "gp": 21, "ppg": 1.17, "rec": 2.70,
            "rgp": rgp, "out": 1.2, "cls": "depth", "rl": "F3"}


def test_two_hot_games_do_not_protect():
    assert not STR.producing(_sissons(2))
    ok, _ = STR.drop_rule(_sissons(2), 3, 4)
    assert ok


def test_real_hot_run_still_protects():
    assert STR.producing(_sissons(5))


def test_season_producer_still_protected():
    p = dict(_sissons(1), ppg=2.0)
    assert STR.producing(p)


def test_old_data_without_game_count_unchanged():
    p = _sissons(2)
    del p["rgp"]
    assert STR.producing(p)


def test_short_run_not_blended_into_value():
    assert STR.eff_out(_sissons(2)) < STR.eff_out(_sissons(5))
