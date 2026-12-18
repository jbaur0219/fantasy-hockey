"""python tools/qa/sweep.py [state ...]  (after tools/qa/page.py)

Opens every tab, sub-tab, matchup sheet (every day), player card (both tabs) and game tile on the replayed snapshot in
three states and reports page errors, sideways overflow and suspicious text ("undefined", "NaN", "no games"...).

  pre   before Saturday's first puck drop (moves show)
  live  a game for every team is 40 minutes in (the "game on right now" recipe)
  post  the matchup week is over (Monday 1 AM)

Text hits are leads, not bugs: check each one against the data before changing anything.
"""
import base64, json, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import site_builder  # noqa: E402
site_builder.WEB = ROOT / "web"
OUT = Path("/tmp/fhqa")
DATA = json.loads((OUT / "data.json").read_text().replace("<\\/", "</"))
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
W = int(__import__("os").environ.get("FHQA_W", "390"))
BAD = re.compile(r"undefined|NaN|\bnull\b|Infinity|\[object|No games|no games|\bNone\b|\bnone\b|-0\.0\b")


def state(name):
    d = json.loads(json.dumps(DATA))
    built = d["clock"]["built"]
    if name == "pre":
        return d, 1795262400.0
    if name == "live":
        sb = d["sb"]
        start = built + 3600_000
        for tm in sb["ws"]:
            sb["ws"][tm][sb["today"]] = [start, "BOS", 1]
            sb["tn"][tm] = [start, "BOS", 1]
        return d, (start + 40 * 60_000) / 1000
    if name == "post":
        sb = d["sb"]
        sb["today"] = 6
        sb["done"] = True
        for g in sb["games"]:  # a finished week has a winner, not a chance (scoreboard.build)
            g["pa"] = 1.0 if g["as"] > g["bs"] else 0.0 if g["bs"] > g["as"] else 0.5
        d["clock"]["built"] = 1795413600000  # Mon Nov 23 ~1 AM
        return d, 1795413600.0
    raise SystemExit("unknown state " + name)


TEXT = r"""() => { const t = []; for (const el of document.querySelectorAll('body *')) {
  if (el.children.length) continue; const cs = getComputedStyle(el);
  if (cs.display === 'none' || cs.visibility === 'hidden') continue; const r = el.getBoundingClientRect();
  if (!r.width || !r.height) continue; const s = (el.textContent || '').trim(); if (s) t.push(s); } return t; }"""

# text cut off inside its own box (user, 2026-12-18: a "Keep D. Simashev" pill showing "eep D. Simashe"). An ellipsis
# only counts as a fix on a block box: on a flex box it never draws, the text is just sliced at both ends.
CLIP = r"""() => { const t = []; document.querySelectorAll('[id^="v-"].on .rx:not(.open)').forEach(x => x.classList.add('open', 'qa-o'));
  for (const el of document.querySelectorAll('body *')) {
  const cs = getComputedStyle(el); if (cs.display === 'none' || cs.visibility === 'hidden') continue;
  if (!/hidden|clip/.test(cs.overflowX) || el.scrollWidth <= el.clientWidth + 1) continue;
  const r = el.getBoundingClientRect(); if (!r.width || !r.height || r.right < 0 || r.left > innerWidth) continue;
  const g = document.createRange(); g.selectNodeContents(el); const q = g.getBoundingClientRect();
  if (q.left >= r.left - 1 && q.right <= r.right + 1) continue;
  const s = (el.textContent || '').trim(); if (!s || s.length > 60 || /^\d/.test(s)) continue;
  if (cs.textOverflow === 'ellipsis' && !/flex|grid/.test(cs.display)) continue;
  const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) || el.matches('button,a,.chip,.pill,[class*=btn]');
  if (own) t.push('CLIPPED ' + el.tagName.toLowerCase() + '.' + [...el.classList].join('.') + ' "' + s.slice(0, 40) + '" ' + Math.round(q.width) + '>' + Math.round(r.width)); }
  document.querySelectorAll('.qa-o').forEach(x => x.classList.remove('open', 'qa-o')); return t; }"""


def sweep(name):
    d, clock = state(name)
    page = OUT / f"sweep_{name}.html"
    page.write_text(site_builder.render_site(d), encoding="utf-8")
    hits, errs = {}, []
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        ctx = b.new_context(viewport={"width": W, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True)
        ctx.route(lambda u: not u.startswith("file:"), lambda r: r.fulfill(status=200, content_type="image/png", body=PNG)
                  if r.request.resource_type == "image" else r.fulfill(status=200, body='{"events":[]}', content_type="application/json"))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and "Failed to load" not in m.text and errs.append(m.text))
        pg.clock.install(time=clock)
        pg.goto("file://" + str(page) + "#today")
        pg.clock.run_for(2000); pg.wait_for_timeout(600)
        up = pg.evaluate("!!window.FH_UP")

        seen = []

        def grab(where):
            seen.append(where)
            for s in pg.evaluate(TEXT):
                if BAD.search(s):
                    hits.setdefault(s[:120], set()).add(where)
            for s in pg.evaluate(CLIP):
                hits.setdefault(s, set()).add(where)
            sw = pg.evaluate("document.documentElement.scrollWidth")
            if sw > W + 1:
                hits.setdefault(f"SIDEWAYS {sw}px", set()).add(where)

        def settle(ms=700):
            pg.clock.run_for(ms); pg.wait_for_timeout(150)

        def close():
            pg.evaluate("() => { const x = document.querySelector('#mx'); if (x) x.click(); }")
            settle(800)

        tabs = pg.evaluate("[...document.querySelectorAll('#bnav button')].map(b => (b.textContent||'').trim()).filter(Boolean)")
        for t in tabs:
            pg.evaluate("l => { for (const b of document.querySelectorAll('#bnav button')) if ((b.textContent||'').trim()===l) { b.click(); return; } }", t)
            settle()
            subs = pg.evaluate("[...document.querySelectorAll('#snav button')].filter(b => b.offsetParent).map(b => (b.textContent||'').trim())") or [""]
            for s in subs:
                if s:
                    pg.evaluate("l => { for (const b of document.querySelectorAll('#snav button')) if ((b.textContent||'').trim()===l) { b.click(); return; } }", s)
                    settle()
                # open every closed section and drop-down so their text is checked too
                pg.evaluate("() => { document.querySelectorAll('[id^=\"v-\"].on details').forEach(x => x.open = true); }")
                grab(f"{t}/{s}")
                # roster days
                nd = pg.evaluate("document.querySelectorAll('[id^=\"v-\"].on .rd-d').length")
                for i in range(nd):
                    pg.evaluate("i => document.querySelectorAll('[id^=\"v-\"].on .rd-d')[i].click()", i)
                    settle(500)
                    grab(f"{t}/{s}/day{i}")
        # matchup sheets
        pg.evaluate("l => { for (const b of document.querySelectorAll('#bnav button')) if ((b.textContent||'').trim()===l) { b.click(); return; } }", tabs[0])
        settle()
        nmu = pg.evaluate("document.querySelectorAll('[data-mu]').length")
        for i in range(min(nmu, 8)):
            pg.evaluate("i => document.querySelectorAll('[data-mu]')[i].dispatchEvent(new MouseEvent('click',{bubbles:true}))", i)
            settle(900)
            grab(f"sheet{i}")
            pg.evaluate("() => { const t = document.querySelector('[data-mud=\"tg\"]'); if (t) t.click(); }")
            settle(500)
            days = pg.evaluate("[...document.querySelectorAll('.mu-dr[data-mud]')].filter(b=>!b.disabled).map(b=>b.getAttribute('data-mud'))")
            pg.evaluate("() => { const t = document.querySelector('[data-mud=\"tg\"]'); if (t) t.click(); }")
            settle(500)
            for k in days:
                pg.evaluate("k => { const t = document.querySelector('[data-mud=\"tg\"]'); if (t) t.click(); }", k)
                settle(400)
                pg.evaluate("k => { const b = document.querySelector('.mu-dr[data-mud=\"'+k+'\"]'); if (b) b.click(); }", k)
                settle(600)
                grab(f"sheet{i}/day{k}")
                # every score breakdown on this day
                pg.evaluate("() => document.querySelectorAll('#muBody button[data-bd], #muBody .bd-btn').forEach(b => b.click())")
                settle(300)
                grab(f"sheet{i}/day{k}/bd")
            close()
            if i == 0:
                break  # one sheet's days is enough; the others are swiped in the same component
        # player cards
        ids = pg.evaluate("[...new Set([...document.querySelectorAll('a.pl')].map(a => a.getAttribute('data-id') || a.getAttribute('href') || a.textContent))].slice(0, 40)")
        for k in ids:
            ok = pg.evaluate("k => { for (const a of document.querySelectorAll('a.pl')) if ((a.getAttribute('data-id') || a.getAttribute('href') || a.textContent) === k) { a.dispatchEvent(new MouseEvent('click',{bubbles:true})); return true; } return false; }", k)
            if not ok:
                continue
            settle(700)
            grab(f"card {k}")
            pg.evaluate("() => { const b = document.querySelector('#modal [data-pct=\"gl\"]'); if (b) b.click(); }")
            settle(500)
            grab(f"card {k}/log")
            close()
        # game tiles
        ng = pg.evaluate("document.querySelectorAll('[data-gm]').length")
        for i in range(min(ng, 4)):
            pg.evaluate("i => document.querySelectorAll('[data-gm]')[i].dispatchEvent(new MouseEvent('click',{bubbles:true}))", i)
            settle(900)
            grab(f"game{i}")
            close()
        b.close()
    return {"up": up, "visited": len(seen), "sample": [w for w in seen if w.startswith(("sheet", "card", "game"))][:6], "errors": [e for e in errs if "file" not in e][:20], "hits": {k: sorted(v)[:4] for k, v in hits.items()}}


if __name__ == "__main__":
    for s in sys.argv[1:] or ["pre", "live", "post"]:
        print("=== " + s)
        print(json.dumps(sweep(s), indent=1))
