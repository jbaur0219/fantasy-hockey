"""Connect ESPN (espn_link.py + server routes): a friend links their own ESPN sign-in, picks teams, and the app's
ESPN changes for their team use their login, never the owner's."""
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auth as A  # noqa: E402
import espn_link as EL  # noqa: E402

S2 = "AEB" + "x" * 120 + "%2B" + "y" * 40 + "%3D"
SWID = "{0A1B2C3D-4E5F-4A6B-8C7D-0E1F2A3B4C5D}"


def fan(*teams):
    """ESPN fan API answer in the shape seen live 2026-12-10 (gameId 4 = hockey, 1 = football)."""
    prefs = []
    for team, league, game, season, name in teams:
        prefs.append({"id": f"{team}:{league}:{game}:{season}", "type": {"code": "fantasy", "id": 9},
                      "metaData": {"entry": {"abbrev": "FHL" if game == 4 else "FFL", "entryId": team, "gameId": game,
                                             "seasonId": season, "name": "Fantasy Hockey 2027",
                                             "groups": [{"groupId": league, "groupName": f"League {league}"}],
                                             "entryMetadata": json.dumps({"teamName": name,
                                                                          "scoringTypeName": "H2H_POINTS"})}}})
    prefs.append({"id": "x", "type": {"code": "team", "id": 1}})
    return {"id": SWID, "anon": False, "preferences": prefs}


class Resp:
    def __init__(self, code, js):
        self.status_code, self._js = code, js

    def json(self):
        return self._js


class LinkUnit(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        os.environ.pop("CREDS_KEY", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_clean_accepts_swid_without_braces_and_refuses_junk(self):
        self.assertEqual(EL.clean(S2, SWID.strip("{}").lower()), (S2, SWID))
        for bad in [("", SWID), (S2, "nope"), ("short", SWID), (S2 + "<script>", SWID)]:
            with self.assertRaises(EL.LinkError):
                EL.clean(*bad)

    def test_only_hockey_teams_newest_season_first(self):
        ts = EL.teams_from(fan((1, 557638258, 4, 2027, "Your Moms Aho"), (12, 74833680, 1, 2026, "Monkeys"),
                               (3, 99, 4, 2026, "Old Team"), (7, 42, 4, 2027, "Second Team")))
        self.assertEqual([(t["league"], t["team"], t["season"]) for t in ts],
                         [("42", "7", "2027"), ("557638258", "1", "2027"), ("99", "3", "2026")])
        self.assertEqual(ts[1]["team_name"], "Your Moms Aho")
        self.assertEqual(ts[1]["league_name"], "League 557638258")

    def test_discover_turns_down_a_bad_login(self):
        with self.assertRaises(EL.LinkError):
            EL.discover(S2, SWID, get=lambda *a, **k: Resp(401, {}))
        with self.assertRaises(EL.LinkError):
            EL.discover(S2, SWID, get=lambda *a, **k: Resp(200, {"anon": True}))
        seen = {}

        def get(url, **k):
            seen.update(url=url, cookies=k["cookies"])
            return Resp(200, fan((1, 5, 4, 2027, "A")))
        self.assertEqual(len(EL.discover(S2, SWID, get=get)), 1)
        self.assertIn("%7B0A1B2C3D", seen["url"])
        self.assertEqual(seen["cookies"], {"espn_s2": S2, "SWID": SWID})

    def test_stored_encrypted_and_read_back(self):
        L = EL.Links(self.tmp)
        L.save("sam", S2, SWID)
        raw = (self.tmp / "espn_links.json").read_text()
        self.assertNotIn(S2, raw)
        self.assertEqual(L.cookies_for("sam"), {"espn_s2": S2, "SWID": SWID})
        self.assertEqual(oct((self.tmp / "creds.key").stat().st_mode & 0o777), "0o600")
        self.assertIsNone(L.cookies_for("nobody"))
        self.assertTrue(L.forget("sam"))
        self.assertIsNone(L.cookies_for("sam"))

    def test_creds_key_from_the_environment(self):
        from cryptography.fernet import Fernet
        with mock.patch.dict(os.environ, {"CREDS_KEY": Fernet.generate_key().decode()}):
            L = EL.Links(self.tmp)
            L.save("sam", S2, SWID)
            self.assertFalse((self.tmp / "creds.key").exists())
            self.assertEqual(EL.Links(self.tmp).cookies_for("sam")["SWID"], SWID)

    def test_connect_token_names_the_account_and_expires(self):
        now = [1_800_000_000.0]
        L = EL.Links(self.tmp, now=lambda: now[0])
        t = L.token("sam.b")
        self.assertEqual(L.token_name(t), "sam.b")
        self.assertIsNone(L.token_name(t[:-2] + ("AA" if t[-2:] != "AA" else "BB")))
        self.assertIsNone(L.token_name("garbage"))
        now[0] += (EL.TOKEN_DAYS + 1) * 86400
        self.assertIsNone(L.token_name(t))

    def test_bookmarklet_goes_back_to_this_app_with_the_token(self):
        b = EL.bookmarklet("https://app.example", "TOK")
        self.assertTrue(b.startswith("javascript:"))
        self.assertIn('"https://app.example/connect/espn?t=TOK"', b)
        self.assertIn("espn_s2", b)


class ConnectServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        os.environ["DATA_DIR"] = str(cls.tmp)
        os.environ.pop("CREDS_KEY", None)
        import server
        cls.S = importlib.reload(server)
        cls.S.SEND_ALERTS = False
        cls.S.AUTH_ON = False
        cls.S.AU = A.Auth(cls.tmp, home=cls.S.HOME)
        cls.S.EL = EL.Links(cls.tmp)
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
        return r, json.loads(data) if r.getheader("Content-Type", "").startswith("application/json") else data

    def account(self, name, team):
        tok, _ = self.S.AU.signup(self.S.AU.invite("jake", team), name, f"{name} password")
        return f"{A.COOKIE}={tok}"

    def test_page_is_served_signed_out(self):
        r, body = self.req("GET", "/connect/espn")
        self.assertEqual(r.status, 200)
        self.assertIn(b"Connect ESPN", body)
        self.assertEqual(self.req("GET", "/api/connect/espn")[0].status, 401)

    def test_connect_with_the_bookmark_token_then_pick_teams(self):
        self.account("sam", 5)
        tok = self.S.EL.token("sam")
        r, j = self.req("GET", f"/api/connect/espn?t={tok}")
        self.assertEqual((r.status, j["name"], j["linked"]), (200, "sam", False))
        self.assertTrue(j["bookmarklet"].startswith("javascript:"))
        answer = fan((5, 557638258, 4, 2027, "I'm Him"), (7, 42, 4, 2027, "Other"))
        with mock.patch.object(EL, "discover", side_effect=lambda s2, sw: EL.teams_from(answer)):
            r, j = self.req("POST", "/api/connect/espn", {"t": tok, "s2": S2, "swid": SWID})
            self.assertEqual(r.status, 200, j)
            self.assertEqual(len(j["teams"]), 2)
            self.assertEqual(self.S.EL.cookies_for("sam")["espn_s2"], S2)
            # a team this login doesn't own is ignored
            r, j = self.req("POST", "/api/connect/espn/teams", {"t": tok, "teams": [
                {"league": "42", "team": "7"}, {"league": "42", "team": "8"}, {"league": "557638258", "team": "5"}]})
            self.assertEqual(j["added"], 1)
        ts = A.teams_of(self.S.AU.users()["sam"])
        self.assertEqual(sorted((t["league"], t["team"]) for t in ts), [("42", "7"), ("557638258", "5")])

    def test_a_bad_login_is_not_saved(self):
        self.account("bob", 6)
        tok = self.S.EL.token("bob")
        with mock.patch.object(EL, "discover", side_effect=EL.LinkError("ESPN didn’t accept that sign-in.")):
            r, j = self.req("POST", "/api/connect/espn", {"t": tok, "s2": S2, "swid": SWID})
        self.assertEqual(r.status, 400)
        self.assertIsNone(self.S.EL.cookies_for("bob"))
        self.assertEqual(self.req("POST", "/api/connect/espn", {"t": "forged", "s2": S2, "swid": SWID})[0].status, 401)

    def test_friend_changes_use_their_own_login_and_team(self):
        pal = self.account("pal", 3)
        r, j = self.req("POST", "/api/espn", {"kind": "lineup"}, cookie=pal)
        self.assertEqual((r.status, j.get("connect")), (403, True))
        self.S.EL.save("pal", S2, SWID)
        seen = {}

        def run(cfg, req):
            seen.update(cfg)
            return {"ok": True, "verified": True, "msg": "done"}
        import espn_write as EW
        with mock.patch.object(EW, "run", side_effect=run), mock.patch.object(self.S, "request_refresh") as rf, \
                mock.patch.dict(os.environ, {"ESPN_S2": "OWNER", "SWID": "{OWNER}"}):
            r, j = self.req("POST", "/api/espn", {"kind": "lineup", "x": 1}, cookie=pal)
        self.assertTrue(j["ok"], j)
        self.assertEqual(seen["team"], 3)
        self.assertEqual(seen["cookies"], {"espn_s2": S2, "SWID": SWID})
        rf.assert_called_once()
        self.assertEqual(rf.call_args[0][3], 3)
        info = self.S.autopilot_info(self.S.AU.session(pal.split("=", 1)[1]), 3)
        self.assertTrue(info["can"])
        self.assertFalse(self.S.autopilot_info({"name": "nobody", "operator": False}, 4)["can"])
        self.assertTrue(self.S.autopilot_info({"name": "nobody", "operator": False}, 4)["connect"])

    def test_a_team_in_another_league_is_changed_in_that_league(self):
        ck = self.account("ola", 4)
        self.S.AU.add_teams("ola", [{"platform": "espn", "league": "42", "season": "2027", "team": "7"}])
        self.S.EL.save("ola", S2, SWID)
        seen = {}
        import espn_write as EW
        with mock.patch.object(EW, "run", side_effect=lambda cfg, req: seen.update(cfg) or {"ok": True}), \
                mock.patch.object(self.S, "request_refresh"):
            r, j = self.req("POST", "/api/espn", {"kind": "lineup", "y": 2}, cookie=ck)
        self.assertTrue(j["ok"], j)
        self.assertEqual((seen["league"], seen["team"], seen["season"]), ("42", 7, 2027))
        self.assertEqual(seen["cookies"]["SWID"], SWID)
        self.assertFalse(self.S.autopilot_info(self.S.AU.session(ck.split("=", 1)[1]), "42-7")["can"])

    def test_the_owner_looking_at_a_friends_team_never_uses_the_server_login(self):
        own = f"{A.COOKIE}={self.S.AU.login('jake', 'owner password')[0]}"
        self.S.AU.add_teams("jake", [{"platform": "espn", "league": self.S.HOME["league"], "season": "2027",
                                      "team": "9"}])
        import espn_write as EW
        with mock.patch.object(EW, "run") as run:
            r, j = self.req("POST", "/api/espn", {"kind": "lineup"}, cookie=own)
        self.assertEqual((r.status, j.get("connect")), (403, True))
        run.assert_not_called()
        self.S.AU.set_active("jake", f"espn:{self.S.HOME['league']}:1")
