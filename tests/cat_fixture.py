"""A made-up ESPN categories league, in the shapes ESPN sends, for end-to-end checks of the category advice
(tests/test_cats_plan.py). No network. 16 NHL teams, 6 fantasy teams, a 7-day matchup starting at scoring period 50."""
import copy
import random

SEASON = "2027"
SP0, NOW_SP = 50, 52             # matchup starts at 50; "today" is 52
DAY_MS = 86400000
T0 = 1_800_000_000_000           # scoring period SP0, 7 PM
CATS = [(13, False), (14, False), (15, False), (17, False), (38, False), (29, False), (31, False), (32, False),
        (1, False), (10, True), (11, False), (7, False)]


def schedules(n_teams=16):
    teams = []
    for t in range(1, n_teams + 1):
        gbp = {}
        for sp in range(1, 200):
            if (sp + t) % 2 == 0 or (t <= 4 and sp % 7 == 3):        # teams 1-4 get an extra game some weeks
                opp = t + 1 if t % 2 else t - 1
                gbp[str(sp)] = [{"id": sp * 100 + t, "date": T0 + (sp - SP0) * DAY_MS, "homeProTeamId": t,
                                 "awayProTeamId": opp}]
        teams.append({"id": t, "abbrev": f"T{t:02d}", "proGamesByScoringPeriod": gbp})
    return {"settings": {"proTeams": teams}}


def player(pid, kind, tm, rng, gp=30):
    """kind: scorer / grinder / dman / goalie / dud."""
    if kind == "goalie":
        st = {1: rng.randint(8, 16), 3: 760, 4: rng.randint(55, 80), 7: rng.randint(0, 3)}
        st[6] = st[3] - st[4]
        pos = 5
    else:
        base = {"scorer": (0.45, 0.55, 0.2, 0.3, 0.30, 3.4, 0.6, 0.4),
                "grinder": (0.12, 0.15, 0.0, 1.2, 0.02, 1.6, 3.6, 1.0),
                "dman": (0.08, 0.35, 0.1, 0.5, 0.15, 1.9, 1.4, 1.9),
                "dud": (0.07, 0.10, -0.1, 0.2, 0.02, 1.1, 0.6, 0.4)}[kind]
        q = rng.uniform(0.85, 1.15)
        st = {13: base[0], 14: base[1], 15: base[2], 17: base[3], 38: base[4], 29: base[5], 31: base[6], 32: base[7]}
        st = {k: round(v * gp * (q if k != 15 else 1)) for k, v in st.items()}
        pos = 4 if kind == "dman" else rng.choice((1, 2, 3))
    st[30] = gp
    proj = {k: v * 82 / gp for k, v in st.items()}
    proj[30] = 82
    return {"id": pid, "fullName": f"{kind.title()} {pid}", "defaultPositionId": pos, "proTeamId": tm,
            "injuryStatus": "ACTIVE", "ownership": {"percentOwned": 50},
            "stats": [{"id": f"00{SEASON}", "stats": {str(k): v for k, v in st.items()}, "appliedTotal": 0},
                      {"id": f"10{SEASON}", "stats": {str(k): v for k, v in proj.items()}, "appliedTotal": 0}]}


def league_data(stype="H2H_CATEGORY", me_now=None, opp_now=None, seed=7):
    rng = random.Random(seed)
    pid = [1000]

    def mk(kind, tm=None):
        pid[0] += 1
        return player(pid[0], kind, tm or rng.randint(1, 16), rng)

    def roster(mix):
        ents = []
        for kind, n in mix:
            for _ in range(n):
                pl = mk(kind)
                slot = 5 if kind == "goalie" else (4 if kind == "dman" else 3)
                ents.append({"playerId": pl["id"], "lineupSlotId": slot, "playerPoolEntry": {"player": pl}})
        # bench the last two skaters so lineup slots are 9 F / 5 D / 1 UTIL / 2 G
        return ents
    mix = [("scorer", 6), ("grinder", 3), ("dud", 2), ("dman", 5), ("goalie", 2)]
    rteams = [{"id": t, "roster": {"entries": roster(mix)}} for t in range(1, 7)]
    fas = [{"player": mk(k), "status": "FREEAGENT"} for k in ["grinder"] * 12 + ["scorer"] * 6 + ["dud"] * 10
           + ["dman"] * 6 + ["goalie"] * 4]
    settings = {
        "name": "Cats Test",
        "rosterSettings": {"lineupSlotCounts": {"3": 9, "4": 5, "5": 2, "6": 1, "7": 4, "8": 1}},
        "scoringSettings": {"scoringType": stype,
                            "scoringItems": [{"statId": s, "points": 0, "isReverseItem": r} for s, r in CATS]},
        "acquisitionSettings": {"matchupAcquisitionLimit": 7, "acquisitionLimit": -1, "waiverHours": 0},
        "scheduleSettings": {"matchupPeriods": {"8": [8]}}}

    def side(tid, now):
        now = now or {}
        return {"teamId": tid, "totalPoints": 0, "pointsByScoringPeriod": {str(sp): 0 for sp in range(SP0, NOW_SP)},
                "cumulativeScore": {"wins": 0, "losses": 0, "ties": 0,
                                    "scoreByStat": {str(k): {"score": v} for k, v in now.items()}}}
    sched = [{"matchupPeriodId": 8, "home": side(1, me_now), "away": side(2, opp_now)},
             {"matchupPeriodId": 8, "home": side(3, None), "away": side(4, None)},
             {"matchupPeriodId": 8, "home": side(5, None), "away": side(6, None)}]
    league = {"id": 1, "settings": settings, "status": {"currentMatchupPeriod": 8, "latestScoringPeriod": NOW_SP},
              "teams": [{"id": t, "name": f"Team {t}", "record": {"overall": {"wins": 3, "losses": 3}}}
                        for t in range(1, 7)],
              "schedule": sched}
    if stype in ("ROTO", "TOTAL_POINTS"):              # no weekly opponents: season totals instead
        league["schedule"] = []
        for t in league["teams"]:
            i = t["id"]
            t["record"]["overall"]["pointsFor"] = 900 + 25 * i
            t["valuesByStat"] = {"13": 120 + 6 * i, "14": 190 + 5 * i, "15": 10 - 2 * i, "17": 150 + 20 * (i % 3),
                                 "38": 60 + 3 * i, "29": 1100 + 10 * i, "31": 700 - 40 * i, "32": 450 - 10 * i,
                                 "1": 22 + i, "10": 2.9 - 0.05 * i, "11": 0.900 + 0.002 * i, "7": i % 3}
        if stype == "TOTAL_POINTS":
            settings["scoringSettings"]["scoringItems"] = [{"statId": 13, "points": 2}, {"statId": 14, "points": 1},
                                                           {"statId": 1, "points": 4}]
            for e in (x["playerPoolEntry"]["player"] for t in rteams for x in t["roster"]["entries"]):
                for st in e["stats"]:
                    v = st["stats"]
                    st["appliedTotal"] = 2 * v.get("13", 0) + v.get("14", 0) + 4 * v.get("1", 0)
            for f in fas:
                for st in f["player"]["stats"]:
                    v = st["stats"]
                    st["appliedTotal"] = 2 * v.get("13", 0) + v.get("14", 0) + 4 * v.get("1", 0)
    data = {"roster": {"scoringPeriodId": NOW_SP, "teams": rteams}, "schedules": schedules(),
            "free_agents": {"players": fas}, "pending": []}
    cfg = {"season": SEASON, "league": "1", "team": 1, "cookies": {}}
    return cfg, data, league


def now_ms():
    return T0 + (NOW_SP - SP0) * DAY_MS - 10 * 3600 * 1000      # 9 AM on day NOW_SP: nothing locked yet


def copy_of(x):
    return copy.deepcopy(x)
