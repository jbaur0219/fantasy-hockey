#!/usr/bin/env python3
"""
KEEPER AND DYNASTY LEAGUES (READ-ONLY): what a player is worth beyond this season, and who is too valuable to stream.

In a redraft league (the default, and the league this app was built for) nothing here does anything: every function
below returns the redraft answer, so the plan, the move costs and the trade values are exactly what they were.

League type
  ESPN: settings.draftSettings.keeperCount (and keeperCountFuture, next season's count). 0 = redraft. A league that keeps
        at least DYNASTY_SHARE of its roster is dynasty; fewer is a keeper league.
  Yahoo: no league-wide setting, so the rostered players marked as keepers are counted (most per team).
  Either way the user can set it in Settings > League type (FH_LEAGUE_KIND: auto / redraft / keeper / dynasty), which
  wins over what was read.

Long-term value (per game, the same scale as the "out" projection)
  base  = his per game from here on with hot and cold streaks taken out (longterm.true_pg). A young first-round pick
          who hasn't settled in yet never counts below PROSPECT_FLOOR of a typical free agent.
  next seasons: base grows or fades each year by age (AGE_STEP; goalies peak GOALIE_SHIFT years later), plus a
          prospect bump for young high draft picks (PEDIGREE).
  dv    = the average per game over the next SEASONS seasons, each season weighted DISC^t (further = less sure).
  future points = dv-weighted points over those seasons x FUT_W (a later season is partly fixable by trades and the
          draft, so it is never counted in full against one week's stream).

How it changes the advice (keeper and dynasty only)
  - Protected players are never offered as a stream drop: in a keeper league the players you'd keep (your top
    keepers by dv, worth more than a free agent); in dynasty anyone clearly above a free agent long term
    (dv >= PROTECT x replacement) or a young first-round pick (age <= PROSPECT_AGE, pick <= PROSPECT_PICK).
  - Everyone else: dropping him also costs his future points above what a free agent gives long term, weighted by
    how likely he is claimed (longterm.cost adds future_cost). In a keeper league only the bubble keepers (the next
    BUBBLE after your keepers) carry that cost; the rest have no future in your league.
  - Trade lab blends this season's value with dv (site data "dyn"), so a deal is judged on the long run too.
"""
import os

KINDS = ("redraft", "keeper", "dynasty")
DYNASTY_SHARE = 0.5          # keeping half the roster or more = dynasty
SEASONS = {"keeper": 1, "dynasty": 3}
DISC = 0.8                   # each later season counts 80% of the one before
WEEKS = 26                   # weeks in a fantasy regular season, for Trade lab
GAMES = 82                   # games a season (goalies: per team game, start chance is already in the per game)
FUT_W = 0.25                 # share of future points that counts against one move
FIX_SHARE = 0.35             # same as longterm.FIX_SHARE: lost even when he is still a free agent later
PROTECT = 1.2                # dynasty: dv this far above a free agent = never a stream drop
PROSPECT_AGE, PROSPECT_PICK = 23, 32
PROSPECT_FLOOR = 0.9
BUBBLE = 2
GOALIE_SHIFT = 2             # goalies age like a skater two years younger
# change in per game from one season to the next, by age at the start of it (skaters)
AGE_STEP = ((20, 0.15), (21, 0.12), (22, 0.08), (23, 0.05), (24, 0.03), (27, 0.0), (28, -0.02), (29, -0.04),
            (30, -0.05), (31, -0.07), (32, -0.09), (99, -0.12))
PEDIGREE = ((10, 0.05), (32, 0.03))   # extra growth a year while young: top-10 pick, first round

MODE = {"kind": "redraft", "keepers": 0, "source": "default", "read": "redraft", "keep_ids": set(), "bubble_ids": set()}


def repl(grp):
    """What a typical free agent gives per game (goalies per team game), read from longterm.REPLACEMENT at call time so
    anything that scales it to the league's scoring applies here too."""
    import longterm as LT
    r = LT.REPLACEMENT.get(grp, LT.REPLACEMENT.get("F", 1.45))
    return r * 0.5 if grp == "G" else r


def reset():
    MODE.update(kind="redraft", keepers=0, source="default", read="redraft", keep_ids=set(), bubble_ids=set())


def active():
    return MODE["kind"] in ("keeper", "dynasty")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def detect(league, roster_size):
    """(kind, keepers) read from the league record (ESPN shape; the Yahoo adapter fills draftSettings the same way)."""
    ds = ((league or {}).get("settings") or {}).get("draftSettings") or {}
    n = max(_int(ds.get("keeperCount")) or 0, _int(ds.get("keeperCountFuture")) or 0)
    if n <= 0:
        return "redraft", 0
    if roster_size and n >= DYNASTY_SHARE * roster_size:
        return "dynasty", n
    return "keeper", n


def install(league, roster_size, override=None):
    """Set this build's league type. override: what the user chose in Settings (None / 'auto' = what was read)."""
    reset()
    kind, n = detect(league, roster_size)
    MODE.update(kind=kind, keepers=n, source="league settings" if n else "default", read=kind)
    ov = str(override or os.environ.get("FH_LEAGUE_KIND") or "").strip().lower()
    if ov in KINDS:
        MODE.update(kind=ov, source="you set it")
        if ov == "keeper" and not MODE["keepers"]:
            MODE["keepers"] = max(1, round(roster_size / 4)) if roster_size else 4   # a typical keeper count
        if ov == "redraft":
            MODE["keepers"] = 0
    return MODE["kind"]


def summary():
    if not active():
        return "league type: redraft" + (" (you set it)" if MODE["source"] == "you set it" else "")
    n = f", {MODE['keepers']} keepers" if MODE["kind"] == "keeper" else ""
    return f"league type: {MODE['kind']}{n} ({MODE['source']})"


def page_data():
    return {"kind": MODE["kind"], "read": MODE["read"], "keepers": MODE["keepers"], "set": MODE["source"] == "you set it"}


# ---------------------------------------------------------------- value
def _step(age):
    for a, s in AGE_STEP:
        if age <= a:
            return s
    return AGE_STEP[-1][1]


def growth(age, grp, pick=None):
    """Change in per game over the coming year for a player this age (None: no change, age unknown)."""
    if age is None:
        return 0.0
    a = age - (GOALIE_SHIFT if grp == "G" else 0)
    g = _step(int(a))
    if pick and age <= PROSPECT_AGE:
        for top, extra in PEDIGREE:
            if pick <= top:
                g += extra
                break
    return g


def prospect(p):
    age, pick = p.get("age"), p.get("dpk")
    return age is not None and pick is not None and age <= PROSPECT_AGE and 0 < pick <= PROSPECT_PICK


def base_pg(p):
    """Per game from here on, streaks taken out (goalies per team game)."""
    out = p.get("out") or 0.0
    v = out * (p.get("sp") or 0.5) if p.get("grp") == "G" else out
    if prospect(p) and p.get("grp") != "G":
        v = max(v, PROSPECT_FLOOR * repl(p.get("grp")))
    return v


def seasons(kind=None):
    return SEASONS.get(kind or MODE["kind"], 0)


def per_season(p, kind=None):
    """[per game next season, the season after, ...] for this league type."""
    v, age, out = base_pg(p), p.get("age"), []
    for t in range(seasons(kind)):
        v *= 1 + growth(None if age is None else age + t, p.get("grp"), p.get("dpk"))
        out.append(max(0.0, v))
    return out


def dv(p, kind=None):
    """Long-term per game: the next seasons' per game, nearer seasons counting more. None in redraft."""
    vs = per_season(p, kind)
    if not vs:
        return None
    w = [DISC ** (t + 1) for t in range(len(vs))]
    return sum(a * b for a, b in zip(vs, w)) / sum(w)


def future_pts(p, kind=None):
    vs = per_season(p, kind)
    return sum(v * GAMES * DISC ** (t + 1) for t, v in enumerate(vs)) * FUT_W


def repl_future(grp, kind=None):
    n = seasons(kind)
    return repl(grp) * GAMES * FUT_W * sum(DISC ** (t + 1) for t in range(n))


# ---------------------------------------------------------------- your roster
def mark(mine):
    """Pick the protected and bubble players on your roster (call once per build, before the plan)."""
    MODE["keep_ids"], MODE["bubble_ids"] = set(), set()
    if not active():
        return
    ranked = sorted(mine, key=lambda p: -(dv(p) or 0))
    if MODE["kind"] == "keeper":
        k = MODE["keepers"]
        above = [p for p in ranked if (dv(p) or 0) > repl(p.get("grp"))]
        MODE["keep_ids"] = {p["id"] for p in above[:k]}
        MODE["bubble_ids"] = {p["id"] for p in ranked[k:k + BUBBLE]}
    else:
        for p in ranked:
            if (dv(p) or 0) >= PROTECT * repl(p.get("grp")) or prospect(p):
                MODE["keep_ids"].add(p["id"])
        MODE["bubble_ids"] = {p["id"] for p in mine} - MODE["keep_ids"]


def protected(p):
    return active() and p.get("id") in MODE["keep_ids"]


def future_cost(y, x, gone):
    """Future points lost by dropping roster player y for free agent x. 0 in redraft and for anyone with no future in
    your league. gone: chance y is claimed before you could get him back (longterm.gone_chance)."""
    if not active() or y.get("id") not in MODE["bubble_ids"] | MODE["keep_ids"]:
        return 0.0
    grp = y.get("grp")
    gap = future_pts(y) - max(future_pts(x), repl_future(grp))
    return max(0.0, gap) * (FIX_SHARE + (1 - FIX_SHARE) * gone)


def trade_weight(roster_size):
    """For Trade lab: {kind, w}. w = weeks of future seasons a trade value counts next to this season's weeks left
    (a season ~ WEEKS weeks, each later one DISC less sure). In a keeper league only the kept share of a roster carries
    over, so w is scaled by keepers / roster size. The app blends: (weeks left x out + w x dv) / (weeks left + w)."""
    share = 1.0 if MODE["kind"] == "dynasty" else min(1.0, MODE["keepers"] / max(1, roster_size or 1))
    w = WEEKS * sum(DISC ** (t + 1) for t in range(seasons())) * share
    return {"kind": MODE["kind"], "w": round(w, 2)}


def why(p):
    """One plain line on a player's long-term outlook, for the move reasons. None in redraft."""
    if not active():
        return None
    age, d, base = p.get("age"), dv(p), base_pg(p)
    last = (p.get("n") or "He").split()[-1]
    kind = "keeper" if MODE["kind"] == "keeper" else "dynasty"
    if d is None:
        return None
    trend = "rising" if d > base * 1.03 else ("fading" if d < base * 0.97 else "steady")
    a = f", age {age:.0f}" if age is not None else ""
    pk = " (a first-round pick)" if prospect(p) else ""
    return f"Long term in your {kind} league: {last}{a}{pk} is {trend}, about {d:.2f} pts a game over the next " \
           f"{'season' if seasons() == 1 else f'{seasons()} seasons'}."
