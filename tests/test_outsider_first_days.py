"""A tester from another league, first 48 hours (2026-12-19, first outside tester): forgot password, Send feedback,
no grayed-out Autopilot, a Live Activity that follows the account's own team (never the owner's), and a first build
that fails says so instead of spinning forever."""
import http.client
import importlib
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import auth as A  # noqa: E402
import liveact as L  # noqa: E402

HOME = {"platform": "espn", "league": "557638258", "season": "2027", "team": "1"}
OTHER = {"platform": "espn", "league": "999", "season": "2027", "team": "4", "name": "Dangle Dynasty",
         "league_name": "Northside Beer League"}


class ResetCodes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.now = [1_800_000_000.0]
        self.au = A.Auth(self.tmp, now=lambda: self.now[0], home=HOME)
        self.au.ensure_owner("jake", "owner password")
        self.au.add_user("pat@example.com", "old password", open_=True, first="Pat")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ask_is_recorded_only_for_real_accounts(self):
        self.assertEqual(self.au.reset_ask("Pat@Example.com", "1.1.1.1"), "pat@example.com")
        self.assertTrue(self.au.members()[0]["reset_ask"])
        self.assertIsNone(self.au.reset_ask("nobody@example.com", "2.2.2.2"))
        self.assertIsNone(self.au.reset_ask("jake", "3.3.3.3"))               # never the owner's account

    def test_link_sets_a_new_password_once_and_signs_out_old_devices(self):
        old, _ = self.au.login("pat@example.com", "old password")
        code = self.au.reset_code("pat@example.com")
        self.assertEqual(self.au.reset_valid(code), "Pat")
        tok, err = self.au.reset_use(code, "new password!", "1.1.1.1")
        self.assertIsNone(err)
        self.assertEqual(self.au.session(tok)["name"], "pat@example.com")
        self.assertIsNone(self.au.session(old))                              # the old sessions are gone
        self.assertEqual(self.au.login("pat@example.com", "old password")[1], "bad")
        self.assertTrue(self.au.login("pat@example.com", "new password!")[0])
        self.assertIsNone(self.au.reset_use(code, "another one", "1.1.1.1")[0])   # one time only

    def test_link_expires_and_short_passwords_are_refused(self):
        code = self.au.reset_code("pat@example.com")
        self.assertIn("8", self.au.reset_use(code, "short", "1.1.1.1")[1])
        self.now[0] += A.RESET_HOURS * 3600 + 1
        self.assertIsNone(self.au.reset_valid(code))
        self.assertIn("expired", self.au.reset_use(code, "long enough", "1.1.1.1")[1])
        self.assertIsNone(self.au.reset_code("jake"))                         # the owner resets in Railway


def live_data(cats=False):
    D = {"matchup": {"opp_id": 2, "cats": cats}, "teams": [{"id": 1, "me": True, "players": []}], "sb": {}}
    return D


class LiveFollowsTheAccount(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.loaded = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def live(self, team_for, D=None):
        def load(team):
            self.loaded.append(team)
            return D
        return L.Live(self.tmp, load, lambda *a: {"ok": True}, lambda u: {}, log=lambda m: None, team_for=team_for)

    def test_no_team_yet_never_loads_the_owners_matchup(self):
        lv = self.live(lambda user, saved: L.NO_TEAM, live_data())
        lv.save_token("pat", None, "start", "ab" * 32, "production")
        lv.tick()
        self.assertEqual(self.loaded, [])
        self.assertEqual(lv.status("pat")["state"], "none")

    def test_follows_the_team_the_account_looks_at_now(self):
        lv = self.live(lambda user, saved: "999-4", live_data())
        lv.save_token("pat", None, "start", "ab" * 32, "production")        # saved before the team was added
        lv.tick()
        self.assertEqual(self.loaded, ["999-4"])

    def test_categories_league_says_so(self):
        lv = self.live(lambda user, saved: "999-4", live_data(cats=True))
        lv.save_token("pat", "999-4", "start", "ab" * 32, "production")
        self.assertEqual(lv.status("pat")["state"], "cats")


class OutsiderServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(cls.tmp)
        import server
        cls.S = importlib.reload(server)
        cls.S.SEND_ALERTS = False
        cls.alerts = []
        cls.S.alert = lambda title, body, tag="fh-health", team=None: cls.alerts.append((title, body, team))
        cls.S.request_refresh = lambda reason, keep, force, team=None: {"ok": True, "reason": reason}
        site = cls.tmp / "sites" / "1"
        site.mkdir(parents=True)
        (site / "index.html").write_text("<!doctype html>owner app")
        (site / "data.json").write_text('{"team": "secret roster"}')
        (cls.tmp / "live").symlink_to(site)
        cls.S.AU = A.Auth(cls.tmp, home=cls.S.HOME)
        cls.S.AU.ensure_owner("jake", "owner password")
        cls.S.AU.add_user("pat@example.com", "a password", open_=True, first="Pat")
        cls.S.AU.add_teams("pat@example.com", [OTHER])
        cls.S.AU.add_user("new@example.com", "a password", open_=True, first="Nia")
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), cls.S.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.S.AUTH_ON = True
        self.S.AU.fails = {}
        self.alerts.clear()

    def req(self, method, path, body=None, cookie=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=5)
        h = {"Content-Type": "application/json"} if body is not None else {}
        if cookie:
            h["Cookie"] = cookie
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def login(self, name, pw="a password"):
        r, _ = self.req("POST", "/api/login", {"name": name, "password": pw})
        return r.getheader("Set-Cookie").split(";")[0]

    def test_autopilot_is_left_out_for_another_league(self):
        j = json.loads(self.req("GET", "/api/autopilot", cookie=self.login("pat@example.com"))[1])
        self.assertTrue(j["soon"])
        self.assertFalse(j["can"])
        j = json.loads(self.req("GET", "/api/autopilot", cookie=self.login("jake", "owner password"))[1])
        self.assertFalse(j["soon"])

    def test_feedback_reaches_the_owner(self):
        ck = self.login("pat@example.com")
        r, b = self.req("POST", "/api/feedback", {"text": "  The brief   is great  "}, cookie=ck)
        self.assertEqual(r.status, 200, b)
        self.assertEqual(self.alerts[-1][:2], ("Feedback from Pat", "The brief is great"))
        self.assertEqual(self.req("POST", "/api/feedback", {"text": " "}, cookie=ck)[0].status, 400)
        self.assertEqual(self.req("POST", "/api/feedback", {"text": "hi there"})[0].status, 401)
        # an account still on Add your team can send it too
        self.assertEqual(self.req("POST", "/api/feedback", {"text": "stuck"}, cookie=self.login("new@example.com"))[0].status, 200)
        owner = self.login("jake", "owner password")
        fb = json.loads(self.req("GET", "/api/users", cookie=owner)[1])["feedback"]
        self.assertEqual([x["text"] for x in fb][:2], ["stuck", "The brief is great"])
        self.assertEqual(fb[1]["team"], "Dangle Dynasty")
        self.assertEqual(self.req("GET", "/api/users", cookie=ck)[0].status, 403)

    def test_forgot_password_round_trip(self):
        r, b = self.req("POST", "/api/reset/ask", {"email": "Pat@example.com"})
        self.assertEqual((r.status, json.loads(b)), (200, {"ok": True}))
        self.assertIn("Pat forgot their password", self.alerts[-1][1])
        r, b = self.req("POST", "/api/reset/ask", {"email": "nobody@example.com"})
        self.assertEqual((r.status, json.loads(b)), (200, {"ok": True}))      # same answer, no ping
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.req("POST", "/api/reset/make", {"name": "pat@example.com"},
                                  cookie=self.login("pat@example.com"))[0].status, 403)
        r, b = self.req("POST", "/api/reset/make", {"name": "pat@example.com"}, cookie=self.login("jake", "owner password"))
        link = json.loads(b)["link"]
        self.assertIn("/login?reset=", link)
        code = link.split("reset=")[1]
        r, b = self.req("POST", "/api/reset", {"code": code, "password": "brand new pw"})
        self.assertEqual(r.status, 200, b)
        self.assertTrue(self.login("pat@example.com", "brand new pw"))
        self.S.AU.reset_use(self.S.AU.reset_code("pat@example.com"), "a password")       # put it back

    def test_live_token_is_kept_before_a_team_and_shows_nothing(self):
        ck = self.login("new@example.com")
        r, b = self.req("POST", "/api/live/token", {"kind": "start", "token": "cd" * 32, "env": "production"}, cookie=ck)
        self.assertEqual(r.status, 200, b)
        self.assertIs(self.S.live_team("new@example.com", None), L.NO_TEAM)
        self.assertEqual(self.S.live_team("pat@example.com", None), "999-4")
        self.assertIs(self.S.live_team("gone@example.com", None), L.NO_TEAM)

    def test_a_failed_first_build_says_so_instead_of_spinning(self):
        team = "999-4"
        self.S.ST["team_why"].pop(team, None)
        self.S.first_build_failed(team, "build exit 1")
        self.S.first_build_failed(team, "build exit 1")                       # one heads-up a day
        self.assertEqual(len(self.alerts), 1)
        self.assertIn("Pat", self.alerts[0][1])
        ck = self.login("pat@example.com")
        r, b = self.req("GET", "/", cookie=ck)
        self.assertEqual(r.status, 200)
        self.assertIn(b"Try Again", b)
        r, b = self.req("GET", "/data.json", cookie=ck)                      # the iPhone app's loader
        self.assertEqual(r.status, 409)
        self.assertTrue(json.loads(b)["retry"])
        r, b = self.req("GET", "/data.json?again=1", cookie=ck)               # Try again: back to the wait
        self.assertEqual(r.status, 503)
        self.assertNotIn(team, self.S.ST["team_why"])


if __name__ == "__main__":
    unittest.main()
