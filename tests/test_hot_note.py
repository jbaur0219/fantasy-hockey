"""The move reason names a clearly hotter free agent the plan passed over in a close call (user, 2026-12-06)."""
import core as C


def _p(n, rec, rgp=6, grp="F"):
    return {"id": n, "n": n, "grp": grp, "rec": rec, "rgp": rgp, "inj": "ACTIVE", "tm": "NYR", "pos": "LW"}


def test_names_hot_player_with_fewer_games():
    x = {"p": _p("Tye Kartye", 1.2), "v": [1.4, 1.4, 0, 0, 1.4, 0, 1.4]}
    pool = [x, {"p": _p("T.J. Hughes", 2.5), "v": [1.7, 1.7, 0, 0, 0, 1.7, 0]}]
    s = C.hot_note(x, 0, 7, pool, {0})
    assert "T.J. Hughes is hotter lately (2.5 a game) but plays 3 games to Kartye's 4." in s


def test_quiet_when_not_close_or_not_hot():
    x = {"p": _p("A B", 1.2), "v": [1.4] * 4 + [0] * 3}
    far = {"p": _p("C D", 2.6), "v": [1.5, 0, 0, 0, 0, 0, 0]}          # nowhere near the pick's week
    mild = {"p": _p("E F", 1.7), "v": [1.6] * 4 + [0] * 3}             # not clearly hotter
    thin = {"p": _p("G H", 3.0, rgp=2), "v": [1.6] * 4 + [0] * 3}      # one big night is not form
    added = {"p": _p("I J", 2.9), "v": [1.6] * 4 + [0] * 3}            # already added by another move
    assert C.hot_note(x, 0, 7, [x, far, mild, thin, added], {0, 4}) == ""
