"""Open sign-up (2026-12-10): someone outside the operator's league makes an account without an invite, connects their
own ESPN or Yahoo league and sees only that. Off until the operator turns it on in Settings, capped, AUTH=1 only."""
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
import espn_link as ELM  # noqa: E402

HOME = {"platform": "espn", "league": "557638258", "season": "2027", "team": "1"}
OTHER = {"platform": "espn", "league": "999", "season": "2027", "team": "4", "name": "Beer League"}


class OpenAccounts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.au = A.Auth(self.tmp, home=HOME)
        self.au.ensure_owner("jake", "owner password")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_open_account_has_no_team_and_never_the_owners(self):
        tok, err = self.au.signup_open("stranger", "a password", "1.1.1.1", cap=5)
        self.assertIsNone(err)
        me = self.au.session(tok)
        self.assertTrue(me["open"] and me["no_team"])
        self.assertEqual((me["team"], me["teams"], me["active"]), (None, [], None))
        self.assertEqual(self.au.teams(), {})                      # no friend build for the owner's league
        self.au.add_teams("stranger", [OTHER])
        me = self.au.session(tok)
        self.assertFalse(me["no_team"])
        self.assertEqual(me["active_key"], "espn:999:4")
        self.assertIn("espn:999:4", self.au.refs_in_use())
        self.assertEqual(self.au.members()[0]["teams"], ["Beer League"])

    def test_cap_and_per_address_limit(self):
        self.assertTrue(self.au.signup_open("one-a", "a password", "1.1.1.1", cap=2)[0])
        self.assertTrue(self.au.signup_open("two-b", "a password", "2.2.2.2", cap=2)[0])
        self.assertEqual(self.au.signup_open("three", "a password", "3.3.3.3", cap=2)[1], "We’re full for now. Try again soon.")
        for i in range(A.OPEN_PER_IP - 1):
            self.assertTrue(self.au.signup_open(f"ip-{i}x", "a password", "1.1.1.1", cap=99)[0])
        self.assertIn("Too many", self.au.signup_open("ip-last", "a password", "1.1.1.1", cap=99)[1])

    def test_email_accounts_with_a_first_name(self):
        # user, 2026-12-18: sign up with an email and a first name, not a username
        tok, err = self.au.signup_open("Mike.Smith@Example.com ", "a password", "1.1.1.1", cap=5, first=" mike ")
        self.assertIsNone(err)
        self.assertEqual(self.au.session(tok)["first"], "Mike")
        self.assertTrue(self.au.login("mike.smith@example.com", "a password", "1.1.1.1")[0])
        self.assertIn("already has an account", self.au.signup_open("mike.smith@example.com", "a password", "2.2.2.2",
                                                                    cap=5, first="Mike")[1])
        self.assertIn("first name", self.au.signup_open("no.name@example.com", "a password", "3.3.3.3", cap=5)[1])
        self.assertIn("email", self.au.signup_open("bad@email", "a password", "4.4.4.4", cap=5, first="Al")[1])
        self.assertEqual([m["first"] for m in self.au.members()], ["Mike"])

    def test_bad_name_does_not_use_a_spot(self):
        self.assertIn("Names", self.au.signup_open("!", "a password", "1.1.1.1", cap=5)[1])
        self.assertEqual(self.au.open_count(), 0)

    def test_scoring_support(self):
        self.assertTrue(ELM.supported({"scoring": "H2H_POINTS"}))
        self.assertTrue(ELM.supported({"scoring": ""}))
        self.assertTrue(ELM.supported({"scoring": "H2H_CATEGORY"}))          # categories open since 2026-12-17
        self.assertTrue(ELM.supported({"scoring": "H2H_MOST_CATEGORIES"}))
        for sc, why in (("ROTO", "roto league"), ("TOTAL_POINTS", "total-points league")):
            self.assertEqual(ELM.unsupported_why(sc), why)


class OpenSignupServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(cls.tmp)
        import server
        cls.S = importlib.reload(server)
        cls.S.SEND_ALERTS = False
        cls.S.request_refresh = lambda reason, keep, force, team=None: {"ok": True, "reason": reason}
        site = cls.tmp / "sites" / "1"
        site.mkdir(parents=True)
        (site / "index.html").write_text("<!doctype html>owner app")
        (site / "data.json").write_text('{"team": "secret roster"}')
        (cls.tmp / "live").symlink_to(site)
        cls.S.AU = A.Auth(cls.tmp, home=cls.S.HOME)
        cls.S.AU.ensure_owner("jake", "owner password")
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), cls.S.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.S.AUTH_ON = True
        self.S.AU.fails = {}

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

    def login(self, name, pw):
        r, _ = self.req("POST", "/api/login", {"name": name, "password": pw})
        return r.getheader("Set-Cookie").split(";")[0]

    def set_open(self, on):
        r, b = self.req("POST", "/api/signups", {"open": on}, cookie=self.login("jake", "owner password"))
        self.assertEqual(r.status, 200, b)
        return json.loads(b)

    def test_closed_by_default_and_owner_only_switch(self):
        r, b = self.req("POST", "/api/signup", {"name": "walkin", "password": "a password"})
        self.assertEqual(r.status, 400)
        self.assertIn("invite", json.loads(b)["error"])
        self.assertFalse(json.loads(self.req("GET", "/api/me")[1])["signup"])
        self.assertTrue(self.set_open(True)["open"])
        self.assertTrue(json.loads(self.req("GET", "/api/me")[1])["signup"])
        self.set_open(False)

    def test_never_open_without_required_sign_in(self):
        self.set_open(True)
        self.S.AUTH_ON = False
        try:
            r, _ = self.req("POST", "/api/signup", {"name": "walkin2", "password": "a password"})
            self.assertEqual(r.status, 400)
        finally:
            self.S.AUTH_ON = True
            self.set_open(False)

    def test_open_account_sees_only_add_your_team(self):
        self.set_open(True)
        try:
            r, _ = self.req("POST", "/api/signup", {"name": "stranger", "password": "a password"})
            self.assertEqual(r.status, 200)
            ck = r.getheader("Set-Cookie").split(";")[0]
        finally:
            self.set_open(False)
        r, b = self.req("GET", "/", cookie=ck)
        self.assertEqual(r.status, 200)
        self.assertIn(b"Add your team", b)
        self.assertNotIn(b"owner app", b)
        for p in ("/data.json", "/api/status", "/api/alerts", "/api/autopilot"):
            r, b = self.req("GET", p, cookie=ck)
            self.assertIn(r.status, (403, 404), p)
            self.assertNotIn(b"secret", b)
        for p in ("/api/refresh", "/api/subscribe", "/api/alerts/test", "/api/espn", "/api/autopilot", "/api/invite"):
            self.assertEqual(self.req("POST", p, {}, cookie=ck)[0].status, 403, p)
        self.assertEqual(self.req("POST", "/api/signups", {"open": True}, cookie=ck)[0].status, 403)
        self.assertEqual(self.S.subs_for(None), [])                  # its phone could never get the owner's alerts
        me = json.loads(self.req("GET", "/api/me", cookie=ck)[1])["user"]
        self.assertEqual(me["teams"], [])
        self.assertNotEqual(self.req("GET", "/apple-touch-icon-v5.png", cookie=ck)[0].status, 403)  # the page's icon loads

    def test_signup_with_email_and_first_name(self):
        self.set_open(True)
        try:
            r, b = self.req("POST", "/api/signup", {"email": "Pat@Example.com", "first": "pat", "password": "a password"})
            self.assertEqual(r.status, 200, b)
            ck = r.getheader("Set-Cookie").split(";")[0]
            r, b = self.req("POST", "/api/signup", {"email": "x@example.com", "password": "a password"})
            self.assertEqual((r.status, json.loads(b)["error"]), (400, "Add your first name."))
        finally:
            self.set_open(False)
        me = json.loads(self.req("GET", "/api/me", cookie=ck)[1])["user"]
        self.assertEqual((me["name"], me["first"]), ("pat@example.com", "Pat"))
        self.assertEqual(self.req("POST", "/api/login", {"name": "PAT@example.com", "password": "a password"})[0].status, 200)

    def test_connect_refuses_the_owners_league_and_non_points_leagues(self):
        self.set_open(True)
        try:
            r, _ = self.req("POST", "/api/signup", {"name": "leaguemate", "password": "a password"})
            ck = r.getheader("Set-Cookie").split(";")[0]
        finally:
            self.set_open(False)
        home = {"platform": "espn", "league": self.S.HOME["league"], "season": "2027", "team": "5",
                "team_name": "Mates", "league_name": "Home", "scoring": "H2H_POINTS", "why": ""}
        cats = dict(home, league="777", why="roto league", scoring="ROTO")
        ok = dict(home, league="888", team_name="Mine")
        old = self.S.Handler.connect_teams
        self.S.Handler.connect_teams = lambda self_, name, cookies=None: {"teams": [home, cats, ok], "have": []}
        try:
            for t, msg in ((home, "invite"), (cats, "points")):
                r, b = self.req("POST", "/api/connect/espn/teams", {"teams": [t]}, cookie=ck)
                self.assertEqual(r.status, 400)
                self.assertIn(msg, json.loads(b)["error"])
            r, b = self.req("POST", "/api/connect/espn/teams", {"teams": [ok]}, cookie=ck)
            self.assertEqual((r.status, json.loads(b)["added"]), (200, 1))
        finally:
            self.S.Handler.connect_teams = old
        r, b = self.req("GET", "/api/status", cookie=ck)
        self.assertNotEqual(r.status, 403)


if __name__ == "__main__":
    unittest.main()
