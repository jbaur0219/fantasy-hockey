"""Ryft's privacy policy (/privacy): public, no sign-in. App Store Connect asks for its URL (TestFlight external testing and
the App Store listing). Keep it true to what the code does: if a change starts storing or sharing something new, update it
here in the same PR. Contact address comes from PRIVACY_EMAIL (Railway variable) so no personal address lives in the repo."""
import html
import os

UPDATED = "December 18, 2026"

SECTIONS = [
    ("What Ryft keeps", [
        "<b>Your account.</b> Your email, your first name and your password. The password is stored only as a salted "
        "scrypt hash, so nobody can read it, us included.",
        "<b>Your league connection.</b> When you connect ESPN, Ryft keeps the two ESPN sign-in cookies it needs to read "
        "your league (espn_s2 and SWID). When you connect Yahoo, it keeps Yahoo’s access token. Ryft never sees your "
        "ESPN or Yahoo password.",
        "<b>Your league.</b> Your team, roster, matchups and league settings as ESPN or Yahoo report them, so Ryft can "
        "build your plan.",
        "<b>Your settings.</b> Brief time, help level, alert choices, and the phone address Apple or your browser gives "
        "Ryft to send alerts.",
        "<b>When you last opened Ryft</b> (one date, overwritten each time), so a friend who invited you can see the "
        "app is being used.",
    ]),
    ("What Ryft does with it", [
        "Builds your daily plan, lineup and move suggestions, and sends the alerts you turned on.",
        "If you turn on Set my lineup for me, makes the lineup moves you allowed on your own team, with your own ESPN sign-in.",
        "Nothing else. Ryft has no ads, sells nothing about you, and shares nothing with advertisers or data brokers.",
    ]),
    ("Who else touches it", [
        "<b>ESPN and Yahoo</b>, because Ryft reads your league from them with your permission. Ryft is not made by, "
        "or affiliated with, ESPN or Yahoo.",
        "<b>Railway</b>, the cloud host the Ryft server and its data run on.",
        "<b>Apple</b> (and your browser’s push service on the web), which deliver alerts to your phone.",
        "<b>Sentry</b>, which receives crash reports when the server breaks, so they can be fixed. Reports are about "
        "the code, not your league.",
        "Ryft’s public track record page shows how Ryft’s advice did across teams, as totals. It never shows your "
        "name, email or team.",
    ]),
    ("Deleting your account", [
        "In the app: Settings, then Delete account. That removes your account, your sessions, your ESPN and Yahoo "
        "sign-ins and your phones right away. Nightly server backups age out within 14 days.",
    ]),
    ("Kids", [
        "Ryft is for fantasy players 13 and older and doesn’t knowingly keep anything from younger children.",
    ]),
]


def page(contact=None):
    contact = (contact if contact is not None else os.environ.get("PRIVACY_EMAIL", "")).strip()
    body = []
    for head, items in SECTIONS:
        body.append(f'<h2>{head}</h2><div class="card">' + "".join(f"<p>{t}</p>" for t in items) + "</div>")
    ask = (f'Email <a href="mailto:{html.escape(contact)}">{html.escape(contact)}</a>.' if contact else
           "Use Send Beta Feedback in TestFlight, or reply to the email that invited you.")
    body.append(f'<h2>Questions</h2><div class="card"><p>{ask} If this policy changes, the date at the top changes '
                "with it, and anything new about your data is told to you in the app first.</p></div>")
    return PAGE.replace("{UPDATED}", UPDATED).replace("{BODY}", "".join(body))


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#f2f2f7" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#000000" media="(prefers-color-scheme: dark)">
<title>Privacy · Ryft</title><link rel="apple-touch-icon" href="/apple-touch-icon-v5.png">
<style>
:root{--tint:#1463ff;--glow:rgba(26,120,255,.35);--bg:#f2f2f7;--card:#fff;--label:#000;--l2:rgba(60,60,67,.6);
 --sep:rgba(60,60,67,.18);color-scheme:light}
@media (prefers-color-scheme:dark){:root{--tint:#4aa3ff;--glow:rgba(40,140,255,.42);--bg:#000;--card:#1c1c1e;--label:#fff;
 --l2:rgba(235,235,245,.6);--sep:rgba(84,84,88,.6);color-scheme:dark}}
*{box-sizing:border-box;margin:0}
html{background:var(--bg);-webkit-text-size-adjust:100%;overflow-x:hidden}
body{background:var(--bg);color:var(--label);font:400 17px/1.4 -apple-system,BlinkMacSystemFont,system-ui,sans-serif;
 position:relative;overflow-x:hidden;padding:calc(44px + env(safe-area-inset-top)) 0 calc(40px + env(safe-area-inset-bottom))}
body:before{content:"";position:absolute;left:-30%;right:-30%;top:-160px;height:420px;pointer-events:none;
 background:radial-gradient(closest-side,var(--glow),transparent);opacity:.55}
.wrap{position:relative;max-width:560px;margin:0 auto}
.wm{display:flex;gap:7px;align-items:center;padding:0 20px;color:var(--label);text-decoration:none}
.wm img{width:22px;height:22px;border-radius:6px;box-shadow:0 3px 8px -2px var(--glow)}
.wm b{font:italic 800 17px/1 -apple-system,system-ui;letter-spacing:.06em}
h1{font:700 34px/1.1 -apple-system,system-ui;letter-spacing:-.02em;padding:14px 20px 0}
.sub{color:var(--l2);font-size:15px;padding:6px 20px 0}
.lead{padding:14px 20px 0;font-size:17px}
h2{font:600 13px -apple-system,system-ui;letter-spacing:.06em;text-transform:uppercase;color:var(--l2);padding:26px 36px 8px}
.card{margin:0 16px;background:var(--card);border-radius:16px;box-shadow:0 0 0 .5px var(--sep)}
.card p{padding:13px 20px;font-size:16px;line-height:1.42;overflow-wrap:break-word}
.card p+p{border-top:.5px solid var(--sep)}
a{color:var(--tint)}
</style></head><body><div class="wrap">
<a class="wm" href="/"><img src="/apple-touch-icon-v5.png" alt=""><b>RYFT</b></a>
<h1>Privacy</h1><p class="sub">Updated {UPDATED}</p>
<p class="lead">I’m Ryft, your fantasy hockey assistant. Here’s exactly what I keep about you, why, and how to make me
forget it.</p>
{BODY}
</div></body></html>"""
