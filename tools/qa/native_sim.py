#!/usr/bin/env python3
"""The iPhone app (native/), simulated in Chromium, end to end against the real server code. No Mac needed.

  python tools/qa/page.py           # once: makes /tmp/fhqa/data.json (a real team's data)
  python tools/qa/native_sim.py     # -> screenshots in /tmp/fhqa/native/, and a pass/fail line per step

What it does:
  - runs server.Handler in-process (sign-in required, an owner "jake" and an empty account "sam"), serving that data;
  - builds native/www pointed at it and serves it from a second address, the way the app serves its own files
    (that address stands in for capacitor://localhost and is added to the server's APP_ORIGINS);
  - window.RYFT_SIM stands in for the iPhone side (Keychain, ESPN sign-in sheet, haptics, push, icon);
  - walks: open -> sign in -> app draws from the server with the token -> Settings -> sign out; a new account with no
    team -> Add your team -> Sign in with ESPN / public league; newer app code on the server -> the app takes it.
ESPN itself is not reachable from here, so the server's two ESPN reads (fan record, public league) are stubbed.
"""
import functools
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "native"))
QA = Path(os.environ.get("FHQA_DIR", "/tmp/fhqa"))
OUT = QA / "native"
DATA_JSON = QA / "data.json"
if not DATA_JSON.exists():
    sys.exit("Run python tools/qa/page.py first (it makes /tmp/fhqa/data.json).")
shutil.rmtree(OUT, ignore_errors=True)
OUT.mkdir(parents=True)

tmp = Path(tempfile.mkdtemp())
os.environ["DATA_DIR"] = str(tmp / "data")
import auth as A  # noqa: E402
import espn_link  # noqa: E402
import server as S  # noqa: E402
import site_builder  # noqa: E402

S.AUTH_ON, S.SEND_ALERTS = True, False
S.AU = A.Auth(S.DATA, home=S.HOME)
S.AU.ensure_owner("jake", "owner password")
S.AU.add_user("sam", "sam password", open_=True)
site = tmp / "sites" / "1"
site.mkdir(parents=True)
SD = json.loads(DATA_JSON.read_text().replace("<\\/", "</"))
if not SD.get("brief"):                     # the Nov 20 snapshot predates the brief: give Today one to test Got it on
    SD["brief"] = {"at": int(time.time() * 1000), "items": [
        {"k": "week", "b": "Even on games left, 12 to 12", "t": "This one comes down to who's hot."},
        {"k": "look", "b": "Worth a look: " + SD["fas"][0]["n"], "t": "Your call.", "id": SD["fas"][0]["id"]}]}
site_builder.write_site(SD, site)
S.LIVE.parent.mkdir(parents=True, exist_ok=True)
S.LIVE.symlink_to(site)
espn_link.discover = lambda s2, swid, get=None: [
    {"platform": "espn", "league": "4242", "season": "2027", "team": "3", "team_name": "Pucks Deep",
     "league_name": "Beer League", "scoring": "H2H_POINTS", "why": ""}]
espn_link.public_league = lambda link, season, get=None: [
    {"platform": "espn", "league": "777", "season": "2027", "team": str(i), "team_name": n, "league_name": "Office League",
     "scoring": "H2H_POINTS", "why": "", "public": True} for i, n in ((1, "Biscuit Basket"), (2, "Top Shelf"))]
S.request_refresh = lambda *a, **k: {"ok": True}

api = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
threading.Thread(target=api.serve_forever, daemon=True).start()
API = f"http://127.0.0.1:{api.server_address[1]}"

os.environ["RYFT_API"] = API
import build_bundle  # noqa: E402
WWW = tmp / "www"
build_bundle.build(WWW)
PAGES = {"/login": "/login.html", "/join": "/login.html", "/connect/espn": "/connect-espn.html",
         "/connect/yahoo": "/yahoo.html"}


class AppFiles(SimpleHTTPRequestHandler):
    """Serves native/www like the app's RyftRouter: server-style paths to their bundled page, others to index.html."""
    def log_message(self, *a):
        pass

    def translate_path(self, path):
        p = path.split("?", 1)[0].split("#", 1)[0].rstrip("/") or "/"
        p = PAGES.get(p, p)
        if "." not in p.rsplit("/", 1)[-1]:
            p = "/index.html"
        return super().translate_path(p)


app = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(AppFiles, directory=str(WWW)))
threading.Thread(target=app.serve_forever, daemon=True).start()
APPURL = f"http://127.0.0.1:{app.server_address[1]}"
S.APP_ORIGINS.add(APPURL)

SIM = """
window.RYFT_SIM={api:%s,log:[],plugins:{}};
(function(){var L=window.RYFT_SIM.log,P=window.RYFT_SIM.plugins,ok=function(v){return Promise.resolve(v);};
P.RyftNative={info:function(){return ok({apnsEnv:'sandbox'});},
  tokenGet:function(){return ok({token:localStorage.getItem('kc')||''});},
  tokenSet:function(o){localStorage.setItem('kc',o.token);L.push('tokenSet');return ok();},
  tokenClear:function(){localStorage.removeItem('kc');L.push('tokenClear');return ok();},
  espnSignIn:function(){L.push('espnSignIn');return ok({s2:new Array(81).join('a'),swid:'{11111111-2222-3333-4444-555555555555}'});},
  authSession:function(o){L.push('authSession '+o.url);return ok({url:'ryft://connected'});},
  setIcon:function(o){L.push('setIcon '+o.name);return ok();},setBadge:function(o){L.push('badge '+o.count);return ok();},
  liveStatus:function(){var v=JSON.parse(localStorage.getItem('lvs')||'{"enabled":true,"running":0}');return ok({supported:true,enabled:v.enabled,frequent:true,running:v.running});},
  liveEnd:function(){L.push('liveEnd');localStorage.setItem('lvs',JSON.stringify({enabled:true,running:0}));return ok();},
  openSettings:function(){L.push('openSettings');return ok();}};
P.Haptics={impact:function(o){L.push('impact '+o.style);return ok();},notification:function(o){L.push('notify '+o.type);return ok();},
  selectionStart:function(){return ok();},selectionChanged:function(){L.push('select');return ok();}};
P.PushNotifications={checkPermissions:function(){return ok({receive:localStorage.getItem('pushp')||'prompt'});},
  requestPermissions:function(){localStorage.setItem('pushp','granted');return ok({receive:'granted'});},
  register:function(){L.push('register');var f=window.__pnreg;if(f)setTimeout(function(){f({value:new Array(33).join('ab')});},50);return ok();},
  addListener:function(n,f){if(n==='registration')window.__pnreg=f;return ok({remove:function(){}});}};
P.App={addListener:function(){return ok({remove:function(){}});}};
})();
""" % json.dumps(API)

results = []


def step(name, ok, extra=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({extra})" if extra else ""))


from playwright.sync_api import sync_playwright  # noqa: E402

with sync_playwright() as pw:
    br = pw.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                         has_touch=True, color_scheme="dark")
    ctx.add_init_script(SIM)
    ctx.add_init_script("try{localStorage.setItem('fh_tour','1')}catch(e){}")
    errs = []
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errs.append(str(e)))
    shot = lambda n: pg.screenshot(path=str(OUT / f"{n}.png"))

    # 1. first open, signed out -> sign-in page from the bundle
    pg.goto(APPURL + "/")
    pg.wait_for_url("**/login", timeout=15000)
    step("signed out: opens the bundled sign-in page", "login" in pg.url)
    shot("1-sign-in")
    pg.fill("#in", "jake")
    pg.fill("#ip", "owner password")
    pg.click("#go")
    pg.wait_for_function("window.FH_UP===1", timeout=20000)
    step("sign in keeps the token in the Keychain", bool(pg.evaluate("localStorage.getItem('kc')")))
    me = pg.evaluate("(document.getElementById('title')||{}).textContent||''")
    step("the app draws the team from the server", bool(me.strip()), me)
    pg.wait_for_timeout(1200)
    shot("2-today")
    # 2. alerts card -> Apple push
    if pg.query_selector("#appOn"):
        pg.click("#appOn")
        pg.wait_for_timeout(800)
    subs = [s for s in S.load_subs() if s.get("apns")]
    step("alerts: phone linked to Apple push on the server", bool(subs) and subs[-1].get("user") == "jake",
         subs and subs[-1]["endpoint"][:20])
    # 2b. haptics the way iOS gives them (2026-12-18): a tick for a new tab, none for the tab you're on
    hl = lambda: pg.evaluate("window.RYFT_SIM.log.filter(function(x){return /^(impact|notify|select)/.test(x);}).length")
    n0 = hl()
    pg.click("#bn-league")
    pg.wait_for_timeout(300)
    n1 = hl()
    pg.click("#bn-league")
    pg.wait_for_timeout(300)
    n2 = hl()
    sb = pg.query_selector("#snav button:not(.on)")
    if sb:
        sb.click()
        pg.wait_for_timeout(300)
    n3 = hl()
    pg.click("#bn-today")
    pg.wait_for_timeout(300)
    step("haptics: a tick for a new tab or segment, none for the selected one", n1 == n0 + 1 and n2 == n1 and n3 == n2 + (1 if sb else 0),
         f"{n0},{n1},{n2},{n3}")
    # 3. reopen: instant (no sign-in), drawn from the saved copy
    pg.goto(APPURL + "/")
    pg.wait_for_function("window.FH_UP===1", timeout=20000)
    step("reopen stays signed in", "login" not in pg.url)
    # 3b. the brief's Got it holds on the account, even if iOS clears the app's page storage (user, 2026-12-18: "i have
    # closed the brief like 20 times tonight and it keeps opening")
    pg.click("#bn-today")
    pg.wait_for_timeout(800)
    had = bool(pg.query_selector(".sec.bf [data-bfok]"))
    if had:
        pg.click(".sec.bf [data-bfok]")
        pg.wait_for_timeout(800)
    seen = S.brief_seen(None, "jake")
    pg.evaluate("localStorage.removeItem('fh_brief_seen2');localStorage.removeItem('fh_brief_seen')")
    pg.goto(APPURL + "/")
    pg.wait_for_function("window.FH_UP===1", timeout=20000)
    pg.wait_for_timeout(1500)
    step("brief: Got it is kept on the account and holds after storage is cleared",
         had and bool(seen and seen.get("s")) and not pg.query_selector(".sec.bf") and bool(pg.query_selector(".bf-re")),
         json.dumps(seen))
    shot("3b-brief-closed")
    # 4. Ryft Control (owner only) opens from Settings, from the server with the token, and Back returns to Settings
    # (user, 2026-12-18: it turned black and froze in the TestFlight app)
    pg.wait_for_timeout(600)
    pg.click("#stbtn")
    pg.wait_for_selector("#modal [data-go='/admin/control']", timeout=10000)
    shot("3a-settings")
    pg.click("#modal [data-go='/admin/control']")
    try:
        pg.wait_for_function("(function(){var f=document.getElementById('natpg');return f&&f.contentDocument&&"
                             "f.contentDocument.querySelector('h1')&&/translateX\\(0/.test(f.style.transform);})()",
                             timeout=10000)
        pg.wait_for_timeout(600)
        h1 = pg.evaluate("document.getElementById('natpg').contentDocument.querySelector('h1').textContent")
        step("Ryft Control opens in the app from the server", h1 == "Ryft Control" and "login" not in pg.url, h1)
    except Exception as e:
        step("Ryft Control opens in the app from the server", False, str(e)[:120])
    shot("3b-ryft-control")
    pg.frame_locator("#natpg").locator(".pn-b").click()
    pg.wait_for_timeout(700)
    step("Back closes Ryft Control onto Settings, still open",
         not pg.query_selector("#natpg") and bool(pg.query_selector("#modal [data-go='/admin/control']")))
    shot("3c-back-to-settings")
    if not os.environ.get("NOLV"):
        # 4b. Settings > Live Activity (user, 2026-12-18: "we need something in settings for turning on live activities")
        S.LIVEACT.save_token("jake", None, "start", "ab" * 32, "sandbox")
        lv_shot = lambda n: (pg.evaluate("(function(){var e=document.getElementById('lvSw');if(e)e.closest('.st-sec').scrollIntoView({block:'center'});})()"),
                             pg.wait_for_timeout(500), shot(n))
        pg.evaluate("localStorage.setItem('lvs',JSON.stringify({enabled:true,running:1}))")
        pg.click("#mx")
        pg.wait_for_timeout(500)
        pg.click("#stbtn")
        pg.wait_for_selector("#lvSw", timeout=10000)
        pg.wait_for_timeout(1200)
        line = pg.evaluate("(document.getElementById('lvLine')||{}).textContent||''")
        step("Live Activity: switch on, and the line reads tonight", pg.evaluate("document.getElementById('lvSw').checked") and bool(line), line)
        lv_shot("4b-live-on")
        pg.evaluate("document.getElementById('lvSw').click()")
        pg.wait_for_timeout(1200)
        step("Live Activity: off ends it on the phone and on the server",
             "liveEnd" in pg.evaluate("RYFT_SIM.log") and S.LIVEACT.status("jake")["state"] == "off"
             and pg.evaluate("(document.getElementById('lvLine')||{}).textContent") == "Off")
        lv_shot("4c-live-off")
        pg.evaluate("document.getElementById('lvSw').click()")
        pg.wait_for_timeout(1200)
        step("Live Activity: back on", S.LIVEACT.status("jake")["on"] and pg.evaluate("document.getElementById('lvSw').checked"))
        pg.evaluate("localStorage.setItem('lvs',JSON.stringify({enabled:false,running:0}))")
        pg.click("#mx")
        pg.wait_for_timeout(500)
        pg.click("#stbtn")
        pg.wait_for_selector("#lvSw", timeout=10000)
        pg.wait_for_timeout(1200)
        has = bool(pg.query_selector("[data-set='lvios']"))
        if has:
            pg.click("[data-set='lvios']")
            pg.wait_for_timeout(300)
        step("Live Activity: turned off in iPhone Settings shows the way back there", has and "openSettings" in pg.evaluate("RYFT_SIM.log"))
        lv_shot("4d-live-ios-off")
        pg.evaluate("localStorage.removeItem('lvs')")
        pg.click("#mx")
        pg.wait_for_timeout(600)
    pg.goto(APPURL + "/")
    pg.wait_for_function("window.FH_UP===1", timeout=20000)
    # 5. newer app code on the server -> the app takes it without a new App Store build
    js = next(site.glob("app.*.js"))
    css = next(site.glob("app.*.css"))
    import hashlib
    newcode = hashlib.sha1(b"newer").hexdigest()[:10]
    (site / f"app.{newcode}.js").write_text(js.read_text() + "\nwindow.LIVE_MARK=1;\n")
    (site / f"app.{newcode}.css").write_text(css.read_text())
    (site / "index.html").write_text((site / "index.html").read_text().replace(js.stem.split(".")[1], newcode))
    v = json.loads((site / "version.json").read_text())
    (site / "version.json").write_text(json.dumps(dict(v, code=newcode)))
    try:
        pg.wait_for_function("window.LIVE_MARK===1&&window.FH_UP===1", timeout=40000)
        step("newer code from the server is taken and runs", True, newcode)
    except Exception as e:
        step("newer code from the server is taken and runs", False, str(e)[:120])
    shot("3-after-live-update")
    pg.goto(APPURL + "/")
    pg.wait_for_function("window.FH_UP===1", timeout=20000)
    step("it stays on the newer code after a restart", pg.evaluate("window.LIVE_MARK===1"))
    # 6. sign out -> token cleared
    pg.evaluate("fetch('/api/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})")
    pg.wait_for_timeout(500)
    step("sign out clears the Keychain token", "tokenClear" in pg.evaluate("RYFT_SIM.log"))

    # 7. new account, no team -> Add your team -> Sign in with ESPN
    pg.goto(APPURL + "/login")
    pg.fill("#in", "sam")
    pg.fill("#ip", "sam password")
    pg.click("#go")
    pg.wait_for_url("**/connect/espn", timeout=15000)
    pg.wait_for_selector("#es", timeout=10000)
    step("no team yet: opens Add your team", True)
    shot("4-add-your-team")
    pg.click("#pub")
    pg.wait_for_selector("#lkv")
    shot("5-public-league")
    pg.fill("#lkv", "https://fantasy.espn.com/hockey/league?leagueId=777")
    pg.click("#pf")
    pg.wait_for_selector("[data-k]")
    pg.click("[data-k='2']")
    shot("6-pick-public-team")
    pg.click("#go")
    pg.wait_for_selector("text=You’re all set", timeout=10000)
    ref = A.teams_of(S.AU.users()["sam"])
    step("public league team added, read with no login", bool(ref) and ref[0].get("public") == "True", ref and ref[0]["name"])
    shot("7-done-public")
    pg.goto(APPURL + "/connect/espn")
    pg.wait_for_selector("#es", timeout=10000)
    pg.click("#es")
    pg.wait_for_selector("[data-k]", timeout=10000)
    shot("8-espn-pick")
    step("Sign in with ESPN: the app's sheet hands over the sign-in, server lists the teams",
         "espnSignIn" in pg.evaluate("RYFT_SIM.log") and bool(espn_link.Links(S.DATA).info("sam").get("at")))
    step("no script errors", not errs, "; ".join(errs)[:200])
    br.close()

api.shutdown()
app.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
print(f"{sum(results)}/{len(results)} passed; screenshots in {OUT}")
sys.exit(0 if all(results) else 1)
