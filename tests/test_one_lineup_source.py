"""Every screen reads your lineup from one place (user, 2026-12-14: Roster > Lineup had Kulich starting today while the
BUF at OTT game page still said Bench, because the game page read the last update's copy of every team's lineup and
Roster read your own lineup, which the app updates the moment ESPN takes a change)."""
from test_weekly_lineups import _js


def test_game_page_and_sheet_use_your_lineup_after_a_change():
    body = r"""
var me = {id: 1, me: true, players: [{id: 10, n: 'Kulich', slot: 'BN'}, {id: 11, n: 'Nazar', slot: 'F'}]};
var op = {id: 2, players: [{id: 20, n: 'Dahlin', slot: 'D'}]};
D = {teams: [me, op], mine: me.players, matchup: {opp_id: 2},
     sb: {today: 0, dates: ['a', 'b'], fa: {'0': {'1': {'10': 'BN', '11': 'F'}, '2': {'20': 'D'}}},
          fl: {'0': {'10': 'F', '11': 'BN'}}}};
var res = {};
lvMe().forEach(function(p){ res['me' + p.id] = p.slot; });
lvOpp().forEach(function(p){ res['op' + p.id] = p.slot; });
res.sheet = muSl(me, me.players[0], D.sb);
res.later = muFutKnown(me, D.sb, 1);
res.card = rdSlNow(me.players[0]);
process.stdout.write(JSON.stringify(res));
"""
    funcs = ["muDayMap", "muFutKnown", "muSl", "muPl", "rdMine", "lvLineup", "lvMe", "lvOpp", "rdT", "rdSl", "rdSlNow",
             "lvSlDay", "rdNow", "muEtd"]
    res = _js(funcs, [], "var D;" + body)
    assert res["me10"] == "F" and res["me11"] == "BN"     # the game page follows Roster's lineup
    assert res["sheet"] == "F"                            # so does the matchup sheet
    assert res["op20"] == "D"                             # other teams still use their own ESPN lineup
    assert res["later"] is False                          # a day nobody read stays unknown
    assert res["card"] == "F"                             # the player card says the same


def test_a_player_added_in_the_app_shows_on_the_game_page():
    """Connor Murphy, picked up in the app, was on Roster but missing from the EDM at MTL game page and search."""
    body = r"""
var D;
var me = {id: 1, me: true, players: [{id: 10, n: 'Hutson', tm: 'MTL', slot: 'D'}]};
D = {teams: [me], mine: me.players.slice(), sb: {today: 0, dates: ['a'], fa: {'0': {'1': {'10': 'D'}}}, fl: {'0': {'10': 'D'}}}};
D.mine.push({id: 11, n: 'Murphy', tm: 'MTL', slot: 'BN'}); D.sb.fl['0']['11'] = 'BN';   // what ewApplyAdd leaves
var res = {game: lvMe().map(function(p){ return p.id + p.slot; })};
ewSyncMe(); res.team = me.players.map(function(p){ return p.id; });
process.stdout.write(JSON.stringify(res));
"""
    funcs = ["muDayMap", "muSl", "muPl", "rdMine", "lvLineup", "lvMe", "ewSyncMe", "lvSlDay", "rdNow", "rdT", "muEtd"]
    res = _js(funcs, [], body)
    assert res["game"] == ["10D", "11BN"]
    assert res["team"] == [10, 11]


def test_game_page_uses_the_games_own_day_when_the_update_is_stale():
    """User, 2026-12-17: Fiala on the bench on the LAK at PIT game page but starting on Roster > Lineup Today. Updates had
    stalled since 1 AM, so the update's "today" was still Wednesday (Fiala benched) while the game and Roster were Thursday."""
    body = r"""
var me = {id: 1, me: true, players: [{id: 10, n: 'Fiala', tm: 'LAK', slot: 'BN'}]};
var now = Date.now(), d0 = muEtd(now - 864e5), d1 = muEtd(now);
D = {teams: [me], mine: me.players, matchup: {opp_id: 2},
     sb: {today: 0, dates: [d0, d1], fl: {'0': {'10': 'BN'}, '1': {'10': 'F'}}}};
var LIVE = {ev: [{start: now}]};
var res = {game: lvMe(lvSlDay({start: now}))[0].slot, slate: lvMe()[0].slot, card: rdSlNow(me.players[0]),
           yday: lvMe(lvSlDay({start: now - 864e5}))[0].slot};
process.stdout.write(JSON.stringify(res));
"""
    funcs = ["muDayMap", "muSl", "muPl", "rdMine", "lvLineup", "lvMe", "lvSlDay", "rdNow", "rdT", "muEtd", "rdSl", "rdSlNow"]
    res = _js(funcs, [], "var D;" + body)
    assert res["game"] == "F"      # tonight's game page: Thursday's lineup, like Roster's Today
    assert res["slate"] == "F"     # Today's tiles follow the live slate's day too
    assert res["card"] == "F"      # and the player card
    assert res["yday"] == "BN"     # last night's game keeps last night's lineup
