# Move search: polish step (branch `advice/stronger-search`)

**Question** (user, 2026-12-08: "start digging into the move search"): does the plan's search (greedy, then hill-climb)
miss better sets of moves?

**How it was checked:** synthetic full weeks (Monday, 7 moves, 12 F + 7 D, 70 free agents, real-looking schedules).
The app's plan was compared with a much stronger search on the exact same inputs (40-60 rounds of taking 1-3 moves out
at random and re-searching).

| Weeks | App alone: avg missed | Weeks missing 0.5+ | Worst | With polish |
|---|---|---|---|---|
| 20 (first seeds) | 0.35 pts | 5 | 2.2 | 0 missed |
| 12 (fresh seeds) | 0.08 pts | 1 | 0.6 | 0 missed (all 12 match) |
| Real Nov 20 snapshot (Fri-Sun, 5 moves) | 0.00 | 0 | 0 | 0 |

**Verdict:** the search is mostly right. It leaves about 0.1-0.35 pts a week on the table, sometimes up to 2. The
polish step (`core.Model.polish`: 12 rounds, fixed seed, capped at 10 s, keeps the previous plan's head start) closed
every gap tested. Cost: 4-10 s more per build, no change on screen.

**Not the search:** the simulated week that looked like "4 moves for +11 when +22 was there" was a different roster,
not a search miss: a weekend move had used up the weak player that next week's best swap needed.

Tests: `tests/test_search_polish.py` (never worse, repeatable, keeps the previous plan's head start, plan end to end).
