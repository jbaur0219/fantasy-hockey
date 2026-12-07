"""Making changes in ESPN (espn_write.py): the request built from ESPN's own roster, refusals, and the read-back."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import espn_write as W

CFG = {"season": 2027, "league": "557638258", "team": 1, "cookies": {"espn_s2": "x", "SWID": "{ABC}"}}
COUNTS = {"3": 9, "4": 5, "6": 1, "5": 2, "7": 6, "8": 3}
FWD, DEF, G = [0, 1, 2, 3, 6, 7, 8], [4, 6, 7, 8], [5, 7, 8]


class FakeESPN:
    """ESPN's roster per day, changed by the POSTs the code sends (or not, to test the read-back)."""

    def __init__(self, days, now=63, apply=True, answer=(200, {"status": "EXECUTED"})):
        self.days, self.now, self.apply, self.answer, self.sent = days, now, apply, answer, []
        self.pool = {}                               # pid -> (name, onTeamId, status); anyone else is "New Guy", free
        self.refuse, self.extra_fa = {}, []          # view -> exception it raises; ids also in the free-agent list

    def get(self, url, cookies, params=None, headers=None):
        p = dict(params)
        if p.get("view") == "mStatus":
            return {"scoringPeriodId": self.now}
        if p.get("view") in self.refuse:
            raise self.refuse[p["view"]]
        if p.get("view") in ("kona_player_info", "kona_playercard"):
            import json as _j
            flt = _j.loads((headers or {})["x-fantasy-filter"])["players"]
            if "filterIds" in flt:
                ids = flt["filterIds"]["value"]
            else:                                    # the free-agent list
                ids = [i for i, v in self.pool.items() if v[2] in flt["filterStatus"]["value"]] + self.extra_fa
            return {"players": [{"id": i, "onTeamId": self.pool.get(i, ("New Guy", 0, "FREEAGENT"))[1],
                                 "status": self.pool.get(i, ("New Guy", 0, "FREEAGENT"))[2],
                                 "player": {"id": i, "fullName": self.pool.get(i, ("New Guy", 0, "FREEAGENT"))[0]}}
                                for i in ids]}
        if p.get("view") == "mSettings":
            return {"settings": {"rosterSettings": {"lineupSlotCounts": COUNTS}}}
        sp = p.get("scoringPeriodId")
        ents = [{"playerId": pid, "lineupSlotId": slot,
                 "playerPoolEntry": {"player": {"fullName": n, "eligibleSlots": el}}}
                for pid, (slot, n, el) in self.days.get(sp, {}).items()]
        return {"scoringPeriodId": self.now, "teams": [{"id": 1, "roster": {"entries": ents}}]}

    def post(self, cfg, body):
        self.sent.append(body)
        if self.apply and self.answer[0] < 400:
            day = self.days.setdefault(body["scoringPeriodId"], {})
            for it in body["items"]:
                if it["type"] == "LINEUP":
                    s, n, el = day[it["playerId"]]
                    day[it["playerId"]] = (it["toLineupSlotId"], n, el)
                elif it["type"] == "DROP" and body["type"] == "ROSTER":
                    for d in [d for d in self.days if d >= body["scoringPeriodId"]]:
                        self.days[d].pop(it["playerId"], None)
                elif it["type"] in ("ADD", "DROP") and body["type"] == "FREEAGENT":
                    for d in [d for d in self.days if d >= body["scoringPeriodId"]]:   # an add/drop holds from that day on
                        if it["type"] == "ADD":
                            self.days[d][it["playerId"]] = (7, "New Guy", FWD)
                        else:
                            self.days[d].pop(it["playerId"], None)
        return self.answer


def roster(**extra):
    d = {i: (3, f"F{i}", FWD) for i in range(1, 10)}
    d.update({i: (4, f"D{i}", DEF) for i in range(11, 16)})
    d[16] = (6, "Util", FWD)
    d[17], d[18] = (5, "G1", G), (5, "G2", G)
    d[20], d[21], d[22] = (7, "Borgen", DEF), (7, "Bench G", G), (7, "Bench F", FWD)
    d.update(extra)
    return d


def nosleep(_):
    pass


class LineupTest(unittest.TestCase):
    def test_swap_uses_the_benched_players_spot(self):
        E = FakeESPN({64: roster()})
        r = W.run(CFG, {"kind": "lineup", "sp": 64, "start": 20, "bench": 11}, E.get, E.post, nosleep)
        self.assertTrue(r["ok"] and r["verified"])
        b = E.sent[0]
        self.assertEqual((b["type"], b["scoringPeriodId"], b["teamId"], b["memberId"]), ("FUTURE_ROSTER", 64, 1, "{ABC}"))
        self.assertNotIn("skipTransactionCounting", b)
        self.assertEqual(b["items"], [
            {"playerId": 11, "type": "LINEUP", "fromLineupSlotId": 4, "toLineupSlotId": 7},
            {"playerId": 20, "type": "LINEUP", "fromLineupSlotId": 7, "toLineupSlotId": 4}])
        self.assertIn("Borgen is in your lineup", r["msg"])

    def test_today_is_roster(self):
        E = FakeESPN({63: roster()}, now=63)
        W.run(CFG, {"kind": "lineup", "sp": 63, "start": 20, "bench": 11}, E.get, E.post, nosleep)
        self.assertEqual((E.sent[0]["type"], E.sent[0]["scoringPeriodId"]), ("ROSTER", 63))

    def test_matches_espns_own_request(self):
        """The body ESPN's site built for the same Tuesday swap (captured 2026-11-30, request blocked)."""
        d = roster()
        d.update({5079: (7, "Spurgeon", DEF), 5080230: d.pop(11)})
        E = FakeESPN({64: d}, now=63)
        W.run(CFG, {"kind": "lineup", "sp": 64, "start": 5079, "bench": 5080230}, E.get, E.post, nosleep)
        b = E.sent[0]
        self.assertEqual({k: v for k, v in b.items() if k != "items"},
                         {"isLeagueManager": False, "teamId": 1, "type": "FUTURE_ROSTER", "memberId": "{ABC}",
                          "scoringPeriodId": 64, "executionType": "EXECUTE"})
        self.assertEqual(sorted(b["items"], key=lambda i: i["playerId"]), [
            {"playerId": 5079, "type": "LINEUP", "fromLineupSlotId": 7, "toLineupSlotId": 4},
            {"playerId": 5080230, "type": "LINEUP", "fromLineupSlotId": 4, "toLineupSlotId": 7}])

    def test_open_spot(self):
        d = roster()
        del d[18]                                    # one G spot open
        E = FakeESPN({63: d})
        r = W.run(CFG, {"kind": "lineup", "sp": 63, "start": 21, "spot": "G"}, E.get, E.post, nosleep)
        self.assertTrue(r["verified"])
        self.assertEqual(E.sent[0]["items"], [{"playerId": 21, "type": "LINEUP", "fromLineupSlotId": 7, "toLineupSlotId": 5}])

    def test_no_open_spot_is_refused_before_sending(self):
        E = FakeESPN({63: roster()})
        with self.assertRaises(W.WriteError):
            W.run(CFG, {"kind": "lineup", "sp": 63, "start": 21, "spot": "G"}, E.get, E.post, nosleep)
        self.assertEqual(E.sent, [])

    def test_ineligible_spot_is_refused(self):
        E = FakeESPN({63: roster()})
        with self.assertRaises(W.WriteError) as c:
            W.run(CFG, {"kind": "lineup", "sp": 63, "start": 20, "bench": 1}, E.get, E.post, nosleep)   # D into F spot
        self.assertIn("can't play", str(c.exception))
        self.assertEqual(E.sent, [])

    def test_already_set_is_refused(self):
        E = FakeESPN({63: roster()})
        with self.assertRaises(W.WriteError) as c:
            W.run(CFG, {"kind": "lineup", "sp": 63, "start": 11, "bench": 20}, E.get, E.post, nosleep)
        self.assertIn("already", str(c.exception))
        self.assertEqual(E.sent, [])

    def test_past_day_is_refused(self):
        E = FakeESPN({62: roster()}, now=63)
        with self.assertRaises(W.WriteError):
            W.run(CFG, {"kind": "lineup", "sp": 62, "start": 20, "bench": 11}, E.get, E.post, nosleep)
        self.assertEqual(E.sent, [])

    def test_espn_says_yes_but_read_back_disagrees(self):
        E = FakeESPN({63: roster()}, apply=False)
        r = W.run(CFG, {"kind": "lineup", "sp": 63, "start": 20, "bench": 11}, E.get, E.post, nosleep)
        self.assertTrue(r["ok"])
        self.assertFalse(r["verified"])
        self.assertIn("Check ESPN", r["msg"])

    def test_espn_error_is_plain_english(self):
        E = FakeESPN({63: roster()}, answer=(409, {"details": [{"message": "Lineup locked", "type": "TRAN_LINEUP_LOCKED"}]}))
        with self.assertRaises(W.WriteError) as c:
            W.run(CFG, {"kind": "lineup", "sp": 63, "start": 20, "bench": 11}, E.get, E.post, nosleep)
        self.assertIn("already started", str(c.exception))


class AddTest(unittest.TestCase):
    def test_add_and_drop(self):
        E = FakeESPN({63: roster(), 64: roster()})
        r = W.run(CFG, {"kind": "add", "add": 99, "drop": 22, "names": {"add": "New Guy", "drop": "Bench F"}}, E.get, E.post, nosleep)
        b = E.sent[0]
        self.assertEqual((b["type"], b["scoringPeriodId"]), ("FREEAGENT", 63))
        self.assertEqual(b["items"], [{"playerId": 99, "type": "ADD", "toTeamId": 1},
                                      {"playerId": 22, "type": "DROP", "fromTeamId": 1}])
        self.assertTrue(r["verified"])
        self.assertIn("Bench F is dropped", r["msg"])

    def test_ir_then_add(self):
        E = FakeESPN({63: roster(), 64: roster()})
        r = W.run(CFG, {"kind": "add", "add": 99, "ir": 5, "names": {"add": "New Guy"}}, E.get, E.post, nosleep)
        self.assertEqual([b["type"] for b in E.sent], ["ROSTER", "FREEAGENT"])          # IR move today: ROSTER
        self.assertEqual(E.sent[0]["items"], [{"playerId": 5, "type": "LINEUP", "fromLineupSlotId": 3, "toLineupSlotId": 8}])
        self.assertEqual(len(E.sent[1]["items"]), 1)
        self.assertTrue(r["msg"].startswith("F5 is in IR."))

    def test_ir_ok_but_add_fails_says_so(self):
        E = FakeESPN({63: roster(), 64: roster()})
        calls = []

        def post(cfg, body):
            calls.append(body)
            return (200, {"status": "EXECUTED"}) if body["type"] == "ROSTER" else (409, {"details": [{"type": "TRAN_ACQUISITION_LIMIT"}]})
        with self.assertRaises(W.WriteError) as c:
            W.run(CFG, {"kind": "add", "add": 99, "ir": 5, "names": {"add": "New Guy"}}, E.get, post, nosleep)
        self.assertIn("F5 is in IR, but the add didn't go through", str(c.exception))

    def test_drop_not_on_roster_is_refused(self):
        E = FakeESPN({63: roster(), 64: roster()})
        with self.assertRaises(W.WriteError):
            W.run(CFG, {"kind": "add", "add": 99, "drop": 555}, E.get, E.post, nosleep)
        self.assertEqual(E.sent, [])

    def test_adding_someone_you_have_is_refused(self):
        E = FakeESPN({63: roster(), 64: roster()})
        with self.assertRaises(W.WriteError):
            W.run(CFG, {"kind": "add", "add": 20, "drop": 22}, E.get, E.post, nosleep)

    def test_claim_is_a_waiver_transaction(self):
        import pending
        E = FakeESPN({63: roster(), 64: roster()}, answer=(200, {"status": "PENDING"}))
        E.pool[99] = ("New Guy", 0, "WAIVERS")
        old = pending.fetch
        pending.fetch = lambda cfg: {"transactions": [{"id": "t", "status": "PENDING", "type": "WAIVER", "teamId": 1,
                                                       "items": [{"type": "ADD", "playerId": 99, "toTeamId": 1}]}]}
        try:
            r = W.run(CFG, {"kind": "claim", "add": 99, "drop": 22, "names": {"add": "New Guy"}}, E.get, E.post, nosleep)
        finally:
            pending.fetch = old
        self.assertEqual((E.sent[0]["type"], E.sent[0]["bidAmount"]), ("WAIVER", 0))
        self.assertTrue(r["verified"])
        self.assertIn("claim is in", r["msg"])


class WrongPlayerTest(unittest.TestCase):
    """User, 2026-11-30 5:20 PM: "make sure this feature is perfect and no issues arise like picking up the wrong player".
    Every check refuses BEFORE anything is sent to ESPN."""

    def run_add(self, E, **kw):
        req = {"kind": "add", "add": 99, "drop": 22, "names": {"add": "Jiri Kulich", "drop": "Bench F"}}
        req.update(kw)
        with self.assertRaises(W.WriteError) as c:
            W.run(CFG, req, E.get, E.post, nosleep)
        self.assertEqual(E.sent, [])
        return str(c.exception)

    def test_add_id_is_someone_else(self):
        E = FakeESPN({63: roster(), 64: roster()})
        E.pool[99] = ("Connor Brown", 0, "FREEAGENT")
        self.assertIn("ESPN has Connor Brown", self.run_add(E))

    def test_drop_id_is_someone_else(self):
        E = FakeESPN({63: roster(), 64: roster()})
        E.pool[99] = ("Jiri Kulich", 0, "FREEAGENT")
        self.assertIn("ESPN has Bench F", self.run_add(E, names={"add": "Jiri Kulich", "drop": "Will Smith"}))

    def test_taken_by_another_team(self):
        E = FakeESPN({63: roster(), 64: roster()})
        E.pool[99] = ("Jiri Kulich", 4, "ONTEAM")
        self.assertIn("on another team", self.run_add(E))

    def test_on_waivers_needs_a_claim(self):
        E = FakeESPN({63: roster(), 64: roster()})
        E.pool[99] = ("Jiri Kulich", 0, "WAIVERS")
        self.assertIn("needs a claim", self.run_add(E))

    def test_claim_on_a_free_agent(self):
        E = FakeESPN({63: roster(), 64: roster()})
        E.pool[99] = ("Jiri Kulich", 0, "FREEAGENT")
        self.assertIn("no claim is needed", self.run_add(E, kind="claim"))

    def test_no_names_old_app_is_refused(self):
        E = FakeESPN({63: roster(), 64: roster()})
        self.assertIn("out of date", self.run_add(E, names={}))

    def test_accents_and_punctuation_still_match(self):
        r0 = roster(); r0[30] = (7, "Charle-Édouard D'Astous", DEF)
        E = FakeESPN({63: dict(r0), 64: dict(r0)})
        E.pool[99] = ("Brett Pesce", 0, "FREEAGENT")
        r = W.run(CFG, {"kind": "add", "add": 99, "drop": 30, "names": {"add": "Brett Pesce", "drop": "Charle-Edouard D'Astous"}},
                  E.get, E.post, nosleep)
        self.assertTrue(r["ok"])

    def test_lineup_names_checked(self):
        E = FakeESPN({64: roster()})
        with self.assertRaises(W.WriteError) as c:
            W.run(CFG, {"kind": "lineup", "sp": 64, "start": 20, "bench": 11, "names": {"start": "Spurgeon", "bench": "D11"}},
                  E.get, E.post, nosleep)
        self.assertIn("ESPN has Borgen", str(c.exception))
        self.assertEqual(E.sent, [])

    def test_read_back_needs_the_drop_gone(self):
        E = FakeESPN({63: roster(), 64: roster()})
        E.pool[99] = ("Jiri Kulich", 0, "FREEAGENT")
        real = E.post

        def half(cfg, body):                          # ESPN adds him but the drop doesn't happen
            day = E.days[63]; day[99] = (7, "Jiri Kulich", FWD); E.days[64][99] = (7, "Jiri Kulich", FWD)
            E.sent.append(body); return (200, {"status": "EXECUTED"})
        r = W.run(CFG, {"kind": "add", "add": 99, "drop": 22, "names": {"add": "Jiri Kulich", "drop": "Bench F"}},
                  E.get, half, nosleep)
        self.assertFalse(r["verified"])


class WeekLineupTest(unittest.TestCase):
    """User, 2026-11-30 5:29 PM: new players sat on the bench all week; "there needs to be a 'set lineup for the week'
    button". One request per day: all that day's changes in one transaction, checked against ESPN's roster that day."""

    def test_day_sends_all_changes_at_once(self):
        r0 = roster(); r0[23] = (7, "Kulich", FWD)
        E = FakeESPN({64: r0})
        r = W.run(CFG, {"kind": "day", "sp": 64, "moves": [{"start": 20, "bench": 11}, {"start": 23, "bench": 1}],
                        "names": {"20": "Borgen", "11": "D11", "23": "Kulich", "1": "F1"}}, E.get, E.post, nosleep)
        self.assertEqual(len(E.sent), 1)
        self.assertEqual(E.sent[0]["type"], "FUTURE_ROSTER")
        self.assertEqual(len(E.sent[0]["items"]), 4)
        self.assertTrue(r["verified"])
        self.assertEqual(E.days[64][23][0], 3)
        self.assertEqual(E.days[64][1][0], 7)

    def test_open_spot_then_swap(self):
        r0 = roster(); del r0[16]; r0[23] = (7, "Kulich", FWD)
        E = FakeESPN({64: r0})
        r = W.run(CFG, {"kind": "day", "sp": 64, "moves": [{"start": 23, "spot": "UTIL"}, {"start": 22, "bench": 2}]},
                  E.get, E.post, nosleep)
        self.assertTrue(r["verified"])
        self.assertEqual(E.days[64][23][0], 6)

    def test_wrong_name_sends_nothing(self):
        E = FakeESPN({64: roster()})
        with self.assertRaises(W.WriteError):
            W.run(CFG, {"kind": "day", "sp": 64, "moves": [{"start": 20, "bench": 11}], "names": {"20": "Will Smith"}},
                  E.get, E.post, nosleep)
        self.assertEqual(E.sent, [])

    def test_same_player_twice_is_refused_then_tried_one_by_one(self):
        E = FakeESPN({64: roster()})
        r = W.run(CFG, {"kind": "day", "sp": 64, "moves": [{"start": 20, "bench": 11}, {"start": 22, "bench": 11}]},
                  E.get, E.post, nosleep)
        self.assertEqual(len(E.sent), 1)                 # the first swap only; the second can't happen
        self.assertEqual(len(E.sent[0]["items"]), 2)
        self.assertEqual((r["made"], r["skipped"]), (1, 1))
        self.assertIn("1 no longer needed or possible", r["msg"])

    def test_espn_refuses_combined_falls_back(self):
        r0 = roster(); r0[23] = (7, "Kulich", FWD)
        E = FakeESPN({64: r0})
        real = E.post

        def post(cfg, body):
            if len(body["items"]) > 2:
                E.sent.append(body)
                return (400, {"messages": ["Invalid Input"]})
            return real(cfg, body)
        r = W.run(CFG, {"kind": "day", "sp": 64, "moves": [{"start": 20, "bench": 11}, {"start": 23, "bench": 1}]},
                  E.get, post, nosleep)
        self.assertEqual(len(E.sent), 3)
        self.assertTrue(r["verified"])

    def test_spot_filled_by_an_earlier_day_uses_an_idle_starter(self):
        """2026-12-07: Wednesday's plan put Robertson in the open UTIL, but Tuesday's changes (sent first) had already
        filled it in ESPN: "ESPN has no open UTIL spot for Jason Robertson that day". Now he goes in for a starter
        who isn't playing that day, and Pesce, already in by then, counts as done."""
        r0 = roster(); r0[23] = (7, "Jason Robertson", FWD); r0[24] = (4, "Pesce", DEF)
        r0[15] = (7, "D15", DEF)                         # D spots full: Pesce took one
        E = FakeESPN({65: r0})
        r = W.run(CFG, {"kind": "day", "sp": 65, "moves": [{"start": 23, "spot": "UTIL"}, {"start": 24, "spot": "D"}],
                        "idle": [5, 2], "names": {"23": "Jason Robertson", "24": "Pesce"}}, E.get, E.post, nosleep)
        self.assertTrue(r["ok"] and r["verified"])
        self.assertEqual((r["made"], r["skipped"]), (2, 0))
        self.assertEqual(E.days[65][23][0], 3)            # into F5's forward spot
        self.assertEqual(E.days[65][5][0], 7)
        self.assertEqual(len(E.sent), 1)

    def test_nothing_open_and_nobody_idle_is_refused_cleanly(self):
        r0 = roster(); r0[23] = (7, "Jason Robertson", FWD)
        E = FakeESPN({65: r0})
        with self.assertRaises(W.WriteError):
            W.run(CFG, {"kind": "day", "sp": 65, "moves": [{"start": 23, "spot": "UTIL"}]}, E.get, E.post, nosleep)
        self.assertEqual(E.sent, [])

    def test_idle_never_benches_a_player_in_a_spot_he_cannot_play(self):
        r0 = roster(); r0[23] = (7, "Jason Robertson", FWD)
        E = FakeESPN({65: r0})
        r = W.run(CFG, {"kind": "day", "sp": 65, "moves": [{"start": 23, "spot": "UTIL"}], "idle": [17, 11, 3]},
                  E.get, E.post, nosleep)
        self.assertEqual(E.days[65][17][0], 5)            # goalie: wrong spot for a forward
        self.assertEqual(E.days[65][11][0], 4)            # D spot: a forward can't play it
        self.assertEqual(E.days[65][3][0], 7)
        self.assertTrue(r["verified"])

    def test_past_day_refused(self):
        E = FakeESPN({62: roster()})
        with self.assertRaises(W.WriteError):
            W.run(CFG, {"kind": "day", "sp": 62, "moves": [{"start": 20, "bench": 11}]}, E.get, E.post, nosleep)


class RequestTest(unittest.TestCase):
    def test_bad_requests(self):
        for req in [None, {}, {"kind": "trade"}, {"kind": "lineup", "sp": 63, "start": 1},
                    {"kind": "lineup", "sp": "x", "start": 1, "bench": 2}, {"kind": "add", "add": 1},
                    {"kind": "add", "add": 1, "drop": 1}, {"kind": "lineup", "sp": 63, "start": 1, "spot": "QB"}]:
            with self.assertRaises(W.WriteError):
                W.check_request(req)


if __name__ == "__main__":
    unittest.main()


class ServerChangeTest(unittest.TestCase):
    def test_logged_rebuilt_and_not_sent_twice(self):
        import importlib, json, os, shutil, tempfile
        tmp = tempfile.mkdtemp()
        os.environ["DATA_DIR"] = tmp
        os.environ.setdefault("ESPN_S2", "x")
        os.environ.setdefault("SWID", "{ABC}")
        import server
        S = importlib.reload(server)
        builds, runs = [], []
        S.request_build = lambda reason, keep="", settle=True: builds.append(reason)
        old = W.run
        W.run = lambda cfg, req: runs.append(req) or {"ok": True, "verified": True, "msg": "done"}
        try:
            req = {"kind": "lineup", "sp": 63, "start": 20, "bench": 11}
            self.assertTrue(S.espn_change(req, "jake")["ok"])
            self.assertTrue(S.espn_change(req, "jake").get("repeat"))
            self.assertEqual(len(runs), 1)
            self.assertEqual(builds, ["espn change"])
            log = json.loads(Path(tmp, "espn_writes.json").read_text())
            self.assertEqual((log[0]["by"], log[0]["req"]), ("jake", req))
            W.run = lambda cfg, req: (_ for _ in ()).throw(W.WriteError("nope"))
            r = S.espn_change({"kind": "add", "add": 1, "drop": 2}, "jake")
            self.assertEqual(r, {"ok": False, "error": "nope"})
            self.assertEqual(builds, ["espn change"])
        finally:
            W.run = old
            shutil.rmtree(tmp, ignore_errors=True)


class HTTPErr(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = type("R", (), {"status_code": code})()


class ReadTroubleTest(unittest.TestCase):
    """2026-12-01: 'Couldn't reach ESPN (HTTPError)' on Move Necas to IR + add Kakko, twice. A read failed before
    anything was sent: hiccups are retried, the one-player read falls back, and the message names the check."""

    def fake(self):
        f = FakeESPN({63: {}})
        f.pool = {77: ("Kaapo Kakko", 0, "FREEAGENT"), 88: ("Taken Guy", 4, "ONTEAM")}
        return f

    def test_player_card_refused_falls_back_to_free_agent_list(self):
        f = self.fake()
        f.refuse = {"kona_playercard": HTTPErr(400)}
        calls = []
        def get(*a, **k):
            calls.append(dict(k["params"])["view"])
            if calls.count("kona_player_info") == 1 and dict(k["params"])["view"] == "kona_player_info":
                raise HTTPErr(400)
            return f.get(*a, **k)
        info = W.player_info(CFG, 77, get, sleep=lambda s: None)
        self.assertEqual(info, {"name": "Kaapo Kakko", "team": 0, "status": "FREEAGENT"})

    def test_not_in_free_agent_list_is_refused(self):
        f = self.fake()
        f.refuse = {"kona_playercard": HTTPErr(400)}
        f.extra_fa = []
        def get(*a, **k):
            import json as _j
            if "filterIds" in _j.loads(k["headers"]["x-fantasy-filter"])["players"]:
                raise HTTPErr(400)
            return f.get(*a, **k)
        with self.assertRaises(W.WriteError):
            W.player_info(CFG, 88, get, sleep=lambda s: None)

    def test_hiccup_is_retried(self):
        n = []
        def get(url, cookies, params=None, headers=None):
            n.append(1)
            if len(n) < 3:
                raise HTTPErr(503)
            return {"scoringPeriodId": 64}
        self.assertEqual(W._get(CFG, [("view", "mStatus")], get, sleep=lambda s: None), {"scoringPeriodId": 64})
        self.assertEqual(len(n), 3)

    def test_refusal_not_retried_and_message_names_the_check(self):
        n = []
        def get(url, cookies, params=None, headers=None):
            n.append(1)
            raise HTTPErr(400)
        with self.assertRaises(W.WriteError) as c:
            W._get(CFG, [("view", "mSettings")], get, what="your lineup spots", sleep=lambda s: None)
        self.assertEqual(len(n), 1)
        self.assertIn("your lineup spots", str(c.exception))
        self.assertIn("error 400", str(c.exception))


def _r(*kv):
    d = roster()
    d.update(dict(zip(kv[::2], kv[1::2])))
    return d


class ActivateTest(unittest.TestCase):
    """A player back from injury: drop one player, then move the returning one out of IR into his spot (2026-12-04)."""

    def test_drop_then_out_of_ir_into_the_spot(self):
        E = FakeESPN({67: _r(30, (8, "Zach Benson", FWD))}, now=67)
        r = W.run(CFG, {"kind": "activate", "back": 30, "drop": 9, "names": {"back": "Zach Benson", "drop": "F9"}},
                  E.get, E.post, nosleep)
        self.assertTrue(r["ok"] and r["verified"], r)
        self.assertEqual((E.sent[0]["type"], E.sent[0]["items"]),
                         ("ROSTER", [{"playerId": 9, "type": "DROP", "fromTeamId": 1}]))
        self.assertEqual((E.sent[1]["type"], E.sent[1]["items"]),
                         ("ROSTER", [{"playerId": 30, "type": "LINEUP", "fromLineupSlotId": 8, "toLineupSlotId": 3}]))
        self.assertIn("Zach Benson is in your lineup and F9 is dropped", r["msg"])

    def test_bench_drop_goes_to_bench(self):
        E = FakeESPN({67: _r(30, (8, "Zach Benson", FWD))}, now=67)
        W.run(CFG, {"kind": "activate", "back": 30, "drop": 20}, E.get, E.post, nosleep)
        self.assertEqual(E.sent[1]["items"][0]["toLineupSlotId"], 7)

    def test_refusals_send_nothing(self):
        E = FakeESPN({67: _r(30, (3, "Zach Benson", FWD), 31, (8, "Necas", FWD))}, now=67)
        for req in ({"back": 30, "drop": 9}, {"back": 31, "drop": 30, "names": {"drop": "Someone Else"}},
                    {"back": 31, "drop": 99}):
            with self.assertRaises(W.WriteError):
                W.run(CFG, dict(req, kind="activate"), E.get, E.post, nosleep)
        self.assertEqual(E.sent, [])
        with self.assertRaises(W.WriteError):
            W.check_request({"kind": "activate", "back": 5, "drop": 5})


class IrSwapTest(unittest.TestCase):
    def test_injured_and_healthy_trade_places(self):
        E = FakeESPN({67: _r(30, (8, "Zach Benson", FWD))}, now=67)
        r = W.run(CFG, {"kind": "activate", "back": 30, "swap": 4, "names": {"back": "Zach Benson", "swap": "F4"}},
                  E.get, E.post, nosleep)
        self.assertTrue(r["ok"] and r["verified"], r)
        self.assertEqual(len(E.sent), 1)
        self.assertEqual((E.sent[0]["type"], E.sent[0]["items"]), ("ROSTER", [
            {"playerId": 4, "type": "LINEUP", "fromLineupSlotId": 3, "toLineupSlotId": 8},
            {"playerId": 30, "type": "LINEUP", "fromLineupSlotId": 8, "toLineupSlotId": 3}]))
        with self.assertRaises(W.WriteError):
            W.check_request({"kind": "activate", "back": 30, "swap": 4, "drop": 5})


class OpenSpotTest(unittest.TestCase):
    def test_out_of_ir_to_bench_no_drop(self):
        E = FakeESPN({67: _r(30, (8, "Zach Benson", FWD))}, now=67)
        r = W.run(CFG, {"kind": "activate", "back": 30, "open": True, "names": {"back": "Zach Benson"}},
                  E.get, E.post, nosleep)
        self.assertTrue(r["ok"] and r["verified"], r)
        self.assertEqual((E.sent[0]["type"], E.sent[0]["items"]), ("ROSTER", [
            {"playerId": 30, "type": "LINEUP", "fromLineupSlotId": 8, "toLineupSlotId": 7}]))
        for bad in ({"open": True, "drop": 9}, {"open": True, "swap": 4}, {}):
            with self.assertRaises(W.WriteError):
                W.check_request(dict(bad, kind="activate", back=30))


class DropShapeTest(unittest.TestCase):
    def test_falls_back_when_espn_refuses_and_remembers(self):
        import tempfile, os
        W.DROP_SHAPE_FILE = os.path.join(tempfile.mkdtemp(), "shape.txt")
        try:
            E = FakeESPN({67: _r(30, (8, "Zach Benson", FWD))}, now=67)
            real = E.post
            def post(cfg, b):
                if b["type"] == "ROSTER" and len(b["items"]) == 1 and b["items"][0]["type"] == "DROP":
                    E.sent.append(b)
                    return 400, {"messages": ["no"]}
                return real(cfg, b)
            r = W.run(CFG, {"kind": "activate", "back": 30, "drop": 9}, E.get, post, nosleep)
            self.assertTrue(r["ok"] and r["verified"], r)
            self.assertEqual(open(W.DROP_SHAPE_FILE).read(), "roster-both")
            self.assertEqual(W._drop_shape(), "roster-both")
        finally:
            W.DROP_SHAPE_FILE = None

    def test_all_refused_changes_nothing(self):
        E = FakeESPN({67: _r(30, (8, "Zach Benson", FWD))}, now=67, answer=(400, {"messages": ["no"]}))
        with self.assertRaises(W.WriteError) as c:
            W.run(CFG, {"kind": "activate", "back": 30, "drop": 9}, E.get, E.post, nosleep)
        self.assertIn("nothing was changed", str(c.exception))
