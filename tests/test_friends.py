"""Friends' teams (rollout phase 1): an invite tied to a team, that team's own build, page, state and alerts."""
import gzip
import http.client
import importlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import auth as A  # noqa: E402
import netcache as NC  # noqa: E402
import paths  # noqa: E402

TEAMS = [{"id": 1, "name": "Your Moms Aho", "me": True}, {"id": 5, "name": "Sam's Fellas"},
         {"id": 8, "name": "Minny <Twinny>"}]


def make_site(d, text):
    d.mkdir(parents=True)
    (d / "index.html").write_text(f"<!doctype html>{text}")
    (d / "data.json").write_text(json.dumps({"who": text, "teams": TEAMS}))
    return d


class AuthTeams(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.t = [1000.0]
        self.au = A.Auth(self.tmp, now=lambda: self.t[0])
        self.au.ensure_owner("jake", "owner password")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_an_invite_is_taken_before_the_account_is_made(self):
        code = self.au.invite("jake", 5)
        self.assertEqual(self.au.signup(code, "x", "a password")[1][:5], "Names")     # bad name: code still good
        self.assertTrue(self.au.signup(code, "sam", "a password")[0])
        self.assertEqual(self.au.signup(code, "pal", "a password")[1], "That invite code isn't valid.")
        self.assertEqual(json.loads((self.tmp / "invites.json").read_text()), {})

    def test_invite_for_a_team_ties_the_account_to_it(self):
        tok, _ = self.au.signup(self.au.invite("jake", 5), "sam", "sam password")
        self.assertEqual(self.au.session(tok)["team"], 5)
        tok2, _ = self.au.signup(self.au.invite("jake"), "pal", "pal password")
        self.assertIsNone(self.au.session(tok2)["team"])            # no team: sees the owner's team, as before
        self.assertIsNone(self.au.session(self.au.login("jake", "owner password")[0])["team"])
        self.assertEqual(list(self.au.teams()), [5])

    def test_last_use_is_written_at_most_hourly(self):
        tok, _ = self.au.signup(self.au.invite("jake", 5), "sam", "sam password")
        self.t[0] = 5000.0
        self.au.session(tok)
        self.assertEqual(self.au.teams()[5], 5000)
        self.t[0] = 5000.0 + 600
        self.au.session(tok)
        self.assertEqual(self.au.teams()[5], 5000)                    # not again within the hour
        self.t[0] = 5000.0 + 3700
        self.au.session(tok)
        self.assertEqual(self.au.teams()[5], 8700)


class StateAndShare(unittest.TestCase):
    def test_state_files_follow_fh_state_dir(self):
        with mock.patch.dict(os.environ, {"FH_STATE_DIR": "/tmp/team5"}):
            self.assertEqual(paths.state("keep.json"), Path("/tmp/team5/keep.json"))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FH_STATE_DIR", None)
            self.assertEqual(paths.state("keep.json"), paths.CODE / "keep.json")

    def test_share_reuses_the_owner_answers_and_asks_for_the_rest(self):
        tmp = Path(tempfile.mkdtemp())
        snap = tmp / "s.json.gz"
        k = NC._key("https://x/league", [("view", "mTeam")])
        with gzip.open(snap, "wt") as f:
            json.dump({"now_ms": 1, "responses": {k: [{"status": 200, "text": "old"}, {"status": 200, "text": "new"}]}}, f)
        asked = []
        old = dict(NC.STATE), NC.requests.get
        try:
            with mock.patch.dict(os.environ, {"FH_SHARE": str(snap)}), \
                    mock.patch.object(NC, "_real_get", lambda url, **kw: asked.append(url) or NC._Resp(200, "live", url)):
                os.environ.pop("FH_REPLAY", None)
                NC.install()
                self.assertEqual(NC.STATE["mode"], "share")
                self.assertEqual(NC.requests.get("https://x/league", params=[("view", "mTeam")]).text, "new")
                self.assertEqual(NC.requests.get("https://x/league", params=[("forTeamId", 5)]).text, "live")
                self.assertEqual(asked, ["https://x/league"])
                self.assertEqual(NC.now_ms() > 10 ** 12, True)        # the clock is not frozen
        finally:
            NC.STATE.clear()
            NC.STATE.update(old[0])
            NC.requests.get = old[1]
            shutil.rmtree(tmp, ignore_errors=True)


class FriendServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(cls.tmp)
        import server
        cls.S = importlib.reload(server)
        cls.S.SEND_ALERTS = False
        cls.S.AUTH_ON = False
        cls.refreshes = []
        (cls.tmp / "live").symlink_to(make_site(cls.tmp / "sites" / "1", "owner"))
        cls.S.AU = A.Auth(cls.tmp)
        cls.S.AU.ensure_owner("jake", "owner password")
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), cls.S.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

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

    def account(self, name, team):
        tok, _ = self.S.AU.signup(self.S.AU.invite("jake", team), name, f"{name} password")
        return f"{A.COOKIE}={tok}"

    def owner(self):
        return f"{A.COOKIE}={self.S.AU.login('jake', 'owner password')[0]}"

    def test_a_friend_sees_their_own_team_and_everyone_else_the_owners(self):
        sam = self.account("sam", 5)
        self.S.publish(make_site(self.tmp / "t5", "sam's team"), 5)
        self.assertIn(b"sam's team", self.req("GET", "/", cookie=sam)[1])
        self.assertEqual(json.loads(self.req("GET", "/data.json", cookie=sam)[1])["who"], "sam's team")
        self.assertIn(b"owner", self.req("GET", "/")[1])                         # not signed in: as before
        self.assertIn(b"owner", self.req("GET", "/", cookie=self.owner())[1])
        self.assertEqual(json.loads(self.req("GET", "/api/me", cookie=sam)[1])["user"]["team"], 5)

    def test_first_visit_before_their_team_is_built_waits_and_asks_for_it(self):
        sent = []
        with mock.patch.object(self.S, "request_build", lambda *a, **k: sent.append(a) or "started"):
            r, _ = self.req("GET", "/", cookie=self.account("min", 8))
        self.assertEqual(r.status, 503)
        self.assertIn(8, self.S.ST["team_want"])
        self.assertEqual(self.S.ST["team_q"], [8])                # only their team, straight away
        self.assertEqual(sent, [])                                 # the owner's team isn't rebuilt for it
        self.S.ST["team_want"].clear()
        self.S.ST["team_q"].clear()
        self.S.ST["team_fresh"].clear()

    def test_espn_changes_need_the_friends_own_espn(self):
        r, b = self.req("POST", "/api/espn", {"kind": "lineup"}, cookie=self.account("pal5", 5))
        self.assertEqual(r.status, 403)
        self.assertTrue(json.loads(b)["connect"])          # never the owner's login: Connect ESPN first

    def test_invites_only_for_teams_in_the_league(self):
        own = self.owner()
        self.assertEqual(self.req("POST", "/api/invite", {"team": 99}, cookie=own)[0].status, 400)
        self.assertEqual(self.req("POST", "/api/invite", {"team": 1}, cookie=own)[0].status, 400)   # the owner's own
        r, b = self.req("POST", "/api/invite", {"team": 8}, cookie=own)
        self.assertEqual(r.status, 200)
        tok, _ = self.S.AU.signup(json.loads(b)["code"], "minny", "minny password")
        self.assertEqual(self.S.AU.session(tok)["team"], 8)
        page = self.req("GET", "/admin/invite", cookie=own)[1].decode()
        self.assertIn("Minny &lt;Twinny&gt;", page)                                 # escaped
        self.assertNotIn("Your Moms Aho", page)

    def test_invite_link_opens_join_even_with_sign_in_required(self):
        self.S.AUTH_ON = True
        try:
            r, b = self.req("GET", "/join?code=4f1a-09bc-77de")
            self.assertEqual(r.status, 200)
            self.assertIn(b"get('code')", b)
        finally:
            self.S.AUTH_ON = False
        self.assertIn("/join?code=", self.req("GET", "/admin/invite", cookie=self.owner())[1].decode())

    def test_owner_sees_which_teams_already_joined(self):
        self.account("joined8", 8)
        me = json.loads(self.req("GET", "/api/me", cookie=self.owner())[1])["user"]
        self.assertIn(8, me["friends"])
        friend = json.loads(self.req("GET", "/api/me", cookie=self.account("nosy5", 5))[1])["user"]
        self.assertNotIn("friends", friend)                                         # members don't get the list

    def test_a_friends_test_alert_and_alert_status_are_their_own(self):
        """Security review 2026-12-10: a friend's "Send a test alert" went to every phone, the owner's too, and the
        alert status listed the owner's alert titles."""
        pal = self.account("pal8", 8)
        (self.tmp / "subs.json").write_text(json.dumps([{"endpoint": "https://p/owner1", "keys": {}},
                                                         {"endpoint": "https://p/pal81", "keys": {}, "user": "pal8"}]))
        sh = self.S._short
        (self.tmp / "alert_log.json").write_text(json.dumps([
            {"at": 1, "kind": "alert", "title": "Add Kakko, drop Doughty",
             "phones": [{"phone": sh("https://p/owner1"), "ok": True}]},
            {"at": 2, "kind": "alert", "title": "Sam's plan", "phones": [{"phone": sh("https://p/pal81"), "ok": True}]}]))
        sent = []
        self.S.TEST["at"] = 0
        with mock.patch.object(self.S, "push_to", lambda subs, payload, kind="alert": sent.append(
                [x["endpoint"] for x in subs]) or [{"ok": True, "code": 201, "detail": ""}]):
            j = json.loads(self.req("POST", "/api/alerts/test", {}, cookie=pal)[1])
        self.assertEqual(sent, [["https://p/pal81"]])
        self.assertEqual(j["phones"], 1)
        info = json.loads(self.req("GET", "/api/alerts", cookie=pal)[1])
        self.assertEqual([r["title"] for r in info["recent"]], ["Sam's plan"])
        own = json.loads(self.req("GET", "/api/alerts", cookie=self.owner())[1])
        self.assertEqual([r["title"] for r in own["recent"]], ["Add Kakko, drop Doughty"])

    def test_relinking_while_signed_out_keeps_the_phone_the_friends(self):
        with mock.patch.object(self.S, "welcome"):
            (self.tmp / "subs.json").write_text(json.dumps([{"endpoint": "https://p/sam9", "keys": {}, "user": "sam9"}]))
            self.S.add_sub({"endpoint": "https://p/sam9", "keys": {"auth": "a", "p256dh": "b"}})
        self.assertEqual(json.loads((self.tmp / "subs.json").read_text())[0]["user"], "sam9")

    def test_a_friend_never_sees_the_owners_autopilot(self):
        (self.tmp / "autopilot.json").write_text(json.dumps({"on": True, "runs": [
            {"at": "2026-12-10 18:00:00", "ok": True, "what": "Start Kulich / Bench Nazar"}]}))
        try:
            pal = json.loads(self.req("GET", "/api/autopilot", cookie=self.account("ap5", 5))[1])
            self.assertEqual((pal["on"], pal["can"], pal["last"]), (False, False, None))
            own = json.loads(self.req("GET", "/api/autopilot", cookie=self.owner())[1])
            self.assertEqual(own["last"]["what"], "Start Kulich / Bench Nazar")
        finally:
            (self.tmp / "autopilot.json").unlink()

    def test_owner_lists_and_removes_friends(self):
        sam = self.account("gone5", 5)
        self.assertEqual(self.req("GET", "/api/users", cookie=sam)[0].status, 403)        # owner only
        (self.tmp / "subs.json").write_text(json.dumps([{"endpoint": "https://p/1", "user": "gone5"},
                                                         {"endpoint": "https://p/2"}]))
        users = json.loads(self.req("GET", "/api/users", cookie=self.owner())[1])["users"]
        me = [u for u in users if u["name"] == "gone5"][0]
        self.assertEqual((me["team"], me["phones"]), (5, 1))
        self.assertEqual(self.req("POST", "/api/users/remove", {"name": "jake"}, cookie=self.owner())[0].status, 404)
        r, b = self.req("POST", "/api/users/remove", {"name": "gone5"}, cookie=self.owner())
        self.assertEqual(r.status, 200)
        self.assertNotIn("gone5", [u["name"] for u in json.loads(b)["users"]])
        self.assertIsNone(json.loads(self.req("GET", "/api/me", cookie=sam)[1])["user"])  # signed out everywhere
        self.assertEqual([x["endpoint"] for x in json.loads((self.tmp / "subs.json").read_text())], ["https://p/2"])

    def test_phones_get_only_their_teams_alerts(self):
        self.account("alerts5", 5)
        subs = [{"endpoint": "https://p/owner"}, {"endpoint": "https://p/sam", "user": "alerts5"},
                {"endpoint": "https://p/jake", "user": "jake"}]
        with mock.patch.object(self.S, "load_subs", lambda: subs):
            self.assertEqual([s["endpoint"] for s in self.S.subs_for(None)], ["https://p/owner", "https://p/jake"])
            self.assertEqual([s["endpoint"] for s in self.S.subs_for(5)], ["https://p/sam"])

    def test_which_teams_get_built(self):
        us = {"a": {"role": "member", "league": {"team_id": "5"}, "seen": int(time.time())},
              "b": {"role": "member", "league": {"team_id": "8"}, "seen": int(time.time()) - 30 * 86400},
              "c": {"role": "member", "league": {"team_id": "1"}, "seen": int(time.time())}}
        au = mock.Mock()
        au.teams.side_effect = lambda: A.Auth.teams(mock.Mock(users=lambda: us))
        with mock.patch.object(self.S, "AU", au), mock.patch.object(self.S, "live_dir", lambda t=None: Path("/x")):
            self.assertEqual(self.S.friend_teams("auto-fresh"), [5])                # 8 idle, 1 is the owner's
            self.assertEqual(self.S.friend_teams("morning 7:00"), [5, 8])
            self.S.ST["team_want"].add(8)
            self.assertEqual(self.S.friend_teams("auto-fresh"), [8, 5])             # asked for: first
            self.S.ST["team_want"].clear()

    def test_team_build_uses_its_own_state_and_the_shared_answers(self):
        fake = self.tmp / "fakebuild.py"
        fake.write_text("import json,os,pathlib\n"
                        "s=pathlib.Path('site');s.mkdir()\n"
                        "(s/'index.html').write_text('<!doctype html>team '+os.environ['TEAM_ID'])\n"
                        "(s/'data.json').write_text(json.dumps({k:os.environ.get(k) for k in "
                        "('TEAM_ID','FH_STATE_DIR','FH_FRIEND','FH_SHARE','FH_RECORD','FH_KEEP')}))\n")
        snap = self.tmp / "snap.json.gz"
        snap.write_bytes(b"x")
        self.S.ST["team_keep"][9] = "123"
        with mock.patch.object(self.S, "BUILD_CMD", [sys.executable, str(fake)]), \
                mock.patch.dict(os.environ, {"FH_RECORD": "/nope"}):
            self.assertTrue(self.S.do_team_build(9, "auto-fresh", snap))
        env = json.loads((self.S.live_dir(9) / "data.json").read_text())
        self.assertEqual(env, {"TEAM_ID": "9", "FH_STATE_DIR": str(self.tmp / "teams" / "557638258-9" / "state"),
                               "FH_FRIEND": "1", "FH_SHARE": str(snap), "FH_RECORD": None, "FH_KEEP": "123"})
        self.assertIn(9, self.S.friend_live_teams())
        self.assertIn(b"owner", (self.S.live_dir() / "index.html").read_bytes())  # the owner's page is untouched


if __name__ == "__main__":
    unittest.main()
