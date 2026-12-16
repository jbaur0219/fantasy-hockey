#!/usr/bin/env python3
"""
Builds native/www: the app's screens as they go inside the iPhone app (Capacitor copies www into the Xcode project).

    python3 native/build_bundle.py            # then: npx cap sync ios   (npm run sync does both)

What goes in:
  index.html            picks which copy of the app to open (the built-in one, or newer code from the server) - see it
  shell.html            the app itself: web/page.html + app.<code>.js/.css, the same files the web app runs
  login.html            the sign-in page (auth.LOGIN_PAGE)
  connect-espn.html     Add your team: Sign in with ESPN, or a public league's link (espn_link.CONNECT_PAGE)
  yahoo.html            opens Yahoo's sign-in in Apple's sign-in browser
  ryft.js, capacitor.js the bridge to the iPhone (ryft.js) and Capacitor's own script
  icons                 the app icons the pages show

Every page gets <meta name="ryft-api"> (the server: RYFT_API, default the Railway address) and ryft.js first, which
sends the server's paths to the server with the account's token. Nothing here changes the web app.
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

import auth  # noqa: E402
import espn_link  # noqa: E402
import onboard  # noqa: E402
import site_builder  # noqa: E402

API = (os.environ.get("RYFT_API") or "https://fantasy-hockey-production-d36aafbf.up.railway.app").rstrip("/")
ICONS = ("apple-touch-icon-v5.png", "icon-192-v5.png", "icon-midnight-180.png", "icon-light-180.png",
         "icon-chrome-180.png", "icon-gold-180.png")


def head(code):
    return (f'<meta name="ryft-api" content="{API}"><meta name="ryft-code" content="{code}">'
            '<script src="/capacitor.js"></script><script src="/ryft.js"></script>')


def with_head(html, code):
    if "<head>" not in html:
        raise RuntimeError("page has no <head>")
    return html.replace("<head>", "<head>" + head(code), 1)


YAHOO_JS = r"""(function(){var m=document.getElementById('m');
function home(){location.replace('/');}
document.getElementById('bk').onclick=home;
if(!window.RYFT){home();return;}
fetch('api/handoff',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({next:'/connect/yahoo'})})
.then(function(r){return r.json().then(function(j){return [r,j];});}).then(function(x){
  if(x[0].status===401){location.replace('/login?next=/connect/yahoo');return;}
  if(!x[1].url)throw new Error(x[1].error||'');
  return RYFT.authSession(x[1].url).then(home,home);
}).catch(function(){m.textContent='Couldn’t reach Yahoo. Check your connection and try again.';});})();"""


def build(out=HERE / "www"):
    out = Path(out)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    code = site_builder.write_shell(out)                           # index.html + app.<code>.js/.css
    shell = (out / "index.html").read_text(encoding="utf-8")
    (out / "index.html").unlink()
    (out / "shell.html").write_text(with_head(shell, code), encoding="utf-8")
    (out / "login.html").write_text(with_head(auth.LOGIN_PAGE, code), encoding="utf-8")
    (out / "connect-espn.html").write_text(with_head(espn_link.CONNECT_PAGE, code), encoding="utf-8")
    yahoo = onboard.page("Yahoo", onboard.hero("link", "Connecting to Yahoo…", "Sign in to Yahoo, then pick your team.",
                                               "purple") + "<p class='msg' id='m' role='alert'></p>",
                         "<button class='lk' id='bk'>Back to Ryft</button>", YAHOO_JS, nav=False)
    (out / "yahoo.html").write_text(with_head(yahoo, code), encoding="utf-8")
    launcher = (HERE / "index.html").read_text(encoding="utf-8").replace("__HEAD__", head(code))
    (out / "index.html").write_text(launcher, encoding="utf-8")
    shutil.copy(HERE / "ryft.js", out / "ryft.js")
    cap = HERE / "node_modules" / "@capacitor" / "core" / "dist" / "capacitor.js"
    if not cap.exists():
        raise SystemExit("Run `npm install` in native/ first (Capacitor's script comes from node_modules).")
    shutil.copy(cap, out / "capacitor.js")
    for name in ICONS:
        shutil.copy(ROOT / "pwa" / name, out / name)
    return code


if __name__ == "__main__":
    c = build(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "www")
    print(f"native/www built: app code {c}, server {API}")
