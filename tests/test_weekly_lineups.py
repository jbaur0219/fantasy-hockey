"""Weekly-lineup leagues (lineups set once a week): read the lock type from ESPN and Yahoo, lock the whole week at its
first puck drop, and value a lineup set once for the week. Daily leagues must not change."""
import dashboard as D
import league as L
import streams as STR
from platforms.base import LeagueSettings, is_weekly
from platforms.espn import settings_from
from platforms.yahoo import yahoo_weekly

ABBR = {1: "PIT", 2: "SJS"}
NOW = 1_000_000_000


def _games(start, n, first_ms):
    """PIT and SJS play each other every day from scoring period `start` for n days, a day apart."""
    g = {}
    for t in (1, 2):
        g[t] = {str(start + i): [{"date": first_ms + i * 86_400_000, "homeProTeamId": 1, "awayProTeamId": 2}]
                for i in range(n)}
    return g


def _league(lock):
    return {"settings": {"rosterSettings": {"lineupSlotCounts": {"3": 9, "4": 5, "6": 1, "5": 2, "7": 4, "8": 1},
                                            "lineupLocktimeType": lock}}}


def _weekly(start=70, end=76, lock=NOW - 3600_000):
    L.install(LeagueSettings(lock="WEEKLY"))
    L.set_week(start, end, lock)


def teardown_function(_):
    L.reset()


def test_lock_types():
    assert is_weekly("WEEKLY") and is_weekly("FIRST_GAME_OF_WEEK") and is_weekly("YAHOO_WEEKLY")
    assert not is_weekly("INDIVIDUAL_GAME") and not is_weekly(None) and not is_weekly("YAHOO_PER_GAME")
    assert settings_from(_league("WEEKLY")).weekly
    assert not settings_from(_league("INDIVIDUAL_GAME")).weekly
    assert not LeagueSettings().weekly                  # the default league (Jack's) is daily


def test_yahoo_deadline():
    for d in ("", None, "intraday", "Daily"):
        assert not yahoo_weekly(d)
    for d in ("1", "Mon", "weekly", "Sunday"):
        assert yahoo_weekly(d)


def test_page_data_flags_weekly_only():
    L.install(LeagueSettings())
    assert "weekly" not in L.page_data()
    _weekly()
    assert L.page_data()["weekly"] == 1 and L.page_data()["wlock"] == NOW - 3600_000


def test_locked_week_blocks_adds_this_week_only():
    _weekly(start=70, end=76, lock=NOW - 3600_000)
    g = STR.make_game_fn(ABBR, _games(72, 14, NOW + 3600_000), 72, NOW)
    assert g("PIT", 0) is None and g("PIT", 4) is None   # this week: nothing added now counts
    assert g("PIT", 5) == ("SJS", True)                  # next week (period 77) is open


def test_open_week_is_not_locked():
    _weekly(start=70, end=76, lock=NOW + 3600_000)
    g = STR.make_game_fn(ABBR, _games(70, 7, NOW + 3600_000), 70, NOW)
    assert g("PIT", 3) == ("SJS", True)


def test_daily_league_unchanged():
    L.install(LeagueSettings())
    g = STR.make_game_fn(ABBR, _games(70, 7, NOW - 60_000), 70, NOW)
    assert g("PIT", 0) is None and g("PIT", 1) == ("SJS", True)
    v = [1.0, 2.0, 0.0, 3.0]
    assert STR.weekly({"slot": "BN"}, v, g) is v


def test_open_week_values_set_once():
    _weekly(start=70, end=76, lock=NOW + 3600_000)
    g = STR.make_game_fn(ABBR, {}, 70, NOW)
    v = STR.weekly({"slot": "BN"}, [1.0, 2.0, 0.0, 3.0, 0, 0, 0, 1.5, 1.5], g)
    assert v[:7] == [6.0, 0, 0, 0, 0, 0, 0]              # the whole week on its first day: picked once
    assert v[7:] == [3.0, 0.0]                           # next week too
    assert STR.raw(v)[:4] == [1.0, 2.0, 0.0, 3.0]        # real games still counted for the reasons


def test_locked_week_only_starters_score():
    _weekly(start=70, end=76, lock=NOW - 3600_000)
    g = STR.make_game_fn(ABBR, {}, 72, NOW, scoring=True)
    assert STR.weekly({"slot": "BN"}, [1.0, 1.0, 0, 0, 0, 2.0], g)[:5] == [0, 0, 0, 0, 0]
    assert STR.weekly({"slot": "F"}, [1.0, 1.0, 0, 0, 0, 2.0], g)[:5] == [1.0, 1.0, 0, 0, 0]


def test_clock_locks_every_day_of_the_week_at_first_puck():
    wl = NOW + 3600_000
    _weekly(start=70, end=76, lock=wl)
    c = D.day_clock_games(_games(70, 7, wl), 70, 7, NOW)
    assert c["lock"] == [wl] * 7
    L.install(LeagueSettings())
    c = D.day_clock_games(_games(70, 7, wl), 70, 7, NOW)
    assert c["lock"][1] == wl + 86_400_000


def _pl(name, group, slot, outlook, team_id=1):
    """A dashboard roster player; slot is ESPN's slot id (3 F, 4 D, 6 UTIL, 7 bench)."""
    return {"name": name, "group": group, "slot": slot, "outlook": outlook, "injury": "ACTIVE", "team_id": team_id,
            "pos": group}


def test_weekly_projection_counts_set_lineup():
    games = _games(70, 7, NOW + 3600_000)
    players = [_pl(f"F{i}", "F", 3, 2.0) for i in range(9)] + [_pl(f"D{i}", "D", 4, 1.0) for i in range(5)] + \
              [_pl("U", "F", 6, 1.5), _pl("Star", "F", 7, 5.0)]
    daily_like = D.expected_remaining(players, range(70, 77), games, NOW, {})[0]
    _weekly(start=70, end=76, lock=NOW - 3600_000)        # locked: the benched star scores nothing
    locked = D.expected_remaining(players, range(70, 77), games, NOW, {})[0]
    _weekly(start=70, end=76, lock=NOW + 3600_000)        # open: the star goes in once for the week
    open_ = D.expected_remaining(players, range(70, 77), games, NOW, {})[0]
    assert locked < open_
    assert abs(open_ - daily_like) < 1e-6                 # every player plays every day here: same best lineup


def _js(funcs, vars_, body):
    import json
    import re
    import subprocess
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    out = [re.search(r"^var " + v + r"=.*?;$", src, re.M).group(0) for v in vars_]
    for f in funcs:
        i = src.index("\nfunction " + f + "(") + 1
        depth, j, started = 0, i, False
        while True:
            c = src[j]
            depth += (c == "{") - (c == "}")
            started = started or c == "{"
            if started and depth == 0:
                break
            j += 1
        out.append(src[i:j + 1])
    r = subprocess.run(["node", "-e", "\n".join(out) + "\n" + body], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def test_weekly_lineup_changes_compare_the_whole_week():
    """Start the bench player with more points for the WEEK; once the week is locked, no changes at all."""
    body = r"""
var D, NOW = 1000000000000; Date.now = function(){return NOW;};
function mk(lock){
  var mine = [], fl = {};
  for (var i = 0; i < 9; i++) mine.push({id: i, n: 'F' + i, grp: 'F', tm: 'AAA', out: 2, inj: 'ACTIVE'});
  mine.push({id: 20, n: 'Busy Bench', grp: 'F', tm: 'BBB', out: 1.5, inj: 'ACTIVE'});
  mine.forEach(function(p){ fl[p.id] = p.id === 20 ? 'BN' : 'F'; });
  var ws = {AAA: [[NOW + 3600e3, 'X', 1], 0, 0, 0, 0, 0, 0], BBB: []};
  for (var d = 0; d < 7; d++) ws.BBB.push([NOW + 3600e3 + d * 864e5, 'Y', 1]);
  D = {mine: mine, teams: [], rules: {weekly: 1, wlock: lock, lineup: {F: 9, D: 0, UTIL: 0, G: 0}},
       sb: {today: 0, dates: ['a','b','c','d','e','f','g'], ws: ws, fl: {'0': fl}}};
  return D;
}
var res = [];
mk(NOW + 3600e3); res.push(tdFixes(0, D.sb).map(function(x){ return [x.b.id, x.a ? x.a.id : null, x.why]; }));
mk(NOW - 1); res.push(tdFixes(0, D.sb).length);
D.rules = {lineup: {F: 9, D: 0, UTIL: 0, G: 0}}; res.push(wkly());
process.stdout.write(JSON.stringify(res));
"""
    funcs = ["nyIso", "lvAb", "injLabel", "rdLineup", "rdKnown", "rdPosN", "rdHasPos", "rdPos", "rdFitsPos", "rdOpenF", "rdSl", "rdMine", "rdT", "rdGame", "wkly", "wkLocked",
             "wkGames", "wkVal", "wkFixes", "tdFixes"]
    res = _js(funcs, ["INJ_TXT", "BAD", "TD_SWAP", "LV_AL"], body)
    assert res[0] == [[20, 0, "week"]]        # 7 games x 1.5 beats 1 game x 2: start him, bench an F
    assert res[1] == 0                         # locked: nothing to change until next week
    assert res[2] is False                     # daily leagues never take this path
