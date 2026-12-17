"""A player the build didn't fetch (a deep free agent from search) gets his game log on demand (2026-11-30: Mangiapane,
0% rostered, played every CHI game but the card said "No games played in the last few weeks")."""
import pytest

import gamelog as GL

SCHED = {"settings": {"proTeams": [
    {"id": 4, "abbrev": "CHI", "proGamesByScoringPeriod": {"60": [{"id": 900, "date": 1_000_000, "homeProTeamId": 4, "awayProTeamId": 1}]}},
    {"id": 1, "abbrev": "BOS", "proGamesByScoringPeriod": {"60": [{"id": 900, "date": 1_000_000, "homeProTeamId": 4, "awayProTeamId": 1}]}},
]}}
CFG = {"season": 2027, "league": 1, "cookies": {}}


def player(pid, gp=1):
    return {"id": pid, "proTeamId": 4, "defaultPositionId": 3, "stats": [
        {"statSplitTypeId": 5, "seasonId": 2027, "scoringPeriodId": 60, "externalId": "900", "appliedTotal": 3.5,
         "stats": {"30": gp, "13": 1, "14": 1, "29": 4}}]}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    GL._OD.update({"sched": (0.0, None), "rows": {}})
    monkeypatch.setattr(GL, "live_starts", lambda now_ms, get_day=None: [])    # no network in tests


def test_returns_rows_for_unfetched_player():
    out = GL.on_demand(CFG, [3114], now_s=2000, get=lambda *a, **k: SCHED, fetch_players=lambda c, ids: [player(3114)])
    assert out["3114"][0][:5] == [1_000_000, "BOS", 1, 3.5, 1]


def test_cached_second_time():
    calls = []
    f = lambda c, ids: calls.append(ids) or [player(3114)]
    GL.on_demand(CFG, [3114], now_s=2000, get=lambda *a, **k: SCHED, fetch_players=f)
    GL.on_demand(CFG, [3114], now_s=2100, get=lambda *a, **k: SCHED, fetch_players=f)
    assert len(calls) == 1


def test_missing_player_is_left_out_not_empty():
    out = GL.on_demand(CFG, [1, 2], now_s=2000, get=lambda *a, **k: SCHED, fetch_players=lambda c, ids: [player(1)])
    assert "1" in out and "2" not in out


def test_espn_silent_raises():
    with pytest.raises(RuntimeError):
        GL.on_demand(CFG, [5], now_s=2000, get=lambda *a, **k: SCHED, fetch_players=lambda c, ids: [])


def test_no_games_is_an_empty_list():
    out = GL.on_demand(CFG, [7], now_s=2000, get=lambda *a, **k: SCHED, fetch_players=lambda c, ids: [player(7, gp=0)])
    assert out == {"7": []}


def test_full_season_asks_for_every_day_and_keeps_every_game():
    """Swiping back through the Game log chart (2026-12-17): &full=1 gives one player's whole season, cached apart."""
    seen = []

    def many(c, ids, periods=None):
        seen.append(periods)
        pl = player(ids[0])
        pl["stats"] = [dict(pl["stats"][0], externalId=str(900 + k)) for k in range(30)]
        return [pl]
    sched = {"settings": {"proTeams": [
        {"id": t, "abbrev": ab, "proGamesByScoringPeriod": {str(60 + k): [{"id": 900 + k, "date": 1_000_000 + k, "homeProTeamId": 4, "awayProTeamId": 1}] for k in range(30)}}
        for t, ab in ((4, "CHI"), (1, "BOS"))]}}
    full = GL.on_demand(CFG, [3114, 99], now_s=2000, get=lambda *a, **k: sched, fetch_players=many, full=True)
    assert list(full) == ["3114"] and len(full["3114"]) == 30 and seen == [GL.SEASON_PERIODS]
    short = GL.on_demand(CFG, [3114], now_s=2000, get=lambda *a, **k: sched, fetch_players=many)
    assert len(short["3114"]) == GL.KEEP and seen[-1] is None          # the short log is its own cache entry
