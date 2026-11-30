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
            _pl(10, "Jason Robertson", 18.6), _pl(11, "Lane Hutson", 12.0), _pl(12, "Dropped Guy", 3.0)]}
        away["rosterForMatchupPeriod"] = {"appliedStatTotal": op_pts, "entries": [_pl(20, "Them Star", 30.0)]}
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
    assert r["res"] == "W" and r["me"] == {"id": 1, "pts": 112.4} and r["op"] == {"id": 3, "pts": 98.1}
    assert r["mvp"]["n"] == "Jason Robertson" and r["mvp"]["pts"] == 18.6 and r["mvp"]["tm"] == "DAL"


def test_result_follows_espn_winner_from_your_side():
    assert _make(_league(winner="AWAY"))["res"] == "L"
    assert _make(_league(winner="UNDECIDED", me_pts=50, op_pts=60))["res"] == "L"
    assert _make(_league(winner="TIE"))["res"] == "T"


def test_only_moves_you_made_that_week_count():
    r = _make(_league())
    assert r["mvn"] == 2 and r["mvt"] == 14.2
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
    r = RCP.build(cfg, _league(me_pts=99.0, winner="AWAY", with_roster=False), {"mp": 10, "done": False, "today": 1, "sp0": 63},
                  {"schedules": {}}, 0, ROWS, [], fetch=boom, get=lambda *a, **k: None)
    assert r["mp"] == 9 and r["res"] == "L" and r["me"]["pts"] == 99.0 and r["mvp"]["n"] == "Jason Robertson"
    assert r["mv"]["won"] is False


def test_hidden_after_wednesday_and_mid_week(tmp_path, monkeypatch):
    monkeypatch.setattr(RCP, "FILE", tmp_path / "recaps.json")
    cfg = {"team": 1, "season": SEASON, "league": 1, "cookies": {}}
    for today in (3, 5):
        assert RCP.build(cfg, _league(mp=10), {"mp": 10, "done": False, "today": today, "sp0": 63}, {"schedules": {}}, 0,
                         ROWS, []) is None
