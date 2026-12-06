"""Players back from injury but still in an IR spot (user, 2026-12-06: Stone and Necas sat in IR while the plan's moves
ignored the two drops it takes to bring them back). The plan counts them from day 0, picks who makes room (no weekly
move used), and plans the moves on the roster after that."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import build as B                                        # noqa: E402
import core as C                                         # noqa: E402
import longterm as LT                                    # noqa: E402
import streams as STR                                    # noqa: E402
from test_plan_list import DAYS, player                  # noqa: E402


def vals(p, *a, **k):
    return list(p["_v"])


def mk(pid, name, v, **kw):
    p = player(pid, name, **kw)
    p["_v"] = [v] * 4
    p["out"] = v
    return p


class ReturnFromIR(unittest.TestCase):
    def setUp(self):
        self.mine = [mk(100 + i, f"Solid F{i}", 2.0) for i in range(9)]
        self.kakko = mk(200, "Kaapo Kakko", 0.5)
        self.kulich = mk(201, "Jiri Kulich", 1.0)
        self.necas = mk(300, "Martin Necas", 3.0)
        self.necas["slot"] = "IR"
        self.mine += [self.kakko, self.kulich, self.necas]
        self.fas = [mk(400, "Free Agent", 2.5)]

    def plan(self, room=0, ir_free=0):
        with mock.patch.object(STR, "values", vals), mock.patch.object(STR, "add_ok", return_value=True), \
                mock.patch.object(STR, "drop_rule", return_value=(True, 1.0)), \
                mock.patch.object(C, "cost", return_value=0.0), mock.patch.object(LT, "assess", return_value=None), \
                mock.patch.object(C, "roster_room", return_value=room):
            return C.plan(self.mine, self.fas, None, 4, DAYS, {}, {}, 7, {}, reasons=False, ir_free=ir_free)

    def test_returning_player_needs_a_drop_and_the_move_takes_the_next_one(self):
        res = self.plan()
        self.assertEqual([(a["back"]["n"], a["out"]["n"], a["how"]) for a in res["activate"]],
                         [("Martin Necas", "Kaapo Kakko", "drop")])
        self.assertEqual([(m["add"]["n"], m["drop"]["n"]) for m in res["moves"]], [("Free Agent", "Jiri Kulich")])

    def test_his_games_count_in_the_week(self):
        res = self.plan()
        # lineup: Necas 3.0 + eight 2.0 forwards + Kulich (later Free Agent) fill 9 F + UTIL
        names = {e["p"]["n"] for e in res["ents"] if e["leave"] > 0}
        self.assertIn("Martin Necas", names)
        self.assertNotIn("Kaapo Kakko", names)

    def test_an_open_bench_spot_means_no_drop(self):
        res = self.plan(room=1)
        self.assertEqual([(a["back"]["n"], a["out"]) for a in res["activate"]], [("Martin Necas", None)])

    def test_an_injured_player_takes_the_freed_ir_spot_instead(self):
        hurt = mk(500, "Out Guy", 2.0, inj="OUT")
        hurt["_v"] = [0.0] * 4
        self.mine.append(hurt)
        res = self.plan()
        self.assertEqual([(a["out"]["n"], a["how"]) for a in res["activate"]], [("Out Guy", "ir")])

    def test_no_returning_player_changes_nothing(self):
        self.necas["inj"] = "OUT"                 # still hurt: stays in IR, not counted
        res = self.plan()
        self.assertEqual(res["activate"], [])
        self.assertEqual([(m["add"]["n"], m["drop"]["n"]) for m in res["moves"]], [("Free Agent", "Kaapo Kakko")])

    def test_projection_counts_him_minus_who_makes_room(self):
        with mock.patch.object(STR, "values", vals):
            a = C.matchup_projection(self.mine, [], None, 4, {}, {}, 0, 0)
            b = C.matchup_projection(self.mine, [], None, 4, {}, {}, 0, 0, room_out={200})
        self.assertGreater(a["rest_me"], 0)
        self.assertAlmostEqual(b["rest_me"], a["rest_me"], places=3)   # Kakko sat on the bench anyway


class AlertFollowsThePlan(unittest.TestCase):
    def test_alert_drop_is_the_plans_pick(self):
        sd = {"alerts": [{"k": "bad", "t": "Martin Necas is healthy but still in an IR spot. Drop Jiri Kulich (your "
                                       "lowest-projected forward) and move him into your lineup. ESPN blocks adds until he's out of IR.",
                          "back": 300, "bn": "Martin Necas", "drop": 201, "dn": "Jiri Kulich"}],
              "gameplan": {"moves": [], "activate": [{"back": {"id": 300, "n": "Martin Necas"},
                                                      "out": {"id": 200, "n": "Kaapo Kakko"}, "how": "drop"}]}}
        B.reconcile_alerts(sd)
        a = sd["alerts"][0]
        self.assertEqual((a["drop"], a["dn"]), (200, "Kaapo Kakko"))
        self.assertIn("Drop Kaapo Kakko", a["t"])
        self.assertNotIn("Kulich", a["t"])


if __name__ == "__main__":
    unittest.main()


class AlertWithRoom(unittest.TestCase):
    def test_open_spot_means_no_drop_in_the_alert(self):
        sd = {"alerts": [{"k": "bad", "t": "Martin Necas is healthy but still in an IR spot. Drop Jiri Kulich (your "
                                       "lowest-projected forward) and move him into your lineup. ESPN blocks adds until he's out of IR.",
                          "back": 300, "bn": "Martin Necas", "drop": 201, "dn": "Jiri Kulich"}],
              "gameplan": {"moves": [], "activate": [{"back": {"id": 300, "n": "Martin Necas"}, "out": None, "how": None}]}}
        B.reconcile_alerts(sd)
        a = sd["alerts"][0]
        self.assertNotIn("drop", a)
        self.assertIn("Nobody is dropped", a["t"])
        self.assertNotIn("Kulich", a["t"])
