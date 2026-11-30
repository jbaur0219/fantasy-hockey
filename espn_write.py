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
def _get(cfg, params, get=None, headers=None):
    get = get or A.espn_get
    try:
        if headers:
            return get(READ.format(**cfg), cfg["cookies"], params=params, headers=headers)
        return get(READ.format(**cfg), cfg["cookies"], params=params)
    except SystemExit:
        raise WriteError("ESPN turned down the sign-in. The ESPN cookies on the server need replacing.")
    except Exception as e:
        raise WriteError(f"Couldn't reach ESPN ({type(e).__name__}). Nothing was changed.")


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
    js = _get(cfg, [("view", "mRoster"), ("forTeamId", cfg["team"]), ("scoringPeriodId", sp)], get)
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


def player_info(cfg, pid, get=None):
    """ESPN's own record of one player: {"name", "team" (0 = nobody's), "status" (FREEAGENT / WAIVERS / ONTEAM)}.
    Read right before an add so the app never adds someone other than the player it showed you."""
    js = _get(cfg, [("view", "kona_player_info")], get,
              headers={"x-fantasy-filter": json.dumps({"players": {"filterIds": {"value": [pid]}, "limit": 5}})})
    for p in (js or {}).get("players") or []:
        pl = p.get("player") or {}
        if p.get("id") == pid or pl.get("id") == pid:
            return {"name": pl.get("fullName") or "", "team": p.get("onTeamId") or 0, "status": p.get("status") or ""}
    raise WriteError("Couldn't find that player in ESPN. Nothing was changed.")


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
    for k in ("start", "bench", "drop", "ir"):
        pid = req.get(k)
        if pid is None or not names.get(k):
            continue
        espn = (players.get(pid) or {}).get("name")
        if espn and not same_player(names[k], espn):
            raise WriteError(f"The app showed {names[k]}, but ESPN has {espn} for that player. Nothing was changed. "
                             "Refresh and try again.")


def slot_counts(cfg, get=None):
    js = _get(cfg, [("view", "mSettings")], get)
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
    js = _get(cfg, [("view", "mStatus")], get)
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
    items = lineup_items(day, slot_counts(cfg, get), start, bench, spot)
    _send(cfg, body(cfg, lineup_kind(sp, now), sp, items), post or _post)
    want = {it["playerId"]: it["toLineupSlotId"] for it in items}
    ok = _verify(lambda: all(roster_day(cfg, sp, get)["players"].get(p, {}).get("slot") == s for p, s in want.items()),
                 sleep=sleep)
    P = day["players"]
    msg = f"{P[start]['name']} is in your lineup" + (f" and {P[bench]['name']} is on the bench" if bench else "")
    return {"ok": True, "verified": ok, "msg": msg + "." if ok else
            f"ESPN took the change, but it didn't show up when the app read it back. Check ESPN before puck drop."}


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
        return {k: str(v)[:80] for k, v in n.items() if k in ("add", "drop", "ir", "start", "bench") and v}
    if kind == "lineup":
        out = {"kind": kind, "sp": pid("sp"), "start": pid("start"), "bench": pid("bench", False),
               "spot": req.get("spot") if req.get("spot") in LINEUP_NAMES else None, "names": names()}
        if out["bench"] is None and out["spot"] is None:
            raise WriteError("Bad request.")
        if out["bench"] == out["start"]:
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
    return do_add(cfg, r, get, post, sleep)
