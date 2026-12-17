"""The App Store iPhone app (native/, 2026-12-16): token sign-in from the app's own origin, CORS for that origin only,
the one-time handoff to Yahoo's sign-in, account deletion, Apple push, public leagues read with no login, and the
bundle the app ships with."""
import base64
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
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import auth as A  # noqa: E402
import apns  # noqa: E402
import espn_link as EL  # noqa: E402

APP = "capacitor://localhost"


def make_site(d, text):
    d.mkdir(parents=True)
    (d / "index.html").write_text(f"<!doctype html>{text}")
    (d / "data.json").write_text(json.dumps({"who": text, "teams": []}))
    return d


class Resp:
    def __init__(self, code, obj=None, text=""):
        self.status_code, self._obj, self.text = code, obj, text

    def json(self):
        if self._obj is None:
            raise ValueError("no json")
        return self._obj


LEAGUE = {"settings": {"name": "Beer League", "scoringSettings": {"scoringType": "H2H_POINTS"}},
          "teams": [{"id": 3, "name": "Pucks Deep"}, {"id": 7, "location": "Ice", "nickname": "Holes"}]}


class NativeServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(cls.tmp)
        import server
        cls.S = importlib.reload(server)
        cls.S.SEND_ALERTS = False
        cls.S.AUTH_ON = True
        (cls.tmp / "live").symlink_to(make_site(cls.tmp / "sites" / "1", "owner"))
        cls.S.AU = A.Auth(cls.tmp, home=cls.S.HOME)
        cls.S.AU.ensure_owner("jake", "owner password")
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), cls.S.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def req(self, method, path, body=None, origin=None, token=None, cookie=None, ctype=True):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=5)
        h = {"Content-Type": "application/json"} if body is not None and ctype else {}
        if origin:
            h["Origin"] = origin
        if token:
            h["Authorization"] = "Bearer " + token
        if cookie:
            h["Cookie"] = cookie
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def member(self, name):
        self.S.AU.add_user(name, f"{name} password", open_=True)
        return self.S.AU.login(name, f"{name} password")[0]

    # ---------------------------------------------------------------- sign-in and requests from the app
    def test_preflight_answers_only_the_app(self):
        r, _ = self.req("OPTIONS", "/api/me", origin=APP)
        self.assertEqual(r.status, 204)
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), APP)
        self.assertIn("Authorization", r.getheader("Access-Control-Allow-Headers"))
        r, _ = self.req("OPTIONS", "/api/me", origin="https://evil.example")
        self.assertEqual(r.status, 405)
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))

    def test_the_app_gets_a_token_and_the_web_only_a_cookie(self):
        r, b = self.req("POST", "/api/login", {"name": "jake", "password": "owner password"}, origin=APP)
        tok = json.loads(b).get("token")
        self.assertEqual(r.status, 200)
        self.assertTrue(tok)
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), APP)
        r, b = self.req("POST", "/api/login", {"name": "jake", "password": "owner password"})
        self.assertNotIn("token", json.loads(b))                     # a web page never sees the token itself
        # the token works as Authorization: Bearer, for the API and the data
        me = json.loads(self.req("GET", "/api/me", origin=APP, token=tok)[1])["user"]
        self.assertEqual(me["name"], "jake")
        r, b = self.req("GET", "/data.json", origin=APP, token=tok)
        self.assertEqual((r.status, json.loads(b)["who"]), (200, "owner"))
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), APP)
        self.assertEqual(self.req("GET", "/data.json", origin=APP, token="nope")[0].status, 401)

    def test_posts_from_the_app_pass_and_other_sites_still_dont(self):
        tok = self.member("poster")
        r, _ = self.req("POST", "/api/team", {"key": "x"}, origin=APP, token=tok)
        self.assertNotEqual(r.status, 403)
        r, _ = self.req("POST", "/api/team", {"key": "x"}, origin="https://evil.example", token=tok)
        self.assertEqual(r.status, 403)

    # ---------------------------------------------------------------- Yahoo: one-time handoff to a server page
    def test_handoff_signs_in_the_sign_in_browser_once(self):
        tok = self.member("yahooer")
        self.assertEqual(self.req("POST", "/api/handoff", {"next": "/admin/x"}, origin=APP, token=tok)[0].status, 400)
        url = json.loads(self.req("POST", "/api/handoff", {"next": "/connect/yahoo"}, origin=APP, token=tok)[1])["url"]
        path = url[url.index("/handoff"):]
        r, _ = self.req("GET", path)
        self.assertEqual((r.status, r.getheader("Location")), (303, "/connect/yahoo"))
        cookies = r.msg.get_all("Set-Cookie")
        sess = next(c for c in cookies if c.startswith(A.COOKIE + "=")).split(";")[0]
        self.assertTrue(any(c.startswith("fh_app=1") for c in cookies))
        self.assertEqual(self.S.AU.session(sess.split("=", 1)[1])["name"], "yahooer")
        r, b = self.req("GET", path)                                # used up
        self.assertEqual(r.status, 200)
        self.assertIn(b"expired", b)
        # inside that browser, "Back to the App" hands control back to the app
        r, _ = self.req("GET", "/", cookie=sess + "; fh_app=1")
        self.assertEqual(r.getheader("Location"), "ryft://connected")

    def test_handoff_codes_expire(self):
        au = A.Auth(self.tmp, now=lambda: 1000.0)
        code = au.handoff("jake")
        au.now = lambda: 1000.0 + A.HANDOFF_SECS + 1
        self.assertIsNone(au.redeem(code))

    # ---------------------------------------------------------------- Delete Account (App Store rule 5.1.1)
    def test_a_member_can_delete_their_account(self):
        tok = self.member("leaver")
        self.S.add_sub({"apns": "ab" * 32, "env": "sandbox"}, "leaver")
        self.assertEqual(self.req("POST", "/api/account/delete", {}, origin=APP, token=tok)[0].status, 400)
        r, _ = self.req("POST", "/api/account/delete", {"confirm": "delete"}, origin=APP, token=tok)
        self.assertEqual(r.status, 200)
        self.assertNotIn("leaver", self.S.AU.users())
        self.assertIsNone(self.S.AU.session(tok))
        self.assertFalse([s for s in self.S.load_subs() if s.get("user") == "leaver"])

    def test_the_owner_account_cant_be_deleted(self):
        tok = self.S.AU.login("jake", "owner password")[0]
        r, _ = self.req("POST", "/api/account/delete", {"confirm": "delete"}, origin=APP, token=tok)
        self.assertEqual(r.status, 400)
        self.assertIn("jake", self.S.AU.users())

    # ---------------------------------------------------------------- Apple push
    def test_app_phones_are_saved_and_alerts_go_to_apple(self):
        self.assertFalse(self.S.add_sub({"apns": "not a token"}))
        self.assertTrue(self.S.add_sub({"apns": "CD" * 32, "env": "production"}, "jake"))
        row = next(s for s in self.S.load_subs() if s.get("apns") == "cd" * 32)
        self.assertEqual((row["endpoint"], row["env"], row["user"]), ("apns:" + "cd" * 32, "production", "jake"))
        sent = []
        with mock.patch.object(apns, "send", lambda subs, p: sent.append((subs, p)) or
                               [{"endpoint": s["endpoint"], "ok": True, "code": 200, "detail": ""} for s in subs]):
            res = self.S.push_to([row], {"title": "Hi", "body": "There"})
        self.assertEqual([p["title"] for _, p in sent if p["title"] == "Hi"], ["Hi"])   # (plus its welcome push)
        self.assertTrue(res[0]["ok"])

    # ---------------------------------------------------------------- public leagues, no ESPN sign-in
    def test_a_public_league_adds_with_no_espn_login(self):
        tok = self.member("pubby")
        real = EL.public_league
        with mock.patch.object(EL, "public_league", lambda link, season, get=None: real(
                link, season, get=lambda *a, **k: Resp(200, LEAGUE))):
            r, b = self.req("POST", "/api/connect/espn/public", {"link": "https://fantasy.espn.com/hockey/league?leagueId=4242"},
                            origin=APP, token=tok)
            teams = json.loads(b)["teams"]
            self.assertEqual([t["team_name"] for t in teams], ["Ice Holes", "Pucks Deep"])
            r, b = self.req("POST", "/api/connect/espn/public/teams", {"link": "4242", "team": "3"}, origin=APP, token=tok)
        self.assertEqual(json.loads(b), {"ok": True, "added": 1})
        ref = A.teams_of(self.S.AU.users()["pubby"])[0]
        self.assertEqual((ref["league"], ref["team"], ref.get("public")), ("4242", "3", "True"))
        with mock.patch("espn_link.cookies_for", lambda who: None):
            env, why = self.S.team_login(ref, "pubby")
        self.assertEqual(env, {"ESPN_S2": "", "SWID": "", "ESPN_PUBLIC": "1"})


class PublicLeague(unittest.TestCase):
    def test_league_numbers_come_out_of_links(self):
        self.assertEqual(EL.league_id_from("https://fantasy.espn.com/hockey/team?leagueId=12345&teamId=3"), "12345")
        self.assertEqual(EL.league_id_from(" 557638258 "), "557638258")
        self.assertIsNone(EL.league_id_from("my league"))

    def test_private_and_unsupported_leagues_say_so(self):
        with self.assertRaises(EL.LinkError) as e:
            EL.public_league("4242", 2027, get=lambda *a, **k: Resp(401))
        self.assertIn("private", str(e.exception))
        cats = dict(LEAGUE, settings={"name": "C", "scoringSettings": {"scoringType": "H2H_CATEGORY"}})
        self.assertEqual(EL.public_league("4242", 2027, get=lambda *a, **k: Resp(200, cats))[0]["why"], "")
        roto = dict(LEAGUE, settings={"name": "R", "scoringSettings": {"scoringType": "ROTO"}})
        self.assertEqual(EL.public_league("4242", 2027, get=lambda *a, **k: Resp(200, roto))[0]["why"],
                         "roto league")

    def test_a_public_build_needs_no_cookies(self):
        import analyze
        with mock.patch.dict(os.environ, {"ESPN_PUBLIC": "1", "ESPN_S2": "", "SWID": "", "LEAGUE_ID": "4242"}):
            with mock.patch.object(analyze, "load_env", lambda *a: None):
                self.assertEqual(analyze.get_config()["cookies"], {})
        with mock.patch.dict(os.environ, {"ESPN_PUBLIC": "", "ESPN_S2": "", "SWID": ""}):
            with mock.patch.object(analyze, "load_env", lambda *a: None):
                with self.assertRaises(SystemExit):
                    analyze.get_config()


class ApplePush(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.pem = self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()).decode()

    def test_provider_token_is_a_valid_es256_jwt(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        tok = apns.make_jwt(self.pem, "KEY1234567", "TEAM123456", now=1700000000)
        h, c, s = tok.split(".")
        pad = lambda x: base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
        self.assertEqual(json.loads(pad(h)), {"alg": "ES256", "kid": "KEY1234567"})
        self.assertEqual(json.loads(pad(c)), {"iss": "TEAM123456", "iat": 1700000000})
        raw = pad(s)
        sig = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        self.key.public_key().verify(sig, f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256()))   # raises if wrong

    def test_send_reports_each_phone_like_web_push(self):
        class Client:
            def __init__(self):
                self.calls = []

            def post(self, url, content, headers):
                self.calls.append((url, headers))
                return Resp(200) if "aa" in url else Resp(410, {"reason": "Unregistered"})
        env = {"APNS_KEY": self.pem, "APNS_KEY_ID": "KEY1234567", "APNS_TEAM_ID": "TEAM123456"}
        with mock.patch.dict(os.environ, env):
            apns._JWT.update(tok="", at=0)
            cl = Client()
            res = apns.send([{"endpoint": "apns:aa", "apns": "aa" * 32, "env": "sandbox"},
                             {"endpoint": "apns:bb", "apns": "bb" * 32}], {"title": "T", "body": "B", "tag": "x"},
                            client=cl)
        self.assertEqual([(r["ok"], r.get("dead", False)) for r in res], [(True, False), (False, True)])
        self.assertTrue(cl.calls[0][0].startswith("https://api.sandbox.push.apple.com/3/device/"))
        self.assertTrue(cl.calls[1][0].startswith("https://api.push.apple.com/3/device/"))
        self.assertEqual(cl.calls[0][1]["apns-topic"], "app.ryft.ios")

    def test_not_set_up_says_so_instead_of_failing(self):
        with mock.patch.dict(os.environ, {"APNS_KEY": ""}):
            res = apns.send([{"endpoint": "apns:x", "apns": "aa" * 32}], {"title": "T"})
        self.assertIn("isn't set up", res[0]["detail"])

    def test_alert_body(self):
        b = apns.body_for({"title": "Lineup", "body": "Start Fiala", "badge": 2, "url": "./?open=matchup"})
        self.assertEqual(b["aps"]["badge"], 2)
        self.assertEqual(b["url"], "./?open=matchup")


class Bundle(unittest.TestCase):
    def test_bundle_has_every_page_wired_to_the_server(self):
        if not (ROOT / "native" / "node_modules" / "@capacitor" / "core").exists():
            self.skipTest("npm install not run in native/")
        sys.path.insert(0, str(ROOT / "native"))
        import build_bundle as B
        out = Path(tempfile.mkdtemp()) / "www"
        try:
            code = B.build(out)
            for f in ("index.html", "shell.html", "login.html", "connect-espn.html", "yahoo.html", "ryft.js",
                      "capacitor.js", f"app.{code}.js", f"app.{code}.css", "apple-touch-icon-v5.png"):
                self.assertTrue((out / f).exists(), f)
            for f in ("index.html", "shell.html", "login.html", "connect-espn.html", "yahoo.html"):
                h = (out / f).read_text()
                self.assertIn(f'<meta name="ryft-code" content="{code}">', h, f)
                self.assertLess(h.index("/ryft.js"), h.index("</head>") if "</head>" in h else len(h), f)
            self.assertIn(f"s.src='app.{code}.js'", (out / "shell.html").read_text())   # index.html's live-update hook
        finally:
            shutil.rmtree(out.parent, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
