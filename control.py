"""Ryft Control: the owner's at-a-glance status page (/admin/control, opened from Settings).

Jack, 2026-12-16: "something at a glance to show the app is doing good, all the connected services", not a performative
dashboard. One summary card (green / amber / red), then Today (your team, friends' teams, the daily push, the last
backup, errors) and every connected service with a dot, its detail one tap away and a button to its dashboard. Which
secret variables are set is shown by name only, never a value.

It only reads what the server already knows (files on the volume, memory, environment variables): no calls to Railway,
Better Stack, Sentry or B2, and nothing polls, so it costs Railway nothing while closed. server.py gathers the facts
(control_facts); this module turns them into rows and the page, so it can be tested without a server.
"""
import time
from datetime import datetime
from html import escape

GREEN, AMBER, RED, GRAY = "green", "amber", "red", "gray"
RANK = {RED: 3, AMBER: 2, GREEN: 1, GRAY: 0}

# The variables worth knowing about, by group. Only "set" or "not set" ever leaves the server.
SECRETS = ["AUTH", "OWNER_PASSWORD", "CREDS_KEY", "ESPN_S2", "SWID", "SEND_ALERTS", "SENTRY_DSN", "BUILD_HEARTBEAT_URL",
           "BACKUP_ENDPOINT", "BACKUP_BUCKET", "BACKUP_KEY_ID", "BACKUP_SECRET", "APNS_KEY", "APNS_KEY_ID",
           "APNS_TEAM_ID", "YAHOO_CLIENT_ID", "YAHOO_CLIENT_SECRET"]


def secrets_set(env):
    """[(name, set?)] for the page. ESPN_2 is the old name of ESPN_S2 and counts for it."""
    out = []
    for k in SECRETS:
        v = (env.get(k) or "").strip()
        if k == "ESPN_S2" and not v:
            v = (env.get("ESPN_2") or "").strip()
        if k in ("AUTH", "SEND_ALERTS"):
            v = v if v == "1" else ""
        out.append((k, bool(v)))
    return out


# ------------------------------------------------------------------ words for times
_ET = []


def _et():
    if not _ET:
        from zoneinfo import ZoneInfo
        _ET.append(ZoneInfo("America/New_York"))
    return _ET[0]


def ago(sec):
    """'just now', '4 min ago', '2 h ago', '3 days ago'."""
    if sec is None:
        return "never"
    sec = max(0, sec)
    if sec < 60:
        return "just now"
    if sec < 3600:
        return f"{int(sec // 60)} min ago"
    if sec < 86400 * 2:
        return f"{int(sec // 3600)} h ago"
    return f"{int(sec // 86400)} days ago"


def short_age(sec):
    """For the summary strip: '4m', '2h', '3d'."""
    if sec is None:
        return "–"
    sec = max(0, sec)
    if sec < 3600:
        return f"{max(1, int(sec // 60)) if sec >= 60 else 0}m"
    if sec < 86400:
        return f"{int(sec // 3600)}h"
    return f"{int(sec // 86400)}d"


def clock(ts, now):
    """'11:02 AM' today, 'Yesterday 4:02 AM', 'Dec 14, 4:02 AM' (Eastern)."""
    if not ts:
        return ""
    d, n = datetime.fromtimestamp(ts, _et()), datetime.fromtimestamp(now, _et())
    t = d.strftime("%I:%M %p").lstrip("0")
    days = (n.date() - d.date()).days
    if days == 0:
        return t
    if days == 1:
        return "Yesterday " + t
    return d.strftime("%b ") + str(d.day) + ", " + t


def size(n):
    n = int(n or 0)
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB"
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB"
    return f"{max(1, n // 1024)} KB"


def uptime(sec):
    if sec < 3600:
        return f"{max(1, int(sec // 60))} min"
    if sec < 86400 * 2:
        return f"{int(sec // 3600)} h"
    return f"{int(sec // 86400)} days"


# ------------------------------------------------------------------ rows
def _row(key, title, sub, state, icon, bg, detail="", link=None, link_name=None):
    return {"key": key, "title": title, "sub": sub, "state": state, "icon": icon, "bg": bg, "detail": detail,
            "link": link, "link_name": link_name or title}


def _lines(items):
    """Detail rows: [(left, right)] -> small two-column list."""
    return "".join(f"<div class='dl'><span>{escape(str(a))}</span><b>{escape(str(b))}</b></div>" for a, b in items)


def _note(text, cls=""):
    return f"<p class='dn {cls}'>{escape(text)}</p>"


def today_rows(F):
    now = F["now"]
    rows = []
    # your team
    o = F["owner"]
    age = None if o.get("age_min") is None else o["age_min"] * 60
    hr = datetime.fromtimestamp(now, _et()).hour
    night = 1 <= hr < 7                                   # the server sleeps 1-7 AM Eastern
    if o.get("login_expired"):
        st, sub = RED, "ESPN sign-in expired: updates are paused"
    elif age is None:
        st, sub = AMBER, "No update yet"
    elif age <= 75 * 60 or (night and age <= 8 * 3600):
        st, sub = GREEN, "Updated " + ago(age) + (" · updating now" if o.get("building") else "")
    elif age <= 14 * 3600:
        st, sub = AMBER, "Updated " + ago(age) + " · older than usual"
    else:
        st, sub = RED, "Not updated in " + ago(age).replace(" ago", "")
    runs = list(reversed(o.get("runs") or []))[:6]
    det = _lines((clock(r["at"], now), ("OK" if r.get("ok") else "Failed") + " · " + str(r.get("reason") or "update"))
                 for r in runs) or _note("No updates recorded yet.")
    if o.get("last_error"):
        det += _note("Last error: " + o["last_error"], "warn")
    rows.append(_row("team", "Your team", sub, st, "team", "#1463ff", det))

    # friends' teams
    T = F.get("friends") or []
    if T:
        bad = [t for t in T if t.get("why")]
        built = [t for t in T if t.get("age_min") is not None]
        newest = min((t["age_min"] for t in built), default=None)
        sub = f"{len(built)} of {len(T)} ready" + (f" · newest {ago(newest * 60)}" if newest is not None else "")
        st = AMBER if bad else GREEN
        det = _lines((t["name"], t["why"] if t.get("why") else ("updated " + ago(t["age_min"] * 60)
                                                                  if t.get("age_min") is not None else "not built yet"))
                     for t in T)
        det += _note("A friend's team that nobody opened in a week only updates in the morning.")
    else:
        st, sub, det = GRAY, "No friends' teams yet", ""
    rows.append(_row("friends", "Friends' teams", sub, st, "friends", "#5856d6", det))

    # the daily update push
    d = F.get("daily") or {}
    if d.get("state") == "sent":
        st, sub = GREEN, "Sent at " + clock(d.get("sent_at"), now) if d.get("sent_at") else "Sent today"
    elif d.get("state") == "waiting":
        st, sub = GREEN, "Goes out at " + d.get("hour_text", "11 AM")
    else:
        st, sub = AMBER, "Didn't go out: " + (d.get("why") or "unknown")
    det = _note("Your morning push: your score, last night and today's moves. Its time is in Settings, Alerts.")
    rows.append(_row("daily", "Daily update", sub, st, "bell", "#ff9500", det))

    # the nightly backup
    b = F.get("backup") or {}
    last = b.get("last") or {}
    if b.get("missing"):
        st, sub = GRAY, "Off: needs " + ", ".join(b["missing"])
    elif last and not last.get("ok"):
        st, sub = RED, "Failed " + clock(last.get("at"), now) + (f" · {b['fails']} nights in a row" if b.get("fails", 0) > 1 else "")
    elif not b.get("last_ok"):
        st, sub = GRAY, "On · the first one runs tonight at 4 AM"
    else:
        old = now - b["last_ok"] > 36 * 3600
        st = AMBER if old else GREEN
        sub = clock(b["last_ok"], now) + (" · " + size(last.get("bytes")) if last.get("bytes") else "") + \
            (" · older than a day" if old else " · OK")
    det = ""
    if last:
        det = _lines([("Last run", clock(last.get("at"), now)),
                      ("Result", "Failed" if not last.get("ok") else ("No changes, kept the last one" if last.get("skipped")
                                                                       else "Uploaded")),
                      ("File", last.get("name") or "–"), ("Size", size(last.get("bytes")) if last.get("bytes") else "–")])
        if last.get("error"):
            det += _note(last["error"], "warn")
    det += _note(f"Encrypted, once a night around 4 AM Eastern, kept {b.get('keep_days', 14)} days.")
    rows.append(_row("backup", "Last backup", sub, st, "box", "#34c759", det))

    # errors
    E = [e for e in F.get("errors") or [] if now - e["at"] < 86400]
    sen = "Sentry on" if (F.get("sentry") or {}).get("on") else "Sentry off"
    if not E:
        st, sub = GREEN, "None in the last 24 hours · " + sen
    else:
        st = RED if len(E) >= 10 else AMBER
        sub = f"{len(E)} in the last 24 hours · " + sen
    rec = list(reversed(F.get("errors") or []))[:8]
    det = "".join(f"<div class='er'><span>{escape(clock(e['at'], now))}</span>{escape(e['text'])}</div>" for e in rec) \
        or _note("Nothing has gone wrong lately.")
    if F["now"] - F["boot"] < 86400:
        det += _note("Counted since the last restart " + ago(F["now"] - F["boot"]) + " and before it.")
    rows.append(_row("errors", "Errors", sub, st, "bug", "#ff3b30", det))
    return rows


def service_rows(F):
    now = F["now"]
    rows = []
    dp = F.get("deploy") or {}
    disk = F.get("disk") or {}
    free = disk.get("free")
    low = free is not None and disk.get("total") and free / disk["total"] < 0.1
    sha = (dp.get("sha") or "")[:7]
    sub = "Up " + uptime(now - F["boot"]) + (" · " + sha if sha else "")
    det = _lines([x for x in [("Running since", clock(F["boot"], now)),
                              ("Volume free", f"{size(free)} of {size(disk['total'])}" if free is not None else None),
                              ("Region", dp.get("region"))] if x[1]])
    if low:
        det += _note("The volume is almost full. Builds and backups fail when it fills up.", "warn")
    link = "https://railway.com/project/" + dp["project_id"] if dp.get("project_id") else "https://railway.com/dashboard"
    rows.append(_row("railway", "Railway", sub + (" · volume almost full" if low else ""), AMBER if low else GREEN,
                     "R", "#0b0d0e", det, link))

    u = F.get("uptime") or {}
    if u.get("last_at"):
        gap = now - u["last_at"]
        st = GREEN if gap < 15 * 60 else AMBER
        sub = "Last uptime check " + ago(gap)
    elif now - F["boot"] < 15 * 60:
        st, sub = GRAY, "Waiting for its first check since the restart"
    else:
        st, sub = AMBER, "No uptime check seen since the restart"
    det = _note("Better Stack checks the app every few minutes and texts or emails you when it stops answering. "
                "This is when its last check reached the app.")
    rows.append(_row("betterstack", "Better Stack", sub, st, "BS", "#13b07a", det, "https://uptime.betterstack.com/"))

    s = F.get("sentry") or {}
    if s.get("on"):
        st, sub = GREEN, "Reporting on"
    elif s.get("dsn"):
        st, sub = RED, "Set but not reporting (check SENTRY_DSN)"
    else:
        st, sub = GRAY, "Off: add SENTRY_DSN"
    det = _note("Crashes on the server and script errors on phones go to Sentry, at most once an hour each.")
    rows.append(_row("sentry", "Sentry", sub, st, "S", "#362d59", det, "https://sentry.io/issues/"))

    b = F.get("backup") or {}
    if b.get("missing"):
        st, sub = GRAY, "Not set up"
    else:
        st = RED if (b.get("last") or {}).get("ok") is False else GREEN
        sub = (b.get("bucket") or "Bucket set") + (" · last upload failed" if st == RED else "")
    rows.append(_row("b2", "Backblaze B2", sub, st, "B2", "#e21e29",
                     _note("Where the nightly backups are kept. The newest is restored by itself if the volume is "
                           "ever empty."), "https://secure.backblaze.com/b2_buckets.htm"))

    repo = F.get("repo") or "jbaur0219/fantasy-hockey"
    if sha:
        msg = (dp.get("msg") or "").splitlines()[0][:70] if dp.get("msg") else ""
        st, sub = GREEN, "Running " + (dp.get("branch") or "main") + " @ " + sha
        det = _note(msg) if msg else ""
        link = f"https://github.com/{repo}/commit/{dp['sha']}"
    else:
        st, sub, det, link = GRAY, "Version not reported by Railway", "", f"https://github.com/{repo}"
    rows.append(_row("github", "GitHub", sub, st, "GH", "#24292f", det, link))

    e = F.get("espn") or {}
    oage = (F.get("owner") or {}).get("age_min")
    if e.get("expired") or (F.get("owner") or {}).get("login_expired"):
        st, sub = RED, "Sign-in expired: update ESPN_S2 and SWID"
    elif not e.get("set"):
        st, sub = AMBER, "No ESPN sign-in set (ESPN_S2, SWID)"
    else:
        st, sub = GREEN, "Signed in" + (" · last read " + ago(oage * 60) if oage is not None else "")
    link = None
    if e.get("league"):
        link = f"https://fantasy.espn.com/hockey/team?leagueId={e['league']}&teamId={e.get('team', 1)}"
    rows.append(_row("espn", "ESPN connection", sub, st, "E", "#d9241a",
                     _note("Your league is read with your ESPN cookies. When ESPN signs them out, updates stop and "
                           "you get a push."), link, "ESPN"))

    p = F.get("push") or {}
    last = (p.get("recent") or [None])[-1]
    if not p.get("on"):
        st, sub = AMBER, "Switched off on the server (SEND_ALERTS)"
    elif not p.get("phones"):
        st, sub = AMBER, "No phones signed up"
    elif last and last["n"] and not last["ok"]:
        st, sub = RED, "Last push didn't reach any phone"
    else:
        st = GREEN
        sub = f"{p['phones']} phone{'s' if p['phones'] != 1 else ''}" + \
            (" · last sent " + clock(last["at"], now) if last else "")
    det = _lines((clock(r["at"], now), f"{r['title'] or 'Push'} · {r['ok']}/{r['n']}")
                 for r in reversed((p.get("recent") or [])[-5:])) or _note("No pushes sent yet.")
    rows.append(_row("push", "Push alerts", sub, st, "bell", "#ff3b30", det))

    a = F.get("apns") or {}
    rows.append(_row("apple", "Apple Developer", ("Team " + a["team_id"]) if a.get("team_id") else "Not set up yet",
                     GREEN if a.get("team_id") else GRAY, "apple", "#8e8e93",
                     _note("Needed for the real iPhone app (TestFlight, App Store)."),
                     "https://developer.apple.com/account"))
    rows.append(_row("apns", "APNs", (f"Key set · {a.get('devices', 0)} iPhone app device"
                                      + ("s" if a.get("devices", 0) != 1 else "")) if a.get("configured") else "Not set up yet",
                     GREEN if a.get("configured") else GRAY, "apple", "#8e8e93",
                     _note("Apple's push service for the iPhone app. Home Screen web app alerts don't need it."),
                     "https://developer.apple.com/account/resources/authkeys/list", "Apple keys"))
    return rows


def summary(F, today, services):
    """(state, title, sub, strip) for the card at the top."""
    now = F["now"]
    bad = sorted([r for r in today + services if r["state"] in (AMBER, RED)], key=lambda r: -RANK[r["state"]])
    if not bad:
        state, title = GREEN, "Everything's running"
        sub = "Up " + uptime(now - F["boot"]) + " · checked " + clock(now, now)
    else:
        state = bad[0]["state"]
        title = "1 thing needs a look" if len(bad) == 1 else f"{len(bad)} things need a look"
        sub = bad[0]["title"] + ": " + bad[0]["sub"][:1].lower() + bad[0]["sub"][1:]
    o = F["owner"]
    up = short_age(None if o.get("age_min") is None else o["age_min"] * 60)
    d = F.get("daily") or {}
    if d.get("state") == "sent":
        push = (clock(d["sent_at"], now).replace(" AM", "").replace(" PM", "") if d.get("sent_at") else "Sent", GREEN)
    elif d.get("state") == "waiting":
        push = (d.get("hour_text", "11 AM").replace(" AM", "").replace(" PM", "") or "–", GRAY)
    else:
        push = ("Missed", AMBER)
    b = F.get("backup") or {}
    if b.get("missing"):
        bk = ("Off", GRAY)
    elif (b.get("last") or {}).get("ok") is False:
        bk = ("Failed", RED)
    elif b.get("last_ok"):
        bk = (clock(b["last_ok"], now).split(", ")[-1].replace("Yesterday ", "").replace(" AM", "").replace(" PM", ""),
              GREEN)
    else:
        bk = ("Tonight", GRAY)
    strip = [(up, "Last update", GREEN), (push[0], "Daily push", push[1]), (bk[0], "Backup", bk[1])]
    return state, title, sub, strip


# ------------------------------------------------------------------ the page
_G = "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>"
ICONS = {
    "team": _G + "<path d='M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z'/></svg>",
    "friends": _G + "<circle cx='9' cy='8' r='3.5'/><path d='M2.5 20c.5-4 3-6 6.5-6s6 2 6.5 6'/><path d='M16 4.5a3.5 3.5 0 0 1 0 7M18 14c2 .8 3.2 2.8 3.5 6'/></svg>",
    "bell": _G + "<path d='M6 16V11a6 6 0 0 1 12 0v5l2 2H4z'/><path d='M10 21h4'/></svg>",
    "box": _G + "<path d='M3 7l9-4 9 4-9 4z'/><path d='M3 7v10l9 4 9-4V7M12 11v10'/></svg>",
    "bug": _G + "<path d='M12 3v3M8 6h8l1 4v5a5 5 0 0 1-10 0v-5z'/><path d='M3 12h4M17 12h4M4 19l3-2M20 19l-3-2'/></svg>",
    "apple": "<svg viewBox='0 0 24 24'><path fill='currentColor' d='M12 7.6c-1.6-1.1-4.6-1.2-6.1 1.3-1.4 2.4-.8 6.3 1.4 9.4 1.1 1.5 2.1 2 3 1.6.9-.4 2.5-.4 3.4 0 .9.4 1.9-.1 3-1.6 2.2-3.1 2.8-7 1.4-9.4-1.5-2.5-4.5-2.4-6.1-1.3z'/><path d='M12 7.4c.2-2 1.3-3.4 3.2-3.9' fill='none' stroke='currentColor' stroke-width='1.8' stroke-linecap='round'/></svg>",
}
CHEV = "<svg class='ch' viewBox='0 0 12 12'><path d='M4.5 2.5 8 6l-3.5 3.5'/></svg>"
EXT = "<svg viewBox='0 0 12 12'><path d='M4.5 2.5h5v5M9.5 2.5 3 9'/></svg>"

CSS = """
:root{--tint:#1463ff;--glow:rgba(20,99,255,.35);--bg:#f2f2f7;--card:#fff;--label:#000;--label2:rgba(60,60,67,.6);
 --sep:rgba(60,60,67,.14);--green:#34c759;--amber:#ff9f0a;--red:#ff3b30;--gray:#aeaeb2;--hi:rgba(0,0,0,.05);color-scheme:light}
@media (prefers-color-scheme:dark){:root:not(.lt){--tint:#4aa3ff;--glow:rgba(74,163,255,.32);--bg:#000;--card:#1c1c1e;
 --label:#fff;--label2:rgba(235,235,245,.6);--sep:rgba(84,84,88,.6);--green:#30d158;--red:#ff453a;--gray:#636366;
 --hi:rgba(255,255,255,.07);color-scheme:dark}}
:root.dk{--tint:#4aa3ff;--glow:rgba(74,163,255,.32);--bg:#000;--card:#1c1c1e;--label:#fff;--label2:rgba(235,235,245,.6);
 --sep:rgba(84,84,88,.6);--green:#30d158;--red:#ff453a;--gray:#636366;--hi:rgba(255,255,255,.07);color-scheme:dark}
*{box-sizing:border-box;margin:0}
html{background:var(--bg);-webkit-text-size-adjust:100%;overflow-x:hidden}
body{background:var(--bg);color:var(--label);font:400 17px/1.3 -apple-system,BlinkMacSystemFont,system-ui,sans-serif;
 position:relative;overflow-x:hidden;padding:calc(44px + env(safe-area-inset-top)) 0 calc(36px + env(safe-area-inset-bottom));
 -webkit-user-select:none;user-select:none;-webkit-tap-highlight-color:transparent;--acc:var(--tint)}
body:before{content:"";position:absolute;left:-30%;right:-30%;top:-160px;height:420px;pointer-events:none;
 background:radial-gradient(closest-side,var(--glow),transparent);opacity:.55}
.wrap{position:relative;max-width:430px;margin:0 auto}
h1{font:700 34px/1.1 -apple-system,system-ui;letter-spacing:-.02em;padding:6px 18px 0}
.sub{font-size:15px;color:var(--label2);padding:4px 18px 0}
.hero{margin:16px 16px 0;border-radius:28px;background:var(--card);position:relative;overflow:hidden;
 box-shadow:0 0 0 .5px rgba(26,120,255,.2),0 16px 36px -20px var(--glow)}
.hero .top{display:flex;align-items:center;gap:14px;padding:18px 18px 16px}
.ring{width:52px;height:52px;flex:none;border-radius:50%;display:flex;align-items:center;justify-content:center;
 background:color-mix(in srgb,var(--c) 16%,transparent);
 box-shadow:0 0 0 1.5px color-mix(in srgb,var(--c) 45%,transparent),0 0 24px -4px color-mix(in srgb,var(--c) 60%,transparent)}
.ring i{width:18px;height:18px;border-radius:50%;background:var(--c);box-shadow:0 0 12px var(--c);animation:pu 2.4s ease-in-out infinite}
@keyframes pu{50%{transform:scale(.82);opacity:.8}}
@media (prefers-reduced-motion:reduce){.ring i{animation:none}}
.hero b{display:block;font:700 22px/1.15 -apple-system,system-ui;letter-spacing:-.02em}
.hero small{display:block;font-size:14px;color:var(--label2);margin-top:3px}
.strip{display:grid;grid-template-columns:repeat(3,1fr);border-top:.5px solid var(--sep)}
.strip div{padding:11px 4px 13px;text-align:center;min-width:0}.strip div+div{border-left:.5px solid var(--sep)}
.strip b{font:italic 800 20px/1.1 -apple-system,system-ui;letter-spacing:-.02em;font-variant-numeric:tabular-nums;
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.strip b.amber{color:var(--amber)}.strip b.red{color:var(--red)}
.strip span{display:block;margin-top:4px;font:600 10px/1 -apple-system,system-ui;letter-spacing:.09em;color:var(--label2);text-transform:uppercase}
.h{font:600 12px/1 -apple-system,system-ui;letter-spacing:.08em;text-transform:uppercase;color:var(--label2);padding:26px 20px 9px}
.grp{margin:0 16px;background:var(--card);border-radius:26px;overflow:hidden;box-shadow:0 0 0 .5px var(--sep)}
.it+.it{position:relative}.it+.it:before{content:"";position:absolute;left:60px;right:0;top:0;border-top:.5px solid var(--sep);z-index:1}
.r{display:flex;align-items:center;gap:12px;width:100%;min-height:58px;padding:9px 16px;border:0;background:none;color:inherit;
 font:inherit;text-align:left;cursor:pointer;transition:background-color .35s}
.r:active{background:var(--hi);transition:none}
.ic{width:32px;height:32px;border-radius:9px;flex:none;display:flex;align-items:center;justify-content:center;color:#fff;
 font:700 14px/1 -apple-system,system-ui;background-image:linear-gradient(180deg,rgba(255,255,255,.22),rgba(255,255,255,0) 60%);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.28),0 3px 8px -4px rgba(0,0,0,.35)}
.ic svg{width:18px;height:18px}.ic.sm{font-size:12px}
.t{flex:1;min-width:0}.t b{display:block;font-weight:600;font-size:16px}
.t span{display:block;font-size:13.5px;color:var(--label2);margin-top:1px}
.t span.amber{color:var(--amber)}.t span.red{color:var(--red)}
.d{width:9px;height:9px;border-radius:50%;flex:none;background:var(--c);box-shadow:0 0 0 3px color-mix(in srgb,var(--c) 18%,transparent)}
.ch{width:12px;height:12px;flex:none;fill:none;stroke:var(--gray);stroke-width:2;stroke-linecap:round;stroke-linejoin:round;
 margin-left:2px;transition:transform .35s cubic-bezier(.3,.7,.2,1)}
.it.open .ch{transform:rotate(90deg)}
.x{display:grid;grid-template-rows:0fr;transition:grid-template-rows .38s cubic-bezier(.3,.7,.2,1)}
.it.open .x{grid-template-rows:1fr}
.x>div{overflow:hidden;min-height:0}
.xi{padding:0 16px 14px 60px;opacity:0;transform:translateY(-4px);transition:opacity .25s,transform .38s cubic-bezier(.3,.7,.2,1)}
.it.open .xi{opacity:1;transform:none}
.dl{display:flex;justify-content:space-between;gap:12px;font-size:14px;padding:5px 0;border-top:.5px solid var(--sep)}
.dl:first-child{border-top:0}.dl span{color:var(--label2);flex:none}.dl b{font-weight:500;text-align:right;min-width:0;overflow-wrap:anywhere}
.dn{font-size:13.5px;line-height:1.35;color:var(--label2);padding-top:6px;overflow-wrap:anywhere}.dn.warn{color:var(--amber)}
.er{font:13px/1.35 ui-monospace,"SF Mono",Menlo,monospace;padding:6px 0;border-top:.5px solid var(--sep);overflow-wrap:anywhere;-webkit-user-select:text;user-select:text}
.er:first-child{border-top:0}.er span{display:block;font:600 11px/1.4 -apple-system,system-ui;letter-spacing:.04em;color:var(--label2)}
.go{display:inline-flex;align-items:center;gap:6px;margin-top:10px;padding:8px 14px;border-radius:999px;font:600 14px/1 -apple-system,system-ui;
 color:var(--tint);background:color-mix(in srgb,var(--tint) 12%,transparent);text-decoration:none;transition:opacity .35s}
.go:active{opacity:.4;transition:none}
.go svg{width:11px;height:11px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
.keys{display:flex;flex-wrap:wrap;gap:7px;padding:14px 14px 12px}
.k{display:inline-flex;align-items:center;gap:5px;padding:5px 10px 5px 8px;border-radius:999px;
 font:600 11.5px/1 ui-monospace,"SF Mono",Menlo,monospace;background:color-mix(in srgb,var(--c) 12%,transparent);color:var(--label)}
.k i{width:6px;height:6px;border-radius:50%;background:var(--c)}
.note{font-size:13px;color:var(--label2);padding:8px 20px 0}
.green{--c:var(--green)}.amber{--c:var(--amber)}.red{--c:var(--red)}.gray{--c:var(--gray)}
@media (min-width:860px){
 .wrap{max-width:1080px;padding:0 24px}
 .cols{display:grid;grid-template-columns:1fr 1fr;gap:0 28px;align-items:start}
 .pn-in{max-width:1080px!important;padding:0 24px}
 .cols>div:last-child>.h:first-child{padding-top:18px}
}
"""

_JS = """(function(){
try{var l=(JSON.parse(localStorage.getItem('fh_look')||'{}')||{}).look;
  if(l==='light')document.documentElement.classList.add('lt');if(l==='dark')document.documentElement.classList.add('dk');}catch(e){}
document.querySelectorAll('.it>.r').forEach(function(b){b.addEventListener('click',function(){
  var it=b.parentNode,o=!it.classList.contains('open');it.classList.toggle('open',o);b.setAttribute('aria-expanded',o);});});
})();"""


def _icon(r):
    i = r["icon"]
    if i in ICONS:
        return f"<span class='ic' style='background-color:{r['bg']}'>{ICONS[i]}</span>"
    return f"<span class='ic{' sm' if len(i) > 1 else ''}' style='background-color:{r['bg']}'>{escape(i)}</span>"


def _item(r):
    sub_cls = r["state"] if r["state"] in (AMBER, RED) else ""
    det = r["detail"]
    if r.get("link"):
        det += (f"<a class='go' href='{escape(r['link'], True)}' target='_blank' rel='noopener'>Open "
                f"{escape(r['link_name'])}{EXT}</a>")
    head = (f"<button type='button' class='r' aria-expanded='false'>{_icon(r)}<div class='t'><b>{escape(r['title'])}</b>"
            f"<span class='{sub_cls}'>{escape(r['sub'])}</span></div><i class='d {r['state']}'></i>{CHEV}</button>")
    return f"<div class='it' data-k='{r['key']}'>{head}<div class='x'><div><div class='xi'>{det}</div></div></div></div>"


def body(F):
    today, services = today_rows(F), service_rows(F)
    state, title, sub, strip = summary(F, today, services)
    hero = (f"<div class='hero'><div class='top'><div class='ring {state}'><i></i></div><div><b>{escape(title)}</b>"
            f"<small>{escape(sub)}</small></div></div><div class='strip'>"
            + "".join(f"<div><b class='{c if c in (AMBER, RED) else ''}'>{escape(v)}</b><span>{escape(k)}</span></div>"
                      for v, k, c in strip) + "</div></div>")
    left = hero + "<div class='h'>Today</div><div class='grp'>" + "".join(_item(r) for r in today) + "</div>"
    keys = "".join(f"<span class='k {GREEN if on else GRAY}'><i></i>{escape(n)}</span>" for n, on in F.get("secrets") or [])
    right = ("<div class='h'>Connected services</div><div class='grp'>" + "".join(_item(r) for r in services)
             + "</div><div class='note'>Tap a row for details and a link to its dashboard.</div>"
             + "<div class='h'>Secret variables</div><div class='grp'><div class='keys'>" + keys + "</div></div>"
             + "<div class='note'>Green means set, gray means not set. Values are never shown or sent to a phone.</div>")
    return ("<div class='wrap'><h1>Ryft Control</h1><div class='sub'>Only you can see this page</div>"
            f"<div class='cols'><div>{left}</div><div>{right}</div></div></div>")


def page(F):
    """The whole page (str). Back goes to the app, where Settings opened it."""
    import pagenav
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            "<meta name='apple-mobile-web-app-capable' content='yes'>"
            "<meta name='apple-mobile-web-app-status-bar-style' content='black-translucent'>"
            "<meta name='color-scheme' content='light dark'><meta name='robots' content='noindex'>"
            "<title>Ryft Control</title><style>" + CSS + pagenav.CSS + "</style></head><body>"
            + pagenav.bar("/", "Settings") + body(F) + "<script>" + _JS + "</script></body></html>")
