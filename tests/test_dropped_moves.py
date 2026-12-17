"""A move the plan drops stays listed with its reason until its day starts (user, 2026-12-17: an add Mittelstadt,
drop Moore move vanished between two updates and the one-update note saying why was never seen)."""
import weekplan as WK

LABELS = ["Thu Dec 17", "Fri Dec 18", "Sat Dec 19"]
LOCK = [1_000_000, 2_000_000, 3_000_000]
CLOCK = {"labels": LABELS, "lock": LOCK, "dates": ["2026-12-17", "2026-12-18", "2026-12-19"]}


def ch(add, drop, day, why="gone", at=1):
    return {"add": {"id": add, "n": f"A{add}"}, "drop": {"id": drop, "n": f"D{drop}"}, "day": day, "why": why, "at": at}


def mv(add, drop, day):
    return {"add": {"id": add}, "drop": {"id": drop}, "day": day}


def test_a_dropped_move_survives_the_next_update():
    old = [ch(1, 2, "Thu Dec 17")]
    out = WK._carry_changes(old, [], set(), {"moves": []}, CLOCK, 500_000)
    assert [c["add"]["id"] for c in out] == [1]


def test_it_goes_once_its_day_starts():
    old = [ch(1, 2, "Thu Dec 17"), ch(3, 4, "Fri Dec 18")]
    out = WK._carry_changes(old, [], set(), {"moves": []}, CLOCK, 1_500_000)
    assert [c["add"]["id"] for c in out] == [3]


def test_it_goes_when_the_move_comes_back_or_was_made():
    old = [ch(1, 2, "Fri Dec 18"), ch(3, 4, "Fri Dec 18")]
    out = WK._carry_changes(old, [], {3}, {"moves": [mv(1, 2, "Sat Dec 19")]}, CLOCK, 500_000)
    assert out == []


def test_the_newest_reason_wins():
    old = [ch(1, 2, "Fri Dec 18", why="old", at=1)]
    new = [ch(1, 2, "Fri Dec 18", why="new", at=2)]
    out = WK._carry_changes(old, new, set(), {"moves": []}, CLOCK, 500_000)
    assert [(c["why"], c["at"]) for c in out] == [("new", 2)]
