"""Account shape for going public (2026-12-10): an account holds a list of teams by league, and "operator" (runs the
app) is separate from any league. Old accounts and old team folders are moved over on boot without losing anything."""
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import auth as A  # noqa: E402

HOME = {"platform": "espn", "league": "557638258", "season": "2027", "team": "1"}


class AccountShape(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_old_accounts_move_to_the_new_shape(self):
        au = A.Auth(self.tmp, home=HOME)
        old_pw = A.hash_password("owner password")
        (self.tmp / "users.json").write_text(json.dumps({
            "jake": {"role": "owner", "pw": old_pw, "league": {}, "created": 1},
            "sam": {"role": "member", "pw": old_pw, "league": {"team_id": "5"}, "created": 2, "seen": 9},
            "pat": {"role": "member", "pw": old_pw, "league": {}, "created": 3}}))
        self.assertEqual(au.teams(), {5: 9})                 # read right before the move...
        self.assertEqual(au.migrate(), 3)
        us = json.loads((self.tmp / "users.json").read_text())
        self.assertEqual(us["jake"]["operator"], True)
        self.assertEqual(us["jake"]["teams"], [dict(HOME)])
        self.assertEqual(us["sam"], {"operator": False, "pw": old_pw, "created": 2, "seen": 9,
                                     "teams": [{"platform": "espn", "league": "557638258", "season": "2027",
                                                "team": "5"}]})
        self.assertEqual(us["pat"]["teams"], [])
        self.assertEqual(au.migrate(), 0)                    # ...and after; a second boot changes nothing
        self.assertEqual(au.teams(), {5: 9})
        tok, _ = au.login("sam", "owner password")
        me = au.session(tok)
        self.assertEqual((me["operator"], me["role"], me["team"]), (False, "member", 5))
        tok, _ = au.login("jake", "owner password")
        me = au.session(tok)
        self.assertEqual((me["operator"], me["role"], me["team"]), (True, "owner", None))
        self.assertTrue(au.has_owner())
        self.assertEqual([m["name"] for m in au.members()], ["pat", "sam"])

    def test_new_accounts_are_made_in_the_new_shape(self):
        au = A.Auth(self.tmp, home=HOME)
        au.ensure_owner("jake", "owner password")
        code = au.invite("jake", 8)
        self.assertTrue(au.signup(code, "sam", "a password")[0])
        us = au.users()
        self.assertEqual({k: (u["operator"], u["teams"]) for k, u in us.items()},
                         {"jake": (True, [dict(HOME)]), "sam": (False, [dict(HOME, team="8")])})
        self.assertNotIn("role", us["sam"])
        self.assertFalse(au.remove("jake"))                   # the operator can't be removed

    def test_a_team_in_another_league_is_not_a_team_in_this_one(self):
        u = {"operator": False, "teams": [{"platform": "espn", "league": "999", "season": "2027", "team": "5"}]}
        self.assertIsNone(A.team_of(u, "557638258"))
        self.assertEqual(A.team_of(u, "999"), 5)


class TeamFolders(unittest.TestCase):
    def test_old_team_folders_are_renamed_and_stay_live(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            os.environ["DATA_DIR"] = str(tmp)
            import server
            S = importlib.reload(server)
            site = tmp / "teams" / "5" / "sites" / "123"
            site.mkdir(parents=True)
            (site / "index.html").write_text("team 5")
            (tmp / "teams" / "5" / "live").symlink_to(site)
            self.assertEqual(S.migrate_team_dirs(), 1)
            self.assertFalse((tmp / "teams" / "5").exists())
            self.assertEqual((S.live_dir(5) / "index.html").read_text(), "team 5")
            self.assertEqual(S.tdir(5), tmp / "teams" / "557638258-5")
            self.assertEqual(S.friend_live_teams(), [5])
            self.assertEqual(S.migrate_team_dirs(), 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
