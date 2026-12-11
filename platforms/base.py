"""
PLATFORM ADAPTER INTERFACE: what the model needs from any fantasy platform, so ESPN is one adapter among several.

The model (core, streams, goalies, planner...) works on plain player records and a LeagueSettings. An adapter's job is
to read a platform's league, rosters, free agents and NHL schedule, and translate them. ESPN (platforms/espn.py) and
Yahoo (platforms/yahoo.py) are built; Fantrax is listed so the shape is clear, and raises NotImplementedError.

Every adapter is READ-ONLY: it never adds, drops, trades or changes anything on the platform.
"""
from dataclasses import dataclass, field

STAT_GOAL, STAT_WIN, STAT_ASSIST = "13", "1", "14"          # ESPN stat ids; other adapters translate their own ids to these
GROUP_SLOT = {"F": "3", "D": "4", "G": "5"}   # ESPN lineup slot used for per-position scoring overrides


@dataclass
class LeagueSettings:
    """A league's rules, in the model's terms. Defaults = the league this app was built for."""
    platform: str = "espn"
    league_id: str = ""
    name: str = ""
    lineup: dict = field(default_factory=lambda: {"F": 9, "D": 5, "UTIL": 1, "G": 2})
    bench: int = 4
    ir: int = 1
    # points per stat (string stat id -> points) and per-slot overrides ({slot id: {stat id: points}})
    scoring: dict = field(default_factory=lambda: {STAT_GOAL: 2.0, STAT_WIN: 4.0})
    overrides: dict = field(default_factory=dict)
    scoring_type: str = "H2H_POINTS"
    # adds: weekly (per matchup) limit, per-day limit, season cap; unlimited = no weekly cap
    moves: dict = field(default_factory=lambda: {"weekly": 7, "per_day": None, "season": None, "unlimited": False})
    waiver_hours: int = None
    matchup_weeks: dict = field(default_factory=dict)      # {matchup period: number of NHL weeks}
    lock: str = None                                         # the platform's lineup lock rule, as it names it
    approx: str = None                                       # anything the model approximates for this league
    fwd_pos: dict = field(default_factory=dict)              # separate C / LW / RW spots ({"C": 2, ...}); also in lineup F
    # categories / roto leagues: the scored categories, [{"id": ESPN stat id, "rev": True when lower is better}]
    cats: list = field(default_factory=list)

    @property
    def weekly(self):
        """True when lineups lock once a week (set the lineup once for the whole matchup) instead of every day."""
        return is_weekly(self.lock)

    @property
    def mode(self):
        """'points' (head-to-head points), 'each' / 'most' (head-to-head categories), 'roto' or 'total'."""
        import cats as CT
        return CT.mode_of(self.scoring_type)

    def points(self, stat, grp=None):
        stat = str(stat)
        if grp and stat in (self.overrides.get(GROUP_SLOT.get(grp, ""), {}) or {}):
            return float(self.overrides[GROUP_SLOT[grp]][stat])
        return float(self.scoring.get(stat, 0.0) or 0.0)

    def goal_points(self, grp="F"):
        return self.points(STAT_GOAL, grp)

    def assist_points(self, grp="F"):
        return self.points(STAT_ASSIST, grp)

    def win_points(self):
        return self.points(STAT_WIN, "G")

    def matchup_days(self, mp):
        return 7 * max(1, int(self.matchup_weeks.get(str(mp)) or 1))


def is_weekly(lock):
    """Is this lock rule a weekly one? ESPN and Yahoo name their rules differently; any rule with WEEK in it locks the
    lineup once per matchup week (YAHOO_WEEKLY from platforms/yahoo.py, ESPN's weekly lock types)."""
    return "WEEK" in str(lock or "").upper()


class Platform:
    """One fantasy platform. Subclasses fill these in; the build only calls them."""
    name = "?"

    def __init__(self, cfg):
        self.cfg = cfg

    def fetch_all(self):
        """{'roster': ..., 'schedules': ..., 'free_agents': ...} in the shapes analyze.py reads (ESPN's today)."""
        raise NotImplementedError

    def fetch_league(self):
        """The league record: settings, teams, matchups, status."""
        raise NotImplementedError

    def settings(self, league):
        """LeagueSettings from the league record, or raise ValueError if they can't be read."""
        raise NotImplementedError


class NotBuilt(Platform):
    def fetch_all(self):
        raise NotImplementedError(f"{self.name} is not supported yet (ESPN only for now)")

    fetch_league = fetch_all

    def settings(self, league):
        raise NotImplementedError(f"{self.name} is not supported yet (ESPN only for now)")


class Fantrax(NotBuilt):
    name = "fantrax"
