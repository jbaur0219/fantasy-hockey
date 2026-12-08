import ranks as RK

SLOTS = {"F": 9, "D": 5, "UTIL": 1, "G": 2}


def sk(pid, pos, out, gp=20, ppg=None, tm="BOS"):
    return {"id": pid, "n": f"P{pid}", "pos": pos, "grp": "D" if pos == "D" else ("G" if pos == "G" else "F"),
            "tm": tm, "out": out, "gp": gp, "ppg": out if ppg is None else ppg}


def test_group_and_position_ranks():
    a, b, c = sk(1, "C", 3.0), sk(2, "LW", 2.5), sk(3, "C", 2.0, ppg=4.0)
    mine_copy = dict(c)
    sd = {"mine": [mine_copy], "fas": [a], "teams": [{"players": [b, c]}]}
    n = RK.attach(sd, slots=SLOTS, n_teams=10)
    assert n == 3
    assert a["rk"]["g"] == 1 and a["rk"]["p"] == 1 and a["rk"]["pn"] == 2
    assert b["rk"]["g"] == 2 and b["rk"]["p"] == 1 and b["rk"]["pn"] == 1
    assert c["rk"]["g"] == 3 and c["rk"]["p"] == 2
    assert mine_copy["rk"] == c["rk"]                 # every copy of a player gets the same rank
    assert c["rk"]["s"] == 1                           # most total points so far
    assert a["rk"]["gn"] == 3 and a["rk"]["t"] == 0


def test_goalie_backup_ranks_below_starter():
    starter = sk(10, "G", 4.0, gp=18, tm="NYR")
    backup = sk(11, "G", 4.5, gp=4, tm="NYR")
    sd = {"mine": [], "fas": [starter, backup], "teams": []}
    RK.attach(sd, slots=SLOTS, n_teams=10)
    assert starter["rk"]["g"] == 1 and backup["rk"]["g"] == 2
    assert starter["rk"]["sh"] > backup["rk"]["sh"]


def test_pool_players_and_unrankable():
    pool = {"p": [sk(5, "D", 1.0), sk(6, "D", 0, gp=0), dict(sk(7, "RW", 1.0), tm="?")]}
    sd = {"mine": [sk(4, "D", 2.0)], "fas": [], "teams": []}
    RK.attach(sd, pool, slots=SLOTS, n_teams=10)
    assert pool["p"][0]["rk"]["g"] == 2
    assert "rk" not in pool["p"][1] and "rk" not in pool["p"][2]


def test_tiers_follow_league_size():
    # 10 teams x (9 F + 1 UTIL) = 100 forward starters
    assert RK.tier(10, 10, 100) == 0
    assert RK.tier(50, 10, 100) == 1
    assert RK.tier(100, 10, 100) == 2
    assert RK.tier(130, 10, 100) == 3
    assert RK.tier(200, 10, 100) == 4
