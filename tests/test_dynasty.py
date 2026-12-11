"""Keeper and dynasty leagues (dynasty.py): detection, long-term value, stream protection, and that redraft is untouched."""
import os
import unittest

import dynasty as DY
import enrich as E
import longterm as LT
import streams as STR
from platforms import yahoo as Y


def P(i, out, age=None, dpk=None, grp="F", **kw):
    d = {"id": i, "n": f"Player {i}", "grp": grp, "tm": "TOR", "out": out, "sp": 0.6 if grp == "G" else None,
         "inj": None, "slot": "C", "own": 50.0, "gp": 20}
    if age is not None:
        d["age"] = age
    if dpk is not None:
        d["dpk"] = dpk
    d.update(kw)
    return d


def league(kc=None, future=None):
    ds = {}
    if kc is not None:
        ds["keeperCount"] = kc
    if future is not None:
        ds["keeperCountFuture"] = future
    return {"settings": {"draftSettings": ds}} if ds else {"settings": {}}


class Detect(unittest.TestCase):
    def setUp(self):
        os.environ.pop("FH_LEAGUE_KIND", None)
        DY.reset()

    tearDown = setUp

    def test_redraft_when_no_keepers(self):
        self.assertEqual(DY.detect(league(), 21), ("redraft", 0))
        self.assertEqual(DY.detect(league(0), 21), ("redraft", 0))
        self.assertEqual(DY.detect({}, 21), ("redraft", 0))

    def test_keeper_and_dynasty_by_share_of_roster(self):
        self.assertEqual(DY.detect(league(3), 21), ("keeper", 3))
        self.assertEqual(DY.detect(league(0, 4), 21), ("keeper", 4))
        self.assertEqual(DY.detect(league(21), 21), ("dynasty", 21))
        self.assertEqual(DY.detect(league(11), 21), ("dynasty", 11))

    def test_user_choice_wins(self):
        self.assertEqual(DY.install(league(), 21, override="dynasty"), "dynasty")
        self.assertEqual(DY.MODE["read"], "redraft")
        self.assertEqual(DY.install(league(3), 21, override="redraft"), "redraft")
        self.assertFalse(DY.active())
        self.assertEqual(DY.install(league(3), 21, override="auto"), "keeper")
        os.environ["FH_LEAGUE_KIND"] = "keeper"
        DY.install(league(), 20)
        self.assertEqual((DY.MODE["kind"], DY.MODE["keepers"]), ("keeper", 5))

    def test_yahoo_keeper_flag(self):
        self.assertTrue(Y.is_keeper(1))
        self.assertTrue(Y.is_keeper({"status": "1", "cost": "5"}))
        self.assertTrue(Y.is_keeper({"kept": True}))
        self.assertFalse(Y.is_keeper({"status": False, "kept": False}))
        self.assertFalse(Y.is_keeper(None))

    def test_age_from_birth_date(self):
        import datetime as dt
        self.assertEqual(E.age_from("2000-06-15", dt.date(2026, 12, 15)), 26.5)
        self.assertIsNone(E.age_from("not a date"))


class Value(unittest.TestCase):
    def setUp(self):
        DY.reset()
        DY.install(league(21), 21)

    def tearDown(self):
        DY.reset()

    def test_young_rise_old_fade_goalies_later(self):
        young, old = P(1, 2.0, age=21), P(2, 2.0, age=33)
        self.assertGreater(DY.dv(young), 2.0)
        self.assertLess(DY.dv(old), 2.0)
        self.assertAlmostEqual(DY.dv(P(3, 2.0)), 2.0)            # age unknown: steady
        self.assertGreater(DY.growth(30, "G"), DY.growth(30, "F"))

    def test_prospect_pedigree_and_floor(self):
        self.assertGreater(DY.dv(P(1, 1.0, age=20, dpk=5)), DY.dv(P(2, 1.0, age=20, dpk=150)))
        self.assertGreaterEqual(DY.base_pg(P(3, 0.5, age=20, dpk=8)), DY.PROSPECT_FLOOR * 1.45)

    def test_redraft_has_no_long_term(self):
        DY.reset()
        self.assertIsNone(DY.dv(P(1, 2.0, age=21)))
        self.assertIsNone(DY.why(P(1, 2.0, age=21)))
        self.assertEqual(DY.future_cost(P(1, 2.0, age=21), P(2, 1.0), 0.5), 0.0)


class Advice(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("FH_LEAGUE_KIND", None)
        DY.reset()

    def roster(self):
        return [P(1, 2.6, age=24), P(2, 1.9, age=21, dpk=3), P(3, 1.6, age=34), P(4, 1.5, age=27),
                P(5, 1.2, age=20, dpk=12), P(6, 1.3, age=31)]

    def test_dynasty_protects_long_term_players(self):
        DY.install(league(21), 21)
        mine = self.roster()
        DY.mark(mine)
        self.assertIn(2, DY.MODE["keep_ids"])                   # young top-3 pick
        self.assertIn(5, DY.MODE["keep_ids"])                   # first-round prospect, low scoring now
        self.assertNotIn(3, DY.MODE["keep_ids"])                # 34, near a free agent
        self.assertEqual(STR.drop_rule(mine[1], 3, 4), (False, 0.0))
        self.assertEqual(STR.drop_rule(mine[4], 3, 4), (False, 0.0))

    def test_keeper_protects_only_the_keepers(self):
        DY.install(league(2), 21)
        mine = self.roster()
        DY.mark(mine)
        self.assertEqual(DY.MODE["keep_ids"], {1, 2})
        self.assertEqual(len(DY.MODE["bubble_ids"]), DY.BUBBLE)

    def test_dropping_a_rising_player_costs_his_next_seasons(self):
        fut = {"TOR": 10, "BOS": 10}
        y, x = P(10, 1.7, age=21), P(11, 1.7, age=33, tm="BOS")
        DY.reset()
        red = LT.cost(y, x, fut)
        DY.install(league(21), 21)
        DY.mark([y])
        self.assertGreater(LT.cost(y, x, fut), red)
        a = LT.assess(y, x, fut)
        self.assertTrue(any("dynasty league" in s for s in a["lines"]))

    def test_redraft_advice_unchanged(self):
        """Jack's league: no keepers read, nothing set. Costs and drop rules match the module being off."""
        DY.install(league(0), 21)
        mine = self.roster()
        DY.mark(mine)
        self.assertFalse(DY.MODE["keep_ids"])
        fut = {"TOR": 10}
        for y in mine:
            x = P(99, 1.4)
            gy = LT.true_pg(y) * 10 - max(LT.true_pg(x), 1.45) * 10
            want = round(max(0.0, gy) * (LT.FIX_SHARE + (1 - LT.FIX_SHARE) * LT.gone_chance(y)) * LT.back_share(y), 3)
            self.assertEqual(LT.cost(y, x, fut), want)
            self.assertFalse(any("league:" in s for s in LT.assess(y, x, fut)["lines"]))

    def test_trade_weight(self):
        DY.install(league(21), 21)
        self.assertEqual(DY.trade_weight(21)["kind"], "dynasty")
        w_d = DY.trade_weight(21)["w"]
        DY.install(league(3), 21)
        self.assertLess(DY.trade_weight(21)["w"], w_d)


if __name__ == "__main__":
    unittest.main()
