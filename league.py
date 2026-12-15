#!/usr/bin/env python3
"""
LEAGUE SETTINGS (READ-ONLY): the rules of the league the app is advising, read from the platform (ESPN today, see
platforms/) on every build, so nothing about one league is baked into the model.

What it holds (platforms.base.LeagueSettings)
  slots        starting lineup: forwards (F), defense (D), utility skater (UTIL), goalies (G); plus bench and IR spots.
               Leagues with separate C / LW / RW slots are counted as forward slots (the model groups forwards
               together); `approx` says so, and the app shows it.
  scoring      points per stat (ESPN stat id -> points), with goalie overrides. The luck adjustment uses the goal value.
  moves        weekly add limit, per-day limit, season cap (dashboard.move_budget reads these).
  days         matchup length per matchup period.
  lock         daily (the default: set lineups each day) or weekly (set once for the whole matchup week). In a weekly
               league the whole week locks at its first puck drop: no lineup change or add counts until next week, the
               plan values a lineup chosen once for the week (streams.values), and adds are only for a week's first day.

Every module that needs a slot count reads league.SLOTS (one shared dict, updated in place by install()), so a build
for any league uses that league's lineup everywhere: the plan, the day tables, the reasons and the win chance.
Defaults match the league this app was built for (9 F / 5 D / 1 UTIL / 2 G, 2 points a goal); a build whose settings
can't be read keeps them and the health badge says so.
"""
import importlib

from platforms.base import LeagueSettings

DEFAULT = LeagueSettings()
SLOTS = dict(DEFAULT.lineup)            # {"F": 9, "D": 5, "UTIL": 1, "G": 2}: shared, updated in place
STATE = {"settings": DEFAULT, "known": False, "note": None, "scale": {"sk": 1.0, "g": 1.0}}
WEEK = {}                               # weekly leagues: {"start", "end": scoring periods of this matchup, "lock": first puck ms}

# ---------------------------------------------------------------------------
# Scoring scale (2026-12-11, "make this app compatible with literally every type of fantasy hockey league")
# ---------------------------------------------------------------------------
# The advice's cut-offs (what a free agent gives, the star line, the smallest move worth making...) were tuned to the
# league this app was built for. A league that scores everything at half the points would have its stars look like
# free agents. So each league gets a scale: what a typical rostered player's game is worth under ITS scoring, divided
# by what the same game is worth under the home league's scoring. Every point cut-off is multiplied by it.
# The home league's scale is exactly 1.0, so its advice is unchanged; anything within SNAP of 1.0 is also treated as
# 1.0 (small scoring differences such as a game-winning-goal bonus don't move the bars).
# A typical rostered player's game, by ESPN stat id (other platforms translate to these ids).
REF_SKATER = {"13": 0.28, "14": 0.42, "15": 0.0, "17": 0.5, "18": 0.07, "19": 0.13, "20": 0.005, "21": 0.005,
              "22": 0.05, "23": 4.0, "24": 4.0, "28": 0.002, "29": 2.4, "31": 1.4, "32": 0.9, "38": 0.2, "39": 0.01}
REF_GOALIE = {"1": 0.47, "2": 0.38, "3": 28.0, "4": 2.9, "6": 25.1, "7": 0.06, "9": 0.1}
# The home league's points for those stats (the values the cut-offs were tuned on: roles.py's 2 G / 1 A / 0.5 PPP /
# 0.5 BLK / 0.1 SOG plus about 0.1 a hit, and 4 a goalie win).
HOME_SKATER = {"13": 2.0, "14": 1.0, "38": 0.5, "32": 0.5, "29": 0.1, "31": 0.1}
HOME_GOALIE = {"1": 4.0}
SNAP = 0.12
SCALE_MIN, SCALE_MAX = 0.25, 6.0
# (module, attribute, which scale) for every point cut-off the advice uses. Dicts are scaled per entry; REPLACEMENT's
# goalie entry follows the goalie scale.
SCALED = [
    ("streams", "REPLACEMENT", "mixed"), ("streams", "PROTECT_GOALIE", "g"), ("streams", "MIN_GAIN", "sk"),
    ("streams", "CORE_GAIN", "sk"), ("streams", "DEPTH_GAIN", "sk"), ("streams", "STAR_OUT", "sk"),
    ("streams", "CORE_EDGE", "sk"),
    ("streams", "SPREAD_MID", "sk"),
    ("roles", "KEEP_PPG", "sk"), ("roles", "KEEP_REC", "sk"), ("roles", "HIT_ADJ", "sk"),
    ("longterm", "REPLACEMENT", "mixed"), ("longterm", "LUCK_GOALS", "sk"),
    ("core", "OPTIONAL_MIN", "sk"), ("core", "STICKY", "sk"), ("core", "STRONG_NET", "sk"),
    ("core", "STRONG_SCHED_NET", "sk"), ("core", "LEAN_NET", "sk"), ("core", "SHOW_NET", "sk"),
    ("core", "LATE_NET", "sk"), ("core", "HOLD_SLACK", "sk"), ("core", "LT_EDGE", "sk"),
    ("core", "BEHIND_FLOOR", "sk"), ("core", "NEXT_NOTE", "sk"), ("core", "HOT_GAP", "sk"), ("core", "HOT_MIN", "sk"),
    ("scout", "SHOW", "sk"),
]
_BASE = {}


def _value(line, settings, grp):
    return sum(n * settings.points(stat, grp) for stat, n in line.items())


def _ratio(mine, home):
    if home <= 0 or mine <= 0:                  # a league that doesn't score this side at all: leave the bars alone
        return 1.0
    k = mine / home
    if abs(k - 1.0) <= SNAP:
        return 1.0
    return round(min(SCALE_MAX, max(SCALE_MIN, k)), 3)


def compute_scale(settings):
    """{"sk": skater scale, "g": goalie scale} for a league's scoring (1.0 = the home league's scale)."""
    if not isinstance(settings, LeagueSettings):
        return {"sk": 1.0, "g": 1.0}
    if settings.mode in ("each", "most", "roto"):        # category values are put on the home scale (cats.REF_FA)
        return {"sk": 1.0, "g": 1.0}
    home_sk = sum(n * HOME_SKATER.get(st, 0.0) for st, n in REF_SKATER.items())
    home_g = sum(n * HOME_GOALIE.get(st, 0.0) for st, n in REF_GOALIE.items())
    sk = (_value(REF_SKATER, settings, "F") + _value(REF_SKATER, settings, "D")) / 2
    return {"sk": _ratio(sk, home_sk), "g": _ratio(_value(REF_GOALIE, settings, "G"), home_g)}


def _scaled(base, which, k):
    if isinstance(base, dict):
        return {g: v * (k["g"] if (which == "mixed" and g == "G") else k["sk"]) for g, v in base.items()}
    return base * k["g" if which == "g" else "sk"]


def apply_scale(k):
    """Set every point cut-off in SCALED to its home value times the league's scale (home values when k is 1.0)."""
    STATE["scale"] = dict(k)
    for mod, attr, which in SCALED:
        try:
            m = importlib.import_module(mod)
        except ImportError:
            continue
        if not hasattr(m, attr):
            continue
        key = (mod, attr)
        if key not in _BASE:
            v = getattr(m, attr)
            _BASE[key] = dict(v) if isinstance(v, dict) else v
        base = _BASE[key]
        if isinstance(base, dict):
            cur = getattr(m, attr)              # update in place: other modules may hold the same dict
            cur.clear()
            cur.update(_scaled(base, which, k))
        else:
            setattr(m, attr, _scaled(base, which, k))


def scale():
    """The active league's scale, {"sk": ..., "g": ...}."""
    return dict(STATE["scale"])


def install(settings, known=True, note=None):
    """Make `settings` the active league's rules for this build."""
    s = settings if isinstance(settings, LeagueSettings) else DEFAULT
    STATE.update(settings=s, known=bool(known and isinstance(settings, LeagueSettings)), note=note)
    SLOTS.clear()
    SLOTS.update(s.lineup)
    WEEK.clear()
    apply_scale(compute_scale(s) if STATE["known"] else {"sk": 1.0, "g": 1.0})
    return s


def weekly():
    """True when this league's lineups lock once a week instead of every day."""
    return bool(STATE["settings"].weekly)


def set_week(start, end, lock_ms):
    """This matchup's scoring periods and its first puck drop (weekly leagues lock the whole week then)."""
    WEEK.clear()
    WEEK.update(start=int(start), end=int(end), lock=lock_ms)


def week_locked(now_ms):
    """Weekly league and this matchup week's first game has started: nothing changes until next week."""
    return weekly() and bool(WEEK.get("lock")) and now_ms >= WEEK["lock"]


def week_of(sp):
    """(index of sp's matchup week counting this one as 0, first scoring period of that week); None if unknown."""
    if not WEEK:
        return None
    if sp < WEEK["start"]:
        return None
    if sp <= WEEK["end"]:
        return 0, WEEK["start"]
    k = (sp - WEEK["end"] - 1) // 7
    return k + 1, WEEK["end"] + 1 + 7 * k


def reset():
    install(DEFAULT, known=False)


def settings():
    return STATE["settings"]


def mode():
    """'points' for head-to-head points leagues (the model's home); 'each' / 'most' / 'roto' / 'total' otherwise."""
    return STATE["settings"].mode


def cats():
    """The scored categories of a categories or roto league ([] in a points league)."""
    s = STATE["settings"]
    return list(s.cats) if s.mode in ("each", "most", "roto") else []


def gain_text(x, plus=True):
    """A gain on the advice's scale, in the league's own terms: "+3.2 pts" in a points league; in a categories league
    the categories it adds ("+0.3 cats"), the matchup win chance in a most-categories league ("+4% to win"), roto
    standings points in roto ("+0.4 roto pts")."""
    sign = "+" if plus and x >= 0 else ""
    m = mode()
    if not cats():
        return f"{sign}{x:.1f} pts"
    import cats as CT
    k = CT.STATE["k"] if CT.STATE["ready"] else 0
    u = x / k if k else 0.0
    if m == "most":
        return f"{sign}{u * 100:.0f}% to win"
    if m == "roto":
        return f"{sign}{u:.2f} roto pts"
    return f"{sign}{u:.2f} cats"


def goal_points():
    """Points for a goal (skaters), used to swap real goals for expected goals in the luck adjustment."""
    return STATE["settings"].goal_points()


def win_points():
    """Points for a goalie win (used to turn a goalie's win chance into fantasy points). In a categories or roto
    league: this week's value of a win in the Wins category, on the advice's scale (cats.py)."""
    if cats():
        import cats as CT
        return CT.win_value()
    return STATE["settings"].win_points()


def summary():
    s = STATE["settings"]
    if not STATE["known"]:
        return "league settings: not read, using the defaults (9 F, 5 D, 1 UTIL, 2 G)"
    lim = "no weekly limit" if s.moves.get("unlimited") else (
        f"{s.moves.get('per_day')} add(s) per NHL game day, pooled for the matchup" if s.moves.get("per_day") else f"{s.moves.get('weekly')} adds a matchup")
    return (f"league settings ({s.platform}): {s.lineup['F']} F, {s.lineup['D']} D, {s.lineup['UTIL']} UTIL, "
            f"{s.lineup['G']} G, {s.bench} bench, {s.ir} IR; {lim}; goal {s.goal_points():g} pts"
            + ("; weekly lineups" if s.weekly else "")
            + f"; scoring scale skaters {STATE['scale']['sk']:.2f}, goalies {STATE['scale']['g']:.2f}"
            + (f"; {s.approx}" if s.approx else ""))


def page_data():
    """The small summary the app shows (and the health badge uses)."""
    s = STATE["settings"]
    out = {"known": STATE["known"], "platform": s.platform, "lineup": dict(s.lineup), "bench": s.bench, "ir": s.ir,
           "approx": s.approx, "note": STATE["note"], "scale": dict(STATE["scale"]),
           "pos": dict(getattr(s, "fwd_pos", None) or {})}
    if s.weekly:
        out["weekly"] = 1                     # the app words lineups and moves for a set-once week (app.js wkly())
        if WEEK.get("lock"):
            out["wlock"] = WEEK["lock"]
    if s.mode == "total":
        out["mode"] = "total"
    if cats():                                          # categories / roto only: points leagues' page data is unchanged
        import cats as CT
        out["mode"] = s.mode
        out["k"] = round(CT.STATE["k"], 4) if CT.STATE["ready"] else None
        out["cats"] = [{"id": c["id"], "l": CT.label(c["id"]), "n": CT.name(c["id"]), "rev": bool(c.get("rev"))}
                       for c in cats()]
    return out

