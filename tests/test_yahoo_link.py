"""Add a team > Yahoo (2026-12-10): sign in with Yahoo, list this season's Yahoo hockey teams, only head-to-head points
leagues can be added. Yahoo's JSON shapes below follow its Fantasy API docs."""
import importlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yahoo_link as Y  # noqa: E402

USERS = {"fantasy_content": {"users": {"0": {"user": [{"guid": "G"}, {"games": {
    "0": {"game": [{"game_key": "453", "code": "nhl", "season": "2025"}, {"teams": {
        "0": {"team": [[{"team_key": "453.l.1.t.2"}, {"team_id": "2"}, {"name": "Old Team"}]]}, "count": 1}}]},
    "1": {"game": [{"game_key": "465", "code": "nhl", "season": "2026"}, {"teams": {
        "0": {"team": [[{"team_key": "465.l.777.t.3"}, {"team_id": "3"}, {"name": "Puck Yeah"}]]},
        "1": {"team": [[{"team_key": "465.l.888.t.9"}, {"team_id": "9"}, {"name": "Cat Team"}]]}, "count": 2}}]},
    "count": 2}}]}, "count": 1}}}


def settings(name, st):
    return {"fantasy_content": {"league": [{"league_key": "x", "name": name, "season": "2026"},
                                           {"settings": [{"scoring_type": st}]}]}}


class Parsing(unittest.TestCase):
    def test_teams_and_leagues(self):
        self.assertEqual(Y.teams_from(USERS), [("453.l.1.t.2", "Old Team", "2025"), ("465.l.777.t.3", "Puck Yeah", "2026"),
                                               ("465.l.888.t.9", "Cat Team", "2026")])
        self.assertEqual(Y.league_info(settings("College Buddies", "headpoint"))["scoring_type"], "headpoint")

    def test_only_points_leagues_this_season(self):
        answers = {"users;use_login=1/games;game_codes=nhl/teams": USERS,
                   "league/465.l.777/settings": settings("College Buddies", "headpoint"),
                   "league/465.l.888/settings": settings("Work Cats", "head")}
        with mock.patch.object(Y, "get", lambda name, path: answers[path]):
            ts = Y.my_teams("sam")
        self.assertEqual([(t["name"], t["league"], t["team"], t["supported"]) for t in ts],
                         [("Puck Yeah", "465.l.777", "3", True), ("Cat Team", "465.l.888", "9", False)])
        self.assertIn("Categories league", ts[1]["why"])


class Routes(unittest.TestCase):
    def test_coming_soon_and_sign_in_redirect(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            os.environ["DATA_DIR"] = str(tmp)
            os.environ.pop("YAHOO_CLIENT_ID", None)
            import server
            S = importlib.reload(server)
            self.assertIsNone(S.connect_options()["yahoo"])
            with mock.patch.dict(os.environ, {"YAHOO_CLIENT_ID": "id", "YAHOO_CLIENT_SECRET": "s"}):
                self.assertEqual(S.connect_options()["yahoo"], "/connect/yahoo")
                url = Y.start_url("sam", "https://h/connect/yahoo/callback")
                self.assertIn("client_id=id", url)
                st = url.split("state=")[1]
                with self.assertRaises(ValueError):
                    Y.finish("someone-else", st, "code", "https://h/connect/yahoo/callback")
            page = S.yahoo_pick_page([{"platform": "yahoo", "league": "465.l.888", "team": "9", "name": "Cat Team",
                                       "league_name": "Work Cats", "supported": False, "why": "Categories league"}])
            self.assertNotIn(b"<button class='row'", page)   # no team to pick (the Back bar is a button)
            self.assertIn(b"Categories league", page)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)



class BuildEnv(unittest.TestCase):
    def test_build_gets_a_token_and_the_stats_league(self):
        with mock.patch.object(Y, "linked", lambda n: True), mock.patch.object(Y, "access_token", lambda n: "tok"), \
                mock.patch.dict(os.environ, {"LEAGUE_ID": "557638258"}):
            env, why = Y.build_env_for("sam")
        self.assertEqual(env, {"YAHOO_TOKEN": "tok", "ESPN_POOL_LEAGUE": "557638258"})
        with mock.patch.object(Y, "linked", lambda n: False):
            self.assertEqual(Y.build_env_for("sam")[0], None)

if __name__ == "__main__":
    unittest.main()
