# Fantasy Hockey Manager

A read-only advisor for an ESPN fantasy hockey league. It reads the league, public NHL stats, MoneyPuck expected goals
and DailyFaceoff lines and goalie starts. Then it builds one phone-friendly page with the day's moves, the week's plan,
goalie calls, streams and trade ideas. It never adds, drops, trades or changes anything in ESPN.

## How it runs

- **Watcher** (`.github/workflows/watch.yml`, `watch.py`): one long job that checks every 10 minutes whether to
  rebuild. It rebuilds in the morning (with the push alert), 4 hours before the first game, at the first puck drop,
  and after the last game. Before it ends it starts the next watcher. It alerts your phone if the site goes 14 hours
  without updating.
- **Build** (`.github/workflows/daily.yml`, `build.py`): reads everything, builds `site/`, publishes it to GitHub Pages,
  and saves `plan_state.json`, `cache/` (the last good DailyFaceoff data) and `history/` (moves made or missed).
- **App updates** (`.github/workflows/publish-app.yml`): on every change to `main`. If only the app changed (`web/`,
  `pwa/`, `pwa.py`, `site_builder.py`) it republishes the app next to the live data with no ESPN build (live in about
  30 seconds). If the model changed it starts a full build instead.
- **The app updates itself**: the published site is an app shell (`index.html` + `app.<code>.js/.css`, kept on the
  phone so it opens instantly) plus `data.json`. `version.json` names the live code and data; the open app checks it
  every minute and when it comes back on screen, and reloads itself at a quiet moment, keeping your tab and scroll.
- **Live tonight**: the Today tab reads ESPN's public NHL scoreboard in the browser (every 45 seconds while a game
  you care about is on) and shows scores plus roughly how many points your starters and your opponent's have so far.
- **Preview**: run the build with `mode=preview` on a branch. It builds without publishing and saves the page and a
  snapshot of every web response to `preview/` on that branch.

## Where things are

| File | What it does |
|---|---|
| `league.py`, `platforms/` | The league's rules (lineup slots, add limits, scoring) read from the platform each build; `platforms/espn.py` is the ESPN adapter |
| `analyze.py` | Reads ESPN, scores players in this league's points system, base outlook per game |
| `enrich.py`, `starters.py`, `roles.py` | NHL.com / MoneyPuck stats, today's starting goalies, line and power-play roles |
| `dashboard.py` | Matchup, schedule helpers, the daily add-lock clock, lineup alerts, standings |
| `streams.py` | Player values per day, drop and add rules, Streams and Swap lab data |
| `core.py` | **The one move plan** (gain, long-term cost, search, sticky plan), only moves worth at least 1.5 pts make the list (smaller ones are logged privately), each move's plain-English reason and other drops for the Keep button, and the win-chance model |
| `longterm.py` | Long-term impact of a stream: per game with streaks taken out, the next 3 weeks of games, and the chance the dropped player gets claimed. Feeds the plan's long-term cost and the Long term section on moves and Try a swap |
| `keep.py` | Players you chose to keep this week (the Keep button sends them as the `keep` input; saved in `keep.json`) |
| `record.py` | Track record: scores every suggested move after its games (made and skipped), finals in `history/results.json` |
| `backtest.py` | Back-end only: scores every logged suggestion (shown and hidden) against what happened and says where the plan's bars (SHOW_NET, LATE_NET, goalies) should move, only when 15+ scored moves next to a bar say so clearly. Writes `history/backtest.md` / `.json` after each build; `python tools/backtest.py [history_dir]` runs it offline |
| `ledger.py` | Back-end lifetime stats from the move log: `history/lifetime.json` and `history/moves.csv` (every move, opens in Excel). Not published to the site or shown in the app |
| `goalies.py` | Start / bench for each goalie, every day of the matchup |
| `gamelog.py` | Each player's recent games from ESPN (this league's points per game), saved as `site/gamelog.json` for the Game log tab and Compare |
| `pool.py` | Every other player ESPN lists (deep free agents, waivers, injured), saved as `site/pool.json` for the search on the Players tab; loaded only when you search |
| `gameplan.py`, `weekplan.py`, `planner.py`, `edge.py`, `playercard.py` | Data for the Game plan, week memory, planner, schedule table, player card |
| `site_builder.py` + `web/` | The page: `web/page.html`, `web/app.css`, `web/app.js`. Published split (shell + `data.json` + `version.json`); `full.html` is a one-file copy for the test tools |
| `scheduler.py`, `watch.py`, `notify.py`, `pwa.py` | When to rebuild, the watcher, push alerts, phone-app files |
| `netcache.py`, `tools/`, `tests/` | Record and replay builds, compare two builds, phone-size smoke test, rule tests |

## Testing a change

```
FH_RECORD=snap.json.gz python build.py                    # a real build that also saves every web response
sh tools/replay.sh snap.json.gz plan_state.json out.html  # rebuild offline from it, exactly (one-file page)
python tools/compare.py before.html after.html             # page code + data differences
python tools/smoke.py out.html shots/                      # every tab at iPhone size, script errors, screenshots
python -m pytest -q tests                                 # also runs on GitHub for every PR (Tests check)
```

Secrets: `ESPN_2` and `SWID` (ESPN login cookies), `PUSH_CONFIG` (push alerts). The league and team default to
`LEAGUE_ID=557638258`, `TEAM_ID=1`, `PLATFORM=espn`. Each build reads the league's own rules through a platform adapter
(`platforms/`: ESPN built, Yahoo and Fantrax stubs) into `league.py`: lineup slots (every module reads `league.SLOTS`),
bench and IR spots, weekly / per-day / season add limits (`dashboard.move_budget`), matchup lengths and scoring. Leagues
with separate C / LW / RW slots are modelled with those counted as forward slots (the health badge says so). If the
settings can't be read the build keeps this league's layout (9 F / 5 D / 1 UTIL / 2 G) and the badge says that too.

## Sign-in (accounts)

The server has real accounts (auth.py): scrypt-hashed passwords, a 180-day HttpOnly session cookie, rate-limited
sign-in, one-time invite codes. Railway Variables:

- `OWNER_USER`, `OWNER_PASSWORD`: your account, made on boot (changing the password signs every device out).
- `AUTH=1`: require sign-in for the app, data and every API. Leave unset and the app works exactly as before; only
  the owner pages need sign-in: `/admin/backtest` (where the plan's bars should move), `/admin/lifetime` (track
  record), `/admin/invite` (make a code for a friend).

Every account sees the owner's league for now; per-user leagues need per-user ESPN builds (not built yet).
