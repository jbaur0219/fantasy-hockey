"""The live matchup on the iPhone Lock Screen (liveact.py): numbers match the app's rules, and it starts, updates,
lights up on a goal and ends on its own."""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import liveact as L  # noqa: E402

ET = L.ET
DAY = "2026-12-17"


def ms(h, m=0):
    return int(datetime(2026, 12, 17, h, m, tzinfo=ET).timestamp() * 1000)


def player(pid, n, tm, slot="F", grp="F", out=2.0, inj="ACTIVE"):
    return {"id": pid, "n": n, "tm": tm, "slot": slot, "grp": grp, "out": out, "inj": inj}


def data():
    mine = [player(1, "Nikita Kucherov", "TBL", out=3.1), player(2, "Brayden Point", "TBL", out=2.4),
            player(3, "Kevin Fiala", "LAK", out=2.0), player(4, "Bench Guy", "TBL", slot="BN"),
            player(5, "Hurt Guy", "TBL", inj="OUT")]
    theirs = [player(11, "Auston Matthews", "TOR", out=3.0), player(12, "Idle Guy", "CHI")]
    tbl = [[ms(19), "TOR", 1]] * 7
    return {
        "scoring": {"13": 2.0, "14": 1.0, "29": 0.1, "6": 0.2, "4": -2.0, "1": 4.0, "38": 0.5, "39": 0.5},
        "matchup": {"me_now": 80.0, "opp_now": 70.0, "proj_me": 120.0, "proj_opp": 110.0, "p_win": 0.6, "sd": 18.0,
                    "opp_id": 2, "opp_name": "Your Mom's Aho"},
        "teams": [{"id": 1, "name": "Baur's Bruisers", "hue": 214, "me": True, "players": mine},
                  {"id": 2, "name": "Your Mom's Aho", "hue": 356, "players": theirs}],
        "mine": mine,
        "clock": {"built": ms(12)},
        "gameplan": {"mp": 10},
        "sb": {"dates": ["2026-12-14", "2026-12-15", "2026-12-16", DAY, "2026-12-18", "2026-12-19", "2026-12-20"],
               "today": 3, "games": [{"a": 1, "b": 2, "as": 80.0, "bs": 70.0, "ad": [20, 20, 20, 0, 0, 0, 0],
                                      "bd": [20, 20, 20, 0, 0, 0, 0]}],
               "ws": {"TBL": tbl, "TOR": tbl, "LAK": [[ms(22), "ANA", 0]] * 7, "CHI": [None] * 7},
               "pt": {}, "fl": {}, "fa": {}},
    }


def event(st, det="", tor=0, tbl=0, start=None, home="TB", away="TOR"):
    return {"id": "e1", "date": datetime.fromtimestamp((start or ms(19)) / 1000, ET).isoformat(),
            "status": {"type": {"state": st, "shortDetail": det}},
            "competitions": [{"competitors": [
                {"homeAway": "home", "score": str(tbl), "winner": st == "post" and tbl > tor,
                 "team": {"abbreviation": home}, "linescores": [{"value": 1}] * 3},
                {"homeAway": "away", "score": str(tor), "winner": st == "post" and tor > tbl,
                 "team": {"abbreviation": away}, "linescores": [{"value": 0}] * 3}]}]}


def summary(goals=1, assists=0, shots=3, pp=False, matthews_goals=0):
    sk = ["goals", "assists", "shotsTotal"]
    plays = []
    for i in range(goals):
        plays.append({"id": f"g{i}", "scoringPlay": True, "period": {"number": 2}, "team": {"id": "20"},
                      "strength": {"id": "702" if pp else "701"},
                      "participants": [{"athlete": {"id": "1"}, "type": "scorer"}]})
    return {"boxscore": {"players": [
        {"team": {"abbreviation": "TB"}, "statistics": [{"name": "forwards", "keys": sk, "athletes": [
            {"athlete": {"id": "1"}, "stats": [str(goals), str(assists), str(shots)]},
            {"athlete": {"id": "2"}, "stats": ["0", "1", "2"]}]}]},
        {"team": {"abbreviation": "TOR"}, "statistics": [{"name": "forwards", "keys": sk, "athletes": [
            {"athlete": {"id": "11"}, "stats": [str(matthews_goals), "0", "4"]}]}]}]},
        "plays": plays}


def test_box_points_use_league_scoring_and_power_play_points():
    D = data()
    e = L.parse_events({"events": [event("in", "12:41 - 2nd")]})[0]
    pts = L.box_points(D, e, summary(goals=1, shots=3, pp=True))
    assert pts[1] == 2.0 + 0.3 + 0.5          # goal, 3 shots, a power-play point
    assert pts[2] == 1.0 + 0.2


def test_short_game_line():
    assert L.short_det("12:41 - 2nd") == "P2 12:41"
    assert L.short_det("End of 1st") == "End P1"
    assert L.short_det("Final/OT") == "Final"


def test_before_puck_drop_shows_projections_and_first_puck():
    D = data()
    cs = L.content(D, [], {}, ms(18, 52))
    assert cs["st"] == "pre" and cs["live"] == 0
    assert cs["left"] == 3                       # Kucherov, Point, Fiala; not the bench or the injured player
    assert [p["n"] for p in cs["pl"]] == ["Kucherov", "Point", "Fiala"]
    assert cs["pl"][0] == {"n": "Kucherov", "p": 3.1, "s": "pre", "t": "7 PM"}
    assert (cs["me"], cs["op"], cs["pw"]) == (80.0, 70.0, 60)


def test_live_score_moves_like_the_app():
    D = data()
    evs = L.parse_events({"events": [event("in", "12:41 - 2nd", tbl=1)]})
    pts = L.box_points(D, evs[0], summary(goals=1, shots=3, matthews_goals=1))
    cs = L.content(D, evs, pts, ms(20))
    assert cs["st"] == "live" and cs["live"] == 2 and cs["left"] == 1
    assert cs["tm"] == 2.3 + 1.2
    assert cs["me"] == round(80 + 3.5, 1) and cs["op"] == round(70 + 2.4, 1)
    assert cs["pl"][0]["n"] == "Kucherov" and cs["pl"][0]["t"] == "P2 12:41" and cs["pl"][0]["s"] == "live"
    assert cs["pl"][-1]["s"] == "pre"            # Fiala's late game comes after the live ones


def test_attributes_use_team_colors_and_initials():
    a = L.attributes(data())
    assert a["mi"] == "BB" and a["oi"] == "YM" and a["mh"] == 214 and a["oh"] == 356
    assert a["wk"] == "Week 10 · Day 4 of 7"


def test_close_team_colors_are_split_apart():
    assert L.pair_hues({"hue": 210}, {"hue": 220}) == (210, 10)


class Phone:
    def __init__(self):
        self.sent = []

    def __call__(self, tok, env, body, prio):
        self.sent.append((tok, body["aps"]["event"], prio, body))
        return {"ok": True, "code": 200}


def runner(tmp_path, clock, espn, D=None):
    phone = Phone()
    live = L.Live(tmp_path, lambda team: D or data(), phone, lambda url: espn(url), log=lambda m: None,
                  now=lambda: clock[0])
    return live, phone


def test_a_whole_night_start_goal_and_end(tmp_path):
    clock = [ms(17) / 1000]
    feed = {"sb": {"events": [event("pre")]}, "sum": summary(goals=0, shots=0)}
    espn = lambda url: feed["sb"] if "scoreboard" in url else feed["sum"]  # noqa: E731
    live, phone = runner(tmp_path, clock, espn)
    assert live.save_token("jack", None, "start", "ab" * 32, "production")
    assert not live.save_token("jack", None, "start", "not a token", "production")

    live.tick()                                   # 5 PM: too early
    assert phone.sent == []

    clock[0] = ms(18, 51) / 1000                  # 10 minutes before the first puck: it starts
    live.tick()
    assert [s[1] for s in phone.sent] == ["start"]
    aps = phone.sent[0][3]["aps"]
    assert aps["attributes-type"] == "RyftMatchAttributes" and aps["alert"]["title"] == "Your night is on"
    assert aps["content-state"]["st"] == "pre"

    live.save_token("jack", None, "update", "cd" * 32, "production", "act-1")   # the phone hands back its update token
    clock[0] = ms(19, 30) / 1000
    feed.update(sb={"events": [event("in", "5:00 - 1st")]}, sum=summary(goals=0, shots=1))
    live.tick()
    assert phone.sent[-1][1] == "update" and phone.sent[-1][2] == 5
    n = len(phone.sent)

    clock[0] += 60                                # nothing changed: nothing sent
    live.tick()
    assert len(phone.sent) == n

    clock[0] += 60                                # Kucherov scores on the power play: the screen lights up
    feed.update(sb={"events": [event("in", "2:00 - 2nd", tbl=1)]}, sum=summary(goals=1, shots=2, pp=True))
    live.tick()
    tok, ev, prio, body = phone.sent[-1]
    assert (tok, ev, prio) == ("cd" * 32, "update", 10)
    assert body["aps"]["alert"]["title"] == "Goal · Kucherov"
    assert body["aps"]["content-state"]["goal"] == {"n": "Kucherov", "p": 2.5}

    clock[0] += L.GOAL_S + 5                      # the banner clears by itself
    live.tick()
    assert "goal" not in phone.sent[-1][3]["aps"]["content-state"]

    clock[0] = ms(23, 50) / 1000                  # every game final: it ends and stays up 30 minutes
    feed.update(sb={"events": [event("post", "Final", tbl=1),
                               dict(event("post", "Final", start=ms(22), home="ANA", away="LA"), id="e2")]})
    live.tick()
    assert phone.sent[-1][1] == "end"
    assert phone.sent[-1][3]["aps"]["dismissal-date"] == int(clock[0] + L.END_AFTER_S)
    n = len(phone.sent)
    clock[0] += 120
    live.tick()
    assert len(phone.sent) == n                   # ended for tonight


def test_goals_from_before_it_started_are_never_replayed(tmp_path):
    clock = [ms(20) / 1000]
    feed = {"sb": {"events": [event("in", "10:00 - 2nd", tbl=1)]}, "sum": summary(goals=1)}
    live, phone = runner(tmp_path, clock, lambda url: feed["sb"] if "scoreboard" in url else feed["sum"])
    live.save_token("", None, "start", "ab" * 32, "sandbox")
    live.tick()
    live.save_token("", None, "update", "cd" * 32, "sandbox", "a")
    clock[0] += 60
    live.tick()
    assert all("alert" not in s[3]["aps"] for s in phone.sent if s[1] == "update")


def test_dead_tokens_are_forgotten(tmp_path):
    clock = [ms(18, 55) / 1000]
    live = L.Live(tmp_path, lambda team: data(), lambda *a: {"ok": False, "code": 410, "dead": True},
                  lambda url: {"events": []}, log=lambda m: None, now=lambda: clock[0])
    live.save_token("jack", None, "start", "ab" * 32, "production")
    live.tick()
    assert json.loads((tmp_path / "live_tokens.json").read_text())["jack"]["start"] == {}


def test_no_starters_tonight_means_nothing_happens(tmp_path):
    D = data()
    D["sb"]["ws"] = {}
    calls = []
    live = L.Live(tmp_path, lambda team: D, lambda *a: calls.append(a) or {"ok": True},
                  lambda url: calls.append(url) or {"events": []}, log=lambda m: None, now=lambda: ms(20) / 1000)
    live.save_token("jack", None, "start", "ab" * 32, "production")
    live.tick()
    assert calls == []                            # not even a read of ESPN
