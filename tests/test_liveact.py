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


NHL_IDS = {1: (8001, "Nikita", "Kucherov", "TBL"), 2: (8002, "Brayden", "Point", "TBL"),
           11: (8011, "Auston", "Matthews", "TOR")}
NHL_TEAM = {"TBL": 14, "TOR": 10, "ANA": 24, "LAK": 26}
STATE = {"pre": "FUT", "in": "LIVE", "post": "OFF"}


def game(st, per=1, left="20:00", tor=0, tbl=0, start=None, home="TBL", away="TOR", gid="e1", last="REG"):
    """One game from the NHL's /v1/score/<date>."""
    g = {"id": gid, "gameState": STATE[st],
         "startTimeUTC": datetime.fromtimestamp((start or ms(19)) / 1000, ET).astimezone().isoformat(),
         "homeTeam": {"abbrev": home, "score": tbl}, "awayTeam": {"abbrev": away, "score": tor}}
    if st != "pre":
        g.update(periodDescriptor={"number": per, "periodType": "REG"},
                 clock={"timeRemaining": left, "inIntermission": False}, gameOutcome={"lastPeriodType": last})
    return g


def nhl_box(goals=1, assists=0, shots=3, matthews_goals=0):
    def sk(n, g, a, s):
        return {"playerId": NHL_IDS[n][0], "name": {"default": NHL_IDS[n][1][0] + ". " + NHL_IDS[n][2]},
                "goals": g, "assists": a, "sog": s, "hits": 0, "blockedShots": 0, "pim": 0, "plusMinus": 0}
    return {"playerByGameStats": {"homeTeam": {"forwards": [sk(1, goals, assists, shots), sk(2, 0, 1, 2)]},
                                  "awayTeam": {"forwards": [sk(11, matthews_goals, 0, 4)]}}}


def nhl_pbp(goals=1, pp=False):
    plays = [{"eventId": 100 + i, "typeDescKey": "goal", "periodDescriptor": {"number": 2, "periodType": "REG"},
              "situationCode": "1451" if pp else "1551",
              "details": {"eventOwnerTeamId": 14, "scoringPlayerId": 8001}} for i in range(goals)]
    return {"homeTeam": {"id": 14, "abbrev": "TBL"}, "awayTeam": {"id": 10, "abbrev": "TOR"}, "plays": plays,
            "rosterSpots": [{"playerId": v[0], "teamId": NHL_TEAM[v[3]], "firstName": {"default": v[1]},
                             "lastName": {"default": v[2]}} for v in NHL_IDS.values()]}


def nhl(feed):
    """A fake reader of the NHL feed: feed = {"games": [...], "box": ..., "pbp": ...}."""
    def get(url):
        if "/score/" in url:
            return {"games": feed["games"]}
        return feed["box"] if url.endswith("/boxscore") else feed["pbp"]
    return get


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
    feed = {"games": [game("pre")], "box": nhl_box(goals=0, shots=0), "pbp": nhl_pbp(goals=0)}
    live, phone = runner(tmp_path, clock, nhl(feed))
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
    feed.update(games=[game("in", 1, "5:00")], box=nhl_box(goals=0, shots=1))
    live.tick()
    assert phone.sent[-1][1] == "update" and phone.sent[-1][2] == 5
    cs = phone.sent[-1][3]["aps"]["content-state"]
    assert cs["st"] == "live" and cs["tm"] == 1.3          # Kucherov 1 shot; Point an assist + 2 shots: by name, not NHL id
    assert cs["pl"][0]["t"] == "P1 5:00"
    n = len(phone.sent)

    clock[0] += 60                                # nothing changed: nothing sent
    live.tick()
    assert len(phone.sent) == n

    clock[0] += 60                                # Kucherov scores on the power play: the screen lights up
    feed.update(games=[game("in", 2, "2:00", tbl=1)], box=nhl_box(goals=1, shots=2), pbp=nhl_pbp(goals=1, pp=True))
    live.tick()
    tok, ev, prio, body = phone.sent[-1]
    assert (tok, ev, prio) == ("cd" * 32, "update", 10)
    assert body["aps"]["alert"]["title"] == "Goal · Kucherov"
    assert body["aps"]["content-state"]["goal"] == {"n": "Kucherov", "p": 2.5}

    clock[0] += L.GOAL_S + 5                      # the banner clears by itself
    live.tick()
    assert "goal" not in phone.sent[-1][3]["aps"]["content-state"]

    clock[0] = ms(23, 50) / 1000                  # every game final: it ends and stays up 30 minutes
    feed.update(games=[game("post", 3, "00:00", tbl=1),
                       game("post", 3, "00:00", start=ms(22), home="ANA", away="LAK", gid="e2")])
    live.tick()
    assert phone.sent[-1][1] == "end"
    assert phone.sent[-1][3]["aps"]["dismissal-date"] == int(clock[0] + L.END_AFTER_S)
    n = len(phone.sent)
    clock[0] += 120
    live.tick()
    assert len(phone.sent) == n                   # ended for tonight


def test_goals_from_before_it_started_are_never_replayed(tmp_path):
    clock = [ms(20) / 1000]
    feed = {"games": [game("in", 2, "10:00", tbl=1)], "box": nhl_box(goals=1), "pbp": nhl_pbp(goals=1)}
    live, phone = runner(tmp_path, clock, nhl(feed))
    live.save_token("", None, "start", "ab" * 32, "sandbox")
    live.tick()
    live.save_token("", None, "update", "cd" * 32, "sandbox", "a")
    clock[0] += 60
    live.tick()
    assert all("alert" not in s[3]["aps"] for s in phone.sent if s[1] == "update")


def test_dead_tokens_are_forgotten(tmp_path):
    clock = [ms(18, 55) / 1000]
    live = L.Live(tmp_path, lambda team: data(), lambda *a: {"ok": False, "code": 410, "dead": True},
                  lambda url: {"games": []}, log=lambda m: None, now=lambda: clock[0])
    live.save_token("jack", None, "start", "ab" * 32, "production")
    live.tick()
    assert json.loads((tmp_path / "live_tokens.json").read_text())["jack"]["start"] == {}


def test_no_starters_tonight_means_nothing_happens(tmp_path):
    D = data()
    D["sb"]["ws"] = {}
    calls = []
    live = L.Live(tmp_path, lambda team: D, lambda *a: calls.append(a) or {"ok": True},
                  lambda url: calls.append(url) or {"games": []}, log=lambda m: None, now=lambda: ms(20) / 1000)
    live.save_token("jack", None, "start", "ab" * 32, "production")
    live.tick()
    assert calls == []                            # not even a read of ESPN


def test_nhl_feed_reads_like_espn():
    ev = L.nhl_events({"games": [game("in", 2, "12:41"), game("post", 4, "00:00", tbl=3, tor=2, gid="e2", last="OT"),
                                 dict(game("in", 2, "00:00"), clock={"timeRemaining": "00:00", "inIntermission": True})]})
    assert [L.short_det(e["det"]) for e in ev] == ["P2 12:41", "Final", "End P2"]
    assert ev[1]["h"]["w"] and len(ev[1]["h"]["ls"]) == 4         # overtime: the loser's goalie gets the OT point


def test_power_play_short_handed_and_empty_net_from_the_situation():
    assert L._strength_id("1451", True) == ("702", False)       # home 5 on 4
    assert L._strength_id("1541", True) == ("703", False)       # home 4 on 5
    assert L._strength_id("0651", False) == ("701", False)      # away pulled its goalie: even, not a power play
    assert L._strength_id("1560", False) == ("701", True)       # away scores into the empty net, 5 on 5


def test_nhl_box_score_counts_faceoffs_and_skips_the_unused_backup():
    box = nhl_box(goals=0, shots=0)
    box["playerByGameStats"]["homeTeam"]["goalies"] = [
        {"playerId": 9001, "goalsAgainst": 2, "saves": 25, "shotsAgainst": 27, "toi": "60:00"},
        {"playerId": 9002, "goalsAgainst": 0, "saves": 0, "shotsAgainst": 0, "toi": "00:00"}]
    pbp = nhl_pbp(goals=0)
    pbp["plays"] = [{"typeDescKey": "faceoff", "details": {"winningPlayerId": 8002, "losingPlayerId": 8011}}] * 3
    sm = L.nhl_summary(box, pbp)
    home = sm["boxscore"]["players"][0]["statistics"]
    point = next(a for a in home[0]["athletes"] if a["athlete"]["id"] == 8002)
    assert point["stats"][home[0]["keys"].index("faceoffsWon")] == "3"
    assert [a["athlete"]["id"] for a in home[1]["athletes"]] == [9001]


def test_players_are_matched_by_team_and_name():
    D = data()
    D["teams"][1]["players"].append(player(13, "Mitch Marner", "TOR"))
    who = {8001: ["TBL", "Nikita", "Kučerov"], 8011: ["TOR", "Auston", "Matthews"], 8099: ["TBL", "Other", "Guy"],
           8013: ["TOR", "", "Marner"]}
    m = L.id_map(D, {k: v for k, v in who.items()})
    assert m == {8011: 11, 8013: 13}            # accents differ in spelling: no match is safer than a wrong one


def test_it_comes_back_after_an_app_update_ends_it(tmp_path):
    clock = [ms(19, 30) / 1000]
    feed = {"games": [game("in", 1, "5:00")], "box": nhl_box(goals=0, shots=1), "pbp": nhl_pbp(goals=0)}
    live, phone = runner(tmp_path, clock, nhl(feed))
    live.save_token("jack", None, "start", "ab" * 32, "production")
    live.tick()
    assert [s[1] for s in phone.sent] == ["start"]
    live.save_token("jack", None, "update", "cd" * 32, "production", "act-1")

    clock[0] += 600                               # opening the app: start token again, and the running one's token
    live.save_token("jack", None, "start", "ab" * 32, "production")
    live.save_token("jack", None, "update", "cd" * 32, "production", "act-1")
    clock[0] += 120
    live.tick()
    assert [s[1] for s in phone.sent].count("start") == 1      # still running: left alone

    clock[0] += 600                               # the app updates (iOS ends the activity) and is opened
    live.save_token("jack", None, "start", "ef" * 32, "production")
    clock[0] += 30
    live.tick()
    assert [s[1] for s in phone.sent].count("start") == 1      # give the phone a moment to send a running one
    clock[0] += 90
    live.tick()
    assert [s[1] for s in phone.sent].count("start") == 2      # nothing running: it starts again
    assert phone.sent[-1][3]["aps"]["alert"]["title"] == "Your night is on"
    live.save_token("jack", None, "update", "12" * 32, "production", "act-2")
    clock[0] += 300
    feed.update(box=nhl_box(goals=0, shots=2))
    live.tick()
    assert phone.sent[-1][0] == "12" * 32         # updates go to the new one only


def test_start_now_from_settings(tmp_path):
    clock = [ms(19, 30) / 1000]
    feed = {"games": [game("in", 1, "5:00")], "box": nhl_box(goals=0, shots=1), "pbp": nhl_pbp(goals=0)}
    live, phone = runner(tmp_path, clock, nhl(feed))
    live.save_token("jack", None, "start", "ab" * 32, "production")
    live.tick()
    live.restart("jack")
    clock[0] += 60
    live.tick()
    assert [s[1] for s in phone.sent] == ["start", "start"]


def test_settings_switch_and_status(tmp_path):
    clock = [ms(17) / 1000]
    feed = {"games": [game("pre")], "box": nhl_box(goals=0, shots=0), "pbp": nhl_pbp(goals=0)}
    live, phone = runner(tmp_path, clock, nhl(feed))
    assert live.status("jack")["state"] == "setup"              # no iPhone has handed over a token yet
    live.save_token("jack", None, "start", "ab" * 32, "production")
    s = live.status("jack")
    assert s["state"] == "soon" and s["at"] == ms(18, 50) and s["on"] and s["phone"]
    clock[0] = ms(19, 30) / 1000
    feed.update(games=[game("in", 1, "5:00")])
    live.tick()
    live.save_token("jack", None, "update", "cd" * 32, "production", "act-1")
    assert live.status("jack")["state"] == "live"
    live.set_on("jack", False)                    # off: it ends right away and stays off
    clock[0] += 30
    live.tick()
    assert phone.sent[-1][1] == "end" and phone.sent[-1][3]["aps"]["dismissal-date"] == int(clock[0])
    assert live.status("jack")["state"] == "off"
    n = len(phone.sent)
    clock[0] += 60
    live.tick()
    assert len(phone.sent) == n
    live.set_on("jack", True)                     # back on: it starts again tonight
    clock[0] += 30
    live.tick()
    assert phone.sent[-1][1] == "start"
