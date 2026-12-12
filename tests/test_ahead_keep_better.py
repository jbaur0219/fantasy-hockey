"""Already winning: ease off (user, 2026-12-11, 93% to win with "drop Nazar for Kartye, +1.6 pts" on the plan: "I thought
we made it dynamic to where it would adjust moves and risk based on the situation")."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import core as C          # noqa: E402
import longterm as LT     # noqa: E402

SAFE = {"lead": 25.0, "sd": 18.0, "p": 0.93}
CLOSE = {"lead": 2.0, "sd": 18.0, "p": 0.55}
FUT = {"CHI": 10, "SEA": 10}


def mv(net=1.6, drop_pg=2.0, add_pg=1.5, own=15, ir=False):
    y = {"tm": "CHI", "grp": "F", "out": drop_pg, "own": own, "inj": "ACTIVE"}    # Nazar: better after this week
    x = {"tm": "SEA", "grp": "F", "out": add_pg, "inj": "ACTIVE"}                 # Kartye: a few more games now
    c = LT.cost(y, x, FUT)
    return {"g": "F", "net": net, "cost": c, "gain": net + c, "ir": ir, "_xp": x, "_yp": y}


class AheadKeepBetter(unittest.TestCase):
    def test_small_gain_for_a_better_player_is_held_when_the_week_is_won(self):
        m = mv()
        self.assertGreater(LT.gap(m["_yp"], m["_xp"], FUT), m["cost"])      # the plan assumed he could be re-added
        self.assertTrue(C.ahead_keep_better(m, SAFE, FUT))

    def test_close_week_keeps_it(self):
        self.assertFalse(C.ahead_keep_better(mv(), CLOSE, FUT))

    def test_big_gain_still_shows(self):
        self.assertFalse(C.ahead_keep_better(mv(net=8.0), SAFE, FUT))

    def test_clear_long_term_upgrade_still_shows(self):
        self.assertFalse(C.ahead_keep_better(mv(drop_pg=1.0, add_pg=1.6), SAFE, FUT))

    def test_one_game_stream_held_even_when_the_drop_is_no_better(self):
        # user, 2026-12-12, 93% Fri night: Add McTavish / Drop Kulich +1.5, Add McCabe / Drop Nazar +1.7 still showed
        for net in (1.5, 1.7, 2.9):
            self.assertTrue(C.ahead_keep_better(mv(net=net, drop_pg=1.5, add_pg=1.5), SAFE, FUT))
            self.assertTrue(C.ahead_keep_better(mv(net=net, drop_pg=1.4, add_pg=1.5), SAFE, FUT))

    def test_reads_the_win_chance_today_shows(self):
        # the plan's own read (opponent streaming taken out) can sit under 85% while Today shows 93%
        self.assertTrue(C.ahead_keep_better(mv(), dict(SAFE, p=0.80, p_show=0.93), FUT))
        self.assertFalse(C.ahead_keep_better(mv(), dict(SAFE, p=0.93, p_show=0.80), FUT))

    def test_ir_moves_are_untouched(self):
        self.assertFalse(C.ahead_keep_better(mv(ir=True), SAFE, FUT))

    def test_cost_unchanged_by_the_refactor(self):
        y = {"tm": "CHI", "grp": "F", "out": 2.0, "own": 50, "inj": "OUT"}
        x = {"tm": "SEA", "grp": "F", "out": 1.5, "inj": "ACTIVE"}
        gap = (2.0 * 10 - 1.5 * 10) * LT.INJ_BACK["OUT"]
        self.assertAlmostEqual(LT.gap(y, x, FUT), gap)
        self.assertAlmostEqual(LT.cost(y, x, FUT), round(gap * (LT.FIX_SHARE + (1 - LT.FIX_SHARE) * LT.gone_chance(y)), 3))


class OnlyLateInTheWeek(unittest.TestCase):
    def test_ease_off_waits_for_the_last_three_days(self):
        # user, 2026-12-11: "Maybe like 85% with 3 or less days to go?"
        import inspect
        self.assertEqual(C.SAFE_DAYS, 3)
        src = inspect.getsource(C.plan)
        self.assertIn("risk if ndays <= SAFE_DAYS else None", src)
        self.assertIn("ahead_keep_better(mv, risk_late", src)
        self.assertIn("optional_note(mv, risk_late, nxt_games)", src)


class OptionalNote(unittest.TestCase):
    def test_small_move_is_optional_when_safe(self):
        self.assertEqual(C.optional_note({"net": 1.2}, dict(SAFE, p_show=0.93)),
                         "You're 93% to win already, so this one is optional.")

    def test_big_move_kept_late_is_still_optional(self):
        self.assertEqual(C.optional_note({"net": 3.5}, dict(SAFE, p_show=0.93)),
                         "You're 93% to win already, so this one is optional.")

    def test_long_term_upgrade_says_so(self):
        self.assertEqual(C.optional_note(mv(drop_pg=1.0, add_pg=1.6), dict(SAFE, p_show=0.93), FUT),
                         "You're 93% to win already, so this one is about the weeks after.")

    def test_no_note_when_close(self):
        self.assertEqual(C.optional_note({"net": 1.2}, CLOSE), "")


if __name__ == "__main__":
    unittest.main()
