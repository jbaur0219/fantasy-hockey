"""Your brief (brief.py): Ryft's daily note on Today and its line in the morning push."""
import brief as BR

NOW = 1795280400000   # Nov 20 2026, midday ET


def _sd(**kw):
    sd = {"matchup": {"me_now": 50.0, "opp_now": 40.0, "opp_id": 5, "opp_name": "Sam's Fellas", "days_left": 3},
          "sb": {"games": [{"a": 1, "b": 5, "al": 20, "bl": 14}]}, "gameplan": {"moves": []}, "fas": [], "mine": []}
    sd.update(kw)
    return sd


def test_week_story_from_games_left():
    b = BR.brief(_sd(), NOW)
    assert b["items"][0]["k"] == "week" and "6 more games left" in b["items"][0]["b"]


def test_no_brief_when_nothing_to_say():
    sd = _sd(matchup=None)
    assert BR.brief(sd, NOW) is None and BR.push_line(None) is None


def test_free_agent_worth_a_look_never_says_add_and_skips_planned_adds():
    fa = {"id": 9, "n": "Sam Rinzel", "grp": "D", "tm": "CHI", "ev": "D1", "ppu": 1, "tr": 3.0, "out": 1.6, "own": 10,
          "inj": "ACTIVE"}
    b = BR.brief(_sd(fas=[fa]), NOW)
    look = [x for x in b["items"] if x["k"] == "look"][0]
    assert "Rinzel" in look["b"] and "add" not in look["t"].lower()
    assert BR.push_line(b).startswith("Worth a look")
    planned = _sd(fas=[fa], gameplan={"moves": [{"add": {"id": 9}}]})
    assert not [x for x in BR.brief(planned, NOW)["items"] if x["k"] == "look"]


def test_player_due_back_beats_luck():
    me = [{"id": 1, "n": "Robert Thomas", "grp": "F", "inj": "OUT", "ret": "2026-11-22"},
          {"id": 2, "n": "Mattias Ekholm", "grp": "D", "inj": "ACTIVE", "gp": 20, "gx": 2.0, "ogx": 10.0, "g": 3,
           "ixg": 1.0}]
    news = [x for x in BR.brief(_sd(mine=me), NOW)["items"] if x["k"] == "news"][0]
    assert news["b"].startswith("Thomas is due back") and news["imp"] is True
    news = [x for x in BR.brief(_sd(mine=me[1:]), NOW)["items"] if x["k"] == "news"][0]
    assert "running hot" in news["b"] and not news.get("imp")


def test_out_of_moves_changes_the_words():
    """User, 2026-12-18, after his last of 7 moves: replies should fit the situation, not one stock line. Out of moves,
    the free agent is one to remember for when moves reset, and no line says moves can close the gap."""
    fa = {"id": 9, "n": "Sam Rinzel", "grp": "D", "tm": "CHI", "ev": "D1", "ppu": 1, "tr": 3.0, "out": 1.6, "own": 10,
          "inj": "ACTIVE"}
    out = {"moves": [], "moves_left": 0, "limit": 7}
    clock = {"dates": ["2026-12-18", "2026-12-19", "2026-12-20"]}
    b = BR.brief(_sd(fas=[fa], gameplan=out, clock=clock), NOW)
    look = [x for x in b["items"] if x["k"] == "look"][0]
    assert "out of moves" in look["t"] and "for Monday" in look["t"] and "Your call" not in look["t"]
    behind = _sd(gameplan=out, clock=clock, matchup={"me_now": 30.0, "opp_now": 40.0, "opp_id": 5, "opp_name": "Sam's Fellas",
                                                      "days_left": 3}, sb={"games": [{"a": 1, "b": 5, "al": 10, "bl": 16}]})
    wk = BR.brief(behind, NOW)["items"][0]
    assert "Your moves are how" not in wk["t"] and "starting everyone who plays" in wk["t"]
    left = BR.brief(_sd(fas=[fa], gameplan={"moves": [], "moves_left": 2, "limit": 7}), NOW)
    assert [x for x in left["items"] if x["k"] == "look"][0]["t"].endswith("Your call.")


def test_week_locked_free_agent_waits_for_next_week():
    """Once every lineup of the week is locked, a pickup can't play for you, so the free agent is for next week."""
    fa = {"id": 9, "n": "Sam Rinzel", "grp": "D", "tm": "CHI", "ev": "D1", "ppu": 1, "tr": 3.0, "out": 1.6, "own": 10,
          "inj": "ACTIVE"}
    clock = {"dates": ["2026-11-20"], "labels": ["Fri Nov 20"], "lock": [NOW - 3600000]}
    look = [x for x in BR.brief(_sd(fas=[fa], clock=clock, gameplan={"moves": [], "moves_left": 3}), NOW)["items"]
            if x["k"] == "look"][0]
    assert "Every lineup this week is locked" in look["t"] and "for Saturday" in look["t"]
    clock = {"dates": ["2026-11-20"], "labels": ["Fri Nov 20"], "lock": [NOW + 3600000]}
    look = [x for x in BR.brief(_sd(fas=[fa], clock=clock, gameplan={"moves": [], "moves_left": 3}), NOW)["items"]
            if x["k"] == "look"][0]
    assert look["t"].endswith("Your call.")
