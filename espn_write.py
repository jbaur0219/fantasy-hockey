#!/usr/bin/env python3
"""
MAKE THE CHANGE IN ESPN (the app's only write to ESPN; user, 2026-11-30: "could we get this app to actually make the
changes it is suggesting on espn?" ... "yep. build this all").

Three kinds of change, each only after a tap and a confirm in the app:
  lineup   start a bench player in a lineup spot (in place of a player who goes to the bench, or in an open spot),
           on today or any later day of the matchup (ESPN keeps one lineup per day). Free, doesn't use a move, and can be
           changed back until the player's game starts.
  add      add a free agent, dropping a player (or after moving an injured player to IR). Uses the day's add; a dropped
           player goes to waivers, so it can't be undone.
  claim    put in a waiver claim (the same items as an add, type WAIVER). ESPN processes it overnight; it can be
           cancelled in ESPN until then.

How ESPN takes a change: ESPN's own site POSTs a "transaction" to
  https://lm-api-writes.fantasy.espn.com/apis/v3/games/fhl/seasons/<season>/segments/0/leagues/<league>/transactions/
with the same espn_s2 / SWID cookies the reads use:
  {"isLeagueManager": false, "teamId": 1, "type": "ROSTER" | "FUTURE_ROSTER" | "FREEAGENT" | "WAIVER",
   "memberId": SWID, "scoringPeriodId": day, "executionType": "EXECUTE", "items": [...]}
  ROSTER items:     {"playerId", "type": "LINEUP", "fromLineupSlotId", "toLineupSlotId"}
  A lineup for TODAY is type ROSTER; a lineup for a LATER day is type FUTURE_ROSTER with that day's scoringPeriodId.
  (Captured from ESPN's own site on 2026-11-30 with the request blocked before it left the page: today's swap sent
  ROSTER / 63, Tuesday's swap FUTURE_ROSTER / 64, an add FREEAGENT / 63 with headers X-Fantasy-Source: kona and
  X-Fantasy-Platform: espn-fantasy-web. Sending ROSTER for a later day gets "400 Invalid Input", which the first real
  try from the app hit.)
  FREEAGENT/WAIVER: {"playerId", "type": "ADD", "toTeamId": team} and {"playerId", "type": "DROP", "fromTeamId": team}
The add/drop DROP item and the WAIVER type come from community projects (ESPN's site was only captured up to the ADD). ESPN answers with the transaction (status EXECUTED, or PENDING for a claim) or an error list.

Never trusted on its own word: after ESPN says yes, the change is read back from ESPN (the day's roster, or the pending
claim) and the app is told "Done" only when ESPN shows it. Every request is checked against ESPN's own current roster
first (the player you start is on your bench that day, the player you drop is yours, the spot exists and is open), so a
stale page can't send a wrong change. One change at a time, and the same change twice within two minutes is not sent
again. Every attempt is written to a log (server: espn_writes.json, owner page /admin/espn).
"""
import json
import unicodedata
import time

import analyze as A

READ = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}/segments/0/leagues/{league}"
WRITE = "https://lm-api-writes.fantasy.espn.com/apis/v3/games/fhl/seasons/{season}/segments/0/leagues/{league}/transactions/"
BENCH = 7
LINEUP_NAMES = ("F", "D", "UTIL", "G")


class WriteError(Exception):
    """A change that wasn't made, with a plain-English reason for the app."""


# ------------------------------------------------------------------ talking to ESPN
def _get(cfg, params, get=None, headers=None, what="your team", tries=3, sleep=time.sleep):
    """One read from ESPN. ESPN's read server has brief hiccups (errors 5xx/429, dropped connections): try again
    twice before giving up. A refusal (4xx) isn't retried. The message says which check failed and ESPN's code."""
    get = get or (lambda *a, **kw: A.espn_get(*a, tries=1, **kw))   # this loop does the retrying
    for i in range(tries):
        try:
            if headers:
                return get(READ.format(**cfg), cfg["cookies"], params=params, headers=headers)
            return get(READ.format(**cfg), cfg["cookies"], params=params)
        except SystemExit:
            raise WriteError("ESPN turned down the sign-in. The ESPN cookies on the server need replacing.")
        except Exception as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code is not None and code < 500 and code != 429 or i == tries - 1:
                why = f"error {code}" if code else type(e).__name__
                raise WriteError(f"Couldn't read {what} from ESPN ({why}). Nothing was changed.")
            sleep(1.0 * (i + 1))


def _post(cfg, body):
    import requests
    h = {"Content-Type": "application/json", "Accept": "application/json", "X-Fantasy-Source": "kona",
         "X-Fantasy-Platform": "espn-fantasy-web", "Origin": "https://fantasy.espn.com",
         "Referer": f"https://fantasy.espn.com/hockey/team?leagueId={cfg['league']}&teamId={cfg['team']}"}
    r = requests.post(WRITE.format(**cfg), cookies=cfg["cookies"], data=json.dumps(body), headers=h, timeout=30)
    try:
        js = r.json()
    except ValueError:
        js = None
    return r.status_code, js


def espn_message(status, js):
    """ESPN's error answer in plain English."""
    msgs, types = [], []
    if isinstance(js, dict):
        for d in js.get("details") or []:
            if isinstance(d, dict):
                msgs.append(str(d.get("message") or ""))
                types.append(str(d.get("type") or d.get("shortMessage") or ""))
        msgs += [str(m) for m in js.get("messages") or [] if m]
    blob = " ".join(msgs + types).upper()
    if status in (401, 403):
        return "ESPN turned down the sign-in. The ESPN cookies on the server need replacing."
    if "LOCK" in blob or "GAME_STARTED" in blob or "IN_PROGRESS" in blob:
        return "ESPN says that player's game has already started, so he can't be moved for this day."
    if "ACQUISITION" in blob or "LIMIT_REACHED" in blob or "MAX_ACQ" in blob:
        return "ESPN says you've used the add you're allowed for this period."
    if "ROSTER_FULL" in blob or "ROSTER_LIMIT" in blob or "TOO_MANY" in blob:
        return "ESPN says your roster would be over the limit."
    if "WAIVER" in blob and "FREEAGENT" not in blob and "ON_WAIVERS" in blob:
        return "ESPN says he's on waivers, so he needs a claim instead of an add."
    if "NOT_AVAILABLE" in blob or "OWNED" in blob or "ON_ROSTER" in blob:
        return "ESPN says that player isn't available any more."
    if "ELIGIB" in blob or "INVALID_SLOT" in blob:
        return "ESPN says he can't play that lineup spot."
    text = next((m for m in msgs if m.strip()), "")
    return (f"ESPN said no: {text}" if text else f"ESPN said no (error {status}).")[:240]


# ------------------------------------------------------------------ reading what ESPN has now
def roster_day(cfg, sp, get=None):
    """{"sp": ESPN's current scoring period, "players": {id: {slot, elig, name, inj}}} for your team on day sp."""
    js = _get(cfg, [("view", "mRoster"), ("forTeamId", cfg["team"]), ("scoringPeriodId", sp)], get, what="your roster")
    team = next((t for t in (js or {}).get("teams") or [] if t.get("id") == cfg["team"]), None)
    if not team:
        raise WriteError("Couldn't read your roster from ESPN. Nothing was changed.")
    out = {}
    for e in (team.get("roster") or {}).get("entries") or []:
        pl = (e.get("playerPoolEntry") or {}).get("player") or {}
        pid = e.get("playerId")
        if pid is None:
            continue
        out[pid] = {"slot": e.get("lineupSlotId"), "elig": [s for s in pl.get("eligibleSlots") or [] if isinstance(s, int)],
                    "name": pl.get("fullName") or str(pid), "inj": pl.get("injuryStatus") or e.get("injuryStatus")}
    return {"sp": (js or {}).get("scoringPeriodId"), "players": out}


def _pick(js, pid):
    for p in (js or {}).get("players") or [] if isinstance(js, dict) else []:
        pl = p.get("player") or {}
        if p.get("id") == pid or pl.get("id") == pid:
            return {"name": pl.get("fullName") or "", "team": p.get("onTeamId") or 0, "status": p.get("status") or ""}
    return None


def player_info(cfg, pid, get=None, sleep=time.sleep):
    """ESPN's own record of one player: {"name", "team" (0 = nobody's), "status" (FREEAGENT / WAIVERS / ONTEAM)}.
    Read right before an add so the app never adds someone other than the player it showed you.
    ESPN doesn't document a one-player read and refused the first shape live (2026-12-01), so: the player card
    (the shape the game logs use), then the free-agent list the app reads every day, found by id."""
    tries = [("kona_playercard", {"players": {"filterIds": {"value": [pid]}}}),
             ("kona_player_info", {"players": {"filterIds": {"value": [pid]}, "limit": 5}})]
    last = None
    for view, flt in tries:
        try:
            got = _pick(_get(cfg, [("view", view)], get, headers={"x-fantasy-filter": json.dumps(flt)},
                             what="the player you're adding", sleep=sleep), pid)
        except WriteError as e:
            last = e
            continue
        if got:
            return got
    flt = {"players": {"filterStatus": {"value": ["FREEAGENT", "WAIVERS"]}, "filterSlotIds": {"value": list(range(0, 26))},
                       "limit": 2500, "sortPercOwned": {"sortPriority": 1, "sortAsc": False}}}
    js = _get(cfg, [("view", "kona_player_info")], get, headers={"x-fantasy-filter": json.dumps(flt)},
              what="the free agents", sleep=sleep)
    got = _pick(js, pid)
    if got:
        if got["status"] not in ("FREEAGENT", "WAIVERS"):
            got["status"] = "FREEAGENT"
        return got
    if last and not (js or {}).get("players"):
        raise last
    raise WriteError("That player isn't a free agent or on waivers in ESPN now. Nothing was changed. Refresh and try again.")


def norm_name(n):
    """'Charle-Édouard D'Astous' -> 'charleedouarddastous': letters only, no accents, lower case."""
    t = unicodedata.normalize("NFKD", str(n or ""))
    return "".join(c for c in t if c.isalpha()).lower()


def same_player(shown, espn_name):
    """The name the app showed you matches ESPN's name for that id (no name sent = nothing to compare)."""
    return not shown or norm_name(shown) == norm_name(espn_name)


def _check_names(req, players):
    """Refuse before sending if any player id in the request isn't the player the app showed (by name)."""
    names = req.get("names") or {}
    for k in ("start", "bench", "drop", "ir", "back", "swap"):
        pid = req.get(k)
        if pid is None or not names.get(k):
            continue
        espn = (players.get(pid) or {}).get("name")
        if espn and not same_player(names[k], espn):
            raise WriteError(f"The app showed {names[k]}, but ESPN has {espn} for that player. Nothing was changed. "
                             "Refresh and try again.")


def slot_counts(cfg, get=None):
    js = _get(cfg, [("view", "mSettings")], get, what="your lineup spots")
    counts = ((js or {}).get("settings") or {}).get("rosterSettings", {}).get("lineupSlotCounts") or {}
    out = {}
    for k, v in counts.items():
        try:
            if int(v) > 0:
                out[int(k)] = int(v)
        except (TypeError, ValueError):
            continue
    if not out:
        raise WriteError("Couldn't read your league's lineup spots from ESPN. Nothing was changed.")
    return out


def current_sp(cfg, get=None):
    js = _get(cfg, [("view", "mStatus")], get, what="today's date")
    sp = (js or {}).get("scoringPeriodId") or ((js or {}).get("status") or {}).get("latestScoringPeriod")
    if not isinstance(sp, int):
        raise WriteError("Couldn't read today's date from ESPN. Nothing was changed.")
    return sp


# ------------------------------------------------------------------ building the change
def _name(slot):
    return A.slot_name(slot)


def lineup_items(day, counts, start, bench=None, spot=None):
    """ROSTER items that put `start` (now on the bench) in a lineup spot: `bench`'s spot (he goes to the bench), or an
    open spot of kind `spot` (F / D / UTIL / G). Raises WriteError if ESPN's roster that day doesn't allow it."""
    P = day["players"]
    b = P.get(start)
    if not b:
        raise WriteError("He isn't on your roster that day in ESPN. Pull down to refresh, then try again.")
    if b["slot"] != BENCH:
        if bench is None or P.get(bench, {}).get("slot") == BENCH:
            raise WriteError(f"ESPN already has {b['name']} in your lineup that day.")
        raise WriteError(f"{b['name']} isn't on your bench in ESPN that day. Pull down to refresh, then try again.")
    if bench is not None:
        a = P.get(bench)
        if not a:
            raise WriteError("The player to bench isn't on your roster that day in ESPN. Refresh and try again.")
        to = a["slot"]
        if to == BENCH or _name(to) == "IR":
            raise WriteError(f"ESPN already has {a['name']} out of your lineup that day.")
        if to not in b["elig"]:
            raise WriteError(f"{b['name']} can't play {a['name']}'s spot in ESPN.")
        return [{"playerId": bench, "type": "LINEUP", "fromLineupSlotId": to, "toLineupSlotId": BENCH},
                {"playerId": start, "type": "LINEUP", "fromLineupSlotId": BENCH, "toLineupSlotId": to}]
    if spot not in LINEUP_NAMES:
        raise WriteError("No lineup spot was given.")
    used = {}
    for p in P.values():
        used[p["slot"]] = used.get(p["slot"], 0) + 1
    for sid in sorted(counts):
        if _name(sid) == spot and sid in b["elig"] and used.get(sid, 0) < counts[sid]:
            return [{"playerId": start, "type": "LINEUP", "fromLineupSlotId": BENCH, "toLineupSlotId": sid}]
    raise WriteError(f"ESPN has no open {spot} spot for {b['name']} that day. Refresh and try again.")


def ir_item(day, counts, pid):
    P = day["players"]
    p = P.get(pid)
    if not p:
        raise WriteError("The injured player isn't on your roster in ESPN. Refresh and try again.")
    if _name(p["slot"]) == "IR":
        return None                                   # already there
    used = {}
    for q in P.values():
        used[q["slot"]] = used.get(q["slot"], 0) + 1
    for sid in sorted(counts):
        if _name(sid) == "IR" and used.get(sid, 0) < counts[sid]:
            return {"playerId": pid, "type": "LINEUP", "fromLineupSlotId": p["slot"], "toLineupSlotId": sid}
    raise WriteError("ESPN has no open IR spot. Nothing was changed.")


def lineup_kind(sp, now):
    """ESPN's transaction type for a lineup change: ROSTER for today, FUTURE_ROSTER for a later day."""
    return "FUTURE_ROSTER" if sp > now else "ROSTER"


def body(cfg, kind, sp, items, bid=None):
    b = {"isLeagueManager": False, "teamId": cfg["team"], "type": kind, "memberId": cfg["cookies"]["SWID"],
         "scoringPeriodId": sp, "executionType": "EXECUTE", "items": items}
    if kind == "WAIVER":
        b["bidAmount"] = int(bid or 0)
    return b


def _send(cfg, b, post):
    status, js = post(cfg, b)
    st = str((js or {}).get("status") or "").upper() if isinstance(js, dict) else ""
    if status >= 400 or st.startswith("FAILED") or st in ("CANCELED", "REJECTED"):
        raise WriteError(espn_message(status, js))
    if status not in (200, 201, 202, 204):
        raise WriteError(f"ESPN gave an unexpected answer (error {status}).")
    return js if isinstance(js, dict) else {}


# ------------------------------------------------------------------ the three changes, each read back from ESPN
def _verify(check, tries=3, wait=1.5, sleep=time.sleep):
    for i in range(tries):
        try:
            if check():
                return True
        except WriteError:
            pass
        if i < tries - 1:
            sleep(wait)
    return False


def do_lineup(cfg, req, get=None, post=None, sleep=time.sleep):
    sp, start, bench, spot = req["sp"], req["start"], req.get("bench"), req.get("spot")
    now = current_sp(cfg, get)
    if sp < now:
        raise WriteError("That day is over in ESPN. Nothing was changed.")
    if sp > now + 14:
        raise WriteError("That day is too far ahead. Nothing was changed.")
    day = roster_day(cfg, sp, get)
    _check_names(req, day["players"])
    counts = slot_counts(cfg, get)
    items = lineup_items(day, counts, start, bench, spot)
    upto = req.get("upto")
    before = later_lineups(cfg, sp + 1, upto, get, raw=True)
    _send(cfg, body(cfg, lineup_kind(sp, now), sp, items), post or _post)
    kept = keep_later(cfg, before, counts, post or _post, get)
    want = {it["playerId"]: it["toLineupSlotId"] for it in items}
    ok = _verify(lambda: all(roster_day(cfg, sp, get)["players"].get(p, {}).get("slot") == s for p, s in want.items()),
                 sleep=sleep)
    P = day["players"]
    msg = f"{P[start]['name']} is in your lineup" + (f" and {P[bench]['name']} is on the bench" if bench else "")
    return {"ok": True, "verified": ok, "kept": kept, "fl": later_lineups(cfg, sp, upto, get),
            "msg": msg + "." if ok else
            f"ESPN took the change, but it didn't show up when the app read it back. Check ESPN before puck drop."}


def day_items(day, counts, moves):
    """All of one day's lineup changes as one list of LINEUP items, each change checked against ESPN's roster for that
    day as it stands after the changes before it. moves: [{"start", "bench"} or {"start", "spot"}]."""
    sim = {"players": {pid: dict(p) for pid, p in day["players"].items()}}
    items, seen = [], set()
    for m in moves:
        for it in lineup_items(sim, counts, m["start"], m.get("bench"), m.get("spot")):
            if it["playerId"] in seen:
                raise WriteError("Bad request.")
            seen.add(it["playerId"])
            sim["players"][it["playerId"]]["slot"] = it["toLineupSlotId"]
            items.append(it)
    return items


def _fits(p, sid):
    return sid in p["elig"] and _name(sid) in LINEUP_NAMES


def day_resolve(day, counts, moves, idle=()):
    """One day's changes worked out on ESPN's roster for that day AS IT IS NOW (user, 2026-12-07: "Set your lineup for
    the week" stopped at Wednesday with "ESPN has no open UTIL spot for Jason Robertson"). The app plans every day from
    the lineups it read earlier, but the days before change ESPN's later days as they are sent, so a planned open spot
    or bench partner can be gone. For each change, in order:
      1. he isn't on the roster that day -> skipped; he's already in a lineup spot -> already done (nothing sent);
      2. the planned swap, if the player to bench is still in a spot he can play;
      3. an open spot he can play (the planned kind first);
      4. in place of the first player in `idle` (not playing that day, lowest projection first, sent by the app) who
         sits in a spot he can play.
    Returns (items, done, skipped): LINEUP items to send, changes that are in place after them, changes that can't be."""
    sim = {pid: dict(p) for pid, p in day["players"].items()}
    items, done, skipped, moved = [], [], [], set()
    used = {}
    for p in sim.values():
        used[p["slot"]] = used.get(p["slot"], 0) + 1

    def put(pid, to):
        frm = sim[pid]["slot"]
        items.append({"playerId": pid, "type": "LINEUP", "fromLineupSlotId": frm, "toLineupSlotId": to})
        used[frm] = used.get(frm, 1) - 1
        used[to] = used.get(to, 0) + 1
        sim[pid]["slot"] = to
        moved.add(pid)

    for m in moves:
        b = sim.get(m["start"])
        if not b or m["start"] in moved and b["slot"] == BENCH:
            skipped.append(m)
            continue
        if b["slot"] != BENCH:
            if _name(b["slot"]) in LINEUP_NAMES:
                done.append(m)
            else:
                skipped.append(m)                      # in IR: not this request's job
            continue
        a = sim.get(m.get("bench")) if m.get("bench") is not None else None
        if a and m["bench"] not in moved and _fits(b, a["slot"]):
            to = a["slot"]
            put(m["bench"], BENCH)
            put(m["start"], to)
            done.append(m)
            continue
        want = m.get("spot")
        opens = [sid for sid in sorted(counts) if _fits(b, sid) and used.get(sid, 0) < counts[sid]]
        opens.sort(key=lambda sid: (_name(sid) != want, _name(sid) == "UTIL"))
        if opens:
            put(m["start"], opens[0])
            done.append(m)
            continue
        out = next((q for q in idle if q in sim and q not in moved and q != m["start"] and _fits(b, sim[q]["slot"])), None)
        if out is None:
            skipped.append(m)
            continue
        to = sim[out]["slot"]
        put(out, BENCH)
        put(m["start"], to)
        done.append(m)
    return items, done, skipped


def do_day(cfg, req, get=None, post=None, sleep=time.sleep):
    """Set one day's lineup ("Set lineup for the week" sends one of these per day): every change the app shows for that
    day, worked out on ESPN's roster that day as it is now (day_resolve), sent as one transaction and read back. If ESPN
    turns the combined change down, each change is tried on its own so one bad swap doesn't block the rest."""
    sp, moves, idle = req["sp"], req["moves"], req.get("idle") or []
    now = current_sp(cfg, get)
    if sp < now:
        raise WriteError("That day is over in ESPN. Nothing was changed.")
    if sp > now + 14:
        raise WriteError("That day is too far ahead. Nothing was changed.")
    day = roster_day(cfg, sp, get)
    names = req.get("names") or {}
    for m in moves:
        for k in ("start", "bench"):
            pid = m.get(k)
            espn = (day["players"].get(pid) or {}).get("name") if pid else None
            shown = names.get(str(pid)) if pid else None
            if espn and shown and not same_player(shown, espn):
                raise WriteError(f"The app showed {shown}, but ESPN has {espn} for that player. Nothing was changed. "
                                 "Refresh and try again.")
    counts = slot_counts(cfg, get)
    post = post or _post
    kind = lineup_kind(sp, now)
    items, made, skipped = day_resolve(day, counts, moves, idle)
    before = later_lineups(cfg, sp + 1, req.get("upto"), get, raw=True) if items else {}
    err = None
    if items:
        try:
            _send(cfg, body(cfg, kind, sp, items), post)
        except WriteError as e:
            err, made, skipped = e, [], []
            for m in moves:                          # one change at a time, each on ESPN's fresh roster
                try:
                    its, dn, sk = day_resolve(roster_day(cfg, sp, get), counts, [m], idle)
                    if its:
                        _send(cfg, body(cfg, kind, sp, its), post)
                    (made if dn else skipped).append(m)
                except WriteError as e2:
                    err = e2
                    skipped.append(m)
    if not made:
        raise err or WriteError("ESPN's lineup for that day has no spot for these players any more. Nothing was changed.")

    def landed():
        P = roster_day(cfg, sp, get)["players"]
        return all(P.get(m["start"], {}).get("slot") not in (None, BENCH) and _name(P[m["start"]]["slot"]) in LINEUP_NAMES
                   for m in made)
    ok = _verify(landed, sleep=sleep)
    kept = keep_later(cfg, before, counts, post, get)
    n, k = len(made), len(skipped)
    msg = f"{n} change{'s' if n != 1 else ''} made" + (f", {k} no longer needed or possible" if k else "")
    return {"ok": True, "verified": ok, "made": n, "skipped": k, "kept": kept,
            "fl": later_lineups(cfg, sp, req.get("upto"), get),
            "msg": msg + "." if ok else msg + ", but it didn't all show up when the app read it back. Check ESPN."}


def later_lineups(cfg, sp, upto, get=None, raw=False):
    """ESPN's lineup on day sp and every later day up to `upto`, {sp: {player id: "F" | "D" | "UTIL" | "G" | "BN" |
    "IR"}}, read right after a day was set. ESPN copies a day's new lineup onto the later days (seen live 2026-12-07:
    Wednesday's change put Robertson and Rantanen back in Thursday's lineup, where they have no game), so "Set lineup
    for the week" re-plans each later day on this before sending it. A day that can't be read is left out."""
    out = {}
    if not isinstance(upto, int):
        return out
    for d in range(sp, min(upto, sp + 14) + 1):
        try:
            P = roster_day(cfg, d, get)["players"]
        except Exception:
            continue
        if raw:
            out[d] = {pid: p["slot"] for pid, p in P.items() if p.get("slot") is not None}
        else:
            out[str(d)] = {str(pid): _name(p["slot"]) for pid, p in P.items() if p.get("slot") is not None}
    return out


def keep_later(cfg, before, counts, post, get=None):
    """Put back the later days a change just overwrote (user, 2026-12-14: "I have already pressed set lineup for the week
    like three times... now it's asking me to do this again"). ESPN copies a day's whole new lineup onto every later day,
    so changing today (a To do row, Autopilot, or Set lineup for the week's first day) wiped out Thursday to Sunday,
    which had already been set. `before` is ESPN's lineup on each later day read just before the change ({sp: {id: slot
    id}}, later_lineups raw); each day that now differs gets its own lineup back (only players on the roster both times,
    and only lineup and bench spots: IR is left alone). A change to one day changes only that day. Returns the days put
    back; a day ESPN won't take is left as it is and the app plans it again."""
    kept = []
    for d in sorted(before):
        try:
            now = roster_day(cfg, d, get)["players"]
        except WriteError:
            continue
        want = before[d]
        items, final = [], {pid: p["slot"] for pid, p in now.items()}
        for pid, p in now.items():
            w, cur = want.get(pid), p.get("slot")
            if w is None or w == cur or _name(w) == "IR" or _name(cur) == "IR":
                continue
            if w != BENCH and w not in p["elig"]:
                continue
            items.append({"playerId": pid, "type": "LINEUP", "fromLineupSlotId": cur, "toLineupSlotId": w})
            final[pid] = w
        if not items:
            continue
        used = {}
        for sl in final.values():
            used[sl] = used.get(sl, 0) + 1
        if any(sl != BENCH and _name(sl) in LINEUP_NAMES and n > counts.get(sl, 0) for sl, n in used.items()):
            continue                                  # the roster changed too much to put it back as it was
        items.sort(key=lambda it: it["toLineupSlotId"] != BENCH)   # out of a spot first, then into it
        try:
            _send(cfg, body(cfg, "FUTURE_ROSTER", d, items), post)
            kept.append(d)
        except WriteError:
            continue
    return kept


def do_add(cfg, req, get=None, post=None, sleep=time.sleep):
    """Add req["add"]; drop req["drop"], or first move req["ir"] to IR. req["claim"] = put in a waiver claim instead."""
    add, drop, irp, claim = req["add"], req.get("drop"), req.get("ir"), bool(req.get("claim"))
    if not drop and not irp:
        raise WriteError("No player to drop or move to IR was given.")
    now = current_sp(cfg, get)
    today = roster_day(cfg, now, get)
    try:
        tom = roster_day(cfg, now + 1, get)          # a change made after today's lock is filed for tomorrow
    except WriteError:
        tom = {"players": {}}
    have = lambda pid: pid in today["players"] or pid in tom["players"]
    if have(add):
        raise WriteError("He's already on your roster in ESPN.")
    for pid in (drop, irp):
        if pid is not None and not have(pid):
            raise WriteError("The player to drop isn't on your roster in ESPN any more. Refresh and try again.")
    name = lambda pid: (today["players"].get(pid) or tom["players"].get(pid) or {}).get("name") or "He"
    _check_names(req, {**tom["players"], **today["players"]})
    # the player to add: ESPN's own record, right now (the right man, still free, and free vs waivers as the app thinks)
    shown = (req.get("names") or {}).get("add")
    if not shown:
        raise WriteError("This version of the app is out of date. Refresh and try again. Nothing was changed.")
    info = player_info(cfg, add, get)
    if not same_player(shown, info["name"]):
        raise WriteError(f"The app showed {shown}, but ESPN has {info['name'] or 'someone else'} for that player. "
                         "Nothing was changed. Refresh and try again.")
    if info["team"] == cfg["team"]:
        raise WriteError("He's already on your roster in ESPN.")
    if info["team"]:
        raise WriteError(f"{info['name']} is on another team in ESPN now. Nothing was changed.")
    if not claim and info["status"] == "WAIVERS":
        raise WriteError(f"{info['name']} is on waivers now, so he needs a claim, not an add. Nothing was changed.")
    if claim and info["status"] == "FREEAGENT":
        raise WriteError(f"{info['name']} is a free agent now, so no claim is needed. Refresh and add him instead. "
                         "Nothing was changed.")
    post = post or _post
    steps = []
    if irp is not None:
        base, sp_ir = (today, now) if irp in today["players"] else (tom, now + 1)
        it = ir_item(base, slot_counts(cfg, get), irp)
        if it:
            _send(cfg, body(cfg, lineup_kind(sp_ir, now), sp_ir, [it]), post)
            steps.append(f"{name(irp)} is in IR")
    items = [{"playerId": add, "type": "ADD", "toTeamId": cfg["team"]}]
    if drop is not None:
        items.append({"playerId": drop, "type": "DROP", "fromTeamId": cfg["team"]})
    try:
        js = _send(cfg, body(cfg, "WAIVER" if claim else "FREEAGENT", now, items), post)
    except WriteError as e:
        if steps:                                    # the IR move went through; say so, it's harmless on its own
            raise WriteError(f"{steps[0]}, but the add didn't go through. {e}")
        raise
    if claim:
        import pending
        ok = _verify(lambda: any(c["add"] == add for c in pending.parse(pending.fetch(cfg) or {}, cfg["team"])),
                     sleep=sleep)
        msg = "Your claim is in. ESPN processes it overnight" + (f"; {name(drop)} is dropped then." if drop else ".")
    else:
        def landed():                                # the add is on your team and the drop is gone
            a, b = roster_day(cfg, now, get)["players"], roster_day(cfg, now + 1, get)["players"]
            return (add in a or add in b) and (drop is None or drop not in b)
        ok = _verify(landed, sleep=sleep)
        msg = "He's on your team" + (f" and {name(drop)} is dropped." if drop else ".")
    if steps:
        msg = steps[0] + ". " + msg
    return {"ok": True, "verified": ok, "status": (js or {}).get("status"), "msg": msg if ok else
            "ESPN took it, but it didn't show up when the app read it back. Check ESPN to be sure."}


DROP_SHAPE_FILE = None        # set by the server to a file on the volume


def _drop_shape(name=None):
    """The drop-with-no-add shape that last worked in ESPN (read, or saved when name is given)."""
    from pathlib import Path
    f = Path(DROP_SHAPE_FILE) if DROP_SHAPE_FILE else None
    if name is None:
        try:
            return f.read_text().strip() if f else ""
        except Exception:
            return ""
    try:
        if f:
            f.write_text(name)
    except Exception:
        pass
    return name


def do_activate(cfg, req, get=None, post=None, sleep=time.sleep):
    """A player back from injury (user, 2026-12-04: "the app should be able to do the drop for me"): drop req["drop"],
    then move req["back"] out of IR, straight into the dropped player's lineup spot when he can play it (else the
    bench). Today only. The drop goes first because ESPN's roster is full until it does; a drop alone is a ROSTER
    transaction with just the DROP item."""
    back, drop = req["back"], req.get("drop")
    now = current_sp(cfg, get)
    day = roster_day(cfg, now, get)
    P = day["players"]
    _check_names(req, P)
    if req.get("swap"):
        return _swap_ir(cfg, now, P, back, req["swap"], post or _post, get, sleep)
    if req.get("open"):
        return _out_of_ir(cfg, now, P, back, post or _post, get, sleep)
    b, d = P.get(back), P.get(drop)
    if not b or not d:
        raise WriteError("One of those players isn't on your roster in ESPN any more. Refresh and try again.")
    if _name(b["slot"]) != "IR":
        raise WriteError(f"ESPN already has {b['name']} out of IR. Nothing was changed.")
    if _name(d["slot"]) == "IR":
        raise WriteError(f"{d['name']} is in IR; pick someone else to drop. Nothing was changed.")
    to = d["slot"] if (d["slot"] != BENCH and d["slot"] in b["elig"]) else BENCH
    post = post or _post
    # How ESPN takes a drop with no add isn't documented: FREEAGENT was refused live (2026-12-04 4:58 PM, "TransactionType
    # FREEAGENT may only contain one item for MoveType: ADD"). So the app tries each shape in turn; ESPN refusing one
    # changes nothing, and the first that works is remembered (DROP_SHAPE_FILE) and tried first from then on.
    dr = {"playerId": drop, "type": "DROP", "fromTeamId": cfg["team"]}
    mv = {"playerId": back, "type": "LINEUP", "fromLineupSlotId": b["slot"], "toLineupSlotId": to}
    shapes = {"roster-drop": [("ROSTER", [dr]), ("ROSTER", [mv])],
              "roster-both": [("ROSTER", [dr, mv])],
              "roster-drop-bench": [("ROSTER", [dict(dr, toTeamId=0)]), ("ROSTER", [mv])]}
    order = sorted(shapes, key=lambda k: k != _drop_shape())
    errs = []
    for name in order:
        steps = shapes[name]
        try:
            _send(cfg, body(cfg, steps[0][0], now, steps[0][1]), post)
        except WriteError as e:
            errs.append(str(e))
            continue
        _drop_shape(name)
        for kind, items in steps[1:]:
            try:
                _send(cfg, body(cfg, kind, now, items), post)
            except WriteError as e:
                raise WriteError(f"{d['name']} is dropped, but ESPN didn't take {b['name']} out of IR. Move him in ESPN. {e}")
        break
    else:
        raise WriteError(f"ESPN wouldn't take the drop, so nothing was changed. Do it in ESPN. ({errs[-1] if errs else ''})")
    def landed():
        Q = roster_day(cfg, now, get)["players"]
        return drop not in Q and Q.get(back, {}).get("slot") == to
    ok = _verify(landed, sleep=sleep)
    where = "in your lineup" if to != BENCH else "on your bench"
    return {"ok": True, "verified": ok, "msg": f"{b['name']} is {where} and {d['name']} is dropped." if ok else
            "ESPN took it, but it didn't show up when the app read it back. Check ESPN before puck drop."}


def _out_of_ir(cfg, now, P, back, post, get, sleep):
    """A returning player and an open roster spot (game plan "Into an open bench spot", 2026-12-07): one ROSTER
    transaction moves him from IR to the bench. Nobody is dropped. ESPN refuses it if the roster is full."""
    b = P.get(back)
    if not b:
        raise WriteError("That player isn't on your roster in ESPN any more. Refresh and try again.")
    if _name(b["slot"]) != "IR":
        raise WriteError(f"ESPN already has {b['name']} out of IR. Nothing was changed.")
    _send(cfg, body(cfg, "ROSTER", now, [{"playerId": back, "type": "LINEUP", "fromLineupSlotId": b["slot"],
                                          "toLineupSlotId": BENCH}]), post)
    ok = _verify(lambda: roster_day(cfg, now, get)["players"].get(back, {}).get("slot") == BENCH, sleep=sleep)
    return {"ok": True, "verified": ok, "msg": f"{b['name']} is out of IR, on your bench." if ok else
            "ESPN took it, but it didn't show up when the app read it back. Check ESPN before puck drop."}


def _swap_ir(cfg, now, P, back, hurt, post, get, sleep):
    """An injured player outside IR and a healthy one in IR change places in one ROSTER transaction (no drop)."""
    b, h = P.get(back), P.get(hurt)
    if not b or not h:
        raise WriteError("One of those players isn't on your roster in ESPN any more. Refresh and try again.")
    if _name(b["slot"]) != "IR":
        raise WriteError(f"ESPN already has {b['name']} out of IR. Nothing was changed.")
    if _name(h["slot"]) == "IR":
        raise WriteError(f"ESPN already has {h['name']} in IR. Nothing was changed.")
    to = h["slot"] if (h["slot"] != BENCH and h["slot"] in b["elig"]) else BENCH
    items = [{"playerId": hurt, "type": "LINEUP", "fromLineupSlotId": h["slot"], "toLineupSlotId": b["slot"]},
             {"playerId": back, "type": "LINEUP", "fromLineupSlotId": b["slot"], "toLineupSlotId": to}]
    _send(cfg, body(cfg, "ROSTER", now, items), post)
    ok = _verify(lambda: all(roster_day(cfg, now, get)["players"].get(i["playerId"], {}).get("slot") == i["toLineupSlotId"]
                             for i in items), sleep=sleep)
    where = "in your lineup" if to != BENCH else "on your bench"
    return {"ok": True, "verified": ok, "msg": f"{b['name']} is {where} and {h['name']} is in IR." if ok else
            "ESPN took it, but it didn't show up when the app read it back. Check ESPN before puck drop."}


def check_request(req):
    """The app's request, cleaned. Player ids and the day are integers; anything else is turned down."""
    if not isinstance(req, dict):
        raise WriteError("Bad request.")
    kind = req.get("kind")

    def pid(k, need=True):
        v = req.get(k)
        if v in (None, "") and not need:
            return None
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise WriteError("Bad request.")
        if v <= 0:
            raise WriteError("Bad request.")
        return v

    def names():                                     # the names the app showed, to check against ESPN's
        n = req.get("names")
        if not isinstance(n, dict):
            return {}
        return {k: str(v)[:80] for k, v in n.items() if k in ("add", "drop", "ir", "start", "bench", "back", "swap") and v}
    def upto(sp):
        """the matchup's last day: the later days to read back and keep (it was dropped here before 2026-12-14, so the
        server never read the later days and the week was re-planned on stale lineups)"""
        v = req.get("upto")
        return v if isinstance(v, int) and not isinstance(v, bool) and sp <= v <= sp + 14 else None
    if kind == "lineup":
        out = {"kind": kind, "sp": pid("sp"), "start": pid("start"), "bench": pid("bench", False),
               "spot": req.get("spot") if req.get("spot") in LINEUP_NAMES else None, "names": names()}
        out["upto"] = upto(out["sp"])
        if out["bench"] is None and out["spot"] is None:
            raise WriteError("Bad request.")
        if out["bench"] == out["start"]:
            raise WriteError("Bad request.")
        return out
    if kind == "day":
        mv = req.get("moves")
        if not isinstance(mv, list) or not 1 <= len(mv) <= 20:
            raise WriteError("Bad request.")
        out_m = []
        for m in mv:
            if not isinstance(m, dict):
                raise WriteError("Bad request.")
            one = check_request({"kind": "lineup", "sp": req.get("sp"), "start": m.get("start"),
                                 "bench": m.get("bench"), "spot": m.get("spot")})
            out_m.append({"start": one["start"], "bench": one["bench"], "spot": one["spot"]})
        n = req.get("names") if isinstance(req.get("names"), dict) else {}
        idle = req.get("idle") if isinstance(req.get("idle"), list) else []
        idle = [i for i in idle[:40] if isinstance(i, int) and not isinstance(i, bool) and i > 0]
        sp = pid("sp")
        return {"kind": kind, "sp": sp, "upto": upto(sp), "moves": out_m, "idle": idle,
                "names": {str(k)[:12]: str(v)[:80] for k, v in list(n.items())[:40] if v}}
    if kind == "activate":
        out = {"kind": kind, "back": pid("back"), "drop": pid("drop", False), "swap": pid("swap", False), "names": names(),
               "open": req.get("open") is True}
        if out["open"]:                                  # an open roster spot: nobody is dropped or swapped
            if out["drop"] is not None or out["swap"] is not None:
                raise WriteError("Bad request.")
        elif (out["drop"] is None) == (out["swap"] is None) or out["back"] in (out["drop"], out["swap"]):
            raise WriteError("Bad request.")
        return out
    if kind in ("add", "claim"):
        out = {"kind": kind, "add": pid("add"), "drop": pid("drop", False), "ir": pid("ir", False),
               "claim": kind == "claim", "names": names()}
        if out["drop"] is None and out["ir"] is None:
            raise WriteError("Bad request.")
        if out["add"] in (out["drop"], out["ir"]):
            raise WriteError("Bad request.")
        return out
    raise WriteError("Bad request.")


def run(cfg, req, get=None, post=None, sleep=time.sleep):
    r = check_request(req)
    if r["kind"] == "lineup":
        return do_lineup(cfg, r, get, post, sleep)
    if r["kind"] == "day":
        return do_day(cfg, r, get, post, sleep)
    if r["kind"] == "activate":
        return do_activate(cfg, r, get, post, sleep)
    return do_add(cfg, r, get, post, sleep)
