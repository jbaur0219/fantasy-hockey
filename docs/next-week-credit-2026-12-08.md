# Next week counts too (branch `advice/next-week-credit`)

**Asked for** (user, 2026-12-08 11:15 PM): "Does the app account for next week as well? Like someone playing on
Saturday or Sunday and then playing 4 games next week would be a good add?" Then: "make the apps suggestions the best
it can possibly be".

**What it did before:** next week only counted as a cost. `longterm.cost` floors the gap at zero, so a drop that hurts
later was marked down, but an add that helps later got nothing. A Saturday add with 4 games next week only made the
list if his weekend games alone cleared the late bar, and moves left on Sunday expired unused. The Sunday next-week
preview was planned on its own and could spend a next-week move on a player today's plan already adds.

**What changes**
- The plan also scores each move's effect on next week's best daily lineups (7 days, the same lineup-fit math as this
  week: a game that would sit on your bench counts for nothing). That number is weighted by `core.NEXT_W = 0.15`,
  because next week brings fresh moves that can fix most of it.
- The long-term cost of a drop now starts after next week, so next week is never counted twice.
- Injured players count next week at their healthy value times the share you are likely to get back
  (`longterm.back_share`), so dropping an injured star never looks free.
- Each move carries `nxt` (weighted, inside `net`) and `nxw` (next week's lineup points, unweighted). The opened move
  row says "He also adds about X next week while he stays on your roster." when it's 0.5+; the reason line adds "It
  keeps paying next week too: ..." when the weighted credit is 1.0+.
- The next-week preview counts this week's planned moves as made (`weekplan.next_week`).

**Evidence** (`tools/sim_next_week.py`): synthetic league with random NHL-like schedules (busy Tue/Thu/Sat), 12 F +
7 D rosters, 70 free agents, drop rules on the weaker players. Each trial plans this week's last days with and without
the credit, then plans next week with a full 7 moves from the roster that results (today's app), and scores this
week's rest + next week.

| Plan starts | Trials | Weight | This week | This + next week | Better / worse weeks |
|---|---|---|---|---|---|
| Fri-Sun | 300 | 0.15 | -0.12 | **+0.57** | 158 / 66 |
| Fri-Sun | 300 | 0.25 | -0.33 | +0.57 | 162 / 72 |
| Fri-Sun | 300 | 0.50 | -0.86 | +0.36 | 162 / 104 |
| Fri-Sun | 300 | 1.00 | -1.73 | -0.06 | 150 / 135 |
| Fri-Sun, new seeds | 300 | 0.15 | -0.07 | **+0.42** | 130 / 80 |
| Mon-Thu, new seeds | 200 | 0.15 | -0.22 | +0.36 | 83 / 73 |

- 0.15 is the best trade: almost nothing given up this week, and the later weeks' roster is no worse (+0.09 / +0.06
  lineup points over weeks 3-5). Heavier weights give away this week's points for next week, which next week's own
  moves mostly fix anyway.
- Keeping next week inside the long-term cost as well (double counting the downside) did slightly better on two weeks
  but left a weaker roster for the weeks after (-0.43 to -0.83), so it was not used.
- The worst weeks (-6 to -10) come from next week's planner, not this change: a weekend move uses up a weak drop
  candidate that next week's plan would have used for a bigger swap.
- Not modelled, and both favor the change in real life: free agents other managers grab before Monday, and moves
  that would otherwise expire.
- Replayed on the saved Nov 20 ESPN snapshot (a Fri-Sun matchup end): same three moves as before; Rinzel for Zegras now
  shows +3.7 next week (net 2.59 -> 3.14).
- Tests: `tests/test_next_week_credit.py` (7). Full suite 394 passed; the 4 alert tests need pywebpush, as before.
