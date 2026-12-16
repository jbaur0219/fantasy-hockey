"""The iOS-style top bar for the app's own full pages (Connect ESPN, Yahoo, sign-in, invite...).

The Home Screen app has no browser bar, so a page without its own way back is a dead end (user, 2026-12-10, Connect ESPN
on iPhone: "There is no back button pages like this all need to have intuitive navigation"). Every full page outside the
app shell gets this bar: a Back chevron at the top left, a swipe from the left edge that follows the finger, and a
sensible place to land:
  - came from another page of the app (same site): go back to it (the app reopens where you were);
  - opened fresh (a link, a bookmark, Safari after the ESPN bookmark): go to `home` (the app).
`only_from_app=True` shows the bar only when there is a page of the app to go back to (the sign-in page is the first
screen of a signed-out app, so it has nothing to go back to then).
A page with its own inner screens (Connect ESPN's steps) sets window.pnBack: return true when it went back a screen
itself, so Back and the edge swipe step back through those screens before leaving the page.
"""
import json

CSS = (
    ".pn{position:fixed;left:0;right:0;top:0;z-index:50;padding-top:env(safe-area-inset-top);"
    "transition:background-color .25s,box-shadow .25s}"
    ".pn.sc{background:rgba(249,249,249,.8);-webkit-backdrop-filter:saturate(180%) blur(20px);"
    "backdrop-filter:saturate(180%) blur(20px);box-shadow:0 .5px 0 rgba(60,60,67,.29)}"
    "@media (prefers-color-scheme:dark){.pn.sc{background:rgba(0,0,0,.72);box-shadow:0 .5px 0 rgba(84,84,88,.65)}}"
    ".pn-in{max-width:430px;margin:0 auto;height:44px;display:flex;align-items:center}"
    ".pn-b{display:inline-flex;align-items:center;gap:1px;height:44px;margin:0;padding:0 14px 0 8px;border:0;"
    "background:none;color:var(--acc,#1463ff);font:17px -apple-system,BlinkMacSystemFont,system-ui,sans-serif;"
    "letter-spacing:-.02em;cursor:pointer;-webkit-tap-highlight-color:transparent;transition:opacity .35s;width:auto;"
    "min-height:0;border-radius:0}"
    ".pn-b:active{opacity:.32;transition:none}"
    ".pn-b svg{width:24px;height:24px;flex:none}"
    ".pn-b svg path{fill:none;stroke:currentColor;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}"
    "html.pn-sw,html.pn-sw body{overflow-x:hidden}"
)

_JS = r"""(function(){
var H=__HOME__,O=__ONLY__,bar=document.getElementById('pn');if(!bar)return;
function fromApp(){try{var r=document.referrer&&new URL(document.referrer);
  return !!r&&r.origin===location.origin&&r.pathname!==location.pathname&&history.length>1;}catch(e){return false;}}
if(O&&!fromApp()){bar.remove();return;}
bar.hidden=false;
function back(){if(window.pnBack&&window.pnBack())return;if(fromApp())history.back();else location.href=H;}
/* iPhone draws its own swipe back (the real one: this page slides off over a picture of the page you came from, with the
   parallax and shadow) whenever there is a page to go back to. A second swipe of our own on top of it moved this page
   twice as far and left black gaps (user, 2026-12-16, Ryft Control > Settings), so ours only runs where iOS has none:
   a page opened fresh, or the Ryft iPhone app (its web view has no back gesture). */
var NAT=!!(window.Capacitor||(window.RYFT&&window.RYFT.native)),
  IOS=/iP(hone|ad|od)/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1),
  SYS=IOS&&!NAT&&history.length>1;
/* Back tapped: this page eases off to the right and the app slides the page you return to in from the left (fh_pop) */
bar.querySelector('.pn-b').onclick=function(){
  if(window.pnBack&&window.pnBack())return;
  if(!fromApp()){back();return;}
  try{sessionStorage.setItem('fh_pop',String(Date.now()));}catch(e){}
  if(matchMedia('(prefers-reduced-motion: reduce)').matches){history.back();return;}
  B.style.transition='transform .22s cubic-bezier(.4,0,1,1),opacity .22s cubic-bezier(.4,0,1,1)';
  B.style.transform='translateX(28%)';B.style.opacity='0';de.classList.add('pn-sw');setTimeout(function(){history.back();},200);};
function sc(){bar.classList.toggle('sc',(window.pageYOffset||0)>4);}
window.addEventListener('scroll',sc,{passive:true});sc();
/* swipe from the left edge: the page follows the finger and goes back past a third of the screen or on a flick */
var x0=null,y0=0,dx=0,on=false,t=[],de=document.documentElement,B=document.body;
function put(x,anim){B.style.transition=anim?'transform .35s cubic-bezier(.2,.8,.2,1)':'none';
  B.style.transform=x?'translateX('+x+'px)':'';}
document.addEventListener('touchstart',function(e){var p=e.touches[0];
  if(SYS||e.touches.length!==1||p.clientX>24)return;x0=p.clientX;y0=p.clientY;dx=0;on=false;t=[[x0,performance.now()]];},{passive:true});
document.addEventListener('touchmove',function(e){if(x0==null)return;var p=e.touches[0],d=p.clientX-x0;
  if(!on){if(Math.abs(p.clientY-y0)>Math.abs(d)){x0=null;return;}if(d<8)return;on=true;de.classList.add('pn-sw');}
  if(e.cancelable)e.preventDefault();dx=Math.max(0,d);t.push([p.clientX,performance.now()]);if(t.length>5)t.shift();put(dx);},{passive:false});
function end(){if(x0==null)return;x0=null;if(!on)return;on=false;
  var a=t[0],b=t[t.length-1],v=(a&&b&&b[1]>a[1])?(b[0]-a[0])/(b[1]-a[1]):0,W=window.innerWidth||390;
  if(dx>W/3||(v>0.4&&dx>30)){if(window.pnBack&&window.pnBack()){put(0,true);setTimeout(function(){de.classList.remove('pn-sw');},360);return;}put(W,true);setTimeout(back,300);}else{put(0,true);setTimeout(function(){de.classList.remove('pn-sw');},360);}}
document.addEventListener('touchend',end);document.addEventListener('touchcancel',end);
window.addEventListener('pageshow',function(){put(0);B.style.opacity='';de.classList.remove('pn-sw');});
})();"""

CHEV = "<svg viewBox='0 0 28 28' aria-hidden='true'><path d='M17 7l-7 7 7 7'/></svg>"


def bar(home="/", label="Back", only_from_app=False):
    """The bar's markup and script; put it right after <body>. Pages must also include CSS in their <style>."""
    js = _JS.replace("__HOME__", json.dumps(home)).replace("__ONLY__", "true" if only_from_app else "false")
    return (f"<nav class='pn' id='pn' hidden><div class='pn-in'><button type='button' class='pn-b' aria-label='{label}'>"
            f"{CHEV}<span>{label}</span></button></div></nav><script>{js}</script>")
