"""A player added from the app goes into the lineup by itself (user, 2026-12-15: "if I'm making the moves obviously I
want to start them"): server.pickups_now starts only the new players, on the days they play, after the next build."""
import importlib
import json
import sys

from test_autopilot import NOW, ROOT, league, player

import autopilot as AP


def roster(new_slot="BN"):
    # player 2 has no game today; 9 (just added) and 10 (on the bench before) both do
    return [player(1, "F", "F", "A", 2.0), player(2, "F", "F", "B", 1.0), player(3, "F", "F", "A", 1.5),
            player(4, "D", "D", "A", 1.0), player(5, "D", "D", "A", 1.0), player(6, "F", "UTIL", "A", 1.0),
            player(7, "G", "G", "A", 3.0), player(8, "G", "G", "A", 3.0), player(9, "F", new_slot, "A", 1.8)]


def test_day_plan_only_starts_the_new_player():
    D = league(roster(), {"A": NOW + 3600e3, "B": None})
    req = AP.day_plan(D, 1, NOW, {9})
    assert req["moves"] == [{"start": 9, "bench": 2, "spot": None}] and "autopilot" not in req
    assert AP.day_plan(D, 1, NOW, {123}) is None          # someone else: left to the To do list
    assert AP.plan(D, NOW)["autopilot"]                    # Autopilot's own plan is unchanged


def test_on_roster():
    D = league(roster(), {"A": NOW + 3600e3})
    assert AP.on_roster(D, 9) and not AP.on_roster(D, 99)
    D["sb"]["xp"] = {"1": [player(99, "F", "BN", "A", 1.0)]}   # joins tomorrow (added after today's lock)
    assert AP.on_roster(D, 99)


def test_server_starts_new_pickups_once(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    import server
    S = importlib.reload(server)
    site = tmp_path / "sites" / "1"
    site.mkdir(parents=True)
    (site / "data.json").write_text(json.dumps(league(roster(), {"A": NOW + 3600e3, "B": None})))
    (tmp_path / "live").symlink_to(site)
    sent = []
    monkeypatch.setattr(S, "espn_change", lambda req, who, team=None, cookies=None: sent.append((req, who)) or {"ok": True, "msg": "1 change made."})
    monkeypatch.setattr(S.time, "time", lambda: NOW / 1000)
    S.pickups_now("morning")
    assert sent == []                                     # nothing added from the app: nothing moves
    S.pickup_save({"kind": "add", "add": 9}, "jack")
    S.pickup_save({"kind": "add", "add": 55}, "jack")     # not on ESPN's roster yet: waits for a later build
    S.pickups_now("espn change")
    assert len(sent) == 1 and sent[0][1] == "new pickup" and sent[0][0]["moves"] == [{"start": 9, "bench": 2, "spot": None}]
    S.pickups_now("espn change")                          # the build that change starts doesn't send it again
    assert len(sent) == 1
    assert [r["id"] for r in json.loads((tmp_path / S.PICKUPS).read_text())] == [55]
    monkeypatch.setattr(S.time, "time", lambda: NOW / 1000 + S.PICKUP_WAIT_S + 1)
    S.pickups_now("later")                                 # gives up after a while
    assert json.loads((tmp_path / S.PICKUPS).read_text()) == []
