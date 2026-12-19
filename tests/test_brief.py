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


FA = {"id": 9, "n": "Sam Rinzel", "grp": "D", "tm": "CHI", "ev": "D1", "ppu": 1, "tr": 3.0, "out": 1.6, "own": 10,
      "inj": "ACTIVE"}


def _look(b):
    return [x for x in (b or {}).get("items") or [] if x["k"] == "look"]


def test_out_of_moves_pitches_no_add():
    """User, 2026-12-18, out of moves and shown "Worth a look: Dmitri Simashev ... one to remember for Monday": when no
    add can count, the brief pitches none, and no line says moves can close the gap."""
    out = {"moves": [], "moves_left": 0, "limit": 7}
    clock = {"dates": ["2026-12-18", "2026-12-19", "2026-12-20"]}
    assert not _look(BR.brief(_sd(fas=[dict(FA)], gameplan=out, clock=clock), NOW))
    behind = _sd(gameplan=out, clock=clock, matchup={"me_now": 30.0, "opp_now": 40.0, "opp_id": 5, "opp_name": "Sam's Fellas",
                                                      "days_left": 3}, sb={"games": [{"a": 1, "b": 5, "al": 10, "bl": 16}]})
    wk = BR.brief(behind, NOW)["items"][0]
    assert "Your moves are how" not in wk["t"] and "start everyone who plays" in wk["t"].lower()
    left = BR.brief(_sd(fas=[dict(FA)], gameplan={"moves": [], "moves_left": 2, "limit": 7}), NOW)
    assert _look(left) and _look(left)[0]["d"].endswith("Your call.")


def test_week_locked_pitches_no_add():
    clock = {"dates": ["2026-11-20"], "labels": ["Fri Nov 20"], "lock": [NOW - 3600000]}
    assert not _look(BR.brief(_sd(fas=[dict(FA)], clock=clock, gameplan={"moves": [], "moves_left": 3}), NOW))
    clock = {"dates": ["2026-11-20"], "labels": ["Fri Nov 20"], "lock": [NOW + 3600000]}
    assert _look(BR.brief(_sd(fas=[dict(FA)], clock=clock, gameplan={"moves": [], "moves_left": 3}), NOW))


def test_every_item_is_a_headline_and_one_short_line():
    """User, 2026-12-18: "This explanation is long and this 'brief' isn't so brief". Each item: headline + at most
    T_WORDS words; the story goes in d, behind a tap."""
    me = [{"id": 2, "n": "Mattias Ekholm", "grp": "D", "inj": "ACTIVE", "gp": 20, "gx": 4.0, "ogx": 10.0, "g": 9,
           "ixg": 5.0},
          {"id": 3, "n": "Robert Thomas", "grp": "F", "inj": "OUT", "ret": "2026-11-22"}]
    cases = [_sd(fas=[dict(FA)], mine=me[:1]), _sd(fas=[dict(FA)], mine=me[1:]),
             _sd(sb={"games": [{"a": 1, "b": 5, "al": 10, "bl": 16}]}),
             _sd(sb={"games": [{"a": 1, "b": 5, "al": 12, "bl": 12}]}),
             _sd(matchup={"me_now": 30.0, "opp_now": 40.0, "opp_id": 5, "opp_name": "Sam's Fellas", "days_left": 3}),
             _sd(fas=[dict(FA, gx=-5.0, ogx=-2.0)], mine=[dict(me[0], gx=-5.0, g=1)])]
    seen = set()
    for sd in cases:
        for x in BR.brief(sd, NOW)["items"]:
            seen.add(x["k"])
            assert len(x["t"].split()) <= BR.T_WORDS and len(x["t"]) <= BR.T_CHARS, x["t"]
            assert len(x["b"]) <= 40, x["b"]
            assert x.get("d"), x
    assert seen == {"week", "look", "news"}


def test_never_pitches_a_player_you_just_dropped():
    """User, 2026-12-18: "I just dropped [Simashev] based on the move it told me to make". A recent drop (drp, set by
    recentdrops.py) is never worth a look; one with a real change since (drp_why) comes back and says why."""
    assert not _look(BR.brief(_sd(fas=[dict(FA, drp=1)]), NOW))
    lk = _look(BR.brief(_sd(fas=[dict(FA, drp_why="Up to PP1 since you dropped him.")]), NOW))[0]
    assert lk["b"] == "Worth another look: Sam Rinzel" and lk["t"] == "Up to PP1 since you dropped him."


def test_never_pitches_a_player_whose_role_is_sliding(monkeypatch):
    """Simashev read "ice time up 3.8" on his last-5 average while Sergachev's return had already cut his minutes: the
    same story Ryft used to drop him. A free agent with a drop story is never worth a look."""
    import dropwhy as DW
    monkeypatch.setitem(DW.STATE, "logs", {"9": [[NOW, 0]]})
    monkeypatch.setattr(DW, "story", lambda p: "Sergachev came back Dec 17, and Rinzel slid to the third pair.")
    assert not _look(BR.brief(_sd(fas=[dict(FA)]), NOW))
    monkeypatch.setattr(DW, "story", lambda p: None)
    assert _look(BR.brief(_sd(fas=[dict(FA)]), NOW))
