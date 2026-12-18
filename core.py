#!/usr/bin/env python3
"""
CORE MOVE PLAN (READ-ONLY): the one plan the whole site uses.

Every tab, the Today screen and the morning alert show the same moves, and they come from here.
Each move also gets a confidence (Strong / Lean, kept for the back-end track record), a one-line reason, and other drops
for the Keep button.

What you see: one list of moves to make, each one a clear "make this move". A move only makes the list when it adds at
least SHOW_NET points this week net of what you give up (LATE_NET in the last LATE_DAYS days, since unused moves
expire) and clears the drop rule for the player it drops. Smaller moves are logged privately (history/, result
"hidden") so the track record can show whether leaving them off cost anything. Injured players (out / IR) go to an open
IR spot instead of being dropped. Each move's reason counts only games that fit in your lineup.

How a move is judged
  gain   = extra points your best daily lineup scores for the rest of this matchup with the move made
  cost   = what you give up after this week, by keeping the new player instead of the one you drop (longterm.py):
             both players' per-game value with streaks taken out, over their teams' real games in the three weeks
             after this matchup, weighted by how likely the dropped player is claimed before you could get him back
  net    = gain - cost. A move is "make this move" when net clears the bar for that drop (drop rules in streams4),
           and "optional" when it adds at least OPTIONAL_MIN.

How the plan is chosen
  1. A greedy plan (best move first, then the next best given the first, and so on).
  2. Local search: re-pick any move, or add one, while that raises the total (lineup points minus costs).
  3. It sticks with the plan from the previous build: a move in the previous plan is only replaced when the new
     choice is better by at least STICKY points, so the plan does not flip-flop between refreshes.
"""
import random
import time
from datetime import date

import analyze as A
import dashboard as D
import dropwhy as DW
import league as L
import longterm as LT
import streams as STR

INF = STR.INF
OPTIONAL_MIN = 0.5        # smallest net gain worth an (optional) move
STICKY = 1.0              # points a new move must beat the previous plan's move by before the plan changes
# How sure the plan is about a move (shown as Strong / Lean / Optional; only Strong moves go in the morning alert)
STRONG_NET = 3.0          # net points that make a move Strong on its own
STRONG_SCHED_NET = 2.0    # ...or this much when the edge comes from extra games (a schedule edge is close to certain)
LEAN_NET = 1.5            # below this a move is Optional, whatever its tier
SHOW_NET = 1.0            # smallest net gain a move needs to be on the plan you see
LATE_NET = 0.5            # ...in the last LATE_DAYS days of the matchup: unused moves expire, so any real gain counts
LATE_DAYS = 3
# Next week counts too (user, 2026-12-08: "someone playing on Saturday or Sunday and then playing 4 games next week would
# be a good add"). The roster you end this matchup with is the roster you start the next one with, so the plan also
# scores each move's effect on next week's best daily lineups (NEXT_DAYS days, the same lineup-fit math as this week),
# weighted by NEXT_W because next week brings fresh moves that could fix part of it. With it on, the long-term cost of
# a drop (longterm.py) starts after next week, so next week is never counted twice. NEXT_W from the simulation in
# docs/next-week-credit-2026-12-08.md.
NEXT_W = 0.15
NEXT_DAYS = 7
HOLD_SLACK = 1.0          # a move already on the plan stays until it falls this far below the bar (no flip-flop)
# 1.0 since 2026-12-17 (was 0.5): add Mittelstadt, drop Moore (~+2, right at the 2.0 bar for a core D) showed at 11:20 and
# was gone by the next refresh when Mittelstadt's projection settled back a little. User: "if it is genuinely a good move
# then why would it not suggest it?" A shown move now stays until its gain about halves, or a fact changes (taken,
# hurt, off the lines, kept, its day locks), and never below OPTIONAL_MIN.
# Reading the matchup (user, 2026-11-27: "If I am up a lot and have a good chance to win, I don't need to pick up a
# goalie and make a risky move like that"). When you are this likely to win already, a goalie add has to do one of two
# things: raise your win chance by SAFE_DP, or be a clear long-term upgrade (LT_EDGE more points than the goalie you
# drop over the weeks after this one). A pure goalie stream in a week that is already won only adds a goalie's swing.
SAFE_WIN = 0.85
SAFE_DP = 0.01
LT_EDGE = 3.0
# Any move, not just goalies (user, 2026-12-11, 93% to win with "drop Nazar for Kartye, +1.6 pts" on the plan: "I thought
# we made it dynamic to where it would adjust moves and risk based on the situation"). When you are SAFE_WIN to win, this
# week's points barely change the result, so a move that drops the better player for after this week must pay back his
# whole gap (longterm.gap), not the discounted cost that assumes you can pick him up again. Moves still on the list that
# add under LEAN_NET are labelled optional in their reason. Only with SAFE_DAYS or fewer days left in the matchup (user,
# same day: "lots can happen being 85% in the beginning of the week").
SAFE_DAYS = 3
# Still too busy (user, 2026-12-12, Fri night at 93% to win: the plan kept three one-game streams, +1.7 / +1.5 / +1.5,
# including dropping Kulich: "I thought we fixed the app suggesting moves like this with 3 days left and 85%"). The
# narrow version above only held a move when the dropped player rated better after this week AND you couldn't re-add
# him, and only called moves under LEAN_NET optional, so +1.5 and up slipped through unmarked. Now, late in a week you
# are SAFE_WIN to win (the number Today shows), a move stays only if it is a clear upgrade for the weeks after (LT_EDGE)
# or adds at least EASE_NET this week, and the second kind says it's optional.
EASE_NET = 3.0
# The other side of it (user, 2026-11-27: use the scouting logic "on the back end to make the risk feature more accurate",
# "taking more chances when im behind"). When you are this unlikely to win, a small move (under the show bar, at least
# BEHIND_FLOOR net points) is shown anyway if it raises your win chance by BEHIND_DP: extra games add swing, and swing is
# what a trailing team needs. Producers keep their own drop bar; IR moves are unchanged.
BEHIND = 0.30
BEHIND_DP = 0.01
BEHIND_FLOOR = 0.3
# The matchup read counts what your opponent can still add by streaming (scout.opponent_upside: their best free agents
# for their open spots, one add a day). Managers don't stream perfectly, so only this share of it is expected.
# A guess, not measured: the backtest can't check it until there are weeks of opponents' moves to compare with.
OPP_STREAM_SHARE = 0.5
IR_STATUSES = {"OUT", "INJURY_RESERVE"}   # injured players ESPN lets you move to an IR spot
# ESPN's expected return date (analyze.injury_return, "ret"). An OUT / IR player whose date falls inside the matchup
# counts from that day on, times the chance he is really back: on the date, the day after, and from then on (user,
# 2026-12-15: Robert Thomas out until Thursday, and the plan still valued Silaev's Thursday-Sunday games in his
# spot). A guess, not measured: no history of ESPN's dates vs real returns exists yet (accuracy.py logs "ret" from
# 2026-12-15 so it can be checked). Kept below 1 because these dates often slip a game or two.
RET_BACK = (0.5, 0.7, 0.8)
ALTS = 3                  # other drops kept for each move, for the "Keep him" button
POOL_SK, POOL_G = 45, 8
DROPS_PER = 7
MAX_PASSES = 4
TIME_BUDGET = 25.0
POLISH_ITERS = 12          # extra rounds to shake the plan out of a local best (Model.polish)
POLISH_SECS = 10.0
SLOTS = L.SLOTS            # this league's lineup (league.py, read from the platform each build)


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------
def per_game(p):
    """Expected points per game going forward (goalies: per team game, so start chance is included)."""
    if p["grp"] == "G":
        return (p.get("out") or 0.0) * (p.get("sp") or 0.5)
    return STR.eff_out(p)


def cost(y, x, fut_games):
    """Points given up after this week by dropping roster player y and keeping free agent x instead (longterm.py)."""
    return LT.cost(y, x, fut_games)


def day_value(F, Dn, G):
    F = sorted(F, reverse=True)
    Dn = sorted(Dn, reverse=True)
    rest = sorted(F[SLOTS["F"]:] + Dn[SLOTS["D"]:], reverse=True)
    return (sum(F[:SLOTS["F"]]) + sum(Dn[:SLOTS["D"]]) + sum(rest[:SLOTS["UTIL"]])
            + sum(sorted(G, reverse=True)[:SLOTS["G"]]))


# ---------------------------------------------------------------------------
# Search (plain lists in, move triples out)
# ---------------------------------------------------------------------------
class Model:
    def __init__(self, base, pool, ndays, nxt_games, per_day=None):
        self.fut = nxt_games
        self.per_day = per_day                  # league limit on adds per day (None: only the weekly limit)
        self.base, self.pool, self.ndays = base, pool, ndays
        self.cost, self._loss = {}, {}
        # next week's per-day values (vt), when the caller asked for them (core.plan(tail=True)); none in old callers
        self.nt = min((len(r.get("vt") or []) for r in list(base) + list(pool)), default=0) if NEXT_W > 0 else 0
        self._t0 = None
        for xi, x in enumerate(pool):
            for yi, b in enumerate(base):
                if b["ok"]:
                    self.cost[(xi, yi)] = cost(b["p"], x["p"], nxt_games)

    # A move's drop is a roster player (yi >= 0, index into base) or, for a chain, a free agent an EARLIER move in the
    # same plan added (yi < 0 is pool player -1 - yi): add A Monday, then drop A for B Wednesday. A chain drop costs
    # nothing long-term (you streamed him) and is only valid while the move that added him stays in the plan.
    def who(self, yi):
        """The player a move drops, shaped like a base row (g, v, ok, bar, p)."""
        if yi >= 0:
            return self.base[yi]
        x = self.pool[-1 - yi]
        return {"g": x["g"], "v": x["v"], "ok": True, "bar": STR.MIN_GAIN, "p": x["p"], "chain": True}

    def c(self, xi, yi):
        return 0.0 if yi < 0 else self.cost[(xi, yi)]

    @staticmethod
    def valid(moves):
        added = {xi: t for xi, t, _ in moves}
        return all(yi >= 0 or added.get(-1 - yi, INF) < t for _, t, yi in moves)

    @staticmethod
    def without(moves, m):
        """`moves` minus m and any chain move that drops a player m added (and so on down the chain)."""
        out, gone = [q for q in moves if q is not m and q != m], {m[0]}
        while True:
            dep = [q for q in out if q[2] < 0 and -1 - q[2] in gone]
            if not dep:
                return out
            gone |= {q[0] for q in dep}
            out = [q for q in out if q not in dep]

    def lineup_total(self, moves):
        leave, adds, xleave = {}, {}, {}
        for xi, t, yi in moves:
            if yi < 0:
                xleave[-1 - yi] = t
            else:
                leave[yi] = t
            adds.setdefault(t, []).append((xi, yi))
        lv = getattr(self, "_lv", None) or {}
        wout = {w: self.base[yi]["rd"] for yi, w in lv.items() if w is not None and yi in leave}
        total, days = 0.0, []
        for d in range(self.ndays):
            F, Dn, G = [], [], []
            for i, b in enumerate(self.base):
                if leave.get(i, INF) > d or self.back_from_ir(i, d):
                    k = 1.0 - self.p_back(d, wout[i]) if i in wout else 1.0
                    (F if b["g"] == "F" else Dn if b["g"] == "D" else G).append(b["v"][d] * k)
            for t, xs in adds.items():
                if t <= d:
                    for xi, yi in xs:
                        if xleave.get(xi, INF) <= d:
                            continue                # streamed out again by a later move
                        x = self.pool[xi]
                        k = 1.0 if lv.get(yi) is not None else self.stay(yi, d)
                        (F if x["g"] == "F" else Dn if x["g"] == "D" else G).append(x["v"][d] * k)
            v = day_value(F, Dn, G)
            days.append(v)
            total += v
        return total, days

    def back_from_ir(self, i, d):
        """Roster player i went to IR on a move but ESPN expects him back by day d (he plays again from then on; his
        values already start at his return day, core.return_values)."""
        b = self.base[i]
        return bool(b.get("ir")) and b.get("rd") is not None and d >= b["rd"]

    @staticmethod
    def p_back(d, rd):
        """Chance a player ESPN expects back on day rd is back by day d (RET_BACK)."""
        return 0.0 if d < rd else RET_BACK[min(d - rd, len(RET_BACK) - 1)]

    def ret_moves(self, moves):
        """IR moves whose injured player ESPN expects back during the matchup: someone leaves the roster then."""
        return [yi for _, _, yi in moves if yi >= 0 and self.base[yi].get("ir") and self.base[yi].get("rd") is not None]

    def leaver_opts(self, yi, moves):
        """Who can leave when IR player yi comes back: the pickup (None) or one of your weakest droppable players
        (user, 2026-12-15: "i guess i dont have to drop the player i pickup for the IR move"). Cheapest three by
        points left after his return plus long-term value."""
        rd = self.base[yi]["rd"]
        gone = {q for _, _, q in moves if q >= 0}
        if not hasattr(self, "_wc"):
            self._wc = {}
        c = []
        for i, b in enumerate(self.base):
            if i in gone or not b["ok"] or b.get("ir") or b.get("claimed") or b.get("kept"):
                continue
            if i not in self._wc:
                p = b["p"]
                self._wc[i] = RET_BACK[-1] * cost(p, {"tm": p.get("tm"), "grp": b["g"], "out": 0.0, "sp": 0.0}, self.fut)
            c.append((sum(b["v"][rd:]) + self._wc[i], i))
        return [None] + [i for _, i in sorted(c)[:3]]

    def stay(self, yi, d):
        """Chance a player added in an IR-opened spot is still yours on day d. The spot is the injured player's: when
        he comes back the pickup is the one who goes (user, 2026-12-15: "i would have to drop someone when thomas comes
        back"), so from the return date he only counts if the injured player isn't back yet (1 - RET_BACK)."""
        if yi < 0:
            return 1.0
        b = self.base[yi]
        if not b.get("ir") or b.get("rd") is None or d < b["rd"]:
            return 1.0
        return 1.0 - RET_BACK[min(d - b["rd"], len(RET_BACK) - 1)]

    def tail_total(self, moves):
        """Next week's lineup points (NEXT_DAYS days) for the roster this plan ends the matchup with."""
        if not self.nt:
            return 0.0
        gone = {yi for _, _, yi in moves if yi >= 0 and not self.back_from_ir(yi, self.ndays)}
        xout = {-1 - yi for _, _, yi in moves if yi < 0}
        lv = getattr(self, "_lv", None) or {}
        wout = {w for yi, w in lv.items() if w is not None and yi in {q for _, _, q in moves}}
        k = 1.0 - RET_BACK[-1]
        rows = [b if i not in wout else {**b, "vt": [v * k for v in b["vt"]]}
                for i, b in enumerate(self.base) if i not in gone] + \
               [self.pool[xi] if lv.get(yi) is not None else self._tail_row(xi, yi)
                for xi, _, yi in moves if xi not in xout]
        tot = 0.0
        for d in range(self.nt):
            F, Dn, G = [], [], []
            for r in rows:
                (F if r["g"] == "F" else Dn if r["g"] == "D" else G).append(r["vt"][d])
            tot += day_value(F, Dn, G)
        return tot

    def _tail_row(self, xi, yi):
        x = self.pool[xi]
        k = self.stay(yi, self.ndays)
        return x if k >= 1.0 else {**x, "vt": [v * k for v in x["vt"]]}

    def nxt(self, moves):
        """What `moves` add to next week's lineup, weighted (NEXT_W); 0 when next week isn't part of this plan."""
        if not self.nt:
            return 0.0
        if self._t0 is None:
            self._t0 = self.tail_total([])
        return NEXT_W * (self.tail_total(moves) - self._t0)

    def score(self, moves):
        if not self.valid(moves):
            return float("-inf")
        rm = self.ret_moves(moves)
        if not rm:
            self._lv = {}
            return self.lineup_total(moves)[0] - sum(self.c(xi, yi) for xi, _, yi in moves) + self.nxt(moves)
        # an injured player back from IR needs a roster spot: try the pickup and your weakest players as the one who
        # leaves then, and keep the best (only the first such move gets the choice; others drop their pickup)
        best, best_lv = None, None
        fixed = {yi: None for yi in rm[1:]}
        cst = sum(self.c(xi, yi) for xi, _, yi in moves)
        for w in self.leaver_opts(rm[0], moves):
            self._lv = {**fixed, rm[0]: w}
            s = self.lineup_total(moves)[0] - cst + self.nxt(moves) - (self._wc.get(w, 0.0) if w is not None else 0.0)
            if best is None or s > best:
                best, best_lv = s, dict(self._lv)
        self._lv = best_lv
        return best

    def loss(self, yi, t):
        """Lineup points lost from day t on by dropping roster player yi alone. Games he would spend on your bench (his
        position already full that day) cost nothing, so a benched player is never ranked as an expensive drop."""
        k = (yi, t)
        if k not in self._loss:
            tot = 0.0
            for d in range(t, self.ndays):
                full, less = ([], [], []), ([], [], [])
                for i, b in enumerate(self.base):
                    j = 0 if b["g"] == "F" else 1 if b["g"] == "D" else 2
                    full[j].append(b["v"][d])
                    if i != yi:
                        less[j].append(b["v"][d])
                tot += day_value(*full) - day_value(*less)
            self._loss[k] = tot
        return self._loss[k]

    def tail_loss(self, yi):
        """Next week's lineup points lost by dropping roster player yi alone (weighted, NEXT_W)."""
        if not self.nt:
            return 0.0
        if not hasattr(self, "_tl"):
            self._tl = {}
        if yi not in self._tl:
            self._tl[yi] = self._tail_without(yi)
        return self._tl[yi]

    def _tail_without(self, yi):
        if self._t0 is None:
            self._t0 = self.tail_total([])
        rows = [b for i, b in enumerate(self.base) if i != yi]
        tot = 0.0
        for d in range(self.nt):
            F, Dn, G = [], [], []
            for r in rows:
                (F if r["g"] == "F" else Dn if r["g"] == "D" else G).append(r["vt"][d])
            tot += day_value(F, Dn, G)
        return NEXT_W * (self._t0 - tot)

    def drop_options(self, xi, t, used_y, moves=()):
        x = self.pool[xi]
        out = []
        chain = []
        for xj, tj, _ in moves:                 # a streamer an earlier move added: free to stream out again
            yj = -1 - xj
            if tj < t and yj not in used_y and xj != xi and (x["g"] == "G" or self.pool[xj]["g"] in ("F", "D")):
                chain.append(yj)
        for i, b in enumerate(self.base):
            if not b["ok"] or i in used_y:
                continue
            if not b.get("ir") and x["g"] == "G" and b["g"] not in ("G", "F", "D"):
                continue                    # a goalie add can take any skater's roster spot (a bench spot is a spot)
            if not b.get("ir") and x["g"] != "G" and b["g"] not in ("F", "D"):
                continue                    # (moving an injured player to IR frees a spot for anyone)
            tl = self.tail_loss(i)
            out.append((self.loss(i, t) + self.cost[(xi, i)] + tl, sum(b["v"][t:]) + self.cost[(xi, i)] + tl, i))
        # Try the cheapest drops by lineup points lost (a player whose games sit on your bench costs nothing) AND by his
        # own points. Lineup loss alone is measured one drop at a time, so it can hide drops that are cheap together;
        # the union never searches less than the old list did.
        by_loss = [i for _, _, i in sorted(out)[:DROPS_PER]]
        by_raw = [i for _, _, i in sorted(out, key=lambda r: (r[1], r[2]))[:DROPS_PER]]
        return by_loss + [i for i in by_raw if i not in by_loss] + chain

    def cands(self, used_x, used_y, moves=()):
        full = set()
        if self.per_day:
            n = {}
            for m in moves:
                n[m[1]] = n.get(m[1], 0) + 1
            full = {t for t, k in n.items() if k >= self.per_day}
        for xi, x in enumerate(self.pool):
            if xi in used_x:
                continue
            for t in range(self.ndays):
                if x["v"][t] <= 0 or (x["waiver"] and t == 0) or t in full:
                    continue
                for yi in self.drop_options(xi, t, used_y, moves):
                    yield (xi, t, yi)

    def greedy(self, k):
        cur, best = [], self.score([])
        for _ in range(k):
            ux, uy = {m[0] for m in cur}, {m[2] for m in cur}
            top, topm = best, None
            for c in self.cands(ux, uy, cur):
                s = self.score(cur + [c])
                if s > top + 0.05:
                    top, topm = s, c
            if topm is None:
                break
            cur.append(topm)
            best = top
        return cur

    def search(self, start, k, keep=(), deadline=None):
        """Hill-climb. Moves in `keep` (the previous plan) get a STICKY head start."""
        keep = set(keep)

        def adj(ms):
            return self.score(ms) + STICKY * sum(1 for m in ms if m in keep)

        cur = list(start)
        best = adj(cur)
        for _ in range(MAX_PASSES):
            improved = False
            for i in range(len(cur)):
                if deadline and time.time() > deadline:
                    return cur
                if any(q[2] == -1 - cur[i][0] for q in cur):
                    continue                    # a later move streams this add out again: replace that one first
                rest = cur[:i] + cur[i + 1:]
                ux, uy = {m[0] for m in rest}, {m[2] for m in rest}
                top, topm = best, None
                for c in self.cands(ux, uy, rest):
                    s = adj(rest + [c])
                    if s > top + 0.05:
                        top, topm = s, c
                if topm is not None:
                    cur[i], best, improved = topm, top, True
            if len(cur) < k:
                ux, uy = {m[0] for m in cur}, {m[2] for m in cur}
                top, topm = best, None
                for c in self.cands(ux, uy, cur):
                    s = adj(cur + [c])
                    if s > top + 0.05:
                        top, topm = s, c
                if topm is not None:
                    cur.append(topm)
                    best, improved = top, True
            if not improved:
                break
        return cur

    def polish(self, moves, k, keep=(), deadline=None):
        """Shake the plan out of a local best: take 1-3 moves out at random, let search() refill, keep it if the
        total (with the STICKY head start for the previous plan) is higher. Fixed seed, so a build is repeatable.
        (Review 2026-12-09: in simulated full weeks the hill-climb alone left 0.35 pts a week on the table, up to 2.2;
        POLISH_ITERS rounds found all of it.)"""
        keep = set(keep)
        rnd = random.Random(0)

        def adj(ms):
            return self.score(ms) + STICKY * sum(1 for m in ms if m in keep)

        best, bs = list(moves), adj(moves)
        cur = list(best)
        for _ in range(POLISH_ITERS):
            if deadline and time.time() > deadline:
                break
            trial = list(cur)
            for _ in range(rnd.choice((1, 2, 3))):
                if trial:
                    trial = self.without(trial, rnd.choice(trial))
            trial = self.search(trial, k, keep=keep, deadline=deadline)
            s = adj(trial)
            if s > bs + 0.05:
                best, bs, cur = trial, s, trial
            elif rnd.random() < 0.3:
                cur = trial
            else:
                cur = list(best)
        return best

    def tier(self, moves, bar):
        """Keep moves that pay off inside the final plan; label each 'make' or 'optional'."""
        moves = list(moves)
        while moves:
            full = self.score(moves)
            worst = None
            for m in moves:
                marg = full - self.score(self.without(moves, m))
                if marg < OPTIONAL_MIN and (worst is None or marg < worst[0]):
                    worst = (marg, m)
            if not worst:
                break
            moves = self.without(moves, worst[1])
        full = self.score(moves)
        out = []
        for m in moves:
            marg = full - self.score(self.without(moves, m))
            out.append((m, round(marg, 2), "make" if marg >= bar(self.who(m[2])) else "optional"))
        return out


# ---------------------------------------------------------------------------
# Glue to the site data
# ---------------------------------------------------------------------------
def team_games(games, abbr, sp0, n):
    """{team: games in the n days starting at scoring period sp0}."""
    out = {}
    for tid, ab in abbr.items():
        out[ab] = sum(1 for i in range(n) if games.get(tid, {}).get(str(sp0 + i)))
    return out


def apply_pending(entries, fas, pending, values_fn):
    """Waiver claims already in with ESPN (pending.py) count as made from the day they process: the player you drop
    leaves `entries` that day, the player you claim joins. Returns the ids of every player a claim touches, so the plan
    never suggests adding the claimed player again or dropping either of them."""
    touched = set()
    by_id = {e["p"]["id"]: e for e in entries}
    fa_by_id = {p["id"]: p for p in fas}
    for pc in pending or []:
        t = max(0, int(pc.get("t", 1)))
        a, d = pc.get("add"), pc.get("drop")
        touched.add(a)
        if d is not None:
            touched.add(d)
            if d in by_id:
                by_id[d]["leave"] = min(by_id[d]["leave"], t)
        px = fa_by_id.get(a)
        if px is not None and a not in by_id:
            e = {"p": px, "v": values_fn(px), "grp": px["grp"], "join": t, "leave": INF}
            entries.append(e)
            by_id[a] = e
    return touched


def returning(mine):
    """Players in an IR spot who are no longer OUT / IR / suspended (day-to-day or healthy). They score nothing there and
    ESPN blocks every add until they leave it, so the plan counts them as back from the first day and makes room for
    them (user, 2026-12-06: Stone and Necas sat in IR and the plan's moves ignored the two drops that costs)."""
    return [p for p in mine or [] if p.get("slot") == "IR" and p.get("inj") not in A.BAD_INJURY]


def roster_room(mine):
    """Open roster spots outside IR (lineup + bench in this league's settings minus players there now)."""
    cap = sum(SLOTS.values()) + int(getattr(L.settings(), "bench", 0) or 0)
    return max(0, cap - sum(1 for p in mine or [] if p.get("slot") != "IR"))


def _week_total(rows, ndays):
    tot = 0.0
    for d in range(ndays):
        F, Dn, G = [], [], []
        for b in rows:
            (F if b["g"] == "F" else Dn if b["g"] == "D" else G).append(b["v"][d])
        tot += day_value(F, Dn, G)
    return tot


def make_room(base, ndays, nxt_games, need, ir_open):
    """Who leaves so the players coming back from IR fit (need = roster spots short). Nothing here uses a weekly move.
    First an injured player outside IR takes a freed IR spot (nobody is dropped); then the drop that costs the fewest
    lineup points this week plus his long-term value over a replacement-level pickup. Drop rules hold (stars, producing
    players and players you kept are never picked) unless nobody else is left. Returns [(base index, "ir" | "drop")]."""
    out, gone = [], set()
    for _ in range(max(0, need)):
        live = [b for i, b in enumerate(base) if i not in gone]
        if ir_open > 0:
            hurt = [(-(b["p"].get("out") or 0), i) for i, b in enumerate(base) if i not in gone and not b.get("ret")
                    and not b.get("claimed") and b["p"].get("inj") in IR_STATUSES]
            if hurt:
                i = min(hurt)[1]
                out.append((i, "ir"))
                gone.add(i)
                ir_open -= 1
                continue
        now = _week_total(live, ndays)
        best = None
        for strict in (True, False):
            for i, b in enumerate(base):
                if i in gone or b.get("claimed") or (strict and not b["ok"]) or (not strict and b.get("ret")):
                    continue
                if not strict and b.get("kept"):
                    continue
                rest = [r for j, r in enumerate(base) if j not in gone and j != i]
                p = b["p"]
                c = (now - _week_total(rest, ndays)) + cost(p, {"tm": p.get("tm"), "grp": b["g"], "out": 0.0, "sp": 0.0},
                                                             nxt_games)
                if best is None or c < best[0] - 1e-9:
                    best = (c, i)
            if best:
                break
        if not best:
            break
        out.append((best[1], "drop"))
        gone.add(best[1])
    return out


def room_plan(base, entries, ndays, nxt_games, mine, ir_free):
    """Apply make_room: removes the players who make room from `base` and `entries` (gone from day 0) and returns
    (rows that went, open IR spots left, the activation list for the page)."""
    back = [b for b in base if b.get("ret")]
    if not back:
        return base, ir_free, []
    need = len(back) - roster_room(mine)
    ir_open = ir_free + len(back)                       # the returning players free their IR spots
    picks = make_room(base, ndays, nxt_games, need, ir_open)
    ir_open -= sum(1 for _, how in picks if how == "ir")
    went = {i for i, _ in picks}
    for i in went:
        base[i]["e"]["leave"] = 0
    pts = {i: _week_total([b for b in base], ndays) - _week_total([b for j, b in enumerate(base) if j != i], ndays)
           for i in went}
    outs = [(base[i], how, pts[i]) for i, how in picks]
    order = sorted([b for b in back if not any(b is o[0] for o in outs)], key=lambda b: -(b["p"].get("out") or 0))
    act = []
    for k, b in enumerate(order):
        o = outs[k] if k < len(outs) else None
        act.append({"back": STR._brief(b["p"]), "out": STR._brief(o[0]["p"]) if o else None,
                    "how": o[1] if o else None, "pts": round(o[2], 1) if o else 0.0,
                    "gb": sum(1 for v in STR.raw(b["v"]) if v > 0)})
    for o in outs[len(order):]:                           # a returning player who is himself the drop
        if o[0].get("ret"):
            act.append({"back": None, "out": STR._brief(o[0]["p"]), "how": "drop", "pts": round(o[2], 1), "gb": 0})
    return [b for i, b in enumerate(base) if i not in went], ir_open, act


def room_out_ids(mine, fas, game, ndays, standings, starters, nxt_games, ir_free=0, pending=None, keep_ids=()):
    """Ids of the players room_plan takes off your roster on day 0 (for the matchup projection before the plan)."""
    if not returning(mine):
        return set()
    entries, base, _ = build_inputs(mine, fas, game, ndays, standings, starters, pending=pending)
    for b in base:
        if b["p"]["id"] in set(keep_ids or ()):
            b["ok"], b["kept"] = False, True
    _, _, act = room_plan(base, entries, ndays, nxt_games, mine, ir_free)
    return {a["out"]["id"] for a in act if a.get("out")}


def tail_values(p, game, ndays, standings, starters, lineup_goalie=False, back=False):
    """Expected points on each of the NEXT_DAYS days after this matchup (next week), same model as this week's values.
    An injured player counts his healthy value times the share of it you are likely to get back (longterm.back_share),
    so dropping an injured star never looks free next week."""
    q = STR._with_eff(p)
    share = 1.0
    if q.get("inj") in A.BAD_INJURY:
        share = RET_BACK[-1] if back else LT.back_share(q)    # back: ESPN expects him back during this matchup
        q = {**q, "inj": "ACTIVE"}
    full = STR.weekly(p, STR._base_values(q, game, ndays + NEXT_DAYS, standings, starters, lineup_goalie=lineup_goalie),
                      game)                               # weekly-lineup leagues: next week's lineup is set once too
    return [round(x * share, 3) for x in full[ndays:]]


def return_day(p, game, ndays):
    """Day index (1..ndays-1) ESPN expects injured player p back on, or None (healthy, no date, a date already passed
    while he is still out, out for the season, or after this matchup)."""
    d0 = getattr(game, "d0", None)
    if not d0 or p.get("inj") not in A.BAD_INJURY or not p.get("ret") or p.get("ret") == "season":
        return None
    try:
        k = (date.fromisoformat(p["ret"]) - date.fromisoformat(d0)).days
    except (TypeError, ValueError):
        return None
    return k if 0 < k < ndays else None


def return_values(p, game, ndays, standings, starters, rd, lineup_goalie=False):
    """Per-day values for an injured player expected back on day rd: nothing before it, then his healthy value times
    the chance he is back (RET_BACK)."""
    v = STR.values({**p, "inj": "ACTIVE"}, game, ndays, standings, starters, lineup_goalie=lineup_goalie)
    return [0.0 if d < rd else x * RET_BACK[min(d - rd, len(RET_BACK) - 1)] for d, x in enumerate(v)]


def _my_values(p, game, ndays, standings, starters):
    lg = p["grp"] == "G" and p["slot"] == "G"
    rd = return_day(p, game, ndays)
    if rd is None:
        return STR.values(p, game, ndays, standings, starters, lineup_goalie=lg), None
    return return_values(p, game, ndays, standings, starters, rd, lineup_goalie=lg), rd


def build_inputs(mine, fas, game, ndays, standings, starters, pending=None, tail=False):
    back_ids = {p["id"] for p in returning(mine)}
    entries = []
    for p in mine:
        if p["slot"] != "IR" or p["id"] in back_ids:
            v, rd = _my_values(p, game, ndays, standings, starters)
            entries.append({"p": p, "v": v, "grp": p["grp"], "join": 0, "leave": INF, "ret": p["id"] in back_ids,
                            "rd": rd})
    touched = apply_pending(entries, fas, pending, lambda p: STR.values(p, game, ndays, standings, starters))
    cand = [{"p": p, "v": STR.values(p, game, ndays, standings, starters), "grp": p["grp"],
             "waiver": p.get("st") == "WAIVERS"} for p in fas if STR.add_ok(p) and p["id"] not in touched]
    sk = sorted((x for x in cand if x["grp"] != "G"), key=lambda x: -sum(x["v"]))[:POOL_SK]
    gk = sorted((x for x in cand if x["grp"] == "G"), key=lambda x: -sum(x["v"]))[:POOL_G]
    pool = [x for x in sk + gk if sum(x["v"]) > 0]
    ref = max([STR.STATE["ref"]] + [sum(1 for v in STR.raw(e["v"]) if v > 0) for e in entries + pool if e["grp"] != "G"])
    base = []
    for e in entries:
        v = e["v"]
        if e["join"] > 0 or e["leave"] < INF:               # a pending claim: he only counts on the days he is on your roster
            v = [x if e["join"] <= d < e["leave"] else 0.0 for d, x in enumerate(v)]
        gl = sum(1 for x in STR.raw(v) if x > 0)
        ok, bar = STR.drop_rule(e["p"], gl, ref)
        claimed = e["p"]["id"] in touched
        if claimed:
            ok = False                                       # a claim in flight: not a drop candidate
        base.append({"g": e["grp"], "v": v, "ok": ok, "bar": bar or STR.MIN_GAIN, "p": e["p"], "e": e, "claimed": claimed,
                     "ret": e.get("ret", False), "rd": e.get("rd")})
    rows = [{"g": x["grp"], "v": x["v"], "waiver": x["waiver"], "p": x["p"], "x": x} for x in pool]
    if tail and NEXT_W > 0:
        for b in base:
            if b["e"]["leave"] >= INF:                       # (a pending claim's dropped player is gone by then)
                b["vt"] = tail_values(b["p"], game, ndays, standings, starters,
                                      lineup_goalie=(b["g"] == "G" and b["p"].get("slot") == "G"),
                                      back=b.get("rd") is not None)
            else:
                b["vt"] = [0.0] * NEXT_DAYS
        for r in rows:
            r["vt"] = tail_values(r["p"], game, ndays, standings, starters)
    return entries, base, rows


def show_bar(t, ndays):
    """Net points a move on day t needs to make the list (lower near the end of the week: unused moves expire)."""
    return LATE_NET if ndays - t <= LATE_DAYS else SHOW_NET


def plan(mine, fas, game, ndays, days, standings, starters, moves_left, nxt_games, prev=None, reasons=True, only_prev=False,
         keep_ids=(), healthy=True, ir_free=0, per_day=None, pending=None, risk=None, tail=False):
    """The plan. prev = [(add_id, day_label, drop_id), ...] from the previous build (kept unless clearly beaten).
    keep_ids: players you chose to keep this week (never suggested as drops). healthy: data was complete enough to call
    a move Strong. nxt_games: {team: games} over the long-term horizon after this matchup (longterm.HORIZON_DAYS).
    risk: {"lead", "sd", "p"} from matchup_projection before any move (see SAFE_WIN); None skips the check."""
    t0 = time.time()
    risk_late = risk if ndays <= SAFE_DAYS else None   # ease off only near the end of the week (SAFE_DAYS)
    entries, base, pool = (build_inputs(mine, fas, game, ndays, standings, starters, pending=pending, tail=True) if tail
                           else build_inputs(mine, fas, game, ndays, standings, starters, pending=pending))
    keep_ids = set(keep_ids or ())
    for b in base:
        if b["p"]["id"] in keep_ids:
            b["ok"] = False
            b["kept"] = True
    # Players back from injury but still in an IR spot come off IR before any add (ESPN blocks adds until then). The
    # players who make room for them leave on day 0 and don't use a move; the moves are planned on the roster after.
    base, ir_free, activate = room_plan(base, entries, ndays, nxt_games, mine, ir_free)
    # Injured players (out / on injured reserve) with an open IR spot: move them to IR instead of dropping them. The add
    # still uses one of your weekly moves, but you lose nobody, so it costs nothing after this week.
    if ir_free:
        hurt = sorted((b for b in base if b["p"].get("inj") in IR_STATUSES and not b.get("claimed")), key=lambda b: -(b["p"].get("out") or 0))
        for b in hurt[:ir_free]:
            b.update(ok=True, ir=True, bar=STR.MIN_GAIN)
    M = Model(base, pool, ndays, nxt_games, per_day=per_day)
    for (xi, yi) in list(M.cost):
        if base[yi].get("ir"):
            M.cost[(xi, yi)] = 0.0
    pi = {x["p"]["id"]: i for i, x in enumerate(pool)}
    bi = {b["p"]["id"]: i for i, b in enumerate(base)}
    keep = []
    for add_id, day, drop_id in (prev or []):
        if add_id not in pi or day not in days:
            continue
        t = days.index(day)
        if drop_id in bi and base[bi[drop_id]]["ok"]:
            yi = bi[drop_id]
        elif drop_id in pi and any(q[0] == pi[drop_id] and q[1] < t for q in keep):
            yi = -1 - pi[drop_id]            # streaming out a player an earlier kept move adds
        else:
            continue
        x = pool[pi[add_id]]
        if x["v"][t] > 0 and not (x["waiver"] and t == 0):
            keep.append((pi[add_id], t, yi))
    if per_day:                           # a previous plan can't break the league's per-day limit either
        n, ok = {}, []
        for m in keep:
            n[m[1]] = n.get(m[1], 0) + 1
            if n[m[1]] <= per_day:
                ok.append(m)
        keep = ok
    keep = keep[:moves_left]
    keep = [q for q in keep if q[2] >= 0 or any(r[0] == -1 - q[2] and r[1] < q[1] for r in keep)]
    if only_prev:                     # data too incomplete to trust new suggestions: keep the last good plan only
        g, starts = keep, [keep]
    else:
        g = M.greedy(moves_left)
        starts = [g] + ([keep] if keep else [])
    best, best_s = None, None
    for st in starts:
        m = st if only_prev else M.search(st, moves_left, keep=keep, deadline=t0 + TIME_BUDGET)
        s = M.score(m) + STICKY * sum(1 for q in m if q in keep)
        if best is None or s > best_s:
            best, best_s = m, s
    if not only_prev:
        best = M.polish(best, moves_left, keep, deadline=time.time() + POLISH_SECS)

    def shows(mv):
        """On the list you see: clears the drop rule for that player and adds at least show_bar() this week."""
        slack = HOLD_SLACK if mv["kept"] else 0.0
        bar = show_bar(mv["t"], ndays)
        need = mv["need"] if mv["need"] > STR.MIN_GAIN else min(mv["need"], bar)   # producers keep their higher bar
        # the bar is cleared on the number you see (net) as well as the move's worth inside the whole plan (marg): a
        # producer's drop can't ride on later moves (a second stream, a later add that benches his last game)
        worth = min(mv["marg"], mv["net"])
        if ahead_hold(mv, risk, nxt_games) or ahead_keep_better(mv, risk_late, nxt_games):
            return False
        if worth >= need - slack and round(mv["net"], 1) >= max(OPTIONAL_MIN, bar - slack):
            mv["behind_only"] = False
            return True
        if mv["need"] <= STR.MIN_GAIN and worth >= BEHIND_FLOOR - slack and behind_keep(mv, risk):
            mv["behind_only"] = True
            return True
        return False

    def sequence(tiers, with_reasons):
        """Moves in day order, each with its own gain (lineup points with the earlier moves made), cost and labels."""
        order = sorted(tiers, key=lambda r: (r[0][1], -r[1]))
        M.score([m for m, _, _ in tiers])         # sets who leaves when an IR player comes back (Model._lv)
        ents = [dict(e) for e in entries]
        by_p = {e["p"]["id"]: e for e in ents}
        days_now = [STR.day_value(STR._active(ents, d)) for d in range(ndays)]
        out = []
        cum = []
        for (xi, t, yi), marg, tier in order:
            nx0 = M.nxt(cum)
            cum.append((xi, t, yi))
            nx = round(M.nxt(cum) - nx0, 2)      # what this move adds to next week's lineup (weighted, NEXT_W)
            x = pool[xi]["x"]
            yid = M.who(yi)["p"]["id"]
            y = next((e for e in reversed(ents) if e["p"]["id"] == yid), None) or by_p[yid]
            c = M.c(xi, yi)
            gain, ca, cd, cda, cdd = 0.0, 0, 0, [], []
            yrd = M.who(yi).get("rd") if M.who(yi).get("ir") else None   # IR move: he is back from this day
            w = (getattr(M, "_lv", None) or {}).get(yi) if yrd is not None else None
            xv = x["v"] if yrd is None or w is not None else [x["v"][d] * M.stay(yi, d) for d in range(ndays)]
            if w is not None:                     # he comes back and your weakest player goes instead of the pickup
                we = next((e for e in reversed(ents) if e["p"]["id"] == M.base[w]["p"]["id"]), None)
                if we is not None:
                    we["v"] = [v * (1.0 - M.p_back(d, yrd)) for d, v in enumerate(we["v"])]   # (counted in this gain)
            for d in range(t, ndays):
                act = STR._active(ents, d, skip=y if yrd is None or d < yrd else None)
                without = STR.day_value(act)
                act.append((x["grp"], xv[d]))
                gain += STR.day_value(act) - days_now[d]
                # games that would actually count in your lineup (a game behind a full position sits on the bench)
                if xv[d] > 0 and (yrd is None or d < yrd) and STR.day_value(act) - without > 0.01:
                    ca += 1
                    cda.append(d)
                if y["v"][d] > 0 and days_now[d] - without > 0.01:
                    cd += 1
                    cdd.append(d)
            mv = {"t": t, "day": days[t], "add": STR._brief(x["p"]), "drop": STR._brief(y["p"]),
                  "gain": round(gain, 2), "cost": c, "nxt": nx, "net": round(gain - c + nx, 2), "marg": marg,
                  "need": M.who(yi)["bar"],
                  "games": sum(1 for i in range(t, ndays) if STR.raw(x["v"])[i] > 0), "waiver": x["waiver"], "tier": tier,
                  "kept": (xi, t, yi) in keep}
            mv["ga"] = mv["games"]
            mv["gd"] = sum(1 for i in range(t, ndays) if STR.raw(y["v"])[i] > 0) if y["p"]["inj"] not in A.BAD_INJURY else 0
            mv["ca"], mv["cd"] = ca, min(cd, mv["gd"])
            if L.weekly():                        # a set-once lineup: all of a player's games count, or none do
                mv["ca"], mv["cd"] = (mv["ga"] if ca else 0), (mv["gd"] if cd else 0)
            mv["pa"], mv["pd"] = _pg(x["v"], t), _pg(y["v"], t)   # per game as the plan values them (reasons)
            mv["ir"] = bool(M.who(yi).get("ir"))
            mv["chain"] = yi < 0                  # drops a player an earlier move on this plan adds
            mv["feeds"] = any(q[0][2] == -1 - xi for q in order)   # a later move streams this add out again
            # how the plan saw the move, logged with it for the backtest (backtest.py): days in the matchup, groups,
            # the show bar for that day and whether it is in the last days
            mv.update(nd=ndays, g=x["grp"], dg=y["grp"], bar=show_bar(t, ndays), late=ndays - t <= LATE_DAYS,
                      cda=cda, cdd=cdd, healthy=healthy)
            mv["_xp"], mv["_yp"] = x["p"], y["p"]
            mv["nxw"] = round(nx / NEXT_W, 1) if NEXT_W > 0 else 0.0    # unweighted: next week's lineup points
            if M.nt:                              # games next week, for the reason line
                xv = pool[xi].get("vt") or []
                yv = M.who(yi).get("vt") or []
                mv["gan"], mv["gdn"] = sum(1 for v in xv if v > 0), sum(1 for v in yv if v > 0)
            mv["ahead"] = ahead_note(mv, risk, nxt_games) or optional_note(mv, risk_late, nxt_games)
            mv["conf"] = confidence(mv, y["p"], healthy, x["p"])
            if with_reasons:
                mv["why1"] = headline(mv, x["p"], y["p"])
                if mv["ahead"]:
                    mv["why1"] += " " + mv["ahead"]
                nw = next_note(mv, x["p"], y["p"])
                if nw:
                    mv["why1"] += " " + nw
                hot = "" if L.cats() else hot_note(x, t, ndays, M.pool, {q[0][0] for q in order})
                if hot:
                    mv["why1"] += " " + hot
                mv["_hot"] = hot
                if reasons:
                    mv["why_add"] = STR._why_add(x, ents, y, t, ndays, days, game, standings)
                    mv["why_drop"] = why_drop(y, t, ndays, c, nxt_games, x["p"])
                mv["lt"] = None if mv["ir"] else LT.assess(y["p"], x["p"], nxt_games, c)   # IR: nothing dropped
            if yrd is not None:
                mv["back"] = days[yrd]
                if w is not None:
                    mv["back_drop"] = STR._brief(M.base[w]["p"])
            out.append(mv)
            y["leave"] = t
            if yrd is not None:                   # back from IR on his expected return day
                ents.append({"p": y["p"], "v": y["v"], "grp": y["grp"], "join": yrd, "leave": INF})
            ents.append({"p": x["p"], "v": xv, "grp": x["grp"], "join": t, "leave": INF})
            days_now = [STR.day_value(STR._active(ents, d)) for d in range(ndays)]
        return out, order, ents

    # Only moves worth making go on the plan. Take the weakest one off and re-check the rest (the others' gains change
    # without it) until every move left clears the bar. Moves already on the plan get HOLD_SLACK of leeway.
    shown, small = list(best), []
    while True:
        tiers = M.tier(shown, lambda b: b["bar"])
        out, order, _ = sequence(tiers, False)
        weak = [(mv["net"], m) for mv, (m, _, _) in zip(out, order) if not shows(mv)]
        if not weak:
            break
        m = min(weak)[1]
        small.append(m)
        shown = M.without([q for q, _, _ in tiers], m)
    base_total, before_days = M.lineup_total([])
    M.score([m for m, _, _ in tiers])
    after_total, after_days = M.lineup_total([m for m, _, _ in tiers])
    out, order, ents = sequence(tiers, True)
    for mv in out:
        shows(mv)                               # sets behind_only: on the list only because you're well behind
        if mv.pop("behind_only", False):
            mv["behind"] = behind_note(mv, risk)
            if mv.get("why1") and mv["behind"]:
                mv["why1"] += " " + mv["behind"]
        if mv["conf"] == "optional":
            mv["conf"] = "lean"                 # every move on the list is one to make: never rated optional
    final = [m for m, _, _ in tiers]
    for mv, (m, _, _) in zip(out, order):
        mv["alts"] = alternatives(M, final, m, days, ndays, healthy)
        cc = None if L.cats() else close_call(M, final, m, days, ndays)
        hot = mv.pop("_hot", "")
        if cc:
            mv["close"] = cc                    # one runner-up line; it replaces the "hotter lately" note
            if hot and mv.get("why1"):
                mv["why1"] = mv["why1"].replace(" " + hot, "")
    # the small moves left off the list, each valued on top of the final plan (back-end log only)
    hidden = []
    without = M.score(final)
    used_x, used_y = {q[0] for q in final}, {q[2] for q in final}
    for (xi, t, yi) in small:
        if xi in used_x or yi in used_y:
            continue
        net = M.score(final + [(xi, t, yi)]) - without
        if net < OPTIONAL_MIN:
            continue
        c = M.c(xi, yi)
        y = M.who(yi)
        hidden.append({"t": t, "day": days[t], "add": STR._brief(pool[xi]["p"]), "drop": STR._brief(y["p"]),
                       "gain": round(net + c, 2), "cost": c, "net": round(net, 2), "conf": "small",
                       "waiver": pool[xi]["waiver"], "nd": ndays, "g": pool[xi]["g"], "dg": y["g"],
                       "need": y["bar"], "bar": show_bar(t, ndays), "late": ndays - t <= LATE_DAYS,
                       "ir": bool(y.get("ir"))})
    for mv in out:
        mv.pop("_xp", None)
        mv.pop("_yp", None)
    return {"base": round(base_total, 1), "total": round(after_total, 1), "gain": round(after_total - base_total, 1),
            "moves": out, "small": hidden, "before_days": before_days, "after_days": after_days, "ents": ents,
            "activate": activate, "ents0": [e for e in entries if e["leave"] > 0]}


NEXT_NOTE = 1.0     # next-week points (weighted) that earn a move its "next week" sentence


def next_note(mv, xp, yp):
    """The sentence a move gets when a real part of its value comes next week (user, 2026-12-08)."""
    nx = mv.get("nxt") or 0.0
    if nx < NEXT_NOTE or "gan" not in mv:
        return ""
    a, d = _last(xp["n"]), _last(yp["n"])
    ga, gd = mv["gan"], mv["gdn"]
    if ga > gd:
        return (f"It keeps paying next week too: {a} has {_games(ga)} then, {d} " + (f"{gd}." if gd else "none.") +
                " Making it now saves next week's moves for other streams.")
    return (f"It keeps paying next week too: {a} is the better player for {_games(ga)} then. "
            "Making it now saves next week's moves for other streams.")


def win_change(mv, risk):
    """How much a move moves your win chance this week: its points shift the mean, and every extra game that counts in
    your lineup adds that game's swing (a goalie start swings far more than a skater game, dashboard.GOALIE_SD)."""
    import math
    if not risk or not risk.get("sd"):
        return None
    unit = 0.6 * D.GOALIE_SD ** 2 if mv.get("g") == "G" else D.SKATER_SD ** 2
    dvar = (mv.get("ca", 0) - mv.get("cd", 0)) * unit
    sd0 = risk["sd"]
    sd1 = math.sqrt(max(1.0, sd0 ** 2 + dvar))
    p0 = D.norm_cdf(risk["lead"] / sd0)
    p1 = D.norm_cdf((risk["lead"] + mv.get("gain", 0.0)) / sd1)
    return p1 - p0


def lt_edge(mv, nxt_games):
    """Points the added player is worth over the dropped one in the weeks after this matchup (streaks taken out)."""
    xp, yp = mv.get("_xp"), mv.get("_yp")
    if not xp or not yp or not nxt_games:
        return 0.0
    return LT.true_pg(xp) * nxt_games.get(xp["tm"], 0) - LT.true_pg(yp) * nxt_games.get(yp["tm"], 0)


def ahead_hold(mv, risk, nxt_games):
    """True when you are already very likely to win and a goalie add neither helps that nor is a long-term upgrade."""
    if not risk or mv.get("g") != "G" or mv.get("ir") or (risk.get("p") or 0) < SAFE_WIN:
        return False
    dp = win_change(mv, risk)
    if dp is not None and dp >= SAFE_DP:
        return False
    return lt_edge(mv, nxt_games) < LT_EDGE


def safe_p(risk):
    """The win chance the ease-off rule reads: the one Today shows (falls back to the plan's own risk read)."""
    if not risk:
        return 0.0
    return risk.get("p_show") if risk.get("p_show") is not None else (risk.get("p") or 0.0)


def ahead_keep_better(mv, risk, nxt_games):
    """True when the week is very likely won (late in the week) and the move only buys a few points this week: it isn't a
    clear upgrade for the weeks after (LT_EDGE) and adds under EASE_NET. Those points barely move a won week, and the
    roster churn (and often a better player out the door) isn't worth it."""
    if not risk or mv.get("ir") or safe_p(risk) < SAFE_WIN:
        return False
    if lt_edge(mv, nxt_games) >= LT_EDGE:
        return False
    return round(mv.get("net", 0.0), 1) < EASE_NET


def optional_note(mv, risk, nxt_games=None):
    """The sentence a move still on the list gets when the week is already very likely won."""
    if not risk or mv.get("ir") or safe_p(risk) < SAFE_WIN:
        return ""
    pct = int(round(safe_p(risk) * 100))
    if lt_edge(mv, nxt_games) >= LT_EDGE:
        return f"You're {pct}% to win already, so this one is about the weeks after."
    return f"You're {pct}% to win already, so this one is optional."


def behind_keep(mv, risk):
    """True when you are well behind and a small move still raises your win chance (it adds games, so it adds swing)."""
    if not risk or mv.get("ir") or (risk.get("p") if risk.get("p") is not None else 1) >= BEHIND:
        return False
    if round(mv.get("net", 0), 1) < BEHIND_FLOOR:
        return False
    dp = win_change(mv, risk)
    return dp is not None and dp >= BEHIND_DP


def behind_note(mv, risk):
    """The sentence a move gets when it is on the list only because you're behind."""
    p = risk.get("p_show", risk.get("p")) if risk else None
    if p is None:
        return ""
    return (f"You're {int(round(p * 100))}% to win this week, so a move that adds games is worth it: you need the "
            f"chances more than the safe points.")


def ahead_note(mv, risk, nxt_games):
    """The sentence a goalie add gets when you're well ahead and it stays on the list for the weeks after."""
    if not risk or mv.get("g") != "G" or mv.get("ir") or (risk.get("p") or 0) < SAFE_WIN:
        return ""
    dp = win_change(mv, risk)
    if dp is not None and dp >= SAFE_DP:
        return ""
    if lt_edge(mv, nxt_games) < LT_EDGE:
        return ""
    return (f"You're {int(round(risk.get('p_show', risk['p']) * 100))}% to win this week already, so this move is about the weeks after, "
            f"not this matchup.")


# ---------------------------------------------------------------------------
# Confidence, the one-line reason, and other drops for the same add
# ---------------------------------------------------------------------------
def day_to_day(p):
    """Listed as hurt but not ruled out (ESPN's DAY_TO_DAY): he may or may not play."""
    return bool(p) and p.get("inj") not in ("ACTIVE", None) and p.get("inj") not in A.BAD_INJURY


def confidence(mv, drop_p, healthy, add_p=None):
    """'strong', 'lean' or 'optional' (back-end track record only; the app shows every planned move the same way)."""
    if mv["tier"] != "make":
        return "optional"
    sched = mv.get("ca", mv["ga"]) > mv.get("cd", mv["gd"]) or drop_p["inj"] in A.BAD_INJURY   # games that count
    net = round(mv["net"], 1)                 # judged on the number the page shows
    if net >= STRONG_NET or (sched and net >= STRONG_SCHED_NET):
        c = "strong"
    elif net >= LEAN_NET:
        c = "lean"
    else:
        c = "optional"
    if c == "strong" and not healthy:
        c = "lean"                        # line or goalie data was missing: never call a move a sure thing
    if c == "strong" and day_to_day(add_p):
        c = "lean"                        # the player you'd add might not play: never a sure thing
    return c


def _pg(v, t):
    """Points a game from day t on, as the plan values them (opponents, home ice and start chance included)."""
    g = [x for x in STR.raw(v)[t:] if x > 0]
    return sum(g) / len(g) if g else 0.0


def _last(n):
    return n.split()[-1] if n else n


def _games(n):
    return f"{n} game{'s' if n != 1 else ''}"


POS_WORD = {"F": "forward", "D": "defense", "G": "goalie"}


def headline(mv, xp, yp):
    """Why this move, in one or two plain sentences an everyday player can trust without knowing the player:
    who he is (team, line and power-play role) and where the points come from. When a player's games would sit on
    your bench (his position is already full that day), it says so: that is often the real reason for a move, and
    comparing games or points a game alone would hide it (e.g. Andersson for Yamamoto, Nov 24: both 3 games, both
    1.5 a game). The points it adds are shown next to it, so they are not repeated here."""
    a, d = _last(xp["n"]), _last(yp["n"])
    ga, gd = mv["ga"], mv["gd"]
    ca, cd = mv.get("ca", ga), mv.get("cd", gd)
    if xp["grp"] == "G":
        who = f"{a} is {xp['tm']}'s {STR._role_text(xp)}, likely to start about {int(round((xp.get('sp') or 0) * 100))}% of their games."
    else:
        role = STR._role_text(xp)
        if role and role not in ("no line role", "not on his team's current lines"):
            who = f"{a} plays on {xp['tm']}'s {role}."
        else:
            who = f"{a} plays for {xp['tm']}."
        rec = xp.get("rec")
        if rec is not None and rec >= 2.0 and (xp.get("gp") or 0) >= 5 and not L.cats():
            who = who[:-1] + f" and is scoring {rec:.1f} pts a game lately."
    if mv.get("chain"):
        # a second stream: the player you added earlier this week is done (or nearly), so his spot goes to the next one
        left = f"has {_games(cd)} left that count" if cd else "has no games left that count"
        why = f"{d} is the stream you add earlier this week and {left}; swap him for {a}, who has {_games(ca)} that count."
    elif mv.get("ir"):
        # short on purpose (user, 2026-12-15: "it gets pretty wordy... makes it seem like we are dropping Thomas")
        why = (f"{d} is {yp['inj'].replace('_', ' ').lower()}: move him to IR, nobody dropped. {a} adds "
               f"{_games(ca)} that count{'s' if ca == 1 else ''}.")
        if mv.get("back"):
            day = mv["back"].split()[0]
            if mv.get("back_drop"):
                why += f" When {d} is back ({day}), drop {_last(mv['back_drop']['n'])} and keep {a}."
            else:
                why += f" {a} fills in until {d} is back ({day})."
    elif yp["inj"] in A.BAD_INJURY:
        why = f"{d} is {yp['inj'].replace('_', ' ').lower()}, and {a} has {_games(ca)} left this week that count."
    elif ca != ga or cd != gd:
        # lineup spots, not talent, decide it: say which games count and why the others don't
        pos = POS_WORD.get(yp["grp"], "lineup")
        why = (f"All {ga} of {a}'s games" if ca == ga else f"Only {ca} of {a}'s {ga} games") + " would count in your lineup."
        if cd == gd:
            why += f" All {gd} of {d}'s count too, but {a} adds more."
        elif cd == 0:
            why += f" None of {d}'s {gd} would: your {pos} spots are already full on his days, so he'd sit on your bench."
        else:
            why += f" Only {cd} of {d}'s {gd} would: on his other days your {pos} spots are already full, so he'd sit on your bench."
    elif ga > gd:
        why = f"{_games(ga)} left this week; {d} has {gd}."
        why = why[0].upper() + why[1:]
    elif L.cats():                                       # categories: the edge is in the categories (cat_note)
        why = f"Both play {ga} more, and {a} does more in the categories you can still win." if ga == gd else \
            f"{a} does more in the categories you can still win, enough to beat {d}'s extra game."
    else:
        pa, pd = mv.get("pa", per_game(xp)), mv.get("pd", per_game(yp))
        if ga == gd and round(pa, 1) == round(pd, 1):
            # same games and the same rounded points a game: never show two equal numbers, give the real edge
            why = f"Both play {ga} more; {a} projects {pa:.2f} pts a game to {d}'s {pd:.2f} (easier opponents or home ice)."
        elif ga == gd:
            why = f"Both play {ga} more; {a} projects {pa:.1f} pts a game to {d}'s {pd:.1f}."
        else:
            why = f"{a} projects {pa:.1f} pts a game to {d}'s {pd:.1f}, enough to beat {d}'s extra game."
    out = who + " " + why
    if L.cats():
        out += cat_note(mv, xp, yp)
    if day_to_day(xp):
        out += f" {a} is day-to-day: check he's playing before you add him."
    return out


def cat_note(mv, xp, yp):
    """Categories / roto: the categories a move helps most this week, in plain words (cats.why)."""
    import cats as CT
    if mv.get("ir") or yp.get("inj") in A.BAD_INJURY:
        helps = CT.why(xp.get("cr"), {}, xp["grp"], yp["grp"], mv.get("ca", mv["ga"]), 0)
    else:
        helps = CT.why(xp.get("cr"), yp.get("cr"), xp["grp"], yp["grp"], mv.get("ca", mv["ga"]), mv.get("cd", mv["gd"]))
    if not helps:
        return ""
    names = [h[0] for h in helps]
    close = all(h[2] in ("tossup", "lean_me", "lean_them") for h in helps)
    what = " and ".join(names)
    if L.mode() == "roto":
        return f" Biggest help: {what}, where you can still climb the standings."
    return f" Biggest help: {what}" + (", which are still up for grabs." if close and len(names) > 1 else
                                        ", which is still up for grabs." if close else ".")


HOT_GAP = 0.8      # a free agent this much hotter lately (pts a game) than the pick is "obviously hot"
HOT_MIN = 2.0      # ... and scoring at least this much lately
HOT_CLOSE = 0.75   # ... and worth at least this share of the pick's points this week (a close call)


def hot_note(x, t, ndays, pool, added):
    """When the plan passes over a clearly hotter free agent in a close call, say so and why, so the pick can be
    trusted (user, 2026-12-06: "add Kartye" while T.J. Hughes scored 2.5 a game lately: "not really trusting that
    kartye suggestion"). Checked on this season's ESPN game logs (2026-12-06): skaters 0.6+ pts a game above their
    season rate over the last 15 days scored at about their season rate the next week (1.75 vs 1.95), not their hot
    rate (2.82), so the plan doesn't chase streaks; this line explains that instead of hiding the hot player."""
    xp = x["p"]
    if xp.get("grp") == "G":
        return ""
    mine = sum(x["v"][t:ndays])
    xr = STR._rec(xp) or 0.0
    best = None
    for k, c in enumerate(pool):
        cp = c["p"]
        if k in added or cp is xp or cp.get("grp") == "G" or cp.get("inj") in A.BAD_INJURY:
            continue
        r = STR._rec(cp)
        if r is None or r < HOT_MIN or r < xr + HOT_GAP:
            continue
        val = sum(c["v"][t:ndays])
        if val <= 0 or val < HOT_CLOSE * mine:
            continue
        if best is None or r > best[0]:
            best = (r, cp, sum(1 for i in range(t, ndays) if STR.raw(c["v"])[i] > 0))
    if not best:
        return ""
    r, cp, g = best
    ga = sum(1 for i in range(t, ndays) if STR.raw(x["v"])[i] > 0)
    a, h = _last(xp["n"]), cp["n"]
    edge = f"plays {_games(g)} to {a}'s {ga}" if g < ga else "projects lower this week"
    return f"{h} is hotter lately ({r:.1f} a game) but {edge}, and streaks like his usually cool off."


CLOSE_GAP = 0.5    # another add this close to the pick (plan points this week) is a close call worth naming
DAY_WORD = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Fri": "Friday",
            "Sat": "Saturday", "Sun": "Sunday"}


def _counted(M, moves, xi, t):
    """Days from t on where pool player xi's game counts in your lineup under `moves` (vs leaving him out)."""
    with_x = M.lineup_total(moves)[1]
    without = M.lineup_total([q for q in moves if q[0] != xi])[1]
    v = STR.raw(M.pool[xi]["v"])
    return {d for d in range(t, M.ndays) if v[d] > 0 and with_x[d] - without[d] > 0.01}


def _game_gap(mine, theirs, days):
    """How the runner-up's counted games compare with the pick's: (pros, cons) phrases."""
    miss, extra = sorted(mine - theirs), sorted(theirs - mine)
    if len(miss) > len(extra):
        if len(miss) == 1:
            return [], [f"no {DAY_WORD.get(days[miss[0]].split()[0], days[miss[0]].split()[0])} game"]
        n = len(miss) - len(extra)
        return [], ["one fewer game" if n == 1 else f"{n} fewer games"]
    if len(extra) > len(miss):
        n = len(extra) - len(miss)
        return ["one more game" if n == 1 else f"{n} more games"], []
    return [], []


def close_call(M, final, m, days, ndays):
    """The best other add for this move's spot and day, when it lands within CLOSE_GAP of the pick (user, 2026-12-15,
    Silaev 1.51 over Bobby Brink 1.50 for Robert Thomas's IR spot: "keep one clear pick, but add a single runner-up
    line when another option is within about half a point", e.g. "Close call: Brink, hotter and on PP1, but no
    Thursday game."). The pick stays the one move to make; this only shows the trade-off. Same day and same drop, so
    the two adds are compared on exactly the move you'd make. None when nothing is that close."""
    xi, t, yi = m
    x = M.pool[xi]
    used = {q[0] for q in final}
    top = M.score(final)
    best = None
    for k, c in enumerate(M.pool):
        if k in used or c["g"] != x["g"] or (c["waiver"] and t == 0) or c["p"].get("inj") in A.BAD_INJURY:
            continue
        if yi >= 0 and (k, yi) not in M.cost:
            continue
        if not any(v > 0 for v in STR.raw(c["v"])[t:ndays]):
            continue
        alt = [(k, t, yi) if q is m or q == m else (q[0], q[1], -1 - k if q[2] == -1 - xi else q[2]) for q in final]
        gap = top - M.score(alt)
        if gap <= CLOSE_GAP and (best is None or gap < best[0]):
            best = (gap, k, alt)
    if best is None:
        return None
    gap, k, alt = best
    xp, cp = x["p"], M.pool[k]["p"]
    pros, cons = _game_gap(_counted(M, final, xi, t), _counted(M, alt, k, t), days)
    rx, rc = STR._rec(xp), STR._rec(cp)
    if rc is not None and rc >= (rx or 0.0) + 0.5:
        pros.append("hotter")
    elif rx is not None and rx >= (rc or 0.0) + 0.5:
        cons.append("colder")
    if cp.get("ppu") == 1 and xp.get("ppu") != 1:
        pros.append("on PP1")
    elif xp.get("ppu") == 1 and cp.get("ppu") != 1:
        cons.append("not on PP1")
    elif str(cp.get("ev") or "")[1:] == "1" and str(xp.get("ev") or "")[1:] != "1":
        pros.append("on the top line" if cp.get("grp") != "D" else "on the top pair")
    pa, pc = _pg(x["v"], t), _pg(M.pool[k]["v"], t)
    if not pros and pc >= pa + 0.15:
        pros.append("more points a game")
    if not cons and pa >= pc + 0.15:
        cons.append("fewer points a game")
    if M.pool[k]["waiver"] and not x["waiver"]:
        cons.append("on waivers")
    pros, cons = pros[:2], cons[:2]
    if pros:
        txt = ", " + " and ".join(pros) + ", but " + (" and ".join(cons) if cons else "a bit lower this week") + "."
    else:
        txt = f", {max(gap, 0.0):.1f} behind" + (" (" + ", ".join(cons) + ")." if cons else ".")
    return {"id": cp["id"], "n": _last(cp["n"]), "txt": txt, "gap": round(max(gap, 0.0), 2)}


def alternatives(M, final, m, days, ndays, healthy):
    """Other drops for this move's add and day, best first, for when you keep the player it drops."""
    xi, t, yi = m
    rest = [q for q in final if q is not m]
    if any(q[2] == -1 - xi for q in rest):
        return []                               # a later move streams this add out again: no simple swap to offer
    used = {q[2] for q in rest}
    without = M.score(rest)
    out = []
    for j, b in enumerate(M.base):
        if j == yi or j in used or not b["ok"] or (xi, j) not in M.cost:
            continue
        xg, bg = M.pool[xi]["g"], b["g"]
        if not b.get("ir") and ((xg == "G" and bg not in ("G", "F", "D")) or (xg != "G" and bg not in ("F", "D"))):
            continue
        net = M.score(rest + [(xi, t, j)]) - without
        sb = show_bar(t, ndays)
        if net < sb or net < (b["bar"] if b["bar"] > STR.MIN_GAIN else sb):
            continue                                    # only offer a swap that would itself make the list
        c = M.cost[(xi, j)]
        xp, yp = M.pool[xi]["p"], b["p"]
        mv = {"t": t, "day": days[t], "add": STR._brief(xp), "drop": STR._brief(yp), "gain": round(net + c, 2),
              "cost": c, "net": round(net, 2), "games": sum(1 for i in range(t, ndays) if STR.raw(M.pool[xi]["v"])[i] > 0),
              "waiver": M.pool[xi]["waiver"], "tier": "make" if net >= b["bar"] else "optional"}
        mv["ga"] = mv["games"]
        mv["gd"] = sum(1 for i in range(t, ndays) if STR.raw(b["v"])[i] > 0) if yp["inj"] not in A.BAD_INJURY else 0
        mv["pa"], mv["pd"] = _pg(M.pool[xi]["v"], t), _pg(b["v"], t)
        mv["ir"] = bool(b.get("ir"))
        mv["conf"] = confidence(mv, yp, healthy, xp)
        mv["why1"] = headline(mv, xp, yp)
        mv["lt"] = LT.assess(yp, xp, M.fut, c)
        out.append(mv)
    out.sort(key=lambda r: -r["net"])
    return out[:ALTS]


def why_drop(y, t, ndays, c, nxt_games, xp):
    p = y["p"]
    gl = sum(1 for i in range(t, ndays) if STR.raw(y["v"])[i] > 0)
    out = []
    if p["inj"] in A.BAD_INJURY:
        out.append(f"{p['n']} is listed {p['inj'].replace('_', ' ').lower()}, so he is not scoring for you.")
    else:
        # The specific story first (user, 2026-12-18: "Sergachev came back and Simashev got bumped back down... the app
        # should give tailored reasons like this instead of such surface level stuff"); the role line follows.
        try:
            s = DW.story(p)
        except Exception:
            s = None
        if s:
            out.append(s)
        role = ("On the " + STR._role_text(p) if p.get("ev") or p.get("ppu") else
                "Not on his team's current lines" if p.get("rl") == "Off lines" else "No line role listed")
        if p["slot"] == "BN":
            role += ", on your bench"
        if p.get("ppg") is not None and not L.cats():
            role += (f", scoring {p['ppg']:.2f} pts a game this season"
                     + (f" ({p['rec']:.2f} over the last 15 days)" if p.get("rec") is not None else ""))
        out.append(role + ".")
        out.append("No games left this week from that day on." if gl == 0 else
                   (f"Only {gl} game{'s' if gl != 1 else ''} left this week." if gl <= 2 else f"{gl} games left this week."))
        out += [r for r in STR._drop_reasons(p, gl, STR.STATE["ref"]) if not r.startswith("Light week")][:2]
        if c >= 0.05:
            out.append(f"Long-term cost already counted: about {L.gain_text(c, plus=False)} over the next three weeks "
                       f"(see Long term).")
        else:
            out.append("No long-term cost: see Long term.")
    return out


def matchup_projection(my_players, opp_players, game, ndays, standings, starters, me_now, opp_now, pending=None,
                       fas=None, room_out=()):
    """Both teams' projected finals and your win chance, from the same daily-lineup model the plan uses. `pending`
    (your waiver claims, pending.py) count as made from the day they process, like in the plan."""
    import math
    back = returning(my_players)            # back from injury, still in IR: counted, minus who makes room (room_plan)
    room_out = set(room_out or ())

    def team(players, mine):
        ents = [{"p": p, "v": STR.values(p, game, ndays, standings, starters,
                                         lineup_goalie=(mine and p["grp"] == "G" and p["slot"] == "G")),
                 "grp": p["grp"], "join": 0, "leave": INF} for p in players
                if (p["slot"] != "IR" or (mine and p in back)) and not (mine and p["id"] in room_out)]
        if mine and pending:
            apply_pending(ents, fas or [], pending, lambda p: STR.values(p, game, ndays, standings, starters))
        mu = var = 0.0
        for d in range(ndays):
            act = [(e["grp"], e["v"][d]) for e in ents if e["join"] <= d < e["leave"] and e["v"][d] > 0]
            mu += STR.day_value(act)
            if L.weekly():      # a set-once week (streams.weekly): the spread comes from each counted player's real games
                act = [(e["grp"], STR.raw(e["v"])[d]) for e in ents if e["join"] <= d < e["leave"] and sum(e["v"]) > 0
                       and STR.raw(e["v"])[d] > 0]
            nf, nd = sum(1 for g, _ in act if g == "F"), sum(1 for g, _ in act if g == "D")
            filled = (min(nf, SLOTS["F"]) + min(nd, SLOTS["D"])
                      + min(SLOTS["UTIL"], max(0, nf - SLOTS["F"]) + max(0, nd - SLOTS["D"])))
            var += filled * D.SKATER_SD ** 2
            var += min(SLOTS["G"], sum(1 for g, v in act if g == "G")) * 0.6 * D.GOALIE_SD ** 2
        return mu, var

    mu_me, v_me = team(my_players, True)
    mu_op, v_op = team(opp_players, False)
    sd = math.sqrt(v_me + v_op) or 1.0
    p = D.norm_cdf((me_now + mu_me - opp_now - mu_op) / sd)
    return {"proj_me": me_now + mu_me, "proj_opp": opp_now + mu_op, "p_win": D.clamp(p, 0.01, 0.99), "sd": sd,
            "rest_me": mu_me, "rest_opp": mu_op}


def win_after(m, extra):
    if not m or not m.get("sd"):
        return None
    return round(D.clamp(D.norm_cdf((m["proj_me"] + extra - m["proj_opp"]) / m["sd"]), 0.01, 0.99), 3)
