"""Next week counts too (user, 2026-12-08: "someone playing on Saturday or Sunday and then playing 4 games next week
would be a good add?"). Late in a matchup the plan credits a move for next week's lineup (core.NEXT_W), and the
next-week preview counts today's planned moves as made."""
import unittest
from unittest import mock

import core as C
import longterm as LT
import streams as STR
from test_plan_list import fake_inputs, player

SUN = ["Sun Dec 13"]


def roster(weak_next):
    """Nine solid forwards (all play Sunday and every day next week) plus a weak 10th forward in UTIL."""
    r = [(player(100 + i, f"Solid Forward{i}", out=2.0), [2.0], None) for i in range(9)]
    r.append((player(200, "Weak Wing", tm="BUF", out=1.0), [1.0], 1.0))
    tails = [[2.0] * 7] * 9 + [weak_next]
    return r, tails


def run(ro, tails, fas, fa_tails, w):
    ents = fake_inputs(ro, fas)
    _, base, pool = ents
    for b, t in zip(base, tails):
        b["vt"] = t
    for x, t in zip(pool, fa_tails):
        x["vt"] = t
    with mock.patch.object(C, "build_inputs", return_value=ents), \
            mock.patch.object(C, "cost", return_value=0.0), \
            mock.patch.object(C, "NEXT_W", w), \
            mock.patch.object(LT, "assess", return_value=None):
        return C.plan([], [], None, 1, SUN, {}, {}, 1, {}, reasons=False, tail=True)


class NextWeekCredit(unittest.TestCase):
    # Sunday: the add plays Sunday like the drop (+0.2 today), but has 4 games next week to the drop's 1
    FA = [(player(1, "Four Games", out=1.2), [1.2])]
    FA_NEXT = [[1.2, 0, 1.2, 0, 1.2, 0, 1.2]]
    WEAK_NEXT = [0, 0, 1.0, 0, 0, 0, 0]

    def test_last_day_add_gets_next_week_credit(self):
        ro, tails = roster(self.WEAK_NEXT)
        res = run(ro, tails, self.FA, self.FA_NEXT, 0.15)
        self.assertEqual([(m["add"]["n"], m["drop"]["n"]) for m in res["moves"]], [("Four Games", "Weak Wing")])
        mv = res["moves"][0]
        self.assertAlmostEqual(mv["gain"], 0.2, places=2)         # this week
        self.assertAlmostEqual(mv["nxw"], 3.8, places=1)          # next week's lineup: 4.8 - 1.0
        self.assertAlmostEqual(mv["nxt"], 0.57, places=2)         # weighted (NEXT_W)
        self.assertAlmostEqual(mv["net"], 0.77, places=2)
        self.assertEqual((mv["gan"], mv["gdn"]), (4, 1))

    def test_without_credit_the_move_is_left_off(self):
        ro, tails = roster(self.WEAK_NEXT)
        res = run(ro, tails, self.FA, self.FA_NEXT, 0.0)
        self.assertEqual(res["moves"], [])

    def test_a_move_that_hurts_next_week_is_marked_down(self):
        # +0.6 today, but the drop plays every day next week and the add only twice
        ro, tails = roster([1.0] * 7)
        fas = [(player(1, "Sunday Only", out=1.6), [1.6])]
        on = run(ro, tails, fas, [[0, 0, 1.6, 0, 0, 1.6, 0]], 0.15)
        off = run(ro, tails, fas, [[0, 0, 1.6, 0, 0, 1.6, 0]], 0.0)
        self.assertEqual(len(off["moves"]), 1)
        self.assertEqual(on["moves"], [])                         # 0.6 - 0.15 x 3.8 = 0.03: under the late bar

    def test_old_callers_without_next_week_values_are_unchanged(self):
        ro, _ = roster(self.WEAK_NEXT)
        ents = fake_inputs(ro, self.FA)                           # no "vt" on any row
        with mock.patch.object(C, "build_inputs", return_value=ents), \
                mock.patch.object(C, "cost", return_value=0.0), \
                mock.patch.object(LT, "assess", return_value=None):
            res = C.plan([], [], None, 1, SUN, {}, {}, 1, {}, reasons=False)
        self.assertEqual(res["moves"], [])

    def test_reason_says_next_week(self):
        mv = {"nxt": 1.2, "gan": 4, "gdn": 1}
        s = C.next_note(mv, player(1, "Tye Kartye"), player(2, "Zach Benson"))
        self.assertIn("Kartye has 4 games then, Benson 1.", s)
        self.assertEqual(C.next_note({"nxt": 0.4, "gan": 4, "gdn": 1}, player(1, "A B"), player(2, "C D")), "")


class TailValues(unittest.TestCase):
    def test_next_week_values_follow_the_schedule_after_this_matchup(self):
        game = lambda tm, i: ("BOS", True) if i in (1, 3, 4) else None     # noqa: E731
        p = player(1, "A B", out=2.0)
        with mock.patch.object(STR, "_mult", return_value=(1.0, None)):
            v = C.tail_values(p, game, 2, {}, {})
        self.assertEqual(len(v), C.NEXT_DAYS)
        self.assertEqual([x > 0 for x in v][:3], [False, True, True])     # plan days 2, 3, 4 = next Mon, Tue, Wed

    def test_injured_player_counts_what_you_are_likely_to_get_back(self):
        game = lambda tm, i: ("BOS", True)                                  # noqa: E731
        p = player(1, "A B", out=2.0, inj="INJURY_RESERVE")
        with mock.patch.object(STR, "_mult", return_value=(1.0, None)):
            v = C.tail_values(p, game, 0, {}, {})
        self.assertAlmostEqual(v[0], round(STR._with_eff(p)["out"] * LT.INJ_BACK["INJURY_RESERVE"], 3), places=3)


if __name__ == "__main__":
    unittest.main()
