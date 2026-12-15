"""An injured player's expected return date counts in the plan (user, 2026-12-15: Robert Thomas out until Thursday,
the plan picked Silaev for his extra Thursday game over Bobby Brink, the better player for the one game before it).
From ESPN's return date the injured player counts again, times core.RET_BACK, so a fill-in's later games only count
where they beat someone in the lineup."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze as A                                      # noqa: E402
import core as C                                         # noqa: E402
import longterm as LT                                    # noqa: E402
import streams as STR                                    # noqa: E402
from test_plan_list import DAYS, player                  # noqa: E402


def vals(p, *a, **k):
    return [0.0] * 4 if p.get("inj") in A.BAD_INJURY else list(p["_v"])


def mk(pid, name, v, **kw):
    p = player(pid, name, **kw)
    p["_v"] = list(v)
    p["out"] = max(v)
    return p


GAME = SimpleNamespace(d0="2026-12-15")                 # day 0 = Tue Dec 15; day 2 = Thu Dec 17


class ReturnDate(unittest.TestCase):
    def setUp(self):
        self.mine = [mk(100 + i, f"Solid F{i}", [2.0] * 4) for i in range(9)]
        self.thomas = mk(200, "Robert Thomas", [3.0] * 4, inj="OUT")
        self.thomas["ret"] = "2026-12-17"
        self.mine.append(self.thomas)
        self.fas = [mk(300, "Silaev", [1.6, 0.0, 1.6, 0.0]), mk(301, "Bobby Brink", [0.0, 2.4, 0.0, 0.0])]

    def plan(self, game=GAME, ir_free=0):
        with mock.patch.object(STR, "values", vals), mock.patch.object(STR, "add_ok", return_value=True), \
                mock.patch.object(STR, "drop_rule", side_effect=lambda p, *a: (p["id"] == 200, 1.0)), \
                mock.patch.object(C, "cost", return_value=0.0), mock.patch.object(LT, "assess", return_value=None):
            return C.plan(self.mine, self.fas, game, 4, DAYS, {}, {}, 1, {}, reasons=False, ir_free=ir_free)

    def test_return_day(self):
        self.assertEqual(C.return_day(self.thomas, GAME, 4), 2)
        self.assertIsNone(C.return_day(self.thomas, GAME, 2))                      # after this matchup
        self.assertIsNone(C.return_day({**self.thomas, "ret": "2026-12-14"}, GAME, 4))   # passed, still out
        self.assertIsNone(C.return_day({**self.thomas, "ret": "season"}, GAME, 4))
        self.assertIsNone(C.return_day({**self.thomas, "inj": "ACTIVE"}, GAME, 4))
        self.assertIsNone(C.return_day(self.thomas, None, 4))

    def test_return_values_ramp(self):
        with mock.patch.object(STR, "values", vals):
            v = C.return_values(self.thomas, GAME, 4, {}, {}, 2)
        self.assertEqual(v, [0.0, 0.0, 3.0 * C.RET_BACK[0], 3.0 * C.RET_BACK[1]])

    def test_without_a_date_the_extra_game_wins(self):
        res = self.plan(game=None)
        self.assertEqual([m["add"]["n"] for m in res["moves"]], ["Silaev"])

    def test_no_ir_spot_he_is_not_dropped_for_a_short_fill_in(self):
        res = self.plan()                                 # his games from Thursday are worth more than either add
        self.assertEqual(res["moves"], [])

    def test_ir_move_brings_him_back_on_his_date(self):
        res = self.plan(ir_free=1)
        mv = res["moves"][0]
        self.assertTrue(mv["ir"])
        self.assertEqual(mv["add"]["n"], "Bobby Brink")
        self.assertEqual(mv["back"], DAYS[2])
        back = [e for e in res["ents"] if e["p"]["id"] == 200 and e["join"] == 2]
        self.assertEqual(len(back), 1)


class PickupLeavesWhenHeReturns(unittest.TestCase):
    """User, 2026-12-15: "i would have to drop someone when thomas comes back". Silaev is a defenseman with an open D
    spot Thursday, so keeping both him and Thomas looked free; but the spot is Thomas's, so the pickup goes."""

    def setUp(self):
        self.mine = [mk(100 + i, f"Solid F{i}", [2.0] * 4) for i in range(9)]
        self.mine += [mk(150 + i, f"Solid D{i}", [1.5] * 4, grp="D") for i in range(4)]   # one D spot open
        self.thomas = mk(200, "Robert Thomas", [3.0] * 4, inj="OUT")
        self.thomas["ret"] = "2026-12-17"
        self.mine.append(self.thomas)
        self.fas = [mk(300, "Silaev", [1.6, 0.0, 1.6, 0.0], grp="D"), mk(301, "Bobby Brink", [0.0, 2.6, 0.0, 0.0])]

    def plan(self, game=GAME):
        with mock.patch.object(STR, "values", vals), mock.patch.object(STR, "add_ok", return_value=True), \
                mock.patch.object(STR, "drop_rule", side_effect=lambda p, *a: (p["id"] == 200, 1.0)), \
                mock.patch.object(C, "cost", return_value=0.0), mock.patch.object(LT, "assess", return_value=None):
            return C.plan(self.mine, self.fas, game, 4, DAYS, {}, {}, 1, {}, reasons=False, ir_free=1)

    def test_without_a_date_the_extra_game_wins(self):
        self.assertEqual([m["add"]["n"] for m in self.plan(game=None)["moves"]], ["Silaev"])

    def test_with_his_date_both_are_one_game_rentals_and_the_better_one_wins(self):
        mv = self.plan()["moves"][0]
        self.assertEqual((mv["add"]["n"], mv["ir"], mv["ca"]), ("Bobby Brink", True, 1))

    def test_pickup_value_after_the_return_is_only_the_chance_he_slips(self):
        self.fas = self.fas[:1]                           # Silaev alone: his Thursday game counts at 1 - RET_BACK[0]
        res = self.plan()
        add = next(e for e in res["ents"] if e["p"]["id"] == 300)
        self.assertEqual(add["v"], [1.6, 0.0, 1.6 * (1 - C.RET_BACK[0]), 0.0])


class WeakestLeavesInstead(unittest.TestCase):
    """User, 2026-12-15: "i guess i dont have to drop the player i pickup for the IR move". When the pickup beats your
    weakest player, that player goes when the injured one is back and the pickup keeps his games."""

    def setUp(self):
        self.mine = [mk(100 + i, f"Solid F{i}", [2.0] * 4) for i in range(9)]
        self.mine += [mk(150 + i, f"Solid D{i}", [1.5] * 4, grp="D") for i in range(4)]
        self.weak = mk(160, "Weak D", [1.0, 1.0, 0.3, 0.3], grp="D")   # useful until Thomas is back
        self.mine.append(self.weak)
        self.thomas = mk(200, "Robert Thomas", [3.0] * 4, inj="OUT")
        self.thomas["ret"] = "2026-12-17"
        self.mine.append(self.thomas)
        self.fas = [mk(300, "Silaev", [1.6, 0.0, 1.6, 1.6], grp="D")]

    def plan(self):
        ok = {200, 160}
        with mock.patch.object(STR, "values", vals), mock.patch.object(STR, "add_ok", return_value=True), \
                mock.patch.object(STR, "drop_rule", side_effect=lambda p, *a: (p["id"] in ok, 1.0)), \
                mock.patch.object(C, "cost", return_value=0.0), mock.patch.object(LT, "assess", return_value=None):
            return C.plan(self.mine, self.fas, GAME, 4, DAYS, {}, {}, 1, {}, reasons=False, ir_free=1)

    def test_weak_player_goes_and_the_pickup_keeps_his_games(self):
        res = self.plan()
        mv = res["moves"][0]
        self.assertEqual((mv["add"]["n"], mv["drop"]["n"], mv["back_drop"]["n"]), ("Silaev", "Robert Thomas", "Weak D"))
        add = next(e for e in res["ents"] if e["p"]["id"] == 300)
        self.assertEqual(add["v"], [1.6, 0.0, 1.6, 1.6])

    def test_a_good_roster_drops_the_pickup(self):
        self.weak["_v"] = [3.0] * 4                       # nobody weaker than the pickup: he is the one who goes
        mv = self.plan()["moves"][0]
        self.assertNotIn("back_drop", mv)


class ReadBeforeThePlan(unittest.TestCase):
    def test_return_dates_are_read_before_any_plan(self):
        src = (Path(__file__).resolve().parent.parent / "build.py").read_text(encoding="utf-8")
        at = src.index("A.attach_returns(site_data, GL.LAST_RAW)")
        for call in ("NR.plan_roster(", "STR.build(", "GP.build(", "WK.build("):
            self.assertLess(at, src.index(call), call)



if __name__ == "__main__":
    unittest.main()
