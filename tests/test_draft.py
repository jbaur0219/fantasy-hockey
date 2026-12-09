import draft as DR


def test_picks_from_mdraftdetail():
    js = {"draftDetail": {"drafted": True, "picks": [
        {"playerId": 11, "overallPickNumber": 1, "roundId": 1, "roundPickNumber": 1, "teamId": 4, "keeper": False},
        {"playerId": 22, "overallPickNumber": 15, "roundId": 2, "roundPickNumber": 3, "teamId": 1, "keeper": True},
        {"playerId": -1, "overallPickNumber": 16, "roundId": 2, "roundPickNumber": 4, "teamId": 2},
    ]}}
    assert DR.picks_from(js) == {"11": [1, 1, 1, 4, 0], "22": [15, 2, 3, 1, 1]}
    assert DR.picks_from({}) == {}


def test_acquisitions_from_roster():
    roster = {"teams": [{"roster": {"entries": [
        {"playerId": 5, "acquisitionType": "DRAFT", "acquisitionDate": 100},
        {"playerId": 6, "acquisitionType": "ADD", "acquisitionDate": 200},
        {"playerId": 7},
    ]}}]}
    assert DR.acquisitions(roster) == {"5": ["DRAFT", 100], "6": ["ADD", 200]}


def test_attach_never_fails_the_build(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    def boom(*a, **k):
        raise SystemExit("login expired")
    monkeypatch.setattr(DR.A, "espn_get", boom)
    sd = {}
    n = DR.attach(sd, {"season": 2027, "league": "1", "cookies": {}},
                  {"teams": [{"roster": {"entries": [{"playerId": 5, "acquisitionType": "DRAFT", "acquisitionDate": 1}]}}]})
    assert n == (0, 1) and sd["draft"] == {} and sd["acq"] == {"5": ["DRAFT", 1]}


def test_saved_draft_is_reused(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    calls = []
    monkeypatch.setattr(DR.A, "espn_get", lambda *a, **k: calls.append(1) or
                        {"draftDetail": {"drafted": True, "picks": [{"playerId": 9, "overallPickNumber": 3,
                                                                     "roundId": 1, "roundPickNumber": 3, "teamId": 2}]}})
    cfg = {"season": 2027, "league": "1", "cookies": {}}
    assert DR.load(cfg) == {"9": [3, 1, 3, 2, 0]}
    assert DR.load(cfg) == {"9": [3, 1, 3, 2, 0]}
    assert len(calls) == 1
