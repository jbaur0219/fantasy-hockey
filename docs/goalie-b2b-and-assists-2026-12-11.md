# Back-to-back goalie starts and lucky assists (2026-12-11)

**Ask:** (Jack, 2026-12-11) build the expert-playbook upgrades only if they really make the app more accurate.
Both were tested on this season's real games (`proj_data.json.gz` from the "Projection check data" workflow, saved
Dec 9: 80 goalies, 973 of 990 team games with a known starter; 570 skaters, 12,219 games, 9 weeks).

## In plain English
- **Back-to-backs: clearly better.** A goalie started both nights of a back-to-back only 2 times in 88 this season. The
  app gave a team's usual starter (about 80% of starts) roughly an 80% chance on the second night; he actually started
  22%. Now the second night goes mostly to the backup. When tonight's starter is known (Daily Faceoff) and tomorrow is
  the second night, the app now says tonight's starter will most likely rest tomorrow.
- **Lucky assists: a little better, every way we sliced it.** Pulling a player's assists toward what his ice time
  usually produces cut projection error by about 1% (about a quarter of what the goal-luck fix already does), helped in
  7 of 9 weeks, and in both halves of the season. It mostly fixes stars whose projections ran low and low-end players
  whose projections ran high.

What changes for you: goalie pickups and streams stop counting on starters for second nights (and value backups on
them); start chances shown for later days on goalie rows drop or rise to match. Skater values move a little for players
whose assists are far above or below their minutes.

## 1. Back-to-back goalie starts (`dashboard.b2b_start`, used by streams, goalies, expected score)
Share so far = his starts / his team's games before that game. `tools/goalie_b2b_check.py`.

| Share so far | Ordinary games: started | First night | Second night |
|---|---|---|---|
| 0-25% | 27% | 36% | 61% |
| 25-40% | 31% | 20% | 54% |
| 40-60% | 47% | 48% | 52% |
| 60-75% | 67% | 73% | 26% |
| 75%+ | 73% | 71% | 22% |

Rule: ordinary games and first nights keep his season share. Second night: `0.82 - 0.75 x share` (fit on the first half
of the season), or 5% if he starts the first night and 85% if the other goalie does.

Second half of the season (Brier score, lower is better | average miss in start chance):

| | Before | After | After, first night's starter known |
|---|---|---|---|
| Second nights (126) | 0.325 / 0.53 | **0.241 / 0.47** | **0.097 / 0.20** |
| All games (810) | 0.229 / 0.44 | 0.216 / 0.43 | 0.193 / 0.39 |

## 2. Lucky assists (`analyze.assist_luck`, used by analyze and enrich)
Assists per 60 minutes regressed toward the league rate for his position (F 1.28, D 0.93) with 400 minutes of prior;
no ice time -> per game (10 games of prior). Assists are swapped for expected assists in the outlook, exactly as goals
are swapped for expected goals. Leagues that don't score assists are untouched. `tools/proj_check.py` now includes it.

Per-game error (mean squared), lower is better:

| Test | Without | With | Change |
|---|---|---|---|
| App as it was before the Dec 9 spread fix | 0.6966 | 0.6893 | -0.0073 (7 of 9 weeks better) |
| App today (spread 0.9) | 0.6911 | 0.6879 | -0.0031 (6 of 9 weeks; 96% of bootstrap resamples better) |
| Without ESPN's projection (no leak) | | | -0.0182 |
| First / second half of the season | | | -0.0084 / -0.0063 |
| For scale: turning goal luck off | | | +0.015 worse |

By projection tier (app today): bias 0-1 pts/g +0.136 -> +0.065; 2.5+ pts/g -0.107 -> -0.007; 2-2.5 +0.029 -> +0.081
(the one tier that got a bit worse). Prior of 200-1600 minutes all help about the same; 400 picked.

**Limits:** ESPN's season projection inside the outlook knows a little about the future (see
`docs/projection-check-2026-12-09.md`); the assist gain is bigger without it, so the leak isn't flattering it. Goalie
start data only covers the 80 most-owned goalies (98% of team games).
