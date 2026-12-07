"""Weekly recap: score, result, MVP from ESPN's per-matchup totals, the move that won it, when it shows."""
import json

import recap as RCP

SEASON = 2027


def _pl(pid, name, pts, pos=3, team=1):
    return {"playerId": pid, "lineupSlotId": 0,
            "playerPoolEntry": {"appliedStatTotal": pts, "player": {"id": pid, "fullName": name, "defaultPositionId": pos,
                                                                     "proTeamId": team, "stats": []}}}


def _league(mp=9, me_pts=112.4, op_pts=98.1, winner="HOME", with_roster=True):
    home = {"teamId": 1, "totalPoints": me_pts, "pointsByScoringPeriod": {"56": 10, "62": 12}}
    away = {"teamId": 3, "totalPoints": op_pts, "pointsByScoringPeriod": {"56": 9}}
    if with_roster:
        home["rosterForMatchupPeriod"] = {"appliedStatTotal": me_pts, "entries": [
            _pl(10, "Jason Robertson", 18.6), _pl(11, "Lane Hutson", 16.0), _pl(1, "Jiri Kulich", 15.2),
            _pl(3, "A Guy", 0.5), _pl(12, "Dropped Guy", 3.0)]}
        away["rosterForMatchupPeriod"] = {"appliedStatTotal": op_pts, "entries": [
            _pl(20, "Them Star", 30.0), _pl(21, "Their Goalie", -3.0, pos=5), _pl(22, "Other Goalie", -4.0, pos=5)]}
    return {"schedule": [{"matchupPeriodId": mp, "home": home, "away": away, "winner": winner},
                         {"matchupPeriodId": mp, "home": {"teamId": 5, "totalPoints": 1}, "away": {"teamId": 6, "totalPoints": 2}}],
            "settings": {"scheduleSettings": {"matchupPeriods": {str(mp): [mp]}}}}


ROWS = [
    {"mp": 9, "result": "done", "actual": 15.2, "add": {"id": 1, "n": "Jiri Kulich"}, "drop": {"id": 2, "n": "Will Smith"}},
    {"mp": 9, "result": "done", "actual": -1.0, "add": {"id": 3, "n": "A"}, "drop": {"id": 4, "n": "B"}},
    {"mp": 9, "result": "missed", "actual": 40.0, "add": {"id": 5, "n": "C"}, "drop": {"id": 6, "n": "D"}},
    {"mp": 8, "result": "done", "actual": 9.0, "add": {"id": 7, "n": "E"}, "drop": {"id": 8, "n": "F"}},
]


def _make(league, rows=ROWS, mp=9):
    return RCP.make(league, mp, 1, SEASON, {1: "DAL"}, {}, 0, rows, {}, final=True, get=lambda *a, **k: None)


def test_score_result_and_mvp():
    r = _make(_league())
    assert r["res"] == "W" and r["me"]["pts"] == 112.4 and r["op"]["pts"] == 98.1 and r["op"]["id"] == 3
    assert r["mvp"]["n"] == "Jason Robertson" and r["mvp"]["pts"] == 18.6 and r["mvp"]["tm"] == "DAL"


def test_result_follows_espn_winner_from_your_side():
    assert _make(_league(winner="AWAY"))["res"] == "L"
    assert _make(_league(winner="UNDECIDED", me_pts=50, op_pts=60))["res"] == "L"
    assert _make(_league(winner="TIE"))["res"] == "T"


def test_only_moves_you_made_that_week_count():
    r = _make(_league())
    assert r["mvn"] == 2 and r["mvt"] == 15.7         # 15.2 + 0.5 that counted for you, from ESPN
    assert r["mv"]["add"]["n"] == "Jiri Kulich" and r["mv"]["pts"] == 15.2
    assert r["mv"]["won"] is True                     # 15.2 >= the 14.3 margin


def test_best_move_is_not_the_winner_when_margin_is_bigger():
    r = _make(_league(me_pts=130, op_pts=98.1))
    assert r["mv"]["won"] is False
    r = _make(_league(winner="AWAY", me_pts=90, op_pts=91))
    assert r["mv"]["won"] is False                    # lost: never "won it"


def test_no_made_moves_no_move():
    r = _make(_league(), rows=[ROWS[2]])
    assert r["mv"] is None and r["mvn"] == 0


def test_missing_matchup_gives_none():
    assert _make(_league(), mp=4) is None


def test_shows_this_week_once_done_and_saves(tmp_path, monkeypatch):
    monkeypatch.setattr(RCP, "FILE", tmp_path / "recaps.json")
    sb = {"mp": 9, "done": True, "today": 6, "sp0": 56}
    r = RCP.build({"team": 1, "season": SEASON, "league": 1, "cookies": {}}, _league(), sb, {"schedules": {}}, 0, ROWS, [],
                  get=lambda *a, **k: None)
    assert r["mp"] == 9 and r["final"] is False
    assert json.loads((tmp_path / "recaps.json").read_text())["9"]["res"] == "W"


def test_monday_reads_last_week_final_from_espn(tmp_path, monkeypatch):
    monkeypatch.setattr(RCP, "FILE", tmp_path / "recaps.json")
    sb = {"mp": 10, "done": False, "today": 0, "sp0": 63}
    seen = {}

    def fetch(url, cookies, params):
        seen["p"] = dict(params)
        return _league(me_pts=113.0)
    cfg = {"team": 1, "season": SEASON, "league": 1, "cookies": {}}
    r = RCP.build(cfg, {"schedule": []}, sb, {"schedules": {}}, 0, ROWS, [], fetch=fetch, get=lambda *a, **k: None)
    assert r["mp"] == 9 and r["final"] is True and r["me"]["pts"] == 113.0
    assert seen["p"]["scoringPeriodId"] == 62


def test_espn_unreadable_falls_back_to_sundays_copy_with_final_score(tmp_path, monkeypatch):
    monkeypatch.setattr(RCP, "FILE", tmp_path / "recaps.json")
    cfg = {"team": 1, "season": SEASON, "league": 1, "cookies": {}}
    RCP.build(cfg, _league(), {"mp": 9, "done": True, "today": 6, "sp0": 56}, {"schedules": {}}, 0, ROWS, [],
              get=lambda *a, **k: None)

    def boom(*a, **k):
        raise RuntimeError("no")
    r = RCP.build(cfg, _league(me_pts=99.0, winner="AWAY", with_roster=False), {"mp": 10, "done": False, "today": 0, "sp0": 63},
                  {"schedules": {}}, 0, ROWS, [], fetch=boom, get=lambda *a, **k: None)
    assert r["mp"] == 9 and r["res"] == "L" and r["me"]["pts"] == 99.0 and r["mvp"]["n"] == "Jason Robertson"
    assert r["mv"]["won"] is False


def test_hidden_after_monday_and_mid_week(tmp_path, monkeypatch):
    monkeypatch.setattr(RCP, "FILE", tmp_path / "recaps.json")
    cfg = {"team": 1, "season": SEASON, "league": 1, "cookies": {}}
    for today in (1, 2, 3, 5):
        assert RCP.build(cfg, _league(mp=10), {"mp": 10, "done": False, "today": today, "sp0": 63}, {"schedules": {}}, 0,
                         ROWS, []) is None


def _season_league():
    """Week 7: you lose; week 8: you beat team 3; week 9: you beat team 3 again after trailing."""
    lg = _league()
    lg["teams"] = [{"id": 1, "name": "Your Moms Aho"}, {"id": 3, "name": "I'm Him"}, {"id": 5, "name": "Five"}, {"id": 6, "name": "Six"}]
    lg["schedule"] += [
        {"matchupPeriodId": 7, "home": {"teamId": 1, "totalPoints": 50}, "away": {"teamId": 5, "totalPoints": 60}, "winner": "AWAY"},
        {"matchupPeriodId": 7, "home": {"teamId": 3, "totalPoints": 70}, "away": {"teamId": 6, "totalPoints": 40}, "winner": "HOME"},
        {"matchupPeriodId": 8, "home": {"teamId": 3, "totalPoints": 80}, "away": {"teamId": 1, "totalPoints": 90}, "winner": "AWAY"},
        {"matchupPeriodId": 8, "home": {"teamId": 5, "totalPoints": 70}, "away": {"teamId": 6, "totalPoints": 60}, "winner": "HOME"}]
    m = lg["schedule"][0]
    m["home"]["pointsByScoringPeriod"] = {str(56 + i): v for i, v in enumerate([5, 5, 10, 30, 30, 20, 12.4])}
    m["away"]["pointsByScoringPeriod"] = {str(56 + i): v for i, v in enumerate([20, 15, 15, 10, 10, 10, 18.1])}
    return lg


def test_season_context_and_voice():
    r = _make(_season_league())
    ss = r["season"]
    assert ss["rec"] == "2-1-0" and ss["streak"] == ["W", 2] and ss["h2h"] == [2, 0]
    assert r["wk"]["rank"] == 1
    assert r["flow"]["down"] == 30.0 and r["flow"]["best"] == 30.0
    assert r["hl"].startswith("Down 30.0 after") and "won by 14.3" in r["hl"]     # a comeback headline, with the facts
    assert "I'm Him's goalies finished at -7.0" in r["story"]
    assert "2 straight wins" in r["facts"]
    assert len(r["facts"]) <= 4


def test_voice_is_steady_and_never_empty():
    lg = _season_league()
    assert _make(lg)["hl"] == _make(lg)["hl"]
    for me_pts, op_pts, w in ((150, 98.1, "HOME"), (100, 98.1, "HOME"), (97, 98.1, "AWAY"), (60, 98.1, "AWAY"), (98.1, 98.1, "TIE")):
        r = _make(_league(me_pts=me_pts, op_pts=op_pts, winner=w))
        assert r["hl"] and isinstance(r["facts"], list)


BANNED = ("buries", "Never in doubt", "group chat", "takes care of business", "Your opponent", "Your team")


def test_voice_is_specific_not_generic():
    lg = _season_league()
    for me_pts, op_pts, w in ((150, 98.1, "HOME"), (112.4, 98.1, "HOME"), (100, 98.1, "HOME"), (97, 98.1, "AWAY"),
                              (60, 98.1, "AWAY")):
        lg["schedule"][0].update(winner=w)
        lg["schedule"][0]["home"].update(totalPoints=me_pts)
        lg["schedule"][0]["home"]["pointsByScoringPeriod"] = {"56": me_pts}
        lg["schedule"][0]["away"]["pointsByScoringPeriod"] = {"56": op_pts}
        r = _make(lg)
        text = r["hl"] + " " + r["story"]
        assert not any(b in text for b in BANNED), text
        assert any(ch.isdigit() for ch in r["hl"]), r["hl"]          # every headline carries a real number
    r = _make(_league(me_pts=121.4, op_pts=86.1), rows=[])
    assert r["hl"] == "League-high 121.4 in a 35-point win over your opponent"


def test_best_move_uses_points_that_counted_for_you_not_the_track_record():
    """Week 9: the track record said Andersson-for-Yamamoto was +5.2 (season points through Sunday, after he was
    dropped for Moore, minus Yamamoto). ESPN credited your team 2.1 for him. The recap must say 2.1."""
    lg = _league(me_pts=121.4, op_pts=86.1)
    lg["schedule"][0]["home"]["rosterForMatchupPeriod"]["entries"] += [_pl(3904186, "Rasmus Andersson", 2.1, pos=4),
                                                                        _pl(4233648, "Kailer Yamamoto", 0.1, pos=3)]
    rows = [{"mp": 9, "result": "done", "actual": 5.2, "add": {"id": 3904186, "n": "Rasmus Andersson"},
             "drop": {"id": 4233648, "n": "Kailer Yamamoto"}},
            {"mp": 9, "result": "done", "actual": 1.0, "add": {"id": 999, "n": "Never Played"}, "drop": {"id": 4, "n": "B"}}]
    r = _make(lg, rows=rows)
    assert r["mv"]["add"]["n"] == "Rasmus Andersson" and r["mv"]["pts"] == 2.1 and r["mvt"] == 2.1 and r["mvn"] == 2


def test_no_counted_points_no_move_number():
    r = _make(_league(with_roster=False))
    assert r["mv"] is None


def test_monday_reread_without_team_names_keeps_them(tmp_path, monkeypatch):
    """Monday's re-read of last week's final has no team names; the headline must still name the opponent."""
    monkeypatch.setattr(RCP, "FILE", tmp_path / "recaps.json")
    cfg = {"team": 1, "season": SEASON, "league": 1, "cookies": {}}
    main = {"schedule": [], "teams": [{"id": 1, "name": "Your Moms Aho"}, {"id": 3, "name": "NinoNeedToRideHer"}]}
    r = RCP.build(cfg, main, {"mp": 10, "done": False, "today": 0, "sp0": 63}, {"schedules": {}}, 0, ROWS, [],
                  fetch=lambda *a, **k: _league(), get=lambda *a, **k: None)
    assert r["me"]["name"] == "Your Moms Aho" and r["op"]["name"] == "NinoNeedToRideHer"
    assert "NinoNeedToRideHer" in r["hl"] + r["story"]


# ---------- the week-result moment (the pop-up the first time you open the app after a week ends) ----------
def _rc(**kw):
    rc = {"mp": 9, "res": "W", "me": {"id": 1, "pts": 112.4}, "op": {"id": 3, "pts": 98.1, "name": "Nino"},
          "top": [{"id": 10, "n": "Jason Robertson", "pts": 18.6}], "otop": {"n": "Them Star", "pts": 12.0}, "mv": None,
          "flow": {"down": 0}, "wk": {"rank": 3, "of": 10, "beat": 7},
          "season": {"rec": "6-3-0", "place": 2, "was": 2, "streak": ["W", 1], "prev": "W", "h2h0": [0, 0], "lead_w": 2, "hi0": 130}}
    for k, v in kw.items():
        if isinstance(v, dict) and isinstance(rc.get(k), dict):
            rc[k] = dict(rc[k], **v)
        else:
            rc[k] = v
    return RCP.moment(rc)


def test_moment_picks_the_rarest_story():
    assert _rc(season={"place": 1, "was": 3})["story"] == "first"
    assert _rc(season={"streak": ["W", 4]})["story"] == "streak"
    assert _rc(flow={"down": 11.0, "down_d": "Wednesday"})["story"] == "comeback"
    assert _rc(season={"h2h0": [0, 1]})["story"] == "payback"
    assert _rc(season={"ostreak": ["W", 3]})["story"] == "breaker"
    assert _rc(season={"prev": "L"})["story"] == "bounce"
    assert _rc(me={"id": 1, "pts": 99.0})["story"] == "close"
    assert _rc(me={"id": 1, "pts": 140.0})["story"] == "best"


def test_moment_lines_use_real_numbers():
    m = _rc(flow={"down": 11.3, "down_d": "Wednesday"})
    assert "down 11.3 after Wednesday" in m["line"] and "14.3" in m["line"]
    m = _rc(season={"streak": ["W", 3], "lead_w": 5})
    assert m["title"].startswith("Three") and "112.4 to 98.1" in m["line"]
    m = _rc(season={"streak": ["W", 4], "lead_w": 2})
    assert "longest win streak" in m["line"]


def test_moment_losses():
    lose = {"res": "L", "me": {"id": 1, "pts": 80.0}}
    assert _rc(**lose, wk={"beat": 2})["story"] == "loss"
    assert _rc(res="L", me={"id": 1, "pts": 97.5})["story"] == "heartbreak"
    m = _rc(**lose, wk={"beat": 8, "of": 10})
    assert m["story"] == "unlucky" and "8 of the other 9" in m["line"]
    assert _rc(**lose, wk={"beat": 2}, season={"pstreak": ["W", 3], "streak": ["L", 1]})["title"] in (
        "The run stops at 3.", "Three straight, then this.", "Streak over.")
    assert _rc(**lose, wk={"beat": 2}, season={"streak": ["L", 2]})["story"] == "skid"


def test_moment_carries_score_and_teams():
    m = _rc()
    assert (m["me"], m["op"], m["a"], m["b"], m["res"]) == (1, 3, 112.4, 98.1, "W")


def test_moment_window_uses_saved_recap_on_tuesday(tmp_path, monkeypatch):
    monkeypatch.setattr(RCP, "FILE", tmp_path / "recaps.json")
    r = _make(_league())
    (tmp_path / "recaps.json").write_text(json.dumps({"9": r}))
    assert RCP.moment_now(None, {"mp": 10, "today": 1, "done": False})["mp"] == 9      # Tuesday
    assert RCP.moment_now(None, {"mp": 10, "today": 2, "done": False}) is None         # Wednesday: gone


def test_season_knows_what_came_before():
    lg = _league()
    lg["schedule"].insert(0, {"matchupPeriodId": 8, "home": {"teamId": 3, "totalPoints": 90}, "away": {"teamId": 1, "totalPoints": 80},
                              "winner": "HOME"})
    s = _make(lg)["season"]
    assert s["prev"] == "L" and s["h2h0"] == [0, 1] and s["h2h"] == [1, 1] and s["hi0"] == 80
    assert s["pstreak"] == ["L", 1]
