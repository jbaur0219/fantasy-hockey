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
    funcs = ["muDayMap", "muFutKnown", "muSl", "muPl", "lvLineup", "lvMe", "lvOpp", "rdT", "rdSl", "rdSlNow"]
    res = _js(funcs, [], "var D;" + body)
    assert res["me10"] == "F" and res["me11"] == "BN"     # the game page follows Roster's lineup
    assert res["sheet"] == "F"                            # so does the matchup sheet
    assert res["op20"] == "D"                             # other teams still use their own ESPN lineup
    assert res["later"] is False                          # a day nobody read stays unknown
    assert res["card"] == "F"                             # the player card says the same
