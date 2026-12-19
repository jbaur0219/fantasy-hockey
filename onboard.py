"""The shared look of the app's setup pages (Connect ESPN, Yahoo, sign-in, Add your team, team pickers).

User, 2026-12-10, on Connect ESPN: "I know we are going for the simple apple aesthetic but the page looks antiquated"
(it was a settings-style list full of grey text). Setup pages now look like a current iOS onboarding screen:
  - a centered hero: a colored symbol tile, a short bold title, one short line under it;
  - few words: a long how-to becomes one step per screen with tap paths drawn as chips (Share > Add Bookmark);
  - the main action is a big capsule button pinned at the bottom (thumb reach), with a quiet text button under it;
  - plain white (black in dark mode) page, soft filled cards with large rounded corners, never a grey settings list.
Every setup page uses CSS + hero() from here so they all match. ESPN's page builds the same markup in its own script.
"""
import json

CSS = (
    ":root{--bg:#fff;--fill:#f2f2f7;--tx:#000;--mut:rgba(60,60,67,.6);--sep:rgba(60,60,67,.18);--acc:#1463ff;"
    "--bad:#ff3b30;--ok:#34c759;--chip:#fff}"
    "@media (prefers-color-scheme:dark){:root{--bg:#000;--fill:#1c1c1e;--tx:#fff;--mut:rgba(235,235,245,.6);"
    "--sep:rgba(84,84,88,.5);--acc:#4aa3ff;--bad:#ff453a;--ok:#30d158;--chip:#2c2c2e}}"
    "*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}"
    "html,body{margin:0;background:var(--bg);color:var(--tx);font:17px/1.35 -apple-system,BlinkMacSystemFont,"
    "\"SF Pro Text\",system-ui,sans-serif;-webkit-text-size-adjust:100%;-webkit-font-smoothing:antialiased}"
    "body{overflow-x:hidden}"
    "main.ob{max-width:430px;margin:0 auto;min-height:100vh;min-height:100dvh;display:flex;flex-direction:column;"
    "padding:calc(env(safe-area-inset-top) + 56px) 20px 0}"
    # iOS Home Screen app starts one status bar short unless the root is sized in vh (see the note at the end of app.css)
    "@media (display-mode:standalone),(display-mode:fullscreen){html{height:100vh}main.ob{min-height:100vh}}"
    ".ob-body{flex:1}"
    # hero
    ".hero{text-align:center;padding:12px 8px 26px}"
    ".hero .gl{width:80px;height:80px;border-radius:22px;margin:0 auto 22px;display:flex;align-items:center;"
    "justify-content:center;color:#fff;background:linear-gradient(160deg,var(--g1,#3d9bff),var(--g2,#0057e0));"
    "box-shadow:0 10px 24px -10px var(--g2,#0057e0)}"
    ".hero .gl svg{width:44px;height:44px}.hero .gl.br-espn svg{width:46px;height:46px;transform:translate(1px,1px)}"
    ".hero .gl.br-yahoo svg{width:42px;height:42px}"
    ".hero .gl img{width:80px;height:80px;border-radius:22px;display:block}"
    ".hero.sm{padding-bottom:20px}.hero.sm .gl{width:60px;height:60px;border-radius:16px;margin-bottom:16px}"
    ".hero.sm .gl svg{width:32px;height:32px}.hero.sm .gl img{width:60px;height:60px;border-radius:16px}"
    ".hero h1{font-size:30px;line-height:1.15;font-weight:700;letter-spacing:-.4px;margin:0 0 10px;overflow-wrap:break-word}"
    ".hero p{font-size:17px;color:var(--mut);margin:0 auto;max-width:330px;overflow-wrap:break-word}"
    # filled cards and rows
    ".card{background:var(--fill);border-radius:22px;overflow:hidden;margin:0 0 16px}"
    ".row{display:flex;align-items:center;gap:14px;width:100%;min-height:60px;padding:12px 18px;border:0;"
    "background:none;color:inherit;font:inherit;text-align:left;text-decoration:none;position:relative;cursor:pointer}"
    ".row+.row:before{content:\"\";position:absolute;top:0;left:18px;right:0;height:.5px;background:var(--sep)}"
    ".row:active{background:rgba(128,128,128,.14);transition:none}.row[disabled],.row.off{cursor:default}"
    ".row.off,.row.off:active{opacity:.45;background:none}"
    ".row .m{flex:1;min-width:0}.row .t{font-weight:600;overflow-wrap:break-word}"
    ".row .s{font-size:15px;color:var(--mut);margin-top:1px;overflow-wrap:break-word}"
    ".tile{flex:none;width:40px;height:40px;border-radius:11px;display:flex;align-items:center;justify-content:center;"
    "color:#fff;font:700 19px/1 -apple-system,system-ui;background:var(--acc)}.tile svg{width:22px;height:22px}"
    ".tile.br{width:44px;height:44px;border-radius:12px;box-shadow:inset 0 0 0 .5px rgba(255,255,255,.18),0 6px 14px -8px rgba(0,0,0,.45)}"
    ".tile.br svg{width:24px;height:24px}.br-espn svg{width:25px;height:25px;transform:translate(.5px,.5px)}"
    ".chev{flex:none;width:9px;height:9px;border:solid var(--mut);border-width:2.2px 2.2px 0 0;transform:rotate(45deg);"
    "margin-right:4px;opacity:.7}"
    ".ck{flex:none;width:24px;height:24px;border-radius:12px;border:1.5px solid var(--mut);display:flex;"
    "align-items:center;justify-content:center;transition:background .2s,border-color .2s}"
    ".on .ck{background:var(--acc);border-color:var(--acc)}"
    ".on .ck:after{content:\"\";width:6px;height:11px;border:solid #fff;border-width:0 2.2px 2.2px 0;"
    "transform:translateY(-1px) rotate(45deg)}"
    ".tag{flex:none;font-size:15px;color:var(--mut)}"
    # inputs inside a card
    ".card label{display:flex;align-items:center;min-height:54px;padding:0 18px;position:relative}"
    ".card label+label:before{content:\"\";position:absolute;top:0;left:18px;right:0;height:.5px;background:var(--sep)}"
    ".card label span{width:104px;flex:none}"
    ".card input{flex:1;min-width:0;border:0;background:transparent;color:var(--tx);font:inherit;padding:14px 0;outline:none}"
    # buttons: capsule, newest iOS
    # the label fills the capsule and it springs back when let go, like the app's big buttons (2026-12-15)
    ".btn{--bt:var(--acc);display:block;width:100%;min-height:56px;border:0;border-radius:999px;color:#fff;"
    "background:linear-gradient(180deg,color-mix(in srgb,var(--bt) 82%,#fff),var(--bt) 55%);"
    "box-shadow:0 10px 24px -8px color-mix(in srgb,var(--bt) 60%,transparent),inset 0 1px 0 rgba(255,255,255,.28);"
    "font:700 19px/56px -apple-system,BlinkMacSystemFont,system-ui,sans-serif;letter-spacing:-.02em;text-align:center;text-decoration:none;"
    "cursor:pointer;-webkit-tap-highlight-color:transparent;transition:opacity .25s,transform .45s cubic-bezier(.34,1.3,.64,1)}"
    ".btn:active{transform:scale(.95);transition:transform .12s ease}.btn[disabled]{opacity:.35;transform:none}"
    ".btn.gray{background:var(--fill);color:var(--acc);box-shadow:none}.btn.done{--bt:var(--ok)}"
    # the app's signature gradient (Broadcast identity, 2026-12-15) on the main button and the hero tile
    ".btn:not(.gray):not(.done):not(.bad){background:linear-gradient(180deg,rgba(255,255,255,.16),rgba(255,255,255,0) 55%),"
    "linear-gradient(120deg,#2f5bff,#1a8cff 52%,#17b2ee);box-shadow:0 10px 24px -8px rgba(26,120,255,.4),inset 0 1px 0 rgba(255,255,255,.28)}"
    ".lk{display:block;width:100%;min-height:44px;margin-top:6px;border:0;background:none;color:var(--acc);"
    "font:17px -apple-system,system-ui,sans-serif;text-align:center;text-decoration:none;line-height:44px;cursor:pointer}"
    ".lk:active{opacity:.4}.lk.bad{color:var(--bad)}"
    # the action area pinned to the bottom
    ".dock{position:sticky;bottom:0;margin:12px -20px 0;padding:14px 20px calc(env(safe-area-inset-bottom) + 14px);"
    "background:linear-gradient(to bottom,rgba(0,0,0,0),var(--bg) 18px)}"
    ".note{font-size:13px;color:var(--mut);text-align:center;margin:14px 12px 0;overflow-wrap:break-word}"
    ".note svg{width:12px;height:12px;vertical-align:-1px;margin-right:3px}"
    ".msg{min-height:20px;color:var(--bad);font-size:15px;margin:10px 4px 0;text-align:center}"
    ".msg:empty{display:none}"
    "a{color:var(--acc);text-decoration:none}"
)

# SF Symbols-style line glyphs (drawn here, white on the hero tile).
_S = "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
GLYPHS = {
    "link": _S + "<path d='M10 14a4.5 4.5 0 0 0 6.4 0l3.2-3.2a4.5 4.5 0 0 0-6.4-6.4l-1.1 1.1'/>"
                 "<path d='M14 10a4.5 4.5 0 0 0-6.4 0l-3.2 3.2a4.5 4.5 0 0 0 6.4 6.4l1.1-1.1'/></svg>",
    "copy": _S + "<rect x='8' y='8' width='12' height='12' rx='2.5'/><path d='M16 8V6.5A2.5 2.5 0 0 0 13.5 4h-7A2.5 2.5 0 0 0 4 6.5v7A2.5 2.5 0 0 0 6.5 16H8'/></svg>",
    "bookmark": _S + "<path d='M6.5 3.5h11a1 1 0 0 1 1 1v16l-6.5-4-6.5 4v-16a1 1 0 0 1 1-1z'/></svg>",
    "paste": _S + "<path d='M9 4.5h6M8.5 3h7a1 1 0 0 1 1 1v1.5a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z'/>"
                  "<path d='M16.5 5h1A1.5 1.5 0 0 1 19 6.5v13a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19.5v-13A1.5 1.5 0 0 1 6.5 5h1'/>"
                  "<path d='M9 12.5h6M9 16h4'/></svg>",
    "tap": _S + "<path d='M9 11V5.5a1.5 1.5 0 0 1 3 0V11m0-1.5a1.5 1.5 0 0 1 3 0V11m0-.5a1.5 1.5 0 0 1 3 0v3.5a7 7 0 0 1-7 7h-.6a6 6 0 0 1-4.6-2.2L4.6 16a1.6 1.6 0 0 1 2.4-2.1L9 15.5'/></svg>",
    "check": "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.6' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M5 12.5l4.5 4.5L19 7.5'/></svg>",
    "list": _S + "<path d='M9 6.5h11M9 12h11M9 17.5h11'/><circle cx='4.5' cy='6.5' r='1' fill='currentColor'/>"
                 "<circle cx='4.5' cy='12' r='1' fill='currentColor'/><circle cx='4.5' cy='17.5' r='1' fill='currentColor'/></svg>",
    "warn": _S + "<path d='M12 4l9 16H3z'/><path d='M12 10v4.5M12 17.5v.01'/></svg>",
    "laptop": _S + "<rect x='4.5' y='5' width='15' height='10.5' rx='1.5'/><path d='M2.5 19h19'/></svg>",
    "safari": _S + "<circle cx='12' cy='12' r='8.5'/><path d='M15.5 8.5l-2 5-5 2 2-5z'/></svg>",
    "lock": "<svg viewBox='0 0 24 24' fill='currentColor' aria-hidden='true'><path d='M7 10V7.5a5 5 0 0 1 10 0V10h.5A1.5 1.5 0 0 1 19 11.5v8a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19.5v-8A1.5 1.5 0 0 1 6.5 10zm2 0h6V7.5a3 3 0 0 0-6 0z'/></svg>",
}
# hero tile colors: (top, bottom) of the gradient
TINTS = {"blue": ("#3d9bff", "#0057e0"), "green": ("#4cd964", "#1fa83a"), "orange": ("#ffb340", "#f07800"),
         "purple": ("#b36bff", "#6a2ee0"), "red": ("#ff6b5e", "#d9241a"), "gray": ("#a1a1a6", "#6c6c70")}
APP_ICON = "<img src='/apple-touch-icon-v5.png' alt=''>"
# Platform marks (user, 2026-12-18, on "E" / "Y" letter tiles: "this section looks too basic. can we get real logos?").
# ESPN's E mark and Yahoo's Y! mark, white on each brand's own color, the way their app icons wear them.
BRAND = {
    "espn": ("#e4002b", "<svg viewBox='0 0 24 24' aria-hidden='true'><path fill='#fff' d='M3.481 9.786L2 21.873h17.574l.649-5.247H9.221"
             "l.268-2.256h11.016l.564-4.584Zm.945-7.659L3.749 7.67h17.574L22 2.127Z'/></svg>"),
    "yahoo": ("#6001d2", "<svg viewBox='0 0 512 512' aria-hidden='true'><path fill='#fff' d='M223.69 141.06L167 284.23l-56-143.17H14.93"
              "l105.83 249.13L82.19 480h94.17l140.91-338.94Zm105.4 135.79a58.22 58.22 0 1 0 58.22 58.22a58.22 58.22 0 0 0-58.22-58.22"
              "M394.65 32l-93 223.47h104.79L499.07 32Z'/></svg>"),
}


def brand_tile(k):
    """A platform's logo tile for a row (.tile.br)."""
    bg, svg = BRAND[k]
    return f"<span class='tile br br-{k}' style='background:{bg}'>{svg}</span>"


def hero(glyph, title, sub="", tint="blue", small=False):
    """The centered top of a setup page. glyph: a GLYPHS key, or 'app' for the app's own icon."""
    g1, g2 = TINTS.get(tint, TINTS["blue"])
    inner = APP_ICON if glyph == "app" else GLYPHS.get(glyph, "")
    style = "background:none;box-shadow:0 10px 24px -12px rgba(0,0,0,.5)" if glyph == "app" else f"--g1:{g1};--g2:{g2}"
    return (f"<div class='hero{' sm' if small else ''}'><div class='gl' style='{style}'>{inner}</div><h1>{title}</h1>"
            + (f"<p>{sub}</p>" if sub else "") + "</div>")


def brand_hero(k, title, sub=""):
    """The centered top of a setup page that belongs to one platform (Connect ESPN): its logo tile, big."""
    bg, svg = BRAND[k]
    return (f"<div class='hero'><div class='gl br-{k}' style='background:{bg};box-shadow:0 14px 30px -12px {bg}'>{svg}</div>"
            f"<h1>{title}</h1>" + (f"<p>{sub}</p>" if sub else "") + "</div>")


def js_kit():
    """The same hero builder for pages that draw themselves in script: H(glyph,title,sub,tint,small)."""
    return ("var OBG=" + json.dumps(GLYPHS) + ",OBT=" + json.dumps(TINTS) + ",OBB=" + json.dumps(BRAND) + ";"
            "function HB(k,t,s){var b=OBB[k];return '<div class=\"hero\"><div class=\"gl br-'+k+'\" style=\"background:'+b[0]+';box-shadow:0 14px 30px -12px '+b[0]+'\">'+b[1]+'</div><h1>'+t+'</h1>'+(s?'<p>'+s+'</p>':'')+'</div>';}"
            "function H(g,t,s,c,sm){var k=OBT[c||'blue']||OBT.blue;return '<div class=\"hero'+(sm?' sm':'')+'\"><div class=\"gl\" "
            "style=\"--g1:'+k[0]+';--g2:'+k[1]+'\">'+(OBG[g]||'')+'</div><h1>'+t+'</h1>'+(s?'<p>'+s+'</p>':'')+'</div>';}")


def page(title, body, dock="", script="", nav=True, home="/", only_from_app=False):
    """A whole setup page: hero/body scrolls, dock (buttons) stays pinned at the bottom. Returns str."""
    import pagenav
    return ("<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,"
            "initial-scale=1,viewport-fit=cover'><meta name=apple-mobile-web-app-capable content=yes>"
            "<meta name=apple-mobile-web-app-status-bar-style content=black-translucent>"
            "<meta name=color-scheme content='light dark'><title>" + title + "</title><style>" + CSS
            + (pagenav.CSS if nav else "") + "</style></head><body>"
            + (pagenav.bar(home, only_from_app=only_from_app) if nav else "")
            + "<main class=ob><div class=ob-body>" + body + "</div>"
            + (f"<div class=dock>{dock}</div>" if dock else "") + "</main>"
            + (f"<script>{script}</script>" if script else "") + "</body></html>")


# Ryft's assistant mark (the "Ice halo" R), white, for the wait page and the iPhone app's building moment
RR_MARK = ("<svg viewBox='0 0 24 24' aria-hidden='true'><path fill='#fff' d='M3.28 4.65C3.26 4.68 3.25 4.67 3.73 4.91C4.33 5.21 4.94 5.59 "
           "5.67 6.13C7.83 7.74 8.08 7.92 8.25 8.02L8.38 8.11 12.95 8.13C16.16 8.14 17.59 8.16 17.73 8.19C18.88 8.38 19.36 9.8 18.53 "
           "10.59C18.08 11.02 18.44 10.99 13.57 10.99C8.46 10.99 8.46 10.99 7.48 11.31C6.25 11.72 5.48 12.34 4.14 14C4.04 14.12 3.86 "
           "14.34 3.75 14.48C3.63 14.63 3.29 15.06 2.98 15.46C2.47 16.1 2.29 16.34 1.71 17.07C1.6 17.2 1.36 17.51 1.17 17.77C.97 18.02 "
           ".67 18.42.48 18.66C.05 19.23-.01 19.31.01 19.35C.04 19.39 6.51 19.4 6.59 19.37C6.65 19.34 6.81 19.15 8.67 16.86C10.6 14.48 "
           "11.11 13.95 11.76 13.6C12.13 13.4 12.43 13.32 12.82 13.3L13.16 13.28 13.45 13.55C13.61 13.69 14.01 14.1 14.34 14.45C14.67 "
           "14.8 15.05 15.21 15.18 15.35C15.32 15.5 15.56 15.76 15.73 15.94C15.89 16.12 16.27 16.53 16.57 16.86C16.87 17.19 17.47 17.84 "
           "17.89 18.31C18.32 18.77 18.7 19.2 18.76 19.25L18.86 19.35 21.4 19.35C22.81 19.35 23.97 19.34 23.99 19.33C24.02 19.31 23.28 "
           "18.56 21.77 17.04C20.52 15.8 19.49 14.76 19.47 14.73C19.42 14.64 19.49 14.59 19.82 14.51C21.13 14.18 22.2 12.96 22.61 "
           "11.32C23.17 9.15 22.28 6.95 20.32 5.62C19.5 5.07 18.57 4.73 17.59 4.65C17.17 4.61 3.3 4.61 3.28 4.65'/></svg>")
