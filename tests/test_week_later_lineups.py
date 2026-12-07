"""Set lineup for the week: after a day is set, ESPN's lineup on that day and every later day comes back (2026-12-07)."""
import espn_write as W

CFG = {"team": 1, "league": 1, "season": 2027, "cookies": {}}


def _get_for(days):
    def get(url, cookies, params=None, headers=None):
        sp = dict(params)["scoringPeriodId"]
        if sp not in days:
            raise RuntimeError("down")
        return {"scoringPeriodId": 70, "teams": [{"id": 1, "roster": {"entries": [
            {"playerId": pid, "lineupSlotId": slot, "playerPoolEntry": {"player": {"fullName": str(pid)}}}
            for pid, slot in days[sp].items()]}}]}
    return get


def test_reads_this_and_later_days():
    get = _get_for({73: {10: 3, 11: 7}, 74: {10: 7, 11: 6}, 75: {10: 3, 11: 3}})
    fl = W.later_lineups(CFG, 73, 75, get)
    assert fl == {"73": {"10": "F", "11": "BN"}, "74": {"10": "BN", "11": "UTIL"}, "75": {"10": "F", "11": "F"}}


def test_unreadable_day_left_out_and_no_upto():
    get = _get_for({73: {10: 3}})
    assert W.later_lineups(CFG, 73, 74, get) == {"73": {"10": "F"}}
    assert W.later_lineups(CFG, 73, None, get) == {}
