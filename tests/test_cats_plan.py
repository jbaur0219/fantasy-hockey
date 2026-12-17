"""End to end on a made-up categories league (tests/cat_fixture.py): the plan chases the close categories and leaves the
decided ones alone, reasons name the categories, roto and total-points weeks plan without an opponent."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build as B           # noqa: E402
import cats as CT           # noqa: E402
import dashboard as D       # noqa: E402
import gameplan as GP       # noqa: E402
import league as L          # noqa: E402
import planner as PL        # noqa: E402
import roles as R           # noqa: E402
import site_builder as SB   # noqa: E402
import streams as STR       # noqa: E402
from platforms.espn import settings_from   # noqa: E402
from tests import cat_fixture as F          # noqa: E402


def run(stype, me=None, op=None):
    cfg, data, league = F.league_data(stype, me, op)
    L.install(settings_from(league, "1"))
    STR.install()
    sb0 = SB.slim
    SB.slim = B.slim_full
    ok0 = list(R.STATE["ok"])
    try:
        D.GAME_SPS.clear()
        sd = SB.build_site_data(cfg, data, league, {}, F.now_ms())
        R.STATE["ok"] = ["T01"]                       # line data "live", so new moves are allowed
        PL.budget(league, 1)
        sd["pending"] = []
        gp = GP.build(cfg, data, league, {}, F.now_ms(), sd)
    finally:
        SB.slim = sb0
        R.STATE["ok"] = ok0
    return sd, gp


def kinds(gp):
    return [m["add"]["n"].split()[0] for m in gp["moves"]]


class Plan(unittest.TestCase):
    def tearDown(self):
        L.reset()
        CT.reset()

    def test_goals_won_hits_lost_streams_scorers(self):
        sd, gp = run("H2H_CATEGORY", {13: 12, 14: 20, 31: 10, 32: 15}, {13: 4, 14: 8, 31: 45, 32: 30})
        c = {r["id"]: r["c"] for r in sd["matchup"]["cats"]["cats"]}
        self.assertEqual((c["13"], c["31"]), ("safe", "lost"))
        self.assertTrue(gp["moves"])
        self.assertNotIn("Grinder", kinds(gp))       # hits and blocks are out of reach: no grinders
        self.assertIn("Biggest help:", gp["moves"][0]["why1"])
        self.assertNotIn("pts a game", " ".join(m["why1"] for m in gp["moves"]))
        self.assertGreater(gp["matchup"]["cats_after"], sd["matchup"]["cats"]["proj_w"])
        self.assertIn("cats", L.gain_text(gp["gain"]))
        self.assertIn("cats", sd["rules"] if "rules" in sd else L.page_data())

    def test_goals_lost_hits_close_streams_grinders(self):
        sd, gp = run("H2H_CATEGORY", {13: 3, 14: 5, 31: 40, 32: 25}, {13: 12, 14: 18, 31: 38, 32: 25})
        self.assertIn("Grinder", kinds(gp))
        g = next(m for m in gp["moves"] if m["add"]["n"].startswith("Grinder"))
        self.assertIn("Hits", g["why1"])

    def test_most_categories_win_chance_after(self):
        sd, gp = run("H2H_MOST_CATEGORIES", {13: 12, 14: 20, 31: 10, 32: 15}, {13: 4, 14: 8, 31: 45, 32: 30})
        self.assertEqual(sd["matchup"]["cats"]["mode"], "most")
        self.assertGreater(gp["matchup"]["p_win_after"], sd["matchup"]["p_win"])
        self.assertIn("% to win", L.gain_text(gp["gain"]))

    def test_roto_plans_a_week_without_an_opponent(self):
        sd, gp = run("ROTO")
        self.assertTrue(sd["matchup"]["solo"])
        self.assertTrue(sd["roto"]["cats"])
        self.assertTrue(gp["moves"])
        self.assertTrue(gp["matchup"]["solo"])
        self.assertIn("climb the standings", gp["moves"][0]["why1"])

    def test_total_points_uses_the_points_model_without_an_opponent(self):
        sd, gp = run("TOTAL_POINTS")
        self.assertTrue(sd["matchup"]["solo"])
        self.assertEqual(L.cats(), [])
        self.assertFalse(CT.STATE["ready"])
        self.assertTrue(gp["moves"])
        self.assertNotIn("Biggest help", gp["moves"][0]["why1"])

    def test_a_points_build_after_a_categories_build_is_untouched(self):
        run("H2H_CATEGORY")
        from tests.test_league import THIS_LEAGUE
        L.install(settings_from(THIS_LEAGUE, "1"))
        cfg, data, league = F.league_data("H2H_POINTS")
        league["settings"]["scoringSettings"] = THIS_LEAGUE["settings"]["scoringSettings"]
        L.install(settings_from(league, "1"))
        ctx = D.build_context(cfg, data, league, {}, F.now_ms())
        self.assertFalse(CT.STATE["ready"])
        self.assertNotIn("cats", ctx["matchup"])
        self.assertTrue(all("cw" not in p and "cr" not in p for p in ctx["mine"]))
        self.assertEqual(L.win_points(), 4.0)


if __name__ == "__main__":
    unittest.main()


class LeagueMatchups(unittest.TestCase):
    """League > Matchups and the matchup sheet speak categories (2026-12-17): every game carries categories won so far,
    the projected category score, the win chance and each category's numbers, and your game agrees with Today's card."""
    def tearDown(self):
        L.reset()
        CT.reset()

    def test_every_game_in_categories(self):
        import analyze as A
        import scoreboard as SBD
        me, op = {13: 12, 14: 20, 31: 10, 32: 15}, {13: 4, 14: 8, 31: 45, 32: 30}
        cfg, data, league = F.league_data("H2H_CATEGORY", me, op)
        league["schedule"][0]["home"]["cumulativeScore"].update(wins=2, losses=2, ties=0)
        league["schedule"][0]["away"]["cumulativeScore"].update(wins=2, losses=2, ties=0)
        L.install(settings_from(league, "1"))
        STR.install()
        D.GAME_SPS.clear()
        sd = SB.build_site_data(cfg, data, league, {}, F.now_ms())
        get0 = A.espn_get

        def offline(*a, **k):
            raise RuntimeError("offline")
        A.espn_get = offline
        try:
            sb = SBD.build(cfg, data, league, {}, F.now_ms())
        finally:
            A.espn_get = get0
        self.assertEqual(sb["cat"], "each")
        g = sb["games"][0]
        self.assertEqual((g["a"], g["as"], g["bs"]), (1, 2.0, 2.0))
        self.assertEqual(len(g["c"]), len(F.CATS))
        self.assertAlmostEqual(g["pa"], sd["matchup"]["p_win"], delta=0.03)
        self.assertAlmostEqual(g["ap"] + g["bp"], len(F.CATS), delta=0.11)
        goals = next(r for r in g["c"] if r[0] == "13")
        self.assertEqual(goals[1:3], [12.0, 4.0])
        self.assertTrue(all(x is None for x in g["ad"]))
        for o in sb["games"][1:]:
            self.assertEqual(len(o["c"]), len(F.CATS))
