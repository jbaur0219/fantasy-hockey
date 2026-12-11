"""Categories and roto leagues (cats.py): reading the categories, per-game rates, the week's category odds, the
weights that point the advice at the close categories, and roto. Points leagues must not change."""
import copy
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import analyze as A        # noqa: E402
import cats as CT          # noqa: E402
import dashboard as D      # noqa: E402
import league as L         # noqa: E402
import site_builder as SB  # noqa: E402
from platforms.espn import settings_from   # noqa: E402
from tests.test_league import THIS_LEAGUE  # noqa: E402

CATS = [{"statId": s, "points": 0, "isReverseItem": s == 10} for s in (13, 14, 15, 17, 38, 29, 31, 32, 1, 10, 11, 7)]


def cat_league(stype="H2H_CATEGORY"):
    lg = copy.deepcopy(THIS_LEAGUE)
    lg["settings"]["scoringSettings"] = {"scoringType": stype, "scoringItems": copy.deepcopy(CATS)}
    return lg


def espn_player(pid, pos, season="2027", gp=20, line=None, proj=None, recent=None):
    def st(sid, vals, n):
        d = {str(k): v for k, v in (vals or {}).items()}
        d["30"] = n
        return {"id": sid, "stats": d, "appliedTotal": 0}
    stats = [st(f"00{season}", line, gp)]
    if proj:
        stats.append(st(f"10{season}", proj, 82))
    if recent:
        stats.append(st(f"02{season}", recent, 6))
    return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": pos, "proTeamId": 1, "injuryStatus": "ACTIVE",
            "stats": stats}


class Settings(unittest.TestCase):
    def tearDown(self):
        L.reset()

    def test_modes(self):
        self.assertEqual(CT.mode_of("H2H_POINTS"), "points")
        self.assertEqual(CT.mode_of("H2H_CATEGORY"), "each")
        self.assertEqual(CT.mode_of("H2H_MOST_CATEGORIES"), "most")
        self.assertEqual(CT.mode_of("ROTO"), "roto")
        self.assertEqual(CT.mode_of("TOTAL_POINTS"), "total")
        self.assertEqual(CT.mode_of("head"), "each")      # Yahoo
        self.assertEqual(CT.mode_of("headone"), "most")
        self.assertEqual(CT.mode_of("headpoint"), "points")

    def test_categories_read_from_espn(self):
        s = settings_from(cat_league(), "1")
        self.assertEqual(s.mode, "each")
        self.assertEqual([c["id"] for c in s.cats][:3], ["13", "14", "15"])
        self.assertTrue(next(c for c in s.cats if c["id"] == "10")["rev"])
        self.assertFalse(next(c for c in s.cats if c["id"] == "13")["rev"])

    def test_points_league_has_no_categories_and_unchanged_page_data(self):
        s = settings_from(THIS_LEAGUE, "1")
        self.assertEqual((s.mode, s.cats), ("points", []))
        L.install(s)
        self.assertEqual(L.cats(), [])
        self.assertNotIn("cats", L.page_data())
        p = A.parse_player(espn_player(1, 1, line={13: 10, 14: 10}), "2027", slot=3)
        self.assertNotIn("cr", p)
        self.assertNotIn("cr", SB.slim(dict(p, team="BOS"), {}))


class Rates(unittest.TestCase):
    def setUp(self):
        L.install(settings_from(cat_league(), "1"))

    def tearDown(self):
        L.reset()

    def test_blend_of_season_and_projection(self):
        pl = espn_player(1, 1, gp=15, line={13: 15, 31: 30}, proj={13: 41, 31: 82})
        p = A.parse_player(pl, "2027", slot=3)
        self.assertAlmostEqual(p["cr"]["13"], (15 * 1.0 + 15 * 0.5) / 30, places=3)
        self.assertAlmostEqual(p["cr"]["31"], (15 * 2.0 + 15 * 1.0) / 30, places=3)
        self.assertNotIn("1", p["cr"])                     # a skater carries no goalie categories
        self.assertIn("cr", SB.slim(dict(p, team="BOS"), {}))
        self.assertIn("cats", L.page_data())

    def test_goalie_keeps_ratio_parts(self):
        pl = espn_player(2, 5, gp=10, line={1: 6, 3: 300, 6: 276, 4: 24, 7: 1})
        p = A.parse_player(pl, "2027", slot=5)
        self.assertAlmostEqual(p["cr"]["6"] / p["cr"]["3"], 0.92, places=3)
        self.assertAlmostEqual(p["cr"]["4"], 2.4, places=3)
        self.assertNotIn("11", p["cr"])                    # the ratio itself is rebuilt from its parts
        self.assertNotIn("13", p["cr"])


def sk(rates, grp="F"):
    return {"grp": grp, "cr": rates, "inj": "ACTIVE", "slot": ""}


SLOTS = {"F": 9, "D": 5, "UTIL": 1, "G": 2}


class Odds(unittest.TestCase):
    cats = [{"id": "13", "rev": False}, {"id": "31", "rev": False}, {"id": "11", "rev": False},
            {"id": "10", "rev": True}]

    def week(self, players, days=4):
        nm = CT.norms(players, self.cats)
        return CT.team_week(players, lambda p: list(range(days)), SLOTS, self.cats, nm, lambda p: 0.6)

    def team(self, g=0.3, hit=1.0, sv=0.91, ga=2.8):
        ps = [sk({"13": g, "31": hit}) for _ in range(9)] + [sk({"13": g / 2, "31": hit}, "D") for _ in range(5)]
        ps += [sk({"3": 28, "6": 28 * sv, "4": ga}, "G") for _ in range(2)]
        return ps

    def test_better_team_is_favored_and_lower_gaa_wins(self):
        a, b = self.week(self.team(g=0.4, ga=2.4)), self.week(self.team(g=0.25, ga=3.2))
        odds = {o["id"]: o for o in CT.category_odds(self.cats, {}, {}, a, b)}
        self.assertGreater(odds["13"]["p"], 0.8)
        self.assertGreater(odds["10"]["p"], 0.6)             # lower goals against average is better
        self.assertAlmostEqual(odds["31"]["p"], 0.5, places=2)

    def test_current_totals_count(self):
        a = b = self.week(self.team(), days=1)
        odds = {o["id"]: o for o in CT.category_odds(self.cats, {"31": 60}, {"31": 30}, a, b)}
        self.assertGreater(odds["31"]["p"], 0.99)

    def test_matchup_win_and_pivot(self):
        self.assertAlmostEqual(CT.matchup_win([0.5] * 4), 0.5, places=6)
        self.assertGreater(CT.matchup_win([0.9, 0.9, 0.5, 0.5, 0.1]), 0.65)
        # a category that can't change the result has no pull; a coin flip that decides it has the most
        self.assertAlmostEqual(CT.pivot([1.0, 1.0, 1.0, 0.5, 0.0], 3), 0.0, places=6)
        self.assertGreater(CT.pivot([1.0, 1.0, 0.0, 0.5, 0.0], 3), 0.9)

    def test_weights_chase_the_close_categories(self):
        a, b = self.week(self.team()), self.week(self.team())
        odds = CT.category_odds(self.cats, {"13": 12}, {}, a, b)      # goals already well in hand
        w = CT.weights(odds, "each")
        even = CT.weights(CT.category_odds(self.cats, {}, {}, a, b), "each")
        self.assertLess(w["13"], even["13"] / 4)                     # a goal is worth far less once goals are won
        self.assertAlmostEqual(w["31"], even["31"], places=6)
        self.assertLess(w["10"], 0)                                   # a goal against hurts
        hitter = CT.value_per_game({"13": 0.1, "31": 4.0}, "F", w, {o["id"]: o for o in odds}, self.cats)
        scorer = CT.value_per_game({"13": 0.6, "31": 0.3}, "F", w, {o["id"]: o for o in odds}, self.cats)
        self.assertGreater(hitter, scorer)
        s = CT.summary(odds, "each")
        self.assertIn("13", s["safe"])
        self.assertIn("31", s["chase"])

    def test_good_goalie_start_helps_save_pct_bad_one_hurts(self):
        a, b = self.week(self.team()), self.week(self.team())
        odds = CT.category_odds(self.cats, {}, {}, a, b)
        w, ob = CT.weights(odds, "each"), {o["id"]: o for o in odds}
        good = CT.value_per_game({"3": 30, "6": 28.2, "4": 1.8}, "G", w, ob, self.cats)
        bad = CT.value_per_game({"3": 30, "6": 26.4, "4": 3.6}, "G", w, ob, self.cats)
        self.assertGreater(good, 0)
        self.assertLess(bad, 0)

    def test_simulated_calibration(self):
        """The projected chance matches how often the side wins in a simulation of the same week."""
        random.seed(3)
        a_rate, b_rate, n_games = 0.36, 0.30, 4 * 14
        a = {"13": {"mu": a_rate * n_games, "var": a_rate * n_games * 1.2, "num": 0, "den": 0}}
        b = {"13": {"mu": b_rate * n_games, "var": b_rate * n_games * 1.2, "num": 0, "den": 0}}
        p = CT.category_odds([{"id": "13"}], {}, {}, a, b)[0]["p"]

        def pois(lam):
            k, t = 0, random.expovariate(1.0)
            while t < lam:
                k += 1
                t += random.expovariate(1.0)
            return k
        wins = 0.0
        for _ in range(4000):
            x, y = pois(a_rate * n_games), pois(b_rate * n_games)
            wins += 1.0 if x > y else 0.5 if x == y else 0.0
        self.assertAlmostEqual(p, wins / 4000, delta=0.05)


class Context(unittest.TestCase):
    """dashboard.category_matchup end to end on raw player records."""

    def tearDown(self):
        L.reset()

    def test_category_matchup_block(self):
        L.install(settings_from(cat_league("H2H_MOST_CATEGORIES"), "1"))

        def raw(pid, pos, line):
            p = A.parse_player(espn_player(pid, pos, line=line), "2027", slot=5 if pos == 5 else 3)
            p["team_id"], p["team"] = 1, "BOS"
            return p
        mine = [raw(i, 1, {13: 8, 14: 10, 31: 40, 32: 10, 29: 60}) for i in range(10)]
        mine += [raw(20 + i, 5, {1: 10, 3: 560, 6: 515, 4: 45, 7: 1}) for i in range(2)]
        opp = [raw(100 + i, 1, {13: 6, 14: 8, 31: 20, 32: 12, 29: 50}) for i in range(10)]
        opp += [raw(120 + i, 5, {1: 8, 3: 560, 6: 505, 4: 55}) for i in range(2)]
        games = {1: {str(sp): [{"date": 10 ** 13}] for sp in range(50, 57)}}
        my_side = {"cumulativeScore": {"wins": 3, "losses": 5, "scoreByStat": {"13": {"score": 4}}}}
        op_side = {"cumulativeScore": {"wins": 5, "losses": 3, "scoreByStat": {"13": {"score": 6}}}}
        out = D.category_matchup(mine, opp, my_side, op_side, list(range(52, 57)), games, 0, {}, 2, False)
        self.assertEqual((out["me_now"], out["opp_now"]), (3.0, 5.0))
        self.assertEqual(out["cats"]["mode"], "most")
        self.assertEqual(len(out["cats"]["cats"]), 12)
        g = next(r for r in out["cats"]["cats"] if r["id"] == "13")
        self.assertEqual(g["now_me"], 4.0)
        self.assertGreater(out["p_win"], 0.5)
        self.assertTrue(D.CAT_STATE["w"])


class Roto(unittest.TestCase):
    def tearDown(self):
        L.reset()

    def test_roto_context_from_espn_teams(self):
        L.install(settings_from(cat_league("ROTO"), "1"))
        D.GAME_SPS.update(range(1, 181))
        lg = {"teams": [{"id": i, "valuesByStat": {"13": 60 + 10 * i, "31": 300 - 20 * i, "11": 0.905 + i / 1000}}
                        for i in range(1, 5)]}
        r = D.roto_context(lg, 1, 60)
        self.assertEqual(len(r["cats"]), 12)
        g = next(c for c in r["cats"] if c["id"] == "13")
        h = next(c for c in r["cats"] if c["id"] == "31")
        self.assertLess(g["pts"], 1.5)                     # fewest goals
        self.assertGreater(h["pts"], 3.5)                  # most hits
        self.assertTrue(D.CAT_STATE["w"])
        self.assertIsNone(D.roto_context({"teams": [{"id": 1}]}, 1, 60))


    def test_roto_points_and_weights(self):
        cats = [{"id": "13", "rev": False}, {"id": "10", "rev": True}]
        totals = {1: {"13": 100, "10": 2.5}, 2: {"13": 90, "10": 3.0}, 3: {"13": 140, "10": 2.8}}
        rest = {1: {"13": 50, "10": 2.6}, 2: {"13": 45, "10": 3.0}, 3: {"13": 70, "10": 2.8}}
        r = CT.roto(cats, totals, 1, rest, {"13": 30.0, "10": 0.01})
        g = r["cats"][0]
        self.assertAlmostEqual(g["pts"], 2.0, delta=0.1)              # clear 2nd in goals
        self.assertAlmostEqual(r["cats"][1]["pts"], 3.0, delta=0.15)   # best GAA
        self.assertGreater(r["w"]["13"], 0)
        self.assertLess(r["w"]["10"], 0)
        self.assertEqual(r["rank"], 1 if r["points"][1] >= max(r["points"].values()) else r["rank"])


if __name__ == "__main__":
    unittest.main()
