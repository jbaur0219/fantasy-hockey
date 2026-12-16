"""Several teams on one account (user, 2026-12-10: "being able to link multiple teams as many people have more than 1
team"): Settings > Your teams switches the whole app; a team in another league is built with its own person's login and
served from its own folder."""
import importlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import auth as A  # noqa: E402

HOME = {"platform": "espn", "league": "557638258", "season": "2027", "team": "1"}
OTHER = {"platform": "espn", "league": "999", "season": "2027", "team": "4", "name": "Beer League"}
YAHOO = {"platform": "yahoo", "league": "465.l.12345", "season": "2027", "team": "3", "name": "Puck Yeah"}


class Switching(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.au = A.Auth(self.tmp, home=HOME)
        self.au.ensure_owner("jake", "owner password")
        self.au.signup(self.au.invite("jake", 8), "sam", "a password")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def me(self, name, pw):
        return self.au.session(self.au.login(name, pw)[0])

    def test_add_switch_and_remove(self):
        self.assertEqual(self.au.add_teams("sam", [OTHER, dict(OTHER), {"team": "x", "league": "1"}]), 1)
        me = self.me("sam", "a password")
        self.assertEqual(me["active_key"], "espn:999:4")          # a newly added team is the one you see
        self.assertEqual(me["team"], 8)                           # ...and the league team is still yours
        self.assertEqual(self.au.refs_in_use()["espn:999:4"][2], "sam")
        self.assertTrue(self.au.set_active("sam", "espn:557638258:8"))
        self.assertEqual(self.me("sam", "a password")["active_key"], "espn:557638258:8")
        self.assertEqual(self.au.refs_in_use(), {})              # nobody is looking at the other league now
        self.assertFalse(self.au.set_active("sam", "espn:557638258:2"))   # not one of sam's teams
        self.assertTrue(self.au.remove_team("sam", "espn:999:4"))
        self.assertFalse(self.au.remove_team("sam", "espn:557638258:8"))  # keeps at least one team

    def test_operator_keeps_own_team(self):
        self.au.add_teams("jake", [YAHOO])
        self.assertFalse(self.au.remove_team("jake", "espn:557638258:1"))
        self.assertTrue(self.au.remove_team("jake", "yahoo:465.l.12345:3"))

    def test_server_serves_the_picked_team(self):
        os.environ["DATA_DIR"] = str(self.tmp)
        import server
        S = importlib.reload(server)
        S.AU = self.au
        self.au.add_teams("sam", [YAHOO])
        me = self.me("sam", "a password")
        key = S.Handler.team(me) if hasattr(S, "Handler") else None
        handler = [v for v in vars(S).values() if isinstance(v, type) and hasattr(v, "team") and hasattr(v, "do_GET")][0]
        key = handler.team(me)
        self.assertEqual(key, "yahoo-465.l.12345-3")
        self.assertEqual(S.tdir(key), self.tmp / "teams" / "yahoo-465.l.12345-3")
        self.au.set_active("sam", "espn:557638258:8")
        self.assertEqual(handler.team(self.me("sam", "a password")), 8)
        self.assertIsNone(handler.team(self.me("jake", "owner password")))
        names = [t["name"] for t in S.my_teams(self.me("sam", "a password"))]
        self.assertEqual(names, ["Team 8", "Puck Yeah"])
        # a team in another league with no login saved is not built, and the page says why
        S.ST["team_want"].add(key)
        self.au.set_active("sam", "yahoo:465.l.12345:3")
        S.build_team(key, False, "morning")
        self.assertIn(key, S.ST["team_why"])
        self.assertIn(b"can't read this team", S.cant_read_page(S.ST["team_why"][key], S.my_teams(me)))


if __name__ == "__main__":
    unittest.main()
