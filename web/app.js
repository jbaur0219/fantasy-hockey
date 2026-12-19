/* Script errors on a phone go to the server (POST api/client-error), which passes them to Sentry only when the
   operator set SENTRY_DSN; otherwise the server drops them. At most 3 a page load, never the same one twice, nothing
   personal: the message, file, line, stack and which tab was open. Never shows anything to the user. */
(function(){
  var sent={},n=0;
  function rep(msg,src,line,stack){
    try{
      var k=msg+'|'+src+'|'+line;if(sent[k]||n>=3)return;sent[k]=1;n++;
      fetch('api/client-error',{method:'POST',headers:{'Content-Type':'application/json'},keepalive:true,
        body:JSON.stringify({msg:String(msg||'').slice(0,300),src:String(src||'').split('?')[0].slice(-120),line:line||'',
          stack:String(stack||'').slice(0,2000),page:(location.hash||'').slice(0,60),
          v:(document.querySelector('script[src*="app."]')||{}).src||''})}).catch(function(){});
    }catch(e){}
  }
  window.addEventListener('error',function(e){if(e&&e.message)rep(e.message,e.filename,e.lineno,e.error&&e.error.stack);});
  window.addEventListener('unhandledrejection',function(e){var r=e&&e.reason;rep('Unhandled: '+((r&&r.message)||r),'','',r&&r.stack);});
})();

(function(){
var D=JSON.parse(document.getElementById('data').textContent);
var BAD=['OUT','INJURY_RESERVE','SUSPENSION'];
/* the active team's platform, for wording (PR 51 follow-up: a Yahoo team never reads "in ESPN" about its own league) */
function pfIsEspn(){var p=D.rules&&D.rules.platform;return !p||p==='espn';}
function pfN(){var p=D.rules&&D.rules.platform;return pfIsEspn()?'ESPN':({yahoo:'Yahoo',fantrax:'Fantrax'}[p]||p);}
function $(s,r){return (r||document).querySelector(s);}
function $$(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s));}
/* badge words are sentence case ("Start", never "START"); the server's goalie calls arrive in capitals */
function sentCase(v){v=String(v||'');return v.charAt(0).toUpperCase()+v.slice(1).toLowerCase();}
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function f(x,d){if(x==null||isNaN(x))return '-';return Number(x).toFixed(d==null?2:d);}
function sgn(x,d){return (x>=0?'+':'')+f(x,d);}
/* categories / roto leagues (cats.py): the advice's numbers are category values, shown in the league's own terms */
function cMode(){var m=(D.rules||{}).mode;return m==='each'||m==='most'||m==='roto'?m:'';}
function gU(v){var m=cMode(),k=(D.rules||{}).k;if(!m||!k)return {n:sgn(v,1),u:'pts'};var x=v/k;
  if(m==='most')return {n:(x>=0?'+':'')+Math.round(x*100)+'%',u:'to win'};
  return {n:(x>=0?'+':'')+x.toFixed(2),u:m==='roto'?'roto pts':'cats'};}
function gT(v){var g=gU(v);return g.n+' '+g.u;}
function gH(v,sp){var g=gU(v);return g.n+'<small>'+(sp?' ':'')+g.u+'</small>';}
var ALL={};
function allBuild(){
  ALL={};
  D.mine.concat(D.fas).forEach(function(p){ALL[p.id]=p;});
  D.teams.forEach(function(t){t.players.forEach(function(p){if(!ALL[p.id])ALL[p.id]=p;});});
  /* players only on a later day's ESPN lineup (added after a lock): sb.xp, built by scoreboard.py */
  if(D.sb&&D.sb.xp)Object.keys(D.sb.xp).forEach(function(k){(D.sb.xp[k]||[]).forEach(function(p){if(!ALL[p.id])ALL[p.id]=p;});});
}
allBuild();
function plink(p){return '<a class="pl" data-id="'+p.id+'">'+esc(p.n)+'</a> <span class="muted">('+esc(p.pos)+', '+esc(p.tm)+')</span>';}
function isInj(p){return BAD.indexOf(p.inj)>=0;}
/* ESPN's status codes in plain words: injLabel = full ("Day-to-day"), injShort = for tight spots ("DTD") */
var INJ_TXT={DAY_TO_DAY:['Day-to-day','DTD'],OUT:['Out','OUT'],INJURY_RESERVE:['Injured reserve','IR'],SUSPENSION:['Suspended','SUSP']};
function injLabel(s){if(INJ_TXT[s])return INJ_TXT[s][0];var t=String(s||'').replace(/_/g,' ').toLowerCase();return t.charAt(0).toUpperCase()+t.slice(1);}
function injShort(s){return INJ_TXT[s]?INJ_TXT[s][1]:injLabel(s);}
/* the one status chip for player rows (user, 2026-12-16: gray "IR · IR" was easy to miss): said once, red when he
   can't play (IR / OUT / SUSP), amber for day-to-day. It reads ESPN's injury status only, never the fantasy slot: a
   healthy player a manager left in an IR spot is not injured (user, 2026-12-17: Sergachev tagged IR while playing).
   cls = the row's chip class */
function injChip(p,cls){p=p||{};var q=(p.inj==null&&ALL[p.id])?ALL[p.id]:p,c=q.inj&&q.inj!=='ACTIVE'?q.inj:'';
  return c?'<i class="'+(cls||'ij')+(c==='DAY_TO_DAY'?' dtd':'')+'">'+esc(injShort(c))+'</i>':'';}
/* ESPN's expected return (p.ret "YYYY-MM-DD" or "season", injured players only). retDays: days from TODAY (New York)
   to the date; null when there is none. A date that has passed is stale, so it is shown nowhere but the player card. */
/* today's Eastern date. Making an Intl formatter is slow (~60 us, more on a phone), and trade values ask for today once
   per injured player per lineup tried, millions of times in the Trade finder (user, 2026-12-17: a team took ~20 s to
   load after injured players started counting from their return, PR 144). So one formatter is kept, and today's date is
   reused for a minute. */
function nyIso(ms){try{var f=nyIso.f||(nyIso.f=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}));
  if(ms!=null)return f.format(new Date(ms));var n=Date.now();if(nyIso.v&&n-nyIso.t<6e4&&n>=nyIso.t)return nyIso.v;nyIso.t=n;return nyIso.v=f.format(new Date(n));}
  catch(e){return new Date().toISOString().slice(0,10);}}
function isoMs(s){var c=isoMs.c||(isoMs.c={});if(c[s]!=null)return c[s];var a=String(s).split('-');return c[s]=Date.UTC(+a[0],+a[1]-1,+a[2]);}   /* remembered: trade values ask millions of times */
function retDays(p){if(!p||!p.ret||p.ret==='season'||p.inj==='ACTIVE')return null;return Math.round((isoMs(p.ret)-isoMs(nyIso()))/864e5);}
var RET_MO=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],RET_WD=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'],RET_WDL=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
/* "Back Sat" / "Back Dec 12" / "Out for the season"; '' when unknown or stale. long=true for the player card */
function retTxt(p,long){
  if(!p||!p.inj||p.inj==='ACTIVE')return '';
  if(p.ret==='season')return 'Out for the season';
  var n=retDays(p);if(n==null||n<=0)return '';
  var d=new Date(isoMs(p.ret)),wd=d.getUTCDay(),md=RET_MO[d.getUTCMonth()]+' '+d.getUTCDate();
  if(long)return 'Expected back '+(n===1?'tomorrow, ':RET_WDL[wd]+', ')+md+(n>1?' (in '+n+' days)':'');
  return 'Back\u00a0'+(n===1?'tomorrow':(n<=6?RET_WD[wd]:md.replace(' ','\u00a0')));  /* never "Back Dec" / "5" on two lines */
}
/* is he still expected to be out on day iso? (no date = treat as out only if OUT / IR / suspended) */
function retOutOn(p,iso){if(!p||!p.inj||p.inj==='ACTIVE')return false;if(p.ret==='season')return true;if(!p.ret||retDays(p)<=0)return BAD.indexOf(p.inj)>=0;return iso<p.ret;}
/* the status box on player cards: "Out · Lower body" over "Expected back Friday, Dec 12 (in 14 days)" */
function injBox(p,cls,st){
  if(!p.inj||p.inj==='ACTIVE')return '';
  var r='';
  if(p.ret==='season')r='Out for the season';
  else{var n=retDays(p);if(n!=null&&n>=0){var d=new Date(isoMs(p.ret));r='Est. return: '+(n===0?'Today':n===1?'Tomorrow':RET_MO[d.getUTCMonth()]+' '+d.getUTCDate());}}
  return '<div class="'+cls+'"'+(st?' style="'+st+'"':'')+'>'+esc(injLabel(p.inj))+(r?'<span class="inj-ret"> &middot; '+esc(r)+'</span>':'')+'</div>';
}
/* weekly value over the next 4 weeks (per-game outlook x team games / 4), so one week's schedule never decides a trade */
/* VMODE 'po' (playoffs planner window, Feb 1 to the trade deadline): a player's value is points per playoff week instead of
   per week over the next 4 weeks. Trades are then judged on both (poTrade). */
var VMODE='';
function poWk(tm){var P=D.playoffs,g=P&&P.teams&&P.teams[tm];return g?g.reduce(function(a,b){return a+b;},0)/g.length:0;}
/* keeper / dynasty leagues (D.dyn, dynasty.py): trades blend this season's per game with the long-term one (p.dv), the future
   seasons weighted D.dyn.w weeks next to the weeks left. Redraft leagues have no D.dyn: per game is p.out, as always. */
function dynPg(p){var o=p.out||0;if(VMODE!=='ros'||!D.dyn||p.dv==null)return o;var lt=p.grp==='G'?p.dv/(p.sp||0.5):p.dv,R=D.grosw||1,w=D.dyn.w||0;return (R*o+w*lt)/(R+w);}
/* Trades (rest of season 'ros', playoff weeks 'po'): an injured player counts from his return, never as zero all year
   (user, 2026-12-16, Vasilevskiy-for-Tage Thompson: an OUT player used to be worth nothing for the rest of the season,
   so trading him away looked free). Share of the weeks left he plays = days after ESPN's expected return (p.ret, plus
   RET_SLIP days because those dates often slip a game or two) over the days left. No date, or one that has passed:
   RET_GUESS days by status (a guess, not measured; accuracy.py logs "ret" so it can be checked). Out for the season = 0.
   Playoff weeks are months away, so only out-for-the-season counts there. The week views (VMODE '') are unchanged. */
var RET_SLIP=2;
var RET_GUESS={OUT:14,INJURY_RESERVE:28,SUSPENSION:7};
function availFrac(p){
  if((VMODE!=='ros'&&VMODE!=='po')||!p||!p.inj||p.inj==='ACTIVE'||(BAD.indexOf(p.inj)<0&&p.slot!=='IR'))return 1;
  if(p.ret==='season')return 0;
  if(VMODE==='po')return 1;
  var n=retDays(p);if(n==null||n<=0)n=RET_GUESS[p.inj]||7;
  var span=(D.grosw||1)*7;return Math.max(0,Math.min(1,(span-n-RET_SLIP)/span));
}
/* who can fill a lineup spot: week views drop anyone on IR or out; trade views keep anyone who will be back (availFrac) */
function plays(p){return (VMODE==='ros'||VMODE==='po')?availFrac(p)>0:(p.slot!=='IR'&&!isInj(p));}
function val(p){var g=VMODE==='po'?poWk(p.tm):(VMODE==='ros'&&D.gros&&D.gros[p.tm]!=null)?D.gros[p.tm]/(D.grosw||1):(D.g28&&D.g28[p.tm]!=null)?D.g28[p.tm]/4:p.g7;var o=dynPg(p)*availFrac(p);return p.grp==='G'?o*g*(p.sp||0.5):o*g;}
/* the best lineup: top 9 F, 5 D, the best F/D left as the utility spot, top 2 G. Each player's value is worked out once
   here, never inside a sort (Trade lab and Ask Ryft run this ~30,000 times per team: a val() per comparison made the
   league-wide trade search take 5 s on a phone, user 2026-12-19: Ask Ryft "pretty clunky and slows down the app") */
function lnPick(players){
  var F=[],Dd=[],G=[];
  for(var i=0;i<players.length;i++){var p=players[i];if(p.grp!=='F'&&p.grp!=='D'&&p.grp!=='G')continue;if(!plays(p))continue;
    (p.grp==='F'?F:p.grp==='D'?Dd:G).push({p:p,v:val(p)});}
  function dn(x,y){return y.v-x.v;}
  F.sort(dn);Dd.sort(dn);G.sort(dn);
  var used=F.slice(0,9).concat(Dd.slice(0,5)),rest=F.slice(9).concat(Dd.slice(5)),u=null;
  for(var j=0;j<rest.length;j++)if(!u||rest[j].v>u.v)u=rest[j];
  if(u)used.push(u);
  return used.concat(G.slice(0,2));
}
function lineup(players){var L=lnPick(players),s=0;for(var i=0;i<L.length;i++)s+=L[i].v;return s;}
function flagsHtml(p){return (p.fl&&p.fl.length)?esc(p.fl.join('; ')):'';}

/* ---------- generic sortable table ---------- */
function mkTable(cols,rows){
  var h='<div class="scroll"><table><thead><tr>';
  cols.forEach(function(c,i){h+='<th data-i="'+i+'" data-num="'+(c.num?1:0)+'">'+esc(c.h)+'</th>';});
  h+='</tr></thead><tbody>';
  rows.forEach(function(r){
    h+='<tr'+(r.me?' class="me"':'')+'>';
    cols.forEach(function(c){
      var v=c.v(r);
      h+='<td data-v="'+esc(v==null?'':v)+'"'+(c.cls?' class="'+c.cls(r)+'"':'')+'>'+(c.r?c.r(r):esc(v==null?'-':(c.fmt?c.fmt(v):v)))+'</td>';
    });
    h+='</tr>';
  });
  return h+'</tbody></table></div>';
}
function wireSort(c){
  $$('th',c).forEach(function(th){th.addEventListener('click',function(){
    var i=+th.getAttribute('data-i');
    var asc=th.classList.contains('asc')?false:(th.classList.contains('desc')?true:th.getAttribute('data-num')!=='1');
    var tb=$('tbody',c);var rows=$$('tr',tb);
    rows.sort(function(a,b){
      var x=a.children[i].getAttribute('data-v'),y=b.children[i].getAttribute('data-v');
      var nx=parseFloat(x),ny=parseFloat(y);
      var r=(!isNaN(nx)&&!isNaN(ny))?nx-ny:String(x).localeCompare(String(y));
      return asc?r:-r;});
    rows.forEach(function(r){tb.appendChild(r);});
    $$('th',c).forEach(function(t){t.classList.remove('asc');t.classList.remove('desc');});
    th.classList.add(asc?'asc':'desc');
  });});
}
function chips(id,opts,cur,cb){
  var h='';opts.forEach(function(o){h+='<button class="chip-btn'+(o===cur?' on':'')+'" data-v="'+o+'">'+o+'</button>';});
  var c=$(id);c.innerHTML=h;
  $$('button',c).forEach(function(b){b.addEventListener('click',function(){cb(b.getAttribute('data-v'));});});
}

/* ---------- columns ---------- */
var worst={};
function worstBuild(){['F','D','G'].forEach(function(g){
  var a=D.mine.filter(function(p){return p.grp===g&&p.slot!=='IR';});
  worst[g]=a.length?Math.min.apply(null,a.map(function(p){return p.out;})):0;});}
worstBuild();
function up(p){return p.out-worst[p.grp];}
var cName={h:'Player',v:function(p){return p.n;},r:plink};
var cPPG={h:'PPG',v:function(p){return p.ppg;},num:1,fmt:f};
var cProj={h:'Proj',v:function(p){return p.proj;},num:1,fmt:f};
var cOut={h:'Proj/gm',v:function(p){return p.out;},num:1,r:function(p){return f(p.out)+pcTag(p);}};
var cGP={h:'GP',v:function(p){return p.gp;},num:1};
var cG7={h:'Games left',v:function(p){return p.gl!=null?p.gl:p.g7;},num:1};
var cTOI={h:'TOI',v:function(p){return p.toi;},num:1,fmt:function(x){return f(x,1);}};var cPP={h:'PP min',v:function(p){return p.pp;},num:1,fmt:function(x){return f(x,1);}};var cXG={h:'G vs xG',v:function(p){return p.gx;},num:1,r:function(p){return p.gx==null?'-':'<span class="'+(p.gx>=2?'warn':(p.gx<=-2?'good':''))+'">'+sgn(p.gx,1)+'</span>';}};var cRole={h:'Role',v:function(p){return p.rl||'';},r:function(p){return p.rl?('<span class="'+(p.cls==='core'?'good':(p.cls==='watch'?'warn':(p.cls==='streamer'?'muted':'')))+'">'+esc(p.rl)+'</span>'+(p.cls?' <span class="muted">'+esc(p.cls)+'</span>':'')):'-';}};var cFlags={h:'Flags',v:function(p){return (p.fl||[]).join('; ');},r:flagsHtml};
var rosterCols=[cName,{h:'Slot',v:function(p){return p.slot;}},cGP,cPPG,{h:'Luck-adj',v:function(p){return p.exp;},num:1,fmt:f},cProj,cOut,cG7,cRole,cTOI,cPP,cXG,cFlags];
var faCols=[cName,cOut,{h:'vs your worst',v:function(p){return up(p);},num:1,r:function(p){var u=up(p);return '<span class="'+(u>=0.2?'good':(u<0?'bad':''))+'">'+sgn(u)+'</span>';}},
  cPPG,cProj,cGP,cG7,cRole,cTOI,cPP,cXG,{h:'Started',v:function(p){return p.pst;},num:1,r:function(p){return p.pst==null?'-':f(p.pst,0)+'%';}},{h:'Owned',v:function(p){return p.own;},num:1,r:function(p){return p.own==null?'-':f(p.own,0)+'%';}},{h:'Adds',v:function(p){return p.own_chg;},num:1,r:function(p){return pcTrend(p)||'<span class="muted">-</span>';}},
  {h:'Status',v:function(p){return p.st||'';}},cFlags];

/* ---------- overview ---------- */
function overview(){
  var h='',m=D.matchup;
  if(m){var pw=Math.round(m.p_win*100);
    h+='<div class="card"><h2>This week matchup</h2><div class="vs"><div class="team"><div class="n">'+esc(D.me)+'</div><div class="s">'+f(m.me_now,1)+'</div><div class="r">projected final '+Math.round(m.proj_me)+'</div></div>'
    +'<div class="team right"><div class="n">'+esc(m.opp_name)+'</div><div class="s">'+f(m.opp_now,1)+'</div><div class="r">'+esc(m.opp_rec)+' &middot; projected final '+Math.round(m.proj_opp)+'</div></div></div>'
    +'<div class="bar"><i class="a" style="width:'+pw+'%"></i><i class="b" style="width:'+(100-pw)+'%"></i></div>'
    +'<div><span class="big">'+pw+'%</span> <span class="muted">chance you win this week ('+m.days_left+' scoring days left, best lineup each day)</span></div></div>';}
  h+='<div class="card"><h2>Goalie decisions</h2>';
  if(!D.goalies.length)h+='<div class="muted">No goalies on your roster.</div>';
  D.goalies.forEach(function(g){
    var p=g.p;
    h+='<div class="g"><div class="gh"><b>'+plink(p)+'</b><span class="muted">'+f(p.out)+' projected pts per start'+(p.gaa!=null?' &middot; '+f(p.gaa,2)+' GAA':'')+(p.svp?' &middot; '+svTxt(p.svp)+' save %':'')+'</span></div>';
    if(!g.rows.length)h+='<div class="muted">No games in the next few days.</div>';
    else{h+='<div class="chips">';
      g.rows.forEach(function(r){var C=D.clock,i=C?C.labels.indexOf(r.day):-1;r=i>=0?gCallRow(gDay(i),p,r):r;
        h+='<div class="chip"><div class="d">'+esc(r.day)+' &middot; '+esc(r.time)+'</div><div class="o">'+(r.home?'vs':'@')+' '+esc(r.opp)+'</div>'
        +'<div class="m">Win chance '+Math.round(r.p*100)+'% &middot; exp. '+sgn(r.e,1)+' pts</div>'
        +'<div style="margin-top:6px"><span class="pill '+r.cls+'">'+esc(sentCase(r.verdict))+'</span></div></div>';});
      h+='</div>';}
    h+='</div>';});
  h+='<div class="muted" style="margin-top:8px">BENCH = expected points below zero. START (RISKY) = slightly positive but a big swing either way. NHL single games are close to coin flips, so treat win chances as leans. Confirmed starters come from DailyFaceoff.com for today only.</div></div>';
  h+='<div class="card"><h2>Suggested moves</h2>';
  if(D.moves.length){
    h+=mkTable([{h:'Add',v:function(m){return m.add.n;},r:function(m){return plink(m.add);}},
      {h:'Proj/gm',v:function(m){return m.add.out;},num:1,fmt:f},{h:'Games (7d)',v:function(m){return m.add.g7;},num:1},
      {h:'Drop',v:function(m){return m.drop.n;},r:function(m){return plink(m.drop);}},
      {h:'Proj/gm',v:function(m){return m.drop.out;},num:1,fmt:f},
      {h:'Gain/game',v:function(m){return m.gain;},num:1,r:function(m){return '<span class="good">'+sgn(m.gain)+'</span>';}},
      {h:'Gain (7d)',v:function(m){return m.wk;},num:1,r:function(m){return '<span class="good">'+sgn(m.wk,1)+'</span>';}}],D.moves);
    h+='<div class="muted">Players with very few games and no ESPN projection can look better than they are. Check small samples before acting.</div>';
  }else h+='<div class="muted">The role-aware plan is on the Streams tab. It accounts for lines, power plays, schedules and opponents.</div>';
  h+='</div><div class="card"><h2>Lineup alerts (today)</h2>';
  if(D.alerts.length)h+='<ul>'+D.alerts.map(function(a){return '<li class="'+a.k+'">'+esc(a.t)+'</li>';}).join('')+'</ul>';
  else h+='<div class="good">No lineup problems found.</div>';
  h+='</div>';
  $('#t-overview').innerHTML=h;
  $$('#t-overview table').forEach(function(t){wireSort(t.parentNode);});
}

/* ---------- roster ----------
   Two views, one segmented control:
   - Lineup (default): your lineup on one day of the matchup. A week strip on top (each day shows how full your lineup is),
     a short summary of that day, any lineup fix (a bench player has a game and a starter does not), then every player by
     lineup spot with his game that day: puck drop, live score, or final, and his projection or points (tap to see how they
     were made). Past days use ESPN's real lineup for that day (D.sb.dp); today uses live scores when they are in.
   - All stats: the full sortable table, as before.
   The week strip and the segmented control are built once and never rebuilt, so their selection pills slide (transform only). */
var R={pos:'All',q:'',view:'day',day:null};
try{R.view=localStorage.getItem('fh_rv')==='table'?'table':'day';}catch(e){}
var RD_SLOTS=[['F','Forwards'],['D','Defense'],['UTIL','Utility'],['G','Goalies'],['BN','Bench'],['IR','Injured reserve']];
function rdLineup(){var L=(D.rules&&D.rules.lineup)||{};return {F:L.F!=null?L.F:9,D:L.D!=null?L.D:5,UTIL:L.UTIL!=null?L.UTIL:1,G:L.G!=null?L.G:2};}
/* ESPN keeps a lineup for every day. S.fl[day] = your lineup that day (read from ESPN for today and later days);
   without it the current slots are used and the page says so. */
function rdKnown(i,S){return !!(S&&S.fl&&S.fl[String(i)])||i===rdT(S);}
/* a player's spot on day i: that day's ESPN lineup when it was read ('NA' = not on your roster that day, e.g. added or
   dropped after today's lock); otherwise his current spot. nx = joins your roster tomorrow (nextroster.py). */
/* Leagues with separate C / LW / RW spots (2026-12-11): those spots count as F everywhere, but a lineup tip may only put a
   forward into a spot he is eligible for. rdPos = the C / LW / RW spot he is in on day i (null = a plain F spot, or a league
   without them); rdFitsPos = can b take that spot (players with no eligibility list are allowed, as before). */
function rdPosN(){var P=(D.rules&&D.rules.pos)||{};return {C:+P.C||0,LW:+P.LW||0,RW:+P.RW||0};}
function rdHasPos(){var P=rdPosN();return P.C+P.LW+P.RW>0;}
function rdPos(p,i,S){var d=S&&S.fp&&S.fp[String(i)];if(d)return d[String(p.id)]||null;if(S&&S.fl&&S.fl[String(i)]&&i!==rdT(S))return null;return p.ps||null;}
function rdFitsPos(b,a,i,S){if(!rdHasPos()||!a||rdSl(a,i,S)!=='F')return true;var ps=rdPos(a,i,S);return !ps||!b.el||b.el.indexOf(ps)>=0;}
/* an open forward spot b can fill on day i (taking spots already filled this pass into account): 'C' | 'LW' | 'RW' | 'F' | null */
function rdOpenF(b,i,S,mine,took){
  var L=rdLineup(),P=rdPosN(),n={C:0,LW:0,RW:0,F:0};
  mine.forEach(function(p){if(rdSl(p,i,S)==='F')n[rdPos(p,i,S)||'F']++;});
  var plain=L.F-P.C-P.LW-P.RW,ks=['C','LW','RW'];
  for(var j=0;j<ks.length;j++){var k=ks[j];if((!b.el||b.el.indexOf(k)>=0)&&n[k]+(took['F:'+k]||0)<P[k])return k;}
  return n.F+(took['F:F']||0)<plain?'F':null;
}
function rdSl(p,i,S){var d=S&&S.fl&&S.fl[String(i)];if(d)return d[String(p.id)]||'NA';return p.nx&&i<=rdT(S)?'NA':p.slot;}
/* your player's spot today, from the same lineup Roster shows (the player card, search and audit say Bench from it) */
function rdSlNow(p){var S=D.sb,k=S&&S.dates?rdNow(S):0;if(!p||p.slot==='FA'||!S||!S.dates||!S.fl||!S.fl[String(k)])return p&&p.slot;var sl=rdSl(p,k,S);return sl==='NA'?p.slot:sl;}
/* your players for the day views: the current roster plus anyone only on a later day's ESPN lineup (sb.xp, slot 'NA',
   so they show only on days whose ESPN lineup has them). 2026-12-01: adds made after Monday's lock were missing from Tuesday. */
function rdMine(){
  var m=D.mine||[],S=D.sb,me=null;(D.teams||[]).forEach(function(t){if(t.me)me=t;});
  var x=S&&S.xp&&me&&S.xp[String(me.id)];if(!x||!x.length)return m;
  var h={};m.forEach(function(p){h[p.id]=1;});return m.concat(x.filter(function(p){return !h[p.id];}));
}
function rdAct(i,S){return function(p){return ['F','D','UTIL','G'].indexOf(rdSl(p,i,S))>=0;};}
/* the day to call "Today": the real date in New York once ESPN's day lags behind it after midnight */
function rdNow(S){var k=S&&S.dates?S.dates.indexOf(muEtd(Date.now())):-1;return k>=0?k:rdT(S);}
function rdT(S){return S?Math.min(S.today,S.dates.length-1):0;}
function rdGame(p,i,S){
  if(!S)return null;
  if(S.ws&&S.ws[p.tm])return S.ws[p.tm][i]||null;
  return (i===rdT(S)&&S.tn&&S.tn[p.tm])||null;
}
/* the live game (today's ESPN scoreboard) for a team, if it is the same game */
function rdLv(p,g){
  if(typeof LIVE==='undefined'||!LIVE||!LIVE.ev||!g)return null;
  var ab=lvAb(p.tm);
  for(var k=0;k<LIVE.ev.length;k++){var e=LIVE.ev[k];if((e.h.ab===ab||e.a.ab===ab)&&Math.abs(e.start-g[0])<6*3600e3)return e;}
  return null;
}
/* his team's game today has started and its box score is in, but he isn't in it (or is a goalie who faced no shots and
   logged no time): he didn't dress or didn't get in. 2026-12-15: Jarry and Markstrom sat while their teams played and the
   matchup sheet showed their team's final score as if they had played. Returns the game, or null. */
function lvDnp(p,g){
  var e=rdLv(p,g);if(!e||e.st==='pre'||!LIVE.bx[e.id])return null;
  var L=LIVE.pts[p.id];if(!L||L.g!==e.id)return e;
  if(L.gk&&L.c&&!L.c.sa&&!L.c.toi)return e;
  return null;
}
/* one player's day: game, state (none | up | live | final), whether he is not going to play, and points */
function rdState(p,i,S){
  var g=rdGame(p,i,S),t=rdT(S),o={g:g,st:'none',np:false,pts:null};
  if(!g)return o;
  o.np=BAD.indexOf(p.inj)>=0||(i===t&&p.grp==='G'&&!!p.ns);
  var now=Date.now();
  if(i>t){o.st='up';return o;}
  if(i<t){o.st='final';return o;}
  var e=rdLv(p,g);
  if(e&&e.st==='in')o.st='live';
  else if(e&&e.st==='post')o.st='final';
  else if(e&&e.st==='pre')o.st=now<g[0]+15*60e3?'up':'live';
  else o.st=now<g[0]?'up':(now<g[0]+3*3600e3?'live':'final');
  o.e=e;
  if(o.st!=='up'&&typeof lvDnp==='function'&&lvDnp(p,g)){o.dnp=true;o.np=true;o.pts=null;return o;}
  if(o.st!=='up'){
    var L=(typeof lvGet==='function'&&lvGet(p.id))||null,sp=S.pt?S.pt[p.id]:null;
    o.pts=L?Math.round(L.p*10)/10:(sp!=null?sp:null);
    if(L&&L.s&&o.st==='live')o.line=L.s;
  }
  return o;
}
function rdPlays(p,i,S){var s=rdState(p,i,S);return !!s.g&&!s.np;}
function rdGameTxt(p,s,i,S,lg){
  var g=s.g,t=rdT(S);
  if(!g){
    if(i<t)return 'No game';
    var n=null;if(S&&S.ws&&S.ws[p.tm])for(var k=i+1;k<S.dates.length;k++)if(S.ws[p.tm][k]){n=k;break;}
    var rt0=i>=t&&retOutOn(p,S.dates[i])?retTxt(p):'';
    if(rt0)return rdRet(p,rt0);
    return n!=null?'No game &middot; next '+esc(dayShort(S.labels[n]).split(' ')[0]):'No games left';
  }
  var opp=lg?(g[2]?'vs ':'@ ')+rdOppLg(g[1])+esc(g[1]):(g[2]?'vs ':'@')+esc(g[1]);
  /* injured and still expected out that day: say when he is due back instead of the puck drop (the red pill already says OUT) */
  var rt=i>=t&&retOutOn(p,S.dates[i])?retTxt(p):'';
  if(rt&&(BAD.indexOf(p.inj)>=0||s.st==='up'))return opp+' &middot; '+rdRet(p,rt);
  if(i>=t&&BAD.indexOf(p.inj)>=0)return opp+' &middot; <b class="rd-no">'+esc(injLabel(p.inj))+'</b>';
  if(i===t&&p.grp==='G'&&p.ns&&s.st==='up')return opp+' &middot; <b class="rd-no">Not starting</b>';
  if(s.dnp)return opp+' &middot; '+(s.st==='live'?'Not playing':'Didn&rsquo;t play');
  var e=s.e;
  if(s.st==='live'){
    var sc='';if(e){var ab=lvAb(p.tm),me=e.h.ab===ab?e.h:e.a,ot=me===e.h?e.a:e.h;sc=' &middot; '+me.sc+'&ndash;'+ot.sc+(e.det?' &middot; '+esc(e.det):'');}
    return '<span class="sb-live"></span> '+opp+sc;
  }
  if(s.st==='final'){
    if(e&&e.st==='post'){var ab2=lvAb(p.tm),m2=e.h.ab===ab2?e.h:e.a,o2=m2===e.h?e.a:e.h;return opp+' &middot; '+(m2.sc>o2.sc?'W':'L')+' '+m2.sc+'&ndash;'+o2.sc;}
    return opp+' &middot; Final';
  }
  /* the Roster day strip already names the day, so its rows show only the time ("Sat 7:00 ..." was cut off, 2026-12-13) */
  return opp+' &middot; '+(i===t||lg?etTime(g[0]):esc(dayShort(S.labels[i]).split(' ')[0])+' '+etTime(g[0]));
}
/* the opponent's logo in a Roster row's game line, sized to the text */
function rdOppLg(tm){var h=muLogo(tm);return h?'<span class="rd-ol">'+h+'</span>':'';}
function lastName(n){var w=String(n||'').trim().split(/\s+/);return w.length>1?w.slice(1).join(' '):n;}
/* recent form vs season (same test as the old roster list): only today and later, only with 6+ games */
function rdForm(p){
  if(p.rec==null||p.ppg==null||p.gp<6)return '';
  var d=p.rec-p.ppg;return d>=0.4?'<i class="rd-fm hot">Hot</i>':(d<=-0.4?'<i class="rd-fm cold">Cold</i>':'');
}
/* "Back Dec 5": red for OUT / IR / suspended, orange for day-to-day (he may still play) */
function rdRet(p,rt){return '<b class="'+(BAD.indexOf(p.inj)>=0?'rd-no':'rd-ret')+'">'+esc(rt)+'</b>';}
function rdInj(p){return (p.inj&&p.inj!=='ACTIVE')?injChip(p,'rd-inj'):'';}
function rdRow(p,s,i,S,pts,bench){
  var off=!s.g||s.np||bench;
  /* one number column; its label (Proj / Pts) is said once in the section header, not under every number (2026-12-13) */
  var right;
  if(pts!=null)right=muNum(p.id,pts,i===rdT(S)?'t':'d'+i,pts<0?'mu-neg':'');
  else if(s.g&&!s.np&&s.st==='up'&&p.out!=null)right='<b class="rd-pj">'+f(p.out,1)+'</b>';
  else right='<b class="rd-dash">&ndash;</b>';
  return '<div class="row rd-r'+(off?' off':'')+'" data-rid="'+p.id+'">'+avHtml(p.id,p.tm)
    +'<div class="row-m"><div class="row-t rd-n"><a class="pl" data-noav="1" data-id="'+p.id+'">'+esc(p.n)+'</a><i class="rd-ps">'+esc(p.pos)+'</i>'+(i<rdT(S)&&p.slot!=='IR'?'':rdInj(p)+rdForm(p))+'</div>'
    +'<div class="row-s rd-s">'+rdGameTxt(p,s,i,S,1)+'</div></div>'
    +'<div class="rd-pt">'+right+'</div></div>';
}
function rdEmpty(lab){return '<div class="row rd-r rd-e"><span class="rd-ei">+</span><div class="row-m"><div class="row-t">Empty</div><div class="row-s">Open '+lab+' spot</div></div></div>';}
/* lineup fixes for a day that has not started: a healthy bench player has a game and someone in a spot he can fill does not */
function rdFixes(i,S){
  var t=rdT(S),mine=rdMine(),L=rdLineup(),out=[],used={},took={};
  if(i<t||!rdKnown(i,S))return out;
  var fits={F:['F','UTIL'],D:['D','UTIL'],G:['G']};
  var bench=mine.filter(function(p){var s=rdState(p,i,S);return p.grp!=='G'&&rdSl(p,i,S)==='BN'&&s.g&&!s.np&&s.st==='up';}).sort(function(a,b){return (b.out||0)-(a.out||0);});
  bench.forEach(function(b){
    /* an open spot first; else bench the LOWEST-projected starter who isn't playing that day, across every spot he
       fits (user, 2026-12-06 10:13 PM: it was benching Robertson and his best players, because it took the first
       idle starter in roster order) */
    var ok=fits[b.grp]||[],cand=null;
    ok.forEach(function(sl){
      if(cand&&cand.empty)return;
      var have=mine.filter(function(p){return rdSl(p,i,S)===sl;});
      /* an open spot counts once: two bench players can't both be put in the one empty UTIL (2026-12-07) */
      if(sl==='F'&&rdHasPos()){var op=rdOpenF(b,i,S,mine,took);if(op){took['F:'+op]=(took['F:'+op]||0)+1;cand={empty:sl};return;}}
      else if(have.length+(took[sl]||0)<(L[sl]||0)){cand={empty:sl};return;}
      have.forEach(function(a){var s=rdState(a,i,S);
        if(!used[a.id]&&rdFitsPos(b,a,i,S)&&(!s.g||s.np)&&(s.st==='up'||!s.g)&&(!cand||(a.out||0)<(cand.a.out||0)))cand={a:a,s:s};});
    });
    if(!cand)return;
    if(cand.a)used[cand.a.id]=1;
    if(cand.empty&&cand.empty!=='F'||cand.empty&&!rdHasPos())took[cand.empty]=(took[cand.empty]||0)+1;
    out.push({b:b,a:cand.a,why:cand.a?(cand.s.np?(BAD.indexOf(cand.a.inj)>=0?injLabel(cand.a.inj).toLowerCase():'not starting'):'no game'):'',empty:cand.empty});
  });
  return out;
}
/* Lineup changes for a day (2026-11-27): the game-based fixes above, plus "both play, start the better one" on days with
   more of your skaters playing than spots. One list, used by Today's To do checklist and the Roster day view, so the two
   always agree. Each change: b = start him, a = bench him (or empty = the open spot), why = 'no game' | 'not starting' |
   an injury word | 'lower', gain = projected points the change adds that day. */
function tdVal(p,si,S,W){
  var C=D.clock,fi=C&&S?C.dates.indexOf(S.dates[si]):-1,w=W&&W[p.id];
  return (w&&w.v&&fi>=0&&w.v[fi]!=null)?w.v[fi]:(p.out||0);
}
/* Goalies (user, 2026-11-27: "I only have 2 starter goalie spots and it's suggesting I start all 3. It should tell me to
   start whichever 2 goalies have the best chance of winning. If only 1 has a good chance of winning or none, that's
   fine too"). Pick at most as many goalies as you have G spots, best first by projected points (start chance x win
   chance), and only goalies whose team is at least TD_GW to win (betting line, else the standings guess). Then: start a
   picked goalie who is on the bench, in an open G spot or in place of a G-spot goalie who wasn't picked. */
var TD_GW=0.5;
/* "Both play, start the better one" needs a real gap (user, 2026-12-08 11:11 PM: "I have set my lineup probably 6 times this
   week. And somehow this just popped up" -- Start Kulich 1.6 / Bench Nazar 1.5, +0.1). Projections for later days move a
   few tenths every build, so a 0.1 bar flipped near-ties back and forth and undid lineups the user had just set. A swap
   between two players who both play needs TD_SWAP points; no-game, not-starting, injured and open-spot fixes always show. */
var TD_SWAP=0.5;
/* the swap bar in this league's points: the build's scoring scale (league.py; 1 for the home league) */
function tdSwap(){var k=D.rules&&D.rules.scale&&+D.rules.scale.sk;return TD_SWAP*(k>0?k:1);}
/* ONE win chance per game, on every screen (user, 2026-12-10, game page "TBL favored, 60% to win" next to Today's
   "Vasilevskiy vs BOS · 55% to win": "I don't like how these percentages are different"). The build publishes the betting
   line its goalie values used (D.wl, "ET date|HOME|AWAY" -> home team's chance, no vig). Goalie rows, To do reasons and the
   game page all read it here; a game with no line falls back to the build's standings guess for your goalie, and only a game
   neither covers shows ESPN's live line. Never read a second line on one screen. */
var WL_C=null;
function gmLine(home,away,ms){
  var L=D.wl;if(!L||!ms)return null;
  if(!WL_C||WL_C.src!==L){WL_C={src:L,m:{}};Object.keys(L).forEach(function(k){var x=k.split('|');if(x.length===3)WL_C.m[x[0]+'|'+lvAb(x[1])+'|'+lvAb(x[2])]=+L[k];});}
  var v=WL_C.m[nyIso(ms)+'|'+lvAb(home)+'|'+lvAb(away)];return v==null||isNaN(v)?null:v;
}
function tdWin(p,si,S,W){
  var g=rdGame(p,si,S);
  if(g&&g[0]){var ln=gmLine(g[2]?p.tm:g[1],g[2]?g[1]:p.tm,g[0]);if(ln!=null)return g[2]?ln:1-ln;}
  var C=D.clock,fi=C&&S?C.dates.indexOf(S.dates[si]):-1,w=W&&W[p.id];
  return (w&&w.w&&fi>=0&&w.w[fi]!=null)?w.w[fi]:null;
}
/* the home team's win chance for a game page: the same number the goalie rows show ({p, src: 'line'|'guess'}) */
function gmWinOf(e){
  var ln=gmLine(e.h.ab,e.a.ab,e.start);if(ln!=null)return {p:ln,src:'line'};
  var S=D.sb,si=S&&S.dates?S.dates.indexOf(nyIso(e.start)):-1;if(si<0)return null;
  var W={};((D.streams&&D.streams.whatif&&D.streams.whatif.mine)||[]).forEach(function(p){W[p.id]=p;});
  var r=null;rdMine().some(function(p){
    if(p.grp!=='G')return false;var t=lvAb(p.tm);if(t!==e.h.ab&&t!==e.a.ab)return false;
    var w=tdWin(p,si,S,W);if(w==null)return false;r={p:t===e.h.ab?w:1-w,src:'guess'};return true;});
  return r;
}
function tdGoalies(si,S,W,val){
  var nG=rdLineup().G,mine=rdMine();
  var gs=mine.filter(function(p){var sl=rdSl(p,si,S);return p.grp==='G'&&(sl==='G'||sl==='BN');});
  var up=function(p){var s=rdState(p,si,S);return !!s.g&&!s.np&&s.st==='up'&&BAD.indexOf(p.inj)<0;};
  var win=function(p){return tdWin(p,si,S,W);};
  var pick=gs.filter(function(p){var w=win(p);return up(p)&&val(p)>=0.1&&(w==null||w>=TD_GW);})
    .sort(function(a,b){return val(b)-val(a);}).slice(0,nG);
  var picked={};pick.forEach(function(p){picked[p.id]=1;});
  var inG=gs.filter(function(p){return rdSl(p,si,S)==='G';});
  var open=Math.max(0,nG-inG.length);
  /* G-spot goalies who weren't picked, the ones with no game first, then lowest value */
  var outs=inG.filter(function(p){return !picked[p.id];}).sort(function(a,b){return (up(a)?1:0)-(up(b)?1:0)||val(a)-val(b);});
  var res=[];
  pick.filter(function(p){return rdSl(p,si,S)==='BN';}).forEach(function(b){
    var x={b:b,g:1,wb:win(b)};
    if(open>0){open--;x.empty='G';x.gain=val(b);}
    else if(outs.length){
      var a=outs.shift(),s=rdState(a,si,S);x.a=a;x.wa=win(a);
      x.why=!s.g?'no game':(s.np?(BAD.indexOf(a.inj)>=0?injLabel(a.inj).toLowerCase():'not starting'):'lower');
      x.gain=val(b)-(up(a)?val(a):0);x.vb=val(b);x.va=val(a);
    }else return;
    if(x.why==='lower'&&x.gain<tdSwap())return;
    res.push(x);
  });
  return res;
}
/* ONE goalie start/bench call per day (user, 2026-11-28: "there shouldn't be any discrepancies like this"). goalies.py
   ranks by start chance with no win check; the To do list (tdGoalies) adds the 50%-to-win bar. Every screen that shows a
   goalie Start/Bench for a day the To do list covers reads it from here: Start = in a G spot after that day's changes. */
function gDay(fi){
  var C=D.clock,S=D.sb;if(!C||!S||!S.dates)return null;
  var si=S.dates.indexOf(C.dates[fi]);if(si<0||si<rdT(S)||!rdKnown(si,S))return null;
  var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null,dropT={};
  ((P&&P.moves)||[]).forEach(function(m){if(m.t===fi&&m.drop)dropT[m.drop.id]=1;});
  var fx=tdFixes(si,S).filter(function(x){return !dropT[x.b.id];});
  var W={};((D.streams&&D.streams.whatif&&D.streams.whatif.mine)||[]).forEach(function(p){W[p.id]=p;});
  var inG={};rdMine().forEach(function(p){if(p.grp==='G'&&rdSl(p,si,S)==='G')inG[p.id]=1;});
  fx.forEach(function(x){if(x.g){inG[x.b.id]=1;if(x.a)delete inG[x.a.id];}});
  return {inG:inG,win:function(p){return tdWin(p,si,S,W);}};
}
function gCallRow(gc,p,r){
  if(!gc||!/^(START|BENCH)$/.test(r.verdict||''))return r;
  var w=gc.win(p);
  if(gc.inG[p.id])return Object.assign({},r,{verdict:'START',cls:'start',st:1,conf:(w!=null?Math.round(w*100)+'% to win':r.conf)});
  return Object.assign({},r,{verdict:'BENCH',cls:'bench',conf:(w!=null&&w<TD_GW)?Math.round(w*100)+'% to win, not worth a start':'your other goalies are better bets tonight'});
}
function tdPct(w){return w==null?'':Math.round(w*100)+'% to win';}
/* Weekly-lineup leagues (D.rules.weekly; league.py): the lineup is set once and holds for the whole matchup week, so
   lineup changes compare each player's points for the WEEK (every game he has left), never one night. They show only
   before the week's first puck drop (D.rules.wlock), on the first day you can still change; after it nothing can move
   until next week. Same row shape as the daily fixes (why 'week'), so To do and Roster > Lineup stay one list. */
function wkly(){return !!(D.rules&&D.rules.weekly);}
function wkDay(ms){var t=nyIso(ms);if(t===etToday())return '';try{return new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',weekday:'short'}).format(new Date(ms))+' ';}catch(e){return '';}}
function wkLocked(){return wkly()&&!!D.rules.wlock&&Date.now()>=D.rules.wlock;}
function wkGames(p,S){var n=0,t=rdT(S);for(var d=t;d<(S.dates||[]).length;d++){var g=rdGame(p,d,S);if(g&&(!g[0]||g[0]>Date.now()))n++;}return n;}
function wkVal(p,S,W){
  var w=W&&W[p.id];if(w&&w.v){var s=0;w.v.forEach(function(x){s+=+x||0;});return s;}
  return (p.out||0)*wkGames(p,S);
}
function wkFixes(si,S){
  if(wkLocked()||si!==rdT(S)||!rdKnown(si,S))return [];
  var W={};((D.streams&&D.streams.whatif&&D.streams.whatif.mine)||[]).forEach(function(p){W[p.id]=p;});
  var L=rdLineup(),mine=rdMine(),fits={F:['F','UTIL'],D:['D','UTIL'],G:['G']},used={},took={},out=[];
  var val=function(p){return BAD.indexOf(p.inj)>=0?0:wkVal(p,S,W);};
  var bench=mine.filter(function(p){return rdSl(p,si,S)==='BN'&&BAD.indexOf(p.inj)<0&&val(p)>0;})
    .sort(function(a,b){return val(b)-val(a);});
  bench.forEach(function(b){
    var best=null;
    (fits[b.grp]||[]).forEach(function(sl){
      if(best&&best.empty)return;
      var have=mine.filter(function(p){return rdSl(p,si,S)===sl;});
      if(sl==='F'&&rdHasPos()){var of=rdOpenF(b,si,S,mine,took);if(of){best={empty:'F',ek:of};return;}}
      else if(have.length+(took[sl]||0)<(L[sl]||0)){best={empty:sl};return;}
      have.forEach(function(a){if(!used[a.id]&&rdFitsPos(b,a,si,S)&&(!best||val(a)<val(best.a)))best={a:a};});
    });
    if(!best)return;
    if(best.a&&val(b)-val(best.a)<TD_SWAP)return;
    if(best.a)used[best.a.id]=1;else{var tk=best.ek?'F:'+best.ek:best.empty;took[tk]=(took[tk]||0)+1;}
    used[b.id]=1;
    out.push({b:b,a:best.a,empty:best.empty,why:'week',g:b.grp==='G'?1:0,gain:val(b)-(best.a?val(best.a):0),
              vb:val(b),va:best.a?val(best.a):0,nb:wkGames(b,S),na:best.a?wkGames(best.a,S):0});
  });
  return out;
}
function tdFixes(si,S){
  if(!S||si<0)return [];
  if(wkly())return wkFixes(si,S);
  var W={};((D.streams&&D.streams.whatif&&D.streams.whatif.mine)||[]).forEach(function(p){W[p.id]=p;});
  var val=function(p){return tdVal(p,si,S,W);};
  var out=rdFixes(si,S).map(function(x){return {b:x.b,a:x.a,why:x.why,empty:x.empty,gain:val(x.b)};});
  if(si<rdT(S)||!rdKnown(si,S))return out;
  out=out.concat(tdGoalies(si,S,W,val));
  var used={};out.forEach(function(x){used[x.b.id]=1;if(x.a)used[x.a.id]=1;});
  var mine=rdMine().filter(function(p){return p.grp!=='G'&&!used[p.id];});
  var up=function(p){var s=rdState(p,si,S);return !!s.g&&!s.np&&s.st==='up';};
  var bench=mine.filter(function(p){return rdSl(p,si,S)==='BN'&&up(p);}).sort(function(a,b){return val(b)-val(a);});
  var fits={F:['F','UTIL'],D:['D','UTIL']};
  bench.forEach(function(b){
    var ok=fits[b.grp]||[],best=null;
    mine.forEach(function(a){if(used[a.id]||ok.indexOf(rdSl(a,si,S))<0||!up(a)||!rdFitsPos(b,a,si,S))return;if(!best||val(a)<val(best))best=a;});
    if(!best||val(b)-val(best)<tdSwap())return;
    used[b.id]=used[best.id]=1;
    out.push({b:b,a:best,why:'lower',gain:val(b)-val(best),vb:val(b),va:val(best)});
  });
  return out;
}
function tdKey(x,si,S){return 'lu'+x.b.id+'-'+(x.a?x.a.id:x.empty)+'@'+(S.dates[si]||si);}
/* one lineup change as a row, styled like a move row: who goes in (green arrow), who comes out (red arrow), why, points */
function tdRow(x,si,S,chk){
  var b=x.b,a=x.a,gb=rdGame(b,si,S),t=rdT(S),wb=lastName(b.n),wa=a?lastName(a.n):'',r;
  var when=gb?(gb[2]?'vs ':'@ ')+esc(gb[1])+(si===t?' at '+etTime(gb[0]):''):'';
  if(x.why==='week'){var gw=function(n){return n+(n===1?' game':' games');};
    r=esc(wb)+' has '+gw(x.nb)+' this week ('+f(x.vb,1)+' pts)'+(a?(BAD.indexOf(a.inj)>=0?'; '+esc(wa)+' is '+injLabel(a.inj).toLowerCase():', '+esc(wa)+' '+gw(x.na)+' ('+f(x.va,1)+')'):'')+'. Your lineup holds all week.';}
  else if(x.g&&x.why==='lower')r='Both play. '+esc(wb)+(x.wb!=null?'’s team is '+Math.round(x.wb*100)+'% to win'+(x.wa!=null?', '+esc(wa)+'’s '+Math.round(x.wa*100)+'%':'')+'.':' projects '+f(x.vb,1)+', '+esc(wa)+' '+f(x.va,1)+'.');
  else if(x.why==='lower')r='Both play. '+esc(wb)+' projects '+f(x.vb,1)+', '+esc(wa)+' '+f(x.va,1)+'.';
  else if(x.g&&!a)r=esc(wb)+' plays '+when+(x.wb!=null?', '+tdPct(x.wb):'')+'. Your G spot is open.';
  else if(!a)r=esc(wb)+' plays '+when+'. Your '+(x.empty==='UTIL'?'utility':x.empty)+' spot is empty.';
  else if(x.why==='no game')r=esc(wb)+' plays '+when+'. '+esc(wa)+' has no game.';
  else if(x.why==='not starting'){var al=(D.alerts||[]).filter(function(q){return q.t.indexOf(a.n)>=0;})[0],m=al&&/\(([^)]+)\)/.exec(al.t);
    r=esc(wa)+' isn’t starting'+(m?' ('+esc(m[1])+')':'')+'. '+esc(wb)+' plays '+when+'.';}
  else r=esc(wa)+' is '+esc(x.why)+'. '+esc(wb)+' plays '+when+'.';
  var k=chk?tdKey(x,si,S):'',on=chk&&TD.on(k);
  return '<div class="row mvr gpr td'+(chk?' chk':'')+(on?' done':'')+'"'+(chk?' data-tdk="'+k+'"':'')+'>'
    +(chk?tdBox(k,on):'')
    +'<span class="mvr-av">'+glAv(b,'add','up')+(a?glAv(a,'drop','dn'):'<span class="rav td-e"></span>')+'</span>'
    +'<div class="row-m"><div class="gpr-h"><div class="row-t">Start <a class="pl" data-noav="1" data-id="'+b.id+'">'+esc(wb)+'</a></div>'
    +(x.gain>=0.05?'<span class="gpr-p">'+gH(x.gain)+'</span>':'')+'</div>'
    +'<div class="gpr-d">'+(a?'Bench <a class="pl" data-noav="1" data-id="'+a.id+'">'+esc(wa)+'</a>':'In your open '+(x.empty==='UTIL'?'utility':x.empty)+' spot')+'</div>'
    +'<div class="gpr-w">'+r+'</div>'+ewLineup(x,si,S,k)+'</div></div>';
}
/* Today's checklist: tap the circle when it's done. Saved on this phone only; ESPN has the final word: if an update newer
   than the tap (90 s grace) still shows the item, the check clears so a change that didn't save in ESPN shows up again. */
var TD=(function(){
  var K='fh_todo';
  function all(){try{return JSON.parse(localStorage.getItem(K)||'{}')||{};}catch(e){return {};}}
  function on(k){var t=all()[k],b=(D.clock&&D.clock.built)||0;return !!t&&!(b>t+90000);}
  function set(k,v){var o=all(),now=Date.now();for(var q in o)if(now-o[q]>3*864e5)delete o[q];if(v)o[k]=now;else delete o[k];try{localStorage.setItem(K,JSON.stringify(o));}catch(e){}}
  function any(day){var o=all();return Object.keys(o).some(function(k){return k.slice(-day.length-1)==='@'+day&&on(k);});}   /* something on this day's list was done */
  return {on:on,set:set,any:any};
})();
function tdBox(k,on){
  return '<button type="button" class="tdc'+(on?' on':'')+'" data-chk="'+k+'" role="checkbox" aria-checked="'+(on?'true':'false')+'" aria-label="Done">'
    +'<svg viewBox="0 0 28 28"><circle class="o" cx="14" cy="14" r="11"/><circle class="f" cx="14" cy="14" r="12"/><path class="k" d="M9.2 14.3l3.3 3.2 6.4-6.8"/></svg></button>';
}
function tdToggle(btn){
  var k=btn.getAttribute('data-chk'),on=!btn.classList.contains('on');
  TD.set(k,on);
  $$('[data-chk="'+k+'"]').forEach(function(b){b.classList.toggle('on',on);b.setAttribute('aria-checked',on?'true':'false');var r=b.closest('.row');if(r)r.classList.toggle('done',on);});
  if(on)hap('tap');
  if(on)tdSync();
  tdBadge();
  clearTimeout(tdToggle._d);tdToggle._d=setTimeout(function(){tdAllDone(on);},on?420:0);
}
/* Finishing the To do (2026-12-16, Jack picked "Build all 7"): once every item on today's list is checked off, the rows
   fold away (the same motion as a move done in ESPN) and one calm "You're set for today" card takes their place. Tap it
   to see the checked rows again (to uncheck one); unchecking any brings the list back. */
function tdDoneCard(n,peek){
  return '<button type="button" class="row td-done" aria-expanded="'+(peek?'true':'false')+'"><span class="td-bd">'+KT_IC.ok+'</span><div class="row-m"><div class="row-t">You\u2019re set for today</div>'
    +'<div class="row-s">'+(n>1?'All '+n+' done':'Done')+' &middot; '+(peek?'tap to hide them':'tap to see '+(n>1?'them':'it'))+'</div></div></button>';
}
function tdAllDone(anim){
  var sec=document.querySelector('#s-today-main #tdSec[data-today]'),g=sec&&sec.querySelector('.grp');if(!g)return;
  var bs=g.querySelectorAll('.tdc'),n=bs.length,left=g.querySelectorAll('.tdc:not(.on)').length,card=g.querySelector('.td-done');
  if(!n||left){if(card)card.remove();sec.classList.remove('alldone','peek');return;}
  if(card)return;
  g.insertAdjacentHTML('afterbegin',tdDoneCard(n,false));card=g.querySelector('.td-done');
  var rows=[].slice.call(g.querySelectorAll('.row.chk,.ew-all'));
  if(!anim||RM){sec.classList.add('alldone');return;}
  card.classList.add('td-in');                       /* the card rises in on top while the rows fold away under it */
  rows.forEach(function(r){r.style.height=r.offsetHeight+'px';r.style.overflow='hidden';r.offsetHeight;r.classList.add('ew-wipe');});
  hap('ok');
  setTimeout(function(){
    sec.classList.add('alldone');
    rows.forEach(function(r){r.classList.remove('ew-wipe');r.style.height='';r.style.overflow='';});
  },420);
}
document.addEventListener('click',function(e){
  var c=e.target&&e.target.closest&&e.target.closest('.td-done');if(!c)return;
  var sec=c.closest('#tdSec'),pk=!sec.classList.contains('peek');sec.classList.toggle('peek',pk);
  var n=sec.querySelectorAll('.tdc').length,t=document.createElement('div');t.innerHTML=tdDoneCard(n,pk);c.replaceWith(t.firstChild);
  if(pk)swIn([].slice.call(sec.querySelectorAll('.row.chk')));
});
/* The Home Screen icon shows how many To do items are left today, like a mail count (2026-12-16). Same list as Today's
   To do (claims, moves, lineup changes), minus the ones checked off; cleared when today has nothing left or the to-do
   is for a later day. iPhone only shows it with alerts allowed; elsewhere the calls quietly do nothing.
   The morning push sets it too (badge in build.notify_texts, set in pwa.py's service worker). */
function appBadge(n){
  try{
    var p=n>0?(navigator.setAppBadge&&navigator.setAppBadge(n)):(navigator.clearAppBadge&&navigator.clearAppBadge());
    if(p&&p.catch)p.catch(function(){});
  }catch(e){}
}
function tdBadge(){
  var s=document.getElementById('s-today-main'),t=s&&s.querySelector('#tdSec[data-today]');
  appBadge(t?t.querySelectorAll('.tdc:not(.on)').length:0);
}
/* Checking an item off means a change was just made in ESPN: read ESPN again so the row goes away for real (user,
   2026-12-09: two moves made a second apart, the update that followed showed only the first). Quietly, at most one
   ask per 20 s; the server queues it behind a build that is already running. The new data slides in as usual. */
var TDS={t:0,h:0};
function tdSync(){
  clearTimeout(TDS.h);
  TDS.h=setTimeout(function(){
    if(Date.now()-TDS.t<20000)return;TDS.t=Date.now();
    try{fetch('api/refresh',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason:'checked-off',force:true})})
      .then(function(r){return r.ok?r.json():null;}).then(function(j){if(!j||j.state==='fresh'||j.state==='recent')return;var n=0;
        (function poll(){if(++n>40)return;setTimeout(function(){fetch('api/status',{cache:'no-store'}).then(function(r){return r.json();})
          .then(function(st){if(st&&st.building)poll();else if(window.FHUpdateNow)window.FHUpdateNow();}).catch(function(){});},4000);})();
      }).catch(function(){});}catch(e){}
  },4000);
}
/* ---------- Do it in ESPN (2026-11-30; user: "could we get this app to actually make the changes it is suggesting on
   espn?" ... "yep. build this all"). A lineup change, a move due today or a waiver claim gets a "Do it in ESPN" button.
   Tap -> an action sheet says exactly what will change (and that a drop can't be undone) -> Confirm -> the server makes
   the change in ESPN (espn_write.py), reads it back from ESPN, and only then says Done. The To do item is checked off and
   a fresh build starts, so the row goes away once ESPN shows the change. Owner only: the server asks for sign-in. */
var EW={q:{},done:{},me:null,busy:false,t:0};
function ewKey(r){return r.kind+'-'+(r.start||r.add||r.back)+'-'+(r.bench||r.spot||r.drop||r.ir||r.swap||'')+'@'+(r.sp||'');}
function ewDone(k){var t=EW.done[k],b=(D.clock&&D.clock.built)||0;return !!t&&!(b>t+90000);}
function ewBtn(o){
  if(!ewOn())return '';
  var k=ewKey(o.req);EW.q[k]=o;
  if(EW.cur&&!ewDone(k))EW.cur.push(k);
  if(ewDone(k))return '<div class="ew-row"><span class="ew-ok">'+SF.check+'Done in ESPN</span></div>';
  return '<div class="ew-row"><button type="button" class="ewb" data-espn="'+k+'">'+esc(o.btn||'Do it in ESPN')+'</button></div>';
}
/* Connect ESPN (2026-12-10): a friend's app makes changes with the friend's own ESPN sign-in. Whether it is linked is
   kept on the phone (fh_espn) so the buttons draw at once; espnSync checks with the server and redraws once if it changed. */
/* "Do it in ESPN" buttons: ESPN teams only (the app never changes a Yahoo team), and a friend's team only with their
   own ESPN sign-in (Connect ESPN) */
function ewOn(){return pfIsEspn()&&!(D.friend&&!ewLinked());}
function ewLinked(){try{return localStorage.getItem('fh_espn')==='1';}catch(e){return false;}}
function espnSync(){
  if(!D.friend)return;
  fetch('/api/me',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    var on=!!(j&&j.user&&j.user.espn&&j.user.espn.linked);if(!j||on===ewLinked())return;
    try{localStorage.setItem('fh_espn',on?'1':'0');}catch(e){}
    try{if(!sessionStorage.getItem('fh_espn_rl')){sessionStorage.setItem('fh_espn_rl','1');location.reload();}}catch(e){}
  }).catch(function(){});
}
/* lineup change x for day si of the matchup: only while both players can still move that day */
function ewLineup(x,si,S,tdk){
  if(!S||S.sp0==null||si<rdT(S)||S.done)return '';
  var sb=rdState(x.b,si,S);if(!sb.g||sb.st!=='up')return '';
  if(x.a){var sa=rdState(x.a,si,S);if(sa.g&&sa.st!=='up')return '';}
  var t=rdT(S),wb=lastName(x.b.n),wa=x.a?lastName(x.a.n):'',spot=x.empty==='UTIL'?'utility':x.empty;
  return ewBtn({req:{kind:'lineup',sp:S.sp0+si,upto:S.sp0+S.dates.length-1,start:x.b.id,bench:x.a?x.a.id:null,spot:x.a?null:x.empty,
      names:{start:x.b.n,bench:x.a?x.a.n:''}},tdk:tdk,
    title:si===t?'Change today’s lineup?':'Change your '+(S.labels[si]||'')+' lineup?',
    rows:[[x.b,'add','up','Start '+wb],x.a?[x.a,'drop','dn','Bench '+wa]:null].filter(Boolean),
    note:(x.a?'':wb+' goes into your open '+spot+' spot. ')+'You can change it back in ESPN until his game starts.',
    go:'Start '+wb});
}
/* a move due today (before the add lock) or a waiver claim to put in today */
/* the day a To do list is for, in words: "Tomorrow" once today's games have started (2026-11-30: the user read
   "Before 7:00 PM" as today's deadline while it was tomorrow's), else the short day label */
function tdDayWord(i){var C=D.clock,d=C&&C.dates[i];if(!d)return '';
  var t=new Date(etToday()+'T12:00:00Z');t.setUTCDate(t.getUTCDate()+1);
  return d===t.toISOString().slice(0,10)?'Tomorrow':dayShort(C.labels[i]);}
/* true when today's games have started and day i is tomorrow: ESPN files an add made now for tomorrow, exactly as if it
   were made tomorrow morning (verified live 2026-11-27: Sissons added 7:40 PM landed on the next day's roster) */
function ewTomorrow(i){var C=D.clock;return !!C&&i>0&&C.dates[i-1]===etToday()&&!!C.lock[i-1]&&Date.now()>=C.lock[i-1]&&tdDayWord(i)==='Tomorrow';}
/* the week's moves are pooled (this league: one per NHL game day, usable on any day; read from ESPN by
   dashboard.move_budget), so the sheet counts against the week, never "today's add" (user, 2026-11-30 5:03 PM) */
function ewLeft(){var G=(typeof lkPlan==='function'&&D.gameplan?lkPlan(D.gameplan):D.gameplan)||{},l=G.moves_left,n=G.limit;
  if(G.unlimited||l==null)return '';
  return 'Uses 1 of your '+l+' moves left this week'+(n?' (of '+n+')':'')+'.';}
function ewMove(m,fi,tdk,claim){
  var C=D.clock;if(!C||(C.dates[fi]!==etToday()&&!ewTomorrow(fi))||(C.lock[fi]&&Date.now()>=C.lock[fi]))return '';
  var tm=C.dates[fi]!==etToday();
  var wa=lastName(m.add.n),wd=lastName(m.drop.n);
  /* names go with the ids: the server checks each one against ESPN's own name for that id before sending anything */
  var req={kind:claim?'claim':'add',add:m.add.id,drop:m.ir?null:m.drop.id,ir:m.ir?m.drop.id:null,
    names:{add:m.add.n,drop:m.ir?'':m.drop.n,ir:m.ir?m.drop.n:''}};
  var G=(typeof lkPlan==='function'&&D.gameplan?lkPlan(D.gameplan):D.gameplan)||{};
  if(!claim&&!G.unlimited&&G.moves_left===0)return '';          /* no moves left this week: ESPN would refuse */
  var dP=ALL[m.drop.id]||m.drop,alt=m.ir?null:dvAlt(dP,[m.add.id]);
  return ewBtn({req:req,tdk:tdk,tm:tm,dn:(!m.ir&&!claim)?wd:'',btn:claim?'Put in the claim':'Do it in ESPN',dropP:dP,alt:alt,
    re:m.ir?null:function(p){var q={};for(var k in m)q[k]=m[k];q.drop=p;return ewMove(q,fi,tdk,claim);},
    title:claim?'Put in a waiver claim?':(m.ir?'Move to IR and add?':'Add and drop?'),
    rows:[[m.add,'add','plus',(claim?'Claim ':'Add ')+m.add.n],[m.drop,'drop','minus',(m.ir?'Move '+m.drop.n+' to IR':'Drop '+m.drop.n)]],
    note:claim?(m.ir?wd+' goes to IR now. ':'')+'ESPN processes claims overnight. You can cancel it in ESPN until then.'
      :(tm?(m.ir?wd+' goes to IR and '+wa+' joins your team tomorrow. ':'Today’s games have started, so ESPN makes the change for tomorrow. ')
        :(m.ir?wd+' goes to IR now, so nobody is dropped. ':''))+ewLeft()+' Then the app starts '+wa+' on the days he plays.',
    warn:(!m.ir&&!claim)?wd+' goes to waivers. A drop can’t be undone.':(claim&&!m.ir?'If the claim goes through, '+wd+' is dropped.':''),
    danger:!m.ir&&!claim,go:claim?'Claim '+wa:(m.ir?'Add '+wa:'Add '+wa+', drop '+wd)});
}
/* ---------- next-best drop (user, 2026-12-04 5:42 PM: "show like an alternate or next best option for a drop... showing
   their projected points short term long term"). Every drop on a confirm sheet is compared with the next-weakest player
   you could drop instead: projected points for the rest of this week, points a game for the rest of the season, and
   recent form. When the two are close the sheet offers "Or drop X instead" (one tap switches it); when the pick is
   clearly the weakest it says why in one line. Producing players and injured ones are never offered. */
function dvForm(p){return (p.rgp||0)>=4&&p.rec!=null?0.7*(p.out||0)+0.3*p.rec:(p.out||0);}
function dvLeft(p){var S=D.sb;if(!S||!S.dates)return 0;var t=rdT(S),n=0;
  for(var i=t;i<S.dates.length;i++){var s=rdState(p,i,S);if(s.g&&!s.np&&s.st==='up')n++;}return n;}
function dvStat(p){var g=dvLeft(p),f=dvForm(p);
  return {g:g,wk:Math.round(g*f*10)/10,ros:p.out||0,rec:(p.rgp||0)>=4?p.rec:null,rgp:p.rgp||0};}
function dvAlt(drop,skip){
  var d=ALL[drop.id]||drop;if(!d||d.grp==null)return null;
  var cs=(D.mine||[]).filter(function(p){return p.id!==d.id&&skip.indexOf(p.id)<0&&p.grp===d.grp&&p.slot!=='IR'
    &&BAD.indexOf(p.inj)<0&&!((p.ppg||0)>=2.2||((p.rgp||0)>=4&&(p.rec||0)>=1.9));});
  if(!cs.length)return null;
  var val=function(p){var s=dvStat(p);return s.wk+3*s.ros;};
  cs.sort(function(a,b){return val(a)-val(b);});
  var a=cs[0],sd=dvStat(d),sa=dvStat(a);
  return {p:a,sd:sd,sa:sa,close:Math.abs(val(a)-val(d))<=1.5};
}
function dvCell(v,dec){return v==null?'–':(+v).toFixed(dec==null?1:dec);}
function dvHtml(o){
  var x=o.alt;if(!x)return '';
  var d=o.dropP,a=x.p,wd=lastName(d.n),wa=lastName(a.n);
  var row=function(l,u,v){return '<div class="dv-r"><span>'+l+'</span><b>'+u+'</b><b>'+v+'</b></div>';};
  var h='<div class="dv"><div class="dv-r dv-h"><span></span><b>'+esc(wd)+'</b><b>'+esc(wa)+'</b></div>'
    +row('This week (proj)',dvCell(x.sd.wk)+'<i> · '+x.sd.g+'g</i>',dvCell(x.sa.wk)+'<i> · '+x.sa.g+'g</i>')
    +row('Rest of season, per game',dvCell(x.sd.ros,2),dvCell(x.sa.ros,2))
    +row('Recent, per game',dvCell(x.sd.rec,2),dvCell(x.sa.rec,2))+'</div>';
  if(x.close)h+='<button type="button" class="dv-alt" data-ewalt="1">Or drop '+esc(wa)+' instead</button>';
  else h+='<div class="ew-n">'+esc(wd)+' is clearly the weakest: the next option, '+esc(wa)+', projects more this week and the rest of the season.</div>';
  return h;
}
/* a player back from injury still in IR (user, 2026-12-04: "the app should be able to do the drop for me"): drop the
   player the alert names and move him out of IR into that spot (espn_write.do_activate). Today only. */
function ewBack(a){
  if(a&&a.back&&a.swap){var w1=lastName(a.bn),w2=lastName(a.sn),B1=ALL[a.back]||{id:a.back,n:a.bn},H=ALL[a.swap]||{id:a.swap,n:a.sn};
    return ewBtn({req:{kind:'activate',back:a.back,swap:a.swap,names:{back:a.bn,swap:a.sn}},
      title:'Swap '+w1+' and '+w2+'?',rows:[[B1,'add','up','Move '+a.bn+' out of IR'],[H,'drop','dn','Move '+a.sn+' to IR']],
      note:w1+' takes '+w2+'\u2019s spot. Nobody is dropped, and it doesn\u2019t use any of your moves.',go:'Swap them'});}
  if(a&&a.back&&a.open){var wo=lastName(a.bn),BO=ALL[a.back]||{id:a.back,n:a.bn};
    return ewBtn({req:{kind:'activate',back:a.back,open:true,names:{back:a.bn}},
      title:'Bring '+wo+' back?',rows:[[BO,'add','up','Move '+a.bn+' out of IR']],
      note:'He goes to your bench, into your open roster spot. Nobody is dropped, and it doesn\u2019t use any of your moves.',go:'Activate '+wo});}
  if(!a||!a.back||!a.drop)return '';
  var wb=lastName(a.bn),wd=lastName(a.dn),B=ALL[a.back]||{id:a.back,n:a.bn},X=ALL[a.drop]||{id:a.drop,n:a.dn};
  var alt=dvAlt(X,[a.back]);
  return ewBtn({req:{kind:'activate',back:a.back,drop:a.drop,names:{back:a.bn,drop:a.dn}},dn:wd,dropP:X,alt:alt,
    re:function(p){return ewBack({back:a.back,bn:a.bn,drop:p.id,dn:p.n});},
    title:'Bring '+wb+' back?',
    rows:[[B,'add','up','Move '+a.bn+' out of IR'],[X,'drop','minus','Drop '+a.dn]],
    note:wb+' takes '+wd+'\u2019s spot. Doesn\u2019t use any of your moves.',
    warn:wd+' goes to waivers. A drop can\u2019t be undone.',danger:true,go:'Drop '+wd+', activate '+wb});
}
function ewEl(){
  var el=document.getElementById('ew');
  if(!el){el=document.createElement('div');el.id='ew';el.className='ew';el.setAttribute('aria-hidden','true');
    el.innerHTML='<div class="ew-dim"></div><div class="ew-card" role="dialog" aria-modal="true" aria-labelledby="ewT"></div>';
    document.body.appendChild(el);
    el.addEventListener('click',function(e){
      var t=e.target;if(!t||!t.closest)return;
      if(t.closest('.ew-dim')||t.closest('[data-ewx]')){if(!EW.busy)ewClose();return;}
      if(t.closest('[data-ewgo]')){if(EW.k==='*all')ewGoAll();else ewGo();return;}
      if(t.closest('[data-ewalt]')){var o=EW.q[EW.k];if(o&&o.re&&o.alt&&!EW.busy){var tmp=document.createElement('div');tmp.innerHTML=o.re(o.alt.p);
        var nb=tmp.querySelector('[data-espn]');if(nb){var nk=nb.getAttribute('data-espn'),n=EW.q[nk];if(n)n.alt={p:o.dropP,sd:o.alt.sa,sa:o.alt.sd,close:true};
          $$('[data-espn="'+EW.k+'"]').forEach(function(b){b.setAttribute('data-espn',nk);});EW.k=nk;ewOpen(nk);}}return;}
      if(t.closest('[data-ewin]')){ewSignin();}
    });}
  return el;
}
/* Sign in, then come straight back (user, 2026-11-30: "after I clicked sign in it brought me back to the home page. I
   want it to bring me back to whatever page I was on"): remember the tab, the roster day, the scroll and the change you
   were making; the sign-in page returns to the same address; ewResume puts it all back and reopens the sheet. */
function ewSignin(){
  try{localStorage.setItem('fh_ewret',JSON.stringify({h:location.hash,y:window.pageYOffset||0,rd:(typeof R!=='undefined'&&R)?R.day:null,k:EW.k,a:EW.all||null,t:Date.now()}));}catch(e){}
  location.href='/login?next='+encodeURIComponent(location.pathname+location.hash);
}
function ewResume(){
  var o=null;try{o=JSON.parse(localStorage.getItem('fh_ewret')||'null');localStorage.removeItem('fh_ewret');}catch(e){}
  if(!o||Date.now()-o.t>15*60e3)return;
  if(o.rd!=null&&typeof rdDay==='function'&&/^#?roster/.test(o.h||''))rdDay(o.rd);
  setTimeout(function(){
    try{window.scrollTo(0,o.y||0);}catch(e){}
    if(o.k==='*all'&&o.a){var ks=o.a.filter(function(k){return EW.q[k]&&!ewDone(k);});if(ks.length)ewOpenAll(ks);}
    else if(o.k&&EW.q[o.k]&&!ewDone(o.k))ewOpen(o.k);
  },350);
}
function ewOpen(k){
  var o=EW.q[k];if(!o||EW.busy)return;EW.k=k;
  var el=ewEl(),c=el.querySelector('.ew-card');
  c.innerHTML='<div class="ew-h" id="ewT">'+esc(o.title)+'</div>'
    +'<div class="ew-list">'+o.rows.map(function(r){return r.d?'<div class="ew-it ew-tx"><b>'+esc(r.d)+'</b><span>'+esc(r.t)+'</span></div>'
      :'<div class="ew-it">'+glAv(r[0],r[1],r[2])+'<span>'+esc(r[3])+'</span></div>';}).join('')+'</div>'
    +dvHtml(o)
    +'<div class="ew-n">'+esc(o.note)+'</div>'+(o.warn?'<div class="ew-n ew-w">'+esc(o.warn)+'</div>':'')
    +'<div class="ew-msg" aria-live="polite"></div>'
    +'<button type="button" class="ew-go'+(o.danger?' red':'')+'" data-ewgo="1"><span class="ew-sp"></span><span class="ew-gl">'+esc(o.go)+'</span></button>'
    +'<button type="button" class="ew-cx" data-ewx="1">Cancel</button>';
  el.classList.remove('ok','err','busy');
  el.setAttribute('aria-hidden','false');void c.offsetWidth;el.classList.add('open');
  hap('tap');
}
/* Done (2026-12-16, Jack picked "Build all 7"): the capsule you pressed becomes the answer. It shrinks into a green circle
   with a check, "Done in ESPN" and ESPN's one-line read-back sit under it, the players stay in view (dimmed), and the
   sheet slides away on its own a moment later. */
function ewOkMorph(msg){
  var el=document.getElementById('ew'),c=el&&el.querySelector('.ew-card');if(!c)return;
  el.classList.remove('busy','err');el.classList.add('ok','okm');
  var go=c.querySelector('.ew-go'),cx=c.querySelector('.ew-cx'),m=c.querySelector('.ew-msg');
  if(go){go.classList.add('ew-okb');go.setAttribute('aria-label','Done in ESPN');go.removeAttribute('data-ewgo');
    var gl=go.querySelector('.ew-gl');if(gl)gl.innerHTML=KT_IC.ok;}
  if(m)m.innerHTML='<b>Done in ESPN</b>'+(msg?'<span>'+esc(msg)+'</span>':'');
  if(m&&go)go.insertAdjacentElement('afterend',m);
  if(cx)cx.textContent='Close';
  hap('ok');
}
function ewClose(){
  var el=document.getElementById('ew');if(!el)return;clearTimeout(EW.t);
  el.classList.remove('open');el.setAttribute('aria-hidden','true');
  if(EW.pend)setTimeout(ewFlush,260);                 /* once the sheet is out of the way */
}
function ewState(cls,icon,head,msg,btn){
  var el=document.getElementById('ew'),c=el&&el.querySelector('.ew-card');if(!c)return;
  el.classList.remove('busy','ok','err');el.classList.add(cls);
  /* success, or a warning when part of it went in or it needs one more step from you, else an error */
  if(cls==='ok')hap('ok');else if(cls==='err')hap(/^Check ESPN|^\d+ of \d+ | first$/.test(head)?'warn':'err');
  c.querySelector('.ew-msg').innerHTML='<span class="ew-ic">'+icon+'</span><b>'+esc(head)+'</b>'+(msg?'<span>'+esc(msg)+'</span>':'');
  var go=c.querySelector('.ew-go'),cx=c.querySelector('.ew-cx');
  if(btn){go.outerHTML=btn;}else go.style.display='none';
  cx.textContent=cls==='ok'?'Close':'OK';
}
/* Instant (user, 2026-11-30 5:43 PM, after setting the week: "the set lineup for the week button didn't instantly go
   away I want this all very fluid and instant and intuitive. little things like that sticking around after the lineup
   has been set shouldn't happen"). Once ESPN has said yes AND the server has read the change back, the page applies the
   same lineup change to its own copy of that day's lineup and redraws at once: the changes, the To do rows and the Set
   lineup button go away and the players show in their new spots, without waiting for the next update. The next update
   (let in right away for 5 minutes after any ESPN change, see updQuiet) then replaces it with ESPN's own data. */
function ewApplyLocal(req){
  var S=D.sb;if(!S||S.sp0==null||!req)return false;
  var mv=req.kind==='day'?req.moves:(req.kind==='lineup'?[{start:req.start,bench:req.bench,spot:req.spot}]:null);if(!mv)return false;
  var si=req.sp-S.sp0;if(si<0||si>=S.dates.length)return false;
  S.fl=S.fl||{};var k=String(si),d=S.fl[k];
  if(!d){d={};(D.mine||[]).forEach(function(p){d[String(p.id)]=rdSl(p,si,S);});S.fl[k]=d;}
  mv.forEach(function(m){
    var to=m.bench!=null?(d[String(m.bench)]||rdSl((D.mine||[]).filter(function(p){return p.id===m.bench;})[0]||{},si,S)):m.spot;
    if(!to)return;
    if(m.bench!=null)d[String(m.bench)]='BN';
    d[String(m.start)]=to;
  });
  return true;
}
function ewRepaint(){
  clearTimeout(EW.rp);
  EW.rp=setTimeout(function(){
    try{if(typeof uiToday==='function')uiToday();}catch(e){}
    try{if($('#rosterTbl')&&typeof rosterRender==='function')rosterRender();}catch(e){}
    try{if(typeof gameplanRender==='function')gameplanRender();}catch(e){}
    try{if(typeof streamsRender==='function')streamsRender();}catch(e){}
    try{if(typeof plannerRender==='function')plannerRender();}catch(e){}
  },60);
}
/* Instant after an add (user, 2026-12-01 11:21 AM, after Move Necas to IR + add Kakko went through: "the app needs to do
   a better job of refreshing all the info once I complete the move. An apple animation should wipe away the to do
   showing that as complete and there are no more actions needed today. Same with the moves and roster pages... is
   there a way to make it more instant"). Once ESPN has said yes and the server read it back, the page changes its own
   copy right away: the added player joins your roster (bench), the dropped one leaves or the injured one goes to IR,
   the move leaves Today and Moves, and moves left goes down by one. The next update replaces it with ESPN's data. */
/* your entry in D.teams carries the same player list as D.mine, so search, the game page and League show an add or drop
   made in the app at once, like Roster (user, 2026-12-14: Connor Murphy, just picked up, missing from EDM at MTL) */
function ewSyncMe(){(D.teams||[]).forEach(function(t){if(t.me)t.players=D.mine||[];});}
EW.gone={};EW.used=0;EW.left={};   /* left: players dropped from the app (activate), so no move still drops them */
function ewApplyAdd(req){
  if(!req||req.kind!=='add'||EW.gone[req.add])return false;
  var S=D.sb,out=req.ir!=null?req.ir:req.drop,a=ALL[req.add]||(D.fas||[]).filter(function(p){return p.id===req.add;})[0];
  EW.gone[req.add]={t:Date.now(),out:out};EW.used++;
  D.fas=(D.fas||[]).filter(function(p){return p.id!==req.add;});
  if(req.ir!=null)(D.mine||[]).forEach(function(p){if(p.id===req.ir)p.slot='IR';});
  else D.mine=(D.mine||[]).filter(function(p){return p.id!==req.drop;});
  if(a&&!(D.mine||[]).some(function(p){return p.id===a.id;})){
    var np={};for(var k in a)np[k]=a[k];np.slot='BN';delete np.st;D.mine.push(np);ALL[np.id]=np;
  }
  if(S&&S.fl&&S.sp0!=null){
    var from=LK.first?Math.max(0,(S.dates||[]).indexOf((D.clock&&D.clock.dates||[])[LK.first()])):0;
    Object.keys(S.fl).forEach(function(k){
      if(+k<from)return;var d=S.fl[k];
      if(out!=null)d[String(out)]=req.ir!=null?'IR':undefined;
      if(req.ir==null&&out!=null)delete d[String(out)];
      if(!d[String(req.add)])d[String(req.add)]='BN';
    });
  }
  ewSyncMe();
  return true;
}
/* Instant after bringing a player back from IR (user, 2026-12-04 6:18 PM: "I just did the smith for benson drop but
   right after smith shows as still in my lineup. I want it to be instant"). Once ESPN said yes and the server read it
   back: the dropped player leaves the roster (or the injured one goes to IR, for a swap), the returning player takes his
   spot from today on, and the alert goes away. The next update replaces it with ESPN's own data. */
function ewApplyActivate(req){
  if(!req||req.kind!=='activate')return false;
  var out=req.swap!=null?req.swap:req.drop,S=D.sb,mine=D.mine||[];
  var B=mine.filter(function(p){return p.id===req.back;})[0],O=mine.filter(function(p){return p.id===out;})[0];
  if(!B)return false;
  var t=S?rdT(S):0;
  var to=function(sl){return (sl&&sl!=='BN'&&sl!=='IR'&&sl!=='NA'&&(sl==='UTIL'?B.grp!=='G':(O&&O.grp===B.grp)))?sl:'BN';};
  var cur=O?(S&&S.fl&&S.fl[String(t)]?S.fl[String(t)][String(out)]:O.slot):null;
  B.slot=to(cur);
  if(req.open){}
  else if(req.swap!=null){if(O)O.slot='IR';}
  else{D.mine=mine.filter(function(p){return p.id!==out;});EW.left[out]=Date.now();}
  if(S&&S.fl)Object.keys(S.fl).forEach(function(k){
    if(+k<t)return;var d=S.fl[k];if(!d)return;
    var was=out!=null?d[String(out)]:null;d[String(req.back)]=to(was);
    if(out==null)return;
    if(req.swap!=null)d[String(out)]='IR';else delete d[String(out)];
  });
  D.alerts=(D.alerts||[]).filter(function(a){return a.back!==req.back;});
  /* the game plan's "First: back from IR" row for him goes too (2026-12-07) */
  if(D.gameplan&&D.gameplan.activate)D.gameplan.activate=D.gameplan.activate.filter(function(a){return !(a.back&&a.back.id===req.back);});
  ewSyncMe();
  return true;
}
function ewGoneOK(id){var g=EW.gone[id];return g&&Date.now()-g.t<1800000;}
/* wipe the finished rows away (height and fade, iOS style), then redraw every screen from the changed copy */
function ewFlush(){
  var sel=EW.wipe||[];EW.wipe=null;if(!EW.pend)return;EW.pend=false;
  var els=[];sel.forEach(function(q){$$(q).forEach(function(r){if(r.offsetParent&&els.indexOf(r)<0)els.push(r);});});
  if(!els.length||matchMedia('(prefers-reduced-motion: reduce)').matches){ewRepaint();return;}
  els.forEach(function(r){r.style.height=r.offsetHeight+'px';r.style.overflow='hidden';r.offsetHeight;r.classList.add('ew-wipe');});
  setTimeout(ewRepaint,430);
}
function ewMark(k,o){
  EW.done[k]=Date.now();EW.after=Date.now();
  var ch=o.req&&(ewApplyLocal(o.req)||ewApplyAdd(o.req)||ewApplyActivate(o.req));
  if(ch){
    EW.wipe=(EW.wipe||[]).concat((o.tdks||(o.tdk?[o.tdk]:[])).map(function(tk){return '.row:has([data-chk="'+tk+'"])';}));
    if(o.req.kind==='activate')EW.wipe.push('[data-act="'+o.req.back+'"]');
    if(o.req.kind==='add')EW.wipe.push('[data-exp="mv'+o.req.add+'-'+(o.req.ir!=null?o.req.ir:o.req.drop)+'"]');
    EW.pend=true;
    var sh=document.getElementById('ew');if(!sh||!sh.classList.contains('open'))ewFlush();
  }
  (o.tdks||(o.tdk?[o.tdk]:[])).forEach(function(tk){TD.set(tk,true);$$('[data-chk="'+tk+'"]').forEach(function(b){b.classList.add('on');b.setAttribute('aria-checked','true');var r=b.closest('.row');if(r)r.classList.add('done');});});
  $$('[data-espn="'+k+'"]').forEach(function(b){b.parentNode.innerHTML='<span class="ew-ok">'+SF.check+'Done in ESPN</span>';});
}
/* ---------- Do all in ESPN (user, 2026-11-30 5:16 PM: "is there a way we could add a do it all in espn for days where
   there are multiple moves suggested? where it does all 3 at once?"). Shown under the To do list when 2+ items there
   have their own button. One sheet lists every change; Confirm sends them one at a time through the same /api/espn
   (each one checked against ESPN's live roster and read back), lineup changes first, then claims, then adds/drops.
   If one fails it stops: what went through is marked done, the rest are not sent. */
function ewAllBtn(keys){
  keys=keys.filter(function(k){return EW.q[k]&&!ewDone(k);});
  if(keys.length<2)return '';
  var ord={lineup:0,claim:1,add:2};
  keys.sort(function(a,b){return (ord[EW.q[a].req.kind]||0)-(ord[EW.q[b].req.kind]||0);});
  var G=(typeof lkPlan==='function'&&D.gameplan?lkPlan(D.gameplan):D.gameplan)||{};
  var adds=keys.filter(function(k){return EW.q[k].req.kind==='add';}).length;
  if(!G.unlimited&&G.moves_left!=null&&adds>G.moves_left)return '';   /* more adds than moves left: do them one by one */
  return '<div class="ew-all"><button type="button" class="ew-allb" data-espnall="'+esc(keys.join('|'))+'">Do all '+keys.length+' in ESPN</button></div>';
}
function ewList(a){return a.length<2?(a[0]||''):a.slice(0,-1).join(', ')+' and '+a[a.length-1];}
function ewOpenAll(keys,op){
  keys=keys.filter(function(k){return EW.q[k]&&!ewDone(k);});if(!keys.length||EW.busy)return;
  var os=keys.map(function(k){return EW.q[k];}),adds=os.filter(function(o){return o.req.kind==='add';}).length;
  var drops=os.map(function(o){return o.dn;}).filter(Boolean),tm=os.some(function(o){return o.tm;});
  var G=(typeof lkPlan==='function'&&D.gameplan?lkPlan(D.gameplan):D.gameplan)||{};
  var note=(tm&&adds?'Today’s games have started, so ESPN makes the adds for tomorrow. ':'')
    +(adds&&!G.unlimited&&G.moves_left!=null?'Uses '+adds+' of your '+G.moves_left+' moves left this week. ':'')
    +(adds?'New players go into your lineup on the days they play. ':'')+'ESPN makes them one at a time, in this order. If one doesn’t go through, the rest aren’t sent.';
  EW.k='*all';EW.all=keys;EW.wk=!!(op&&op.week);
  if(op&&op.note)note=op.note;
  EW.q['*all']={title:(op&&op.title)||'Make all '+keys.length+' changes in ESPN?',note:note,
    rows:[].concat.apply([],os.map(function(o){return o.rows;})),
    warn:drops.length?ewList(drops)+(drops.length>1?' go':' goes')+' to waivers. A drop can’t be undone.':'',
    danger:drops.length>0,go:(op&&op.go)||'Do all '+keys.length};
  ewOpen('*all');EW.k='*all';
}
/* Set lineup for the week, day by day (user, 2026-12-07 10:56 AM: "I have pressed set lineup for the week like 4
   times now... now it's back again"). ESPN copies a day's new lineup onto every later day: Wednesday's change put
   Robertson and Rantanen (no game Thursday) back into Thursday's lineup, so Thursday needed changes again after every
   press. After each day goes in, the server reads ESPN's lineup for that day and the later ones (j.fl); the page takes
   it as the truth and plans the remaining days again on it before sending them. */
function ewTakeFl(fl){
  var S=D.sb;if(!S||S.sp0==null||!fl)return;
  S.fl=S.fl||{};
  Object.keys(fl).forEach(function(d){var si=+d-S.sp0;if(si>=0&&si<S.dates.length)S.fl[String(si)]=fl[d];});
}
function ewWeekReplan(keys,i,sp,fl){
  var S=D.sb;if(!S||S.sp0==null)return keys;
  ewTakeFl(fl);
  var rest=ewWeekKeys(true).filter(function(k){return EW.q[k].req.sp>sp;});
  var out=keys.slice(0,i+1).concat(rest);EW.all=out;return out;
}
function ewGoAll(){
  var keys=(EW.all||[]).slice(),el=document.getElementById('ew');if(!keys.length||EW.busy)return;
  EW.busy=true;el.classList.add('busy');
  var gl=el.querySelector('.ew-gl'),done=[],unv=0,i=0,miss=[];
  function post(o){
    return fetch('/api/espn',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(o.req)})
      .then(function(r){return r.json().catch(function(){return {ok:false,error:'The server didn’t answer properly (error '+r.status+').'};});})
      .catch(function(){return {ok:false,error:'No connection. Nothing more was sent to ESPN.'};});
  }
  function next(){
    if(i>=keys.length){
      EW.busy=false;
      if(miss.length){   /* a day's lineup ESPN wouldn't take: the other days still went in (2026-12-07) */
        ewState('err',SF.warn,done.length+' of '+keys.length+' days set',
          (done.length?'Set: '+done.join(', ')+'. ':'')+miss.join(' '));
        return;
      }
      if(EW.wk)ewSetSave();
      ewState(unv?'err':'ok',unv?SF.warn:SF.check,unv?'Check ESPN':'All '+keys.length+' done in ESPN',
        unv?'ESPN took all '+keys.length+', but '+unv+' didn’t show up when the app read it back.':done.join(' · '));
      if(!unv)EW.t=setTimeout(ewClose,2600);
      return;
    }
    var k=keys[i],o=EW.q[k];
    gl.textContent='Saving '+(i+1)+' of '+keys.length+' in ESPN…';
    post(o).then(function(j){
      if(j&&j.ok){ewMark(k,o);done.push(o.go);if(!j.verified)unv++;
        if(EW.wk&&o.req.kind==='day'&&j.fl)keys=ewWeekReplan(keys,i,o.req.sp,j.fl);
        i++;next();return;}
      /* one day's lineup failing doesn't stop the other days (lineup changes are independent and free) */
      if(o.req.kind==='day'&&!(j&&j.signin)){miss.push(String(o.rows[0]&&o.rows[0].d||'A day')+': '+((j&&j.error)||'ESPN didn’t take it.'));i++;next();return;}
      EW.busy=false;
      if(j&&j.signin&&j.owner===false){ewState('err',SF.warn,'Set up your sign-in first','Only you can change your team, so the app needs your owner account. Add OWNER_USER and OWNER_PASSWORD in Railway (Variables), then sign in here once.');return;}
      if(j&&j.signin&&!done.length){ewState('err',SF.warn,'Sign in first','Only you can change your team. Sign in once on this phone and it stays signed in.',
        '<button type="button" class="ew-go" data-ewin="1"><span class="ew-gl">Sign in</span></button>');return;}
      var left=keys.length-i-1;
      ewState('err',SF.warn,done.length?done.length+' of '+keys.length+' done':'ESPN didn’t take it',
        (done.length?'Done: '+done.join(', ')+'. ':'')+'Not done: '+o.go+'. '+((j&&j.error)||'')+(left?' The other '+left+' weren’t sent.':''));
    });
  }
  next();
}
/* ---------- Set lineup for the week (user, 2026-11-30 5:29 PM: "now the new players are on the bench for a bunch of
   days now. It needs to automatically optimize the weeks lineup and set it once the drops have been made... Same thing
   in the roster page. there needs to be a 'set lineup for the week' button"). Every remaining day's lineup changes,
   exactly the ones Roster > Lineup shows (tdFixes), one request per day (espn_write.do_day: all of that day's changes in
   one transaction, read back). A player added from the app doesn't wait for this button: the server starts him on the
   days he plays right after the next update (server.pickups_now, user 2026-12-15: "if I'm making the moves obviously I
   want to start them"). */
function ewLuOK(x,si,S){
  if(!S||S.sp0==null||si<rdT(S)||S.done)return false;
  var sb=rdState(x.b,si,S);if(!sb.g||sb.st!=='up')return false;
  if(x.a){var sa=rdState(x.a,si,S);if(sa.g&&sa.st!=='up')return false;}
  return true;
}
function ewWeekDays(){
  var S=D.sb,C=D.clock;if(!S||!S.dates||S.sp0==null||S.done)return [];
  var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null,out=[];
  for(var si=rdT(S);si<S.dates.length;si++){
    if(!rdKnown(si,S))continue;
    var fi=C?C.dates.indexOf(S.dates[si]):-1,dropT={};
    ((P&&P.moves)||[]).forEach(function(m){if(m.t===fi&&m.drop)dropT[m.drop.id]=1;});
    var fx=tdFixes(si,S).filter(function(x){return !dropT[x.b.id]&&ewLuOK(x,si,S);});
    if(fx.length)out.push({si:si,fx:fx});
  }
  return out;
}
function ewDayWord(si,S){var t=rdT(S);if(si===t&&S.dates[si]===etToday())return 'Today';return String(S.labels[si]||'').split(' ')[0];}
function ewWeekKeys(all){
  var S=D.sb;
  return ewWeekDays().map(function(d){
    var si=d.si,nm={},st=[],bn=[];
    var mv=d.fx.map(function(x){nm[x.b.id]=x.b.n;st.push(lastName(x.b.n));if(x.a){nm[x.a.id]=x.a.n;bn.push(lastName(x.a.n));}
      return {start:x.b.id,bench:x.a?x.a.id:null,spot:x.a?null:x.empty};});
    /* players in a lineup spot that day who won't play, lowest projection first: if an earlier day's change already
       filled the spot this day's plan counted on in ESPN, the server benches one of these instead (do_day) */
    var idle=rdMine().filter(function(p){var sl=rdSl(p,si,S);if(['F','D','UTIL','G'].indexOf(sl)<0)return false;
      var s=rdState(p,si,S);return !s.g||(s.np&&s.st==='up');}).sort(function(a,b){return (a.out||0)-(b.out||0);})
      .map(function(p){return p.id;});
    var req={kind:'day',sp:S.sp0+si,upto:S.sp0+S.dates.length-1,moves:mv,names:nm,idle:idle},k='wk@'+req.sp+':'+mv.map(function(m){return m.start+'-'+(m.bench||m.spot);}).join(','),w=ewDayWord(si,S);
    EW.q[k]={req:req,tdks:d.fx.map(function(x){return tdKey(x,si,S);}),go:w+': '+d.fx.length+' change'+(d.fx.length>1?'s':''),
      rows:[{d:w,t:'Start '+ewList(st)+(bn.length?' · Bench '+ewList(bn):'')}]};
    return k;
  }).filter(function(k){return all||!ewDone(k);});
}
/* the button: Roster > Lineup (every day page from today on) and Today (when a later day needs changes too) */
function ewWeekBtn(onlyIfLater){
  if(!ewOn())return '';
  var days=ewWeekDays();if(!days.length)return '';
  if(onlyIfLater&&!days.some(function(d){return d.si!==onlyIfLater.si;}))return '';
  var n=days.reduce(function(a,d){return a+d.fx.length;},0),S=D.sb,why=ewSetWhy(days);
  return '<div class="ew-all ew-wk"><button type="button" class="ew-allb" data-espnweek="1">Set lineup for the week</button>'
    +'<div class="ew-sub">'+n+' change'+(n>1?'s':'')+' · '+esc(ewList(days.map(function(d){return ewDayWord(d.si,S);})))+'</div>'
    +(why?'<div class="ew-sub ew-why">'+esc(why)+'</div>':'')+'</div>';
}
/* Why the button is back (user, 2026-12-14: "I have already pressed set lineup for the week like three times and it
   wasn't showing but now it's asking me to do this again"). After you set a lineup from the app, the page keeps the
   lineup each day ended up with (on this phone, for the matchup's dates). If the button comes back for a day you set,
   it says what changed: the lineup in ESPN isn't what you set (changed in ESPN or by another device), a player joined,
   or a player got hurt or lost his start. It never comes back silently. */
var EWS_K='fh_wkset';
function ewSetSave(){
  var S=D.sb;if(!S||!S.fl||!S.dates)return;
  var o={};try{o=JSON.parse(localStorage.getItem(EWS_K)||'{}')||{};}catch(e){}
  var now=Date.now();Object.keys(o).forEach(function(k){if(!o[k]||now-o[k].t>9*864e5)delete o[k];});
  for(var si=rdT(S);si<S.dates.length;si++){var d=S.fl[String(si)];if(d)o[S.dates[si]]={t:now,l:d};}
  try{localStorage.setItem(EWS_K,JSON.stringify(o));}catch(e){}
}
function ewSetWhy(days){
  var S=D.sb,o;if(!S||!S.fl)return '';
  try{o=JSON.parse(localStorage.getItem(EWS_K)||'{}')||{};}catch(e){return '';}
  var moved=[],news=[],seen={};
  days.forEach(function(dy){
    var si=dy.si,was=o[S.dates[si]],now=S.fl[String(si)];if(!was||!now)return;
    var w=ewDayWord(si,S),diff=false;
    Object.keys(was.l).forEach(function(id){var a=was.l[id],b=now[id];if(b&&a!==b&&a!=='IR'&&b!=='IR')diff=true;});
    if(diff){moved.push(w);return;}
    dy.fx.forEach(function(x){
      var t='';
      if(!was.l[String(x.b.id)])t=lastName(x.b.n)+' joined your team';
      else if(x.a&&BAD.indexOf(x.a.inj)>=0)t=lastName(x.a.n)+' is '+injLabel(x.a.inj).toLowerCase();
      else if(x.why==='not starting'&&x.a)t=lastName(x.a.n)+' isn’t starting';
      else if(x.why==='lower')t='new projections';
      if(t&&!seen[t]){seen[t]=1;news.push(t);}
    });
  });
  if(moved.length)return 'Your '+ewList(moved)+' lineup'+(moved.length>1?'s were':' was')+' changed in ESPN after you set '+(moved.length>1?'them':'it')+'.';
  if(news.length)return 'New since you set it: '+ewList(news.slice(0,3))+'.';
  return '';
}
function ewOpenWeek(){
  var keys=ewWeekKeys();if(!keys.length)return;
  ewOpenAll(keys,{title:'Set your lineup for the week?',go:'Set '+keys.length+' day'+(keys.length>1?'s':''),
    note:'Your best lineup for each day, the same changes the Roster tab shows. Only players whose games haven’t started are moved, and you can change any of it in ESPN until each game starts.',week:1});
}
function ewGo(){
  var o=EW.q[EW.k],el=document.getElementById('ew');if(!o||EW.busy)return;
  EW.busy=true;el.classList.add('busy');el.querySelector('.ew-gl').textContent='Saving in ESPN…';
  fetch('/api/espn',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(o.req)})
    .then(function(r){return r.json().catch(function(){return {ok:false,error:'The server didn’t answer properly (error '+r.status+').'};});})
    .catch(function(){return {ok:false,error:'No connection. Nothing was sent to ESPN.'};})
    .then(function(j){
      EW.busy=false;
      if(j&&j.ok){
        ewMark(EW.k,o);
        if(o.req.kind==='lineup'&&j.fl){ewTakeFl(j.fl);ewSetSave();ewRepaint();}
        if(j.verified)ewOkMorph(j.msg);else ewState('err',SF.warn,'Check ESPN',j.msg);
        if(j.verified)EW.t=setTimeout(ewClose,2200);
      }else if(j&&j.connect){
        ewState('err',SF.warn,'Connect ESPN first',j.error,'<a class="ew-go" href="/connect/espn"><span class="ew-gl">Connect ESPN</span></a>');
      }else if(j&&j.signin&&j.owner===false){
        ewState('err',SF.warn,'Set up your sign-in first','Only you can change your team, so the app needs your owner account. Add OWNER_USER and OWNER_PASSWORD in Railway (Variables), then sign in here once.');
      }else if(j&&j.signin){
        ewState('err',SF.warn,'Sign in first','Only you can change your team. Sign in once on this phone and it stays signed in.',
          '<button type="button" class="ew-go" data-ewin="1"><span class="ew-gl">Sign in</span></button>');
      }else ewState('err',SF.warn,'ESPN didn’t take it',(j&&j.error)||'Nothing was changed.');
    });
}
function rdStrip(S){
  var n=S.dates.length,t=rdT(S),tn=rdNow(S),L=rdLineup(),tot=L.F+L.D+L.UTIL+L.G;
  var h='<div class="rd-days" id="rdDays" style="--n:'+n+'" role="tablist" aria-label="Matchup day"><span class="rd-sel" id="rdSel"></span>';
  S.dates.forEach(function(d,k){
    var act=(D.mine||[]).filter(rdAct(k,S)),lab=String(S.labels[k]||'').split(' '),c=act.filter(function(p){return rdPlays(p,k,S);}).length,fr=tot?Math.min(1,c/tot):0;
    h+='<button type="button" class="rd-d'+(k===tn&&!S.done?' t':'')+(k<tn?' past':'')+'" data-rday="'+k+'" role="tab" aria-label="'+esc(S.labels[k])+', '+c+' of '+tot+' lineup spots have a game">'
      +'<span class="rd-dn">'+esc(k===tn&&!S.done?'Today':lab[0])+'</span><span class="rd-dd">'+esc(lab[2]||'')+'</span><span class="rd-m"><i style="transform:scaleX('+fr.toFixed(3)+')"></i></span></button>';
  });
  return h+'</div>';
}
function rdSum(i,S){
  var t=rdT(S),act=(D.mine||[]).filter(rdAct(i,S)),L=rdLineup(),tot=L.F+L.D+L.UTIL+L.G;
  var st=act.map(function(p){return {p:p,s:rdState(p,i,S)};}),on=st.filter(function(x){return x.s.g&&!x.s.np;});
  function tile(v,k,cls){return '<div class="rd-tile"><b class="'+(cls||'')+'">'+v+'</b><span>'+k+'</span></div>';}
  var me=(D.teams.filter(function(x){return x.me;})[0]||{}).id,mg=null;
  (S.games||[]).forEach(function(g){if(!mg&&(g.a===me||g.b===me))mg=g;});
  var dayPts=mg?(mg.a===me?mg.ad[i]:mg.bd[i]):null;
  var first=on.map(function(x){return x.s.g[0];}).sort()[0];
  var h='<div class="rd-sum">';
  if(i<t){
    var dp=S.dp&&S.dp[String(i)]&&S.dp[String(i)][String(me)];
    var pl=dp?dp.filter(function(e){return e[1]!=='BN'&&e[1]!=='IR'&&S.ws&&S.ws[e[5]]&&S.ws[e[5]][i];}).length:on.length;
    h+=tile(dayPts==null?'&ndash;':f(dayPts,1),'points')+tile(pl,'played')+(function(){var op=mg?(mg.a===me?mg.bd[i]:mg.ad[i]):null;if(dayPts==null||op==null)return tile('&ndash;','vs opponent');var d=dayPts-op;return tile(sgn(d,1),'vs opponent',d>0?'ok':(d<0?'neg':''));})();
  }else{
    var proj=0,got=0,any=false;
    on.forEach(function(x){if(x.s.st==='up')proj+=(x.p.out||0);else{any=true;if(x.s.pts!=null)got+=x.s.pts;}});
    h+=tile(on.length+'<i>/'+tot+'</i>','playing',on.length<tot?'':'ok');
    if(i===t&&any)h+=tile(f(dayPts!=null&&dayPts>got?dayPts:got,1),'points so far')+tile(f(proj,1),'still to come');
    else h+=tile(f(proj,1),'projected')+tile(first?etTime(first).replace(':00',''):'&ndash;',first?'first game':'no games');
  }
  return h+'</div>';
}
function rdBody(i,S){
  var t=rdT(S),h=rdSum(i,S),L=rdLineup();
  var fx=tdFixes(i,S);
  if(i>=t)h+=ewWeekBtn();
  if(fx.length)h+='<div class="grp rd-fix">'+fx.map(function(x){return tdRow(x,i,S,false);}).join('')+'</div>';
  var past=i<t,dp=past&&S.dp&&S.dp[String(i)],me=(D.teams.filter(function(x){return x.me;})[0]||{}).id,rows=dp&&dp[String(me)];
  if(past&&rows){
    var by={};rows.forEach(function(e){var sl=e[1]==='UTIL'?'UTIL':e[1];(by[sl]=by[sl]||[]).push(e);});
    RD_SLOTS.forEach(function(sc){
      var L2=(by[sc[0]]||[]).slice().sort(function(a,b){return b[2]-a[2];});if(!L2.length)return;
      var bn=sc[0]==='BN'||sc[0]==='IR';
      h+='<div class="rd-sec"><span>'+sc[1]+' <i class="rd-sr">&middot; '+(bn?'did not count':f(L2.reduce(function(s,e){return s+e[2];},0),1)+' pts')+'</i></span><span class="rd-col">Pts</span></div><div class="grp">';
      h+=L2.map(function(e){
        var k=ALL[e[0]],p=k||{id:e[0],n:e[3],pos:e[4],tm:e[5],grp:e[4]==='G'?'G':e[4]==='D'?'D':'F'};
        var s=rdState(p,i,S);return rdRow(p,s,i,S,(s.g&&e[1]!=='IR')||e[2]?e[2]:null,bn);
      }).join('')+'</div>';
    });
    return h+'<div class="rd-note">'+pfN()+'\'s lineup for '+esc(S.labels[i])+'. Bench points did not count. Tap a score to see how it was made.</div>';
  }
  var mine=rdMine();
  RD_SLOTS.forEach(function(sc){
    var ps=mine.filter(function(p){return rdSl(p,i,S)===sc[0];});
    var need=L[sc[0]]||0,empty=sc[0]!=='BN'&&sc[0]!=='IR'?Math.max(0,need-ps.length):0;
    if(!ps.length&&!empty)return;
    var st=ps.map(function(p){return {p:p,s:rdState(p,i,S)};});
    st.sort(function(a,b){var x=a.s.g&&!a.s.np?0:1,y=b.s.g&&!b.s.np?0:1;return (x-y)||((a.s.g?a.s.g[0]:0)-(b.s.g?b.s.g[0]:0))||((b.p.out||0)-(a.p.out||0));});
    var on=st.filter(function(x){return x.s.g&&!x.s.np;}).length,lineup=sc[0]!=='BN'&&sc[0]!=='IR';
    var sr=lineup?on+' of '+(ps.length+empty)+' playing':(sc[0]==='BN'&&on?on+' with a game':'');
    var col=st.some(function(x){return x.s.pts!=null;})?(st.some(function(x){return x.s.pts==null&&x.s.g&&!x.s.np&&x.s.st==='up';})?'Pts &middot; proj':'Pts'):(on?'Proj':'');
    h+='<div class="rd-sec"><span>'+sc[1]+(sr?' <i class="rd-sr">&middot; '+sr+'</i>':'')+'</span><span class="rd-col">'+col+'</span></div><div class="grp">';
    h+=st.map(function(x){return rdRow(x.p,x.s,i,S,x.s.pts,!lineup);}).join('');
    for(var k=0;k<empty;k++)h+=rdEmpty(sc[0]==='UTIL'?'utility':sc[0]);
    h+='</div>';
  });
  var note=past?pfN()+'\'s lineup for this day is not available, so this is your roster now.':
    (!rdKnown(i,S)?pfN()+'\'s lineup for '+esc(S.labels[i])+' could not be read, so this shows today\'s lineup. Gray numbers are projections.':
    (i===t?'Gray numbers are projections. Tap a score to see how it was made.':'Your lineup for '+esc(S.labels[i])+' as set in '+pfN()+'. Gray numbers are projections.'));
  return h+'<div class="rd-note">'+note+'</div>';
}
function rdPill(i,n,anim){
  var el=document.getElementById('rdSel');if(!el)return;
  if(!anim)el.classList.add('nt');
  el.style.transform='translateX('+(i*100)+'%)';
  if(!anim){void el.offsetWidth;el.classList.remove('nt');}
  $$('#rdDays .rd-d').forEach(function(b){var on=+b.getAttribute('data-rday')===i;b.classList.toggle('on',on);b.setAttribute('aria-selected',on?'true':'false');});
}
function rdPaint(dir){
  var S=D.sb,b=document.getElementById('rdBody');if(!S||!b)return;
  b.innerHTML=rdBody(R.day,S);
  if(dir&&!RM){b.classList.remove('in-r','in-l');void b.offsetWidth;b.classList.add(dir>0?'in-r':'in-l');}
}
function rdDay(i){
  var S=D.sb;if(!S||i===R.day||i<0||i>=S.dates.length)return;
  var dir=i>R.day?1:-1;R.day=i;rdPill(i,S.dates.length,true);rdPaint(dir);
}
/* Swipe the list sideways to move a day. The selection pill follows the finger (transform only, passive listeners,
   no layout reads while moving: the width is read once at touchstart); the list gives a little with the drag. */
var RSW=null;
document.addEventListener('touchstart',function(e){
  var b=e.target&&e.target.closest&&e.target.closest('#rdBody');RSW=null;
  if(!b||!D.sb||e.touches.length!==1||e.target.closest('.mu-bk'))return;
  var t=e.touches[0];RSW={x:t.clientX,y:t.clientY,dx:0,lock:0,w:b.offsetWidth||360,b:b,sel:document.getElementById('rdSel')};
},{passive:true});
document.addEventListener('touchmove',function(e){
  var g=RSW;if(!g)return;
  var t=e.touches[0],dx=t.clientX-g.x,dy=t.clientY-g.y;
  if(!g.lock){if(Math.abs(dx)<8&&Math.abs(dy)<8)return;g.lock=Math.abs(dx)>Math.abs(dy)*1.3?1:-1;
    if(g.lock>0){if(g.sel)g.sel.classList.add('nt');g.b.classList.remove('in-r','in-l');g.b.classList.add('rd-drag');}}
  if(g.lock<0)return;
  var n=D.sb.dates.length,i=R.day,edge=(dx>0&&i===0)||(dx<0&&i===n-1);
  g.dx=edge?dx*0.25:dx;
  if(g.sel)g.sel.style.transform='translateX('+((i-g.dx/g.w)*100)+'%)';
  g.b.style.transform='translate3d('+(g.dx*0.3)+'px,0,0)';
},{passive:true});
function rdSwEnd(){
  var g=RSW;RSW=null;if(!g||g.lock<1)return;
  if(g.sel){void g.sel.offsetWidth;g.sel.classList.remove('nt');}
  g.b.classList.remove('rd-drag');g.b.style.transform='';
  var n=D.sb.dates.length,j=R.day+(g.dx<-50?1:(g.dx>50?-1:0));
  if(j!==R.day&&j>=0&&j<n)rdDay(j);else rdPill(R.day,n,true);
}
document.addEventListener('touchend',rdSwEnd,{passive:true});
document.addEventListener('touchcancel',rdSwEnd,{passive:true});
/* fresh live scores: repaint today in place, unless a score breakdown is open */
function rdLive(){
  var S=D.sb;if(!S||R.view!=='day'||R.day!==rdT(S))return;
  var b=document.getElementById('rdBody');if(!b||b.querySelector('.mu-bk'))return;
  b.innerHTML=rdBody(R.day,S);
}
function rdSeg(){
  var sg=document.getElementById('rosterSeg');if(!sg)return;
  if(!sg.firstChild)sg.innerHTML='<div class="pcseg rd-seg"><span class="th"></span><button type="button" data-rv="day">Lineup</button><button type="button" data-rv="table">All stats</button></div>';
  var p=sg.firstChild;p.classList.toggle('two',R.view==='table');
  $$('button',p).forEach(function(x){x.classList.toggle('on',x.getAttribute('data-rv')===R.view);});
}
function rosterRender(){
  rdSeg();
  var ctl=document.getElementById('rosterCtl'),box=$('#rosterTbl'),S=D.sb;
  if(ctl)ctl.style.display=R.view==='table'?'':'none';
  if(R.view==='day'&&S&&S.dates&&S.dates.length){
    if(R.day==null)R.day=rdNow(S);
    box.innerHTML=rdStrip(S)+'<div id="rdBody" class="rd-body"></div>';
    rdPill(R.day,S.dates.length,false);rdPaint(0);
    return;
  }
  if(R.view==='day'){box.innerHTML='<div class="rd-note">Your day-by-day lineup shows up after the next data refresh.</div>';return;}
  chips('#rosterPos',['All','F','D','G'],R.pos,function(v){R.pos=v;rosterRender();});
  var rows=D.mine.filter(function(p){return (R.pos==='All'||p.grp===R.pos)&&(!R.q||p.n.toLowerCase().indexOf(R.q)>=0);});
  box.innerHTML='<div class="rd-tbl">'+mkTable(rosterCols,rows)+'</div><div class="rd-note">PPG = points per game so far. Luck-adj = what he would average if puck luck evened out. Proj = ESPN\'s projection. Proj/gm = our projection, used for every suggestion. Games left = games left in this matchup week.</div>';
  wireSort(box);
}
document.addEventListener('click',function(e){
  var t=e.target;if(!t||!t.closest)return;
  var b=t.closest('[data-rv]');
  if(b){var v=b.getAttribute('data-rv');if(v!==R.view){R.view=v;try{localStorage.setItem('fh_rv',v);}catch(x){}rosterRender();swIn([$('#rosterTbl'),R.view==='table'?document.getElementById('rosterCtl'):null]);}return;}
  var d=t.closest('[data-rday]');if(d){rdDay(+d.getAttribute('data-rday'));return;}
  var r=t.closest('.rd-r[data-rid]');
  if(r&&!t.closest('.mu-nb,a.pl')){var p=ALL[r.getAttribute('data-rid')];if(p)modal(p);}
});

/* ---------- free agents ---------- */
var FA={pos:'Skaters',q:'',hide:true,games:false,n:50};
function faRender(){
  chips('#faPos',['Skaters','F','D','G'],FA.pos,function(v){FA.pos=v;faRender();});
  var rows=D.fas.filter(function(p){return (FA.pos==='Skaters'?p.grp!=='G':p.grp===FA.pos)&&(!FA.q||p.n.toLowerCase().indexOf(FA.q)>=0)&&(!FA.hide||!isInj(p))&&(!FA.games||(p.gl!=null?p.gl:p.g7)>0);});
  rows.sort(function(a,b){return b.out-a.out;});
  var total=rows.length;rows=rows.slice(0,FA.n);
  $('#faTbl').innerHTML=mkTable(faCols,rows)+'<div class="muted">Showing '+rows.length+' of '+total+'. Proj/gm = projected points per game (per start for goalies). vs your worst = that minus your weakest active player at the same position. Goalies are listed separately because a start is not comparable to a skater\'s game.</div>';
  wireSort($('#faTbl'));
}

/* ---------- trade lab ---------- */
function ownerTeam(id){return D.teams.filter(function(t){return t.players.some(function(x){return x.id===id;});})[0];}
function onBlock(p){var t=ownerTeam(p.id);return !!(t&&!t.me&&t.block&&t.block.indexOf(p.id)>=0);}
function listHtml(ps){
  if(!ps.length)return '';
  return '<div class="tl-lh">Pts/gm</div>'+ps.slice().sort(function(a,b){return b.out-a.out;}).map(function(p){
    var sub=esc(p.pos)+' &middot; '+esc(p.tm)+injChip(p);
    return '<label class="opt tl-row"><input type="checkbox" value="'+p.id+'"><span class="tl-av">'+avHtml(p.id,p.tm)+'</span><span class="tl-nm"><b>'+esc(p.n)+'</b><span>'+sub+(onBlock(p)?' <i class="tag">on block</i>':'')+'</span></span><span class="tl-pt">'+f(p.out)+'</span></label>';}).join('');
}
function theTeam(){var id=$('#tradeTeam').value;return D.teams.filter(function(t){return String(t.id)===id;})[0];}
function checked(sel){return $$(sel+' input:checked').map(function(c){return +c.value;});}
function tradeTeam(){var t=theTeam();$('#getList').innerHTML=t?listHtml(t.players):'';runTrade();}
function box(t,v){return '<div class="box"><div class="t">'+t+'</div><div class="v">'+v+'</div></div>';}
function delta(d){return '<span class="'+(d>0.5?'good':(d<-0.5?'bad':''))+'">'+sgn(d,1)+'</span>';}
function tlCount(){
  var g=checked('#giveList').length,r=checked('#getList').length;
  var a=$('#tlGn'),b=$('#tlRn');if(a)a.textContent=g?g:'';if(b)b.textContent=r?r:'';
  var rs=$('#tlReset');if(rs)rs.hidden=!(g||r);
}
function tlTile(name,b,a,d){
  var cls=d>0.5?'good':(d<-0.5?'bad':'');
  return '<div class="tl-tile"><div class="tl-k">'+name+'</div><div class="tl-v">'+f(a,1)+'</div><div class="tl-d '+cls+'">'+sgn(d,1)+' pts/wk</div><div class="tl-s">now '+f(b,1)+'</div></div>';
}
function tlNames(ids,list){
  var n=ids.map(function(id){var p=list.filter(function(x){return x.id===id;})[0];return p?shortName(p.n):'';}).filter(Boolean);
  return n.length?esc(n.join(', ')):'<span class="muted">nobody yet</span>';
}
function runTrade(){withROS(runTradeIn);}
/* Picking a player never moves the list under your finger (user, 2026-12-18: "when selecting a player, it moves the page
   abruptly slightly every time"). The result card above the lists grows or shrinks with each pick (the empty state, the
   read's lines, the roster note) and iPhone Safari has no scroll anchoring, so the row you tapped slid by 40-300 px.
   Re-anchor on the tapped row: whatever changes above it, it stays exactly where your finger left it. */
function tlPick(e){
  var row=e&&e.target&&e.target.closest?e.target.closest('.tl-row'):null,y0=row?row.getBoundingClientRect().top:0;
  runTrade();
  if(!row||!row.isConnected)return;
  var dy=row.getBoundingClientRect().top-y0;
  if(Math.abs(dy)>=0.5)window.scrollBy(0,dy);
}
function runTradeIn(){
  var t=theTeam(),out=$('#tradeOut');
  var give=checked('#giveList'),get=checked('#getList');
  tlCount();
  if(!t||(!give.length&&!get.length)){out.innerHTML='<div class="tl-empty"><i>'+SF.swap+'</i><b>Build a trade</b><span>Pick players below on each side and the effect on both lineups shows up here.</span></div>';return;}
  var mine=D.mine,theirs=t.players;
  var G0=mine.filter(function(p){return give.indexOf(p.id)>=0;}),R0=theirs.filter(function(p){return get.indexOf(p.id)>=0;});
  var myAfter=mine.filter(function(p){return give.indexOf(p.id)<0;}).concat(theirs.filter(function(p){return get.indexOf(p.id)>=0;}));
  var thAfter=theirs.filter(function(p){return get.indexOf(p.id)<0;}).concat(mine.filter(function(p){return give.indexOf(p.id)>=0;}));
  var b1=lineupWithFA(mine,1),a1=lineupWithFA(myAfter,1+Math.max(0,give.length-get.length)),b2=lineupWithFA(theirs,1),a2=lineupWithFA(thAfter,1+Math.max(0,get.length-give.length));
  var d1=a1-b1,d2=a2-b2,v,vc;
  /* playoffs window: judge on the next 4 weeks plus the playoff weeks (poTrade) */
  var po=poOn()?withPO(function(){return [lineupWithFA(myAfter,1+Math.max(0,give.length-get.length))-lineupWithFA(mine,1),lineupWithFA(thAfter,1+Math.max(0,get.length-give.length))-lineupWithFA(theirs,1)];}):null;
  var c1=po?d1+po[0]:d1,c2=po?d2+po[1]:d2,k=po?1:0.5,u=po?'pts/week (rest of the season and playoffs together)':'pts/week';
  if(c1>k&&c2>k){v='Win-win: it helps both lineups, so they might accept.';vc='ok';}
  else if(c1>k&&c2<=-3*k){v='Lopsided in your favor: they would lose about '+f(-c2,1)+' '+u+'. Expect a no unless they badly need what you send.';vc='wn';}
  else if(c1>k&&c2>=-k){v='Helps you and is about even for them, so they might accept.';vc='ok';}
  else if(c1>k){v='Helps you but costs them about '+f(-c2,1)+' '+u+', so they may decline.';vc='wn';}
  else if(c1<=-3*k&&c2>k){v='Lopsided against you: you would lose about '+f(-c1,1)+' '+u+'. Don\'t do this one.';vc='bd';}
  else if(c1<=k&&c2>k){v='Helps them more than you. You would lose about '+f(Math.max(0,-c1),1)+' '+u+'.';vc='bd';}
  else{v='Little change for either side.';vc='gy';}
  var cap=rosCap(),size=myAfter.filter(function(p){return p.slot!=='IR';}).length,note='';
  if(size>cap)note='<div class="tl-note warn">You would have '+size+' players and need to drop '+(size-cap)+'.</div>';
  else if(size<cap)note='<div class="tl-note">You would have '+(cap-size)+' open roster spot'+(cap-size===1?'':'s')+(wkly()?'':(cap-size===1?', counted':', the first counted')+' as a streaming spot worth about '+f(streamVal(),1)+' pts/wk'+(cap-size>1?', the rest as free agents at the 80% of their projection pickups really score':''))+'.</div>';
  out.innerHTML='<div class="tl-res">'+tlTile('You',b1,a1,d1)+tlTile(esc(t.name),b2,a2,d2)+'</div>'
    +(po?'<div class="tl-po"><span>In your playoffs</span>You '+delta(po[0])+' &middot; '+esc(t.name)+' '+delta(po[1])+' <span class="muted">pts/wk</span></div>':'')
    +(lvNow()==='scout'?twPane(G0,R0)
      :tlRead(t,give,get,mine,theirs,b1,a1,myAfter,1+Math.max(0,give.length-get.length),c1,c2,k,u)
       +(twChart(G0,R0)||twTable(G0,R0)?'<details class="tl-how tl-wk"><summary>Week by week and side by side</summary>'+twPane(G0,R0)+'</details>':''))
    +'<div class="tl-sum"><div><span>You give</span>'+tlNames(give,mine)+'</div><div><span>You get</span>'+tlNames(get,theirs)+'</div></div>'+note
    +'<details class="tl-how"><summary>How this is calculated</summary><div class="muted">Points per week over the rest of the season: each player\'s projected points per game times his team\'s games, using each team\'s best lineup (9 F, 5 D, 1 UTIL, 2 G). Goalies count only the share of games they are expected to start. An injured player counts from his expected return in ESPN (plus a couple of days, since those dates slip), and only out-for-the-season counts as zero. Bench skaters count too, for the 85% of their games that land in an open lineup spot. A roster spot a trade opens counts as a streaming spot: a typical free agent with a game, about 4 games a week, at the 70% of his projection streamers really score (about '+f(streamVal(),1)+' pts/wk). A second open spot holds a typical free agent. '+(D.dyn?'In your '+D.dyn.kind+' league each player\'s next '+(D.dyn.kind==='keeper'?'season':'seasons')+' count too, from his age and draft pick: young players rise, players past 30 fade. ':'')+'It does not know what a manager actually needs, so treat it as a starting point.</div></details>';
}
/* ---------- Ryft's read (user, 2026-12-16: "make Ryft like a personal assistant... personally advising trades, and giving
   insight to free agent adds", picked "B, then A"). The advice in an advisor's voice: one verdict, how sure, the 2-3 reasons
   that decide it (each from the same math as the numbers above it), and the one thing that would change the call. Written
   from the app's own numbers, never an AI. Shared by the Trade lab and every add (rrCard). */
function rrRet(p){var d=new Date(isoMs(p.ret));return RET_MO[d.getUTCMonth()]+'\u00a0'+d.getUTCDate();}
function rrConf(x,k){x=Math.abs(x);return x>=4*k?'Clear call':(x>=2*k?'Fairly sure':'Close call');}
function rrCard(o){
  /* o: {v: verdict, cls: good|bad|even, pill, conf, why: [[tone, bold, line]], risk: [bold, line]} */
  var h='<div class="rr rr-'+(o.cls||'even')+'"><div class="rr-h"><span class="rr-ic">'+RR_IC+'</span><span>Ryft&rsquo;s read</span>'+(o.conf?'<em>'+esc(o.conf)+'</em>':'')+'</div>';
  if(o.v)h+='<div class="rr-v">'+esc(o.v)+'</div>';
  if(o.pill)h+='<div class="rr-p">'+o.pill+'</div>';
  (o.why||[]).forEach(function(w){h+='<div class="rr-l"><i class="rr-d '+(w[0]||'g')+'"></i><div><b>'+esc(w[1])+'</b>'+(w[2]?'<span>'+esc(w[2])+'</span>':'')+'</div></div>';});
  if(o.risk)h+='<div class="rr-l rr-r"><i class="rr-d o"></i><div><b>What would change my mind</b><span>'+esc(o.risk)+'</span></div></div>';
  if(o.ft)h+='<div class="rr-ft">'+o.ft+'</div>';
  return h+'</div>';
}
/* Ryft the assistant's own mark (user, 2026-12-18: not the app icon, "another premium personal assistant logo"; picked the
   logo's R, flat, in the round ice Halo). The R is traced from the app icon's R; .rr-ic draws the orb and its light trail. */
var RR_IC='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M 3.28 4.65 C 3.26 4.68, 3.25 4.67, 3.73 4.91 C 4.33 5.21, 4.94 5.59, 5.67 6.13 C 7.83 7.74, 8.08 7.92, 8.25 8.02 L 8.38 8.11 12.95 8.13 C 16.16 8.14, 17.59 8.16, 17.73 8.19 C 18.88 8.38, 19.36 9.8, 18.53 10.59 C 18.08 11.02, 18.44 10.99, 13.57 10.99 C 8.46 10.99, 8.46 10.99, 7.48 11.31 C 6.25 11.72, 5.48 12.34, 4.14 14 C 4.04 14.12, 3.86 14.34, 3.75 14.48 C 3.63 14.63, 3.29 15.06, 2.98 15.46 C 2.47 16.1, 2.29 16.34, 1.71 17.07 C 1.6 17.2, 1.36 17.51, 1.17 17.77 C 0.97 18.02, 0.67 18.42, 0.48 18.66 C 0.05 19.23, -0.01 19.31, 0.01 19.35 C 0.04 19.39, 6.51 19.4, 6.59 19.37 C 6.65 19.34, 6.81 19.15, 8.67 16.86 C 10.6 14.48, 11.11 13.95, 11.76 13.6 C 12.13 13.4, 12.43 13.32, 12.82 13.3 L 13.16 13.28 13.45 13.55 C 13.61 13.69, 14.01 14.1, 14.34 14.45 C 14.67 14.8, 15.05 15.21, 15.18 15.35 C 15.32 15.5, 15.56 15.76, 15.73 15.94 C 15.89 16.12, 16.27 16.53, 16.57 16.86 C 16.87 17.19, 17.47 17.84, 17.89 18.31 C 18.32 18.77, 18.7 19.2, 18.76 19.25 L 18.86 19.35 21.4 19.35 C 22.81 19.35, 23.97 19.34, 23.99 19.33 C 24.02 19.31, 23.28 18.56, 21.77 17.04 C 20.52 15.8, 19.49 14.76, 19.47 14.73 C 19.42 14.64, 19.49 14.59, 19.82 14.51 C 21.13 14.18, 22.2 12.96, 22.61 11.32 C 23.17 9.15, 22.28 6.95, 20.32 5.62 C 19.5 5.07, 18.57 4.73, 17.59 4.65 C 17.17 4.61, 3.3 4.61, 3.28 4.65"/></svg>';
function tlRead(t,give,get,mine,theirs,b1,a1,myAfter,kA,c1,c2,k,u){
  var G=give.map(function(id){return mine.filter(function(p){return p.id===id;})[0];}).filter(Boolean),
      R=get.map(function(id){return theirs.filter(function(p){return p.id===id;})[0];}).filter(Boolean),why=[],risk='';
  var v,cls,extra=Math.abs(give.length-get.length),need=k*(1+extra),conf=rrConf(c1,k);
  var gHave=mine.filter(function(p){return p.grp==='G'&&give.indexOf(p.id)<0&&plays(p);}).length+R.filter(function(p){return p.grp==='G';}).length,
      gSlots=+((D.rules&&D.rules.lineup&&D.rules.lineup.G)||2),gHole=G.some(function(p){return p.grp==='G';})&&gHave<gSlots;
  /* "I'd take it" only when the edge is clear (never a close call), big enough for an uneven deal (each extra player
     you send or take adds k to the bar, like the Trade finder's), and it leaves no goalie hole the math fills with a free
     agent (user, 2026-12-16: 5 of his best for MacKinnon read "I'd take it · Close call"; he wouldn't add a goalie). */
  if(c1>=need&&conf!=='Close call'){
    if(gHole){v='Only if you’ll add a goalie';cls='even';}
    else{v=c2<-3*k?'Great, if they say yes':'I’d take it';cls='good';}
  }
  else if(c1<-k){v=c2>k?'Ask for more':'I’d pass';cls='bad';}
  else if(c1>k&&extra){v='Not enough for '+give.length+'-for-'+get.length;cls='bad';}
  else{v=c1>k?'Too close to bother':'It’s a wash';cls='even';}
  var wk=u==='pts/week'?' a week':' a week, with playoffs';
  /* what each player is worth to YOUR lineup, against a free agent in his spot: in, on your lineup after the deal; out, on
     today's. In a 1-for-1 the two lines add up to the deal's total exactly. */
  /* An even trade (1-for-1, 2-for-2) opens no roster spot, so measuring each player against an empty, streamed spot read
     "Losing Carlsson frees a spot worth 3.9 a week more" when nothing is freed (user, 2026-12-17: "I just don't really
     understand how he's only losing and I'm only gaining points"). There each player is measured against the other
     side instead: what he adds to your roster as it is now (in) and what your lineup loses without him once the
     players you get are in (out), so in a 1-for-1 the two lines still add up to the deal's total exactly. */
  var even=G.length===R.length,mid=even?lineupWithFA(mine.concat(R),1):0;
  var ins=R.map(function(p){return {p:p,d:even?mid-lineupWithFA(mine.concat(R.filter(function(x){return x.id!==p.id;})),1):a1-lineupWithFA(myAfter.filter(function(x){return x.id!==p.id;}),kA+1)};}),
      outs=G.map(function(p){return {p:p,d:even?lineupWithFA(myAfter.concat([p]),1)-a1:b1-lineupWithFA(mine.filter(function(x){return x.id!==p.id;}),2)};});
  ins.sort(function(a,b){return b.d-a.d;});outs.sort(function(a,b){return b.d-a.d;});
  var gLeft=mine.filter(function(p){return p.grp==='G'&&give.indexOf(p.id)<0&&p.slot!=='IR'&&!isInj(p);}).concat(R.filter(function(p){return p.grp==='G';}));
  var A=[],B=[];
  ins.slice(0,2).forEach(function(x){var p=x.p,r=ltRole(p),L=luckTag(p,false),rd=retDays(p);
    var line=[f(p.out,1)+' a game'+(r?', '+r:'')];
    if(rd!=null&&rd>0)line.push('out now, counted from about '+rrRet(p));
    if(L&&!L.good)line.push('running hot, so this already expects him to cool off');
    if(L&&L.good)line.push('running cold, so he should pick up');
    A.push([x.d>0.3?'g':'n',shortName(p.n)+(x.d>0.3?' adds about '+f(x.d,1)+wk:' barely changes your lineup'),line.join('; ')+'.']);});
  outs.slice(0,2).forEach(function(x){var p=x.p;
    if(p.grp==='G'&&gLeft.length>=2){B.push(['g','Your goalies still cover both spots',gLeft.slice(0,2).map(function(g){return shortName(g.n);}).join(' and ')+' start most nights, so losing '+shortName(p.n)+(x.d<-0.3?' frees a spot worth about '+f(-x.d,1)+wk+' more to you as a streaming spot.':(x.d<0.3?' costs you almost nothing.':' costs about '+f(x.d,1)+wk+'.'))]);return;}
    var L=luckTag(p,true);
    B.push([x.d>1.5*k?'o':'g','Losing '+shortName(p.n)+(x.d<-0.3?' frees a spot worth '+f(-x.d,1)+wk+' more':(x.d<0.3?' costs almost nothing':' costs about '+f(x.d,1)+wk)),(L?L.w+': '+L.why:(p.grp==='G'?'You’d be down to '+gLeft.length+' healthy goalie'+(gLeft.length===1?'':'s')+'.':f(p.out,1)+' a game for you now.'))]);});
  /* will they say yes: the same cut-offs as the verdict the lab always gave */
  var C=c1>k?[c2>=-k?'g':'o',c2>k?'Helps them too':(c2>=-k?'About even for them':'They’d lose about '+f(-c2,1)+wk),c2>=-k?'So they might say yes.':'Expect a no unless they badly need what you send.']:null;
  why=[A[0],B[0],C].concat(A.slice(1),B.slice(1)).filter(Boolean).slice(0,3);
  /* the one thing that would flip it */
  var inj=ins.filter(function(x){var d=retDays(x.p);return d!=null&&d>0;})[0];
  if(extra>=2&&c1>-k)risk='Sending '+Math.max(give.length,get.length)+' players for '+Math.min(give.length,get.length)+' leaves the spots to free agents, and one injury on the thin side costs more than this edge.';
  else if(G.some(function(p){return p.grp==='G';})&&gLeft.length<=2&&c1>-k)risk='If '+(gLeft[0]?shortName(gLeft[0].n):'your starter')+' gets hurt, you’re a goalie short. Ask for a backup goalie back, or keep a third one.';
  else if(inj)risk='If '+shortName(inj.p.n)+'’s return slips past '+rrRet(inj.p)+', the edge shrinks.';
  else if(Math.abs(c1)<2*k&&c1>k)risk='It’s close enough that one hot or cold month flips it.';
  return rrCard({v:v,cls:cls,conf:conf,why:why,risk:risk});
}
/* ---------- Trade lab, week by week (help levels, 2026-12-18; mockup: /mnt/project-files/screens/help-levels-app/).
   Scout ("the diehards that dont want ryft to do everything for them that includes more charts and detailed info") gets,
   in place of Ryft's read, both sides charted week by week to the end of the playoffs and the numbers that decide a
   trade side by side. No verdict. Coach and Autopilot keep Ryft's read on top and get the same pane one tap down.
   A week's points = his projected points a game (the lab's own number, dynasty-blended where it applies) x his team's
   games that week (D.gwk, from the NHL schedule) x the share of the week he is back from injury (ESPN's return date plus
   RET_SLIP, as availFrac). Goalies x their start share. Raw player points, not lineup effect: that is the tiles above. */
function twAvail(p,d0){
  if(!p||!p.inj||p.inj==='ACTIVE'||(BAD.indexOf(p.inj)<0&&p.slot!=='IR'))return 1;
  if(p.ret==='season')return 0;
  var n=retDays(p);if(n==null||n<=0)n=RET_GUESS[p.inj]||7;
  var back=isoMs(nyIso())+(n+RET_SLIP)*864e5,s0=isoMs(d0),e0=s0+7*864e5;
  return Math.max(0,Math.min(1,(e0-back)/(e0-s0)));
}
function twPts(p,i){var G=D.gwk,g=((G&&G.t[p.tm])||[])[i]||0;if(!g)return 0;return dynPg(p)*g*twAvail(p,G.w[i][1])*(p.grp==='G'?(p.sp||0.5):1);}
function twSide(ps){var G=D.gwk;return G.w.map(function(w,i){return ps.reduce(function(a,p){return a+twPts(p,i);},0);});}
function twDay(iso){var d=new Date(isoMs(iso));return RET_MO[d.getUTCMonth()]+'\u00a0'+d.getUTCDate();}
function twName(ps,w){return ps.length===1?shortName(ps[0].n):(ps.length?(w+' ('+ps.length+')'):w);}
function twChart(G0,R0){
  var G=D.gwk;if(!G||!G.w||G.w.length<3||!(G0.length||R0.length))return '';
  var a=twSide(G0),b=twSide(R0),n=a.length,W=320,H=104;
  var all=a.concat(b),hi=Math.max.apply(null,all),lo=Math.min.apply(null,all),pad=Math.max((hi-lo)*.14,.6);
  hi+=pad;lo=Math.max(0,lo-pad);if(hi-lo<1)hi=lo+1;
  var X=function(i){return n>1?i*W/(n-1):W/2;},Y=function(v){return H-(v-lo)/(hi-lo)*H;};
  var line=function(v){return v.map(function(y,i){return X(i).toFixed(1)+','+Y(y).toFixed(1);}).join(' ');};
  var p0=-1;G.w.forEach(function(w,i){if(w[2]&&p0<0)p0=i;});
  var band=p0>=0?'<rect class="tw-po" x="'+(X(p0)-(p0?W/(n-1)/2:0)).toFixed(1)+'" y="0" width="'+(W-X(p0)+(p0?W/(n-1)/2:0)).toFixed(1)+'" height="'+H+'"/>':'';
  var reg=p0>=0?p0:n,sa=0,sb=0,ahead=0;for(var i=0;i<n;i++){sa+=a[i];sb+=b[i];if(i<reg&&b[i]>a[i]+.05)ahead++;}
  var gap=sb-sa,one=function(v){return f(v,1);},gs=(gap<0?'\u2212':'+')+f(Math.abs(gap),1);
  var V=G.w.map(function(w,i){return ['Week '+w[0]+(w[2]?' \u00b7 playoffs':''),twDay(w[1]),one(a[i]),one(b[i]),+(Y(a[i])/H*100).toFixed(1),+(Y(b[i])/H*100).toFixed(1)];});
  var mid=Math.floor((n-1)/2),gn=twName(G0,'You give'),rn=twName(R0,'You get');
  return '<div class="tw-c" data-v="'+esc(JSON.stringify(V))+'">'
    +'<div class="tw-top"><span class="tw-big" data-t="'+gs+'">'+gs+'</span>'
    +'<span class="tw-k" data-t="pts to you">pts to you</span>'
    +'<span class="tw-pill">'+(R0.length&&G0.length?esc(R0.length===1?String(R0[0].n).split(' ').slice(-1)[0]:'Your side')+' ahead in '+ahead+' of '+reg:'')+'</span></div>'
    +'<div class="tw-ch"><svg viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" aria-hidden="true">'+band
    +(p0>=0?'<text class="tw-pot" x="'+(W-4)+'" y="12" text-anchor="end">PLAYOFFS</text>':'')
    +'<polyline class="tw-ln tw-a" points="'+line(a)+'"/><polyline class="tw-ln tw-b" points="'+line(b)+'"/></svg>'
    +'<i class="tw-cur" hidden></i><i class="tw-dot tw-da" hidden></i><i class="tw-dot tw-db" hidden></i></div>'
    +'<div class="ds-ax"><span>Wk '+G.w[0][0]+'</span><span>Wk '+G.w[mid][0]+'</span><span>Wk '+G.w[n-1][0]+'</span></div>'
    +'<div class="ds-lg tw-lg"><span><i class="tw-ka"></i>'+esc(gn)+' <b>'+one(sa)+'</b></span><span><i class="tw-kb"></i>'+esc(rn)+' <b>'+one(sb)+'</b></span></div></div>';
}
/* the numbers that decide a trade, one column per player (two a side at most, the best two by projection) */
function twTable(G0,R0){
  var G=D.gwk,sortP=function(x){return x.slice().sort(function(a,b){return (b.out||0)-(a.out||0);}).slice(0,2);};
  var cols=sortP(G0).map(function(p){return [p,0];}).concat(sortP(R0).map(function(p){return [p,1];}));if(!cols.length)return '';
  var sum=function(p,po){if(!G||!G.t[p.tm])return null;var t=0;G.w.forEach(function(w,i){if(!!w[2]===po)t+=G.t[p.tm][i]||0;});return t;};
  var any=cols.some(function(c){return c[0].grp!=='G';}),gk=cols.some(function(c){return c[0].grp==='G';});
  var R=[
    [gk&&!any?'Pts a start, season':(gk?'Pts a game or start':'Pts a game, season'),function(p){return p.gp?f(p.ppg,1):null;}],
    ['Last 15 days',function(p){return p.rec!=null&&(p.rgp||0)>=2?f(p.rec,1):null;},function(p){return p.rec!=null&&p.ppg!=null&&(p.rgp||0)>=2?p.rec-p.ppg:null;}],
    ['Projected a game',function(p){return f(dynPg(p),1);}],
    ['Games left',function(p){var g=sum(p,false);return g!=null?String(g):(D.gros&&D.gros[p.tm]!=null?String(D.gros[p.tm]):null);}],
    ['Playoff-week games',function(p){var g=sum(p,true);return g?String(g):null;}]];
  if(any)R=R.concat([
    ['Ice time',function(p){return p.toi!=null&&p.grp!=='G'?dsMmss(p.toi):null;}],
    ['Ice time trend',function(p){return p.tr!=null&&p.grp!=='G'?(p.tr>=0?'+':'\u2212')+dsMmss(p.tr):null;},function(p){return p.grp!=='G'&&p.tr!=null&&Math.abs(p.tr)>=.5?p.tr:null;}],
    ['PP share',function(p){return p.pps!=null?f(p.pps*100,0)+'%':null;}],
    ['Shots a game',function(p){return p.gp&&p.sog!=null&&p.grp!=='G'?f(p.sog/p.gp,1):null;}],
    ['Goals vs expected',function(p){return p.gx!=null?sgn(p.gx,1):null;}]]);
  if(gk)R=R.concat([
    ['Save %',function(p){return p.svp!=null?svTxt(p.svp):null;}],
    ['Saved vs expected',function(p){return p.gsax!=null?sgn(p.gsax,1):null;}],
    ['Start share',function(p){return p.grp==='G'&&p.sp!=null?Math.round(p.sp*100)+'%':null;}]]);
  R.push(['Owned in ESPN',function(p){return p.own!=null?Math.round(p.own)+'%':null;}]);
  var cw=cols.length<=2?'25%':(cols.length===3?'20%':'17%');
  var h='<table class="tw-t"><thead><tr><th></th>'+cols.map(function(c){
    return '<th class="'+(c[1]?'b':'a')+'" style="width:'+cw+'"><span>'+(c[1]?'Get':'Give')+'</span>'+esc(String(c[0].n||'').split(' ').slice(-1)[0])+'</th>';}).join('')+'</tr></thead><tbody>';
  R.forEach(function(r){var v=cols.map(function(c){return r[1](c[0]);});if(v.every(function(x){return x==null;}))return;
    h+='<tr><td>'+r[0]+'</td>'+v.map(function(x,i){var t=r[2]?r[2](cols[i][0]):null;
      return '<td'+(t!=null&&Math.abs(t)>=.3?' class="'+(t>0?'up':'dn')+'"':'')+'>'+(x==null?'\u2013':esc(x))+'</td>';}).join('')+'</tr>';});
  var more=Math.max(0,G0.length-2)+Math.max(0,R0.length-2);
  return h+'</tbody></table>'+(more?'<div class="ds-note">The two best on each side by projection. '+more+' more in the chart.</div>':'');
}
function twPane(G0,R0){
  var c=twChart(G0,R0),t=twTable(G0,R0);if(!c&&!t)return '';
  return '<div class="tw">'+(c?'<div class="tw-h">Week by week</div>'+c:'')+(t?'<div class="tw-h">Side by side</div>'+t:'')+'</div>';
}
/* touch and slide on the chart: that week's two numbers in the header, a tick and a dot on each line */
document.addEventListener('pointerdown',function(e){
  var ch=e.target&&e.target.closest&&e.target.closest('.tw-ch');if(!ch)return;
  var c=ch.parentNode,V;try{V=JSON.parse(c.getAttribute('data-v')||'[]');}catch(x){return;}if(!V.length)return;
  var big=c.querySelector('.tw-big'),k=c.querySelector('.tw-k'),pill=c.querySelector('.tw-pill'),cur=ch.querySelector('.tw-cur'),
      da=ch.querySelector('.tw-da'),db=ch.querySelector('.tw-db'),last=-1;
  var show=function(x){var b=ch.getBoundingClientRect();if(!b.width)return;
    var i=Math.max(0,Math.min(V.length-1,Math.round((x-b.left)/b.width*(V.length-1))));if(i===last)return;last=i;
    var v=V[i],px=V.length>1?i/(V.length-1)*100:50;
    cur.hidden=da.hidden=db.hidden=false;cur.style.left=da.style.left=db.style.left=px+'%';da.style.top=v[4]+'%';db.style.top=v[5]+'%';
    big.innerHTML='<em class="tw-va">'+v[2]+'</em><i>\u2013</i><em class="tw-vb">'+v[3]+'</em>';k.textContent=v[0]+' \u00b7 '+v[1];if(pill)pill.style.visibility='hidden';
    if(typeof hap==='function')hap('sel');};
  var end=function(){cur.hidden=da.hidden=db.hidden=true;big.textContent=big.getAttribute('data-t');k.textContent=k.getAttribute('data-t');if(pill)pill.style.visibility='';
    ['pointermove','pointerup','pointercancel','pointerleave'].forEach(function(t,j){ch.removeEventListener(t,j?end:mv);});};
  var mv=function(ev){show(ev.clientX);};
  show(e.clientX);ch.addEventListener('pointermove',mv);['pointerup','pointercancel','pointerleave'].forEach(function(t){ch.addEventListener(t,end);});
});
/* ---------- trading block + trade finder ---------- */
var TF={id:null,q:'',team:'',mode:'p'};
function pl2(p){return '<a class="pl" data-id="'+p.id+'">'+esc(p.n)+'</a> <span class="muted">'+esc(p.pos)+'</span>';}
/* matchup-sheet style rows (2026-12-13): the whole row finds offers; pts/game and games sit in two columns
   labeled once per team, instead of a sentence and a big gray button */
function blockRender(){
  var h='',n=0,g28=!!D.g28;
  D.teams.forEach(function(t){
    if(t.me||!t.block||!t.block.length)return;
    var ps=t.players.filter(function(p){return t.block.indexOf(p.id)>=0;});
    if(!ps.length)return;
    n+=ps.length;
    h+='<div class="tfh tb-h"><span>'+esc(t.name)+'</span><span class="tb-c">Pts/gm</span><span class="tb-c tb-g">Gms</span></div><div class="listbox tl-list">';
    ps.sort(function(a,b){return b.out-a.out;}).forEach(function(p){
      var gm=(D.g28&&D.g28[p.tm]!=null)?D.g28[p.tm]:p.g7;
      h+='<button type="button" class="tl-row tf-hit tb-r" data-tf="'+p.id+'"><span class="tl-av">'+avHtml(p.id,p.tm)+'</span>'
        +'<span class="tl-nm"><b>'+esc(p.n)+'</b><span>'+esc(p.pos)+' &middot; '+esc(p.tm)+' &middot; <em class="tb-go">Find offers</em></span></span>'
        +'<b class="tb-v">'+f(p.out)+'</b><span class="tb-v tb-g">'+(gm==null?'&ndash;':gm)+'</span><span class="tf-chev"></span></button>';});
    h+='</div>';
  });
  if(!n)h=emHero('swap','Quiet on the trading block','Nobody in your league has listed a player. They show up here the moment someone does.','gy');
  else h+='<div class="rd-note" style="padding:10px 2px 0">Players other managers marked as available in '+pfN()+'. Gms = games in the next '+(g28?'4 weeks':'7 days')+'. Tap one to see trades that help you without hurting them.</div>';
  $('#blockOut').innerHTML=h;
}
var BC={};
function lineupBase(key,players){if(BC[key]==null)BC[key]=lineupWithFA(players,1);return BC[key];}
function okP(p){return p.slot!=='IR'&&!isInj(p);}
function topFA(){
  if(BC.fa)return BC.fa;var o=[];
  ['F','D','G'].forEach(function(g){o=o.concat(D.fas.filter(function(p){return p.grp===g&&!isInj(p);}).sort(function(a,b){return val(b)-val(a);}).slice(0,4));});
  return BC.fa=o;
}
/* what a team can really put in a roster spot a trade empties: a mid-pack free agent (ranks 6-9 at each position),
   not the very best one again. The best free agent is the one pickup both sides already get. */
function repFA(){
  if(BC.rep)return BC.rep;var o=[];
  ['F','D','G'].forEach(function(g){o=o.concat(D.fas.filter(function(p){return p.grp===g&&!isInj(p);}).sort(function(a,b){return val(b)-val(a);}).slice(5,9));});
  return BC.rep=o;
}
/* best lineup after picking up to k free agents (one for a normal add/drop, more when a trade frees roster spots).
   Both sides of every comparison get the same first pickup, so a trade never gets credit for a pickup you could make
   anyway. Every extra spot a trade empties is filled at replacement level (repFA), so a 4-for-1 can't be backfilled
   with the four best free agents for free (user, 2026-12-07: Kaprizov + 3 starters for Vasilevskiy showed as -0.9).
   No goalie is picked up while a team still has a goalie for each G spot: "I probably wouldnt pick up another goalie".
   Then the whole roster counts, not just the best lineup (rosterExtra). */
/* A free agent picked up to fill a spot is chosen because his projection is the highest left, so he scores below it
   (winner's curse): backtest on 7 weeks of real points (proj-data, tools/fa_real_check.py), free
   agents ranked 1-9 at F and D by projection scored 0.77-0.81 of it over the next 4 weeks, while rostered players
   scored 1.01. So a pickup counts at FA_REAL of his projection (user, 2026-12-16: 5 of his best players for an injured
   MacKinnon showed +0.8 a week, because four empty spots were refilled with free agents at full projection). */
var FA_REAL=0.8;
function faReal(f){if(f.fa)return f;var c=BC.fr||(BC.fr={});if(c[f.id]&&c[f.id].src===f)return c[f.id].o;var o={};c[f.id]={src:f,o:o};for(var x in f)o[x]=f[x];o.out=(f.out||0)*FA_REAL;if(f.dv!=null)o.dv=f.dv*FA_REAL;o.fa=1;return o;}
function lineupWithFA(ps,k){
  var cur=ps.slice(),best=lineup(cur),used={};
  for(var n=0;n<k;n++){
    var top=null,tv=best;
    var gN=cur.filter(function(p){return p.grp==='G'&&plays(p);}).length;
    (n?repFA():topFA()).forEach(function(f0){if(used[f0.id]||(f0.grp==='G'&&gN>=2))return;var f=faReal(f0),v=lineup(cur.concat([f]));if(v>tv+0.01){tv=v;top=f;}});
    if(!top)break;used[top.id]=1;cur.push(top);best=tv;
  }
  return best+rosterExtra(cur);
}
/* Daily leagues: bench skaters and an open roster spot score too (2-for-1 work, 2026-12-16). The best lineup alone
   (lineup) gives a bench skater and an empty spot nothing, but with only ~half the league playing on a given night a
   bench skater's games mostly land in an empty lineup spot, and an empty roster spot can be streamed: a free agent
   with a game that night. Backtest on 7 past weeks of real points (12 teams of 13 F + 7 D drafted by ESPN ownership):
   - skaters 16-20 on a roster got into the lineup for 90/87/80/81/78% of their games (BENCH_FIT 0.85);
   - one open spot streamed with 1-2 adds a week filled 3.3-4.1 games and scored 3.0-3.3 real points a week (5.3-5.4
     with 3+ adds), about 1.0 a game, while a typical free agent projects ~1.45: the one picked each night is the one
     whose projection runs highest. So a streamed spot = STREAM_G games x a typical free agent's points a game x
     STREAM_REAL (about 4 a week, the middle of 2 and 3 adds). Only one spot is streamed (the weekly add limit); any other open spot holds a typical free
     agent on the bench. A roster over the limit drops its lowest bench skaters. Weekly-lineup leagues: no change,
     a bench player doesn't play there. */
var BENCH_FIT=0.85,STREAM_G=4,STREAM_REAL=0.7;
function rosCap(){var R=D.rules||{},L=R.lineup;if(!L||R.bench==null)return 22;var n=0;for(var k in L)n+=+L[k]||0;return n+(+R.bench||0);}
function lineupIds(players){var o={};lnPick(players).forEach(function(e){o[e.p.id]=1;});return o;}
function repPg(){var r=repFA().filter(function(f){return f.grp!=='G';});return r.length?r.reduce(function(a,f){return a+dynPg(f);},0)/r.length:0;}
function streamVal(){return STREAM_G*repPg()*STREAM_REAL;}
function rosterExtra(cur){
  if(wkly())return 0;
  var inL=lineupIds(cur),held=cur.filter(function(p){return p.slot!=='IR';}),open=rosCap()-held.length;
  var bench=held.filter(function(p){return !inL[p.id]&&p.grp!=='G'&&plays(p);}).map(val).sort(function(a,b){return b-a;});
  if(open<0)bench=bench.slice(0,Math.max(0,bench.length+open));   /* over the limit: the lowest bench skaters go */
  /* A player in an IR slot who comes back (trade views count him from his return, availFrac) and isn't in the best
     lineup still scores like any bench skater. Leaving him out counted him at full value in the lineup and zero one
     place lower, so a trade that moved him up into the lineup was credited with points you already have (user,
     2026-12-17: Carlsson for Heiskanen read +5.1 a week because Robert Thomas, back from IR, took Carlsson's spot;
     about +1 without it). */
  bench=bench.concat(cur.filter(function(p){return p.slot==='IR'&&!inL[p.id]&&p.grp!=='G'&&plays(p);}).map(val));
  var v=BENCH_FIT*bench.reduce(function(a,b){return a+b;},0);
  if(open>0){var rl=FA_REAL*(repLv('F')+repLv('D'))/2;v+=streamVal()+(open-1)*BENCH_FIT*rl;}
  return v;
}
function swapEval(give,thTeam,get){
  var mine=D.mine,theirs=thTeam.players;
  var gi=give.map(function(p){return p.id;}),ge=get.map(function(p){return p.id;});
  var myAfter=mine.filter(function(p){return gi.indexOf(p.id)<0;}).concat(get);
  var thAfter=theirs.filter(function(p){return ge.indexOf(p.id)<0;}).concat(give);
  return {give:give,get:get,team:thTeam,
    d1:lineupWithFA(myAfter,1+Math.max(0,give.length-get.length))-lineupBase('me',mine),
    d2:lineupWithFA(thAfter,1+Math.max(0,get.length-give.length))-lineupBase('t'+thTeam.id,theirs)};
}
var BCP={};
function withPO(fn){var b=BC,m=VMODE;BC=BCP;VMODE='po';try{return fn();}finally{VMODE=m;BC=b;}}
/* trades are judged on the rest of the regular season (D.gros), not the next 4 weeks: a deal lasts all year */
var BCR={};
function withROS(fn){if(!D.gros)return fn();var b=BC,m=VMODE;BC=BCR;VMODE='ros';try{return fn();}finally{VMODE=m;BC=b;}}
function poOn(){return typeof poShow==='function'&&poShow(D.playoffs);}
/* in the playoffs window a deal counts its playoff weeks as much as the next 4 weeks: c = weekly + playoff-week change */
function poTrade(r){
  if(!poOn()){r.c1=r.d1;r.c2=r.d2;return r;}
  var q=withPO(function(){return swapEval(r.give,r.team,r.get);});
  r.p1=q.d1;r.p2=q.d2;r.c1=r.d1+q.d1;r.c2=r.d2+q.d2;return r;
}
function topN(ps,n){return ps.filter(okP).sort(function(a,b){return val(b)-val(a);}).slice(0,n);}
function pairs(ps){var o=[];for(var i=0;i<ps.length;i++)for(var j=i+1;j<ps.length;j++)o.push([ps[i],ps[j]]);return o;}
function suggestFor(p,tid){return withROS(function(){return suggestForIn(p,tid);});}
function suggestForIn(p,tid){
  var ot=ownerTeam(p.id);if(!ot)return null;
  var rows=[],myOk=D.mine.filter(okP);
  var extra=myOk.filter(function(m){return m.cls!=='core'&&!((m.ppg||0)>=2.2&&(m.gp||0)>=10);});   /* never throw in a core or producing player */
  if(ot.me){
    D.teams.forEach(function(t){
      if(t.me||(tid&&String(t.id)!==String(tid)))return;
      var cand=topN(t.players,10);
      t.players.forEach(function(q){if(okP(q))rows.push(swapEval([p],t,[q]));});            /* 1-for-1 */
      cand.forEach(function(q){extra.forEach(function(m){if(m.id!==p.id)rows.push(swapEval([p,m],t,[q]));});});   /* you give 2, get 1 */
      pairs(cand).forEach(function(c){rows.push(swapEval([p],t,c));});                       /* you give 1, get 2 */
    });
  }else{
    var cand=topN(ot.players,10).filter(function(q){return q.id!==p.id;}),mo=topN(D.mine,12);
    myOk.forEach(function(m){rows.push(swapEval([m],ot,[p]));});
    pairs(mo).forEach(function(c){rows.push(swapEval(c,ot,[p]));});
    mo.forEach(function(m){cand.forEach(function(q){rows.push(swapEval([m],ot,[p,q]));});});
  }
  var po=poOn();
  rows.forEach(function(r){
    poTrade(r);wouldAsk(r);
    r.blk=r.give.concat(r.get).some(onBlock);r.sc=r.c1+(r.blk?1:0)-(r.give.length+r.get.length>2?0.3:0);
    r.kind=r.give.length+'-for-'+r.get.length;
  });
  var all=rows,fair=rows.filter(function(r){return r.ok;});rows=fair;
  function pick(list,n){   /* best few, at most 3 of the same kind so 1-for-1 and 2-for-1 both show up */
    var cnt={},o=[];list.sort(function(a,b){return b.sc-a.sc;}).forEach(function(r){
      if(o.length>=n||(cnt[r.kind]||0)>=3)return;cnt[r.kind]=(cnt[r.kind]||0)+1;o.push(r);});return o;}
  function need(r){return (r.give.length+r.get.length>2?1.0:0.5)*(po?2:1);}   /* uneven deals must clearly help you */
  var ok2=po?1:0.5,lo2=po?-3:-1.5;
  var wins=pick(rows.filter(function(r){return r.c1>=need(r)&&r.c2>=ok2;}),7);
  var tilt=pick(rows.filter(function(r){return r.c1>=need(r)&&r.c2<ok2&&r.c2>lo2;}),5);
  /* nothing clears the bars: still answer "who should I ask for?" with the deals closest to fair (user, 2026-12-07:
     "it just says no trade that's not very helpful"). Fair = the side that comes out worse loses as little as possible. */
  var near=[];
  if(!wins.length&&!tilt.length){
    near=(fair.length?fair:all).slice().sort(function(a,b){return (Math.min(b.c1,b.c2)+0.25*b.c1)-(Math.min(a.c1,a.c2)+0.25*a.c1);}).slice(0,3);
  }
  return {mine:!!ot.me,owner:ot,wins:wins,tilt:tilt,near:near};
}
/* the other manager's side of the ask (user, 2026-12-13, Benson for Bouchard + Podkolzin, "can't happen"). Lineup math
   alone said a team deep on defense barely misses two good players (-0.9 a week), but no manager hands over two good
   players for one. Managers judge a deal by the players: each one's worth above a typical free agent, using the scoring
   they can see this season (hot streak and all) blended with our outlook. A deal is only suggested when what they give
   is worth no more than what they get, plus a little (ASK_TOL); a 2-for-1 that is really a star for two fill-ins fails. */
var ASK_TOL=0.15,ASK_PAD=0.3;
function seenVal(p){var v=val(p),o=dynPg(p);if(p.ppg==null||(p.gp||0)<10||!(o>0))return v;return v*(o+p.ppg)/(2*o);}
function repLv(g){var r=repFA().filter(function(f){return f.grp===g;}).map(val);return r.length?r.reduce(function(a,b){return a+b;},0)/r.length:0;}
function askVal(ps){return ps.reduce(function(a,p){return a+Math.max(0,seenVal(p)-repLv(p.grp));},0);}
function wouldAsk(r){if(r.ok!=null)return r.ok;return r.ok=askVal(r.get)<=askVal(r.give)*(1+ASK_TOL)+ASK_PAD;}
function plist(ps){return ps.map(pl2).join(' + ');}
/* ---------- Sell high / Buy low (user, 2026-12-11, from the expert-playbook research). Display only: a deal's value
   already uses each player's luck-adjusted outlook, so the tag explains why the other manager may see him differently;
   it never changes which deals show or their order. Luck in goals = his goals minus his expected goals, plus 0.6 x his
   linemates' goals above expected with him on the ice (a skater picks up a point on roughly 6 in 10 of those). Skaters
   with 12+ games only, and only a clear run (4+ goals either way), so the tag stays rare enough to mean something. */
var LUCK_GP=12,LUCK_G=4,LUCK_ON=0.6;
var LUCK_HOW='<div class="muted" style="margin-top:8px">Sell high and Buy low mark players whose scoring is running well above or below their chances (shots and linemates\' finishing), after 12+ games. The points a week above already expect that luck to even out, so these tags don\'t change which deals show: they tell you who the other manager may value differently.</div>';
function luckOf(p){
  if(!p||p.grp==='G'||(p.gp||0)<LUCK_GP||p.gx==null)return null;
  var on=p.ogx!=null?LUCK_ON*p.ogx:0,L=p.gx+on;
  if(Math.abs(L)<LUCK_G)return null;
  var hot=L>0,sg=hot?1:-1,why=[];
  if(sg*p.gx>=1.5)why.push((p.g||0)+' goal'+((p.g||0)===1?'':'s')+' on '+f(p.ixg!=null?p.ixg:(p.g||0)-p.gx,1)+' expected'+(p.shp!=null&&p.sog>=20?' ('+Math.round(p.shp*100)+'% shooting)':''));
  if(sg*on>=1.5)why.push('linemates '+f(Math.abs(p.ogx),0)+' goals '+(hot?'above':'below')+' expected with him on the ice');
  if(!why.length)return null;
  return {hot:hot,why:why.join(', ')+', so his points should '+(hot?'cool off':'pick up')+'.'};
}
/* the word depends on whose player he is: yours running hot = Sell high, theirs running cold = Buy low (good news,
   green); the other two are warnings (orange): don't sell yours low, and theirs is running hot */
function luckTag(p,mine){
  var L=luckOf(p);if(!L)return null;
  var w=mine?(L.hot?'Sell high':'Don’t sell low'):(L.hot?'Running hot':'Buy low');
  return {w:w,good:mine===L.hot,why:L.why};
}
function luckChip(t){return t?'<i class="lk-tag'+(t.good?' good':'')+'">'+t.w+'</i>':'';}
function tfSide(ps,mine){return ps.map(function(p){return '<a class="pl tf-p" data-av="1" data-id="'+p.id+'"><span class="tl-av">'+avHtml(p.id,p.tm)+'</span><span class="tf-pn"><b>'+esc(shortName(p.n))+'</b><span>'+esc(p.pos)+' &middot; '+esc(p.tm)+injChip(p)+'</span>'+luckChip(luckTag(p,mine))+'</span></a>';}).join('');}
function luckLines(r){
  /* the chosen player's reason is already under his header: his chip stays on each deal, the line isn't repeated */
  var sel=TF.mode!=='t'?TF.id:null,L=[];
  r.give.forEach(function(p){var t=luckTag(p,true);if(t&&p.id!==sel)L.push([p,t]);});r.get.forEach(function(p){var t=luckTag(p,false);if(t&&p.id!==sel)L.push([p,t]);});
  return L.map(function(x){return '<div class="lk-why"><b class="'+(x[1].good?'good':'')+'">'+x[1].w+':</b> '+esc(shortName(x[0].n))+' has '+esc(x[1].why)+'</div>';}).join('');
}
function sugRow(r){
  var net=r.get.length-r.give.length,note=net>0?'You would need to drop '+net:(net<0?(wkly()?'Opens a roster spot':'Frees a streaming spot, worth +'+f(withROS(streamVal),1)):'');
  return '<div class="tf-card"><div class="tf-top"><span class="tf-kind">'+r.kind+'</span><span class="tf-tm" role="button" data-tp="'+r.team.id+'">'+esc(r.team.name)+'</span>'+(r.blk?'<i class="tag">on block</i>':'')+(needHelp(r)?'<i class="tag tf-ndt">Helps your '+NEED_W[teamNeeds().weak]+'</i>':'')+'</div>'
    +'<div class="tf-cols"><div><div class="tf-lb">You give</div>'+tfSide(r.give,true)+'</div><div><div class="tf-lb">You get</div>'+tfSide(r.get,false)+'</div></div>'+luckLines(r)
    +'<div class="tf-bot"><div class="tf-nums"><div>You '+delta(r.d1)+' <span class="tf-sep">&middot;</span> Them '+delta(r.d2)+'</div>'
    +'<div class="muted">Points a week'+(note?' &middot; '+note:'')+'</div>'
    +(r.p1!=null?'<div class="muted">Playoffs: you '+sgn(r.p1,1)+', them '+sgn(r.p2,1)+'</div>':'')+'</div>'
    +'<button type="button" class="chip-btn tf-open" data-open="'+r.give.map(function(p){return p.id;}).join('+')+','+r.get.map(function(p){return p.id;}).join('+')+','+r.team.id+'">Open in lab</button></div></div>';
}
function finderRender(){
  var res=$('#finderRes'),out=$('#finderOut'),q=TF.q.trim().toLowerCase(),h='';
  if(q.length>=2){
    var hits=[];
    D.teams.forEach(function(t){t.players.forEach(function(p){if(p.n.toLowerCase().indexOf(q)>=0)hits.push({p:p,t:t});});});
    hits=hits.slice(0,8);
    h=hits.length?'<div class="listbox tl-list tf-hits">'+hits.map(function(x){return '<button type="button" class="tl-row tf-hit" data-tf="'+x.p.id+'"><span class="tl-av">'+avHtml(x.p.id,x.p.tm)+'</span><span class="tl-nm"><b>'+esc(x.p.n)+'</b><span>'+esc(x.p.pos)+' &middot; '+esc(x.p.tm)+' &middot; '+(x.t.me?'Your team':esc(x.t.name))+'</span></span><span class="tf-chev"></span></button>';}).join('')+'</div>':'<div class="tf-none">No players found.</div>';
  }
  res.innerHTML=h;
  out.hidden=q.length>=2;
  var p=TF.id?ALL[TF.id]:null;
  /* a chosen player replaces the search box; "Change" brings it back (user, 2026-12-08: removing him has to be obvious) */
  var sb=$('#tfSearch');if(sb)sb.hidden=TF.mode==='t'||!!(p&&ownerTeam(p.id)&&q.length<2);
  if(!p||!ownerTeam(p.id)){out.innerHTML='<div class="muted">Search for a player on your team (to see who could take him and what you could ask for) or on another team (to see what you could offer for him).</div>';return;}
  var S=suggestFor(p,ownerTeam(p.id)&&ownerTeam(p.id).me?TF.team:''),t='';
  t+='<div class="tf-sel"><span class="tl-av">'+avHtml(p.id,p.tm)+'</span><div class="tf-st"><span>'+(S.mine?'Offers for':'Get')+'</span><b>'+esc(p.n)+'</b><span>'+esc(p.pos)+' &middot; '+esc(p.tm)+' &middot; '+(S.mine?'your team':esc(S.owner.name))+(onBlock(p)?' &middot; on the block':'')+'</span></div>'
    +'<button type="button" class="tf-chg" data-tfclear="1">Change</button></div>';
  var lt=luckTag(p,S.mine);
  if(lt)t+='<div class="lk-why lk-sel"><b class="'+(lt.good?'good':'')+'">'+lt.w+':</b> he has '+esc(lt.why)+'</div>';
  if(S.mine)t+='<div class="tl-partner"><label for="tfTeam">Trade partner</label><select id="tfTeam"><option value="">Any team</option>'+D.teams.filter(function(x){return !x.me;}).map(function(x){return '<option value="'+x.id+'"'+(String(x.id)===String(TF.team)?' selected':'')+'>'+esc(x.name)+'</option>';}).join('')+'</select></div>';
  if(S.wins.length){t+='<div class="tfh">Win-win swaps (help both lineups)</div>'+S.wins.map(sugRow).join('');}
  else if(!S.near.length)t+='<div class="tf-none">No deal helps both lineups today. Rosters change every week, so I keep checking.</div>';
  if(S.near.length){
    var who=(S.mine&&TF.team)?esc((D.teams.filter(function(x){return String(x.id)===String(TF.team);})[0]||{}).name||''):'';
    t+='<div class="tfh">Closest to a fair deal'+(who?' with '+who:'')+'</div><div class="tf-sub">Nothing helps both lineups, so these are the deals where the side that comes out worse loses the least. Ask for the first one.</div>'+S.near.map(sugRow).join('');
  }
  if(S.tilt.length)t+='<div class="tfh">Better for you</div><div class="tf-sub">They may want a sweetener.</div>'+S.tilt.map(sugRow).join('');
  var how='';
  if(poOn())how+='<div class="muted" style="margin-top:8px">Until the trade deadline, a deal\'s playoff weeks count as much as its regular-season weeks: the playoff line is the change per playoff week.</div>';
  t+='<details class="tl-how"><summary>How these are picked</summary>'+how+'<div class="muted">Includes 1-for-1, 2-for-1 and 1-for-2 deals, using the same estimate as the Trade lab below: points per week over the rest of the season, not just this week (bench skaters count for most of their games, and a freed roster spot counts as a streaming spot; a 2-for-1 must help you by at least 1 point a week). Players on a manager\'s block are ranked higher. A deal only shows if the other manager would plausibly say yes: the players they give up can\'t be worth clearly more than the ones they get, judged on the scoring they can see this season. Open in lab to tweak a deal.</div>'+LUCK_HOW+'</details>';
  out.innerHTML=t;
}
/* ---------- trade finder by team: "pick a team, find the best trades that are fair but work out in my favor"
   (user, 2026-12-08). Same estimate and bars as the player finder: rest-of-season points a week, a freed spot is a
   typical free agent, no goalie pickup while you have one per G spot, never a core or producing player as a throw-in.
   A deal shows when it clearly helps you (1-for-1: +0.5 a week, uneven: +1.0), helps you more than them, and costs
   them at most about 1 point a week. "They'd likely say yes" = it doesn't cost them; "Leans your way" = small cost. */
var TFC={};
/* Every deal with one team (~1,400) is worth ~30 lineup builds each, so a whole league is real work. It runs as a job
   that can stop and pick up again: teamDeals(t) finishes it in one go (Trade finder, one team), while tfWarm works
   through every team in short slices between frames, so Ask Ryft's "Who should I trade for?" is ready without the app
   ever freezing (user, 2026-12-19: Ask Ryft "pretty clunky and slows down the app"; its first open used to run the
   whole league at once, 5 s on a phone). */
var TFJ={};
function tfKey(t){return String(t.id)+(poOn()?'p':'');}
function teamDeals(t){var k=tfKey(t);if(!TFC[k])tfStep(t,Infinity);return TFC[k];}
function tfJob(t){
  var k=tfKey(t);if(TFJ[k])return TFJ[k];
  var q=[],seen={},myOk=D.mine.filter(okP);
  var extra=myOk.filter(function(m){return m.cls!=='core'&&!((m.ppg||0)>=2.2&&(m.gp||0)>=10);});
  var cand,mo;withROS(function(){cand=topN(t.players,10);mo=topN(D.mine,12);});
  function add(give,get){
    var k2=give.map(function(p){return p.id;}).sort().join('+')+'/'+get.map(function(p){return p.id;}).sort().join('+');
    if(seen[k2])return;seen[k2]=1;q.push([give,get]);
  }
  myOk.forEach(function(m){t.players.forEach(function(x){if(okP(x))add([m],[x]);});});                 /* 1-for-1 */
  cand.forEach(function(x){mo.forEach(function(m){extra.forEach(function(e){if(e.id!==m.id)add([m,e],[x]);});});});   /* 2-for-1 */
  mo.forEach(function(m){pairs(cand).forEach(function(c){add([m],c);});});                              /* 1-for-2 */
  return TFJ[k]={t:t,q:q,i:0,rows:[]};
}
/* evaluate deals until the clock passes `until` (performance.now() ms); true once this team is done */
function tfStep(t,until){
  var k=tfKey(t);if(TFC[k])return true;
  var j=tfJob(t);
  withROS(function(){
    while(j.i<j.q.length){var x=j.q[j.i++],r=poTrade(swapEval(x[0],t,x[1]));
      wouldAsk(r);r.blk=r.give.concat(r.get).some(onBlock);r.kind=r.give.length+'-for-'+r.get.length;
      r.sc=r.c1+(r.blk?0.5:0)-(r.give.length+r.get.length>2?0.3:0);j.rows.push(r);
      if(performance.now()>until)break;}
  });
  if(j.i<j.q.length)return false;
  TFC[k]=withROS(function(){return tfDone(j.rows);});delete TFJ[k];return true;
}
function tfDone(rows){
  var po=poOn();
  function need(r){return (r.give.length+r.get.length>2?1.0:0.5)*(po?2:1);}
  var lo=po?-2:-1;
  /* smell test: the best player in the deal is never one you give away for less (a surplus Hellebuyck for Sergachev
     can look fine for both lineups but nobody would trust it) */
  function mx(ps){return Math.max.apply(null,ps.map(val));}
  var good=rows.filter(function(r){return r.c1>=need(r)&&r.c1>r.c2&&r.c2>=lo&&mx(r.give)<=mx(r.get)*1.1&&wouldAsk(r);}).sort(function(a,b){return b.sc-a.sc;});
  return {good:good,rows:rows};
}
function tfOthers(){return (D.teams||[]).filter(function(t){return !t.me;});}
function tfAllDone(){return tfOthers().every(function(t){return !!TFC[tfKey(t)];});}
function tfProg(){var T=tfOthers(),n=0;T.forEach(function(t){var k=tfKey(t);if(TFC[k])n++;else if(TFJ[k]&&TFJ[k].q.length)n+=TFJ[k].i/TFJ[k].q.length;});return T.length?n/T.length:1;}
/* work through every team in slices of a few ms between frames. fast: back to back (someone is waiting on the answer),
   else only when the page is quiet. Each callback in TW.cb runs once when the whole league is done. */
var TW={on:0,fast:0,cb:[],touch:0};
/* stand aside while a finger is on the glass or the page is scrolling: background work never costs a frame there */
['touchstart','touchmove','pointerdown','wheel','scroll'].forEach(function(ev){window.addEventListener(ev,function(){TW.touch=performance.now();},{passive:true,capture:true});});
function tfWarm(fast,cb){
  if(cb)TW.cb.push(cb);if(fast)TW.fast=1;
  if(TW.on)return;TW.on=1;
  /* plain timers, not requestIdleCallback: iPhone Safari has none, and a page with any motion on it gets few idle periods.
     8 ms of work then a gap leaves every frame its time; 14 ms slices back to back when someone is waiting on it. */
  function next(){setTimeout(run,TW.fast?0:8);}
  function run(){
    if(!TW.fast&&performance.now()-TW.touch<400){setTimeout(next,150);return;}
    var until=performance.now()+(TW.fast?14:8);
    var left=tfOthers().filter(function(t){return !TFC[tfKey(t)];});
    try{while(left.length&&performance.now()<until){if(tfStep(left[0],until))left.shift();}}
    catch(e){left=[];if(window.console)console.warn('tfWarm',e);}
    if(typeof akTfTick==='function')akTfTick();
    if(left.length&&!document.hidden){next();return;}
    if(left.length){document.addEventListener('visibilitychange',function vc(){if(document.hidden)return;document.removeEventListener('visibilitychange',vc);next();});return;}
    TW.on=0;TW.fast=0;var cbs=TW.cb;TW.cb=[];cbs.forEach(function(f){try{f();}catch(e){}});
  }
  next();
}
/* variety: a player shows in at most 2 deals, at most 3 deals of one kind, so the list isn't one ask six ways.
   only = keep only deals that strengthen your weakest position group */
function tfPick(S,only){
  var use={},kinds={},yes=[],lean=[];
  S.good.forEach(function(r){
    if(only&&!needHelp(r))return;
    var bucket=r.c2>=0?yes:lean;if(bucket.length>=4||(kinds[r.kind]||0)>=3)return;
    var ps=r.give.concat(r.get);if(ps.some(function(p){return (use[p.id]||0)>=2;}))return;
    ps.forEach(function(p){use[p.id]=(use[p.id]||0)+1;});kinds[r.kind]=(kinds[r.kind]||0)+1;bucket.push(r);
  });
  var near=[];
  if(!yes.length&&!lean.length){var nr=S.rows.filter(function(r){return (!only||needHelp(r))&&r.ok;});
    near=(nr.length?nr:S.rows.filter(function(r){return !only||needHelp(r);})).sort(function(a,b){return (Math.min(b.c1,b.c2)+0.25*b.c1)-(Math.min(a.c1,a.c2)+0.25*a.c1);}).slice(0,3);}
  return {yes:yes,lean:lean,near:near};
}
/* ---------- where your team is thin (user, 2026-12-08: "address areas of my team that are lacking. Like D").
   Each team's starters per group (top 9 F, 5 D, 2 G by rest-of-season points a week, healthy only), ranked across the
   league. Your weakest group = the one ranked lowest, and only if it's in the bottom half. Display only: it tags deals
   that make that group better and can filter to them; it never changes how a deal is valued. */
var NEED_N={F:9,D:5,G:2},NEED_W={F:'forwards',D:'defense',G:'goalies'},NEEDC=null;
function grpSum(ps,g){return ps.filter(function(p){return p.grp===g&&okP(p);}).map(val).sort(function(a,b){return b-a;}).slice(0,NEED_N[g]).reduce(function(a,v){return a+v;},0);}
function teamNeeds(){
  if(NEEDC)return NEEDC;
  return NEEDC=withROS(function(){
    var o={g:{},weak:null};
    ['F','D','G'].forEach(function(g){
      var rows=D.teams.map(function(t){return {id:t.id,me:t.me,v:grpSum(t.players,g)};}).sort(function(a,b){return b.v-a.v;});
      var vs=rows.map(function(r){return r.v;}).sort(function(a,b){return a-b;}),m=vs.length,med=m%2?vs[(m-1)/2]:(vs[m/2-1]+vs[m/2])/2;
      var i=rows.findIndex(function(r){return r.me;});if(i<0)return;
      var rk={};rows.forEach(function(r,j){rk[r.id]=j+1;});
      o.g[g]={rank:i+1,n:m,v:rows[i].v,gap:rows[i].v-med,rk:rk,rows:rows,med:med};
    });
    var w=null;
    ['F','D','G'].forEach(function(g){var x=o.g[g];if(!x||x.rank<=x.n/2)return;
      if(!w||x.rank/x.n>o.g[w].rank/o.g[w].n||(x.rank/x.n===o.g[w].rank/o.g[w].n&&x.gap/NEED_N[g]<o.g[w].gap/NEED_N[w]))w=g;});
    o.weak=w;return o;
  });
}
function needHelp(r){
  var N=teamNeeds();if(!N.weak)return false;
  if(r.nd!=null)return r.nd;
  var gi=r.give.map(function(p){return p.id;});
  var after=D.mine.filter(function(p){return gi.indexOf(p.id)<0;}).concat(r.get);
  return r.nd=withROS(function(){return grpSum(after,N.weak)-grpSum(D.mine,N.weak);})>=0.5;
}
/* every team's rank in one group (user, 2026-12-08 9:14 PM: "Is there a way to see every teams without making it clunky?").
   Tapping a tile opens the league list under the tiles with the app's one expand engine; tapping another tile while it's open
   re-sorts the same rows in place (they slide to their new rank); tapping the open tile again closes it. Tapping a team picks
   it as the trade partner. */
function ndLgHtml(g,tid){
  var x=teamNeeds().g[g];if(!x)return '';
  var mx=x.rows.reduce(function(a,r){return Math.max(a,r.v);},0)||1,mp=Math.max(0,Math.min(100,x.med/mx*100));
  var h='<div class="tf-lgh"><span>'+NEED_W[g].charAt(0).toUpperCase()+NEED_W[g].slice(1)+', every team</span><span>Pts / wk</span></div><div class="tf-lgl" data-flip>';
  x.rows.forEach(function(r,i){
    var t=D.teams.filter(function(q){return q.id===r.id;})[0]||{id:r.id,name:''},pk=tid&&String(r.id)===String(tid);
    h+='<button type="button" class="tf-lgr'+(r.me?' me':'')+(pk?' pk':'')+'" data-k="t'+r.id+'"'+(r.me?'':' data-ndt="'+r.id+'"')+' style="--h:'+teamHue(t)+'">'
      +'<span class="tf-lgk">'+(i+1)+'</span>'+muMono(t,'mono-s')
      +'<span class="tf-lgm"><span class="tf-lgn">'+esc(t.name)+(r.me?' <i>You</i>':'')+'</span>'
      +'<span class="tf-lgb"><i style="transform:scaleX('+(r.v/mx).toFixed(3)+')"></i><b style="left:'+mp.toFixed(1)+'%"></b></span></span>'
      +'<span class="tf-lgv">'+f(r.v,1)+'</span></button>';
  });
  return h+'</div><div class="tf-lgf">Best '+NEED_N[g]+' healthy '+(g==='F'?'forwards':g==='D'?'defensemen':'goalies')+' on each roster, rest-of-season points a week. The line marks the middle of the league. Tap a team to look for trades with them.</div>';
}
function needsHtml(tid){
  var N=teamNeeds(),h='<div class="tf-needs">',lg=TF.lg&&N.g[TF.lg]?TF.lg:null;
  ['F','D','G'].forEach(function(g){var x=N.g[g];if(!x)return;
    h+='<button type="button" class="tf-nd'+(N.weak===g?' weak':'')+(lg===g?' on':'')+'" data-ndg="'+g+'" aria-expanded="'+(lg===g)+'"><div class="tf-ndk">'+NEED_W[g].charAt(0).toUpperCase()+NEED_W[g].slice(1)+'</div><div class="tf-ndv">'+pcOrd(x.rank)+'</div><div class="tf-ndn">of '+x.n+'</div><span class="tf-ndc">'+SF.chev+'</span></button>';});
  h+='</div><div class="tf-lg'+(lg?' open':'')+'" id="tfLg">'+(lg?ndLgHtml(lg,tid):'')+'</div>';
  var w=N.weak,x=w&&N.g[w],t=tid&&D.teams.filter(function(q){return String(q.id)===String(tid);})[0];
  if(w)h+='<div class="tf-ndl">Your '+NEED_W[w]+' is your thinnest spot ('+pcOrd(x.rank)+' of '+x.n+')'+(-x.gap>=1?': '+f(-x.gap,1)+' points a week behind the middle of the league.':', though only about level with the middle of the league.')
    +(t&&x.rk[t.id]?' '+esc(t.name)+(x.rk[t.id]<=3?' is '+pcOrd(x.rk[t.id])+' in '+NEED_W[w]+', so they have depth to trade.':' is '+pcOrd(x.rk[t.id])+' in '+NEED_W[w]+'.'):'')+'</div>';
  else h+='<div class="tf-ndl">No weak spot to patch: every part of your lineup is in the league\u2019s top half, so a trade here is an upgrade, not a repair.</div>';
  return h;
}
function ndToggle(g){
  var lg=$('#tfLg');if(!lg)return;
  var was=TF.lg,open=was!==g,tid=$('#tfTeamPick').value;
  $$('#tfTeamOut [data-ndg]').forEach(function(b){var on=open&&b.getAttribute('data-ndg')===g;b.classList.toggle('on',on);b.setAttribute('aria-expanded',on);});
  if(was&&open&&lg.classList.contains('open')&&!lg._xp){TF.lg=g;uiMorph(lg,ndLgHtml(g,tid));return;}   /* switch groups: rows slide to their new rank */
  TF.lg=open?g:null;
  var box=xpBox(lg);
  xpRun({host:lg,body:lg,box:box,rad:box?xpRad(box):'0px',open:open,
    show:function(){if(open){lg._h=null;uiMorph(lg,ndLgHtml(g,tid));}lg.classList.add('open');},
    hide:function(){lg.classList.remove('open');lg.innerHTML='';lg._h=null;}});
}
function tfTeamRender(){
  var out=$('#tfTeamOut'),id=$('#tfTeamPick').value;
  if(!id){out.innerHTML=needsHtml('')+'<div class="muted">Pick a team to see the best trades you could ask them for: fair enough that they could say yes, but better for you.</div>';return;}
  var t=D.teams.filter(function(x){return String(x.id)===id;})[0];if(!t)return;
  var k=String(t.id)+(poOn()?'p':'');
  if(!TFC[k]){out.innerHTML='<div class="tf-none">Looking for deals with '+esc(t.name)+'…</div>';setTimeout(function(){if($('#tfTeamPick').value===id){teamDeals(t);tfTeamRender();}},30);return;}
  var N=teamNeeds(),only=!!(TF.only&&N.weak),S=tfPick(TFC[k],only),h=needsHtml(t.id);
  h='<button type="button" class="tp-more tp-see" data-tp="'+t.id+'">'+muMono(t,'mono-s')+'<span>See '+esc(t.name)+'\u2019s team</span><span class="rchev">'+SF.chev+'</span></button>'+h;
  if(N.weak)h+='<label class="tf-only"><span>Only deals that help your '+NEED_W[N.weak]+'</span><input type="checkbox" id="tfOnly"'+(only?' checked':'')+'></label>';
  if(S.yes.length)h+='<div class="tfh">They\'d likely say yes</div><div class="tf-sub">Better for you, and it doesn\'t cost them.</div>'+S.yes.map(sugRow).join('');
  if(S.lean.length)h+='<div class="tfh">Leans your way</div><div class="tf-sub">Costs them a little, so they may want a small sweetener.</div>'+S.lean.map(sugRow).join('');
  if(S.near.length)h+='<div class="tfh">Closest to a fair deal</div><div class="tf-sub">Nothing with '+esc(t.name)+' clearly helps you'+(only?' at '+NEED_W[N.weak]:'')+' without hurting them, so these are the deals where the side that comes out worse loses the least.</div>'+S.near.map(sugRow).join('');
  h+='<details class="tl-how"><summary>How these are picked</summary><div class="muted">Every 1-for-1, 2-for-1 and 1-for-2 between your roster and theirs, using the same estimate as the Trade lab: points per week over the rest of the season (bench skaters count for most of their games, and a freed roster spot counts as a streaming spot). A deal shows when it helps you by at least 0.5 a week (1.0 for an uneven deal), helps you more than them, and costs them no more than about 1 point a week. The best player in a deal is never one you give away for less, your core players are never thrown in as extras, and the players they give up can\'t be worth clearly more than the ones they get (judged on the scoring they can see this season, so nobody hands over two good players for one). Open in lab to tweak a deal.</div>'+LUCK_HOW+'</details>';
  out.innerHTML=h;
}
function tfMode(m){
  TF.mode=m;var seg=$('#tfSeg');
  if(seg){seg.classList.toggle('two',m==='t');$$('button',seg).forEach(function(x){x.classList.toggle('on',x.getAttribute('data-tfm')===m);});}
  $('#tfTeamBox').hidden=$('#tfTeamOut').hidden=(m!=='t');
  $('#finderRes').hidden=$('#finderOut').hidden=(m==='t');
  if(m==='t'){$('#tfSearch').hidden=true;tfTeamRender();}else finderRender();
  return m==='t'?[$('#tfTeamBox'),$('#tfTeamOut')]:[$('#finderRes'),$('#finderOut'),$('#tfSearch')];
}
function openInLab(give,get,tid){
  give=[].concat(give);get=[].concat(get);
  $('#tradeTeam').value=String(tid);tradeTeam();
  $$('#giveList input').forEach(function(c){c.checked=give.indexOf(+c.value)>=0;});
  $$('#getList input').forEach(function(c){c.checked=get.indexOf(+c.value)>=0;});
  runTrade();
  var el=$('#tradeOut');if(el&&el.scrollIntoView)el.scrollIntoView({behavior:'smooth',block:'center'});
}
function tfPickOpts(){
  var tp=$('#tfTeamPick'),v=tp.value;
  tp.innerHTML='<option value="">Choose a team</option>'+D.teams.filter(function(x){return !x.me;}).map(function(x){return '<option value="'+x.id+'">'+esc(x.name)+'</option>';}).join('');
  var NN=teamNeeds();
  if(NN.weak)$$('option',tp).forEach(function(o){var r=o.value&&NN.g[NN.weak].rk[o.value];if(r&&r<=3)o.textContent+=' · deep at '+NEED_W[NN.weak];});
  if(v)tp.value=v;
}
function tradeInit(){
  var sel=$('#tradeTeam');
  sel.innerHTML=D.teams.filter(function(t){return !t.me;}).map(function(t){return '<option value="'+t.id+'">'+esc(t.name)+'</option>';}).join('');
  $('#giveList').innerHTML=listHtml(D.mine);
  sel.addEventListener('change',tradeTeam);
  $('#giveList').addEventListener('change',tlPick);$('#getList').addEventListener('change',tlPick);
  var rs=$('#tlReset');
  if(rs)rs.addEventListener('click',function(){
    $$('#giveList input:checked,#getList input:checked').forEach(function(c){c.checked=false;});
    runTrade();
  });
  var seg=$('#tlSeg');
  if(seg)seg.addEventListener('click',function(e){
    var b=e.target.closest?e.target.closest('[data-tls]'):null;if(!b)return;
    var k=b.getAttribute('data-tls');
    seg.classList.toggle('two',k==='get');
    $$('button',seg).forEach(function(x){x.classList.toggle('on',x===b);});
    var was=$('#giveList').hidden?'get':'give';
    $('#giveList').hidden=(k!=='give');$('#getList').hidden=(k!=='get');
    if(was!==k)swIn(k==='give'?$('#giveList'):$('#getList'));
  });
  tradeTeam();
  blockRender();finderRender();
  $('#finderQ').addEventListener('input',function(){TF.q=this.value;finderRender();});
  var tp=$('#tfTeamPick');tfPickOpts();
  tp.addEventListener('change',tfTeamRender);
  $('#tfTeamOut').addEventListener('change',function(e){if(e.target&&e.target.id==='tfOnly'){TF.only=e.target.checked;tfTeamRender();}});
  $('#tfTeamOut').addEventListener('click',function(e){
    var b=e.target.closest?e.target.closest('[data-ndg],[data-ndt]'):null;if(!b)return;
    if(b.hasAttribute('data-ndt')){var id=b.getAttribute('data-ndt');TF.lg=null;tp.value=id;tfTeamRender();   /* picked: the list steps aside for the deals */
      var o=$('#tfTeamOut');if(o&&o.scrollIntoView)o.scrollIntoView({behavior:'smooth',block:'start'});return;}
    ndToggle(b.getAttribute('data-ndg'));
  });
  $('#tfSeg').addEventListener('click',function(e){var b=e.target.closest?e.target.closest('[data-tfm]'):null;if(b&&b.getAttribute('data-tfm')!==TF.mode)swIn(tfMode(b.getAttribute('data-tfm')));});
  $('#finderOut').addEventListener('change',function(e){if(e.target&&e.target.id==='tfTeam'){TF.team=e.target.value;finderRender();}});
  document.addEventListener('click',function(e){
    var cl=e.target.closest?e.target.closest('[data-tfclear]'):null;
    if(cl){TF.id=null;TF.q='';TF.team='';var qi=$('#finderQ');qi.value='';finderRender();try{qi.focus({preventScroll:true});}catch(x){qi.focus();}return;}
    var b=e.target.closest?e.target.closest('[data-tf],[data-open]'):null;if(!b)return;
    if(b.hasAttribute('data-tf')){TF.id=+b.getAttribute('data-tf');TF.q='';$('#finderQ').value='';if(TF.mode==='t')tfMode('p');else finderRender();
      var c=$('#finderOut');if(c&&c.scrollIntoView)c.scrollIntoView({behavior:'smooth',block:'start'});}
    else{var pr=b.getAttribute('data-open').split(',');openInLab(pr[0].split('+').map(Number),pr[1].split('+').map(Number),+pr[2]);}
  });
}

/* ---------- league ---------- */
/* Standings read like the matchup sheet (2026-12-13): rank, logo, bold name over one muted line (power rank), points for
   and record in right-hand columns labelled once in a header, and a playoff line under the last team that makes it.
   Order is ESPN's playoff seed when the build has it (ESPN's own tiebreakers), else record then points. */
/* a long one-word name ("NinoNeedToRideHer") may only wrap where its capitals start a word, never mid-word */
function stName(n){return esc(n).replace(/\S{13,}/g,function(w){return w.replace(/([a-z])(?=[A-Z])/g,'$1<wbr>');});}
function leagueRender(){
  var P=D.playoffs||{},sd=P.seeds||{},spots=+P.spots||0;
  var rows=D.teams.map(function(t){return {id:t.id,name:t.name,logo:t.logo,rec:t.rec,w:t.w,pf:t.pf,me:t.me,sd:sd[t.id]||0,power:lineup(t.players)};});
  rows.sort(function(a,b){return b.power-a.power;});rows.forEach(function(r,i){r.pr=i+1;});
  var bySeed=rows.every(function(r){return r.sd;});
  rows.sort(function(a,b){return bySeed?a.sd-b.sd:((b.w-a.w)||(b.pf-a.pf));});
  if(spots>=rows.length)spots=0;
  /* an iOS grouped list, not a table (2026-12-10: long team names broke mid-word in a 31vw column, "DeAngel/os/Desciple/s") */
  $('#leagueTbl').innerHTML='<div class="st-g"><div class="st-hd"><span>Team</span><span class="st-c">PF</span><span class="st-c st-cr">W-L-T</span></div>'
    +rows.map(function(r,i){
    return (spots&&i===spots?'<div class="st-po" role="separator"><span>Playoff line</span></div>':'')
      +'<div class="st-r tap'+(r.me?' me':'')+(spots&&i>=spots?' out':'')+'" role="button" tabindex="0" data-tp="'+r.id+'"><span class="st-n">'+(i+1)+'</span>'+muMono(r,'mono-s')
      +'<span class="st-b"><span class="st-nm">'+stName(r.name)+'</span><span class="st-s">Power #'+r.pr+'</span></span>'
      +'<span class="st-c">'+f(r.pf,1)+'</span><span class="st-c st-cr st-rec">'+esc(r.rec)+'</span></div>';}).join('')+'</div>'
    +'<p class="st-ft">'+(spots?'The top '+spots+' make the playoffs'+(P.byes?' and the top '+(P.byes>1?P.byes+' get byes':'seed gets a bye'):'')+'. ':'')
    +'PF is points scored. Power ranks each team by what its best lineup should score a week over the next 4 weeks.</p>';
}

/* ---------- player card ---------- */
function closeModal(){if(typeof sheetClose==='function')sheetClose();else $('#modal').classList.remove('open');}
function modal(p){
  function cell(k,v){return '<div class="cell"><div class="k">'+k+'</div><div class="v">'+v+'</div></div>';}
  var h='<div class="mhead">'+avHtml(p.id,p.tm)+'<b>'+esc(p.n)+'</b><span class="muted">'+esc(p.pos)+' &middot; '+esc(p.tm)+' &middot; '+esc(p.slot==='FA'?(p.st||'Free agent'):p.slot)+'</span><button class="x" id="mx">&times;</button></div><div class="grid">';
  h+=cell('Projected pts/game',f(p.out))+cell('Points per game',f(p.ppg))+cell('Luck-adjusted',f(p.exp))+cell('ESPN projection',f(p.proj))+cell('Last 15 days',f(p.rec))+cell('Games (7d)',p.g7)+cell('Games played',p.gp)+(p.rl?cell('Line / PP role',esc(p.rl)):'')+(p.tr!=null?cell('Ice time, last 5 vs season',sgn(p.tr,1)+' min'):'')+(p.toi!=null?cell('Ice time/gm',f(p.toi,1)+' min'):'')+(p.pp!=null?cell('PP time/gm',f(p.pp,1)+' min'):'')+(p.ixg!=null?cell('Expected goals',f(p.ixg,1)):'')+(p.gx!=null?cell('Goals vs xG',sgn(p.gx,1)):'')+(p.gsax!=null?cell('Goals saved vs exp.',sgn(p.gsax,1)):'')+(p.qs!=null?cell('Quality starts',f(p.qs*100,0)+'%'):'')+cell('Rostered',p.own==null?'-':f(p.own,0)+'%');
  if(p.grp==='G')h+=cell('Wins',p.w)+cell('Goals against',p.ga)+cell('GAA',p.gaa==null?'-':f(p.gaa,2))+cell('Save %',p.svp==null?'-':svTxt(p.svp))+cell('Start chance',p.sp==null?'-':Math.round(p.sp*100)+'%');
  else h+=cell('Goals',p.g)+cell('Assists',p.a)+cell('PP points',p.ppp)+cell('Shots',p.sog)+cell('Shooting %',p.shp==null?'-':f(p.shp*100,0)+'%')+cell('Hits',p.hit)+cell('Blocks',p.blk);
  h+='</div>';
  if(p.slot==='FA')h+='<div style="margin-top:10px">Versus your weakest '+p.grp+': <b class="'+(up(p)>=0.2?'good':(up(p)<0?'bad':''))+'">'+sgn(up(p))+'</b> pts/game</div>';
  if(p.fl&&p.fl.length)h+='<ul style="margin-top:10px">'+p.fl.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul>';
  h+=injBox(p,'warn','margin-top:8px');
  var m=$('#modal');m.innerHTML='<div class="box">'+h+'</div>';m.classList.add('open');
  $('#mx').addEventListener('click',closeModal);
}

function plannerRender(){
  var P=D.planner,h='';
  if(!P){$('#t-planner').innerHTML='<div class="card">Planner data is not available right now.</div>';return;}
  var act=D.mine.filter(function(p){return p.slot!=='IR'&&!isInj(p);});
  var gm={};P.teams.forEach(function(t){gm[t.tm]=t.g;});
  function plays(p,i){var g=gm[p.tm];return !!(g&&g[i]);}
  var rows=P.days.map(function(d,i){
    var Fa=act.filter(function(p){return p.grp==='F'&&plays(p,i);}).length;
    var Da=act.filter(function(p){return p.grp==='D'&&plays(p,i);}).length;
    var Ga=act.filter(function(p){return p.grp==='G'&&plays(p,i);}).length;
    var fF=Math.min(9,Fa),fD=Math.min(5,Da),left=(Fa-fF)+(Da-fD),util=left>0?1:0;
    return {d:d,i:i,F:Fa,D:Da,G:Ga,empty:(9-fF)+(5-fD)+(1-util)};
  }).filter(function(r){return !LK.closed(r.i);});
  h+='<div class="card"><h2>Your week at a glance</h2>'+mkTable([
    {h:'Day',v:function(r){return r.i;},r:function(r){return esc(r.d);}},
    {h:'Fwd',v:function(r){return r.F;},num:1},
    {h:'Def',v:function(r){return r.D;},num:1},
    {h:'Goalies',v:function(r){return r.G;},num:1},
    {h:'Empty',v:function(r){return r.empty;},num:1,r:function(r){return '<span class="'+(r.empty>=4?'bad':(r.empty>=2?'warn':'good'))+'">'+r.empty+'</span>';}}],rows)
    +'<div class="muted">Fwd, Def and Goalies are how many of your players have a game (you start 9 forwards, 5 defense). Empty slots are days when you cannot fill every lineup spot with a healthy player who has a game. Those are the best days for a streaming pickup.</div></div>';
  h+='<div class="card"><h2>Moves and waivers</h2>';
  if(P.moves_used==null)h+='<div>Your league allows '+P.limit+' adds per matchup. '+pfN()+' shows how many you have used on your roster page.</div>';
  else h+='<div><span class="big">'+P.moves_used+' / '+P.limit+'</span> <span class="muted">adds used this matchup</span></div>';
  h+='<div class="muted" style="margin-top:6px">Waivers clear after 1 day, so a claim placed today is usually yours tomorrow. Plan a pickup a day before you need it. Players marked FREEAGENT can be added immediately.</div></div>';
  h+='<div class="card"><h2>Streaming goalies by day</h2><div class="chips">';
  P.days.forEach(function(d,i){
    if(LK.closed(i))return;
    var list=P.stream.filter(function(s){return s.i===i;}).sort(function(a,b){return b.e-a.e;}).slice(0,3);
    h+='<div class="chip"><div class="d">'+esc(d)+'</div>';
    if(!list.length)h+='<div class="m muted">No good options</div>';
    list.forEach(function(s){h+='<div class="m"><a class="pl" data-id="'+s.id+'">'+esc(s.n)+'</a> '+(s.h?'vs':'@')+' '+esc(s.o)+' &middot; win '+Math.round(s.p*100)+'% &middot; '+sgn(s.e,1)+(s.st?' &middot; '+esc(s.st):'')+'</div>';});
    h+='</div>';});
  h+='</div><div class="muted" style="margin-top:8px">Free-agent goalies who start at least 30% of their team games. Expected points use team strength, home ice and save %. Starters are only confirmed for today, so check tomorrow morning before adding.</div></div>';
  $('#t-planner').innerHTML=h;
  $$('#t-planner table').forEach(function(t){wireSort(t.parentNode);});
}

function marginalHtml(pl){
  var M=pl.marginal||[];
  if(!M.length)return '';
  var h='<div style="margin-top:14px"><b>Marginal options</b> <span class="muted">(real but below the bar; use a spare move only if you want to)</span></div>';
  M.forEach(function(m,i){
    h+='<div class="step"><div class="num" style="background:var(--gray)">'+(i+1)+'</div><div><div><b>'+esc(m.day)+'</b>: add <a class="pl" data-id="'+m.add.id+'">'+esc(m.add.n)+'</a> <span class="muted">('+esc(m.add.pos)+', '+esc(m.add.tm)+', '+m.games+' game'+(m.games===1?'':'s')+' left)</span>'+(m.waiver?' <span class="warn">on waivers, claim the day before</span>':'')+'</div>'
    +'<div>drop <a class="pl" data-id="'+m.drop.id+'">'+esc(m.drop.n)+'</a> <span class="muted">('+esc(m.drop.pos)+', '+esc(m.drop.tm)+') &middot; '+sgn(m.gain,1)+' pts this week, '+sgn(m.net,1)+' after what you give up (needs '+f(m.need,1)+')</span></div>'+reasonsHtml(m)+'</div></div>';});
  return h;
}
function ltLines(m){return (!m.ir&&m.lt&&m.lt.lines)||[];}
/* Ryft's read on an add (2026-12-16, see tlRead), condensed (user, 2026-12-18: "dropping down simple adds fills up the
   whole page... condense this with showing the necessary info"; picked the mockup in screens/move-card-condensed/): only
   why this add and why this drop, each the specific story when there is one (dropwhy.py), the one thing that would
   change the call, and one quiet line for the runner-up, long-term cost and how rostered he is. Everything else (the
   old summary, games, role, ice time) is one tap further, under More reasons. */
function lastN(n){return String(n||'').split(' ').pop();}
/* what would change Ryft's mind about a move: the add hurt, a real long-term cost, or the drop due back soon */
function mvRisk(m){
  var add=ALL[m.add.id]||m.add,last=lastN(m.drop.n),rd=retDays(ALL[m.drop.id]||m.drop),inj=add.inj&&add.inj!=='ACTIVE';
  if(inj)return 'He’s listed '+injLabel(add.inj).toLowerCase()+'. If he’s ruled out, skip this one.';
  if(m.lt&&!m.ir&&m.lt.v==='real')return 'It costs about '+f(m.lt.pts,1)+' later on. If you care more about the coming weeks than this one, keep '+last+'.';
  if(rd!=null&&rd>0&&!m.ir)return last+' is due back '+rrRet(ALL[m.drop.id]||m.drop)+'. If that date holds and you have room, think twice about dropping him.';
  return '';
}
function mvRead(m){
  var A=(m.why_add||[]).slice(),Dr=(m.why_drop||[]).slice(),why=[],risk='',add=ALL[m.add.id]||m.add,last=lastN(m.drop.n);
  var fill=A.filter(function(x){return /^Fills an empty|lineup spot you already fill/.test(x);})[0],
      gm=A.filter(function(x){return /left this week:/.test(x);})[0],
      role=A.filter(function(x){return x!==fill&&x!==gm;})[0];
  /* "Alex Ovechkin is on the second line and first power play for WSH (F2-PP1)." -> "On the second line and ..." */
  if(role)why.push(['g','Why '+lastN(m.add.n),role.replace(/^.*? is on the /,'On the ').replace(/\s*\([^)]*\)\.?$/,'.')]);
  if(Dr[0])why.push(['n',m.ir?'Why IR':'Why drop '+last,Dr[0]]);
  risk=mvRisk(m);
  var g=m.gain||0,conf=cMode()?'':(m.close?'Close call':(g>=3?'Clear call':(g>=1.5?'Fairly sure':'Close call')));
  /* the quiet footer: runner-up, long-term cost, next week, how rostered he is */
  var ft=[],c=m.close;
  if(c&&c.id)ft.push('<span>Runner-up: <a class="pl" data-noav="1" data-id="'+c.id+'">'+esc(c.n)+'</a>'+(c.gap!=null?(c.gap<0.05?', dead even':', '+f(c.gap,1)+' behind'):'')+'</span>');
  if(m.lt&&!m.ir)ft.push(m.lt.v==='none'?'<span>No long-term cost</span>':'<span class="'+(m.lt.v==='real'?'warn':'')+'">'+(m.lt.v==='small'?'Small':'Real')+' long-term cost ('+f(m.lt.pts,1)+')</span>');
  if(m.ir)ft.push('<span>'+esc(last)+' stays on your roster</span>');
  if(m.nxw>=0.5)ft.push('<span>'+gT(m.nxw)+' next week</span>');
  if(add.own!=null)ft.push('<span>'+f(add.own,0)+'% rostered</span>');
  var rest=(m.why1?[m.why1]:[]).concat(c&&c.id?['Close call: '+c.n+c.txt]:[]).concat(A.filter(function(x){return x!==role;}))
        .concat(Dr.slice(1)).concat(ltLines(m));
  var more=rest.length?'<details class="pc-det rr-more"><summary>More reasons</summary><ul class="why">'+rest.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></details>':'';
  if(!why.length)return (ft.length?'<div class="rx-n rr-ft">'+ft.join(' &middot; ')+'</div>':'')+more;
  return rrCard({conf:conf,why:why,risk:risk,ft:ft.join(' &middot; ')})+more;
}
/* the one short line under a closed move: games for each side and the open lineup spot it fills */
function gpShort(m){
  var a=lastN(m.add.n),d=lastN(m.drop.n),ga=m.ga!=null?m.ga:m.games,gd=m.gd,
      gw=function(n){return n===1?'1 game':n+' games';};
  if(ga==null)return m.why1||'';
  var s=gw(ga)+(m.ir?' left; '+d+' goes to IR':(gd!=null?' to '+d+'’s '+gd:' left'));
  var fx=(m.why_add||[]).map(function(x){return /^Fills an empty (\w+) lineup slot on (\d+) of the (\d+) days/.exec(x);}).filter(Boolean)[0];
  if(fx){var k=+fx[2],n=+fx[3];
    s+=' · fills an empty '+fx[1]+' spot'+(k===n?(n===2?' both nights':n>2?' every night':''):' '+k+' of '+n+' nights');}
  return s;
}
function reasonsHtml(m){
  var h='';
  if(m.why_add&&m.why_add.length)h+='<div class="why"><b>Why add:</b><ul>'+m.why_add.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></div>';
  if(m.why_drop&&m.why_drop.length)h+='<div class="why"><b>'+(m.ir?'Why IR:':'Why drop:')+'</b><ul>'+m.why_drop.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></div>';
  var lt=ltLines(m);
  if(lt.length)h+='<div class="why"><b>Long term:</b><ul>'+lt.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></div>';
  return h;
}
function auditHtml(){
  var A2=(D.streams&&D.streams.audit)||[];
  var core=D.mine.filter(function(p){return p.cls==='core';}).map(function(p){return p.n;});
  var h='<div class="card"><h2>Your roster: core players and streamers</h2>';
  if(core.length)h+='<div class="muted">Core, never suggested as drops: '+core.map(function(n){return esc(n);}).join(', ')+'</div>';
  if(!A2.length)return h+'<div class="good" style="margin-top:6px">No skater on your roster has a weak or slipping role right now.</div></div>';
  A2.forEach(function(a){
    h+='<div class="step"><div class="num" style="background:'+(a.cls==='watch'?'var(--amber)':'var(--gray)')+'">'+(a.cls==='watch'?'!':'S')+'</div><div>'
    +'<div><a class="pl" data-id="'+a.id+'">'+esc(a.n)+'</a> <span class="muted">('+esc(a.pos)+', '+esc(a.tm)+', '+esc(a.slot)+')</span> <b>'+esc(rlTxt(a.rl))+'</b> <span class="'+(a.cls==='watch'?'warn':'muted')+'">'+(a.cls==='watch'?'watch: role has slipped':'streamer: replaceable role')+'</span></div>'
    +'<ul class="why">'+a.why.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul>';
    if(a.repl&&a.repl.length)h+='<div class="why"><b>Better options:</b> '+a.repl.map(function(r){return '<a class="pl" data-id="'+r.id+'">'+esc(r.n)+'</a> ('+esc(r.rl||'')+', '+esc(r.tm)+', '+r.gl+' gm left, about '+f(r.e,1)+' pts this week)';}).join(' &middot; ')+'</div>';
    h+='</div></div>';});
  return h+'</div>';
}
var WI={add:'',drop:'',day:0,addQ:'',dropQ:''};
function wiDay(act){
  var F=[],Dn=[],G=[];
  act.forEach(function(a){(a.g==='F'?F:(a.g==='D'?Dn:G)).push(a.v);});
  var desc=function(a,b){return b-a;},sum=function(a){return a.reduce(function(x,y){return x+y;},0);};
  F.sort(desc);Dn.sort(desc);G.sort(desc);
  var rest=F.slice(9).concat(Dn.slice(5)).sort(desc);
  return sum(F.slice(0,9))+sum(Dn.slice(0,5))+(rest.length?rest[0]:0)+sum(G.slice(0,2));
}
function wiFind(L,id){return L.filter(function(x){return String(x.id)===String(id);})[0];}
function wiLine(p,label){
  var bits=[esc(p.tm)];if(p.rl)bits.push(esc(rlTxt(p.rl)));
  return '<div class="wi-row"><span class="wi-lbl">'+label+'</span>'+avHtml(p.id,p.tm)+'<div class="wi-nm"><a class="pl" data-noav="1" data-id="'+p.id+'">'+esc(p.n)+'</a>'
    +'<span class="muted">'+bits.join(' · ')+'</span></div><div class="wi-pt"><b>'+f(p.e,1)+'</b><span class="muted">'+p.gl+' gm</span></div></div>';
}
function wiResult(){
  var W=(D.streams&&D.streams.whatif)||null;
  if(!W)return '';
  var a=wiFind(W.fas,WI.add),d=wiFind(W.mine,WI.drop);
  if(!a||!d)return '<div class="muted" style="margin-top:8px">Pick a free agent to add and one of your players to drop.</div>';
  var n=W.days.length,st=Math.max(Math.min(WI.day,n-1),Math.min(LK.first(),n-1)),base=0,aft=0,rows='';
  for(var i=0;i<n;i++){
    var act=W.mine.map(function(p){return {g:p.grp,v:p.v[i],id:p.id};});
    var b=wiDay(act);
    var c=wiDay(i>=st?act.filter(function(x){return x.id!==d.id;}).concat([{g:a.grp,v:a.v[i],id:a.id}]):act);
    base+=b;aft+=c;
    if(!LK.closed(i))rows+='<tr><td>'+esc(W.days[i])+'</td><td>'+f(b,1)+'</td><td>'+(i>=st?f(c,1):'-')+'</td><td>'+(i>=st?sgn(c-b,1):'-')+'</td></tr>';
  }
  var diff=aft-base,lt=ltAssess(ALL[d.id]||d,ALL[a.id]||a);
  var h='<div class="wi-head"><span class="big">'+sgn(diff,1)+'</span><span class="muted">pts this week</span></div>';
  h+='<div class="wi-pair">'+wiLine(a,'Add')+wiLine(d,'Drop')+'</div>';
  if(a.st==='WAIVERS'&&st===0)h+='<div class="why warn">He is on waivers, so he cannot be added today. Pick a later start day.</div>';
  var wk=diff>=1?'Helps this week':(diff>-1?'About even this week':'Costs you this week');
  var ltw=!lt?'':(lt.v==='none'?'no real long-term downside':(lt.v==='small'?'a small long-term cost (about '+f(lt.pts,1)+' pts)':'a real long-term cost (about '+f(lt.pts,1)+' pts)'));
  var joiner=!lt?'.':((diff>=1)===(lt.v==='none')?', with '+ltw+'.':', but '+ltw+'.');
  if(lvNow()!=='scout')h+='<div class="wi-verdict">'+wk+joiner+'</div>';   /* Scout: the numbers, no verdict */
  else if(lt)h+='<div class="why muted">Long term: '+(lt.v==='none'?'no real cost':'about '+f(lt.pts,1)+' pts'+(lt.v==='small'?', small':''))+'.</div>';
  if(d.rp&&d.ppg!=null&&d.ppg<0.9*d.rp&&lvNow()!=='scout'){
    if(d.cls==='watch'||d.rl==='Off lines'||(d.tr!=null&&d.tr<=-2))h+='<div class="why muted">'+esc(d.n.split(' ').pop())+'\'s role or ice time is shrinking, so a bounce-back is less likely.</div>';
    else h+='<div class="why muted">'+esc(d.n.split(' ').pop())+'\'s role looks intact. If you\'d rather hold him, bench him this week instead.</div>';
  }
  if(ALL[a.id]&&ALL[d.id])h+='<div style="margin:10px 0 2px">'+cmpBtn(ALL[a.id],ALL[d.id],'Compare '+shortName(a.n)+' and '+shortName(d.n))+'</div>';
  if(lt){
    var why=lt.lines.slice(0,-1);
    h+='<details class="pc-det lt-det"><summary>Long term '+ltPill(lt)+'</summary><ul class="why">'+why.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></details>';
  }
  h+='<details class="pc-det"><summary>Day by day</summary><div style="overflow-x:auto"><table style="margin-top:6px"><tr><th>Day</th><th>Before</th><th>After</th><th>Change</th></tr>'+rows+'</table></div></details>';
  return h;
}
/* ---------- searchable pickers for Try a swap ---------- */
function wiNorm(x){var t=String(x==null?'':x).toLowerCase();return t.normalize?t.normalize('NFD').replace(/[\u0300-\u036f]/g,''):t;}
function wiSuggest(){
  var W=(D.streams&&D.streams.whatif)||{mine:[],fas:[]},S=D.streams||{};
  var pairs={},addRank={},dropRank={},k=0;
  function note(m){
    k++;
    var a=m.add.id,d=m.drop.id;
    (pairs[d]=pairs[d]||[]).push(a);
    if(addRank[a]==null)addRank[a]=k;
    if(dropRank[d]==null)dropRank[d]=k;
  }
  var gp=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):D.gameplan;
  var sp=(typeof lkPlan==='function'&&S.plan)?lkPlan(S.plan):S.plan;
  /* Scout: no "Suggested adds/drops" in the pickers, just best this week first and weakest first (2026-12-19) */
  var sco=lvNow()==='scout';
  if(gp&&!sco)(gp.moves||[]).forEach(note);
  if(sp&&!sco){(sp.moves||[]).forEach(note);(sp.marginal||[]).forEach(note);}
  if(!sco)(S.audit||[]).forEach(function(a){
    k++;if(dropRank[a.id]==null)dropRank[a.id]=k+50;
    (a.repl||[]).forEach(function(r){(pairs[a.id]=pairs[a.id]||[]).push(r.id);if(addRank[r.id]==null)addRank[r.id]=k+50;});
  });
  (S.week||[]).forEach(function(r){k++;if(addRank[r.id]==null)addRank[r.id]=k+100;});
  return {pairs:pairs,addRank:addRank,dropRank:dropRank};
}
function wiOptions(kind){
  var W=(D.streams&&D.streams.whatif)||{mine:[],fas:[]},sg=wiSuggest(),q=wiNorm(kind==='add'?WI.addQ:WI.dropQ).trim();
  var list=kind==='add'?W.fas:W.mine,groups=[];
  function match(p){
    if(!q)return true;
    var hay=wiNorm(p.n+' '+p.pos+' '+p.tm);
    return q.split(/\s+/).every(function(t){return hay.indexOf(t)>=0;});
  }
  var rows=list.filter(match);
  var sel=kind==='add'?WI.drop:WI.add;
  var pairIds=(kind==='add'&&sel&&sg.pairs[sel])?sg.pairs[sel]:[];
  var rank=kind==='add'?sg.addRank:sg.dropRank,taken={};
  function take(label,arr){arr=arr.filter(function(p){return !taken[p.id];});arr.forEach(function(p){taken[p.id]=1;});if(arr.length)groups.push({t:label,l:arr});}
  if(kind==='add'){
    if(pairIds.length){
      var dn=(wiFind(W.mine,sel)||{}).n||'this player';
      take('Suggested to replace '+dn,rows.filter(function(p){return pairIds.indexOf(p.id)>=0;}).sort(function(x,y){return (sg.addRank[x.id]||999)-(sg.addRank[y.id]||999);}));
    }
    take('Suggested adds',rows.filter(function(p){return rank[p.id]!=null;}).sort(function(x,y){return rank[x.id]-rank[y.id];}));
    take(q?'Matches':'All free agents, best this week first',rows.slice().sort(function(x,y){return y.e-x.e||y.out-x.out;}));
  }else{
    take('Suggested drops',rows.filter(function(p){return rank[p.id]!=null;}).sort(function(x,y){return rank[x.id]-rank[y.id];}));
    take(q?'Matches':'Your roster, weakest first',rows.slice().sort(function(x,y){return x.out-y.out;}));
  }
  return groups;
}
function wiOptHtml(p,kind){
  var av=(typeof avHtml==='function')?avHtml(p.id,p.tm):'';
  return '<div class="opt2" data-pick="'+kind+'" data-id="'+p.id+'">'+av+'<div class="nm"><b>'+esc(p.n)+'</b><span>'+esc(p.pos)+' &middot; '+esc(p.tm)+injChip(p)+(p.rl?' &middot; '+esc(rlTxt(p.rl)):'')+' &middot; '+p.gl+' gm left</span></div><div class="pt">'+f(p.e,1)+' pts</div></div>';
}
function wiListHtml(kind){
  var gs=wiOptions(kind),h='';
  gs.forEach(function(g){h+='<div class="gh2">'+esc(g.t)+'</div>'+g.l.slice(0,kind==='add'?80:40).map(function(p){return wiOptHtml(p,kind);}).join('');});
  return h||'<div class="none">No players match that search.</div>';
}
function wiPicker(kind){
  var W=(D.streams&&D.streams.whatif)||{mine:[],fas:[]};
  var id=kind==='add'?WI.add:WI.drop,p=wiFind(kind==='add'?W.fas:W.mine,id);
  var label=kind==='add'?'Add (free agent)':'Drop (your player)';
  var ph=kind==='add'?'Search free agents':'Search your roster';   /* the longer hint was cut off mid-word at phone width */
  return '<div class="cb" data-kind="'+kind+'"><label>'+label+'</label><div class="cbin"><input type="text" class="cbq" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" placeholder="'+ph+'" value="'+esc(p?p.n:'')+'">'+(id?'<button type="button" class="cbx" data-clear="'+kind+'" aria-label="Clear">&times;</button>':'')+'</div><div class="cbl" style="display:none"></div></div>';
}
function whatifHtml(){
  var W=(D.streams&&D.streams.whatif)||null;
  if(!W)return '';
  var h='<div class="card"><h2>Try a swap</h2><div class="muted">Search or pick a free agent and one of your players. It re-scores your best daily lineup for the rest of the week with and without the swap.'+(lvNow()==='scout'?'':' Players your plan suggests are listed first.')+' Injured free agents are not listed.</div>'+mvOutNote('swap');
  h+=wiPicker('drop')+wiPicker('add');
  h+='<div style="margin-top:10px"><label class="muted">Starting <select id="wiDay">'
    +W.days.map(function(x,i){if(LK.closed(i))return '';return '<option value="'+i+'"'+(i===Math.max(WI.day,LK.first())?' selected':'')+'>'+esc(x)+'</option>';}).join('')
    +'</select></label></div>';
  return h+'<div id="wiOut">'+wiResult()+'</div></div>';
}
function wiOpen(box,keepQ){
  var kind=box.getAttribute('data-kind'),l=box.querySelector('.cbl');
  var was=l.style.display==='block'&&!l.classList.contains('cbl-out');
  clearTimeout(l._t);l.classList.remove('cbl-out');
  l.innerHTML=wiListHtml(kind);l.style.display='block';
  if(!was&&!RM){l.classList.remove('cbl-in');void l.offsetWidth;l.classList.add('cbl-in');}   /* grows from under the field like an iOS menu; typing only refreshes it */
  var first=l.querySelector('.opt2');if(first)first.classList.add('act');
  if(!keepQ&&box.scrollIntoView)setTimeout(function(){try{box.scrollIntoView({block:'start',behavior:'smooth'});}catch(e){}},60);
}
function wiClose(box){
  var l=box.querySelector('.cbl');if(!l||l.style.display==='none'||!l.style.display)return;
  if(RM){l.style.display='none';return;}
  clearTimeout(l._t);l.classList.remove('cbl-in');l.classList.add('cbl-out');
  l._t=setTimeout(function(){l.style.display='none';l.classList.remove('cbl-out');},190);
}
function wiPick(kind,id){
  if(kind==='add'){WI.add=id;WI.addQ='';}else{WI.drop=id;WI.dropQ='';}
  var box=document.querySelector('.cb[data-kind="'+kind+'"]');
  var W=(D.streams&&D.streams.whatif)||{mine:[],fas:[]};
  var p=wiFind(kind==='add'?W.fas:W.mine,id);
  if(box){
    box.querySelector('.cbq').value=p?p.n:'';
    var inb=box.querySelector('.cbin'),x=inb.querySelector('.cbx');
    if(id&&!x)inb.insertAdjacentHTML('beforeend','<button type="button" class="cbx" data-clear="'+kind+'" aria-label="Clear">&times;</button>');
    if(!id&&x)inb.removeChild(x);
    wiClose(box);box.querySelector('.cbq').blur();
  }
  var o=document.getElementById('wiOut');if(o)o.innerHTML=wiResult();
}
document.addEventListener('focusin',function(e){
  var t=e.target;
  if(t&&t.classList&&t.classList.contains('cbq')){
    var box=t.closest('.cb');
    if(t.value&&!(box.getAttribute('data-kind')==='add'?WI.addQ:WI.dropQ))t.select();
    wiOpen(box);
  }
});
document.addEventListener('input',function(e){
  var t=e.target;
  if(t&&t.classList&&t.classList.contains('cbq')){
    var box=t.closest('.cb'),kind=box.getAttribute('data-kind');
    if(kind==='add')WI.addQ=t.value;else WI.dropQ=t.value;
    wiOpen(box,true);
  }
});
document.addEventListener('keydown',function(e){
  var t=e.target;
  if(!t||!t.classList||!t.classList.contains('cbq'))return;
  var box=t.closest('.cb'),l=box.querySelector('.cbl'),opts=[].slice.call(l.querySelectorAll('.opt2')),i=opts.findIndex(function(x){return x.classList.contains('act');});
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){
    e.preventDefault();if(l.style.display!=='block'||l.classList.contains('cbl-out'))wiOpen(box);
    if(i>=0)opts[i].classList.remove('act');
    i=e.key==='ArrowDown'?Math.min(opts.length-1,i+1):Math.max(0,i-1);
    if(opts[i]){opts[i].classList.add('act');opts[i].scrollIntoView({block:'nearest'});}
  }else if(e.key==='Enter'){
    e.preventDefault();var a=l.querySelector('.opt2.act');if(a)wiPick(box.getAttribute('data-kind'),a.getAttribute('data-id'));
  }else if(e.key==='Escape'){wiClose(box);t.blur();}
});
document.addEventListener('mousedown',function(e){
  var t=e.target;if(!t||!t.closest)return;
  var o=t.closest('.opt2[data-pick]');
  if(o){e.preventDefault();wiPick(o.getAttribute('data-pick'),o.getAttribute('data-id'));return;}
  var x=t.closest('[data-clear]');
  if(x){e.preventDefault();var k=x.getAttribute('data-clear');if(k==='add')WI.addQ='';else WI.dropQ='';wiPick(k,'');var b=document.querySelector('.cb[data-kind="'+k+'"] .cbq');if(b)b.focus();return;}
  if(!t.closest('.cb'))[].forEach.call(document.querySelectorAll('.cb'),wiClose);
});
document.addEventListener('touchstart',function(e){
  var t=e.target;if(!t||!t.closest)return;
  if(!t.closest('.cb'))[].forEach.call(document.querySelectorAll('.cb'),wiClose);
},{passive:true});
document.addEventListener('change',function(e){
  var t=e.target;
  if(!t||t.id!=='wiDay')return;
  WI.day=parseInt(t.value,10)||0;
  var o=document.getElementById('wiOut');
  if(o)o.innerHTML=wiResult();
});
function weekHtml(){
  var W=(D.streams&&D.streams.week)||[];
  if(!W.length)return '';
  var h='<div class="card"><h2>Best adds for the rest of this week</h2><div class="muted">Ranked by total expected points over the games left this week (schedule and opponents included). Only first-line, first-pair or first power-play players are listed.</div>';
  ['F','D'].forEach(function(g){
    var L=W.filter(function(r){return r.grp===g;});
    if(!L.length)return;
    h+='<div style="margin-top:10px"><b>'+(g==='F'?'Forwards':'Defensemen')+'</b></div>';
    L.forEach(function(r){
      h+='<div style="margin-top:6px"><a class="pl" data-id="'+r.id+'">'+esc(r.n)+'</a> <span class="muted">'+esc(r.pos)+' '+esc(r.tm)+(r.rl?' &middot; '+esc(rlTxt(r.rl)):'')+'</span> &middot; <b>'+f(r.e,1)+' pts</b> &middot; '+r.gl+' game'+(r.gl===1?'':'s')+(r.w?' <span class="warn">(waivers)</span>':'')+'<div class="why">'+esc(r.opps)+'</div></div>';
    });
  });
  return h+'</div>';
}
function auditHtml4(){
  var A2=(D.streams&&D.streams.audit)||[];
  var h='<div class="card"><h2>Your roster: who to look at this week</h2>';
  if(A2.length)h+='<div class="muted">'+(lvNow()==='scout'?'Skaters who are underperforming for their role, have a light schedule, or may be losing ice time, with the numbers behind it.'
    :'Skaters who are underperforming for their role, have a light schedule, or may be losing ice time. Not automatic drops: the move plan only suggests them when a replacement clearly pays off.')+'</div>';
  else h+=rnHtml({k:'hold',t:'Every skater is earning his spot',s:'Nobody is slipping down the lineup, cooling off or sitting out a light week. If that changes, he shows up here with who could replace him.'},'rn-sm');
  /* matchup-sheet style (2026-12-13): one row per flagged player with his points this week in a right-hand column,
     the reason as one plain line, and the better options as small rows whose points sit in the same column */
  function auRl(t){return String(t).replace(/\b[FD]\d(?: - PP\d)?\b/g,function(m){return rlTxt(m);});}
  if(A2.length)h+='<div class="au2-k"><span></span><span>Pts this week</span></div>';
  A2.forEach(function(a){
    var tg=(a.rl?[esc(rlTxt(a.rl))]:[]).concat(a.tags.map(function(t){return '<span class="'+(t.k==='under'||t.k==='role'?'warn':'')+'">'+esc(t.t)+'</span>';}));
    h+='<div class="au2"><div class="au2-h" data-pr="'+a.id+'">'+avHtml(a.id,a.tm)+'<div class="au2-m"><div class="au2-n"><a class="pl" data-noav="1" data-id="'+a.id+'">'+esc(a.n)+'</a><i class="rd-ps">'+esc(a.pos)+(rdSlNow(ALL[a.id]||a)==='BN'?' &middot; Bench':'')+'</i></div>'
      +'<div class="au2-s">'+tg.join(' &middot; ')+'</div></div><b class="au2-v">'+f(a.e,1)+'</b></div>'
      +a.why.map(function(x){return '<div class="au2-w">'+esc(auRl(x))+'</div>';}).join('');
    if(a.repl&&a.repl.length&&lvNow()!=='scout')h+='<div class="au2-o"><div class="au2-ot">Better this week</div>'+a.repl.map(function(r){
      return '<div class="au2-r" data-pr="'+r.id+'"><div class="au2-rm"><a class="pl" data-noav="1" data-id="'+r.id+'">'+esc(r.n)+'</a><span>'+esc(r.tm)+(r.rl?' &middot; '+esc(rlTxt(r.rl)):'')+' &middot; '+r.gl+' gm</span></div><b class="au2-v good">'+f(r.e,1)+'</b></div>';}).join('')+'</div>';
    h+='</div>';});
  h+='</div>';
  return h+whatifHtml()+weekHtml();
}
var ST={pos:'All'};
function streamsRender(){
  var S=D.streams,h='';
  if(!S){$('#t-streams').innerHTML='<div class="card">Streaming data is not available right now.</div>';return;}
  var pl=lkPlan(S.plan);
  h+='<div class="card"><h2>Best use of your moves this week</h2>'+lkNote(pl);
  if(!pl.moves.length)h+='<div class="muted">No add is worth a move right now ('+pl.moves_left+' moves left). Your lineup already beats everything available.</div>';
  else{
    h+='<div><span class="big">+'+f(pl.gain,1)+'</span> <span class="muted">projected points from '+pl.moves.length+' of your '+pl.moves_left+' remaining moves (about '+f(pl.base,0)+' to '+f(pl.total,0)+' for the rest of the matchup)</span></div>';
    pl.moves.forEach(function(m,i){
      h+='<div class="step"><div class="num">'+(i+1)+'</div><div><div><b>'+esc(m.day)+'</b>: add <a class="pl" data-id="'+m.add.id+'">'+esc(m.add.n)+'</a> <span class="muted">('+esc(m.add.pos)+', '+esc(m.add.tm)+', '+m.games+' game'+(m.games===1?'':'s')+' left)</span>'+(m.waiver?' <span class="warn">on waivers, claim the day before</span>':'')+'</div>'
      +'<div>drop <a class="pl" data-id="'+m.drop.id+'">'+esc(m.drop.n)+'</a> <span class="muted">('+esc(m.drop.pos)+', '+esc(m.drop.tm)+')</span> &middot; <span class="good">'+gT(m.gain)+'</span></div>'+reasonsHtml(m)+'</div></div>';});
  }
  h+=marginalHtml(pl);
  h+='<div class="muted" style="margin-top:8px">The plan checks every free agent on every remaining day against every player you could drop, then picks moves one at a time that add the most points to your best daily lineup. It accounts for how many games each team plays and how tough the opponents are, and stops when a move is not worth it. Stars and anyone producing for you are never suggested as drops. Players who are underperforming for their role, have a light schedule this week, or are on your watch list can be dropped for a normal gain (1+ point after allowing for what you give up). Healthy top-role players can be dropped only for a bigger gain (2+ points). Every forward or defenseman added must be on a top-six line, top-four pair or first power-play unit. Options below the bar are listed separately as marginal. '+(pl.used_known?'':pfN()+' did not report your adds used, so it assumes none. ')+'Later steps assume the earlier ones were made.</div></div>';
  h+=auditHtml4();
  h+='<div class="card"><h2>Best skater streams by day</h2><div class="controls"><span id="stPos"></span></div><div class="chips">';
  S.days.forEach(function(d,i){
    if(LK.closed(i))return;
    var list=S.rows.filter(function(r){return r.i===i&&(ST.pos==='All'||r.grp===ST.pos);}).sort(function(a,b){return b.e-a.e;}).slice(0,ST.pos==='All'?8:6);
    h+='<div class="chip" style="min-width:270px"><div class="d">'+esc(d)+'</div>';
    if(!list.length)h+='<div class="m muted">No games</div>';
    list.forEach(function(r){
      h+='<div class="m"><a class="pl" data-id="'+r.id+'">'+esc(r.n)+'</a> <span class="muted">'+esc(r.pos)+' '+esc(r.tm)+'</span>'+(r.rl?' <span class="muted">'+esc(rlTxt(r.rl))+'</span>':'')+' '+(r.h?'vs':'@')+' '+esc(r.o)+' <span class="'+(r.tag==='weak'?'good':(r.tag==='strong'?'warn':'muted'))+'">'+(r.tag==='weak'?'soft':(r.tag==='strong'?'tough':'avg'))+'</span> &middot; <b>'+f(r.e,1)+'</b> &middot; '+r.gl+' gm left'+(r.w?' <span class="warn">(waivers)</span>':'')+'</div>';});
    h+='</div>';});
  if(LK.first()>=S.days.length)h+='<div class="muted">Every game day left in this matchup week has started, so there is nothing left to add for. Next week\'s streams appear after the next refresh.</div>';
  h+='</div><div class="muted" style="margin-top:8px">Expected points for that day (projected points adjusted for opponent strength and home ice). Players whose teams play more games this week score higher in the move plan above.</div></div>';
  $('#t-streams').innerHTML=h;
  chips('#stPos',['All','F','D'],ST.pos,function(v){ST.pos=v;streamsRender();});
}

function gpMoveHtml(m,i){
  return '<div class="step"><div class="num">'+(i+1)+'</div><div style="flex:1;min-width:0"><div><b>'+esc(m.day)+'</b></div>'+mvCard(m)+'</div></div>';
}
function gpTargets(list,label){
  var h='<div class="chip" style="min-width:290px"><div class="d">'+label+'</div>';
  if(!list.length)h+='<div class="m muted">None clear the role filter</div>';
  list.forEach(function(r){
    h+='<div class="m"><a class="pl" data-id="'+r.id+'">'+esc(r.n)+'</a> <span class="muted">'+esc(r.pos)+' '+esc(r.tm)+' ['+esc(r.role)+']</span> &middot; <b>'+f(r.total,1)+'</b> pts over '+r.games+' gm, from '+esc(r.first.split(' ')[0])+(r.waiver?' <span class="warn">(waivers)</span>':'')+(r.taken?' <span class="good">(in the plan)</span>':'')+'</div>';});
  return h+'</div>';
}
function gameplanRender(){
  /* The Game plan is drawn by uiGamePlan() ("This week's moves" + "See the details"). This keeps the old section empty
     so nothing from the previous layout is shown twice. */
  var el=$('#t-gameplan');if(el)el.innerHTML='';
}

/* ---------- daily lock: once the first game of a day starts, nobody can be added for that day ---------- */
var LK=(function(){
  var C=D.clock||null;
  function etDate(ms){
    try{return new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(ms));}
    catch(e){return new Date(ms).toISOString().slice(0,10);}
  }
  function closed(i,now){
    if(!C)return false;
    now=now||Date.now();
    var l=C.lock[i];
    if(l)return now>=l;
    return !!C.dates[i]&&C.dates[i]<etDate(now);
  }
  function count(){var c=0;if(C)for(var i=0;i<C.dates.length;i++)if(closed(i))c++;return c;}
  function first(){if(!C)return 0;var n=C.dates.length;for(var i=0;i<n;i++)if(!closed(i))return i;return n;}
  function age(){
    if(!C||!C.built)return '';
    var m=Math.max(0,Math.round((Date.now()-C.built)/60000));
    return m<2?' (just now)':(m<90?' ('+m+' min ago)':' ('+Math.round(m/60)+' h ago)');
  }
  function bar(){
    var el=document.getElementById('lockbar');
    if(!el||!C)return;
    var n=C.dates.length,k=count(),fi=first();
    if(wkly()&&D.rules.wlock){            /* weekly-lineup league: one lock for the whole week (league.py) */
      el.innerHTML='<div class="lk-ln">'+(wkLocked()?'Lineups are set for this week. Moves you make now count from next week.'
        :'Set your lineup before '+wkDay(D.rules.wlock)+etTime(D.rules.wlock)+'. It holds all week.')+'</div>';
      return;
    }
    if(!k){el.innerHTML='';return;}
    /* one quiet line, not a warning card (2026-12-10 polish pass: an amber card with a lock emoji showed every evening, and its
       "this was made before puck drop, it updates itself" sentence was the kind of updating banner the rules rule out) */
    var ti=C.dates.indexOf(etDate(Date.now())),started=ti>=0&&closed(ti);
    /* out of moves, it says so instead of pointing you at moves you can't make (2026-12-18) */
    var R=typeof ryNow==='function'?ryNow():{},out=R.ml===0;
    var msg=fi>=n?'Every lineup this week is locked.':out?(started?'Today\u2019s games have started, and your moves are in for the week. From here it\u2019s about who plays.':'Your moves are in for the week. From here it\u2019s about who plays.')
      :(started?'Today\u2019s games have started, so adds are locked. ':'')+'Moves and streams are for '+esc(C.labels[fi])+' onward.';
    el.innerHTML='<div class="lk-ln">'+msg+'</div>';
  }
  function start(){
    bar();
    var last=count();
    setInterval(function(){
      var c=count();
      if(c===last)return;
      last=c;bar();
      try{if(typeof gameplanRender==='function')gameplanRender();}catch(e){}
      try{if(typeof streamsRender==='function')streamsRender();}catch(e){}
      try{if(typeof plannerRender==='function')plannerRender();}catch(e){}
    },30000);
  }
  function sync(){C=D.clock||null;}   /* new data swapped in without a reload (updSwap) */
  return {closed:closed,count:count,first:first,age:age,bar:bar,start:start,sync:sync};
})();
function lkPlan(pl){
  pl=kpApply(pl);
  pl=ewPlan(pl);
  if(!pl||!LK.count())return pl;
  var keep=function(m){return !LK.closed(m.t);};
  var c={};for(var k in pl)c[k]=pl[k];
  c.moves=(pl.moves||[]).filter(keep);
  c.hidden=(pl.moves||[]).length-c.moves.length;
  if(pl.marginal)c.marginal=pl.marginal.filter(keep);
  if(c.hidden){
    c.gain=c.moves.reduce(function(s,m){return s+m.gain;},0);
    if(pl.matchup){var mm={};for(var q in pl.matchup)mm[q]=pl.matchup[q];mm.p_win_after=null;c.matchup=mm;}
  }
  return c;
}
/* moves already made in ESPN from the app leave the plan at once, and moves left counts them (see ewApplyAdd) */
function ewPlan(pl){
  if(!pl||!pl.moves||typeof EW==='undefined'||!EW.used)return pl;
  var c={};for(var k in pl)c[k]=pl[k];
  c.moves=pl.moves.filter(function(m){return !ewGoneOK(m.add.id)&&!(m.drop&&EW.left[m.drop.id]&&Date.now()-EW.left[m.drop.id]<1800000);});
  var n=pl.moves.length-c.moves.length;
  if(n){
    c.gain=c.moves.reduce(function(s,m){return s+m.gain;},0);
    if(c.moves_left!=null&&!c.unlimited)c.moves_left=Math.max(0,c.moves_left-n);
    if(pl.matchup){var mm={};for(var q in pl.matchup)mm[q]=pl.matchup[q];mm.p_win_after=null;c.matchup=mm;}
  }
  if(pl.marginal)c.marginal=pl.marginal.filter(function(m){return !ewGoneOK(m.add.id);});
  return c;
}
function lkNote(pl){
  return (pl&&pl.hidden)?'<div class="why warn" style="margin-bottom:8px">'+pl.hidden+' suggested move'+(pl.hidden===1?'':'s')+' for a day that has already started '+(pl.hidden===1?'was':'were')+' hidden. A fresh plan builds automatically shortly after puck drop.</div>':'';
}

/* ---------- phone app: install hint + push alerts ---------- */
/* NATIVE: running inside the App Store iPhone app (native/ryft.js sets window.RYFT before this file loads) */
var NATIVE=!!(window.RYFT&&window.RYFT.native);
var APPKEY='BIUUEZQFmDcAdIOkdRLbYzUa0dwE69zLw65PNAYcu_K_j1Hi70WwzW8yXtJG3MtBN0_qC1rZ408ec5U1ETWG0kU';
function appStandalone(){return window.navigator.standalone===true||(window.matchMedia&&window.matchMedia('(display-mode: standalone)').matches);}
function appB64(s){var p='='.repeat((4-s.length%4)%4),b=(s+p).replace(/-/g,'+').replace(/_/g,'/'),r=atob(b),o=new Uint8Array(r.length);for(var i=0;i<r.length;i++)o[i]=r.charCodeAt(i);return o;}
function appBox(html){var el=document.getElementById('appbar');if(el)el.innerHTML=html?'<div class="card" style="margin:8px 0;padding:10px 14px">'+html+'</div>':'';}
function appServerKey(){   /* on the always-on server the alert key comes from the server, and the phone is linked automatically */
  return fetch('api/push',{cache:'no-store'}).then(function(r){return r.ok?r.json():null;}).then(function(j){return j&&j.key?j.key:null;}).catch(function(){return null;});
}
function appSame(sub,key){
  try{var k=new Uint8Array(sub.options.applicationServerKey),w=appB64(key);if(k.length!==w.length)return false;for(var i=0;i<k.length;i++)if(k[i]!==w[i])return false;return true;}catch(e){return true;}
}
function appCheck(){   /* stays hidden while alerts work; says what is wrong (and offers a test) when they do not */
  var always=/[?&]alerts\b/.test(location.search);
  fetch('api/alerts',{cache:'no-store'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j)return;
    var last=(j.recent||[]).slice(-1)[0],bad=null;
    if(!j.phones)bad='This phone is not linked to the server yet. Close the app and open it again.';
    else if(!j.on)bad='Alerts are switched off on the server (SEND_ALERTS).';
    else if(last&&last.phones.some(function(p){return !p.ok;}))bad='The last alert did not reach this phone ('+last.phones.filter(function(p){return !p.ok;}).map(function(p){return p.code+' '+p.detail;}).join('; ')+').';
    if(!bad&&!always){appBox('');return;}
    appBox('<b>Alerts:</b> <span class="muted" id="appMsg">'+esc(bad||'Working. Last alert: '+(last?last.title:'none yet')+'.')+'</span> <button class="chip-btn" id="appTest" style="margin-left:6px">Send test alert</button>');
    var b=document.getElementById('appTest');
    if(b)b.addEventListener('click',function(){
      var m=document.getElementById('appMsg');if(m)m.textContent='Sending...';
      fetch('api/alerts/test',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(function(r){return r.json();}).then(function(t){
        if(m)m.textContent=t.ok?'Sent. It should appear in a few seconds.':(t.why||('Not delivered: '+(t.errors||[]).join('; ')||'unknown'));
      }).catch(function(){if(m)m.textContent='Could not reach the server.';});
    });
  }).catch(function(){});
}
/* The iPhone app (native/, window.RYFT): alerts come from Apple's own push (apns.py on the server) instead of Web Push.
   Same card on Today while they're off; once allowed, the phone's device token is linked every time the app opens. */
function appNative(){
  var seen=false;
  if(!appNative.on){appNative.on=1;     /* checked again each time the app comes back, so the card can't stay missing */
    document.addEventListener('visibilitychange',function(){if(!document.hidden)appNative();});}
  setTimeout(function(){if(!seen&&!appNative.retried){appNative.retried=1;appNative();}},3000);  /* a startup check the phone never answered */
  RYFT.push.state().then(function(st){seen=true;
    if(st==='denied'){appBox('<span class="muted">Alerts are blocked. On iPhone: Settings, Notifications, Ryft.</span>');return;}
    if(st!=='granted'){
      appBox('<b>Daily alerts:</b> get the day\'s best move on your phone each morning. <button class="chip-btn" id="appOn" style="margin-left:6px">Turn on alerts</button><span id="appMsg" class="muted"></span>');
      var b=document.getElementById('appOn');
      if(b)b.addEventListener('click',function(){RYFT.push.ask().then(function(ok){
        if(!ok){var m=document.getElementById('appMsg');if(m)m.textContent=' Not allowed.';return;}
        appBox('&#128276; <b>Alerts are on.</b> <span class="muted">You\'re all set. Nothing else to do.</span>');});});
      return;
    }
    appBox('');RYFT.push.link();appPushCheck();
  }).catch(function(){});
}
/* Belt and braces for the iPhone app's push sign-up (2026-12-19: alerts went to a device ID from an older build and
   the app stopped sending a fresh one). Once per launch: ask Apple for this phone's current ID straight through the
   PushNotifications plugin, hand it to the server, and log each step (or Apple's refusal) so a silent phone can be
   traced from the server log. */
function appPushCheck(){
  if(appPushCheck.done)return;appPushCheck.done=1;
  var C=window.Capacitor,PN=C&&C.Plugins&&C.Plugins.PushNotifications;
  var say=function(b){try{fetch('api/push/check',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).catch(function(){});}catch(e){}};
  if(!PN||!PN.register){say({step:'no push plugin'});return;}
  try{
    PN.addListener('registration',function(t){var v=t&&t.value;say({step:'apple gave an id',token:v||''});
      if(v)Promise.resolve(RYFT.native&&C.Plugins.RyftNative?C.Plugins.RyftNative.info():{}).catch(function(){return {};}).then(function(i){
        fetch('api/subscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({apns:v,env:(i&&i.apnsEnv)||'production'})}).catch(function(){});});});
    PN.addListener('registrationError',function(e){say({step:'apple refused',error:(e&&(e.error||e.message))||String(e)});});
  }catch(e){say({step:'listener failed',error:String(e)});}
  say({step:'asking apple'});
  PN.register().catch(function(e){say({step:'register failed',error:String(e&&e.message||e)});});
}
function appRender(done){
  if(NATIVE)return appNative();
  var mobile=/iPhone|iPad|iPod|Android/i.test(navigator.userAgent);
  var canPush=('serviceWorker' in navigator)&&('PushManager' in window)&&('Notification' in window);
  if(!canPush){
    appBox(mobile&&!appStandalone()?'<b>Get this as an app:</b> tap the Share button, choose <b>Add to Home Screen</b>, then open it from your home screen to turn on alerts.':'');
    return;
  }
  navigator.serviceWorker.ready.then(function(reg){
    return appServerKey().then(function(srvKey){
      return reg.pushManager.getSubscription().then(function(sub){
        if(sub&&srvKey&&!appSame(sub,srvKey))return sub.unsubscribe().then(function(){return null;});
        return sub;
      }).then(function(sub){
        if(Notification.permission==='denied'){appBox('<span class="muted">Alerts are blocked. On iPhone: Settings, Notifications, Ryft.</span>');return;}
        if(!sub){
          appBox('<b>Daily alerts:</b> get the day\'s best move on your phone each morning. <button class="chip-btn" id="appOn" style="margin-left:6px">Turn on alerts</button><span id="appMsg" class="muted"></span>');
          var b=document.getElementById('appOn');
          if(b)b.addEventListener('click',function(){
            var m=document.getElementById('appMsg');
            Notification.requestPermission().then(function(p){
              if(p!=='granted'){if(m)m.textContent=' Not allowed.';return;}
              return reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:appB64(srvKey||APPKEY)}).then(function(s){
                if(!srvKey)return appRender();
                return fetch('api/subscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(s)}).then(function(r){return r.json();}).then(function(j){
                  appBox(j&&j.ok?'&#128276; <b>Alerts are on.</b> <span class="muted">You\'re all set. Nothing else to do.</span>':'<span class="muted">Alerts turned on, but the server did not save this phone. Try again.</span>');
                });
              });
            }).catch(function(e){if(m)m.textContent=' Could not turn on alerts ('+(e&&e.message||e)+').';});
          });
          return;
        }
        if(srvKey){   /* quietly (re)register this phone with the server every time the app opens */
          fetch('api/subscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(sub)}).catch(function(){})
            .then(function(){return new Promise(function(r){setTimeout(r,2500);});}).then(appCheck);   /* give the confirmation push a moment, then see how it went */
          appBox('');return;
        }
        if(!/[?&]setup\b/.test(location.search)){appBox('');return;}   /* GitHub Pages: alerts already on, hide the box (add ?setup to the address to bring the phone code back) */
        var code=JSON.stringify(sub);
        appBox('&#128276; <b>Alerts are on for this phone.</b> <button class="chip-btn" id="appCopy" style="margin-left:6px">Copy phone code</button><span id="appMsg" class="muted"></span>'
          +'<div class="muted" style="margin-top:4px">The phone code is only needed once, to link this phone to the daily build.</div>'
          +'<textarea id="appCode" readonly rows="3" style="display:none;width:100%;margin-top:6px;font-size:11px">'+esc(code)+'</textarea>');
        var c=document.getElementById('appCopy');
        if(c)c.addEventListener('click',function(){
          var m=document.getElementById('appMsg'),t=document.getElementById('appCode');
          var show=function(){t.style.display='block';t.focus();t.select();if(m)m.textContent=' Select all and copy.';};
          if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(code).then(function(){if(m)m.textContent=' Copied.';},show);}else{show();}
        });
      });
    });
  }).catch(function(){});
}
function appStart(){
  if(NATIVE){appRender();return;}                 /* the iPhone app has its files built in: no service worker */
  if('serviceWorker' in navigator){try{navigator.serviceWorker.register('sw.js').then(appRender,appRender);}catch(e){appRender();}}else{appRender();}
}

/* ---------- UI layer: grouped tabs, headshots, collapsible cards ---------- */
var UI={view:'today',sub:{},open:{},booted:false,photos:true};
try{UI.open=JSON.parse(localStorage.getItem('fh_open')||'{}')||{};}catch(e){UI.open={};}
var ICON={
  today:'<svg viewBox="0 0 24 24"><path d="M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>',
  moves:'<svg viewBox="0 0 24 24"><path d="M7 4L3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7"/></svg>',
  roster:'<svg viewBox="0 0 24 24"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
  players:'<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>',
  league:'<svg viewBox="0 0 24 24"><path d="M5 21V10M12 21V3M19 21v-7"/></svg>'
};
/* each sub-view lists its cards by title: [title, startsCollapsed] */
var VIEWS=[
 {id:'today',label:'Today',subs:[{id:'main',label:'Today',cards:[['Today'],['Week recap'],['Track record']]}]},
 {id:'moves',label:'Moves',subs:[
   {id:'plan',label:'Game plan',cards:[['This week\'s moves'],['Next week preview'],['See the details',1]]},
   {id:'swap',label:'Swap lab',cards:[['Try a swap'],['Your roster: who to look at this week']]},
   {id:'streams',label:'Streams',cards:[['Best skater streams by day'],['Best adds for the rest of this week'],['Streaming goalies by day'],['Best stream targets for the week',1]]}]},
 {id:'roster',label:'Roster',subs:[
   {id:'team',label:'My team',cards:[['My roster']]},
   {id:'week',label:'Schedule',cards:[['Schedule advantage'],['Your week at a glance']]}]},
 {id:'players',label:'Players',subs:[{id:'main',label:'Players',cards:[['Free agents and waivers']]},{id:'rank',label:'Rankings',cards:[]}]},
 {id:'league',label:'League',subs:[
   {id:'games',label:'Matchups',cards:[['Matchups']]},
   {id:'table',label:'Standings',cards:[['Standings and power rankings']]},
   {id:'trade',label:'Trade lab',cards:[['Playoffs'],['On the trading block'],['Trade finder'],['Trade lab']]}]}
];
/* Scout's Moves opens on its Board, not a Game plan of Ryft's picks (2026-12-19) */
function subLbl(v,y){return v==='moves'&&y.id==='plan'&&typeof lvNow==='function'&&lvNow()==='scout'?'Board':y.label;}
var VMAP={},SPEC={};
VIEWS.forEach(function(v){VMAP[v.id]=v;v.sm={};v.subs.forEach(function(s){v.sm[s.id]=s;s.cards.forEach(function(c){SPEC[c[0]]={v:v.id,s:s.id,c:c[1]||0};});});});
var HOME={overview:'today/main',roster:'roster/team',free:'players/main',trade:'league/trade',planner:'roster/week',gameplan:'moves/plan',streams:'moves/streams',league:'league/table'};
var LEGACY={overview:'today',gameplan:'moves/plan',streams:'moves/streams',planner:'roster/week',free:'players',trade:'league/trade'};

/* Pictures come from ESPN's image resizer at the size they are shown (about 3x for the iPhone screen). The full-size
   files are 20-50 times bigger, and the phone decodes them while you scroll. If the resizer ever fails, the original is
   tried once, then initials (players) or nothing (team logo). */
var ESPN_RS='https://a.espncdn.com/combiner/i?img=';
window.avErr=avErr;                      /* used by the pictures' onerror, which runs outside this script's scope */
function avErr(i){
  if(i._os==null)i._os=i.getAttribute('src');    /* the picture as written: a live repaint compares against this, not the fallback */
  var f=i.getAttribute('data-full');
  if(f){i.removeAttribute('data-full');i.src=f;return;}
  if(i.className==='tl')i.style.display='none';else i.parentNode.className+=' nf';
}
function avHtml(id,tm){
  var lp='/i/teamlogos/nhl/500/'+String(tm||'').toLowerCase()+'.png',hp='/i/headshots/nhl/players/full/'+id+'.png';
  var logo=(tm&&/^[A-Za-z]{2,4}$/.test(tm)&&tm!=='FA')?'<img class="tl" src="'+ESPN_RS+lp+'&w=60&h=60&scale=crop" data-full="https://a.espncdn.com'+lp+'" loading="lazy" alt="" onerror="avErr(this)">':'';
  return '<span class="av" data-pid="'+id+'"><img src="'+ESPN_RS+hp+'&w=300&h=218&scale=crop" data-full="https://a.espncdn.com'+hp+'" loading="lazy" alt="" onerror="avErr(this)">'+logo+'</span>';
}
/* Start fetching a player's headshot and team logo the moment a finger lands on him, so the card that opens a beat later
   already has them (user, 2026-12-15: "photos take a bit" on a player card opened from a matchup). Same URLs as avHtml,
   so the card's own <img> finds them in the cache. */
var AVW={};
function avWarm(id){
  var p=ALL[id];if(!p||AVW[id])return;AVW[id]=1;
  var h=document.createElement('div');h.innerHTML=avHtml(id,p.tm);
  [].forEach.call(h.querySelectorAll('img'),function(i){var w=new Image();w.decoding='sync';w.src=i.getAttribute('src');});
}
document.addEventListener('touchstart',function(e){
  var t=e.target,el=t&&t.closest&&t.closest('[data-mpl],[data-gp],a.pl[data-id],[data-rid],[data-po],[data-psid],[data-rkvid],[data-pr],.av[data-pid]');if(!el)return;
  var id=el.getAttribute('data-pr')||el.getAttribute('data-pid')||el.getAttribute('data-mpl')||el.getAttribute('data-gp')||el.getAttribute('data-id')||el.getAttribute('data-rid')||el.getAttribute('data-po')||el.getAttribute('data-psid')||el.getAttribute('data-rkvid');
  if(id)try{avWarm(id);}catch(x){}
},{passive:true,capture:true});
var decQ=false;
function shortName(n){var s=String(n||'').trim().split(/\s+/);return s.length<2?n:s[0].charAt(0)+'. '+s.slice(1).join(' ');}
function uiDecorate(){
  decQ=false;
  var mob=window.matchMedia&&window.matchMedia('(max-width:720px)').matches;
  $$('a.pl:not([data-av])').forEach(function(a){
    a.setAttribute('data-av','1');
    var id=a.getAttribute('data-id'),p=ALL[id];
    /* no headshot for a name inside a sentence or list item: an inline circle taller than the line pushes lines apart
       and its team-logo badge overlaps the line below */
    if(!a.hasAttribute('data-noav')&&!a.closest('li,.why,p'))a.insertAdjacentHTML('beforebegin',avHtml(id,p&&p.tm));
    else a.setAttribute('data-noav','1');
    if(mob&&a.closest('td')&&!a.hasAttribute('data-noav')&&a.children.length===0){a.title=a.textContent;a.textContent=shortName(a.textContent);}
    prMark(a);
  });
}
/* The whole row opens the player card, and so does his photo, the way an iOS list row works (user, 2026-12-19: "Tapping
   the pfp of the player doesn't open the card. Only the name does... Make this and anything else in the app more
   intuitive like that"). Rows built for it carry data-pr; any other plain row (or table row) about exactly one player
   gets it here. A row that already does something on tap (expands, opens a matchup, checks off) or holds its own
   controls keeps its own behavior; buttons and links inside a data-pr row still do their own thing. */
var PR_OWN='[data-exp],[data-go],[data-mu],[data-gm],[data-mpl],[data-gp],[data-rid],[data-po],[data-psid],[data-rkvid],[data-tpl],[data-tp],[data-tpmu],[data-bfx],[data-cmset],[data-akp],[data-sw],[data-chk],[data-keep],[data-open],[data-tf],[data-ndt],[data-pr],button,label,summary,[role=button],.mhead';
var PR_CTL='button,a,input,select,textarea,label,summary,[role=button],[data-sw],[data-keep],[data-open],[data-chk],[data-cmp],[data-cmset],[data-tp],[data-tpl],[data-mpl],[data-gp],[data-rid],[data-po],[data-psid],[data-rkvid]';
function prMark(a){
  if(a.closest('li,.why,p'))return;
  var r=a.closest('.row,tr,.srow');if(!r||r.closest(PR_OWN)||r.querySelector('button,input,select,label,[data-chk],[data-keep],[data-sw],[role=button]'))return;
  var ids={},n=0;[].forEach.call(r.querySelectorAll('a.pl[data-id]'),function(x){var k=x.getAttribute('data-id');if(!ids[k]){ids[k]=1;n++;}});
  if(n===1&&ALL[a.getAttribute('data-id')])r.setAttribute('data-pr',a.getAttribute('data-id'));
}
document.addEventListener('click',function(e){
  var t=e.target;if(!t||!t.closest)return;
  var av=t.closest('.av[data-pid]'),id,own;
  if(av){
    /* a photo: opens its own player, even inside a row that expands (a move row), unless something around it already
       opens a player card or the photo is the card's own header */
    own=av.parentElement&&av.parentElement.closest(PR_CTL+',[data-pr],.mhead');
    id=av.getAttribute('data-pid');
    if(own&&!own.matches('[data-exp],[data-bfx]')&&own.getAttribute('data-pr')!==id)return;
  }else{
    var r=t.closest('[data-pr]');if(!r)return;
    own=t.closest(PR_CTL);if(own&&r.contains(own)&&own!==r)return;   /* an inner button or link answers for itself */
    id=r.getAttribute('data-pr');
  }
  var p=ALL[id];if(!p)return;
  e.stopPropagation();e.preventDefault();modal(p);
},true);
function uiTitle(c){var h=c.querySelector('h2');return h?h.textContent.trim():'';}
function uiBuild(){
  var secs=$$('section[id^="t-"]'),last=secs[secs.length-1],wrap=last.parentNode;
  var ui=document.createElement('div');ui.id='ui';
  ui.innerHTML='<div id="snav"></div>'+VIEWS.map(function(v){
    return '<div class="uview" id="v-'+v.id+'">'+v.subs.map(function(s){return '<div class="usub" id="s-'+v.id+'-'+s.id+'"></div>';}).join('')+'</div>';}).join('');
  wrap.insertBefore(ui,last.nextSibling);
  try{UI.photos=localStorage.getItem('fh_photos')!=='off';}catch(e){}
  uiPhotos();
  try{apApply();}catch(e){}           /* again now the data is in: "Your team" needs your logo's color */
  glBuild();
}
function uiPhotos(){
  document.body.classList.toggle('nophoto',!UI.photos);
  var b=document.getElementById('phSw');if(b)b.checked=!!UI.photos;
}
function uiNext(c){
  var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null;
  if(!P||typeof gpMoveHtml!=='function')return;
  var mv=P.moves.slice(0,2),h='<h2>Next moves</h2>';
  if(!mv.length)h+='<div class="muted">No move adds points after what you would give up right now. Streams has the best daily pickups.</div>';
  else mv.forEach(function(m,i){h+=gpMoveHtml(m,i);});
  h+='<div class="goto"><button type="button" class="chip-btn" data-go="moves/plan">Full game plan</button><button type="button" class="chip-btn" data-go="moves/swap">Try a swap</button></div>';
  c.innerHTML=h;
}
function todayTeam(mine,M){
  var t=null;D.teams.forEach(function(x){if(mine?x.me:(M&&(x.id===M.opp_id||x.name===M.opp_name)))t=x;});return t||{};
}
function uiBadge(){
  var b=document.getElementById('bn-moves');if(!b)return;
  var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null;
  var fi=LK.first(),n=P?P.moves.filter(function(m){return m.t===fi||(m.waiver&&m.t-1===fi);}).length:0;
  var o=b.querySelector('.bdg');if(o)o.parentNode.removeChild(o);
  if(n)b.insertAdjacentHTML('beforeend','<span class="bdg">'+(n>9?'9+':n)+'</span>');
}
function uiLayout(){
  try{LV_RP.lv=lvNow();}catch(e){}   /* the level every screen is drawn for (lvRepaint) */
  var fresh=$$('section[id^="t-"] > .card');
  fresh.forEach(function(c){
    var t=uiTitle(c),sp=SPEC[t];
    if(HIDE[t])return;
    if(!sp){var hm=(HOME[c.parentNode.id.replace('t-','')]||'today/main').split('/');sp={v:hm[0],s:hm[1],c:0};}
    var box=document.getElementById('s-'+sp.v+'-'+sp.s);
    c.setAttribute('data-ut',t);c.classList.add('collapsible');
    glWrap(c);
    var st=UI.open[t];c.classList.toggle('closed',st===undefined?!!sp.c:!st);
    if(t==='Suggested moves')uiNext(c);
    var old=null;$$('.card',box).forEach(function(x){if(x.getAttribute('data-ut')===t&&x!==c)old=x;});
    if(old)old.parentNode.replaceChild(c,old);else box.appendChild(c);
  });
  try{uiToday();}catch(e){}
  try{uiRecap();}catch(e){}
  try{uiRecord();}catch(e){}
  try{uiPlayoffs();}catch(e){}
  try{uiStreams();}catch(e){}
  try{uiPlaybook();}catch(e){}
  try{uiEdge();}catch(e){}
  try{uiMatchups();}catch(e){}
  VIEWS.forEach(function(v){v.subs.forEach(function(s){
    var box=document.getElementById('s-'+v.id+'-'+s.id);
    s.cards.forEach(function(c){$$('.card',box).forEach(function(x){if(x.getAttribute('data-ut')===c[0])box.appendChild(x);});});
  });});
  uiBadge();
  if(!decQ){decQ=true;setTimeout(uiDecorate,0);}
}
/* ---------- Expand / collapse (2026-11-30): one engine for sections, move rows and drop-downs ----------
   The page is laid out in its OPEN size for the whole animation, so nothing re-lays-out per frame. Three things move together
   on one curve: the content below slides (transform), the opening/closing content is cut off exactly at the top of the row
   sliding over it (clip-path in px, same distance, same curve), and the rounded card it sits in grows or shrinks from the
   bottom (clip-path). Nothing is ever drawn under something else (the old version left the reasons visible under the rows
   sliding up, the glitch the user saw for a frame on every close). A tap mid-animation reverses from where it is.
   Closing only changes the real layout at the end, in the same frame the transforms are removed, so nothing jumps. */
var XP_C='var(--soft-spring)',XP_MS=480;
function xpFol(host){
  var fol=[];
  for(var el=host;el&&!el.matches('section,.wrap,body,#modal,.sheet');el=el.parentElement)
    for(var n=el.nextElementSibling;n;n=n.nextElementSibling)fol.push(n);
  if(!host.closest('#modal')){var ft=document.querySelector('.ufoot');if(ft)fol.push(ft);}
  return fol;
}
/* o: {host, body, box (rounded container to clip) or null, rad, open, show(), hide()} ; show() lays out open, hide() closed */
function xpRun(o){
  var h=o.host,s=h._xp,f0;
  if(s){                                               /* interrupted: read where the slide is right now */
    clearTimeout(s.t);f0=s.target;
    if(s.moved.length){try{var m=new DOMMatrixReadOnly(getComputedStyle(s.moved[0]).transform);f0=Math.max(0,Math.min(1,1+m.m42/s.d));}catch(e){}}
    else if(s.body){var op=parseFloat(getComputedStyle(s.body).opacity);if(!isNaN(op))f0=op;}
  }else f0=o.open?0:1;
  if(RM||!h.offsetParent){xpClean(s);h._xp=null;o.show();if(!o.open)o.hide();if(o.done)o.done();return;}
  o.show();                                            /* open layout for the whole animation */
  var d=o.body.offsetHeight;
  if(d<1){xpClean(s);h._xp=null;if(!o.open)o.hide();if(o.done)o.done();return;}
  var vh=window.innerHeight||800,moved=[];
  if(s)moved=s.moved;else xpFol(h).forEach(function(e){var r=e.getBoundingClientRect();if(r.bottom>-40&&r.top-d<vh+40)moved.push(e);});
  s=h._xp={d:d,moved:moved,body:o.body,box:o.box,rad:o.rad||'0px',target:o.open?1:0,hide:o.hide,done:o.done,t:0};
  xpSet(s,f0,false);
  void h.offsetWidth;                                   /* one style flush: start from where it is */
  xpSet(s,s.target,true);
  s.t=setTimeout(function(){if(h._xp!==s)return;if(!s.target)s.hide();if(s.done)s.done();xpClean(s);h._xp=null;},XP_MS);
}
function xpSet(s,f,anim){
  var cut=((1-f)*s.d).toFixed(1)+'px',tt=anim?'transform .45s '+XP_C:'none',ct=anim?'clip-path .45s '+XP_C:'none';
  s.moved.forEach(function(e){e.style.transition=tt;e.style.transform='translate3d(0,-'+cut+',0)';});
  if(s.box){s.box.style.transition=ct;s.box.style.clipPath='inset(0 0 '+cut+' 0 round '+s.rad+')';}
  var b=s.body.style;
  b.transition=anim?ct+',opacity '+(s.target?'.32s':'.22s')+' var(--ease)':'none';
  b.clipPath='inset(0 0 '+cut+' 0'+(s.box?'':' round '+s.rad)+')';b.opacity=String(f);
}
function xpClean(s){
  if(!s)return;
  s.moved.forEach(function(e){e.style.transition='';e.style.transform='';});
  if(s.box){s.box.style.transition='';s.box.style.clipPath='';}
  s.body.style.transition='';s.body.style.clipPath='';s.body.style.opacity='';
}
function xpRad(el){try{return getComputedStyle(el).borderBottomLeftRadius||'0px';}catch(e){return '0px';}}
/* sections (cards with a title you tap) */
function cardToggle(c){
  var closing=c._xp?c._xp.target===1:!c.classList.contains('closed'),t=c.getAttribute('data-ut');
  UI.open[t]=!closing;uiSaveOpen();
  var body=c.querySelector(':scope>.cbody'),cin=body&&body.querySelector('.cin');
  if(!body){c.classList.toggle('closed',closing);return;}
  xpRun({host:c,body:body,box:null,rad:cin?xpRad(cin):'0px',open:!closing,
    show:function(){c.classList.toggle('closed',closing);c.classList.add('xp-hold');},   /* the title takes its new look at once */
    hide:function(){c.classList.add('closed');},
    done:function(){c.classList.remove('xp-hold');}});
}
/* move rows: the reasons under a row */
/* the rounded card a row sits in: the nearest container that actually paints a background. On the Game plan the section
   (.cin) is see-through and each day is its own card (.grp); clipping the see-through section left the day card full size while
   the next days slid up over it, so the cards looked fused into one blob for the whole slide (2026-11-30). */
function xpBox(x){
  var stop=x.closest('.cin');
  for(var el=x.parentElement;el;el=el.parentElement){
    /* never the sheet itself (or the page): in the matchup sheet the Bench drop-down has no card around it, so the walk reached
       #modal .box and cut the sheet's bottom off while it slid, showing the app behind it (user, 2026-12-04 11:48 PM) */
    if(el.matches('#modal .box,#modal .shl,#modal,body,html'))return null;
    try{var bg=getComputedStyle(el).backgroundColor;if(bg&&bg!=='transparent'&&!/rgba\([^)]*,\s*0\)$/.test(bg))return el;}catch(e){}
    if(el===stop)break;
  }
  return stop;
}
function rxToggle(x,open){
  var cin=xpBox(x);
  xpRun({host:x,body:x,box:cin,rad:cin?xpRad(cin):'0px',open:open,
    show:function(){x.classList.add('open');},hide:function(){x.classList.remove('open');}});
}
/* <details> drop-downs ("Full reasons", "Long term", "Bench", "How this is calculated"...) open the same way instead of snapping */
function dtToggle(dt){
  var body=dt.querySelector(':scope>.dtb');
  if(!body){body=document.createElement('div');body.className='dtb';
    Array.prototype.slice.call(dt.childNodes).forEach(function(n){if(!(n.nodeType===1&&n.tagName==='SUMMARY'))body.appendChild(n);});
    dt.appendChild(body);}
  var open=dt._xp?dt._xp.target===0:!dt.open;
  dt.classList.toggle('xp-shut',!open);
  var cin=xpBox(dt);
  xpRun({host:dt,body:body,box:cin,rad:cin?xpRad(cin):'0px',open:open,
    show:function(){dt.open=true;},hide:function(){dt.open=false;},done:function(){dt.classList.remove('xp-shut');}});
}
/* which sections you opened or closed survives the app reloading itself */
function uiSaveOpen(){try{localStorage.setItem('fh_open',JSON.stringify(UI.open));}catch(e){}}
function showTab(n){
  n=String(n||'').replace(/^#/,'');
  var parts=n.split('/'),v=parts[0],s=parts[1];
  if(LEGACY[v]){var m=LEGACY[v].split('/');v=m[0];s=s||m[1];}
  if(!VMAP[v]){v='today';s=null;}
  var V=VMAP[v];
  if(!s||!V.sm[s])s=UI.sub[v]||V.subs[0].id;
  UI.sub[v]=s;
  var pv=UI.view,ps=UI._ps,moved=UI.booted&&(pv!==v||ps!==s);
  if(moved)navNote(pv+'/'+ps,v);
  if(moved)srchClear(document.getElementById('s-'+pv+'-'+ps));
  var dir=0;if(UI.booted&&pv===v&&ps&&ps!==s){var ix=V.subs.map(function(y){return y.id;});dir=ix.indexOf(s)>ix.indexOf(ps)?1:-1;}
  UI.view=v;UI._ps=s;
  VIEWS.forEach(function(x){
    document.getElementById('v-'+x.id).classList.toggle('on',x.id===v);
    document.getElementById('bn-'+x.id).classList.toggle('on',x.id===v);
  });
  (function(){var mi=document.getElementById('tbmini');if(mi&&v!=='players'&&SF[v]&&mi._v!==v){mi._v=v;mi.innerHTML=SF[v];}})();
  VIEWS.forEach(function(x){
    x.subs.forEach(function(y){document.getElementById('s-'+x.id+'-'+y.id).classList.toggle('on',x.id===v&&y.id===s);});
  });
  var sn=document.getElementById('snav'),same=sn.getAttribute('data-v')===v;
  if(!same){sn.setAttribute('data-v',v);sn.innerHTML=V.subs.length>1?'<div class="thumb"></div>'+V.subs.map(function(y){return '<button type="button" data-go="'+v+'/'+y.id+'">'+subLbl(v,y)+'</button>';}).join(''):'';}
  $$('button',sn).forEach(function(b){b.classList.toggle('on',b.getAttribute('data-go')===v+'/'+s);});
  glThumb(same&&UI.booted);
  var lt=document.getElementById('lhT'),gt=document.getElementById('gnT');if(lt)lt.textContent=V.label;if(gt)gt.textContent=V.label;pzHead();
  glLens(UI.booted&&pv!==v);
  if(moved&&!NAV.quiet)glEnter(document.getElementById('s-'+v+'-'+s),dir);
  try{history.replaceState(null,'','#'+v+(V.subs.length>1?'/'+s:''));}catch(e){}
  if(UI.booted&&pv!==v)window.scrollTo(0,0);
  UI.booted=true;
  glScroll();
}

/* ---------- Streams (one card) + Day-by-day playbook (built from the existing data) ---------- */
var HIDE={'This week matchup':1,'Best skater streams by day':1,'Best adds for the rest of this week':1,'Best stream targets for the week':1,'Streaming goalies by day':1,
  'Goalie decisions':1,'Suggested moves':1,'Lineup alerts (today)':1,'Best use of your moves this week':1,'The moves, in the order to make them':1,
  'Your game plan for the rest of this week':1,'Day-by-day lineup check':1,'Day-by-day playbook':1,'Moves and waivers':1};
UI.st={sel:'week',pos:'All'};
/* the Streams card is rebuilt on every chip tap: fade the list in, keep the chips themselves still */
function stSwIn(){var c=document.querySelector('.card[data-ut="Streams"] .cin');if(c)swIn([].slice.call(c.children).filter(function(x){return !x.classList.contains('stchips');}));}
function dayShort(l){var p=String(l).split(' ');return p[0]+(p[2]?' '+p[2]:'');}
function uiPut(title,html,home){
  var sp=SPEC[title]||home,box=document.getElementById('s-'+sp.v+'-'+sp.s);
  if(!box)return;
  var c=document.createElement('div');c.className='card collapsible';c.setAttribute('data-ut',title);
  var st=UI.open[title];if(st===undefined?!!sp.c:!st)c.classList.add('closed');
  c.innerHTML='<h2>'+esc((home&&home.h2)||title)+'</h2>'+html;
  glWrap(c);
  var old=null;$$('.card',box).forEach(function(x){if(x.getAttribute('data-ut')===title)old=x;});
  if(old)old.parentNode.replaceChild(c,old);else box.appendChild(c);
}
/* a Streams row reads like the matchup sheet (2026-12-13): headshot with team logo, bold name + position, one muted line,
   the games as chips with a colored dot for how easy the opponent is, the points in one right-hand column */
function stRow(r,sub,pts,unit,games,tags){
  return '<div class="srow st2" data-pr="'+r.id+'">'+avHtml(r.id,r.tm)
    +'<div class="sm"><div class="sx-n"><a class="pl" data-noav="1" data-id="'+r.id+'">'+esc(r.n)+'</a><i class="rd-ps">'+esc(r.pos||'G')+'</i></div>'
    +(sub?'<div class="sx-s">'+sub+'</div>':'')+(games?'<div class="sx-g">'+games+'</div>':'')+(tags?'<div class="sx-t">'+tags+'</div>':'')+'</div>'
    +'<div class="sr"><div class="sx-v"><b>'+pts+'</b>'+(unit?'<span>'+unit+'</span>':'')+'</div><button type="button" class="chip-btn sx-sw" data-sw="'+r.id+'">Swap</button></div></div>';
}
/* "Sat @ CGY (weak), Sun vs EDM (strong)" -> one chip per game; weak opponent = easy (green), strong = hard (red) */
/* easy games a soft green chip, tough a soft red chip, average plain: same as Schedule advantage, no dot on every game */
function stChip(day,opp,tag){return '<span class="sx-c'+(tag==='weak'?' ez':(tag==='strong'?' hd':''))+'">'+(day?esc(day)+' ':'')+esc(opp)+'</span>';}
function stChips(opps){
  return String(opps||'').split(/,\s*/).filter(Boolean).map(function(x){
    var m=/^(\S+)\s+(vs|@)\s*(\S+)(?:\s*\((\w+)\))?/.exec(x.trim());
    return m?stChip(m[1],(m[2]==='@'?'@':'vs ')+m[3],m[4]):'<span class="sx-c">'+esc(x)+'</span>';}).join('');
}
var ST_KEY='<div class="sx-key"><span><i class="eg-k ez"></i>Easy opponent</span><span><i class="eg-k hd"></i>Tough</span></div>';
/* Streams once every lineup of the week is locked (Jack, 2026-12-18: "not sure how i feel about entirely locking
   sections. like people still may want to look at them"): a short Ryft note, then the free agents heating up, so the tab
   stays something to browse for next week instead of an empty screen. */
/* free agents Ryft may put in front of you: never one you just dropped unless something truly changed (recentdrops.py
   sets drp; user, 2026-12-18: "I just dropped [Simashev] based on the move it told me to make") */
function faPitch(){return (D.fas||[]).filter(function(p){return !p.drp;});}
function stLocked(){
  var R=ryNow(),h=rnHtml({k:'hold',t:R.over?'That\u2019s the week':'Pickups count from next week',
    s:'Every lineup this week is locked, so nobody here can play for you until '+(mvReset()||'next week')+'. Here\u2019s who\u2019s heating up to keep an eye on.'},'rn-sm');
  var L=faPitch().filter(function(p){return (p.grp==='F'||p.grp==='D')&&!isInj(p)&&p.rec!=null&&(p.rgp||0)>=3&&p.ppg!=null;})
    .sort(function(a,b){return b.rec-a.rec;});
  var hot=L.filter(function(p){return p.rec>p.ppg;});L=(hot.length>=5?hot:L).slice(0,10);
  if(!L.length)return h;
  h+='<div class="sgh sx-h"><span>Heating up</span><span>Pts/gm</span></div>';
  L.forEach(function(p){
    var sub=[];if(p.rl)sub.push(esc(rlTxt(p.rl)));sub.push(f(p.ppg,1)+' for the season');
    h+=stRow(p,sub.join(' &middot; '),f(p.rec,1),'last 15 days','','').replace(/<button[^>]*sx-sw[^>]*>Swap<\/button>/,'');});   /* no Swap: it can't count until next week */
  return h;
}
function uiStreams(){
  var S=D.streams,G=D.gameplan,Pl=D.planner;
  if(!S){return;}
  var sel=UI.st.sel,h='',open=[],sco=lvNow()==='scout';
  S.days.forEach(function(d,i){if(!LK.closed(i))open.push(i);});
  if(sel!=='week'&&sel!=='goalies'&&open.indexOf(+sel)<0)sel=UI.st.sel='week';
  /* Scout: the rest-of-week list is its Board, so Streams opens on the first open day (one table, one place) */
  if(sco&&sel==='week')sel=open.length?String(open[0]):'goalies';
  h+='<div class="stchips">'+(sco?'':'<button type="button" class="chip-btn'+(sel==='week'?' on':'')+'" data-st="week">Week</button>')+'<button type="button" class="chip-btn'+(sel==='goalies'?' on':'')+'" data-st="goalies">Goalies</button>'
    +open.map(function(i){return '<button type="button" class="chip-btn'+(String(i)===String(sel)?' on':'')+'" data-st="'+i+'">'+esc(dayShort(S.days[i]))+'</button>';}).join('')+'</div>';
  if(open.length)h+=mvOutNote('streams');
  if(!open.length){h=stLocked();uiPut('Streams',h,{v:'moves',s:'streams',c:0});return;}
  var inPlan={},top={};
  if(G&&G.moves&&!sco)(lkPlan(G).moves||[]).forEach(function(m){inPlan[m.add.id]=1;});
  open.forEach(function(i){['F','D'].forEach(function(g){
    S.rows.filter(function(r){return r.i===i&&r.grp===g;}).sort(function(a,b){return b.e-a.e;}).slice(0,3).forEach(function(r){if(!top[r.id])top[r.id]=dayShort(S.days[i]);});});});
  if(sel==='week'){
    h+='<div class="muted" style="margin:10px 0 2px">Best pickups to hold for the rest of the week, ranked by total expected points over their remaining games.</div>';
    ['F','D'].forEach(function(g){
      var L=(S.week||[]).filter(function(r){return r.grp===g;});
      if(!L.length)return;
      h+='<div class="sgh sx-h"><span>'+(g==='F'?'Forwards':'Defensemen')+'</span><span>Pts</span></div>';
      L.forEach(function(r){
        var tags=[inPlan[r.id]?'<span class="good">In your game plan</span>':'',top[r.id]?'<span class="sx-top">Top pick '+esc(top[r.id])+'</span>':'',r.w?'<span class="warn">Waivers</span>':''].filter(Boolean).join(' &middot; ');
        h+=stRow(r,r.rl?esc(rlTxt(r.rl)):'',f(r.e,1),r.gl+' gm',stChips(r.opps),tags);
      });
    });
    h+=ST_KEY;
  }else if(sel==='goalies'){
    var T=(G&&G.targets&&G.targets.G)||[];
    h+='<div class="sgh sx-h"><span>Best goalie pickups for the week</span><span>Pts</span></div>';
    if(!T.length)h+='<div class="muted">Every free-agent goalie is a backup right now, so none is worth a move. Watch the daily list below for a spot start.</div>';
    T.forEach(function(r){h+=stRow(r,esc(r.role||'')+' &middot; from '+esc(String(r.first).split(' ')[0]),f(r.total,1),r.games+' gm','',[r.waiver?'<span class="warn">Waivers</span>':'',inPlan[r.id]?'<span class="good">In your game plan</span>':''].filter(Boolean).join(' &middot; '));});
    h+='<div class="sgh">Goalie streams by day</div>';
    open.forEach(function(i){
      var L=((Pl&&Pl.stream)||[]).filter(function(x){return x.i===i;}).sort(function(a,b){return b.e-a.e;}).slice(0,3);
      h+='<div class="muted" style="margin-top:8px"><b>'+esc(S.days[i])+'</b></div>';
      if(!L.length)h+='<div class="muted">No good options</div>';
      L.forEach(function(x){var gp=ALL[x.id];h+=stRow({id:x.id,n:x.n,pos:'G',tm:gp?gp.tm:''},'Win '+Math.round(x.p*100)+'%'+(x.st?' &middot; '+esc(x.st):''),sgn(x.e,1),'','<span class="sx-c">'+(x.h?'vs ':'@')+esc(x.o)+'</span>');});
    });
    h+='<div class="muted" style="margin-top:8px">Starters are only confirmed for today, so check the morning before adding.</div>';
  }else{
    var i=+sel;
    h+='<div class="controls" style="margin-top:10px"><span>'+['All','F','D'].map(function(v){return '<button type="button" class="chip-btn'+(UI.st.pos===v?' on':'')+'" data-stpos="'+v+'">'+v+'</button>';}).join(' ')+'</span></div>';
    [['F',8],['D',6]].forEach(function(gk){
      if(UI.st.pos!=='All'&&UI.st.pos!==gk[0])return;
      var L=S.rows.filter(function(r){return r.i===i&&r.grp===gk[0];}).sort(function(a,b){return b.e-a.e;}).slice(0,UI.st.pos==='All'?gk[1]:gk[1]+2);
      h+='<div class="sgh sx-h"><span>'+(gk[0]==='F'?'Forwards':'Defensemen')+'</span><span>Pts</span></div>';
      if(!L.length)h+='<div class="muted">No games</div>';
      L.forEach(function(r){h+=stRow(r,(r.rl?esc(rlTxt(r.rl))+' &middot; ':'')+r.gl+' gm left this week',f(r.e,1),'',stChip('',(r.h?'vs ':'@')+r.o,r.tag),r.w?'<span class="warn">Waivers</span>':'');});
    });
    h+='<div class="muted" style="margin-top:8px">Expected points for that day: projected points adjusted for opponent strength and home ice.</div>';
  }
  uiPut('Streams',h,{v:'moves',s:'streams',c:0});
}
function wpPill(m){
  var t={done:['start','Done'],due:['risky','Do today'],missed:['done','Missed'],unavailable:['bench','Not available']}[m.state];
  return t?'<span class="pill '+t[0]+'">'+t[1]+'</span> ':'';
}
function wpMove(m,full){
  if(m.state==='due'||m.state==='waiting')return '<li class="mvli">'+wpPill(m)+mvCard(m)+'</li>';
  var note=(m.agree===false)?' <span class="warn">&middot; today\'s model no longer picks him</span>':'';
  var why=m.why1?'<div class="muted">'+esc(m.why1)+'</div>':((m.why&&m.why[0])?'<div class="muted">'+esc(m.why[0])+'</div>':'');
  return '<li>'+wpPill(m)+'add <a class="pl" data-id="'+m.add.id+'">'+esc(m.add.n)+'</a> <span class="muted">('+esc(m.add.pos)+', '+esc(m.add.tm)+', '+m.games+' gm)</span>, drop <a class="pl" data-id="'+m.drop.id+'">'+esc(m.drop.n)+'</a> <span class="muted">('+esc(m.drop.pos)+', '+esc(m.drop.tm)+')</span> &middot; <span class="good">'+gT(m.gain)+'</span>'+(m.state==='done'?'':note)+why+'</li>';
}
/* ---------- Game plan: one list of moves to make (each one a "make this move"), the details behind a tap ---------- */
/* the runner-up when another add was within half a point (core.close_call): one quiet line, his name opens his card */
function ccLine(m,cls){var c=m.close;if(!c||!c.id)return '';
  return '<div class="cc '+(cls||'')+'"><span class="cc-k">Close call:</span> <a class="pl" data-noav="1" data-id="'+c.id+'">'+esc(c.n)+'</a>'+esc(c.txt)+'</div>';}
function gpRow(m,o){
  o=o||{};var key='mv'+m.add.id+'-'+m.drop.id,open=!!(UI.exp&&UI.exp[key]),ck=o.chk?key+'@'+o.chk:'',on=ck&&TD.on(ck);
  return '<div class="row mvr gpr'+(open?' open':'')+(ck?' chk'+(on?' done':''):'')+'" data-exp="'+key+'">'
    +(ck?tdBox(ck,on):'')
    +'<span class="mvr-av">'+glAv(m.add,'add')+glAv(m.drop,'drop')+'</span>'
    +'<div class="row-m"><div class="gpr-h"><div class="row-t">Add <a class="pl" data-noav="1" data-id="'+m.add.id+'">'+esc(m.add.n)+'</a></div>'
    +'<span class="gpr-p">'+gH(m.gain)+'</span></div>'
    +'<div class="gpr-d">'+(m.ir?'Move ':'Drop ')+'<a class="pl" data-noav="1" data-id="'+m.drop.id+'">'+esc(m.drop.n)+'</a>'+(m.ir?' to IR':'')+'</div>'
    +(gpShort(m)?'<div class="gpr-w">'+esc(gpShort(m))+'</div>':'')
    +(ck&&!m.waiver?ewMove(m,m.t,ck,false):'')+'</div>'
    +'<span class="rchev">'+SF.chev+'</span></div>'
    +'<div class="rx'+(open?' open':'')+'" id="x-'+key+'"><div class="rxi">'
    +(m.swapped?'<div class="rx-n">Instead of dropping '+esc(m.swapped)+', who you chose to keep.</div>':'')
    +(m.waiver?'<div class="rx-n warn">He is on waivers: put the claim in the day before.</div>':'')
    +mvRead(m)
    +'<div class="rx-act">'+(m.ir?'':keepBtn(m.drop))+cmpBtn(m.add,m.drop)+(o.week?'<button type="button" class="gbtn2" data-go="moves/plan">Whole week</button>':'')+'</div>'
    +'</div></div>';
}
/* players back from injury but still in an IR spot (core.room_plan): ESPN blocks every add until they're out, so this
   comes before any move, and the drop that makes room doesn't use one of the week's moves (user, 2026-12-06). */
function gpActRows(A,head,btn){
  A=(A||[]).filter(function(a){return a.back||a.out;});
  if(!A.length)return '';
  return '<div class="gp-day"><div class="gp-dh"><span>'+esc(head||'First: back from IR')+'</span></div><div class="grp">'+A.map(function(a){return gpActRow(a,btn);}).join('')+'</div></div>';
}
/* this week's "Bring back X" rows can be done from the app (user, 2026-12-07: "the app has necas and stone in the game
   plan to return to my roster but i want the app to be able to do that in espn as well"): the same activate request the
   Today alert sends (drop / IR swap), or straight to the bench when a roster spot is open. Next week's preview gets none. */
function gpActBtn(a){
  if(!a.back)return '';var o=a.out,b={back:a.back.id,bn:a.back.n};
  if(!o){b.open=true;}else if(a.how==='ir'){b.swap=o.id;b.sn=o.n;}else{b.drop=o.id;b.dn=o.n;}
  return ewBack(b);
}
function gpActRow(a,btn){
  var o=a.out,lo=o?esc(o.n.split(' ').slice(-1)[0]):'',t,d,w;
  if(!a.back){t='Drop <a class="pl" data-noav="1" data-id="'+o.id+'">'+esc(o.n)+'</a>';d='From your IR spot';
    w='He\u2019s off injury but the weakest way to make room. Doesn\u2019t use one of your moves.';}
  else{
    t='Bring back <a class="pl" data-noav="1" data-id="'+a.back.id+'">'+esc(a.back.n)+'</a>';
    d=o?(a.how==='ir'?'Move <a class="pl" data-noav="1" data-id="'+o.id+'">'+esc(o.n)+'</a> to IR':'Drop <a class="pl" data-noav="1" data-id="'+o.id+'">'+esc(o.n)+'</a>'):'Into an open bench spot';
    w='Healthy but still in an IR spot, so '+pfN()+' blocks every add until he\u2019s out. Do this first; it doesn\u2019t use a move.'
      +(o&&a.how==='drop'?' '+lo+' is the cheapest drop: '+(a.pts>0.05?'\u2212'+f(a.pts,1)+' pts this week':'his games would sit on your bench')+'.':'')
      +(o&&a.how==='ir'?' '+lo+' is out, so he takes the IR spot and nobody is dropped.':'');
  }
  return '<div class="row mvr"'+(a.back?' data-act="'+a.back.id+'"':'')+'><span class="mvr-av">'+(a.back?glAv(a.back,'add'):'')+(o?glAv(o,'drop'):'')+'</span><div class="row-m">'
    +'<div class="row-t">'+t+'</div><div class="gpr-d">'+d+'</div><div class="gpr-w">'+esc(w)+'</div>'+(btn?gpActBtn(a):'')+'</div></div>';
}
function gpClaimRow(m,day){
  var ck=day?'cl'+m.add.id+'@'+day:'',on=ck&&TD.on(ck);
  return '<div class="row'+(ck?' chk'+(on?' done':''):'')+'">'+(ck?tdBox(ck,on):'<span class="ric">'+SF.clock+'</span>')+'<div class="row-m"><div class="row-t">Claim <a class="pl" data-noav="1" data-id="'+m.add.id+'">'+esc(m.add.n)+'</a></div>'
    +'<div class="row-s">He is on waivers. Put the claim in today so he is yours '+esc(dayShort(m.day))+' (then '+(m.ir?'move '+esc(m.drop.n)+' to IR':'drop '+esc(m.drop.n))+').</div>'+(ownLine(ALL[m.add.id]||m.add)?'<div class="gpr-o">'+ownLine(ALL[m.add.id]||m.add)+'</div>':'')+(ck?ewMove(m,m.t-1,ck,true):'')+'</div></div>';
}
/* claims already in with ESPN that haven't processed yet: the plan counts them as made, this row shows the app knows */
function gpPendingRows(P){
  return ((P&&P.pending)||[]).map(function(c){
    var who=c.add_n?'<a class="pl" data-noav="1" data-id="'+c.add+'">'+esc(c.add_n)+'</a>':'your claim',
        s=c.this_week===false?'Goes through overnight, so he is yours next week.':'Goes through overnight. '+(c.drop_n?esc(c.drop_n)+' is dropped then. ':'')+'The plan already counts it.';
    return '<div class="row"><span class="ric ok">'+SF.check+'</span><div class="row-m"><div class="row-t">Claim in: '+who+'</div><div class="row-s">'+s+'</div></div></div>';
  }).join('');
}
function gpLockTxt(i){var C=D.clock,l=C&&C.lock&&C.lock[i];return l?'Before '+etTime(l):'';}
/* Ryft says what fits the moment, never one stock line (user, 2026-12-18, after using his last of 7 moves on a Friday
   and still seeing "No move to make right now... Nothing available beats your lineup by enough to spend a move": "The app
   needs to have better personalized tailored responses for all sorts of situations. Not just the same thing... Needs to
   have that premium feel"; "less robotic and more situational. like explaining the simashev drop").
   mvSit(P) reads the week (moves used, nights left, win chance, the move you just made, your help level) and returns the
   one note for it: {k, t (bold line), s (one or two sentences, first person), c (small chips), o (one-line version for
   Today's To do and the budget footer)}. Used by Game plan, Today's To do, Streams and Swap lab. Wording only. */
var WKD=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
function mvReset(){var C=D.clock,d=C&&C.dates&&C.dates[C.dates.length-1];if(!d)return '';
  var t=new Date(d+'T12:00:00Z');t.setUTCDate(t.getUTCDate()+1);return WKD[t.getUTCDay()];}
function mvJustAdded(){            /* the newest pickup on your roster today (ET), for "move 7 of 7 is in" */
  var A=D.acq||{},td=etToday(),best=null;
  (D.mine||[]).forEach(function(p){var a=A[p.id];if(!a||a[0]==='DRAFT'||a[0]==='TRADE'||!a[1])return;
    var d;try{d=new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(a[1]));}catch(e){return;}
    if(d===td&&(!best||a[1]>best.at))best={p:p,at:a[1]};});
  return best;
}
/* The moment, for any status line or empty state (2026-12-18, Jack: "less robotic and more situational"): win chance,
   nights left, moves left, week over, help level. Every note below reads it instead of saying one stock line. */
function ryNow(){
  var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null,M=D.matchup||{},C=D.clock||{},N=null,nl=0;
  try{N=(M.cats||M.solo)?null:muNowMine();}catch(e){}
  var pw=N&&N.pw!=null?N.pw:(M.p_win!=null?M.p_win:null);
  (C.labels||[]).forEach(function(x,i){if(!LK.closed(i))nl++;});
  var cap=!!(P&&!P.unlimited&&P.moves_left!=null);
  return {P:P,pw:pw,nl:nl,ml:cap?P.moves_left:null,lim:P?P.limit:null,over:!!(M.over||(N&&N.over)),lv:lvNow(),opp:M.opp_name||'',cats:!!M.cats};
}
function mvSit(P){
  P=P||((typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null);if(!P)return null;
  var M=D.matchup||{},C=D.clock||{},WP=D.weekplan||{},mp=(D.gameplan&&D.gameplan.mp)||WP.mp;
  var N=(M.cats||M.solo)?null:muNowMine(),pw=N&&N.pw!=null?N.pw:M.p_win,pc=pw!=null?Math.round(pw*100):null;
  var nl=0;(C.labels||[]).forEach(function(x,i){if(!LK.closed(i))nl++;});
  var lim=P.limit||0,ml=P.moves_left,rs=mvReset(),lv=lvNow(),wk=mp?'Week '+mp:'This week',ch=[];
  var nlT=nl===1?'Tonight is the last night':nl+' nights left',
      watch=lv==='scout'?'Lineup and goalie news stay on Today each night.':lv==='auto'?'I keep your lineup set each night.':'I\u2019ll flag lineup and goalie calls each night.';
  /* moves from your plan that you made this week, and what they were worth */
  var dn=(WP.done||[]),dg=dn.reduce(function(s,m){return s+(m.gain||0);},0);
  if(D.gameplan&&D.gameplan.no_matchup)
    return {k:'bye',t:'No matchup this week',s:'You\u2019re off this week, so a pickup wouldn\u2019t score for you. I\u2019ll have a plan ready when your next matchup starts.',c:[],o:'No matchup this week'};
  if(M.over||(N&&N.over)){
    var me=N?N.me:M.me_now,op=N?N.opp:M.opp_now,sc=me!=null&&op!=null?f(me,1)+' to '+f(op,1):'',nx=rs?rs:'next week';
    var pv=WP.preview&&WP.preview.now?' Your leftover moves can set up next week: see Next week preview.':'';
    if(me>op)return {k:'won',t:wk+' is yours',s:(sc?'Won '+sc+'. ':'')+'Enjoy it. Moves reset '+nx+', and I\u2019ll have the new plan ready.'+pv,c:[],o:'Week won. Moves reset '+nx};
    if(me<op)return {k:'lost',t:wk+' is done',s:(sc?'Lost '+sc+'. ':'')+'Clean slate '+nx+', and I\u2019ll have the new plan ready.'+pv,c:[],o:'Week done. Fresh start '+nx};
    return {k:'tie',t:wk+' ended in a tie',s:(sc?sc+'. ':'')+'Moves reset '+nx+', and I\u2019ll have the new plan ready.'+pv,c:[],o:'Week done. Moves reset '+nx};
  }
  if(P.unlimited)return null;
  var mood=pw==null?'':pw>=0.85?'You\u2019re '+pc+'% to win, so this roster should carry it home.':pw>=0.6?'You\u2019re '+pc+'% to win. The roster\u2019s set, so it comes down to who plays.'
    :pw>0.4?'It\u2019s a coin flip at '+pc+'%, so every lineup call from here matters.':'You\u2019re '+pc+'% to win, so it\u2019s on the lineup now. Every start counts.';
  if(nl)ch.push(nlT);
  function wc(o){if(pc!=null&&!/%/.test(o.s))o.c.unshift(pc+'% to win');return o;}   /* the chance as a chip only when the note doesn't say it */
  if(ml===0){
    if(P.season_left===0)return {k:'season',t:'No moves left for the season',s:'Your league\u2019s season limit is used up, so it\u2019s lineups from here. '+watch,c:ch,o:'No moves left for the season'};
    var jn=mvJustAdded();
    if(dn.length&&dg>0.05)ch.unshift('+'+f(dg,1)+' pts from your moves');
    return {k:'out',t:jn?'Move '+lim+' of '+lim+' is in':'All '+lim+' moves are in',
      s:(jn?lastName(jn.p.n)+' was your last pickup. ':'')+(mood?mood+' ':'')+watch,
      c:ch,tt:jn?'Move '+lim+' of '+lim+' is in':'All '+lim+' moves are in',o:pc!=null?pc+'% to win, '+(nl===1?'tonight is the last night':nl+' nights left'):'Your roster is set for the week'};
  }
  var bar=nl<=3?'half a point':'a full point';
  if(ml===1)return wc({k:'last',t:'Holding your last move',s:'Nothing available beats your lineup by '+bar+'. An injury or a goalie change is worth more than forcing it now, so I\u2019m saving it.',c:ch,o:'Holding your last move'});
  if(nl&&nl<=2)return wc({k:'late',t:'Your lineup is the best play',s:'Unused moves don\u2019t carry over, but with '+(nl===1?'one night':'two nights')+' left nobody available tops who you have, even by half a point. If a late scratch opens a spot, I\u2019ll flag a pickup.',c:ch,o:'Your lineup beats every pickup'});
  if(pw!=null&&pw>=0.85)return {k:'ahead',t:'No need to force it',s:'You\u2019re '+pc+'% to win and nobody available beats your lineup by '+bar+'. Your '+ml+' moves stay ready for injuries and goalie news.',c:ch,o:'Ahead, and no pickup beats your lineup'};
  if(pw!=null&&pw<0.35)return {k:'behind',t:'Nothing swings it yet',s:'You\u2019re '+pc+'% to win, so I\u2019m after a move that changes that. Nobody available beats your lineup by '+bar+' yet. I\u2019m watching lines, injuries and goalies for one that does.',c:ch,o:'No pickup swings it yet'};
  return wc({k:'hold',t:'Your lineup is the best play',s:'Nobody available beats it by '+bar+' this week. Your '+ml+' moves stay ready for when lines, injuries or goalie news change that.',c:ch,o:'Your lineup beats every pickup right now'});
}
/* the note as a card: Ryft's mark, a bold line, what it means for you, and a few quiet facts */
/* Streams and Swap lab when the week's moves are used up: one small note on top, so a list of pickups you can't make
   doesn't read like advice */
function mvOutNote(w){
  var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null,M=D.matchup||{};
  if(!P||P.unlimited||P.moves_left!==0||M.over||(D.gameplan&&D.gameplan.no_matchup))return '';
  var rs=mvReset(),sn=P.season_left===0;
  return rnHtml({k:'out',t:sn?'No moves left for the season':'Out of moves until '+(rs||'next week'),
    s:sn?'Nothing here can be added. It\u2019s here so you can see who\u2019s hot.'
      :w==='swap'?'A swap can\u2019t be made until then, but you can still see what one would be worth.'
      :'Nothing here can be added this week. Use it to scout who\u2019s heating up; I\u2019ll have next week\u2019s picks ready '+(rs||'when it starts')+'.'},'rn-sm');
}
/* Game plan with no move and no move limit (unlimited leagues): the same Ryft note, reading the week */
function gpQuiet(){
  var R=ryNow(),pc=R.pw!=null?Math.round(R.pw*100):null,c=[];
  if(R.nl)c.push(R.nl===1?'Tonight is the last night':R.nl+' nights left');
  if(pc!=null)c.unshift(pc+'% to win');
  if(R.nl&&R.nl<=2)return {k:'late',t:'Your lineup is the best play',s:'Nobody available tops who you have for '+(R.nl===1?'tonight':'the last two nights')+'. If a late scratch opens a spot, I\u2019ll flag a pickup.',c:c};
  if(R.pw!=null&&R.pw<0.35)return {k:'behind',t:'Nothing swings it yet',s:'I\u2019m after a pickup that changes this week, and none beats your lineup yet. I\u2019m watching lines, injuries and goalies for one that does.',c:c};
  return {k:'hold',t:'Your lineup is the best play',s:'Nobody available beats it by enough to bother. I\u2019ll flag a pickup as soon as lines, injuries or goalie news change that.',c:c};
}
function rnHtml(S,cls){
  if(!S)return '';
  return '<div class="rn rn-'+S.k+(cls?' '+cls:'')+'"><div class="rr-h"><span class="rr-ic">'+RR_IC+'</span><span>Ryft</span></div><b class="rn-t">'+esc(S.t)+'</b><p class="rn-s">'+esc(S.s)+'</p>'
    +(S.c&&S.c.length?'<div class="rn-c">'+S.c.map(function(x){return '<i>'+esc(x)+'</i>';}).join('')+'</div>':'')+'</div>';
}
/* the footer under the move dots: "3 of 7 moves left this week", "Last move left this week", "All 7 used · resets Monday" */
function mvLeftTxt(ml,lim){if(ml===0){var rs=mvReset();return 'All '+lim+' used'+(rs?' \u00b7 moves reset '+rs:' this week');}
  return ml===1?'Last move left this week':ml+' of '+lim+' moves left this week';}
function gpBudget(P){
  if(P.unlimited)return '<div class="sec-f">Your league has no weekly move limit.</div>';
  var lim=P.limit,ml=P.moves_left,n=P.moves.length,res=Math.max(0,ml-n),dots='',note=[];
  if(lim>0&&lim<=14)for(var i=0;i<lim;i++)dots+='<i class="'+(i<lim-ml?'u':'')+'"></i>';
  if(res&&ml&&n)note.push('More show up here as soon as they\u2019re worth it.');
  if(P.limit_known===false)note.push('Your league’s move limit couldn’t be read, so this assumes '+lim+'.');
  if(P.used_known===false)note.push(pfN()+' didn’t say how many you have used, so this assumes none yet.');
  if(P.season_left!=null&&P.season_left<=ml)note.push(P.season_left+' left for the season.');
  return '<div class="sec-f gp-bud">'+(dots?'<span class="mdots">'+dots+'</span>':'')+'<span>'+mvLeftTxt(ml,lim)+(note.length?'<br><span class="gp-bn">'+esc(note.join(' '))+'</span>':'')+'</span></div>';
}
/* Scout's Moves board (2026-12-19, "Scout and Coach"): Scout never sees "Add X, drop Y". In place of the Game plan it gets
   the raw material for its own call: moves and nights left, the coldest player you have at F, D and G, and every free
   agent ranked by the points he should score over his games left this week (the same numbers the plan is built on,
   with no pairing and no verdict). Tap any name for his card. */
function scBoard(P){
  var R=ryNow(),S=D.streams,lim=P&&!P.unlimited?P.limit:null,ml=R.ml,rs=mvReset(),h='<div class="grp bd-top"><div class="bd-kp">';
  h+='<div><b>'+(P&&P.unlimited?'No limit':(ml!=null&&lim?ml+' of '+lim:'-'))+'</b><span>'+(P&&P.unlimited?'Moves this week':'Moves left'+(rs?' &middot; reset '+esc(rs):''))+'</span></div>';
  h+='<div><b>'+(R.over?'0':R.nl)+'</b><span>'+(R.nl===1&&!R.over?'Night left':'Nights left')+'</span></div></div>';
  /* your coldest healthy player in each group, last 15 days (season if he has barely played lately) */
  var lo=[['F','F'],['D','D'],['G','G']].map(function(g){
    var L=(D.mine||[]).filter(function(p){return p.grp===g[0]&&!isInj(p)&&p.slot!=='IR';}).map(function(p){
      var v=p.rec!=null&&(p.rgp==null||p.rgp>=2)?p.rec:p.ppg;return {p:p,v:v};}).filter(function(x){return x.v!=null;});
    L.sort(function(a,b){return a.v-b.v;});return L[0]?[g[1],L[0]]:null;}).filter(Boolean);
  if(lo.length)h+='<div class="bd-lo">'+lo.map(function(x){
    return '<div data-pr="'+x[1].p.id+'"><i>Your low '+x[0]+'</i><b>'+esc(lastN(x[1].p.n))+'</b><em>'+f(x[1].v,1)+'<small>'+(x[0]==='G'?'a start':'a game')+'</small></em></div>';}).join('')+'</div>';
  h+='</div>';
  var W=((S&&S.week)||[]).filter(function(r){return r.e!=null&&r.gl>0;}).slice().sort(function(a,b){return b.e-a.e;}).slice(0,10);
  if(R.over||!R.nl||!W.length){
    h+='<div class="gp-day"><div class="gp-dh"><span>Free agents, rest of week</span></div>'
      +emHero('chart',R.over||!R.nl?'This week is played out':'No free agent games left','Next week&rsquo;s board fills in '+(rs||'when it starts')+'. Every free agent is in Players.','gy')+'</div>';
    return h;
  }
  h+='<div class="gp-day"><div class="gp-dh"><span>Free agents, rest of week</span><span class="sec-r">Skaters</span></div><div class="grp bd-tb"><div class="bd-h"><span>Player</span><span>Last 15</span><span class="w">Week</span></div>';
  W.forEach(function(r){var p=ALL[r.id]||r,rec=p.rec!=null?p.rec:null,ppg=p.ppg;
    h+='<div class="bd-r" data-pr="'+r.id+'">'+avHtml(r.id,r.tm)+'<div class="bd-m"><div class="bd-n">'+esc(r.n)+'<i>'+esc(r.pos)+'</i></div>'
      +'<div class="bd-s">'+(r.w?'<span class="warn">Waivers</span> &middot; ':'')+esc(r.tm)+(r.rl?' &middot; '+esc(rlTxt(r.rl)):'')+'</div></div>'
      +'<span class="bd-c'+(rec!=null&&ppg!=null&&rec>=ppg*1.25?' up':'')+'">'+(rec!=null?f(rec,1):'-')+'</span><span class="bd-c w">'+f(r.e,1)+'<small>'+r.gl+' gm</small></span></div>';});
  h+='</div><div class="sec-f">Week = points he should score in his games left. Last 15 = points a game, last 15 days, green when hotter than his season. Every free agent is in Players.</div></div>';
  return h;
}
function uiGamePlan(){
  var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null,S=D.streams,WP=D.weekplan||{},C=D.clock;
  if(!P||!C)return;
  if(lvNow()==='scout'){
    uiPut('This week\'s moves',scBoard(P),{v:'moves',s:'plan',c:0,h2:'Your week'});
    $$('.card[data-ut="See the details"],.card[data-ut="Next week preview"]').forEach(function(x){x.parentNode.removeChild(x);});
    return;
  }
  var h='',fi=LK.first(),n=C.labels.length,ch=WP.changes||[],M=P.matchup;
  var today=C.dates&&C.dates[fi]===etToday();
  /* summary: what the moves add and what that does to the matchup */
  if(P.moves.length){
    h+='<div class="grp gp-sum"><div class="gp-t"><div class="gp-k">'+P.moves.length+' move'+(P.moves.length===1?'':'s')+' this week</div><div class="gp-v'+(P.gain>0?' good':'')+'">'+gH(P.gain||0,1)+'</div></div>';
    if(M){var pa=M.p_win_after;
      h+='<div class="gp-t"><div class="gp-k">Win chance</div><div class="gp-v">'+Math.round(M.p_win*100)+'%'+(pa!=null&&P.moves.length&&Math.round(pa*100)!==Math.round(M.p_win*100)?'<span class="gp-ar">&rarr;</span><span class="good">'+Math.round(pa*100)+'%</span>':'')+'</div></div>';}
    h+='</div>';
  }
  /* problems first, only when there is one */
  var warns=[];
  if(P.hidden)warns.push(P.hidden+' move'+(P.hidden===1?'':'s')+' for a day that already started '+(P.hidden===1?'was':'were')+' taken off. A fresh plan builds shortly after puck drop.');
  if(P.cautious)warns.push('Line data couldn’t be loaded this update, so only moves from the last good update are shown.');
  if(WP.saved===false)warns.push('Some data was missing in this update. Double-check a move before you make it; the next good update replaces this plan.');
  var pr=gpPendingRows(P);
  if(pr)h+='<div class="grp gp-gap">'+pr+'</div>';
  h+=gpActRows(P.activate,null,true);
  if(warns.length)h+='<div class="grp gp-gap">'+warns.map(function(w){return '<div class="row"><span class="ric wn">'+SF.warn+'</span><div class="row-m"><div class="row-s" style="color:var(--label)">'+esc(w)+'</div></div></div>';}).join('')+'</div>';
  /* the moves, day by day, each with the deadline to make it */
  var any=false;
  for(var i=fi;i<n;i++){
    var mv=P.moves.filter(function(m){return m.t===i;}),cl=P.moves.filter(function(m){return m.waiver&&m.t-1===i;});
    if(!mv.length&&!cl.length)continue;
    any=true;
    var lbl=(i===fi&&today)?'Today':dayShort(C.labels[i]),lt=gpLockTxt(i);
    h+='<div class="gp-day"><div class="gp-dh"><span>'+esc(lbl)+'</span>'+(lt?'<span class="sec-r">'+SF.clock+esc(lt)+'</span>':'')+'</div><div class="grp">'
      +cl.map(gpClaimRow).join('')+mv.map(function(m){return gpRow(m);}).join('')+'</div></div>';
  }
  if(!any){var SIT=mvSit(P);
    h+=rnHtml(SIT||gpQuiet());
  }
  h+=gpBudget(P);
  var kh=keptHtml();if(kh)h+=kh;
  var dr=gpDroppedRows(ch,fi,false);
  if(dr)h+='<div class="gp-day"><div class="gp-dh"><span>Dropped from the plan</span></div><div class="grp">'+dr+'</div></div>';
  uiPut('This week\'s moves',h,{v:'moves',s:'plan',c:0});
  uiGamePlanDetails(P,WP,fi);
}
/* Moves the plan dropped, each with why and when (user, 2026-12-17: "the app suggested dropping ian moore for casey
   mittelstadt... now its gone"). The server keeps each one until its day starts (weekplan._carry_changes), so the reason
   is still there when you come back, not just for the one update that dropped it. Shown on Game plan and in Today's To do. */
function gpDroppedRows(ch,fi,link){
  var C=D.clock,onR={};(D.mine||[]).forEach(function(p){onR[p.id]=1;});
  return (ch||[]).filter(function(c){var i=C&&C.labels?C.labels.indexOf(c.day):-1;return i>=fi&&!onR[c.add.id];}).map(function(c){
    var tag=link?'button type="button" data-go="moves/plan"':'div',end=link?'button':'div';
    return '<'+tag+' class="row gp-drop"><span class="ric gy">'+SF.swap+'</span><div class="row-m"><div class="row-t">No longer: '+esc(lastName(c.add.n))+' for '+esc(lastName(c.drop.n))+'</div><div class="row-s">'+esc(c.why)+(c.at?' &middot; '+esc(etTime(c.at)):'')+'</div></div>'+(link?'<span class="rchev">'+SF.chev+'</span>':'')+'</'+end+'>';}).join('');
}
function uiGamePlanDetails(P,WP,fi){
  var C=D.clock,h='',done=WP.done||[],missed=WP.missed||[];
  /* day by day: your lineup's projected points with and without the moves, and empty lineup spots */
  if(P.after&&P.before){
    var rows=[];P.after.forEach(function(a,i){if(LK.closed(i))return;var b=P.before[i]||a;rows.push({d:dayShort(a.day),now:b.pts,plan:a.pts,open:a.open,was:b.open});});
    if(rows.length){
      h+='<h3>Day by day</h3><table class="gp-tb"><thead><tr><th>Day</th><th>Pts now</th><th>With moves</th><th>Empty</th></tr></thead><tbody>'
        +rows.map(function(r){var dl=r.plan-r.now;return '<tr><td><b>'+esc(r.d)+'</b></td><td>'+f(r.now,1)+'</td><td>'+f(r.plan,1)+(dl>0.05?' <span class="good">'+sgn(dl,1)+'</span>':'')+'</td><td>'
          +'<span class="'+(r.open?(r.open>=3?'bad':'warn'):'good')+'">'+r.open+'</span>'+(r.open!==r.was?' <span class="muted">(was '+r.was+')</span>':'')+'</td></tr>';}).join('')
        +'</tbody></table><div class="muted gp-fine">Empty means a lineup spot (9 F, 5 D, 1 UTIL, 2 G) with nobody who plays that day. Those days are where a pickup scores for you.</div>';
    }
  }
  /* goalie start / bench calls by day */
  var gl=[];
  (D.goalies||[]).forEach(function(g){(g.rows||[]).forEach(function(r){
    var i=C.labels.indexOf(r.day);if(i<0||LK.closed(i))return;gl.push({i:i,g:g.p,r:gCallRow(gDay(i),g.p,r)});});});
  if(gl.length){
    gl.sort(function(a,b){return a.i-b.i;});
    h+='<h3>Goalies</h3><ul class="pbl">'+gl.map(function(x){
      return '<li><span class="muted">'+esc(dayShort(x.r.day))+'</span> <a class="pl" data-id="'+x.g.id+'">'+esc(x.g.n)+'</a> '+(x.r.home?'vs':'@')+' '+esc(x.r.opp)+': <span class="pill '+x.r.cls+'">'+esc(sentCase(x.r.verdict))+'</span></li>';}).join('')+'</ul>';
  }
  if(done.length||missed.length){
    h+='<h3>Earlier this week</h3><ul class="pbl">'
      +done.map(function(m){return wpMove(Object.assign({},m,{state:'done'}));}).join('')
      +missed.map(function(m){return wpMove(Object.assign({},m,{state:'missed'}));}).join('')+'</ul>';
  }
  h+='<h3>How the plan works</h3><div class="muted gp-fine">One plan for the whole app: the Today screen, this page and the alerts all use these moves. '
    +'A move is on the list when it adds at least 1 point this week after anything it costs you later (0.5 in the last 3 days of the week, since unused moves don\u2019t carry over), so every move here is one to make. '
    +'Points come from games that count: a player\u2019s game only counts when he fits in your lineup that day, so a move can win even when both players have the same games. '
    +'If a player is out and you have an open IR spot, the plan moves him to IR instead of dropping him (the pickup still uses one of your moves). '
    +'The list stays put through the week and only changes for real news (an injury, a line change, a better move), and it says what changed. '
    +'Never suggested as drops: players producing for you (1.9+ pts a game this season or 2.2+ lately), stars, and anyone you tap Keep on. '
    +'Waivers clear after a day, so a player on waivers needs a claim the day before. It is a projection, not a guarantee: check late scratches and goalie news the morning of.</div>';
  uiPut('See the details',h,{v:'moves',s:'plan',c:1});
}
function uiPlaybook(){
  uiGamePlan();
  var WP=D.weekplan||{},PV=WP&&WP.preview;
  if(PV&&lvNow()!=='scout'){
    var g='<div class="muted" style="margin-bottom:6px">Draft for the week starting <b>'+esc(PV.first_day||'')+'</b>: +'+f(PV.gain,1)+' projected points ('+f(PV.base,0)+' &rarr; '+f(PV.total,0)+'). Built from your roster and the real schedule as of now. It becomes the plan on the first update of the new week, with fresher news.</div>';
    g+=gpActRows(PV.activate,'First, before any add');
    var byDay={},order=[];
    /* leftover moves (2026-12-10): with no games left this week, its unused moves can make next week's first-day moves now */
    var NOW='Make now, with this week\u2019s leftover moves';
    if(PV.now)g+='<div class="muted" style="margin:2px 0 6px">No NHL games are left this week, but '+PV.extra+' of its moves are still unused and expire Sunday. The first '+(PV.now===1?'move':PV.now+' moves')+' below can be made today with them, which saves next week\u2019s moves for later.</div>';
    PV.moves.forEach(function(m){var k=m.now?NOW:m.day;if(!byDay[k]){byDay[k]=[];order.push(k);}byDay[k].push(m);});
    if(!order.length)g+=rnHtml({k:'hold',t:'Your roster is ready for next week',s:'No pickup beats it for next week yet. I\u2019ll fill this in as lines and goalie news settle.'},'rn-sm');
    order.forEach(function(d){g+='<div class="pbh">'+esc(d)+'</div><ul class="pbl">'+byDay[d].map(function(m){return wpMove({add:m.add,drop:m.drop,games:m.games,gain:m.gain,tier:m.tier,conf:m.conf,why1:m.why1,why:m.why,state:'preview'});}).join('')+'</ul>';});
    uiPut('Next week preview',g,{v:'moves',s:'plan',c:0});
  }else{
    $$('.card[data-ut="Next week preview"]').forEach(function(x){x.parentNode.removeChild(x);});
  }
}

/* ---------- Today: what to do before the day's first puck drop (or that there is nothing to do), in one card ---------- */
function etTime(ms){try{return new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',hour:'numeric',minute:'2-digit'}).format(new Date(ms));}catch(e){return '';}}
function etToday(){return nyIso();}   /* nyIso keeps one formatter (poOn asks this once per trade deal) */
/* =====================================================================================================
   LIQUID GLASS SHELL
   Floating glass tab bar with a sliding lens (tap or drag), minimizes on scroll; large title that
   collapses into the glass nav bar; segmented control with a sliding thumb; iOS sheet for players;
   Apple Sports style scoreboard on Today. Everything respects Reduce Motion.
   ===================================================================================================== */
var SF={
  today:'<svg viewBox="0 0 28 28"><path class="f" d="M14 3.2c.5 0 1 .2 1.4.5l9 7.6c.4.4.6.9.6 1.4v10.1c0 1.5-1.2 2.7-2.7 2.7h-4.6c-.8 0-1.4-.6-1.4-1.4v-5.4c0-.8-.6-1.4-1.4-1.4h-1.8c-.8 0-1.4.6-1.4 1.4v5.4c0 .8-.6 1.4-1.4 1.4H5.7C4.2 25.5 3 24.3 3 22.8V12.7c0-.5.2-1 .6-1.4l9-7.6c.4-.3.9-.5 1.4-.5z"/></svg>',
  moves:'<svg viewBox="0 0 28 28"><path class="s" d="M9 4.5L4.5 9 9 13.5M4.8 9h17.7M19 14.5l4.5 4.5-4.5 4.5M23.2 19H5.5"/></svg>',
  roster:'<svg viewBox="0 0 28 28"><circle class="f" cx="10.5" cy="9" r="4.3"/><path class="f" d="M2.5 22.3c0-3.9 3.6-6.8 8-6.8s8 2.9 8 6.8c0 .9-.7 1.4-1.6 1.4H4.1c-.9 0-1.6-.5-1.6-1.4z"/><circle class="f" cx="19.6" cy="10" r="3.4"/><path class="f" d="M19.4 15.6c3.6 0 6.1 2.4 6.1 5.4 0 .8-.6 1.3-1.3 1.3h-3.6c.2-.6.3-1.3.3-2 0-1.8-.7-3.4-1.9-4.6.1 0 .3-.1.4-.1z"/></svg>',
  players:'<svg viewBox="0 0 28 28"><circle class="s" cx="12.3" cy="12.3" r="7.3"/><path class="s" d="M17.6 17.6l6 6"/></svg>',
  league:'<svg viewBox="0 0 28 28"><path class="f" d="M8 3.5h12c.6 0 1 .4 1 1v1h2.6c.8 0 1.4.6 1.4 1.4v1.2c0 3-2.2 5.4-5.1 5.8-.9 1.6-2.4 2.8-4.2 3.2V20h2.6c.9 0 1.6.7 1.6 1.6v2.3c0 .3-.3.6-.6.6H8.7c-.3 0-.6-.3-.6-.6v-2.3c0-.9.7-1.6 1.6-1.6h2.6v-2.9c-1.8-.4-3.3-1.6-4.2-3.2C5.2 13.5 3 11.1 3 8.1V6.9c0-.8.6-1.4 1.4-1.4H7v-1c0-.6.4-1 1-1zm-3 4v.6c0 1.6 1 2.9 2.4 3.4-.3-1-.4-2-.4-3V7.5H5zm16 0v1c0 1-.1 2-.4 3 1.4-.5 2.4-1.8 2.4-3.4v-.6h-2z"/></svg>',
  person:'<svg viewBox="0 0 28 28"><circle class="s" cx="14" cy="14" r="10.5"/><circle class="s" cx="14" cy="11.6" r="3.6"/><path class="s" d="M7.4 21.6c1.5-2.4 3.9-3.7 6.6-3.7s5.1 1.3 6.6 3.7"/></svg>',
  refresh:'<svg viewBox="0 0 28 28"><path class="s" d="M22.5 14a8.5 8.5 0 1 1-2.5-6M20.6 3.6v4.8h-4.8"/></svg>',
  xmark:'<svg viewBox="0 0 28 28"><path class="s" d="M8.5 8.5l11 11M19.5 8.5l-11 11"/></svg>',
  check:'<svg viewBox="0 0 28 28"><circle class="f" cx="14" cy="14" r="12"/><path class="k" d="M8.6 14.4l3.6 3.5 7.2-7.6"/></svg>',
  warn:'<svg viewBox="0 0 28 28"><path class="f" d="M12.3 4.2c.8-1.3 2.6-1.3 3.4 0l9.2 15.9c.8 1.3-.2 3-1.7 3H4.8c-1.5 0-2.5-1.7-1.7-3z"/><path class="k" d="M14 10v5.2M14 18.6v.1"/></svg>',
  chev:'<svg viewBox="0 0 28 28"><path class="s" d="M11 7l7 7-7 7"/></svg>',
  swap:'<svg viewBox="0 0 28 28"><path class="s" d="M8 6v15M4.5 17.5L8 21l3.5-3.5M20 22V7M16.5 10.5L20 7l3.5 3.5"/></svg>',
  plus:'<svg viewBox="0 0 28 28"><path class="k" d="M14 8v12M8 14h12"/></svg>',
  minus:'<svg viewBox="0 0 28 28"><path class="k" d="M8 14h12"/></svg>',
  up:'<svg viewBox="0 0 28 28"><path class="k" d="M14 21V8M8.5 13L14 7.5l5.5 5.5"/></svg>',
  dn:'<svg viewBox="0 0 28 28"><path class="k" d="M14 7v13M8.5 15l5.5 5.5 5.5-5.5"/></svg>',
  clock:'<svg viewBox="0 0 28 28"><circle class="s" cx="14" cy="14" r="10"/><path class="s" d="M14 8.5V14l3.5 2.2"/></svg>',
  chart:'<svg viewBox="0 0 28 28"><path class="s" d="M6 22V14M12 22V8M18 22v-6M24 22V11"/></svg>',
  goals:'<svg viewBox="0 0 28 28"><path class="s" d="M5 21V9.5h18V21M5 21h18M9 9.5 7 21M19 9.5l2 11.5"/><circle cx="14" cy="17" r="2" fill="currentColor"/></svg>'
};
var RM=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function hue(s){var h=0;s=String(s||'');for(var i=0;i<s.length;i++)h=(h*31+s.charCodeAt(i))%360;return h;}
function initials(n){var w=String(n||'').replace(/[^A-Za-z0-9' ]/g,'').split(/\s+/).filter(Boolean);return ((w[0]||'?').charAt(0)+(w[1]?w[1].charAt(0):'')).toUpperCase();}

/* ---------- shell: nav bar, large title, tab bar ---------- */
function glBuild(){
  var wrap=document.querySelector('.wrap');
  /* large title */
  var lh=document.createElement('header');lh.id='lhead';
  var eye='';try{eye=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',weekday:'long',month:'long',day:'numeric'}).format(new Date());}catch(e){}
  lh.innerHTML='<div class="lh-eye">'+esc(eye)+'</div><h1 class="lh-t" id="lhT">Today</h1><div class="lh-sub">'+esc(D.me)+' &middot; '+esc(D.rec)+'</div>';
  wrap.insertBefore(lh,wrap.firstChild);
  /* glass nav bar: inline title + refresh button */
  var nb=document.createElement('div');nb.id='gnav';
  nb.innerHTML='<div class="gn-edge"></div><div class="gn-row"><div class="gn-side"></div><div class="gn-t" id="gnT">Today</div><div class="gn-side gn-r"></div>'
    +'<div class="gn-wm" aria-hidden="true"><i><img data-appic="1" src="'+apIconSrc(AP.icon)+'" alt=""></i><b>RYFT</b><em class="gn-md">Scout</em></div></div>';
  document.body.appendChild(nb);
  var rf=document.getElementById('rfbar');if(rf&&rf.parentNode!==document.body)document.body.appendChild(rf);
  var rb=document.getElementById('rfbtn');
  var sb0=document.createElement('button');sb0.type='button';sb0.id='stbtn';sb0.className='gbtn glass';sb0.innerHTML=SF.person;sb0.setAttribute('aria-label','Settings');
  sb0.addEventListener('click',function(){cfgOpen();});nb.querySelector('.gn-side').appendChild(sb0);
  /* Ask Ryft: the assistant's mark, beside refresh on every screen */
  var ak=document.createElement('button');ak.type='button';ak.id='akbtn';ak.className='gbtn glass';ak.setAttribute('aria-label','Ask Ryft');
  ak.innerHTML='<span class="rr-ic">'+RR_IC+'</span>';nb.querySelector('.gn-r').appendChild(ak);
  if(rb){rb.className='gbtn glass';rb.removeAttribute('style');rb.innerHTML=SF.refresh;rb.setAttribute('aria-label','Refresh data');nb.querySelector('.gn-r').appendChild(rb);}
  /* tab bar: capsule + detached search button (iOS 26) */
  var old=document.getElementById('bnav');if(old)old.parentNode.removeChild(old);
  var tb=document.createElement('nav');tb.id='bnav';tb.setAttribute('aria-label','Main');
  var cap=VIEWS.filter(function(v){return v.id!=='players';});
  tb.innerHTML='<div class="gn-edge bot"></div><div class="tbcap glass" id="tbcap"><div class="lens" id="lens"></div>'
    +cap.map(function(v){return '<button type="button" data-go="'+v.id+'" id="bn-'+v.id+'" aria-label="'+v.label+'">'+SF[v.id]+'<span>'+v.label+'</span></button>';}).join('')
    +'</div><button type="button" class="tbmini glass" id="tbmini" aria-label="Show tabs" tabindex="-1"></button><button type="button" class="tbsearch glass" data-go="players/main" id="bn-players" aria-label="Search players">'+SF.players+'</button>';
  document.body.appendChild(tb);
  (function(){var mi=document.getElementById('tbmini'),v=UI.view;if(mi&&v&&v!=='players'&&SF[v]){mi._v=v;mi.innerHTML=SF[v];}})();
  glTabDrag(tb.querySelector('#tbcap'));
  window.addEventListener('scroll',glScroll,{passive:true});
  window.addEventListener('resize',function(){glLens(false);glThumb(false);});
  glScroll();
}
function glLens(anim){
  var cap=document.getElementById('tbcap'),ln=document.getElementById('lens');if(!cap||!ln)return;
  var b=cap.querySelector('button.on');
  if(!b){ln.style.opacity='0';return;}
  ln.style.opacity='';
  var w=b.offsetWidth,x=b.offsetLeft;                  /* read both before writing: one layout, not two */
  if(anim===false)ln.classList.add('nt');
  ln.style.width=w+'px';ln.style.transform='translateX('+x+'px)';
  if(anim===false){void ln.offsetWidth;ln.classList.remove('nt');}
  else if(!RM){ln.classList.remove('pop');void ln.offsetWidth;ln.classList.add('pop');}
}
/* drag the lens across the tab bar, like iOS 26 */
function glTabDrag(cap){
  var x0=null,moved=false,ln=document.getElementById('lens'),bs;
  function at(x){var r=cap.getBoundingClientRect(),best=null,bd=1e9;bs.forEach(function(b){var c=r.left+b.offsetLeft+b.offsetWidth/2,d=Math.abs(c-x);if(d<bd){bd=d;best=b;}});return best;}
  cap.addEventListener('pointerdown',function(e){
    if(document.getElementById('bnav').classList.contains('min'))return;
    bs=[].slice.call(cap.querySelectorAll('button'));x0=e.clientX;moved=false;
    ln.classList.add('held');
  });
  window.addEventListener('pointermove',function(e){
    if(x0==null)return;
    if(!moved&&Math.abs(e.clientX-x0)<8)return;
    moved=true;ln.classList.add('drag');cap.classList.add('dragging');
    var r=cap.getBoundingClientRect(),w=ln.offsetWidth,x=Math.max(4,Math.min(r.width-w-4,e.clientX-r.left-w/2));
    ln.style.transform='translateX('+x+'px)';
    var b=at(e.clientX);bs.forEach(function(y){y.classList.toggle('hov',y===b);});
  });
  function end(e){
    if(x0==null)return;
    ln.classList.remove('held','drag');cap.classList.remove('dragging');bs.forEach(function(y){y.classList.remove('hov');});
    if(moved){var b=at(e.clientX);if(b)showTab(b.getAttribute('data-go'));else glLens();cap._sup=Date.now();}
    x0=null;
  }
  window.addEventListener('pointerup',end);window.addEventListener('pointercancel',function(){if(x0==null)return;ln.classList.remove('held','drag');x0=null;glLens();});
  cap.addEventListener('click',function(e){if(cap._sup&&Date.now()-cap._sup<400){e.stopPropagation();e.preventDefault();}},true);
}
/* iOS can leave the visible screen offset from the page the fixed bars are laid out on (after a sheet closes, the keyboard, or
   coming back to the app), so the top bar floats mid-screen. visualViewport says by how much; every fixed bar follows it. */
var PIN={y:0};
function glPin(){
  var ae=document.activeElement,typing=ae&&/^(INPUT|SELECT|TEXTAREA)$/.test(ae.tagName);
  /* glScroll calls this on every scroll event: with no field focused the answer is always 0, so don't read visualViewport
     (reading it can force a style/layout flush in the middle of a scroll) */
  if(!typing&&!PIN.y)return;
  var vv=window.visualViewport,y=(typing&&vv)?vv.offsetTop:0;
  if(!typing||!isFinite(y)||Math.abs(y)<1||(typeof SH!=='undefined'&&SH.open))y=0;   /* never follow a bounce or zoom, only the keyboard */
  y=Math.round(y);
  if(y===PIN.y)return;
  PIN.y=y;document.documentElement.style.setProperty('--vvy',y+'px');
}
if(window.visualViewport){window.visualViewport.addEventListener('scroll',glPin);window.visualViewport.addEventListener('resize',glPin);}

/* Page edges. The page itself never rubber-bands any more (html{overscroll-behavior:none}): on iOS that bounce is what
   dragged the fixed top bar and its blur down the screen, and sometimes left it stuck there. Instead only the content
   stretches at the top and bottom, under bars that stay put, and a fast flick into an edge gives a small spring. */
var BAND={y0:null,x0:0,ax:0,on:false,base:0,inner:false,lt:0,ly:0,v:0,t:0};
/* the page height is kept up to date by a ResizeObserver, so touches and scrolls never force a layout just to read it */
function bandMax(){if(BAND.max==null||!window.ResizeObserver)BAND.max=Math.max(0,document.documentElement.scrollHeight-window.innerHeight);return BAND.max;}
(function(){function upd(){BAND.max=null;if(typeof GS!=='undefined')GS.lim=null;}window.addEventListener('resize',upd,{passive:true});
  if(window.ResizeObserver){var ro=new ResizeObserver(upd),go=function(){var w=document.querySelector('.wrap');if(w)ro.observe(w);else setTimeout(go,200);};go();}})();
function bandOff(){return (typeof SH!=='undefined'&&(SH.open||SH.closing_busy))||document.documentElement.classList.contains('sheet-on')||document.body.classList.contains('mlock');}
function bandInner(el){
  for(;el&&el!==document.body&&el!==document.documentElement;el=el.parentElement){
    if(el.id==='modal')return true;
    var oy=getComputedStyle(el).overflowY;if((oy==='auto'||oy==='scroll')&&el.scrollHeight>el.clientHeight+1)return true;
  }
  return false;
}
function bandSet(px,mode){
  var w=document.querySelector('.wrap');if(!w)return;
  w.classList.toggle('band-back',mode==='back');w.classList.toggle('band-kick',mode==='kick');
  w.style.transform=Math.abs(px)>=0.5?'translate3d(0,'+px.toFixed(1)+'px,0)':'';
  var t=document.getElementById('lhT');if(t)t.style.transform=px>0?'scale('+Math.min(1.1,1+px/900).toFixed(4)+')':'';
  clearTimeout(BAND.t);if(mode==='back')BAND.t=setTimeout(function(){w.classList.remove('band-back');},650);
}
function bandRubber(d){var H=window.innerHeight||800,a=Math.abs(d),r=(1-1/(a*0.55/H+1))*H;return d<0?-r:r;}
document.addEventListener('touchstart',function(e){
  BAND.y0=null;if(RM||e.touches.length!==1||bandOff())return;
  BAND.y0=e.touches[0].clientY;BAND.x0=e.touches[0].clientX;BAND.ax=0;BAND.on=false;BAND.ly=BAND.y0;BAND.inner=null;BAND.tg=e.target;
},{passive:true});
document.addEventListener('touchmove',function(e){
  if(BAND.y0==null||BAND.inner===true||e.touches.length!==1)return;
  var y=e.touches[0].clientY,dy=y-BAND.y0,dx=e.touches[0].clientX-BAND.x0;
  if(!BAND.ax){if(Math.abs(dy)<6&&Math.abs(dx)<6)return;BAND.ax=Math.abs(dy)>Math.abs(dx)?1:-1;}
  if(BAND.ax<0)return;                                                  /* sideways swipe (tables, chips) */
  var sy=window.pageYOffset||0;
  if(!BAND.on){
    var down=y>BAND.ly;BAND.ly=y;
    if(sy<=0.5&&down)BAND.on=1;else if(!down&&sy>=bandMax()-1)BAND.on=-1;else return;
    if(BAND.inner==null)BAND.inner=bandInner(BAND.tg);                  /* only now: is the finger in a scroll box of its own? */
    if(BAND.inner){BAND.on=false;return;}
    BAND.base=y;return;
  }
  BAND.ly=y;var d=y-BAND.base;
  if(d*BAND.on<=0){BAND.on=false;bandSet(0);return;}                    /* finger came back past the edge: scroll normally */
  bandSet(bandRubber(d));
},{passive:true});
function bandEnd(){if(BAND.on){BAND.on=false;bandSet(0,'back');}BAND.y0=null;}
document.addEventListener('touchend',bandEnd,{passive:true});document.addEventListener('touchcancel',bandEnd,{passive:true});
/* momentum: a quick flick that runs into the top or bottom gets a short spring instead of a dead stop */
window.addEventListener('scroll',function(){
  var y=window.pageYOffset||0,now=performance.now(),dt=now-BAND.lt;
  if(dt>0&&dt<120)BAND.v=BAND.v*0.4+(y-BAND.lpy)/dt*0.6;else BAND.v=0;
  BAND.lt=now;BAND.lpy=y;
  if(RM||BAND.y0!=null||bandOff()||Math.abs(BAND.v)<0.9)return;
  var max=bandMax();
  if(y<=0.5&&BAND.v<0){bandFling(-BAND.v);BAND.v=0;}
  else if(y>=max-1&&BAND.v>0){bandFling(-BAND.v);BAND.v=0;}
},{passive:true});
/* One continuous spring that starts at the flick's own speed (no stop, jump, return). It is a damped spring
   x(t) = v*t*e^(-w*t), sampled into keyframes and run by the compositor (transform only), so it stays smooth
   even while the page is busy. v is in px/ms; positive = content moves down (hit the top). */
function bandFling(v){
  var w=document.querySelector('.wrap');if(!w||!w.animate)return;
  var a=Math.abs(v),peak=Math.min(56,a*30),om=a/(Math.E*Math.max(peak,1)),N=36,kf=[],kt=[];
  om=Math.max(om,1/140);var dur=Math.min(900,Math.max(380,7/om));
  var t=document.getElementById('lhT');
  for(var i=0;i<=N;i++){var tm=dur*i/N,x=(i===N)?0:v*tm*Math.exp(-om*tm);
    kf.push({transform:'translate3d(0,'+x.toFixed(2)+'px,0)'});
    kt.push({transform:x>0?'scale('+Math.min(1.08,1+x/900).toFixed(4)+')':'none'});}
  bandStop();
  BAND.anim=w.animate(kf,{duration:dur,easing:'linear'});
  if(t&&v>0)BAND.anim2=t.animate(kt,{duration:dur,easing:'linear'});
}
function bandStop(){if(BAND.anim){BAND.anim.cancel();BAND.anim=null;}if(BAND.anim2){BAND.anim2.cancel();BAND.anim2=null;}}
/* the text caret floats off its field while the page or a sheet moves (iOS paints it at the old spot): hide it for the whole drag/scroll, show it again once everything is still */
(function(){var t=0,h=document.documentElement;
  function hide(){if(!/^(INPUT|TEXTAREA)$/.test((document.activeElement||{}).tagName||''))return;h.classList.add('nocaret');clearTimeout(t);}
  function show(){clearTimeout(t);t=setTimeout(function(){h.classList.remove('nocaret');},180);}
  document.addEventListener('touchmove',hide,{passive:true,capture:true});
  document.addEventListener('scroll',function(){hide();show();},{passive:true,capture:true});
  ['touchend','touchcancel'].forEach(function(ev){document.addEventListener(ev,show,{passive:true,capture:true});});
})();
/* a touch during the spring: freeze it where it is and let it settle back, never snap */
document.addEventListener('touchstart',function(){
  if(!BAND.anim||BAND.anim.playState!=='running')return;
  var w=document.querySelector('.wrap'),m=getComputedStyle(w).transform,y=0;
  if(m&&m!=='none'){var p=m.match(/matrix(3d)?\(([^)]+)\)/);if(p){var n=p[2].split(',');y=parseFloat(p[1]?n[13]:n[5])||0;}}
  bandStop();bandSet(y);requestAnimationFrame(function(){bandSet(0,'back');});
},{passive:true});
/* scroll: collapse the large title into the nav bar; minimize the tab bar going down, restore going up */
var GS={y:0,raf:0,acc:0};
/* true while a pinned table/list header (Schedule advantage, Rankings tiers) sits right under the nav bar */
function glJoined(nb){
  var v=document.querySelector('[id^="v-"].on');if(!v)return false;
  var hs=v.querySelectorAll('.edge-wrap.ready .edge-shbg,.rks-th');if(!hs.length)return false;
  var row=nb.querySelector('.gn-row'),b=row?row.getBoundingClientRect().bottom:0;
  for(var i=0;i<hs.length;i++){var r=hs[i].getBoundingClientRect();if(r.height&&r.top<=b+1&&r.bottom>b+2)return true;}
  return false;
}
function glScroll(){
  glPin();
  if(GS.raf)return;
  GS.raf=requestAnimationFrame(function(){
    GS.raf=0;
    var y=window.pageYOffset||0,dy=y-GS.y;GS.y=y;
    var lh=document.getElementById('lhead'),nb=document.getElementById('gnav'),tb=document.getElementById('bnav');
    if(!lh||!nb||document.documentElement.classList.contains('sheet-on'))return;
    var t=document.getElementById('lhT');if(GS.lim==null||GS.limT!==t){GS.limT=t;GS.lim=t.offsetTop+t.offsetHeight-48;}var lim=GS.lim;
    nb.classList.toggle('scrolled',y>lim);
    nb.classList.toggle('edge',y>4);
    nb.classList.toggle('join',y>4&&glJoined(nb));
    if(t.style.transform&&!BAND.on&&!(document.querySelector('.wrap')||{}).style.transform)t.style.transform='';
    /* tab bar */
    if(y<60){GS.acc=0;tb.classList.remove('min');}
    else if(dy>0){GS.acc=Math.max(0,GS.acc)+dy;if(GS.acc>40)tb.classList.add('min');}
    else if(dy<0){GS.acc=Math.min(0,GS.acc)+dy;if(GS.acc<-24)tb.classList.remove('min');}
  });
}
document.addEventListener('click',function(e){
  var tb=document.getElementById('bnav');
  if(tb&&tb.classList.contains('min')&&e.target.closest&&e.target.closest('#tbcap,#tbmini')){e.stopPropagation();e.preventDefault();tb.classList.remove('min');GS.acc=0;}
},true);

/* ---------- segmented control ---------- */
function glThumb(anim){
  var sn=document.getElementById('snav');if(!sn)return;
  var th=sn.querySelector('.thumb'),b=sn.querySelector('button.on');if(!th||!b)return;
  var w=b.offsetWidth,x=b.offsetLeft;                  /* read both before writing: one layout, not two */
  if(anim===false)th.classList.add('nt');
  th.style.width=w+'px';th.style.transform='translateX('+x+'px)';
  if(anim===false){void th.offsetWidth;th.classList.remove('nt');}
}

/* ---------- view transitions ---------- */
/* content that a toggle or filter swaps in place (segmented controls, filter chips) fades up instead of cutting hard;
   compositor-only (opacity + transform), and a second tap mid-fade simply starts a new one from where it is */
function swIn(els){
  if(RM)return;
  [].concat(els).forEach(function(el){
    if(!el||!el.animate||el.hidden)return;
    if(el._sw)try{el._sw.cancel();}catch(e){}
    el._sw=el.animate([{opacity:0,transform:'translate3d(0,6px,0)'},{opacity:1,transform:'none'}],{duration:280,easing:'cubic-bezier(.2,.8,.2,1)'});
  });
}
function glEnter(el,dir){
  if(RM||!el)return;
  el.classList.remove('enter','enter-l','enter-r');void el.offsetWidth;
  el.classList.add(dir>0?'enter-r':(dir<0?'enter-l':'enter'));
}

/* ---------- inset grouped cards: wrap the body so it can animate open and closed ---------- */
function glWrap(c){
  if(!c||c.querySelector(':scope>.cbody'))return;
  var h=c.querySelector(':scope>h2');
  var body=document.createElement('div');body.className='cbody';var inn=document.createElement('div');inn.className='cin';body.appendChild(inn);
  var kids=[].slice.call(c.childNodes);kids.forEach(function(k){if(k!==h)inn.appendChild(k);});
  c.appendChild(body);
  if(h&&!h.querySelector('.hchev'))h.insertAdjacentHTML('beforeend','<span class="hchev">'+SF.chev+'</span>');
}

/* ---------- sheet (player card) ---------- */
var SH={open:false,closing:0,dir:null};
function spSet(v){var w=document.querySelector('.wrap'),m=document.getElementById('modal');
  if(w){if(v==null)w.style.removeProperty('--sp');else w.style.setProperty('--sp',String(v));}
  if(m){if(v==null)m.style.removeProperty('--spm');else m.style.setProperty('--spm',String(v));}
  /* the tab bar slides away under the sheet and back with it; the nav bar fades with it (non-inherited --tbp, see app.css) */
  ['bnav','gnav'].forEach(function(id){var e=document.getElementById(id);if(e){if(v==null)e.style.removeProperty('--tbp');else e.style.setProperty('--tbp',String(v));}});}
function sheetOpen(){
  var m=document.getElementById('modal'),bx=m.querySelector('.box'),de=document.documentElement;if(!bx)return;
  clearTimeout(SH.closing);SH.closing_busy=false;
  var x=bx.querySelector('#mx');if(x){x.innerHTML=SF.xmark;x.className='x gbtn glass';x.setAttribute('aria-label','Close');}
  if(!bx.querySelector('.grab'))bx.insertAdjacentHTML('afterbegin','<div class="grab"></div>');
  var wrap=document.querySelector('.wrap'),y=window.pageYOffset||0;
  if(!SH.open){wrap.style.transformOrigin='50% '+y+'px';wrap.style.setProperty('--clipy',y+'px');}
  SH.open=true;
  de.classList.add('sheet-on','sh-anim');
  /* pull-down to close is wired up before anything else: a sheet opened with no motion (reduced motion, or put back
     after an update reload by updSheet) used to skip it, so it could not be swiped away and the page behind stayed
     locked, which looked like a frozen app (user, 2026-12-16: "the app has frozen up on me") */
  if(!bx._dr){bx._dr=1;sheetDrag(bx);}
  if(RM){spSet(1);return;}
  /* one style flush commits both starting points (sheet below the screen, page not stepped back yet); a second flush
     here used to cost another full-page layout on every open */
  bx.style.transition='none';bx.style.transform='translateY(100%)';spSet(0);void bx.offsetWidth;
  bx.style.transition='';bx.style.transform='';
  requestAnimationFrame(function(){spSet(1);});
}
function sheetClose(dur){
  var m=document.getElementById('modal'),bx=m.querySelector('.box'),de=document.documentElement;
  if(!SH.open){m.classList.remove('open');return;}
  SH.open=false;dur=typeof dur==='number'?dur:0;
  de.classList.add('sh-anim');spSet(0);
  /* after a pull, the slide out keeps the finger's speed (dur from sheetDrag) instead of restarting a slow ease */
  if(bx){bx.style.transition=dur?'transform '+dur.toFixed(2)+'s cubic-bezier(.25,.6,.35,1)':'';bx.style.transform='translateY(105%)';}
  m.classList.add('fading');
  SH.closing_busy=true;
  SH.closing=setTimeout(function(){
    SH.closing_busy=false;
    m.classList.remove('open','fading');de.classList.remove('sheet-on','sh-anim');spSet(null);
    var w=document.querySelector('.wrap');w.style.transformOrigin='';
    if(bx){bx.style.transform='';bx.style.transition='';}
    glPin();setTimeout(glPin,250);
  },RM?0:480);
}
/* Close the sheet at once (no slide-out) and unlock the page BEFORE the caller changes tabs or scrolls.
   Compare/Player card > "Try swap" used to start the 0.5 s close, then switch tabs and scroll while the body was still locked
   (position:fixed); when the lock released afterwards, iOS could leave the page shifted down with a dark strip above the header (2026-11-24). */
function sheetCloseNow(){
  var m=document.getElementById('modal'),bx=m&&m.querySelector('.box'),de=document.documentElement,b=document.body,w=document.querySelector('.wrap');
  clearTimeout(SH.closing);SH.open=false;SH.closing_busy=false;
  if(m)m.classList.remove('open','fading');
  de.classList.remove('sheet-on','sh-anim');spSet(null);
  if(w){w.style.transformOrigin='';w.style.removeProperty('--clipy');}
  if(bx)bx.style.transform='';
  b.classList.remove('mlock');b.style.top='';
  glPin();
}
/* iOS keeps odd state after the keyboard closes or the app is reopened: the top bar can end up shifted under the status bar,
   and a closed sheet can leave the "page stepped back" look behind. Put both back to normal. */
function glReset(){
  glPin();
  var de=document.documentElement,w=document.querySelector('.wrap'),m=document.getElementById('modal');
  if(!SH.open&&!SH.closing_busy&&de.classList.contains('sheet-on')){
    de.classList.remove('sheet-on','sh-anim');spSet(null);
    if(w){w.style.transformOrigin='';w.style.removeProperty('--clipy');}
    if(m)m.classList.remove('open','fading');
    document.body.classList.remove('mlock');document.body.style.top='';
  }
  var vv=window.visualViewport;
  if(vv&&(vv.offsetTop>1||vv.pageTop<0)&&!document.body.classList.contains('mlock'))window.scrollTo(window.pageXOffset||0,Math.max(0,window.pageYOffset||0));
}
/* Safety net: the "page stepped back" state (black backdrop, clipped page, top strip) may only exist while a sheet is open or closing.
   If anything ever leaves it behind (e.g. a sheet closed by Compare > Try swap while the tab changes), clear it within half a second. */
function sheetHeal(){var de=document.documentElement;if(!SH.open&&!SH.closing_busy&&de.classList.contains('sheet-on'))glReset();}
setInterval(sheetHeal,400);
document.addEventListener('visibilitychange',function(){if(!document.hidden)glReset();});
window.addEventListener('pageshow',glReset);
document.addEventListener('focusout',function(e){
  if(e.target&&/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName))setTimeout(function(){glReset();window.scrollTo(window.pageXOffset||0,window.pageYOffset||0);},120);
});
/* Pull a sheet down to close it, like a native iOS sheet: it moves as one piece, 1:1 with the finger, stretches a little if
   pulled up, and on release closes or springs back depending on distance AND speed.
   2026-12-11 fix (blank panel above the content on a slow pull): the sheet is its own scroll box, and the old code only took
   over after 3 px. On a slow pull the first touchmoves were left to iOS, which started its own rubber-band of the sheet's
   content (scrollTop < 0); after that preventDefault no longer works, the old "scrollTop > 0" test passed, and both motions
   ran at once: the sheet slid down AND its content bounced down inside it, leaving an empty strip above the header.
   Now a touch that starts at the top turns that bounce off for the touch (overscroll-behavior-y:none) and claims the very
   first downward move, so iOS never starts its own scroll; and a drag never starts while the content is bounced. */
function sheetDrag(bx){
  var de=document.documentElement,y0=null,x0=0,dy=0,t=[],drag=false,H=1,top=false,hx=false,mouse=false,sc=bx,lay=null;
  function start(y,x,tg,m){y0=y;x0=x||0;dy=0;t=[[y,performance.now()]];drag=false;bx._vdrag=false;H=bx.offsetHeight||1;mouse=!!m;
    lay=bx._shl&&!bx._shl.out?bx._shl:null;sc=lay?lay.L:bx;                /* a pushed page: pulling it down goes back, not out */
    top=sc.scrollTop<=0;hx=!!(tg&&muScrollsX(tg,bx));
    if(top)sc.style.overscrollBehaviorY='none';}
  function move(y,ev,x){
    if(y0==null)return;
    var d=y-y0,ax=x!=null?Math.abs(x-x0):0;
    if(!drag){
      if(bx._swx||!top||d<=0)return;                                   /* sideways paging, or scrolling the content */
      if(sc.scrollTop>0){top=false;sc.style.overscrollBehaviorY='';return;}
      if(ax>=d)return;                                                  /* more sideways than down: not a pull */
      if(hx&&(d<8||ax*1.5>d))return;                                    /* inside a sideways-scrolling row: be sure first */
      if(ev&&ev.cancelable)ev.preventDefault();                         /* claim it before iOS starts its own scroll */
      if(d<3&&!mouse)return;
      if(sc.scrollTop<0)sc.scrollTop=0;
      drag=true;bx._vdrag=true;
      if(!lay){bx.style.transition='none';de.classList.remove('sh-anim');}
    }
    if(ev&&ev.cancelable)ev.preventDefault();
    dy=d;t.push([y,performance.now()]);if(t.length>6)t.shift();
    if(lay){shlDown(bx,Math.max(0,dy));return;}
    var tr=dy>=0?dy:-Math.pow(-dy,0.72);
    bx.style.transform='translate3d(0,'+tr.toFixed(1)+'px,0)';
    spSet(Math.max(0,Math.min(1,1-Math.max(0,dy)/H)).toFixed(3));
  }
  function end(){
    if(y0==null)return;y0=null;sc.style.overscrollBehaviorY='';
    if(!drag)return;drag=false;bx._vdrag=false;
    /* speed over the last ~80 ms only, so a pull that slows down before release isn't read as a flick */
    var b=t[t.length-1],a=t[0],now=performance.now();
    for(var i=t.length-1;i>=0;i--){if(b[1]-t[i][1]>80)break;a=t[i];}
    var v=(b&&a&&b[1]>a[1]&&now-b[1]<100)?(b[0]-a[0])/(b[1]-a[1]):0;
    if(lay){
      if(v>-0.2&&(dy>H*0.25||v>0.5||(v>0.25&&dy>50))){var rl=Math.max(0,H-dy);shlPop('d',v>0.05?Math.max(0.2,Math.min(0.4,rl/(v*1000)*1.8)):0.38);}
      else shlDown(bx,0,0.45);
      return;
    }
    de.classList.add('sh-anim');
    if(v>-0.2&&(dy>H*0.25||v>0.5||(v>0.25&&dy>50))){
      /* carry the finger's speed into the slide out: a fast flick leaves fast, a slow release glides */
      var rest=Math.max(0,H-dy),dur=v>0.05?Math.max(0.2,Math.min(0.45,rest/(v*1000)*1.8)):0.45;
      sheetClose(dur);
    }
    else{bx.style.transition='';bx.style.transform='';spSet(1);}
  }
  bx.addEventListener('touchstart',function(e){if(e.touches.length===1)start(e.touches[0].clientY,e.touches[0].clientX,e.target);},{passive:true});
  bx.addEventListener('touchmove',function(e){move(e.touches[0].clientY,e,e.touches[0].clientX);},{passive:false});
  bx.addEventListener('touchend',end);bx.addEventListener('touchcancel',end);
  bx.addEventListener('pointerdown',function(e){if(e.pointerType==='mouse'&&e.target.closest('.grab,.mhead'))start(e.clientY,null,null,1);});
  window.addEventListener('pointermove',function(e){if(e.pointerType==='mouse')move(e.clientY,null);});
  window.addEventListener('pointerup',function(e){if(e.pointerType==='mouse')end();});
}

/* ---------- numbers that count up ---------- */
function glCount(root){
  $$('[data-cu]',root).forEach(function(el){
    var v=parseFloat(el.getAttribute('data-cu')),dec=+(el.getAttribute('data-dec')||0),suf=el.getAttribute('data-suf')||'';
    if(RM||isNaN(v)){el.textContent=v.toFixed(dec)+suf;return;}
    var t0=null,dur=RL_DUR+40;   /* same feel as the roll-ins (RL_DUR, rlSet) */
    function step(ts){if(el._cuStop)return;if(!t0)t0=ts;var k=Math.min(1,(ts-t0)/dur),e=1-Math.pow(1-k,5);el.textContent=(v*e).toFixed(dec)+suf;if(k<1)requestAnimationFrame(step);}
    requestAnimationFrame(step);
  });
}

/* ---------- Today: Apple Sports style scoreboard + inset grouped lists ---------- */
function glAv(p,badge,ic){
  var id=p.id,tm=p.tm||(ALL[id]&&ALL[id].tm);
  return '<span class="rav">'+(typeof avHtml==='function'?avHtml(id,tm):'')+(badge?'<i class="rb '+badge+'">'+SF[ic||(badge==='add'?'plus':'minus')]+'</i>':'')+'</span>';
}
function glMoveRow(m,day){return gpRow(m,{week:1,chk:day});}

/* Categories, roto and total-points leagues (cats.py): the Today scoreboard. Head-to-head categories show the
   categories won so far, the win chance and the projected category score, then every category with both sides'
   projected totals and a plain call (Safe / Leaning you / Toss-up / Leaning them / Out of reach): the close ones are
   what the moves chase. Roto shows the projected standings place and roto points per category; total points the
   season total and this week's projection. */
var C_CALL={safe:['Safe','good'],lean_me:['Leaning you','good'],tossup:['Toss-up',''],lean_them:['Leaning them','warn'],lost:['Out of reach','bad']};
function cVal(v,id){if(v==null)return '–';return id==='11'?f(v,3).replace(/^0/,''):id==='10'?f(v,2):f(v,0);}
function cOrd(n){var s=['th','st','nd','rd'],v=n%100;return n+(s[(v-20)%10]||s[v]||s[0]);}
function cBoard(M){
  var mp=D.gameplan&&D.gameplan.mp,h='',top='<div class="sb-top">'+(M.over?'':'<span class="sb-live"></span>')+(mp?'Week '+mp+' &middot; ':'')+(M.over?'No games left':M.days_left+' day'+(M.days_left===1?'':'s')+' left')+'</div>';
  if(M.solo){
    var R=D.roto,hu=pairHues(todayTeam(true),todayTeam(true))[0],st=' style="--h1:'+hu+';--h2:'+hu+'"';
    if(R&&R.cats){
      var mi=(D.teams.filter(function(t){return t.me;})[0]||{}).id;
      h+='<section class="sb"'+st+'>'+top+'<div class="cb-big"><b>'+(R.rank?cOrd(R.rank):'–')+'</b><span>projected place &middot; '+f((R.points||{})[mi]||0,1)+' roto pts</span></div>'
        +'<div class="cb-g">'+R.cats.map(function(c){var sh=c.of>1?(c.pts-1)/(c.of-1):0,cl=sh>=0.75?'safe':sh<=0.25?'lost':'tossup';
          return '<div class="cb-c '+cl+'" aria-label="'+esc(c.n)+'"><b>'+esc(c.l)+'</b><span>'+f(c.pts,1)+'</span><i>of '+c.of+' pts</i></div>';}).join('')+'</div>'
        +'<div class="sb-ft"><span>Moves go where you can climb the most</span></div></section>';
    }else{
      h+='<section class="sb"'+st+'>'+top+'<div class="cb-big"><b>'+f(M.me_now,0)+'</b><span>season points &middot; about '+f(M.proj_me-M.me_now,0)+' more projected this week</span></div></section>';
    }
    return h;
  }
  var C=M.cats,pw=Math.round(M.p_win*100),me=D.me,op=M.opp_name||'Opponent',ph=pairHues(todayTeam(true),todayTeam(false,M)),h1=ph[0],h2=ph[1];
  var mi=muMine(),n=C.cats.length,pm=Math.round(C.proj_w),fin=M.over,tie=M.tied?' &middot; '+f(M.tied,0)+' tied':'';
  if(fin)top='<div class="sb-top">'+(mp?'Week '+mp+' &middot; ':'')+'Final'+tie+'</div>';
  else if(tie)top=top.replace('</div>',tie+'</div>');
  h+='<section class="sb cb'+(mi>=0?' tap':'')+'" style="--h1:'+h1+';--h2:'+h2+'"'
    +(mi>=0?' data-mu="'+mi+'" role="button" tabindex="0" aria-label="Open your matchup: '+esc(me)+' '+f(M.me_now,0)+' categories, '+esc(op)+' '+f(M.opp_now,0)+'"':'')+'>'+top
    +'<div class="sb-row">'
    +'<div class="sb-tm"><div class="mono" style="--h:'+h1+'">'+esc(initials(me))+muImg(todayTeam(true))+'</div><div class="sb-n">'+esc(me)+'</div><div class="sb-r">'+esc(D.rec)+'</div></div>'
    +'<div class="sb-sc"><span class="num'+(M.me_now>=M.opp_now?'':' dim')+'">'+f(M.me_now,0)+'</span><span class="sb-d"></span><span class="num'+(M.me_now>=M.opp_now?' dim':'')+'">'+f(M.opp_now,0)+'</span></div>'
    +'<div class="sb-tm"><div class="mono" style="--h:'+h2+'">'+esc(initials(op))+muImg(todayTeam(false,M))+'</div><div class="sb-n">'+esc(op)+'</div><div class="sb-r">'+esc(M.opp_rec||'')+'</div></div>'
    +'</div>'
    +'<div class="wp"><div class="wp-h"><span>'+(fin?sbWpHead({over:1,pw:M.p_win}):'Win probability')+'</span></div>'
    +'<div class="wp-bar" data-pw="'+pw+'" style="'+wpVars(pw)+'"><i class="a"></i><i class="b"></i></div>'
    +'<div class="wp-l"><span><b>'+pw+'%</b></span><span><b>'+(100-pw)+'%</b></span></div></div>'
    +cbLines(C.cats,fin)
    +'<div class="sb-ft"><span>'+(fin?'Final categories':'Projected categories')+'</span><b>'+(fin?f(M.me_now,0):pm)+'</b><span>&ndash;</span><b>'+(fin?f(M.opp_now,0):n-pm)+'</b>'+(mi>=0?'<span class="sb-go" aria-hidden="true">'+SF.chev+'</span>':'')+'</div>'
    +'</section>';
  return h;
}
/* A categories matchup at a glance (2026-12-17): the categories split into the ones you have, the ones still in play
   (closest first: these are what the moves chase) and the ones out of reach, as small label chips, instead of a grid of
   every category. The full table, with both sides' numbers, is the matchup sheet's Categories tab. */
function catCall(p){return p>=0.85?'safe':p>=0.65?'lean_me':p>0.35?'tossup':p>0.15?'lean_them':'lost';}
function catGroups(rows){
  var y=[],ip=[],out=[];
  rows.forEach(function(r){(r.c==='safe'?y:r.c==='lost'?out:ip).push(r);});
  ip.sort(function(a,b){return Math.abs(a.p-0.5)-Math.abs(b.p-0.5);});
  return {yours:y,play:ip,gone:out};
}
function cbLines(rows,fin){
  var G=catGroups(rows),k=fin?['Won','Tied','Lost']:['Yours','In play','Out of reach'];
  function ln(t,cls,L){if(!L.length)return '';
    return '<div class="cb-l"><span class="cb-k'+(cls?' '+cls:'')+'">'+t+'</span><span class="cb-v">'+L.map(function(r){return '<i'+(r.c==='lean_me'?' class="up"':r.c==='lean_them'?' class="dn"':'')+' title="'+esc(r.n)+'">'+esc(r.l)+'</i>';}).join('')+'</span></div>';}
  return '<div class="cb-ls">'+(fin?ln(k[0],'good',G.yours)+ln(k[1],'',G.play):ln(k[1],'',G.play)+ln(k[0],'good',G.yours))+ln(k[2],'bad',G.gone)+'</div>';
}
/* ---------- Help levels on Today (2026-12-18; user: Scout is for "the diehards that dont want ryft to do everything for
   them that includes more charts and detailed info, and then for the other two tiers the accomodating features").
   The level is saved by the welcome's picker (localStorage fh_lvl, read with hlLevel()). Coach is today's app.
   Scout: no To do, no brief, no "Start here": the same facts as charts and rows, and every call is yours.
   Autopilot (only while the Autopilot switch is really on): lineup changes are a "Done for you" receipt, To do holds only
   the adds, drops and claims that need your OK. ---------- */
function lvNow(){
  try{if(typeof hlLevel==='function'){var a=hlLevel();if(a==='scout'||a==='auto'||a==='coach')return a;}
    var v=localStorage.getItem('fh_lvl');return v==='scout'||v==='auto'?v:'coach';}catch(e){return 'coach';}
}
/* Autopilot level: its switch and what it did today come from the server; read once a load, then Today repaints */
function lvAuto(){
  if(lvNow()!=='auto')return false;
  if(!UI._apF&&typeof fetch==='function'){UI._apF=1;
    fetch('/api/autopilot',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
      if(!j||JSON.stringify(j)===JSON.stringify(CFG.ap))return;CFG.ap=j;try{uiToday();}catch(e){}lvRepaint();}).catch(function(){});}
  return !!(CFG.ap&&CFG.ap.on);
}
function lvApTime(at){var tm=String(at||'').slice(11,16),hh=+tm.slice(0,2);return tm?((hh%12)||12)+tm.slice(2)+(hh<12?' AM':' PM'):'';}
/* what Coach's lineup switch set today, as checked rows at the top of To do (2026-12-19: Autopilot is a switch now,
   not a level, so its receipt is part of the list instead of its own section) */
function lvDoneRows(){
  var T=(CFG.ap&&CFG.ap.today)||[];
  return T.slice().reverse().map(function(r){
    return '<div class="row lv-dn"><span class="ric ok">'+SF.check+'</span><div class="row-m"><div class="row-t">'+esc(r.what)+'</div><div class="row-s">I set it in '+pfN()+' at '+esc(lvApTime(r.at))+'. Yours to change until puck drop</div></div></div>';}).join('');
}
function lvDone(){
  var T=(CFG.ap&&CFG.ap.today)||[];if(!T.length)return '';
  var h='<div class="sec lv-done"><div class="sec-h"><span>Done for you</span><span class="sec-r">Your lineup</span></div><div class="grp">';
  T.slice().reverse().forEach(function(r){
    h+='<div class="row"><span class="ric ok">'+SF.check+'</span><div class="row-m"><div class="row-t">'+esc(r.what)+'</div><div class="row-s">Set in '+pfN()+' at '+esc(lvApTime(r.at))+'</div></div></div>';});
  return h+'</div><div class="sec-f">You can still change it in '+pfN()+' until puck drop.</div></div>';
}
/* Scout: your points night by night against your opponent's (played nights solid, the rest projected and faded) */
function lvNights(){
  var S=D.sb,mi=muMine();if(!S||!S.games||mi<0||S.cat)return '';
  var g=muG(S.games[mi],S),A=muTeam(g.a),B=muTeam(g.b),ph=pairHues(A,B),t=rdT(S),V=[],mx=1,et=S.dates.indexOf(etToday());
  S.dates.forEach(function(d,i){
    var fut=i>t||(i===t&&g.ad[i]==null&&g.bd[i]==null),a,b;
    if(fut){a=muFutSum(A,S,i).pj;b=muFutSum(B,S,i).pj;}else{a=g.ad[i]||0;b=g.bd[i]||0;}
    V.push([a,b,fut]);mx=Math.max(mx,a,b);});
  var h='<div class="sec lv-pn"><div class="sec-h"><span>Points by night</span><span class="sec-r">'+g.al+' vs '+g.bl+' games left</span></div><div class="grp"><div class="lv-pc">';
  V.forEach(function(v,i){
    h+='<div class="lv-d'+(v[2]?' fut':'')+(i===(et>=0?et:t)&&!S.done?' t':'')+'"><div class="lv-b"><i style="height:'+(v[0]/mx*100).toFixed(1)+'%;--h:'+ph[0]+'"></i><i style="height:'+(v[1]/mx*100).toFixed(1)+'%;--h:'+ph[1]+'"></i></div>'
      +'<span>'+esc(String(S.labels[i]||'').split(' ')[0].slice(0,3))+'</span></div>';});
  h+='</div><div class="lv-lg"><span><i style="--h:'+ph[0]+'"></i>'+esc(A.name)+'</span><span><i style="--h:'+ph[1]+'"></i>'+esc(B.name)+'</span><span class="lv-f">Faded = projected</span></div></div></div>';
  return h;
}
/* Scout: tonight's facts. Who plays, who doesn't, goalie starts and injuries, with no Start / Bench calls */
function lvTonight(fi,si,S,isToday){
  var C=D.clock,h='<div class="sec"><div class="sec-h"><span>'+(isToday?'Tonight':esc(dayShort(C.labels[fi])))+'</span></div><div class="grp">';
  if(si>=0&&S){
    var L=rdLineup(),tot=L.F+L.D+L.UTIL+L.G,act=(D.mine||[]).filter(rdAct(si,S)),on=act.filter(function(p){return rdPlays(p,si,S);});
    h+='<button type="button" class="row" data-go="roster/team"><span class="ric gy">'+SF.roster+'</span><div class="row-m"><div class="row-t">'+on.length+' of '+tot+' spots have a game</div><div class="row-s">Your '+pfN()+' lineup as it stands</div></div><span class="rchev">'+SF.chev+'</span></button>';
    /* a starter with no game only matters when a bench skater with a game could take his spot (user, 2026-12-19: "Does
       this even matter if they aren't taking up someone else's spot??"). The same swaps Coach's To do lists (rdFixes),
       told as facts: who sits idle, and who on the bench plays. */
    var fx=rdFixes(si,S).filter(function(x){return x.a&&x.why==='no game';});
    if(fx.length){
      var nm=function(p){return '<a class="pl" data-noav="1" data-id="'+p.id+'">'+esc(lastName(p.n))+'</a>';},
          off=fx.map(function(x){return x.a;}),by=fx.map(function(x){return x.b;}),wn=isToday?'tonight':'that day',
          bs=by.length===1?nm(by[0])+', on your bench, plays '+wn
            :(by.length===2?nm(by[0])+' and '+nm(by[1])+',':nm(by[0])+', '+nm(by[1])+' and '+(by.length-2)+' more')+' on your bench'+(by.length===2?',':'')+' play '+wn;
      h+='<div class="row"><span class="ric wn">'+SF.clock+'</span><div class="row-m"><div class="row-t">No game: '+off.slice(0,3).map(nm).join(', ')+(off.length>3?' and '+(off.length-3)+' more':'')+'</div><div class="row-s">'+bs+'</div></div></div>';
    }
  }
  (D.alerts||[]).filter(function(a){return /injur|\bout\b|day-to-day/i.test(a.t);}).forEach(function(a){
    h+='<div class="row"><span class="ric '+(a.k==='bad'?'bd':'wn')+'">'+SF.warn+'</span><div class="row-m"><div class="row-s" style="color:var(--label)">'+esc(a.t)+'</div></div></div>';});
  var gl=[];(D.goalies||[]).forEach(function(g){(g.rows||[]).forEach(function(r){if(r.day===C.labels[fi])gl.push({g:g.p,r:r});});});
  gl.sort(function(a,b){return (b.r.sp||0)-(a.r.sp||0);});
  gl.forEach(function(x){var r=x.r,sp=Math.round((r.sp||0)*100);
    var bd=r.started?['optional','Game started']:(r.sure?(sp>0?['start','Confirmed']:['risky','Not starting']):['optional',sp+'% to start']);
    h+='<div class="row" data-pr="'+x.g.id+'">'+glAv(x.g)+'<div class="row-m"><div class="row-t"><a class="pl" data-noav="1" data-id="'+x.g.id+'">'+esc(x.g.n)+'</a></div><div class="row-s">'+(r.home?'vs ':'@ ')+esc(r.opp)+(r.p!=null?' &middot; '+Math.round(r.p*100)+'% to win':'')+'</div></div><span class="badge b-'+bd[0]+'">'+esc(bd[1])+'</span></div>';});
  if(isToday&&!gl.length)h+='<div class="row"><span class="ric gy">'+SF.clock+'</span><div class="row-m"><div class="row-t">Your goalies are off tonight</div><div class="row-s">Your skaters carry the night</div></div></div>';
  return h+'</div><div class="sec-f">Facts only. Every call is yours &middot; updated '+esc(String(D.updated||'').replace(/^.*?,\s*/,''))+'</div></div>';
}
/* Scout: free agents scoring more lately than over the season, with the numbers (last 15 days vs season, role, games) */
function lvHot(){
  var L=faPitch().filter(function(p){return p.grp!=='G'&&!isInj(p)&&p.rec!=null&&(p.rgp||0)>=3&&p.ppg!=null&&p.rec>p.ppg;})
    .sort(function(a,b){return b.rec-a.rec;}).slice(0,3);
  if(!L.length)return '';
  var h='<div class="sec"><div class="sec-h"><span>Free agents heating up</span><span class="sec-r">Pts a game</span></div><div class="grp">';
  L.forEach(function(p){
    var sub=[esc(p.pos)+' &middot; '+esc(p.tm)];if(p.rl)sub.push(esc(p.rl));if(p.g7!=null)sub.push(p.g7+' games next 7 days');
    if(p.own!=null)sub.push(f(p.own,0)+'% owned'+(p.own_chg>=1?' <span class="lv-up">&#9650;'+f(p.own_chg,0)+'</span>':''));
    h+='<div class="row" data-pr="'+p.id+'">'+glAv(p)+'<div class="row-m"><div class="row-t"><a class="pl" data-noav="1" data-id="'+p.id+'">'+esc(p.n)+'</a></div><div class="row-s">'+sub.join(' &middot; ')+'</div></div>'
      +'<div class="lv-n"><b>'+f(p.rec,1)+'</b><span>'+f(p.ppg,1)+' season</span></div></div>';});
  return h+'</div><div class="sec-f">Last 15 days, your league&rsquo;s scoring</div></div>';
}
function uiToday(){
  var C=D.clock,P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null,M=D.matchup,h='';
  if(!C)return;
  var fi=LK.first(),n=C.labels.length,isToday=fi<n&&C.dates[fi]===etToday();
  var age=C.built?(Date.now()-C.built)/3600000:0,H=D.health||{},LV=lvNow(),AU=lvAuto();
  document.body.classList.toggle('lv-scout',LV==='scout');   /* RYFT SCOUT in the nav bar + Scout's glow */
  pzHead();pzSync();
  /* scoreboard */
  if(M&&(M.cats||M.solo)){h+=cBoard(M);}
  else if(M){
    var N=muNowMine()||{me:M.me_now,opp:M.opp_now,pm:M.proj_me,po:M.proj_opp,pw:M.p_win};
    var pw=Math.round(N.pw*100),me=D.me,op=M.opp_name||'Opponent',ph=pairHues(todayTeam(true),todayTeam(false,M)),h1=ph[0],h2=ph[1];
    var mp=D.gameplan&&D.gameplan.mp,lead=N.me>=N.opp,mi=muMine();
    /* tap the scoreboard for the full head-to-head sheet (same one as League > Matchups) */
    h+='<section class="sb'+(mi>=0?' tap':'')+'" style="--h1:'+h1+';--h2:'+h2+'"'
      +(mi>=0?' data-mu="'+mi+'" role="button" tabindex="0" aria-label="Open your matchup: '+esc(me)+' '+f(N.me,1)+', '+esc(op)+' '+f(N.opp,1)+'"':'')+'>'
      +'<div class="sb-top">'+(N.over?'':'<span class="sb-live"></span>')+(mp?'Week '+mp+' &middot; ':'')+(pzRivalWeek(M)?'Rivalry week &middot; ':'')+(N.over?'No games left':M.days_left+' day'+(M.days_left===1?'':'s')+' left')+'</div>'
      +'<div class="sb-row">'
      +'<div class="sb-tm"><div class="mono" style="--h:'+h1+'">'+esc(initials(me))+muImg(todayTeam(true))+'</div><div class="sb-n">'+esc(me)+'</div><div class="sb-r">'+esc(D.rec)+'</div></div>'
      +'<div class="sb-sc"><span class="num'+(lead?'':' dim')+'" data-cu="'+N.me+'" data-dec="1">'+f(N.me,1)+'</span><span class="sb-d"></span><span class="num'+(lead?' dim':'')+'" data-cu="'+N.opp+'" data-dec="1">'+f(N.opp,1)+'</span></div>'
      +'<div class="sb-tm"><div class="mono" style="--h:'+h2+'">'+esc(initials(op))+muImg(todayTeam(false,M))+'</div><div class="sb-n">'+esc(op)+'</div><div class="sb-r">'+esc(M.opp_rec||'')+'</div></div>'
      +'</div>'
      +'<div class="wp"><div class="wp-h"><span>'+sbWpHead(N)+'</span></div>'
      +'<div class="wp-bar" data-pw="'+pw+'" style="'+wpVars(pw)+'"><i class="a"></i><i class="b"></i></div>'
      +'<div class="wp-l"><span><b data-cu="'+pw+'" data-suf="%">'+pw+'%</b></span><span><b>'+(100-pw)+'%</b></span></div></div>'
      +'<div class="sb-ft"><span>'+(N.over?'Final':'Projected')+'</span><b>'+sbFt(N,N.pm)+'</b><span>&ndash;</span><b>'+sbFt(N,N.po)+'</b>'+(mi>=0?'<span class="sb-go" aria-hidden="true">'+SF.chev+'</span>':'')+'</div>'
      +'</section>';
  }
  var nxAt=h.length;/* the "Start here" row sits right under the matchup, never above it (2026-12-13) */
  h+='<div id="livebox">'+lvHtml()+'</div>';
  /* problems only: the data line is silent when everything is fine */
  var warn=age>12?'This hasn\u2019t updated in '+Math.round(age)+' hours. Tap refresh, or check '+pfN()+' before making moves.'
    :((H.level&&H.level!=='ok'&&H.items&&H.items.length)?H.items[0]+(H.level==='bad'?' Double-check a move before you make it until it is back.':''):'');
  if(fi>=n){
    h+=rnHtml(tdLocked(P));
    h=h.slice(0,nxAt)+(LV==='scout'?'':bfHtml())+h.slice(nxAt);
    h+=pzRivalHtml();uiPut('Today',h,{v:'today',s:'main',c:0});glCount(document.getElementById('s-today-main'));appBadge(0);return;
  }
  var lk=C.lock[fi],S=D.sb,si=S&&S.dates?S.dates.indexOf(C.dates[fi]):-1,dk=C.dates[fi];
  /* a move whose add is already on your roster is made, whatever the plan says (user 2026-12-09, Wennberg) */
  var onR={};(D.mine||[]).forEach(function(p){onR[p.id]=1;});
  var all=P?P.moves.filter(function(m){return m.t===fi&&!onR[m.add.id];}):[];
  var cl=P?P.moves.filter(function(m){return m.waiver&&m.t-1===fi;}):[];
  /* lineup changes for the same day (same list as Roster > Lineup); a move today that drops a player wins over starting him */
  var dropT={};all.forEach(function(m){dropT[m.drop.id]=1;});
  var fx=si>=0?tdFixes(si,S).filter(function(x){return !dropT[x.b.id];}):[];
  UI.exp=UI.exp||{};
  if(LV==='scout'){
    if(warn)h+='<div class="sec"><div class="grp"><div class="row"><span class="ric wn">'+SF.warn+'</span><div class="row-m"><div class="row-t">Check the data</div><div class="row-s">'+esc(warn)+'</div></div></div></div></div>';
    h+=lvNights()+lvTonight(fi,si,S,isToday)+lvHot()+pzRivalHtml();
    uiPut('Today',h,{v:'today',s:'main',c:0});glCount(document.getElementById('s-today-main'));appBadge(0);return;
  }
  /* Autopilot: the lineup changes are Autopilot's job, so To do keeps only what needs your OK */
  var apFx=AU?fx:[];if(AU)fx=[];
  /* To do (2026-11-27): everything to do before the first puck drop, one checklist: waiver claims, moves, lineup changes */
  h+='<div class="sec" id="tdSec"'+(isToday?' data-today="1"':'')+'><div class="sec-h"><span>To do</span>'+(lk?'<span class="sec-r">'+SF.clock+(isToday?'':esc(tdDayWord(fi))+', ')+(isToday?'Before ':'before ')+etTime(lk)+'</span>':'')+'</div><div class="grp">';
  if(AU)h+=lvDoneRows();
  if(warn)h+='<div class="row"><span class="ric wn">'+SF.warn+'</span><div class="row-m"><div class="row-t">Check the data</div><div class="row-s">'+esc(warn)+'</div></div></div>';
  h+=gpPendingRows(P);
  if(all.length||cl.length||fx.length){
    EW.cur=[];
    try{h+=cl.map(function(m){return gpClaimRow(m,dk);}).join('')+all.map(function(m){return glMoveRow(m,dk);}).join('')
      +fx.map(function(x){return tdRow(x,si,S,true);}).join('');}finally{var ewk=EW.cur;EW.cur=null;}
    h+=ewAllBtn(ewk);
  }else{
    var nx=P?P.moves.filter(function(m){return m.t>fi;})[0]:null;
    var setT=isToday&&TD.any(dk);
    var SIT=nx?null:mvSit(P);   /* the list emptied because you did it (in ESPN or checked off): say so, the same card as tdAllDone */
    h+='<button type="button" class="row'+(setT?' td-set':'')+'" data-go="moves/plan">'+(setT?'<span class="td-bd">'+KT_IC.ok+'</span>':'<span class="ric ok">'+SF.check+'</span>')+'<div class="row-m"><div class="row-t">'+(setT?'You\u2019re set for today':nx?'Clear until '+esc(tdDayWord(nx.t)||dayShort(nx.day)).replace(/^Tomorrow$/,'tomorrow'):(SIT&&SIT.tt)||'Your lineup is the best play')+'</div><div class="row-s">'
      +(nx?'Then add '+esc(nx.add.n)+' for '+esc(nx.drop.n):esc((SIT||{}).o||'I\u2019ll flag a pickup the moment one beats it'))+'</div></div><span class="rchev">'+SF.chev+'</span></button>';
    /* no games left this week: its leftover moves can set up next week today (weekplan.next_week, "now" moves) */
    var PVn=D.matchup&&D.matchup.over&&D.weekplan&&D.weekplan.preview,nw=PVn?PVn.moves.filter(function(m){return m.now;}):[];
    if(nw.length&&!nx)h+='<button type="button" class="row" data-go="moves/plan"><span class="ric">'+SF.swap+'</span><div class="row-m"><div class="row-t">Use this week\u2019s leftover moves for next week</div><div class="row-s">'
      +nw.map(function(m){return 'Add '+esc(m.add.n)+' for '+esc(m.drop.n);}).join(' &middot; ')+'</div></div><span class="rchev">'+SF.chev+'</span></button>';
  }
  if(apFx.length)h+='<div class="row"><span class="ric gy">'+SF.clock+'</span><div class="row-m"><div class="row-t">I’ll make '+apFx.length+' lineup change'+(apFx.length===1?'':'s')+'</div><div class="row-s">'
    +esc(apFx.map(function(x){return 'Start '+lastName(x.b.n);}).join(', '))+(lk?' &middot; set before '+etTime(lk):'')+'</div></div></div>';
  h+=gpDroppedRows((D.weekplan||{}).changes,fi,true);
  if(!AU)h+=ewWeekBtn({si:si});
  h+='</div>';
  var ft='';
  if(P&&P.moves_left!=null&&!P.unlimited){
    var lim=P.limit||0,ml=P.moves_left,dots='';
    if(lim>0&&lim<=14)for(var i=0;i<lim;i++)dots+='<i class="'+(i<lim-ml?'u':'')+'"></i>';
    ft=(dots?'<span class="mdots">'+dots+'</span>':'')+'<span>'+mvLeftTxt(ml,lim)+'</span>';
  }
  if(ft)h+='<div class="sec-f">'+ft+'</div>';
  h+='</div>';
  /* Lineup: a glance (how many spots play, after the changes above), goalies, problems the To do list doesn't cover */
  var gl=[];(D.goalies||[]).forEach(function(g){(g.rows||[]).forEach(function(r){if(r.day===C.labels[fi])gl.push({g:g.p,r:r});});});
  var gc=gDay(fi);gl.forEach(function(x){x.r=gCallRow(gc,x.g,x.r);x.st=x.r.st;});
  gl.sort(function(a,b){return (b.st||0)-(a.st||0)||(b.r.ev||0)-(a.r.ev||0);});
  var fxN=fx.map(function(x){return x.a?x.a.n:'';}).concat(fx.map(function(x){return x.b.n;}));
  var al=(D.alerts||[]).filter(function(a){return (a.k==='bad'||/injur|not starting/i.test(a.t))&&!fxN.some(function(n){return n&&a.t.indexOf(n)>=0;});});
  h+='<div class="sec"><div class="sec-h"><span>Lineup</span></div><div class="grp">';
  if(si>=0&&S){
    var L=rdLineup(),tot=L.F+L.D+L.UTIL+L.G,on=(D.mine||[]).filter(rdAct(si,S)).filter(function(p){return rdPlays(p,si,S);}).length;
    var after=Math.min(tot,on+fx.filter(function(x){return x.why!=='lower';}).length),full=after>=tot;
    h+='<button type="button" class="row" data-go="roster/team"><span class="ric '+(fx.length?'gy':(full?'ok':'gy'))+'">'+(fx.length?SF.roster:(full?SF.check:SF.roster))+'</span><div class="row-m"><div class="row-t">'
      +(fx.length?'After the changes above':tdLineT(after,tot,isToday?'tonight':tdDayWord(fi)==='Tomorrow'?'tomorrow':'on '+dayShort(C.labels[fi])))+'</div><div class="row-s">'+tdLineS(after,tot,isToday,fx.length,C.labels[fi])+'</div></div><span class="rchev">'+SF.chev+'</span></button>';
  }
  al.forEach(function(a){h+='<div class="row"><span class="ric '+(a.k==='bad'?'bd':'wn')+'">'+SF.warn+'</span><div class="row-m"><div class="row-s" style="color:var(--label)">'+esc(a.t)+'</div>'+(isToday?ewBack(a):'')+'</div></div>';});
  gl.forEach(function(x){
    /* only a real "Start" is green: "Not starting" is a warning (orange), "Game started" is neutral gray (2026-12-10) */
    var vd=x.r.verdict||'',b=/bench/i.test(vd)?'bench':(/not start/i.test(vd)||/risk/i.test(vd)?'risky':(/^start/i.test(vd)?'start':'optional')),v=x.r.verdict.replace(/\s*\(.*\)/,'').toLowerCase();
    /* a goalie today's move drops is never "Start": the plan already counts him as gone (2026-11-27, Adin Hill) */
    var dr=dropT[x.g.id];if(dr){b='bench';v='drop';}
    h+='<div class="row" data-pr="'+x.g.id+'">'+glAv(x.g)+'<div class="row-m"><div class="row-t"><a class="pl" data-noav="1" data-id="'+x.g.id+'">'+esc(x.g.n)+'</a></div><div class="row-s">'+(x.r.home?'vs ':'@ ')+esc(x.r.opp)+(dr?' &middot; today\u2019s move drops him':(x.r.conf?' &middot; '+esc(x.r.conf):''))+'</div></div><span class="badge b-'+b+'">'+esc(v.charAt(0).toUpperCase()+v.slice(1))+'</span></div>';
  });
  if(isToday&&!gl.length)h+='<div class="row"><span class="ric gy">'+SF.clock+'</span><div class="row-m"><div class="row-t">Your goalies are off tonight</div><div class="row-s">Your skaters carry the night</div></div></div>';
  h+='</div><div class="sec-f">Lineup changes are made in '+pfN()+' &middot; updated '+esc(String(D.updated||'').replace(/^.*?,\s*/,''))+'</div></div>';
  h=h.slice(0,nxAt)+tdNext(cl.map(function(m){return 'Claim '+lastName(m.add.n);}).concat(all.map(function(m){return 'Add '+lastName(m.add.n);}),
    fx.map(function(x){return 'Start '+lastName(x.b.n);})),isToday,lk,tdDayWord(fi))+bfHtml()+h.slice(nxAt);
  h+=pzRivalHtml();
  uiPut('Today',h,{v:'today',s:'main',c:0});
  try{tdAllDone(false);}catch(e){}
  glCount(document.getElementById('s-today-main'));
  tdBadge();
}

/* Today once every lineup of the week is locked: the week won or lost, or what's riding on the games still to play.
   Never "You're set for this week" whatever the score (2026-12-18). The scoreboard right above shows the chance, so the
   note doesn't repeat it. */
/* Today's Lineup row says what the night looks like, not just a count (2026-12-18) */
function tdLineT(after,tot,w){
  return after>=tot?'Every spot plays '+w:after===0?'Nobody plays '+w:after+' of '+tot+' spots play '+w;}
function tdLineS(after,tot,isToday,nfx,lb){
  var w=isToday?'today':esc(dayShort(lb));
  if(nfx)return after+' of '+tot+' spots have a game '+w;
  if(after>=tot)return 'Nothing to change before puck drop';
  if(after===0)return 'A night off for your whole lineup';
  var R=ryNow();
  if(R.lv==='scout')return 'Nobody on your bench plays';
  if(R.ml===0)return 'Nobody on your bench plays, and your moves are in';
  return 'Nobody on your bench plays, and no pickup is worth a move for one night';
}
function tdLocked(P){
  var R=ryNow(),S=R.over?mvSit(P):null,nx=' I\u2019ll have next week\u2019s plan ready after the next update.';
  if(S)return {k:S.k,t:S.t,s:S.s,c:[]};
  var pw=R.pw;
  if(R.lv==='scout'||pw==null)return {k:'hold',t:'Nothing left to set',s:'It\u2019s all on the games still to play.'+nx,c:[]};
  if(pw>=0.85)return {k:'ahead',t:'This one\u2019s in hand',s:'Nothing left to set, and your lead should hold. Enjoy the games.'+nx,c:[]};
  if(pw<=0.15)return {k:'behind',t:'It needs a big finish',s:'Nothing left to set. It takes a big night from your guys and a quiet one from theirs.'+nx,c:[]};
  if(pw>=0.4&&pw<=0.6)return {k:'hold',t:'It comes down to the last games',s:'Nothing left to set and it\u2019s close, so every goal counts from here.'+nx,c:[]};
  return pw>0.5?{k:'hold',t:'Your lineup has done its part',s:'You\u2019re in front with nothing left to set. The last games decide it.'+nx,c:[]}
    :{k:'hold',t:'Still in reach',s:'You\u2019re chasing, but it\u2019s not out of reach. The last games decide it.'+nx,c:[]};
}

/* ---------- Move cards and the "Keep him" list ---------- */
/* No Strong / Lean / Optional labels in the app (2026-11-24): every move on the plan is one to make. */
var KP=(function(){
  var K='fh_keep';
  function mp(){return D.gameplan?D.gameplan.mp:null;}
  function local(){try{var o=JSON.parse(localStorage.getItem(K)||'null');return (o&&o.mp===mp())?o:null;}catch(e){return null;}}
  function list(){
    var o=local(),built=(D.clock&&D.clock.built)||0;
    if(o&&o.at>built)return o.ids.slice();
    return ((D.gameplan&&D.gameplan.kept)||[]).slice();
  }
  function has(id){return list().indexOf(+id)>=0;}
  function pending(){var o=local(),built=(D.clock&&D.clock.built)||0;return !!(o&&o.at>built);}
  function set(ids){try{localStorage.setItem(K,JSON.stringify({mp:mp(),ids:ids,at:Date.now()}));}catch(e){}}
  function toggle(id){
    id=+id;var l=list(),i=l.indexOf(id);
    if(i>=0)l.splice(i,1);else l.push(id);
    set(l);
    var sync=(typeof window.FHRefresh==='function')?window.FHRefresh({reason:'manual-button-keep',keep:l.length?l.join(','):'none'},true):false;
    return {kept:i<0,synced:sync};
  }
  return {list:list,has:has,toggle:toggle,pending:pending};
})();
function kpApply(pl){
  if(!pl||!pl.moves||pl._kp)return pl;
  var kept={};KP.list().forEach(function(id){kept[id]=1;});
  var c={};for(var k in pl)c[k]=pl[k];c._kp=1;c.keptOut=[];
  if(!Object.keys(kept).length)return c;
  var used={};pl.moves.forEach(function(m){if(!kept[m.drop.id])used[m.drop.id]=1;});
  var delta=0;c.moves=[];
  pl.moves.forEach(function(m){
    if(!kept[m.drop.id]){c.moves.push(m);return;}
    c.keptOut.push(m);delta-=(m.marg!=null?m.marg:m.net);
    var alt=(m.alts||[]).filter(function(a){return !kept[a.drop.id]&&!used[a.drop.id];})[0];
    if(alt){used[alt.drop.id]=1;delta+=alt.net;c.moves.push(Object.assign({},alt,{swapped:m.drop.n,why_add:m.why_add}));}
  });
  c.gain=Math.max(0,(pl.gain||0)+delta);
  if(pl.matchup){var mm={};for(var q in pl.matchup)mm[q]=pl.matchup[q];mm.p_win_after=null;c.matchup=mm;}
  return c;
}
function keepBtn(p){
  var on=KP.has(p.id);
  return '<button type="button" class="kp'+(on?' on':'')+'" data-keep="'+p.id+'">'+'<span>'+(on?'Kept: undo':'Keep '+esc(shortName(p.n)))+'</span></button>';
}
/* ---------- Long term: what a stream costs after this week (same rules as longterm.py) ---------- */
var LT={SMALL:0.5,REAL:2.0,FIX:0.35,REPL:{F:1.45,D:1.5,G:1.0},
  lbl:{none:['No long-term cost','start'],small:['Small long-term cost','risky'],real:['Real long-term cost','bench']}};
function ltPg(p){var o=p.out||0;return p.grp==='G'?o*(p.sp||0.5):o;}
function ltGone(p){if(p.own==null)return 0.5;var g=(p.own-20)/60;if((p.own_chg||0)>=2)g+=0.1;return Math.max(0.05,Math.min(0.95,g));}
/* Line role in plain words: 'F2 - PP1' -> 'Line 2 · PP1', 'D1' -> 'Pair 1', 'G1' -> 'Starter' */
function rlTxt(rl){if(!rl)return '';var N={'Off lines':'Not on current lines','Not listed':'Role unknown','no role':'No set role',G1:'Starter',G2:'Backup'};if(N[rl])return N[rl];
  return String(rl).split('-').map(function(s){s=s.trim();var m=/^([FD])(\d)$/.exec(s);return m?(m[1]==='F'?'Line ':'Pair ')+m[2]:s;}).filter(Boolean).join(' · ');}
function ltRole(p){if(!p.rl||p.grp==='G')return null;var N={F1:'top line',F2:'second line',F3:'third line',F4:'fourth line',D1:'top pair',D2:'second pair',D3:'third pair',PP1:'first power play',PP2:'second power play'};
  var w=p.rl.split('-').map(function(s){return s.trim();}).filter(Boolean).map(function(s){return N[s]||s;});return w.length?w.join(' and '):null;}
function ltAssess(y,x){
  var G=D.gameplan||{},fut=G.fut;if(!fut||!y||!x)return null;
  var wk=Math.round((G.fut_days||21)/7),sp='the next '+wk+' weeks'+(G.fut_po?' and your playoffs':''),SP=sp.charAt(0).toUpperCase()+sp.slice(1),d=y.n.split(' ').pop(),a=x.n.split(' ').pop(),L=[];
  if(y.inj==='OUT'||y.inj==='INJURY_RESERVE'||y.inj==='SUSPENSION')return {v:'none',pts:0,lines:[d+' is '+injLabel(y.inj).toLowerCase()+', so he isn\'t scoring for you now.']};
  var py=ltPg(y),px=ltPg(x),gy=fut[y.tm]||0,gx=fut[x.tm]||0,fl=(LT.REPL[y.grp]||1.45)*(y.grp==='G'?0.5:1);
  var po=fut._po||{},pY=po[y.tm]||0,pX=po[x.tm]||0,vx=Math.max(px,fl),c=Math.max(0,(py-vx)*(gy-pY>0?((gy-pY)+(gx-pX))/2:0)+py*pY-vx*pX)*(LT.FIX+(1-LT.FIX)*ltGone(y));
  if(Math.abs(py-px)<0.05)L.push('Per game from here on, they\'re about even ('+d+' '+f(py,2)+', '+a+' '+f(px,2)+'), with hot and cold streaks taken out.');
  else if(py>px)L.push(d+' is the better player per game from here on ('+f(py,2)+' vs '+f(px,2)+'), with hot and cold streaks taken out.');
  else L.push(a+' is the better player per game from here on ('+f(px,2)+' vs '+f(py,2)+'), with hot and cold streaks taken out.');
  [[x,a],[y,d]].forEach(function(q){var g=q[0].gx;if(g==null||(q[0].gp||0)<8)return;
    if(g>=2.5)L.push(q[1]+' has scored about '+Math.round(g)+' more goals than his chances usually give, so expect fewer going forward.');
    else if(g<=-2.5)L.push(q[1]+' has scored about '+Math.round(-g)+' fewer goals than his chances usually give, so he\'s due to bounce back.');});
  [[y,d],[x,a]].forEach(function(q){var r=ltRole(q[0]),tr=q[0].tr;if(!r)return;
    L.push(q[1]+': '+r+(tr!=null&&Math.abs(tr)>=1?', ice time '+(tr>0?'up':'down')+' '+f(Math.abs(tr),1)+' min lately':'')+'.');});
  L.push(y.tm===x.tm?SP+': both play '+gy+' games ('+y.tm+').':SP+': '+y.tm+' plays '+gy+' games, '+x.tm+' plays '+gx+'.');
  if(y.own!=null){var g2=ltGone(y),o=Math.round(y.own);
    L.push(g2>=0.6?d+' is rostered in '+o+'% of ESPN leagues, so someone will likely claim him. Don\'t count on getting him back.':
      (g2>=0.3?d+' is rostered in '+o+'% of ESPN leagues, so he may get claimed before you want him back.':
        d+' is rostered in only '+o+'% of ESPN leagues, so he\'ll likely still be there if you want him back (it costs a move).'));}
  var v=c<LT.SMALL?'none':(c<LT.REAL?'small':'real');
  L.push(v==='none'?'Bottom line: no real long-term downside.':(v==='small'?'Bottom line: a small long-term cost, about '+f(c,1)+' pts over '+sp+'.':
    'Bottom line: a real long-term cost, about '+f(c,1)+' pts over '+sp+'. Only worth it if this week matters a lot.'));
  return {v:v,pts:c,lines:L};
}
function ltPill(lt){var l=LT.lbl[lt.v]||LT.lbl.none;return '<span class="pill '+l[1]+'">'+l[0]+(lt.v!=='none'&&lt.pts!=null?' &middot; '+f(lt.pts,1)+' pts':'')+'</span>';}
function ltHtml(lt,open){
  if(!lt)return '';
  return '<details class="pc-det lt-det"'+(open?' open':'')+'><summary>Long term '+ltPill(lt)+'</summary><ul class="why">'
    +lt.lines.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></details>';
}
function mvCard(m,o){
  o=o||{};
  var h='<div class="mv"><div class="mv-top"><b>'+esc(dayShort(m.day))+'</b> <span class="good">'+gT(m.gain)+'</span></div>'
    +'<div class="mv-sw"><span class="mv-k">Add</span> <a class="pl" data-id="'+m.add.id+'">'+esc(m.add.n)+'</a> <span class="muted">'+esc(m.add.pos)+' '+esc(m.add.tm)+'</span></div>'
    +'<div class="mv-sw"><span class="mv-k">Drop</span> <a class="pl" data-id="'+m.drop.id+'">'+esc(m.drop.n)+'</a> <span class="muted">'+esc(m.drop.pos)+' '+esc(m.drop.tm)+'</span></div>';
  if(m.waiver)h+='<div class="warn" style="font-size:13px">He is on waivers: put the claim in the day before.</div>';
  if(m.swapped)h+='<div class="muted" style="font-size:13px">Instead of dropping '+esc(m.swapped)+', who you chose to keep.</div>';
  if(m.why1)h+='<div class="mv-why">'+esc(m.why1)+'</div>';
  h+=ccLine(m);
  if(m.lt&&!m.ir)h+=ltHtml(m.lt);
  if(!o.noact){
    h+='<div class="mv-act">'+(m.ir?'':keepBtn(m.drop))+cmpBtn(m.add,m.drop);
    if((m.why_add&&m.why_add.length)||(m.why_drop&&m.why_drop.length))h+='<details class="pc-det"><summary>Full reasons</summary>'+reasonsHtml(m)+'</details>';
    h+='</div>';
  }
  return h+'</div>';
}
function keptHtml(){
  var l=KP.list();if(!l.length)return '';
  var names=l.map(function(id){var p=ALL[id];return p?'<a class="pl" data-id="'+id+'" data-noav="1">'+esc(p.n)+'</a> <button type="button" class="kp on" data-keep="'+id+'">undo</button>':'';}).filter(Boolean);
  if(!names.length)return '';
  return '<div class="why" style="margin:6px 0">Kept this week (never suggested as drops): '+names.join(' &middot; ')
    +(KP.pending()?' <span class="muted">(saved on this phone; the alerts catch up after the next update)</span>':'')+'</div>';
}
function kpClick(id){
  var r=KP.toggle(id),p=ALL[id],n=p?shortName(p.n):'He';
  try{gameplanRender();}catch(e){}
  try{uiLayout();}catch(e){}
  kpToast(r.kept?n+' is kept this week':n+' can be dropped again',r.kept?{ic:'pin',sub:r.synced?'Updating your plan now':'Saved on this phone'}:{ic:'info',sub:'He can be suggested as a drop'});
}
/* Empty and waiting states (2026-12-16): a small hero like the setup pages (tinted symbol tile, short bold title, one
   muted line), never a paragraph in a card. tone: '' (signature gradient), 'wn' (orange), 'gy' (quiet gray). */
function emHero(ic,title,line,tone,extra){
  return '<div class="emh"><span class="emh-t'+(tone?' '+tone:'')+'">'+(SF[ic]||ic)+'</span><b>'+title+'</b>'+(line?'<span>'+line+'</span>':'')+(extra||'')+'</div>';
}
/* One pop-up for every confirmation (2026-12-16, Jack picked "Build all 7"): an island pill at the top with a small icon
   tile, a short bold line and an optional muted line, the same look as the refresh pill. o.ic: ok (green check), pin,
   warn, spark, info; o.sub: the second line. A plain string still works. */
var KT_IC={ok:'<svg viewBox="0 0 28 28"><path class="s" d="M8 14.6l4 3.9 8-8.6"/></svg>',
  pin:'<svg viewBox="0 0 28 28"><path class="f" d="M9 5h10l-1.6 6.2L21 15v1.6h-6.2V23L14 24.5 13.2 23v-6.4H7V15l3.6-3.8z"/></svg>',
  warn:'<svg viewBox="0 0 28 28"><path class="s" d="M14 8v7.5M14 19.6v.1"/></svg>',
  spark:'<svg viewBox="0 0 28 28"><path class="f" d="M14 4.5l2.3 6.6 6.7 2.4-6.7 2.4L14 22.5l-2.3-6.6L5 13.5l6.7-2.4z"/></svg>',
  info:'<svg viewBox="0 0 28 28"><path class="s" d="M14 12.5v7M14 8.4v.1"/></svg>'};
function ktHtml(t,o){o=o||{};var ic=o.ic||'ok';
  return '<span class="kt-ic '+ic+'">'+(KT_IC[ic]||KT_IC.ok)+'</span><span class="kt-tx"><b>'+esc(t)+'</b>'+(o.sub?'<span>'+esc(o.sub)+'</span>':'')+'</span>';}
function kpToast(t,o){
  var el=document.getElementById('kptoast');
  if(!el){el=document.createElement('div');el.id='kptoast';el.setAttribute('role','status');document.body.appendChild(el);}
  if(o&&o.ic==='warn')hap('err');
  el.innerHTML=ktHtml(t,o);el.classList.add('on');clearTimeout(kpToast._t);kpToast._t=setTimeout(function(){el.classList.remove('on');},o&&o.sub?4200:3200);
}

/* ---------- Track record: did the advice work? ---------- */
function uiRecord(){
  var R2=D.record;
  var h='';
  /* Scout: the track record scores Ryft's suggestions, which Scout never sees, so it isn't shown (2026-12-19) */
  if(lvNow()==='scout'){$$('.card[data-ut="Track record"]').forEach(function(x){x.parentNode.removeChild(x);});return;}
  if(!R2){
    h=emHero('chart','Your track record starts soon','Every move is scored after its games. First results after the next game day.');
    uiPut('Track record',h,{v:'today',s:'main',c:0});return;
  }
  var M=R2.made,S=R2.skipped,st=R2.strong;
  if(!M.n&&!S.n){
    h+=emHero('chart','Scoring starts with your next move','Made and skipped moves both count, so you can see what following the advice is worth.');
    if(R2.untracked)h+='<div class="muted" style="margin-top:6px">'+R2.untracked+' earlier move'+(R2.untracked===1?' was':'s were')+' suggested before scoring started, so '+(R2.untracked===1?'it isn\'t':'they aren\'t')+' counted.</div>';
  }else{
    /* matchup-sheet style (2026-12-13): two numbers split by a hairline, then one move row per result like the To do list */
    h+='<div class="rec2">'
      +'<div><span>Moves you made</span><b class="'+(M.pts>0?'good':(M.pts<0?'bad':'muted'))+'">'+sgn(M.pts,1)+'</b><span>'+(M.n?M.wins+' of '+M.n+' came out ahead':'none yet')+'</span></div>'
      +'<div><span>Moves you skipped</span><b class="'+(S.pts>0?'warn':'muted')+'">'+sgn(S.pts,1)+'</b><span>'+(S.n?S.n+' suggestion'+(S.n===1?'':'s'):'none yet')+'</span></div></div>';
    var rows=R2.moves.filter(function(r){return r.actual!=null;}).slice(0,8);
    if(rows.length){
      h+='<div class="rec2-h"><span>Moves</span><span>Result</span></div><div class="rec2-l">'+rows.map(function(r){
        return '<div class="rec2-r"><span class="mvr-av">'+glAv(r.add,'add')+glAv(r.drop,'drop')+'</span>'
          +'<div class="rec2-m"><div class="rec2-t"><a class="pl" data-noav="1" data-id="'+r.add.id+'">'+esc(lastName(r.add.n))+'</a> <span>for</span> <a class="pl" data-noav="1" data-id="'+r.drop.id+'">'+esc(lastName(r.drop.n))+'</a></div>'
          +'<div class="rec2-s">'+(r.result==='done'?'<b class="good">Made</b>':'Skipped')+' '+esc(dayShort(r.day||''))+' &middot; expected '+sgn(r.expected||0,1)+'</div></div>'
          +'<b class="rec2-v '+(r.actual>0?'good':(r.actual<0?'bad':'muted'))+'">'+sgn(r.actual,1)+'</b></div>';}).join('')+'</div>';
    }
    h+='<div class="rd-note" style="padding:8px 2px 0">Result: what the player you add scores minus the player you drop, from that day on (for a move you made, only games in your lineup). Results keep counting until the week ends. Hockey is noisy, so judge it over a few weeks.</div>';
  }
  /* Ryft's public track record (user, 2026-12-17, picked "C · Best pick each week"): every week for every team on Ryft */
  h+='<div class="goto"><a class="chip-btn rec2-all" href="'+srvOrigin()+'/record">Ryft\u2019s track record</a></div>';
  uiPut('Track record',h,{v:'today',s:'main',c:0});
}

/* ---------- Playoffs planner (roadmap #7): who to trade for and who to shop before the trade deadline ----------
   D.playoffs comes from playoffs.py: the league's own playoff weeks, each NHL team's games in them, and three short lists
   (trade for / shop / hold) built on the schedule edge: a player's points per game times the games his team plays in the
   playoff weeks above or below an average team. The user's rule (2026-11-27): nothing about the playoffs before
   February. So the card shows only from Feb 1 (P.from) until the league's trade deadline; ?playoffs in the address
   shows it any time (for checking). */
function poShow(P){
  if(!P||!P.weeks||!P.weeks.length)return false;
  if(/[?&]playoffs\b/.test(location.search))return true;
  var t=etToday();if(!t||t<P.from)return false;
  return P.deadline?Date.now()<P.deadline:t<P.until;
}
function poDay(iso,o){var p=String(iso||'').split('-');if(p.length<3)return '';try{return new Intl.DateTimeFormat('en-US',Object.assign({timeZone:'UTC'},o||{month:'short',day:'numeric'})).format(new Date(Date.UTC(+p[0],+p[1]-1,+p[2])));}catch(e){return iso;}}
function poOrd(n){var s=['th','st','nd','rd'],v=n%100;return n+(s[(v-20)%10]||s[v]||s[0]);}
function poTeamName(id){var t=null;(D.teams||[]).forEach(function(x){if(x.id===id)t=x;});return t?t.name:'';}
function poSub(r,kind){
  var n=r.g.length,fin=r.g[n-1],wk='<span class="po-g">'+r.g.join('&middot;')+' by week</span>';
  if(kind==='buy')return esc(poTeamName(r.team))||wk;
  return fin<=2&&n>1?'Only '+fin+' in the final':wk;
}
function poRow(r,P,kind){
  return '<div class="po-r" data-po="'+r.id+'">'+avHtml(r.id,r.tm)
    +'<div class="po-m"><a class="pl" data-noav="1" data-id="'+r.id+'">'+esc(r.n)+'</a>'
    +'<div class="po-s">'+(r.block?'<span class="po-blk">On the block</span> &middot; ':'')+poSub(r,kind)+'</div></div>'
    +'<div class="po-rv"><b class="po-v '+(r.edge>0?'good':'bad')+'">'+sgn(r.edge,1)+'</b><span>'+r.gt+' games</span></div>'
    +(kind==='buy'?'<button type="button" class="chip-btn po-try" data-open=",'+r.id+','+r.team+'">Try</button>':'')+'</div>';
}
function poTiles(P){
  var mine={};(D.mine||[]).forEach(function(p){mine[p.tm]=1;});
  var rows=Object.keys(P.teams).map(function(k){var g=P.teams[k];return {tm:k,g:g,t:g.reduce(function(a,b){return a+b;},0)};});
  rows.sort(function(a,b){return (b.t-a.t)||(b.g[b.g.length-1]-a.g[a.g.length-1])||(a.tm<b.tm?-1:1);});
  return '<div class="po-tiles">'+rows.map(function(r){
    return '<div class="po-tile'+(mine[r.tm]?' me':'')+'"><b>'+esc(r.tm)+'</b><span class="po-tt">'+r.t+'</span><span class="po-g">'+r.g.join('&middot;')+'</span></div>';}).join('')+'</div>';
}
function uiPlayoffs(){
  var P=D.playoffs,T='Playoffs';
  if(!poShow(P)){$$('.card').forEach(function(c){if(c.getAttribute('data-ut')===T)c.remove();});return;}
  var W=P.weeks,last=W[W.length-1],avg=P.avg.reduce(function(a,b){return a+b;},0);
  var h='<div class="po-hd"><div class="po-t">Weeks '+W[0].mp+(W.length>1?'&ndash;'+last.mp:'')+' &middot; '+esc(poDay(W[0].d0))+' &ndash; '+esc(poDay(last.d1))+'</div>';
  var st=[];
  if(P.seed&&P.spots)st.push('You\'re '+poOrd(P.seed)+'. The top '+P.spots+' make it'+(P.byes?(P.byes===1?', and the top seed skips Week '+W[0].mp:', and the top '+P.byes+' seeds skip Week '+W[0].mp):'')+'.');
  if(P.deadline){
    var dd=etToday(),dl=muEtd(P.deadline),days=Math.round((Date.UTC(+dl.slice(0,4),+dl.slice(5,7)-1,+dl.slice(8,10))-Date.UTC(+dd.slice(0,4),+dd.slice(5,7)-1,+dd.slice(8,10)))/864e5);
    st.push('Trade deadline: '+(days===0?'today at '+etTime(P.deadline):poDay(dl,{weekday:'short',month:'short',day:'numeric'})+(days>1?' ('+days+' days)':days===1?' (tomorrow)':''))+'.');
  }
  if(st.length)h+='<div class="po-st">'+esc(st.join(' '))+'</div>';
  h+='</div>';
  h+='<div class="po-sec">Trade for</div>';
  if(P.buy.length)h+='<div class="po-l">'+P.buy.map(function(r){return poRow(r,P,'buy');}).join('')+'</div>';
  else h+='<div class="po-e">Nobody good enough to start for you has a clearly better playoff schedule.</div>';
  h+='<div class="po-sec">Shop before the deadline</div>';
  if(P.sell.length)h+='<div class="po-l">'+P.sell.map(function(r){return poRow(r,P,'sell');}).join('')+'</div>'
    +'<div class="po-e">Their teams play the fewest playoff games. Offer them for a player of the same value with more games.</div>';
  else h+='<div class="po-e">None of your starters has a light playoff schedule.</div>';
  if(P.hold.length){
    var by={};P.hold.forEach(function(r){(by[r.gt]=by[r.gt]||[]).push(rcLast(r.n));});
    var parts=Object.keys(by).sort(function(a,b){return b-a;}).map(function(k){var n=by[k];return (n.length>1?n.slice(0,-1).join(', ')+' and '+n[n.length-1]:n[0])+' ('+k+')';});
    h+='<div class="po-hold"><b>Keep</b> '+esc(parts.join(', '))+'. Their teams play the most playoff games.</div>';
  }
  h+='<details class="tl-how po-all"><summary>Every team&rsquo;s playoff games</summary>'+poTiles(P)
    +'<div class="muted">Games in Weeks '+W.map(function(w){return w.mp;}).join(', ')+'. An average team plays '+f(avg,1)+'. Teams you have players on are in blue. The number next to a player is the points his schedule adds or costs over the playoffs, compared with the same player on an average team.</div></details>';
  uiPut(T,h,{v:'league',s:'trade',c:0});
  var box=document.getElementById('s-league-trade'),c=null;
  if(box){$$('.card',box).forEach(function(x){if(x.getAttribute('data-ut')===T)c=x;});if(c&&box.firstChild!==c)box.insertBefore(c,box.firstChild);}
}
document.addEventListener('click',function(e){
  var t=e.target;if(!t||!t.closest)return;
  var r=t.closest('.po-r[data-po]');
  if(r&&!t.closest('a.pl,button')){var p=ALL[r.getAttribute('data-po')];if(p)modal(p);}
});

/* ---------- Week recap: Sunday night through Monday, with a picture to share in the group chat ----------
   D.recap comes from recap.py: final score, MVP and best pickup (both: points that counted for you, from ESPN's box
   score; never the track record's season-points score). The share picture is drawn on the phone from small copies of the logos and headshot that ride
   in the data (pictures from another site would block saving the canvas). Drawn ahead of the tap, so the share sheet
   opens straight from the tap (iOS only allows a share right after one). */
var RC={blob:null,key:'',busy:null};
function rcTeam(id){var t=null;D.teams.forEach(function(x){if(x.id===id)t=x;});return t||{id:id,name:'Opponent'};}
function rcDates(R){
  if(!R.dates||!R.dates[0])return '';
  var M=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  function p(d){var x=String(d).split('-');return [M[+x[1]-1],+x[2]];}
  var a=p(R.dates[0]),b=p(R.dates[1]||R.dates[0]);
  return a[0]+' '+a[1]+' – '+(b[0]===a[0]?'':b[0]+' ')+b[1];
}
function rcLast(n){var w=String(n||'').trim().split(/\s+/);return w.length>1?w.slice(1).join(' '):n;}
function rcResTxt(R){var m=Math.abs(R.me.pts-R.op.pts);return R.res==='W'?'You won by '+f(m,1):R.res==='L'?'You lost by '+f(m,1):'A tie';}
function rcMoveK(R){return R.mv.won?'The pickup that won it':'Best pickup';}
function uiRecap(){
  var R=D.recap;
  if(!R||!R.me||!R.op){$$('.card').forEach(function(c){if(c.getAttribute('data-ut')==='Week recap')c.remove();});return;}
  var ta=rcTeam(R.me.id),tb=rcTeam(R.op.id),ph=pairHues(ta,tb),won=R.res==='W',lost=R.res==='L';
  var h='<section class="sb rc" style="--h1:'+ph[0]+';--h2:'+ph[1]+'">'
    +'<div class="sb-top">Week '+R.mp+' final'+(rcDates(R)?' &middot; '+esc(rcDates(R)):'')+'</div>'
    +'<div class="sb-row">'
    +'<div class="sb-tm"><div class="mono" style="--h:'+ph[0]+'">'+esc(initials(ta.name))+muImg(ta)+'</div><div class="sb-n">'+esc(ta.name||D.me)+'</div></div>'
    +'<div class="sb-sc"><span class="num'+(lost?' dim':'')+'">'+f(R.me.pts,1)+'</span><span class="sb-d"></span><span class="num'+(won?' dim':'')+'">'+f(R.op.pts,1)+'</span></div>'
    +'<div class="sb-tm"><div class="mono" style="--h:'+ph[1]+'">'+esc(initials(tb.name))+muImg(tb)+'</div><div class="sb-n">'+esc(tb.name)+'</div></div>'
    +'</div><div class="rc-res'+(won?' w':lost?' l':'')+'">'+rcResTxt(R)+'</div></section>';
  if(R.hl)h+='<div class="rc-hl">'+esc(R.hl)+'</div>';
  if(R.story)h+='<p class="rc-st">'+esc(R.story)+'</p>';
  if(R.facts&&R.facts.length)h+='<div class="rc-f">'+R.facts.map(function(x){return '<span>'+esc(x)+'</span>';}).join('')+'</div>';
  h+='<div class="rc-l">';
  if(R.mvp)h+='<div class="rc-i" data-pr="'+R.mvp.id+'">'+avHtml(R.mvp.id,R.mvp.tm)+'<div class="rc-m"><div class="rc-k">MVP</div><a class="pl" data-noav="1" data-id="'+R.mvp.id+'">'+esc(R.mvp.n)+'</a>'+(R.otop?'<div class="muted rc-s">Their best: '+esc(R.otop.n)+' '+f(R.otop.pts,1)+'</div>':'')+'</div><b class="rc-v">'+f(R.mvp.pts,1)+'<span> pts</span></b></div>';
  if(R.mv)h+='<div class="rc-i"><span class="rc-ic" aria-hidden="true">'+SF.moves+'</span><div class="rc-m"><div class="rc-k">'+rcMoveK(R)+'</div><div class="rc-t">Added '+esc(rcLast(R.mv.add.n))+', dropped '+esc(rcLast(R.mv.drop.n))+'</div>'
    +(R.mvn>1?'<div class="muted rc-s">Your '+R.mvn+' pickups scored '+f(R.mvt,1)+' for you</div>':'')+'</div><b class="rc-v">'+f(R.mv.pts,1)+'<span> pts</span></b></div>';
  h+='</div><button type="button" class="rc-share" data-rcshare="1"><span aria-hidden="true">'+RC_SHARE+'</span>Share recap</button>';
  uiPut('Week recap',h,{v:'today',s:'main',c:0});
  rcPrep();
}
var RC_SHARE='<svg viewBox="0 0 24 24"><path d="M12 3v12M7.5 7.5L12 3l4.5 4.5M8 11H6.5A1.5 1.5 0 0 0 5 12.5v7A1.5 1.5 0 0 0 6.5 21h11a1.5 1.5 0 0 0 1.5-1.5v-7a1.5 1.5 0 0 0-1.5-1.5H16"/></svg>';
function rcPrep(){
  var R=D.recap,k=JSON.stringify([R.mp,R.me.pts,R.op.pts,R.mvp&&R.mvp.id,R.mv&&R.mv.pts,AP.icon]);
  if(RC.key===k&&(RC.blob||RC.busy))return RC.busy||Promise.resolve(RC.blob);
  RC.key=k;RC.blob=null;
  var go=function(){return rcDraw(R).then(function(b){if(RC.key===k)RC.blob=b;RC.busy=null;return b;},function(e){RC.busy=null;throw e;});};
  RC.busy=new Promise(function(res){(window.requestIdleCallback||function(cb){setTimeout(cb,400);})(function(){res();});}).then(go);
  RC.busy.catch(function(){});
  return RC.busy;
}
function rcImg(src){
  return new Promise(function(res){
    if(!src){res(null);return;}
    var i=new Image();i.onload=function(){res(i.naturalWidth||i.width?i:null);};i.onerror=function(){res(null);};i.src=src;
  });
}
var RC_FONT='-apple-system,BlinkMacSystemFont,"SF Pro Display","Helvetica Neue",system-ui,sans-serif';
function rcFit(x,t,w,size,wt){var s=size;x.font=wt+' '+s+'px '+RC_FONT;while(s>18&&x.measureText(t).width>w){s-=2;x.font=wt+' '+s+'px '+RC_FONT;}return s;}
function rcCover(x,img,cx,cy,r,top){
  var iw=img.naturalWidth||img.width,ih=img.naturalHeight||img.height,sc=Math.max(2*r/iw,2*r/ih),w=iw*sc,hh=ih*sc;
  x.drawImage(img,cx-w/2,top?cy-r:cy-hh/2,w,hh);
}
function rcCircle(x,cx,cy,r,hue,img,txt,photo){
  x.save();x.beginPath();x.arc(cx,cy,r,0,Math.PI*2);x.closePath();
  var g=x.createLinearGradient(cx,cy-r,cx,cy+r);g.addColorStop(0,'hsl('+hue+' 70% 52%)');g.addColorStop(1,'hsl('+hue+' 72% 36%)');
  x.fillStyle=g;x.fill();x.clip();
  if(img){if(!photo){x.fillStyle='#fff';x.fillRect(cx-r,cy-r,2*r,2*r);}try{rcCover(x,img,cx,cy,r,photo);}catch(e){}}
  else{x.fillStyle='#fff';x.font='700 '+Math.round(r*.72)+'px '+RC_FONT;x.textAlign='center';x.textBaseline='middle';x.fillText(txt,cx,cy+2);}
  x.restore();
  x.save();x.beginPath();x.arc(cx,cy,r,0,Math.PI*2);x.strokeStyle='rgba(255,255,255,.18)';x.lineWidth=3;x.stroke();x.restore();
}
/* The share picture is a Ryft-branded story (2026-12-16, Jack approved the mockup in /mnt/project-files/screens/personalize/):
   1080 x 1920 so it fills an Instagram story or a group chat preview, the Ryft icon you picked and RYFT on top, the week's
   result as one big word, both scores in the score type, the story, and tiles for MVP, best pickup, record and league rank. */
function rcDraw(R){
  var I=R.img||{};
  return Promise.all([rcImg(I.me),rcImg(I.op),rcImg(apIconSrc(AP.icon))]).then(function(im){
    var W=1080,H=1920,c=document.createElement('canvas');c.width=W;c.height=H;
    var x=c.getContext('2d'),ta=rcTeam(R.me.id),tb=rcTeam(R.op.id),ph=pairHues(ta,tb),won=R.res==='W',lost=R.res==='L',
        SC='italic 800 ',ls=function(v){if(x.letterSpacing!==undefined)x.letterSpacing=v;},
        rr=function(X,Y,w,h,r){x.beginPath();if(x.roundRect)x.roundRect(X,Y,w,h,r);else x.rect(X,Y,w,h);},
        glow=function(cx,cy,r,col){var g=x.createRadialGradient(cx,cy,0,cx,cy,r);g.addColorStop(0,col);g.addColorStop(1,'rgba(0,0,0,0)');x.fillStyle=g;x.fillRect(0,0,W,H);};
    x.fillStyle='#0a0b0f';x.fillRect(0,0,W,H);
    glow(W*.5,-80,980,'rgba(26,120,255,.55)');glow(W*1.02,180,640,'rgba(23,178,238,.30)');
    glow(150,760,520,'hsla('+ph[0]+',85%,50%,.30)');glow(930,760,520,'hsla('+ph[1]+',85%,50%,.22)');
    /* header: your Ryft icon + RYFT, the week on the right */
    if(im[2]){x.save();rr(72,92,88,88,22);x.clip();x.drawImage(im[2],72,92,88,88);x.restore();}
    x.textBaseline='alphabetic';x.textAlign='left';x.fillStyle='#fff';x.font=SC+'50px '+RC_FONT;ls('8px');x.fillText('RYFT',im[2]?184:72,154);
    x.textAlign='right';x.font='600 28px '+RC_FONT;ls('5px');x.fillStyle='rgba(255,255,255,.62)';x.fillText('WEEK '+R.mp+' RECAP',W-72,130);
    ls('1px');x.font='500 26px '+RC_FONT;x.fillStyle='rgba(255,255,255,.42)';x.fillText(rcDates(R),W-72,170);ls('0px');
    /* the result, big */
    x.textAlign='center';x.font=SC+'300px '+RC_FONT;
    var g=x.createLinearGradient(240,0,840,0);g.addColorStop(0,'#5a86ff');g.addColorStop(.5,'#3aa0ff');g.addColorStop(1,'#5fd6ff');
    x.fillStyle=won?g:'rgba(255,255,255,.9)';if(won){x.shadowColor='rgba(40,140,255,.55)';x.shadowBlur=60;}
    rcFit(x,won?'WIN':lost?'LOSS':'TIE',960,300,'italic 800');x.fillText(won?'WIN':lost?'LOSS':'TIE',W/2-10,520);x.shadowBlur=0;
    /* teams and scores */
    rcCircle(x,250,660,76,ph[0],im[0],initials(ta.name));rcCircle(x,830,660,76,ph[1],im[1],initials(tb.name));
    x.fillStyle='rgba(255,255,255,.85)';rcFit(x,ta.name||'',400,32,'600');x.fillText(ta.name||'',250,784);rcFit(x,tb.name||'',400,32,'600');x.fillText(tb.name||'',830,784);
    x.font=SC+'136px '+RC_FONT;ls('-3px');
    x.fillStyle=lost?'rgba(255,255,255,.45)':'#fff';x.fillText(f(R.me.pts,1),250,950);
    x.fillStyle=won?'rgba(255,255,255,.45)':'#fff';x.fillText(f(R.op.pts,1),830,950);ls('0px');
    x.fillStyle='rgba(255,255,255,.35)';x.fillRect(W/2-16,900,32,7);
    var rt=rcResTxt(R);x.font='700 38px '+RC_FONT;var rw=x.measureText(rt).width+60;
    x.fillStyle=won?'rgba(48,209,88,.18)':lost?'rgba(255,69,58,.18)':'rgba(255,255,255,.12)';rr(W/2-rw/2,1000,rw,70,35);x.fill();
    x.fillStyle=won?'#30d158':lost?'#ff6961':'#fff';x.fillText(rt,W/2,1048);
    /* headline and story */
    var y=1180;
    function wrap(t,maxw,lh,max){
      var w=String(t||'').split(' '),lines=[],cur='';
      w.forEach(function(word){var tr=cur?cur+' '+word:word;if(x.measureText(tr).width>maxw&&cur){lines.push(cur);cur=word;}else cur=tr;});
      if(cur)lines.push(cur);
      if(lines.length>max){lines=lines.slice(0,max);lines[max-1]=lines[max-1].replace(/\s*\S*$/,'')+'…';}
      lines.forEach(function(l){x.fillText(l,W/2,y);y+=lh;});
    }
    if(R.hl){x.fillStyle='#fff';x.font='800 54px '+RC_FONT;wrap(R.hl,980,64,2);y+=8;}
    if(R.story){x.fillStyle='rgba(255,255,255,.66)';x.font='400 34px '+RC_FONT;wrap(R.story,900,48,y>1260?2:3);}
    /* tiles: MVP and best pickup, then record and league rank */
    var rk=cfgRank(),tiles=[];
    if(R.mvp)tiles.push(['MVP',R.mvp.n,f(R.mvp.pts,1),false]);
    if(R.mv)tiles.push([rcMoveK(R),rcLast(R.mv.add.n),'+'+f(R.mv.pts,1),true]);
    if(D.rec)tiles.push(['Record',D.rec,'']);
    if(rk)tiles.push(['League',cfgOrd(rk),'of '+D.teams.length]);
    var tw=(W-168)/2,th=190,rows=Math.ceil(tiles.length/2),ty=Math.max(y+30,H-100-rows*(th+20));
    tiles.forEach(function(t,i){
      var tx=72+(i%2)*(tw+24),yy=ty+Math.floor(i/2)*(th+20);
      x.fillStyle='rgba(255,255,255,.06)';rr(tx,yy,tw,th,36);x.fill();x.strokeStyle='rgba(120,170,255,.18)';x.lineWidth=2;x.stroke();
      x.textAlign='left';x.fillStyle='rgba(255,255,255,.5)';x.font='600 24px '+RC_FONT;ls('3px');x.fillText(t[0].toUpperCase(),tx+34,yy+58);ls('0px');
      if(t.length>3){
        x.fillStyle='#fff';rcFit(x,t[1],tw-68,38,'600');x.fillText(t[1],tx+34,yy+108);
        x.font=SC+'52px '+RC_FONT;x.fillStyle=t[3]?'#30d158':'#fff';x.fillText(t[2],tx+34,yy+164);var w2=x.measureText(t[2]).width;
        x.font='500 26px '+RC_FONT;x.fillStyle='rgba(255,255,255,.5)';x.fillText(' pts',tx+34+w2,yy+164);
      }else{
        x.fillStyle='#fff';x.font=SC+'76px '+RC_FONT;x.fillText(t[1],tx+34,yy+150);var w3=x.measureText(t[1]).width;
        x.font='500 30px '+RC_FONT;x.fillStyle='rgba(255,255,255,.5)';x.fillText(t[2],tx+34+w3+14,yy+150);
      }
    });
    x.textAlign='center';x.fillStyle='rgba(255,255,255,.5)';x.font='600 26px '+RC_FONT;ls('4px');x.fillText('MADE WITH RYFT',W/2,H-40);ls('0px');
    return new Promise(function(res,rej){c.toBlob(function(b){b?res(b):rej(new Error('no picture'));},'image/png');});
  });
}
function rcShareNow(b){
  var name='week-'+D.recap.mp+'-recap.png',file;
  try{file=new File([b],name,{type:'image/png'});}catch(e){file=null;}
  if(file&&navigator.canShare&&navigator.canShare({files:[file]})){
    navigator.share({files:[file]}).catch(function(e){if(e&&e.name!=='AbortError')kpToast('Couldn\u2019t open sharing',{ic:'warn',sub:String(e.message||e)});});
    return;
  }
  var u=URL.createObjectURL(b),a=document.createElement('a');a.href=u;a.download=name;document.body.appendChild(a);a.click();
  setTimeout(function(){a.remove();URL.revokeObjectURL(u);},4000);
}
document.addEventListener('click',function(e){
  var t=e.target&&e.target.closest&&e.target.closest('[data-rcshare]');
  if(!t||!D.recap)return;
  if(RC.blob){rcShareNow(RC.blob);return;}
  t.classList.add('busy');
  rcPrep().then(function(b){t.classList.remove('busy');rcShareNow(b);},function(err){t.classList.remove('busy');kpToast('Couldn\u2019t make the picture',{ic:'warn',sub:String(err&&err.message||err)});});
});

/* ---------- Week result moment: the first time you open the app after a week ends ----------
   (user, 2026-12-06: "something fun celebratory should pop up... and the opposite when you loose. And it should be
   dynamic and personalized.") D.moment comes from recap.moment(): the ONE best story of the week (first place, a win
   streak, a comeback, payback, a heartbreaker, a score that beat most of the league...), a title with personality and
   a line of real numbers. Full screen in both teams' colors; confetti on a win, calm on a loss; the score counts up.
   Shown once per week on this phone (localStorage), Sunday night through Tuesday. ?moment shows it every time. */
var WM_IC={
  crown:'<path d="M3 8l4.5 4L12 5l4.5 7L21 8l-2 11H5z"/>',
  flame:'<path d="M12 3c1 3.5 5 5.5 5 10a5 5 0 0 1-10 0c0-2.2 1-3.6 2.2-4.8.3 1.6 1 2.6 2.1 3C11 8.6 11.3 5.6 12 3z"/>',
  rise:'<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  target:'<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r=".9"/>',
  bolt:'<path d="M13 2L4.5 13.5H11L10 22l8.5-11.5H12z"/>',
  trophy:'<path d="M7 4h10v5a5 5 0 0 1-10 0z"/><path d="M7 6H4v1.5A3.5 3.5 0 0 0 7.5 11M17 6h3v1.5A3.5 3.5 0 0 1 16.5 11M12 14v4M8 21h8M9.5 18h5"/>',
  swap:'<path d="M4 8h14M14 4l4 4-4 4"/><path d="M20 16H6M10 12l-4 4 4 4"/>',
  check:'<path d="M5 12.5l4.5 4.5L19 7"/>',
  heart:'<path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.4 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/>',
  dice:'<rect x="4" y="4" width="16" height="16" rx="4"/><circle cx="9" cy="9" r=".9"/><circle cx="15" cy="15" r=".9"/><circle cx="15" cy="9" r=".9"/><circle cx="9" cy="15" r=".9"/>',
  rain:'<path d="M7 15a4 4 0 0 1-.4-8 5.5 5.5 0 0 1 10.6 1.4A3.3 3.3 0 0 1 17 15z"/><path d="M9 18l-1 2.5M13 18l-1 2.5M17 18l-1 2.5"/>',
  scale:'<path d="M12 4v16M6 20h12M4 8h16M6.5 8L4 14a3 3 0 0 0 5 0zM17.5 8L15 14a3 3 0 0 0 5 0z"/>'
};
var WM={open:false,raf:0};
function wmKey(M){return 'fh-wm-'+M.mp;}
function wmSeen(M){try{return localStorage.getItem(wmKey(M))==='1';}catch(e){return WM.shown===M.mp;}}
function wmMark(M){WM.shown=M.mp;try{localStorage.setItem(wmKey(M),'1');}catch(e){}}
function wmMaybe(){
  var M=D.moment,force=/[?&]moment\b/.test(location.search);
  if(!M||!M.title||WM.open||(!force&&wmSeen(M)))return;
  setTimeout(function(){
    if(WM.open)return;
    var mo=document.getElementById('modal');
    if(mo&&getComputedStyle(mo).display!=='none'){setTimeout(wmMaybe,1500);return;}   /* never on top of a sheet */
    wmShow(M);
  },450);
}
function wmNext(M){
  var nx=M.nx,MU=D.matchup,s='';
  if(!nx||!nx.name)return '';
  s='Next up: <b>'+esc(nx.name)+'</b>'+(nx.rec?' <span>('+esc(nx.rec)+')</span>':'');
  if(MU&&D.gameplan&&D.gameplan.mp===M.mp+1&&MU.p_win!=null)s+='. You’re '+Math.round(MU.p_win*100)+'% to win it.';
  else{var PV=D.weekplan&&D.weekplan.preview,n=PV&&PV.moves?PV.moves.length:0;s+=n?'. Your plan already has '+n+' move'+(n===1?'':'s')+' lined up.':'.';}
  return s;
}
function wmShow(M){
  var R=D.recap&&D.recap.mp===M.mp?D.recap:null,won=M.res==='W',lost=M.res==='L';
  var ta=M.me!=null?rcTeam(M.me):{name:D.me,me:1},tb=M.op!=null?rcTeam(M.op):{name:'Opponent'},ph=pairHues(ta,tb);
  var a=M.a,b=M.b;
  var el=document.createElement('div');el.id='wm';el.className='wm '+(won?'win':lost?'loss':'tie');
  el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label',M.title);
  el.style.cssText='--h1:'+ph[0]+';--h2:'+ph[1];
  var h='<canvas class="wm-fx" aria-hidden="true"></canvas><div class="wm-in">'
    +'<button type="button" class="wm-x" data-wmx="1" aria-label="Close"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg></button>'
    +'<div class="wm-k">'+esc(M.kick||'')+'</div>'
    +'<div class="wm-ic"><svg viewBox="0 0 24 24">'+(WM_IC[M.ic]||WM_IC.check)+'</svg></div>'
    +'<h1 class="wm-t">'+esc(M.title)+'</h1>';
  if(a!=null&&b!=null){
    h+='<div class="wm-sc"><div class="wm-tm"><div class="mono" style="--h:'+ph[0]+'">'+esc(initials(ta.name))+muImg(ta)+'</div></div>'
      +'<div class="wm-n"><span class="'+(lost?'dim':'')+'" data-wmc="'+a+'">0.0</span><i></i><span class="'+(won?'dim':'')+'" data-wmc="'+b+'">0.0</span></div>'
      +'<div class="wm-tm"><div class="mono" style="--h:'+ph[1]+'">'+esc(initials(tb.name))+muImg(tb)+'</div></div></div>';
  }
  h+='<p class="wm-l">'+esc(M.line||'')+'</p>';
  if(M.chips&&M.chips.length)h+='<div class="wm-c">'+M.chips.map(function(c){return '<span>'+esc(c)+'</span>';}).join('')+'</div>';
  var nx=wmNext(M);
  h+='<div class="wm-b">'+(nx?'<p class="wm-nx">'+nx+'</p>':'')
    +'<button type="button" class="wm-ok" data-wmx="1">'+(R?(won?'See the recap':lost?'See what happened':'See the recap'):(won?'Let\u2019s go':lost?'On to next week':'Got it'))+'</button></div></div>';
  el.innerHTML=h;
  document.body.appendChild(el);
  WM.open=true;wmMark(M);
  document.documentElement.classList.add('wm-on');
  requestAnimationFrame(function(){requestAnimationFrame(function(){el.classList.add('in');});});
  setTimeout(function(){wmCount(el);},380);
  if(won&&!RM)setTimeout(function(){wmConfetti(el.querySelector('.wm-fx'),ph);},300);
  wmDrag(el);
}
function wmCount(el){
  var ns=el.querySelectorAll('[data-wmc]'),t0=0,dur=RM?1:1100;
  function step(t){
    if(!t0)t0=t;var p=Math.min(1,(t-t0)/dur),e=1-Math.pow(1-p,3);
    ns.forEach(function(n){n.textContent=f(+n.getAttribute('data-wmc')*e,1);});
    if(p<1&&WM.open)requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}
function wmConfetti(cv,ph){
  if(!cv)return;
  var dpr=Math.min(2,window.devicePixelRatio||1),W=innerWidth,H=innerHeight,x=cv.getContext('2d');
  cv.width=W*dpr;cv.height=H*dpr;x.scale(dpr,dpr);
  var cols=['hsl('+ph[0]+' 85% 60%)','hsl('+((ph[0]+25)%360)+' 90% 68%)','hsl(45 100% 62%)','#fff','hsl(140 70% 55%)'],P=[],t0=0;
  for(var i=0;i<130;i++){
    var left=i%2===0,ang=(left?-68:-112)+(Math.random()*36-18),sp=14+Math.random()*10;
    P.push({x:left?-10:W+10,y:H*.9,vx:Math.cos(ang*Math.PI/180)*sp,vy:Math.sin(ang*Math.PI/180)*sp,
      r:Math.random()*6.28,vr:(Math.random()-.5)*.35,w:5+Math.random()*5,h:8+Math.random()*7,c:cols[i%cols.length],d:Math.random()*220,flip:Math.random()*6.28});
  }
  function frame(t){
    if(!t0)t0=t;var el=t-t0;x.clearRect(0,0,W,H);var live=0;
    P.forEach(function(p){
      if(el<p.d)return;
      p.vy+=.36;p.vx*=.985;p.vy*=.985;p.x+=p.vx;p.y+=p.vy;p.r+=p.vr;p.flip+=.18;
      var a=Math.max(0,Math.min(1,(3200-el)/700));if(p.y<H+20&&a>0)live++;
      x.save();x.globalAlpha=a;x.translate(p.x,p.y);x.rotate(p.r);x.scale(1,Math.cos(p.flip));x.fillStyle=p.c;
      x.beginPath();if(x.roundRect)x.roundRect(-p.w/2,-p.h/2,p.w,p.h,1.5);else x.rect(-p.w/2,-p.h/2,p.w,p.h);x.fill();x.restore();
    });
    if((live||el<400)&&WM.open)WM.raf=requestAnimationFrame(frame);else x.clearRect(0,0,W,H);
  }
  WM.raf=requestAnimationFrame(frame);
}
/* Closing always lands on the recap: Today opens behind the moment with the recap card in view, the moment's content
   fades, and the full-screen panel shrinks (clip-path, GPU only) onto the recap card's scoreboard, which is drawn in the
   same colors, so the moment becomes the card. With no recap card (Tuesday) it just fades. */
function wmRecapEl(){
  var c=document.querySelector('.card[data-ut="Week recap"]');
  return c&&(c.querySelector('.sb.rc')||c);
}
function wmClose(){
  var el=document.getElementById('wm');if(!el||el.classList.contains('out'))return;
  WM.open=false;cancelAnimationFrame(WM.raf);
  var M=D.moment,hasRc=D.recap&&M&&D.recap.mp===M.mp,tgt=null;
  if(hasRc){
    try{showTab('today');}catch(x){}
    tgt=wmRecapEl();
    if(tgt){try{tgt.scrollIntoView({block:'center'});}catch(x){tgt.scrollIntoView();}}
  }
  document.documentElement.classList.remove('wm-on');
  var fx=el.querySelector('.wm-fx');if(fx)fx.style.opacity='0';
  if(!tgt||RM){
    el.classList.remove('in');el.classList.add('out');
    setTimeout(function(){el.remove();},RM?10:420);
    return;
  }
  requestAnimationFrame(function(){
    var r=tgt.getBoundingClientRect(),W=innerWidth,H=innerHeight,rad=getComputedStyle(tgt).borderTopLeftRadius||'30px';
    el.style.cssText+=';--rl:'+r.left+'px;--rr:'+r.right+'px;--rt:'+r.top+'px;--rw:'+(r.width*1.1)+'px;--rh:'+(r.height*.95)+'px';
    el.classList.add('morph');
    el.style.clipPath='inset(0px 0px 0px 0px round 0px)';
    requestAnimationFrame(function(){
      el.style.clipPath='inset('+Math.max(0,r.top)+'px '+Math.max(0,W-r.right)+'px '+Math.max(0,H-r.bottom)+'px '+Math.max(0,r.left)+'px round '+rad+')';
      setTimeout(function(){
        el.classList.add('out');
        setTimeout(function(){el.remove();},300);
        tgt.classList.add('wm-land');setTimeout(function(){tgt.classList.remove('wm-land');},900);
      },560);
    });
  });
}
/* pull the moment down to dismiss it, like any iOS card; it follows the finger and springs back if not far enough */
function wmDrag(el){
  var inr=el.querySelector('.wm-in'),y0=null,dy=0;
  el.addEventListener('touchstart',function(e){if(e.target.closest('button'))return;y0=e.touches[0].clientY;dy=0;inr.style.transition='none';},{passive:true});
  el.addEventListener('touchmove',function(e){if(y0==null)return;dy=Math.max(0,e.touches[0].clientY-y0);inr.style.transform='translateY('+dy+'px)';el.style.setProperty('--wp',Math.max(0,1-dy/500));},{passive:true});
  el.addEventListener('touchend',function(){
    if(y0==null)return;y0=null;inr.style.transition='';
    if(dy>110){inr.style.transform='';wmClose();}
    else{inr.style.transform='';el.style.removeProperty('--wp');}
  });
}
document.addEventListener('click',function(e){
  var t=e.target&&e.target.closest;if(!t)return;
  if(e.target.closest('[data-wmx]'))wmClose();
});

/* ---------- First-time tour (user, 2026-12-13) ----------
   v1 (a friend: "I don't really know how to use it") was four info cards. v2 (user, same day: "its so basic and the explanations
   are way too long and not captivating... Make it more interactive and actually how to use the app") walks the REAL app: a
   spotlight cuts a hole in a dim layer over the actual element, a glass tip says it in a few words, and on tap steps the person
   taps the real thing (the matchup, the Moves tab, a move, Trade lab) to go on. Four clear panes around the hole block every
   other touch (a stray tap nudges the tip); inside the hole the app works as normal, sheets and pull-downs included. A step
   whose element isn't there (no moves this week, a roto league, no trade finder) is skipped, so ESPN, Yahoo and friends'
   teams all get a tour that fits. Shown once per phone (fh_tour), replayed from Settings > Help > Take the tour, ?tour forces
   it. Never on top of a sheet or the week-result moment. The rAF loop runs only while the tour is open. */
var TR={open:false,i:-1,st:null,e:null,busy:0,raf:0,lr:null,tw:0,steps:null,tok:0};
function tourSeen(){try{return localStorage.getItem('fh_tour')==='1';}catch(e){return true;}}
function tourMark(){try{localStorage.setItem('fh_tour','1');}catch(e){}}
function tourMaybe(){
  var force=/[?&]tour\b/.test(location.search);
  if(TR.open||(!force&&tourSeen()))return;
  setTimeout(function(){
    if(TR.open)return;
    var mo=document.getElementById('modal');
    if(document.getElementById('wm')||(mo&&getComputedStyle(mo).display!=='none')){setTimeout(tourMaybe,1500);return;}
    tourShow();
  },900);
}
function trQ(s){var l=document.querySelectorAll(s);for(var i=0;i<l.length;i++){var r=l[i].getBoundingClientRect();if(r.width&&r.height)return l[i];}return null;}
function trSheet(){return typeof SH!=='undefined'&&!!SH.open;}
function trSheetGone(){return typeof SH==='undefined'||(!SH.open&&!SH.closing_busy);}
function trTop(){if((window.pageYOffset||0)>2)window.scrollTo({top:0,behavior:RM?'auto':'smooth'});}
function trInto(e,cap){   /* bring a page element up to just under the nav bar, leaving room for the tip below it */
  if(!e)return;var r=e.getBoundingClientRect(),h=Math.min(r.height,cap||1e9),vh=window.innerHeight;
  if(r.top>=96&&r.top+h<=vh-250)return;
  window.scrollTo({top:Math.max(0,(window.pageYOffset||0)+r.top-108),behavior:RM?'auto':'smooth'});
}
/* Ryft's voice (user, 2026-12-18: "make the tutorial a whole personal ryft thing"): Coach and Autopilot hear what Ryft
   does for them ("I watch this all week"); Scout, for diehards who make every call, hears where the numbers are. */
function trL(sc,co){return function(e){var v=hlLevel()==='scout'?sc:co;return typeof v==='function'?v(e):v;};}
function trSteps(){
  var pf=pfN();
  var mvKey=function(e){var k=e&&e.getAttribute('data-exp'),x=k&&document.getElementById('x-'+k);return x;};
  var mt=function(e){return e.hasAttribute('data-mu');};
  return [
    {hero:'hi'},
    {hero:'lvl'},
    {hero:'brief',need:function(){var a=cfgAlerts();return a==='On'||a==='Off';}},
    {el:function(){return trQ('#s-today-main section.sb');},pre:trTop,cap:300,
     tap:mt,
     t:trL('Your matchup, in full','I watch this all week'),
     s:trL(function(e){return mt(e)?'Every player’s points by day, live. Tap it.':'Every player’s points by day, live.';},
           function(e){return mt(e)?'Your odds move with every goal. Tap it.':'Your odds move with every goal.';}),
     done:trSheet},
    {need:trSheet,el:function(){return trQ('#modal .box');},free:1,pos:'bottom',pad:0,
     t:'Every player, every day',s:'Swipe down to close.',done:trSheetGone,next:function(){closeModal();}},
    {el:function(){return trQ('#tdSec')||trQ('#s-today-main [data-ut="Today"] .sec');},cap:280,
     pre:function(e){if(UI.view!=='today')showTab('today');trInto(e,280);},
     t:trL('Your daily to-do','Your list for today'),
     s:trL('Everything worth a look before puck drop. Check it off as you go.','Everything I’d do before puck drop. Check it off as you go.')},
    {el:function(){return trQ('#bn-moves');},pre:trTop,pad:3,tap:1,
     t:trL('Your board','Who I’d add'),s:'Tap Moves.',done:function(){return UI.view==='moves';}},
    {el:function(){return trQ('#s-moves-plan .gpr');},pre:function(e){trInto(e);},tap:1,row:1,plus:mvKey,
     t:trL('Pickups, ranked by points','Ranked, with my reasons'),s:trL('Tap one for the numbers behind it.','Tap one to see why.'),
     then:{t:trL('The numbers behind it','That’s my why'),s:trL('Make it in '+pf+' if you agree.','Make the move in '+pf+', then check it off.')}},
    {need:function(){return !trQ('#s-moves-plan .gpr');},el:function(){return trQ('#s-moves-plan [data-ut="This week\'s moves"]');},cap:260,
     pre:function(e){if(UI.view!=='moves')showTab('moves/plan');trInto(e,260);},
     t:trL('Every free agent, ranked','Who I’d add'),s:trL('By points this week, beside your coldest players. The call is yours.','My moves land here the moment they’re worth it.')},
    {el:function(){return trQ('#bn-league');},pre:trTop,pad:3,tap:1,
     t:trL('Trades, by the numbers','Deals I’d take'),s:'Tap League.',done:function(){return UI.view==='league';}},
    {need:function(){return UI.view!=='league'||UI.sub.league!=='trade';},el:function(){return trQ('#snav [data-go="league/trade"]');},pre:trTop,pad:2,tap:1,
     t:trL('Trades, by the numbers','Deals I’d take'),s:'Now tap Trade lab.',done:function(){return UI.view==='league'&&UI.sub.league==='trade';}},
    {el:function(){return trQ('#s-league-trade [data-ut="Trade finder"]');},cap:300,pre:function(e){trInto(e,300);},
     t:trL('Every deal that fits','Deals they’ll say yes to'),s:trL('What each trade does to both teams’ points.','Only ones that help you and they’d actually accept.')},
    {el:function(){return trQ('#bn-players');},pad:3,
     t:'Find anyone',s:'Every free agent and ranking, one tap away.'},
    {hero:'end'}
  ];
}
function trApHtml(){return '<div class="tq-ap'+(TR.lv==='coach'?' on':'')+'"><label class="tq-apin"><span class="tq-om"><b>Set my lineup for me</b><span>Before every puck drop</span></span>'
  +'<input type="checkbox" id="tqAp"'+(TR.ap?' checked':'')+'></label></div>';}
/* the tour can open before /api/autopilot answers: once it does, the lineup switch joins the picker in place */
function trApSync(){
  var o=document.querySelector('#tour .tq-opts');
  if(!TR.open||!o||o.querySelector('.tq-ap')||!(hlApShow()&&hlApCan()))return;
  TR.ap=TR.ap||hlLevel()==='auto';o.insertAdjacentHTML('beforeend',trApHtml());try{trFrame();}catch(e){}
}
function trHasBrief(){var a=cfgAlerts();return a==='On'||a==='Off';}
function trEndLine(){
  var l=hlLevel(),pr=CFG.apr,hr=(cfgAlerts()==='On'||TR.al)&&pr&&pr.hour!=null?(pr.pre?' Your brief comes '+briefLbl(pr)+'.':' Your brief comes at '+briefLbl(pr)+'.'):'';
  return (l==='scout'?'Scout mode. Every number is yours to dig into, and every call is yours.'
    :l==='auto'?'Coach mode, and I set your lineup each game day. Adds and drops wait for you.'
    :'Coach mode. I’ll flag anything worth a move. You make the calls.')+hr;
}
/* Help levels (user, 2026-12-17/18: Scout for diehards who want every stat and chart and no advice, Coach = the app as it
   is, Autopilot = Coach + the daily lineup switch). Picked in the welcome tour and in Settings > Your assistant; kept on
   the phone (fh_lvl). Autopilot's own switch on the server stays the truth for 'auto'. */
/* Two styles, not three tiers (user, 2026-12-19: the three tiers "quite isnt there yet"; picked "Scout and Coach"):
   Scout = you make every call, Ryft brings every number and keeps its picks out of every tab; Coach = Ryft says what it
   would do and why. Autopilot is no longer a level: it is Coach's "Set my lineup for me" switch (hlLevel() still answers
   'auto' while that switch is on, so every Autopilot screen keeps working). */
function hlOpts(){return [
  ['scout','Scout','You make every call. I bring every number.','linear-gradient(140deg,#7b78ff,#4f4bd8)',SF_LV.scout],
  ['coach','Coach','I tell you what I’d do and why.','var(--grad)',SF_LV.coach]];}
function hlStyle(l){l=l||hlLevel();return l==='auto'?'coach':l;}
/* the lineup switch shows only where it works: not for other leagues (hlNoAuto) and not before this phone knows */
function hlApShow(){return !!(CFG.ap&&!hlNoAuto());}
/* What each level looks like for YOUR team, in one line from your own data (2026-12-19, first outside tester: "are
   choosing the different scout coach autopilot clear enough?"): Scout shows a number and no call, Coach names a move,
   Autopilot reports a lineup it set. Falls back to plain words when the data has no example. */
function hlEx(l){
  var mv=((D.gameplan&&D.gameplan.moves)||[]).filter(function(m){return m.add&&m.drop;})[0];
  if(l==='scout'){var h=lvHotTop();
    return h?'<b>'+esc(lastN(h.n))+'</b> '+f(h.rec,1)+' pts a game lately, '+f(h.ppg,1)+' on the season. Your call.':'Ice time, shots and power play share for every player';}
  if(l==='coach')return mv?'<b>Add '+esc(lastN(mv.add.n))+', drop '+esc(lastN(mv.drop.n))+'</b>':'<b>Add the hottest free agent</b> for your coldest bench player';
  return mv?'<b>Lineup set</b> before puck drop. '+esc(lastN(mv.add.n))+' starts tonight':'<b>Lineup set</b> before puck drop, every game day';
}
function hlExR(l){var mv=l==='coach'&&((D.gameplan&&D.gameplan.moves)||[]).filter(function(m){return m.add&&m.drop;})[0];
  return mv?'<em>'+sgn(mv.net,1)+'</em>':'';}
function hlExIc(l){return l==='coach'?'<span class="rr-ic">'+RR_IC+'</span>':'<i class="hl-exi">'+SF_LV[l]+'</i>';}
function lvHotTop(){
  return faPitch().filter(function(p){return p.grp!=='G'&&!isInj(p)&&p.rec!=null&&(p.rgp||0)>=3&&p.ppg!=null&&p.rec>p.ppg;})
    .sort(function(a,b){return b.rec-a.rec;})[0]||null;}
/* a team in another league has no Autopilot yet (server: autopilot_info "soon"): it is left out, never shown grayed out
   (2026-12-19, first outside tester: "Don't show anything that's grayed-out or broken") */
function hlNoAuto(){return !!(CFG.ap&&CFG.ap.soon);}
var SF_LV={
  scout:'<svg viewBox="0 0 24 24"><path d="M4 19V11M10 19V5M16 19v-6M22 19H2"/></svg>',
  coach:'<svg viewBox="0 0 24 24"><path d="M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.4 6.7 19.4l1.2-6L3.4 9.3l6-.7z"/></svg>',
  auto:'<svg viewBox="0 0 24 24"><path d="M5 12a7 7 0 0 1 12-5l2 2M19 12a7 7 0 0 1-12 5l-2-2M19 4v5h-5M5 20v-5h5"/></svg>'};
function hlLevel(){
  var v='';try{v=localStorage.getItem('fh_lvl')||'';}catch(e){}
  if(CFG.ap){if(CFG.ap.on)return 'auto';if(v==='auto')return 'coach';}
  return v==='scout'||v==='auto'?v:'coach';
}
function hlName(l){return {scout:'Scout',coach:'Coach',auto:'Coach'}[l||hlLevel()];}
function hlApCan(){return !!(CFG.ap&&CFG.ap.can);}
function hlApLoad(){if(CFG.ap)return;
  fetch('/api/autopilot',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){if(j){CFG.ap=j;lvRepaint();trApSync();if(lvNow()==='auto')try{uiToday();}catch(e){}}}).catch(function(){});
  if(!CFG.apr)fetch('/api/alerts/prefs',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j)return;CFG.apr=j;var l=hlLevel();if(j.lvl&&j.lvl!==l&&l!=='auto')hlTell(l);}).catch(function(){});}
function hlSet(l,cb){
  var cb0=cb;cb=function(a,b){lvRepaint();if(cb0)cb0(a,b);};
  var was=hlLevel(),ap0=CFG.ap;try{localStorage.setItem('fh_lvl',l);}catch(e){}
  hlTell(l);
  var want=l==='auto';
  if(!CFG.ap||(!!CFG.ap.on===want)||(want&&!CFG.ap.can)){if(cb)cb(true);return;}
  /* the new level shows at once; Autopilot's switch on the server catches up, and only a refusal puts the old level back */
  CFG.ap=Object.assign({},CFG.ap,{on:want});lvRepaint();
  var back=function(){CFG.ap=ap0;try{localStorage.setItem('fh_lvl',was);}catch(e){}};
  fetch('/api/autopilot',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({on:want})})
    .then(function(r){return r.json().catch(function(){return {ok:false,error:'The server didn’t answer properly.'};});})
    .then(function(j){if(j&&j.ok)CFG.ap=j;else back();if(cb)cb(!!(j&&j.ok),j&&j.error);})
    .catch(function(){back();if(cb)cb(false,'No connection.');});
}
/* A level switch redraws every screen right away (2026-12-19: after picking Scout in Settings, Today, Trade lab and
   Rankings kept their Coach look until the next data refresh, "it just took a minute for it to kick in"). The same
   redraw a data refresh does, minus the data, a beat after the tap so the Settings tiles answer first. Open sections,
   scroll and Trade lab picks stay put (updSnap / updRestore). */
var LV_RP={t:0,lv:''};
function lvRepaint(){
  clearTimeout(LV_RP.t);
  LV_RP.t=setTimeout(function(){
    var lv=lvNow();if(lv===LV_RP.lv)return;LV_RP.lv=lv;
    var snap=null;try{snap=updSnap();}catch(e){}
    [['overview',overview],['rosterRender',rosterRender],['faRender',faRender],['blockRender',blockRender],['finderRender',finderRender],
     ['leagueRender',leagueRender],['plannerRender',plannerRender],['gameplanRender',gameplanRender],['streamsRender',streamsRender],['rkvRender',rkvRender]]
      .forEach(function(x){bootSafe(x[1],'level '+x[0]);});
    bootSafe(runTrade,'level runTrade');
    bootSafe(uiLayout,'level uiLayout');
    if(snap)bootSafe(function(){updRestore(snap);},'level updRestore');
    var gb=document.querySelector('#snav [data-go="moves/plan"]');if(gb)gb.textContent=subLbl('moves',{id:'plan',label:'Game plan'});
    if(SH.open&&document.getElementById('muPage')&&D.sb&&D.sb.games&&D.sb.games[MU.open])bootSafe(muBody,'level muBody');
  },40);
}
/* the server writes each push for your level (Scout hears facts and no picks; Autopilot hears what it did), so it is told
   the level whenever it changes, and once a load if it has an older one (e.g. picked before this existed) */
function hlTell(l){
  if(!l||(CFG.apr&&CFG.apr.lvl===l)||typeof fetch!=='function')return;
  CFG.apr=Object.assign({},CFG.apr||{},{lvl:l});
  fetch('/api/alerts/prefs',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({lvl:l})})
    .then(function(r){return r.json();}).then(function(j){if(j&&j.ok)CFG.apr=Object.assign({},CFG.apr,{promo:j.promo,hour:j.hour,lvl:j.lvl});}).catch(function(){});
}
function hlSync(){
  var v='';try{v=localStorage.getItem('fh_lvl')||'';}catch(e){}
  if((v!=='scout'&&v!=='coach')||typeof fetch!=='function')return;   /* Autopilot's own switch already tells the server */
  fetch('/api/alerts/prefs',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j||!j.hour)return;if(!CFG.apr)CFG.apr=j;if(j.lvl!==v){CFG.apr=Object.assign({},j);hlTell(v);}}).catch(function(){});
}
/* Brief time (user, 2026-12-18: "we need better options for when should i brief. Maybe like 9, 11, 2 hours before game
   start, or custom?"): 9 AM, 11 AM, two hours before the day's first puck drop, or any quarter hour from 6 AM to 5:45 PM.
   CFG.apr = {promo, hour, min, pre}; pre (minutes before the first game) wins over hour when set. */
var BR_OPTS=[['9','9 AM'],['11','11 AM'],['pre','2 hrs before games'],['custom','Custom']];
function aprOf(j){return {promo:j.promo,hour:j.hour,min:j.min||0,pre:j.pre||null,lvl:j.lvl};}
function briefKey(p){p=p||{hour:11};return p.pre?'pre':(!p.min&&(p.hour===9||p.hour===11)?String(p.hour):'custom');}
function briefTime(h,m){return (m?((h%12)||12)+':'+(m<10?'0':'')+m+(h<12?' AM':' PM'):pzHour(h));}
function briefLbl(p){p=p||{hour:11};if(p.pre){var h=p.pre/60;return h+' hr'+(h===1?'':'s')+' before games';}return briefTime(p.hour==null?11:p.hour,p.min||0);}
function briefOf(k,tv){if(k==='pre')return {pre:120};if(k==='9'||k==='11')return {hour:+k,min:0};
  var m=/^(\d{1,2}):(\d{2})/.exec(tv||'')||[0,10,0];return {hour:Math.min(17,Math.max(6,+m[1])),min:Math.round(+m[2]/15)*15%60};}
function briefHHMM(p){var h=p&&p.hour!=null&&!p.pre?p.hour:10,m=p&&!p.pre?p.min||0:0;return (h<10?'0':'')+h+':'+(m<10?'0':'')+m;}
document.addEventListener('change',function(e){var t=e.target;if(!t||t.id!=='dhTm')return;
  briefSave(briefOf('custom',t.value),function(ok,err){CFG.dhK=null;CFG.dhErr=ok?'':(err||'Couldn’t change it.');pzPaint('dhour');cfgRepaint();});});
function briefSave(b,cb){
  if(!b)return;var was=CFG.apr;CFG.apr=Object.assign({},CFG.apr||{},{hour:b.pre?(CFG.apr&&CFG.apr.hour)||11:b.hour,min:b.pre?0:b.min,pre:b.pre||null});
  fetch('/api/alerts/prefs',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
    .then(function(r){return r.json().catch(function(){return {ok:false,error:'The server didn’t answer properly.'};});})
    .then(function(j){if(j&&j.ok)CFG.apr=aprOf(j);else CFG.apr=was;if(cb)cb(!!(j&&j.ok),j&&j.error);})
    .catch(function(){CFG.apr=was;if(cb)cb(false,'No connection.');});
}
/* Turn on alerts from a tap (the tour's brief step). On iPhone Safari the permission prompt only shows from a real tap,
   so it is asked first, before anything waits on the network. Resolves true once this phone gets alerts. */
function alertsAsk(){
  if(NATIVE)return RYFT.push.ask().then(function(ok){if(ok){appBox('');try{RYFT.push.link();}catch(e){}}return !!ok;}).catch(function(){return false;});
  if(!(('serviceWorker' in navigator)&&('PushManager' in window)&&('Notification' in window)))return Promise.resolve(false);
  return Notification.requestPermission().then(function(p){
    if(p!=='granted')return false;
    var ready=Promise.race([navigator.serviceWorker.ready,new Promise(function(r,j){setTimeout(function(){j(new Error('no service worker'));},8000);})]);
    return ready.then(function(reg){return appServerKey().then(function(k){
      return reg.pushManager.getSubscription().then(function(sub){
        return sub||reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:appB64(k||APPKEY)});
      }).then(function(sub){
        if(!k)return true;
        return fetch('api/subscribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(sub)}).then(function(){return true;});
      });
    });}).then(function(ok){appBox('');return ok;});
  }).catch(function(){return false;});
}
var TR_ARW='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6"/></svg>';
function trV(x,e){return typeof x==='function'?x(e):x;}
function tourShow(){
  if(TR.open||!document.body)return;
  if(trSheet()&&typeof sheetCloseNow==='function')sheetCloseNow();
  TR.open=true;TR.i=-1;TR.lv=null;TR.ap=false;TR.br=null;TR.al=0;hlApLoad();TR.st=null;TR.e=null;TR.busy=0;TR.steps=trSteps();TR.tok++;
  TR.ctx=null;TR.cur=null;TR.key=null;TR.a=null;TR.t0=0;TR.tipY=null;TR.tipKey=0;TR.tipK=-1;TR.tpk=TR.rk=TR.blk=null;TR.ringOn=TR.up=null;TR.pg=0;TR.radE=null;
  if(UI.view!=='today')showTab('today');window.scrollTo(0,0);
  var el=document.createElement('div');el.id='tour';el.className='tq';el.setAttribute('role','dialog');el.setAttribute('aria-modal','true');el.setAttribute('aria-label','Quick tour');
  el.innerHTML='<canvas class="tq-dim" aria-hidden="true"></canvas><div class="tq-ring"></div>'
    +['t','r','b','l','c'].map(function(k){return '<div class="tq-blk" data-b="'+k+'"></div>';}).join('')
    +'<div class="tq-tip" aria-live="polite"></div>';
  document.body.appendChild(el);document.documentElement.classList.add('tour-on');
  $$('.tq-blk',el).forEach(function(b){
    b.addEventListener('touchmove',function(e){e.preventDefault();},{passive:false});
    b.addEventListener('wheel',function(e){e.preventDefault();},{passive:false});
    b.addEventListener('click',trNudge);
  });
  el.querySelector('.tq-tip').addEventListener('click',trTipClick);
  trSize();
  requestAnimationFrame(function(){el.classList.add('in');trGo(0);trLoop();});
}
function trGo(i){
  if(!TR.open)return;
  var S=TR.steps,s=null,e=null;
  for(;i<S.length;i++){
    s=S[i];
    if(s.need&&!s.need())continue;
    if(s.hero){e=null;break;}
    e=s.el&&s.el();if(e)break;
  }
  if(i>=S.length){tourClose();return;}
  /* a sheet the person opened from inside a step (a player name) never sits under the next one */
  if(!s.free&&trSheet()){closeModal();var tk=TR.tok;setTimeout(function(){if(TR.tok===tk)trGo(i);},520);return;}
  TR.i=i;TR.st=s;TR.e=e;TR.busy=0;TR.done=0;
  if(s.pre)s.pre(e);
  trTip(s,e);
  /* the sheet step goes on by itself once the person swipes the sheet away */
  if(s.free&&s.done){var tk=TR.tok;(function watch(){if(!TR.open||TR.tok!==tk||TR.i!==i||TR.busy)return;
    if(s.done()){TR.busy=1;trGo(i+1);return;}setTimeout(watch,100);})();}
}
function trProg(){
  var S=TR.steps,n=0,k=0;S.forEach(function(x,j){if(!x.hero){n++;if(j<=TR.i)k=n;}});
  return n?k/n:0;
}
function trTip(s,e,again){
  var root=document.getElementById('tour');if(!root)return;
  var tip=root.querySelector('.tq-tip'),h='',tap=!s.hero&&!!trV(s.tap,e)&&!again;
  TR.tap=tap;
  var dots=function(k){return '<div class="tq-dots">'+[0,1,2].filter(function(j){return j!==2||trHasBrief();}).map(function(j){return '<i'+(j===k?' class="on"':'')+'></i>';}).join('')+'</div>';};
  if(s.hero==='hi'){
    var fn=pzFirst(pzName());
    h='<div class="tq-hero">'+dots(0)+'<div class="tq-mark"><span class="rr-ic">'+RR_IC+'</span></div>'
      +'<div class="tq-ht">'+(fn?'Hi '+esc(fn)+'. ':'')+'I’m Ryft.</div><div class="tq-hs">I run the numbers on '+esc(D.me||'your team')+' every day. First, how do you like to play?</div>'
      +'<button type="button" class="tq-go" data-tq="next">Let’s set me up'+TR_ARW+'</button><button type="button" class="tq-lnk" data-tq="skip">Not now</button></div>';
  }else if(s.hero==='lvl'){
    if(!TR.lv){TR.lv=hlStyle();TR.ap=hlLevel()==='auto';}
    var apx=hlApShow()&&hlApCan();
    h='<div class="tq-hero">'+dots(1)+'<div class="tq-ht sm">How do you want to play?</div><div class="tq-hs">Not sure? Start with Coach.</div>'
      +'<div class="tq-opts">'+hlOpts().map(function(o){
        return '<button type="button" class="tq-opt tq-'+o[0]+(TR.lv===o[0]?' on':'')+'" data-tqlv="'+o[0]+'"><span class="tq-oic" style="background:'+o[3]+'">'+o[4]+'</span>'
          +'<span class="tq-om"><b>'+o[1]+(o[0]==='coach'?'<i class="tq-rec">Recommended</i>':'')+'</b><span>'+esc(o[2])+'</span></span><span class="tq-rd"></span></button>';}).join('')
        /* Coach's lineup switch, right under Coach, only where it works; it folds away on Scout */
        +(apx?trApHtml():'')+'</div>'
      /* one preview under the choices: what the picked level shows you today, from your own team; it cross-fades */
      +'<div class="tq-pv">'+hlOpts().map(function(o){return '<div class="tq-pvi'+(TR.lv===o[0]?' on':'')+'" data-pv="'+o[0]+'"><div class="tq-pvl">Today on '+o[1]+'</div>'
          +'<div class="tq-ex">'+hlExIc(o[0])+'<span>'+hlEx(o[0])+'</span>'+hlExR(o[0])+'</div></div>';}).join('')+'</div>'
      +'<button type="button" class="tq-go" data-tq="lvl">Next'+TR_ARW+'</button><div class="tq-ft">Switch anytime in Settings.</div></div>';
  }else if(s.hero==='brief'){
    var on=cfgAlerts()==='On';if(!TR.br)TR.br={k:briefKey(CFG.apr),t:briefHHMM(CFG.apr)};
    h='<div class="tq-hero">'+dots(2)+'<div class="tq-mark sm"><span class="rr-ic">'+RR_IC+'</span></div><div class="tq-ht sm">When should I brief you?</div>'
      +'<div class="tq-hs">One short note a day, plus anything urgent, like a goalie scratch.</div>'
      +'<div class="tq-chips">'+BR_OPTS.map(function(x){return '<button type="button" class="tq-chip'+(TR.br.k===x[0]?' on':'')+'" data-tqbr="'+x[0]+'">'+esc(x[1])+'</button>';}).join('')+'</div>'
      +'<label class="tq-time'+(TR.br.k==='custom'?' on':'')+'"><span>Brief me at</span><input type="time" id="tqTm" step="900" min="06:00" max="17:45" value="'+TR.br.t+'"></label>'
      +'<button type="button" class="tq-go" data-tq="brief">'+(on?'Next':'Turn on alerts')+TR_ARW+'</button>'
      +(on?'':'<button type="button" class="tq-lnk" data-tq="noal">No alerts</button>')+'<div class="tq-ft" id="tqAl"></div></div>';
  }else if(s.hero==='end'){
    var tm={};try{tm=todayTeam(true)||{};}catch(_){}var a=teamHue(tm),b=(a+150)%360,cf='';
    if(!RM)for(var k=0;k<24;k++){var an=Math.PI*(1.06+.88*(k/23))+(Math.random()-.5)*.18,d=80+Math.random()*90;   /* an upward fan */
      cf+='<i style="--x:'+Math.round(Math.cos(an)*d*1.25)+'px;--y:'+Math.round(Math.sin(an)*d)+'px;--r:'+Math.round(Math.random()*540-270)+'deg;--c:hsl('+(k%2?a:b)+' 85% 58%);--dl:'+(Math.random()*.08).toFixed(2)+'s"></i>';}
    h='<div class="tq-hero"><div class="tq-done"><div class="tq-cf">'+cf+'</div><svg viewBox="0 0 52 52"><circle cx="26" cy="26" r="24"/><path d="M15 27l7.5 7.5L38 19"/></svg></div>'
      +'<div class="tq-ht">I’ve got your back</div><div class="tq-hs">'+esc(trEndLine())+'</div>'
      +'<button type="button" class="tq-go" data-tq="done">Let’s go'+TR_ARW+'</button><div class="tq-ft">Change any of this in Settings.</div></div>';
  }else{
    var t=again?trV(s.then.t,e):trV(s.t,e),sub=again?trV(s.then.s,e):trV(s.s,e);
    /* the bar is drawn at the last step's fill and then grows, so it visibly moves on every step */
    h='<div class="tq-bar"><i style="transform:scaleX('+TR.pg.toFixed(3)+')"></i></div>'
      +'<div class="tq-who"><img src="'+apIconSrc(AP.icon)+'" alt="">Ryft</div><div class="tq-t">'+esc(t)+'</div><div class="tq-s">'+esc(sub)+'</div>'
      +'<div class="tq-f"><button type="button" class="tq-lnk" data-tq="skip">Skip</button>'
      +(tap?'<span class="tq-hint"><i></i>Tap to try</span>':'<button type="button" class="tq-nx" data-tq="next">Next</button>')+'</div>';
  }
  var swap=function(){
    tip.innerHTML=h;tip.className='tq-tip'+(s.hero?' hero':'')+(s.hero==='end'?' end':'');
    root.classList.toggle('tapon',tap);root.classList.toggle('isfree',!!s.free);root.classList.toggle('ishero',!!s.hero);
    TR.tipM=0;TR.tipKey++;trFrame();
    void tip.offsetWidth;tip.classList.add('on');
    var bi=tip.querySelector('.tq-bar i'),pg=trProg();
    if(bi){if(RM||Math.abs(pg-TR.pg)<.001)bi.style.transform='scaleX('+pg.toFixed(3)+')';else requestAnimationFrame(function(){bi.style.transform='scaleX('+pg.toFixed(3)+')';});TR.pg=pg;}
  };
  if(tip.classList.contains('on')&&!RM){tip.classList.remove('on');var tk=TR.tok;setTimeout(function(){if(TR.tok===tk&&TR.open)swap();},170);}
  else swap();
}
/* Spotlight motion (user, 2026-12-15: "the animations could be better and smoother... the smoothest possible").
   The dim layer is ONE canvas: a full-screen fill with a rounded hole cut out, redrawn only while something moves. Nothing
   in the tour animates width, height, margin, box-shadow or border-radius any more, so no frame of the tour lays out or
   repaints the page (v2's CSS transitions on the hole's size repainted a 200vmax shadow every frame).
   The hole and the tip move on a real spring (iOS response .5, damping .86) that keeps its speed when a new step interrupts
   it. The spring runs on the OFFSET from the target, not the position: when the page scrolls or a sheet is dragged, the hole
   rides with the content 1:1 while the offset settles, so it never lags behind a scrolling element. */
var TRS={k:158,c:21.6};
function trSpr(o,v,dt){for(;dt>1e-6;){var h=Math.min(dt,1/240),a=-TRS.k*o-TRS.c*v;v+=a*h;o+=v*h;dt-=h;}return [o,v];}
var TRC=['x','y','w','h','r'];
function trRect(){
  var s=TR.st,vw=TR.vw||window.innerWidth,vh=TR.vh||window.innerHeight;
  if(!s)return null;
  if(s.hero||!TR.e||!TR.e.isConnected)return {x:vw/2,y:vh*.46,w:0,h:0,r:0};
  var r=TR.e.getBoundingClientRect(),L=r.left,T=r.top,R=r.right,B=r.bottom;
  var p=s.plus&&TR.done?s.plus(TR.e):null;
  if(p){var q=p.getBoundingClientRect();if(q.height>1){L=Math.min(L,q.left);R=Math.max(R,q.right);B=Math.max(B,q.bottom);}}
  if(TR.radE!==TR.e){TR.radE=TR.e;TR.rad=parseFloat(getComputedStyle(TR.e).borderTopLeftRadius)||0;}
  var pad=s.pad!=null?s.pad:6,rad=TR.rad;
  var h=B-T+pad*2;if(s.cap)h=Math.min(h,s.cap+pad*2);
  if(s.free){L=0;R=vw;pad=0;h=Math.max(0,Math.min(vh,B)-T);}
  var w=R-L+pad*2;
  return {x:L-pad,y:T-pad,w:w,h:h,r:Math.min(Math.max(rad+pad,s.pad!=null?0:18),h/2,w/2,28)};
}
function trSize(){   /* the canvas matches the screen at the phone's pixel density; the safe-area insets are read once */
  var root=document.getElementById('tour');if(!root)return;
  var cv=root.querySelector('.tq-dim'),d=Math.min(window.devicePixelRatio||1,3),vw=window.innerWidth,vh=window.innerHeight;
  TR.vw=vw;TR.vh=vh;TR.dpr=d;cv.width=Math.round(vw*d);cv.height=Math.round(vh*d);TR.ctx=cv.getContext('2d');
  var cs=getComputedStyle(document.documentElement);
  TR.sat=parseFloat(cs.getPropertyValue('--sat'))||0;TR.sab=parseFloat(cs.getPropertyValue('--sab'))||0;
  TR.drawn=null;TR.blk=null;TR.tipM=0;
}
function trRR(x,X,Y,W,H,r){r=Math.max(0,Math.min(r,W/2,H/2));x.moveTo(X+r,Y);x.arcTo(X+W,Y,X+W,Y+H,r);x.arcTo(X+W,Y+H,X,Y+H,r);x.arcTo(X,Y+H,X,Y,r);x.arcTo(X,Y,X+W,Y,r);x.closePath();}
function trDraw(c,a,rim){
  var x=TR.ctx,d=TR.dpr;if(!x)return;
  x.setTransform(1,0,0,1,0,0);x.clearRect(0,0,x.canvas.width,x.canvas.height);x.setTransform(d,0,0,d,0,0);
  x.beginPath();x.rect(0,0,TR.vw,TR.vh);
  var hole=c.w>.5&&c.h>.5;if(hole)trRR(x,c.x,c.y,c.w,c.h,c.r);
  x.fillStyle='rgba(0,0,0,'+a.toFixed(3)+')';x.fill('evenodd');
  if(hole&&rim>.004){x.beginPath();trRR(x,c.x-.5,c.y-.5,c.w+1,c.h+1,c.r+.5);x.lineWidth=1;x.strokeStyle='rgba(255,255,255,'+rim.toFixed(3)+')';x.stroke();}
}
var TR_DK=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)');
function trFrame(){
  var root=document.getElementById('tour');if(!root||!TR.st)return;
  if(!TR.ctx||TR.vw!==window.innerWidth||TR.vh!==window.innerHeight)trSize();
  var R=trRect();if(!R)return;
  var now=performance.now(),dt=TR.t0?Math.min(.05,(now-TR.t0)/1000):0;TR.t0=now;
  var key=TR.i+':'+(TR.done?1:0),j,c;
  /* a new step (or the "why" part of one) rebases: the hole keeps where it is and how fast it moves, and springs to the new target */
  if(key!==TR.key){
    TR.key=key;
    if(!TR.cur||RM){TR.off={x:0,y:0,w:0,h:0,r:0};TR.vel={x:0,y:0,w:0,h:0,r:0};}
    else TRC.forEach(function(k){TR.off[k]=TR.cur[k]-R[k];});
  }
  var rest=true;
  TRC.forEach(function(k){
    if(RM){TR.off[k]=0;TR.vel[k]=0;return;}
    var o=trSpr(TR.off[k],TR.vel[k],dt);TR.off[k]=o[0];TR.vel[k]=o[1];
    if(Math.abs(o[0])<.15&&Math.abs(o[1])<4){TR.off[k]=0;TR.vel[k]=0;}else rest=false;
  });
  c={x:R.x+TR.off.x,y:R.y+TR.off.y,w:Math.max(0,R.w+TR.off.w),h:Math.max(0,R.h+TR.off.h),r:Math.max(0,R.r+TR.off.r)};
  TR.cur=c;
  /* the dim level and the hairline rim ease between steps (the sheet step is lighter, the welcome and finish cards have no rim) */
  var dk=TR_DK&&TR_DK.matches,s=TR.st,aT=s.free?.18:dk?.7:.58,rT=(s.hero||s.free)?0:dk?.24:.55,f=RM?1:1-Math.exp(-dt*11);
  if(TR.a==null){TR.a=aT;TR.rim=rT;}
  TR.a+=(aT-TR.a)*f;TR.rim+=(rT-TR.rim)*f;if(Math.abs(aT-TR.a)<.002)TR.a=aT;if(Math.abs(rT-TR.rim)<.002)TR.rim=rT;
  var D=TR.drawn;
  if(!D||Math.abs(D.x-c.x)>.05||Math.abs(D.y-c.y)>.05||Math.abs(D.w-c.w)>.05||Math.abs(D.h-c.h)>.05||Math.abs(D.r-c.r)>.05||D.a!==TR.a||D.rim!==TR.rim){
    trDraw(c,TR.a,TR.rim);TR.drawn={x:c.x,y:c.y,w:c.w,h:c.h,r:c.r,a:TR.a,rim:TR.rim};
  }
  /* touch blockers sit around the TARGET (where the element really is), whole pixels, written only when they change */
  var vw=TR.vw,vh=TR.vh,bx=Math.round(R.x),by=Math.round(R.y),bw=Math.round(R.w),bh=Math.round(R.h),open=TR.tap||s.free?1:0,bk=bx+','+by+','+bw+','+bh+','+open;
  if(TR.blk!==bk){
    TR.blk=bk;var b=root.querySelectorAll('.tq-blk'),y2=by+bh,x2=bx+bw;
    var box=function(el,x,y,w,h){el.style.left=x+'px';el.style.top=y+'px';el.style.width=Math.max(0,w)+'px';el.style.height=Math.max(0,h)+'px';};
    box(b[0],0,0,vw,Math.max(0,by));
    /* the hole itself only takes touches on a tap step (and the sheet step): a Next step's element is for looking at, so a stray
       tap can't check off a to-do or keep a player by accident */
    if(open)box(b[4],0,0,0,0);else box(b[4],bx,by,bw,bh);box(b[2],0,y2,vw,vh-y2);box(b[3],0,by,Math.max(0,bx),bh);box(b[1],x2,by,vw-x2,bh);
  }
  /* the pulsing ring shows only once the hole has landed, and then rides with it */
  var ri=root.querySelector('.tq-ring'),ring=!!TR.tap&&rest;
  if(ring){var rk=c.x.toFixed(1)+','+c.y.toFixed(1)+','+c.w.toFixed(1)+','+c.h.toFixed(1);
    if(TR.rk!==rk){TR.rk=rk;ri.style.transform='translate3d('+c.x.toFixed(1)+'px,'+c.y.toFixed(1)+'px,0)';ri.style.width=c.w.toFixed(1)+'px';ri.style.height=c.h.toFixed(1)+'px';ri.style.borderRadius=c.r.toFixed(1)+'px';}}
  if(ring!==TR.ringOn){TR.ringOn=ring;ri.classList.toggle('rs',ring);}
  /* the tip: centered for the hero cards, else under the hole when it fits, above it when not; it springs with the hole */
  var tip=root.querySelector('.tq-tip');
  if(!TR.tipM){TR.tipM=1;TR.th=tip.offsetHeight;TR.tw2=tip.offsetWidth;}
  var th=TR.th,sat=TR.sat,y2t=R.y+R.h,top;
  if(s.hero)top=Math.round((vh-th)/2-vh*.03);
  else if(s.pos==='bottom')top=vh-th-Math.max(24,TR.sab+16);
  else if(vh-y2t-14>=th+20)top=y2t+14;
  else if(R.y-14-th>=sat+8)top=R.y-14-th;
  else top=vh-th-24;
  top=Math.max(sat+8,Math.min(vh-th-12,top));
  if(TR.tipKey!==TR.tipK||TR.tipY==null||RM){
    if(TR.tipY!=null&&!RM&&TR.tipKey!==TR.tipK)TR.tipO=TR.tipY-top;else{TR.tipO=0;TR.tipV=0;}
    TR.tipK=TR.tipKey;
  }else if(Math.abs(top-TR.tipT)>60)TR.tipO+=TR.tipT-top;   /* the tip flipping above/below the hole glides instead of jumping */
  TR.tipT=top;
  if(!RM){var to=trSpr(TR.tipO,TR.tipV||0,dt);TR.tipO=to[0];TR.tipV=to[1];if(Math.abs(to[0])<.15&&Math.abs(to[1])<4){TR.tipO=0;TR.tipV=0;}}
  TR.tipY=top+TR.tipO;
  var up=!s.hero&&top<R.y,tx=Math.round((vw-TR.tw2)/2),tk=tx+','+TR.tipY.toFixed(1);
  if(TR.tpk!==tk){TR.tpk=tk;tip.style.transform='translate3d('+tx+'px,'+TR.tipY.toFixed(1)+'px,0)';}
  if(up!==TR.up){TR.up=up;tip.classList.toggle('up',up);}
}
function trLoop(){if(!TR.open)return;TR.raf=requestAnimationFrame(trLoop);trFrame();}
function trTipClick(e){
  var lv=e.target.closest('[data-tqlv]');
  if(lv){if(lv.disabled)return;TR.lv=lv.getAttribute('data-tqlv');glcTick();
    $$('#tour .tq-opt').forEach(function(o){o.classList.toggle('on',o===lv);});
    var tap=document.querySelector('#tour .tq-ap');if(tap){tap.classList.toggle('on',TR.lv==='coach');setTimeout(trFrame,0);}
    $$('#tour .tq-pvi').forEach(function(o){o.classList.toggle('on',o.getAttribute('data-pv')===TR.lv);});return;}
  var hc=e.target.closest('[data-tqbr]');
  if(hc){TR.br.k=hc.getAttribute('data-tqbr');glcTick();$$('#tour .tq-chip').forEach(function(o){o.classList.toggle('on',o===hc);});
    var tl=document.querySelector('#tour .tq-time');if(tl){tl.classList.toggle('on',TR.br.k==='custom');trFrame();}return;}
  var b=e.target.closest('[data-tq]');if(!b)return;
  var k=b.getAttribute('data-tq'),s=TR.st;
  if(k==='skip'){tourClose();return;}
  if(k==='lvl'){if(TR.busy)return;TR.busy=1;var tsw=document.getElementById('tqAp');if(tsw)TR.ap=tsw.checked;
    var tl=TR.lv||'coach';hlSet(tl==='coach'&&TR.ap&&hlApShow()&&hlApCan()?'auto':tl);trGo(TR.i+1);return;}
  if(k==='noal'){if(TR.busy&&!TR.asking)return;TR.asking=0;TR.busy=1;trGo(TR.i+1);return;}   /* works even while an alerts ask hangs */
  if(k==='brief'){if(TR.busy)return;TR.busy=1;var tm=document.getElementById('tqTm'),hr=briefOf(TR.br.k,tm&&tm.value),ft=document.getElementById('tqAl'),tk0=TR.tok,i0=TR.i;
    var go=function(){briefSave(hr);var tk=TR.tok,i=TR.i;setTimeout(function(){if(TR.open&&TR.tok===tk&&TR.i===i)trGo(i+1);},RM?0:260);};
    if(cfgAlerts()==='On'){go();return;}
    /* an ask the phone never answers gives up after 10 s, so the step can't stay stuck */
    TR.asking=1;Promise.race([alertsAsk(),new Promise(function(r){setTimeout(function(){r(false);},10000);})]).then(function(ok){
      if(!TR.open||!TR.asking||TR.tok!==tk0||TR.i!==i0)return;TR.asking=0;if(ok){TR.al=1;go();return;}
      TR.busy=0;if(ft)ft.textContent=cfgAlerts()==='Blocked'?'Alerts are blocked. Turn them on in iPhone Settings, Notifications, Ryft.':'Alerts didn’t turn on. You can try again in Settings.';
      var b=document.querySelector('#tour [data-tq="brief"]');if(b)b.innerHTML='Next'+TR_ARW;});
    return;}
  if(k==='done'){if(UI.view!=='today')showTab('today');trTop();tourClose();return;}
  if(k==='next'){if(TR.busy)return;
    if(s&&s.next){TR.busy=1;s.next();trWait(s,TR.i);return;}
    trGo(TR.i+1);}
}
function trWait(s,i){   /* after a tap (or Next on the sheet step) wait for the app to react, then go on */
  var t0=performance.now(),tk=TR.tok;
  (function poll(){
    if(!TR.open||TR.tok!==tk||TR.i!==i)return;
    var ok=!s.done||s.done();
    if(!ok&&performance.now()-t0<2600){setTimeout(poll,60);return;}
    if(s.then&&!TR.done){TR.done=1;TR.busy=0;setTimeout(function(){if(TR.open&&TR.tok===tk&&TR.i===i)trTip(s,TR.e,true);},RM?0:380);return;}
    setTimeout(function(){if(TR.open&&TR.tok===tk&&TR.i===i)trGo(i+1);},s.free?120:RM?0:320);
  })();
}
document.addEventListener('click',function(e){
  if(!TR.open||!TR.st||!TR.tap||TR.busy||!TR.e)return;
  var t=e.target;if(!t||!TR.e.contains(t))return;
  /* on a move row, a tap on a player's name would open his card: open the row's reasons instead */
  if(TR.st.row&&t!==TR.e&&t.closest('a,button')&&TR.e.contains(t.closest('a,button'))){e.preventDefault();e.stopPropagation();TR.busy=1;TR.e.click();}
  TR.busy=1;TR.tap=false;
  var root=document.getElementById('tour');if(root){root.classList.remove('tapon');var tp=root.querySelector('.tq-tip');if(tp)tp.classList.remove('on');}
  trWait(TR.st,TR.i);
},true);
document.addEventListener('keydown',function(e){if(TR.open&&e.key==='Escape')tourClose();});
function trNudge(){
  var root=document.getElementById('tour');if(!root||RM)return;
  var tp=root.querySelector('.tq-tip');tp.classList.remove('nudge');void tp.offsetWidth;tp.classList.add('nudge');
  var ri=root.querySelector('.tq-ring');ri.classList.remove('ping');void ri.offsetWidth;ri.classList.add('ping');
}
function tourClose(){NAV.st=[];
  var el=document.getElementById('tour');tourMark();TR.open=false;TR.st=null;TR.e=null;TR.tok++;cancelAnimationFrame(TR.raf);
  document.documentElement.classList.remove('tour-on');
  if(!el)return;
  el.classList.remove('in');el.classList.add('out');
  setTimeout(function(){if(el.parentNode)el.parentNode.removeChild(el);},RM?0:420);
}
document.addEventListener('click',function(e){
  var g=e.target&&e.target.closest&&e.target.closest('[data-tdgo]');
  if(g){var sc=document.getElementById('tdSec');if(sc){var y=sc.getBoundingClientRect().top+(window.pageYOffset||0)-70;window.scrollTo({top:Math.max(0,y),behavior:'smooth'});}return;}
  var x=e.target&&e.target.closest&&e.target.closest('[data-nxx]');
  if(x){e.preventDefault();try{localStorage.setItem('fh_nx','off');}catch(_){}var r=x.closest('.nx');if(r&&r.parentNode)r.parentNode.removeChild(r);}
});
/* "Start here": for the first 7 days on a phone, the top of Today says what to do next (user, 2026-12-13: "one clear do this
   next at the top of Today for new users"). Counts the same To do list the section below shows; taps scroll to it. */
function tdNextOn(){
  try{
    if(localStorage.getItem('fh_nx')==='off')return false;
    var t=+localStorage.getItem('fh_first')||0,now=Date.now();
    if(!t){localStorage.setItem('fh_first',String(now));return true;}
    return now-t<7*864e5;
  }catch(e){return false;}
}
function tdNext(it,isToday,lk,dayWord){
  /* Only when there is something to do: a card saying "nothing to do" is clutter above the matchup (user, 2026-12-13,
     "this sits awkwardly above the matchup"). Under the matchup; taps scroll to the To do list.
     Says WHAT to do, not a count (user, 2026-12-15, "2 things to do by 7 PM tomorrow": "so generic and small"):
     a bold line naming the moves ("Add Fiala, start Borgen", or "Add Fiala + 2 more" when that would not fit),
     the deadline on a muted line under it, and a filled tile so it reads as the one thing to act on.
     Never cut off with "..." (user, 2026-12-15: it made it look cluttered). */
  var n=it.length;
  if(!n||!tdNextOn())return '';
  var lc=function(t){return t.charAt(0).toLowerCase()+t.slice(1);};
  var t=n===2&&(it[0]+it[1]).length<=24?it[0]+', '+lc(it[1]):it[0]+(n>1?' + '+(n-1)+' more':'');
  var when=lk?'By '+etTime(lk).replace(':00','')+(isToday?' today':' '+String(dayWord).replace(/^Tomorrow/,'tomorrow')):'';
  var ic='<span class="nx-ic"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 7.5l1.6 1.6 3-3M4.5 15.5l1.6 1.6 3-3M12.5 8h7M12.5 16h7"/></svg></span>';
  return '<div class="sec nx"><div class="grp"><button type="button" class="row" data-tdgo="1">'+ic
    +'<div class="row-m"><div class="row-t nx-t">'+esc(t)+'</div>'+(when?'<div class="row-s">'+esc(when)+'</div>':'')+'</div></button>'
    +'<button type="button" class="nx-x" data-nxx="1" aria-label="Hide">&times;</button></div></div>';
}

/* ---------- Settings (user, 2026-12-10 10:51 PM ET: "adding a settings section could be cool, where they can view their
   account, change settings, stuff like that"). One sheet, opened from the person button at the left of the nav bar: account,
   alerts, display, and the help pages that used to be League > Help (one fewer tab). An iOS grouped list; the two help
   pages push in from the right inside the sheet with a Back chevron, like iOS Settings. ---------- */
var CFG_TERMS=[['Projected pts/game','What we expect a player to score per game from here on: his season, recent form, line and power-play role, and luck all blended. Goalies are per start.'],
  ['Games left','Games his NHL team still plays in this Monday-to-Sunday matchup (days that have started do not count).'],
  ['Line 1 / Pair 2 / PP1','His current even-strength line (forwards) or pair (defense), and power-play unit, from DailyFaceoff.com.'],
  ['UTIL','The one lineup spot that takes any forward or defenseman.'],
  ['Moves','Every move on the Game plan is one to make. It is there only when it adds at least 1 point this week after anything it costs you later (0.5 in the last 3 days, since unused moves don\'t carry over). Only games that fit in your lineup count. The plan uses your league\'s own weekly move limit and your open IR spots.'],
  ['Keep','Tap Keep on any suggested drop and that player is never suggested as a drop for the rest of the matchup week. The plan picks the next best drop instead.'],
  ['Track record','Each suggested move is scored after its games. A move you made counts what the added player scored in your lineup minus what the dropped player scored after he left. A move you skipped shows what the two players scored from that day to the end of the week.'],
  ['Long-term cost','What a stream costs you after this week. It compares the two players per game with hot and cold streaks taken out, over their teams\' games in the next 3 weeks, and counts more when the player you drop is widely rostered (someone will likely claim him). No / Small / Real is shown on every move and in Try a swap. Every move\'s gain already has it taken off.'],
  ['League type','Settings, League type. In a keeper or dynasty league the app also looks at the next seasons, from age and draft pick: the players you would keep are never suggested as stream drops, dropping anyone else also counts what he is worth later, and the Trade lab weighs the long run. Redraft leagues look at this season only.'],
  ['Easy / hard opponent','How good the other NHL team is (from the standings). Easy opponents give a small boost.'],
  ['Power','On League > Standings: teams ranked by what their best lineup should score a week over the next 4 weeks.'],
  ['G vs xG','Goals minus expected goals (MoneyPuck.com). Above zero means he is finishing above what his chances deserve and may cool off; below zero means he is due to score more.'],
  ['Do it in ESPN','Some suggestions have a button that makes the change in ESPN for you, after you confirm. Nothing changes in ESPN without that tap.'],
  ['Win chance','From both teams\' best daily lineups for the rest of the matchup. Hockey is swingy, so treat it as a lean.']];
var CFG={me:null,auth:false,ap:null,ref:{}};
/* Settings looks like the current iOS Settings app (user, 2026-12-10: "revamp the whole settings menu while we are at it",
   with Connect ESPN that "looks antiquated"): a colored symbol tile on every row, a big account card, Sign out at the
   bottom on its own. Tiles are SF-style line glyphs, white on the tile color. */
var CFG_G=function(d,f){return '<svg viewBox="0 0 24 24" fill="'+(f?'currentColor':'none')+'" stroke="'+(f?'none':'currentColor')+'" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+d+'</svg>';};
var CFG_IC={
  plus:['#34c759',CFG_G('<path d="M12 5.5v13M5.5 12h13"/>')],
  lineup:['#34c759',CFG_G('<path d="M5 12a7 7 0 0 1 12-5l2 2M19 12a7 7 0 0 1-12 5l-2-2M19 4v5h-5M5 20v-5h5"/>')],
  auto:['#5856d6',CFG_G('<path d="M12 3.5l1.9 4.6 4.6 1.9-4.6 1.9L12 16.5l-1.9-4.6L5.5 10l4.6-1.9z" fill="currentColor" stroke="none"/><path d="M18.5 15.5l.8 1.9 1.9.8-1.9.8-.8 1.9-.8-1.9-1.9-.8 1.9-.8z" fill="currentColor" stroke="none"/>')],
  chat:['#30b0c7',CFG_G('<path d="M4.5 6.5A2 2 0 0 1 6.5 4.5h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H10l-4.5 3.5V16.5h0a1 1 0 0 1-1-1z"/><path d="M8.5 9.5h7M8.5 12.5h4.5"/>')],
  friends:['#007aff',CFG_G('<circle cx="9" cy="8.5" r="3"/><path d="M3.5 19c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5"/><circle cx="16.5" cy="9" r="2.4"/><path d="M16.5 14c2.1 0 3.6 1.2 4 3.8"/>')],
  gift:['#ff2d55',CFG_G('<rect x="4" y="9" width="16" height="11" rx="1.5"/><path d="M3 9h18M12 9v11M12 9c-1.5-3.5-5.5-4-5.5-1.5S10 9 12 9zm0 0c1.5-3.5 5.5-4 5.5-1.5S14 9 12 9z"/>')],
  door:['#ff9500',CFG_G('<path d="M14 4H6.5A1.5 1.5 0 0 0 5 5.5v13A1.5 1.5 0 0 0 6.5 20H14"/><path d="M10 12h10M17 8.5l3.5 3.5-3.5 3.5"/>')],
  live:['#1463ff',CFG_G('<rect x="6.5" y="2.5" width="11" height="19" rx="3"/><rect x="9.5" y="5" width="5" height="2" rx="1" fill="currentColor" stroke="none"/><path d="M9.5 15.5h5"/>')],
  bell:['#ff3b30',CFG_G('<path d="M12 3.5a5.5 5.5 0 0 0-5.5 5.5v3.8L5 16h14l-1.5-3.2V9A5.5 5.5 0 0 0 12 3.5z" fill="currentColor" stroke="none"/><path d="M10 18.5a2 2 0 0 0 4 0" />')],
  photo:['#007aff',CFG_G('<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6" fill="currentColor"/><path d="M4 17l5-4.5 3.5 3 3-2.5 4.5 4"/>')],
  tour:['#007aff',CFG_G('<path d="M12 3.5l2.2 5.3 5.8.5-4.4 3.8 1.4 5.6L12 15.6l-5 3.1 1.4-5.6L4 9.3l5.8-.5z"/>')],
  play:['#30b0c7',CFG_G('<circle cx="12" cy="12" r="8.5"/><path d="M10.2 8.6l5 3.4-5 3.4z" fill="currentColor" stroke="none"/>')],
  book:['#8e8e93',CFG_G('<path d="M12 6.5C10 5 7 4.5 4 5v13.5c3-.5 6 0 8 1.5 2-1.5 5-2 8-1.5V5c-3-.5-6 0-8 1.5zM12 6.5V20"/>')],
  hour:['#ff9500',CFG_G('<path d="M7 3.5h10M7 20.5h10M8 3.5c0 4.5 8 4.5 8 8.5s-8 4-8 8.5M16 3.5c0 4.5-8 4.5-8 8.5"/>')],
  up:['#34c759',CFG_G('<path d="M12 19V5M6 11l6-6 6 6"/>')],
  clock:['#ff9500',CFG_G('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>')],
  rival:['#ff3b30',CFG_G('<path d="M5 19l9.5-9.5M14.5 6.5l3 3M4 4l3 1 12 12 1 3-3-1L5 7z"/>')],
  pulse:['#34c759',CFG_G('<path d="M3 12h4l2.5-6 5 12 2.5-6h4"/>')],
  palette:['#1a8cff',CFG_G('<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 0 0 17z" fill="currentColor"/>')],
  appicon:['#2c2c2e',CFG_G('<rect x="4.5" y="4.5" width="15" height="15" rx="4"/><path d="M9 15.5l3-7 3 7"/>')],
  moon:['#5856d6',CFG_G('<path d="M19 14.5A7.5 7.5 0 0 1 9.5 5a7.5 7.5 0 1 0 9.5 9.5z" fill="currentColor"/>')],
  espn:['#d9241a','<b>E</b>'],yahoo:['#6a2ee0','<b>Y</b>']};
function cfgIc(k,bg){var c=CFG_IC[k];return '<span class="st-ic'+(k==='espn'||k==='yahoo'?' st-own':'')+'" style="background:'+(bg||(c?c[0]:'#8e8e93'))+'">'+(c?c[1]:'<b>'+esc(k)+'</b>')+'</span>';}
function cfgHue(s){var h=0;String(s||'').split('').forEach(function(c){h=(h*31+c.charCodeAt(0))%360;});return 'linear-gradient(160deg,hsl('+h+' 70% 58%),hsl('+((h+20)%360)+' 75% 42%))';}
function cfgRow(t,right,o){o=o||{};
  return '<'+(o.tag||'div')+' class="row st-r'+(o.ic?' st-hi':'')+(o.cls?' '+o.cls:'')+'"'+(o.attr||'')+(o.tag==='button'?' type="button"':'')+'>'+(o.ic||'')+'<div class="row-m"><div class="row-t">'+t+'</div>'
    +(o.sub?'<div class="row-s">'+o.sub+'</div>':'')+'</div>'+(right||'')+(o.go?'<span class="st-ch">'+SF.chev+'</span>':'')+'</'+(o.tag||'div')+'>';}
function cfgSec(h,rows,foot){return '<div class="sec st-sec">'+(h?'<div class="st-h">'+h+'</div>':'')+'<div class="grp">'+rows+'</div>'+(foot?'<div class="st-f">'+foot+'</div>':'')+'</div>';}
function cfgHealth(){var H=D.health||{};return {ok:['good','All data loaded'],warn:['warn','Some data is missing or old'],bad:['bad','Important data is missing']}[H.level||'ok'];}
function cfgAlerts(){
  if(NATIVE)return {granted:'On',denied:'Blocked'}[RYFT.push.last]||'Off';
  if(!(('serviceWorker' in navigator)&&('PushManager' in window)&&('Notification' in window)))return 'Not set up';
  return {granted:'On',denied:'Blocked',default:'Off'}[Notification.permission]||'Off';
}
/* League type (keeper and dynasty leagues, dynasty.py): read from the league, or set here when it can't be read */
var LK_N={auto:'Automatic',redraft:'Redraft',keeper:'Keeper',dynasty:'Dynasty'};
function lkRules(){return (D.rules&&D.rules.dyn)||{kind:'redraft',read:'redraft'};}
function lkNow(){var R=lkRules();return CFG.lk&&CFG.lk!=='auto'?CFG.lk:(CFG.lk==='auto'?(R.read||'redraft'):(R.kind||'redraft'));}
function lkName(k){var R=lkRules();return (LK_N[k]||'Redraft')+(k==='keeper'&&R.keepers&&k===R.kind?' ('+R.keepers+')':'');}
/* The account card at the top of Settings (2026-12-16, Jack: "revamp settings the same way", after the premium sign-in
   look): you, your team and league, and three numbers of your season in the score type. Keeps .st-acct (cfgRepaint). */
function cfgRank(){
  var P=D.playoffs||{},sd=P.seeds||{},T=(D.teams||[]).slice(),me=apMe();if(!me||T.length<2)return null;
  var bySeed=T.every(function(t){return sd[t.id];});
  T.sort(function(a,b){return bySeed?sd[a.id]-sd[b.id]:((b.w-a.w)||(b.pf-a.pf));});
  return T.indexOf(me)+1;
}
function cfgOrd(n){var s=['th','st','nd','rd'],v=n%100;return n+(s[(v-20)%10]||s[v]||s[0]);}
function cfgHero(u,name,tn){
  var me=apMe(),rk=cfgRank(),P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null,st=[];
  if(D.rec)st.push([esc(D.rec),'Record']);
  if(rk)st.push([cfgOrd(rk),'of '+D.teams.length]);
  if(P&&P.moves_left!=null&&!P.unlimited)st.push([P.moves_left,P.moves_left===1?'Move left':'Moves left']);
  else if(me&&me.pf!=null)st.push([f(me.pf,0),'Points for']);
  var sub=(u?[tn,D.league]:[D.league]).filter(Boolean).map(esc).join(' &middot; ');
  /* your team's one color (teamHue) lights the card's corner and rings the avatar (2026-12-18, Jack picked "Ryft Blue") */
  var hu=me?teamHue(me):null,tm=hu==null?'':' style="--tm:hsl('+hu+' 78% 50%);--tm2:hsl('+((hu+18)%360)+' 90% 60%)"';
  return '<div class="sec st-sec"><div class="st-hero st-acct'+(hu==null?'':' st-tm')+'"'+tm+'><div class="st-id"><span class="st-av"><span'+(hu==null?' style="background:'+cfgHue(name)+'"':'')+'>'+esc(initials(name))+'</span></span>'
    +'<div class="row-m"><div class="row-t">'+esc(name)+'</div>'+(sub?'<div class="row-s">'+sub+'</div>':'')+(u&&u.operator?'<span class="st-chip">League owner</span>':'')+'</div></div>'
    +(st.length?'<div class="st-nums">'+st.map(function(x){return '<div><b>'+x[0]+'</b><span>'+esc(x[1])+'</span></div>';}).join('')+'</div>':'')+'</div></div>';
}
/* Your assistant (2026-12-18, Jack picked "Ryft Blue" for the Settings revamp): one Ryft card under your card. Ryft's mark,
   a line in its own voice for the level you're on, and the three help levels as tiles (one tap switches; Autopilot is the
   same switch as before, through hlSet). Rival and the tour sit inside the same card. */
var CFG_LV={scout:['You call it','No picks anywhere. Today, Moves and the Trade lab lead with the numbers, and every call is yours.'],
  coach:['I suggest, you decide','I build your week and flag every move worth making. You make the calls.'],
  auto:['I suggest, you decide','I build your week, flag every move worth making and set your lineup each game day. Adds and drops still wait for you.']};
function cfgRyft(){
  var ap=CFG.ap,cl=hlLevel(),rv=pzRivalTeam(),foot='',lt='';
  if(ap&&ap.last){var lr=ap.last,at=String(lr.at||''),d0=at.slice(0,10),tm=at.slice(11,16),hh=+tm.slice(0,2);
    lt=(d0===etToday()?'Today':esc(d0.slice(5).replace('-','/')))+' '+((hh%12)||12)+tm.slice(2)+(hh<12?' AM':' PM')+': '+esc(lr.ok?(lr.what||'Lineup set'):'ESPN didn’t take it ('+(lr.error||'no reason given')+')')+'.';}
  if(ap&&!ap.can&&ap.why&&!ap.soon)foot=esc(ap.why);
  if(cl==='auto'&&lt)foot+=(foot?'<br>':'')+'Last lineup '+lt.replace(/^Today/,'today')+'';
  if(CFG.lvErr)foot+=(foot?' ':'')+'<span class="st-red">'+esc(CFG.lvErr)+'</span>';
  var say=(cl==='auto'&&ap&&ap.last&&!ap.last.ok)?'ESPN didn’t take today’s lineup. I’ll try again before the next game; check it in ESPN if it’s close.':CFG_LV[cl][1];
  var sty=hlStyle(cl),sc=sty==='scout';
  /* the lineup switch lives inside Coach (2026-12-19, "Scout and Coach"); only where it works, never shown grayed out
     to another league; a friend who hasn't linked ESPN sees it off with the reason */
  var apRow=!sc&&hlApShow()?'<label class="row st-r st-hi st-ap">'+cfgIc('lineup')+'<div class="row-m"><div class="row-t">Set my lineup for me</div><div class="row-s">'
      +esc(ap.can?'Before puck drop each game day. Adds and drops still wait for you.':(ap.why||'Not available on this team yet.'))+'</div></div>'
      +'<input type="checkbox" id="apSw"'+(cl==='auto'?' checked':'')+(ap.can||cl==='auto'?'':' disabled')+'></label>':'';
  return '<div class="sec st-sec"><div class="st-h">How you play</div><div class="grp st-ry'+(sc?' st-sc':'')+'"><div class="st-ryh">'
    +(sc?'<span class="rr-ic st-scic">'+SF_LV.scout+'</span><div class="row-m"><div class="row-t">Scout</div><div class="row-s">Every number. Every call yours.</div></div>'
      :'<span class="rr-ic">'+RR_IC+'</span><div class="row-m"><div class="row-t">Coach</div><div class="row-s">Ryft, your assistant</div></div>')+'</div>'
    +'<p class="st-say">'+esc(say)+'</p>'
    +'<div class="st-lv two" role="radiogroup" aria-label="How you play">'+hlOpts().map(function(o){var on=sty===o[0];
      return '<button type="button" role="radio" aria-checked="'+on+'" class="'+(on?'on':'')+(o[0]==='scout'?' sc':'')+'" data-lv="'+o[0]+'"><b>'+esc(o[1])+'</b><span>'+esc(CFG_LV[o[0]][0])+'</span></button>';}).join('')+'</div>'
    +apRow
    +((D.teams||[]).length>2?cfgRow('Rival','<span class="st-v">'+esc(rv?rv.name:'None')+'</span>',{tag:'button',attr:' data-set="rival"',go:1,ic:cfgIc('rival')}):'')
    +cfgRow('Take the tour','',{tag:'button',attr:' data-set="tour"',go:1,ic:cfgIc('play')})
    +'</div>'+(foot?'<div class="st-f">'+foot+'</div>':'')+'</div>';
}
/* Accent: the colors right in the row (tap one to switch), the row opens the full list with the NHL team colors */
function cfgAccRow(){
  var sw=AP_ACC.map(function(a){return a[0];});if(AP.acc==='nhl')sw=['nhl'].concat(sw.slice(0,3));
  return '<div class="row st-r st-hi st-acc">'+cfgIc('palette')+'<button type="button" class="row-m" data-set="acc"><div class="row-t">Accent</div></button>'
    +'<span class="st-sws">'+sw.map(function(k){var on=AP.acc===k,c=k==='nhl'?apColor('nhl',AP.nhl):apColor(k);
      return '<button type="button" class="st-sw'+(on?' on':'')+'" aria-pressed="'+on+'" aria-label="'+esc(k==='nhl'?apName():(AP_ACC.filter(function(a){return a[0]===k;})[0]||[,''])[1])+'"'
        +(k==='nhl'?' data-nhl="'+esc(AP.nhl)+'"':' data-acc="'+k+'"')+'><i style="background:'+apSwatch(c)+'"></i></button>';}).join('')+'</span>'
    +'<button type="button" class="st-ch" data-set="acc" aria-label="All accent colors">'+SF.chev+'</button></div>';
}
/* Live Activity (user, 2026-12-18: "we need something in settings for turning on live activities"). iPhone app only.
   One switch, a status line that reads tonight (starts at, on your Lock Screen now, done), Start now when your games are
   on and nothing is showing, and a way into iPhone Settings when iOS has it turned off. Server: liveact.status/set_on. */
function lvPhone(){   /* iPhone's side: allowed in iPhone Settings, and how many are showing (null on builds before 10) */
  var R=window.RYFT&&RYFT.lact,P=window.Capacitor&&Capacitor.Plugins&&Capacitor.Plugins.RyftNative;
  var st=R?R.status():(P&&P.liveStatus?P.liveStatus():Promise.reject(new Error('old build')));
  return Promise.resolve(st).then(function(j){return j||null;}).catch(function(){return null;});
}
function lvLoad(){
  if(!NATIVE)return;
  fetch('/api/live',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j||JSON.stringify(j)===JSON.stringify(CFG.lv))return;CFG.lv=j;cfgRepaint();}).catch(function(){});
  lvPhone().then(function(p){if(JSON.stringify(p)===JSON.stringify(CFG.lvp))return;CFG.lvp=p;cfgRepaint();});
}
function lvLine(){
  var L=CFG.lv,P=CFG.lvp;
  if(!L)return '';
  if(P&&P.enabled===false)return '<span class="st-red">Off in iPhone Settings</span>';
  if(!L.on)return 'Off';
  if(P&&P.running>0)return '<span class="st-live"><i></i>On your Lock Screen</span>';
  return {setup:'Finishes setting up next time you open Ryft',none:'None of your players tonight',done:'Tonight’s games are done',
    soon:'Starts at '+esc(etTime(L.at)),live:'Your games are on'}[L.state]||'';
}
function cfgLive(){
  if(!NATIVE)return '';
  var M0=D.matchup||{};if(M0.cats||M0.solo||(D.sb&&D.sb.cat))return '';   /* the live matchup is points-only for now */
  var L=CFG.lv||{on:true},P=CFG.lvp,off=P&&P.enabled===false;
  var rows='<label class="row st-r st-hi">'+cfgIc('live')+'<div class="row-m"><div class="row-t">Live scores</div><div class="row-s" id="lvLine">'+lvLine()+'</div></div>'
    +'<input type="checkbox" id="lvSw"'+(L.on&&!off?' checked':'')+(off?' disabled':'')+'></label>';
  if(off)rows+=cfgRow('<span class="st-blue">Turn on in iPhone Settings</span>','',{tag:'button',attr:' data-set="lvios"',cls:'st-ind'});
  else if(L.on&&L.state==='live'&&P&&P.running===0)
    rows+=cfgRow('<span class="st-blue">'+(CFG.lvGo?'Starting…':'Start now')+'</span>','',{tag:'button',attr:' data-set="lvnow"',cls:'st-ind'});
  var foot=CFG.lvErr?'<span class="st-red">'+esc(CFG.lvErr)+'</span>'
    :(off?'iPhone Settings, Apps, Ryft, then turn on Live Activities.'
      :'Your matchup on the Lock Screen and in the Dynamic Island, from 10 minutes before your first puck until your last game ends. A goal lights up your screen.');
  return cfgSec('Live Activity',rows,foot);
}
function cfgHtml(){
  var me=null;(D.teams||[]).forEach(function(t){if(t.me)me=t;});
  var u=CFG.me,tn=(me?me.name:D.me)||'',name=u?(u.first||u.name):tn;
  var h='<div class="mhead"><div class="pc-id"><b>Settings</b></div><button class="x" id="mx">&times;</button></div><div class="st">';
  h+=cfgHero(u,name,tn);
  if(!u&&CFG.auth)h+=cfgSec('',cfgRow('<span class="st-blue">Sign in</span>','',{tag:'button',attr:' data-set="in"'}));
  h+=cfgRyft();
  if(u&&u.teams)h+=cfgTeams(u.teams);
  h+=cfgSec('Appearance',cfgAccRow()
    +cfgRow('App icon','<span class="st-v">'+esc((ALT_ICONS.filter(function(i){return i[0]===AP.icon;})[0]||ALT_ICONS[0])[1])+'</span><img class="st-aic" src="'+apIconSrc(AP.icon)+'" alt="">',{tag:'button',attr:' data-set="icon"',go:1,ic:cfgIc('appicon')})
    +'<div class="row st-r st-hi st-look">'+cfgIc('moon')+'<div class="row-m"><div class="row-t">Look</div></div>'+apLookSeg()+'</div>'
    +'<label class="row st-r st-hi">'+cfgIc('photo')+'<div class="row-m"><div class="row-t">Player photos</div></div><input type="checkbox" id="phSw"'+(UI.photos?' checked':'')+'></label>');
  /* Ryft Control (user, 2026-12-16): the owner's at-a-glance status page, a full page at /admin/control */
  if(u&&u.operator)h+=cfgSec('',cfgRow('Ryft Control','',{tag:'button',attr:' data-go="/admin/control" data-ret="main"',go:1,ic:cfgIc('pulse','#0b0d0e'),sub:'App status and connected services'}));
  if(u&&u.operator){var SU=u.signups||{};
    h+=cfgSec('Friends',cfgRow('Friends',CFG.users?'<span class="st-v">'+CFG.users.length+'</span>':'',{tag:'button',attr:' data-set="users"',go:1,ic:cfgIc('friends')})
    +cfgRow('Refer a friend','',{tag:'button',attr:' data-set="refer"',go:1,ic:cfgIc('gift')})
    +'<label class="row st-r st-hi">'+cfgIc('door')+'<div class="row-m"><div class="row-t">Open sign-ups</div></div><input type="checkbox" id="suSw"'+(SU.open?' checked':'')+(SU.auth?'':' disabled')+'></label>',
    (CFG.suErr?'<span class="st-red">'+esc(CFG.suErr)+'</span> ':'')+(!SU.auth?'Open sign-ups need required sign-in turned on first.':SU.open
      ?'Anyone can make an account and connect their own ESPN or Yahoo league. '+(SU.used||0)+' of '+(SU.cap||0)+' spots used.'
      :'Off: only people you invite can join. On: anyone can sign up with their own league. Yours stays invite-only.'));}
  var al=cfgAlerts();
  var pr=CFG.apr;
  h+=cfgSec('Alerts',(al==='Off'   /* Off: the row itself turns them on (user, 2026-12-18: "What do I do") */
      ?cfgRow('Alerts on this phone','<span class="st-blue" id="stAlOn">'+(CFG.alAsk?esc(CFG.alAsk):'Turn on')+'</span>',{tag:'button',attr:' data-set="alon"',ic:cfgIc('bell')})
      :cfgRow('Alerts on this phone','<span class="st-v">'+esc(al)+'</span>',{ic:cfgIc('bell')}))
    +(al==='On'&&pr&&pr.hour!=null?cfgRow('Daily brief','<span class="st-v">'+esc(briefLbl(pr))+'</span>',{tag:'button',attr:' data-set="dhour"',go:1,ic:cfgIc('clock')}):'')
    +(al==='On'&&pr?'<label class="row st-r st-hi">'+cfgIc('up')+'<div class="row-m"><div class="row-t">Line promotions</div></div><input type="checkbox" id="prSw"'+(pr.promo?' checked':'')+'></label>':'')
    +(al==='On'?cfgRow('<span class="st-blue">Send a test alert</span>','<span class="st-v" id="stTest"></span>',{tag:'button',attr:' data-set="test"',cls:'st-ind'}):''),
    al==='Blocked'?'Turn them back on in iPhone Settings, Notifications, Ryft.':(al==='Off'?'Tap Turn on, then Allow.':(al==='Not set up'?'Add the app to your Home Screen (Share, Add to Home Screen) and open it from there to get alerts.'
      :(pr?(pr.daily&&pr.daily.state==='missed'?'<span class="st-red">Today’s update didn’t go out: '+esc(pr.daily.why||'unknown')+'.</span> ':'')+'Line promotions: one alert when a good free agent moves up to a top-six line or the first power-play unit, so you can take a look. At most one a day.'+(CFG.prErr?' <span class="st-red">'+esc(CFG.prErr)+'</span>':''):''))));
  h+=cfgLive();
  h+=cfgSec('League',cfgRow('League type','<span class="st-v">'+esc(lkName(lkNow()))+'</span>',{tag:'button',attr:' data-set="kind"',go:1,ic:cfgIc('hour')}),
    lkNow()==='redraft'?'':'The app also looks at the next seasons for this league.');
  var lv=cfgHealth();
  h+=cfgSec('Help',(u&&!u.operator?cfgRow('Send feedback','',{tag:'button',attr:' data-set="fb"',go:1,ic:cfgIc('chat'),sub:'Bugs, ideas, anything rough'}):'')
    +cfgRow('What the terms mean','',{tag:'button',attr:' data-set="terms"',go:1,ic:cfgIc('book')})
    +cfgRow('Data health','<span class="st-v">'+(lv[0]==='good'?'All good':lv[0]==='warn'?'Some missing':'Missing')+'</span>',{tag:'button',attr:' data-set="health"',go:1,ic:cfgIc('pulse')}));
  if(u)h+=cfgSec('',cfgRow('Sign Out','',{tag:'button',attr:' data-set="out"',cls:'st-out'}));
  /* Delete Account (App Store rule 5.1.1: an app with accounts lets you delete yours in the app). Never the owner's. */
  if(u&&!u.operator)h+=cfgSec('',cfgRow(CFG.del?'Tap again to delete your account':'Delete Account','',{tag:'button',attr:' data-set="del"',cls:'st-out'}),
    CFG.delErr?'<span class="st-red">'+esc(CFG.delErr)+'</span>':'Deletes your Ryft account, its ESPN and Yahoo sign-ins and its alerts. Nothing changes in your ESPN or Yahoo team.');
  h+='<div class="st-brand"><img data-appic="1" src="'+apIconSrc(AP.icon)+'" alt=""><b>RYFT</b><span>Updated '+esc(D.updated)+'</span></div>';
  return h+'</div>';
}
/* Your teams (user, 2026-12-10: "being able to link multiple teams as many people have more than 1 team"; "as easy as
   possible"). One tap switches the whole app, on every phone you're signed in on; Add a team connects another league. */
var CFG_PF={espn:'ESPN',yahoo:'Yahoo',fantrax:'Fantrax'};
function cfgTeams(T){
  return cfgSec('Your teams',T.map(function(t){
    var sub=[t.league,CFG_PF[t.platform]||t.platform,t.why?'Can’t read it yet':(t.ready?'':'Getting it ready')].filter(Boolean).map(esc).join(' &middot; ');
    return cfgRow(esc(t.name),t.active?'<span class="st-ok"><svg viewBox="0 0 28 28"><path class="s" d="M7 14.6l4.6 4.6L21.2 9.2"/></svg></span>':(CFG.sw===t.key?'<span class="st-v">…</span>':''),{tag:'button',attr:' data-team="'+esc(t.key)+'"',sub:sub,ic:'<span class="st-ic st-own" style="background:'+cfgHue(t.name)+'"><b>'+esc(initials(t.name))+'</b></span>'});
  }).join('')+cfgRow('<span class="st-blue">Add a team</span>','',{tag:'button',attr:' data-set="add"',go:1,ic:cfgIc('plus')}),
  CFG.swErr?'<span class="st-red">'+esc(CFG.swErr)+'</span>':(T.length>1?'Tap a team to switch. Alerts follow the team you’re looking at.':''));
}
/* ---------- Appearance (2026-12-16, Jack approved the mockups in /mnt/project-files/screens/personalize/: "I also want to
   make the app feel more personalized"). Saved on this phone (fh_look): an accent color, a Home Screen icon and Light /
   Dark / Automatic. The accent only re-tints the identity accents (--tint, --grad, --glow and the page glow); team colors,
   scores and the green/red of good/bad numbers and badges never change. Teams use their real main color, red and green
   included (user, 2026-12-16: "too many teams are grey... dallas should be green, canes red"). */
var AP={acc:'ice',nhl:'',icon:'ice',look:'auto'};
var AP_ACC=[['ice','Ice'],['team','Your team'],['gold','Gold','#f29a00'],['graphite','Graphite','#6d7686']];
var NHL_ACC=[['ANA','Anaheim Ducks','#F47A38'],['BOS','Boston Bruins','#FFB81C'],['BUF','Buffalo Sabres','#003087'],['CGY','Calgary Flames','#C8102E'],
  ['CAR','Carolina Hurricanes','#CE1126'],['CHI','Chicago Blackhawks','#CF0A2C'],['COL','Colorado Avalanche','#6F263D'],['CBJ','Columbus Blue Jackets','#002654'],
  ['DAL','Dallas Stars','#006847'],['DET','Detroit Red Wings','#CE1126'],['EDM','Edmonton Oilers','#FF4C00'],['FLA','Florida Panthers','#C8102E'],
  ['LAK','Los Angeles Kings','#A2AAAD'],['MIN','Minnesota Wild','#154734'],['MTL','Montréal Canadiens','#AF1E2D'],['NSH','Nashville Predators','#FFB81C'],
  ['NJD','New Jersey Devils','#CE1126'],['NYI','New York Islanders','#00539B'],['NYR','New York Rangers','#0038A8'],['OTT','Ottawa Senators','#DA1A32'],
  ['PHI','Philadelphia Flyers','#F74902'],['PIT','Pittsburgh Penguins','#FCB514'],['SJS','San Jose Sharks','#006D75'],['SEA','Seattle Kraken','#68A2B9'],
  ['STL','St. Louis Blues','#002F87'],['TBL','Tampa Bay Lightning','#002868'],['TOR','Toronto Maple Leafs','#00205B'],['UTA','Utah Mammoth','#6CACE4'],
  ['VAN','Vancouver Canucks','#00205B'],['VGK','Vegas Golden Knights','#B4975A'],['WSH','Washington Capitals','#C8102E'],['WPG','Winnipeg Jets','#004C97']];
var ALT_ICONS=[['ice','Ice','apple-touch-icon-v5.png'],['midnight','Midnight','icon-midnight-180.png'],['light','Light','icon-light-180.png'],
  ['chrome','Chrome','icon-chrome-180.png'],['gold','Gold','icon-gold-180.png']];
var AP_LOOK=[['auto','Automatic'],['light','Light'],['dark','Dark']];
function apLoad(){
  try{var j=JSON.parse(localStorage.getItem('fh_look')||'{}');['acc','nhl','icon','look'].forEach(function(k){if(typeof j[k]==='string')AP[k]=j[k];});}catch(e){}
  /* ?look=acc.nhl.icon.look: the link Settings copies so Safari (which keeps its own storage) adds the icon you picked */
  try{var q=new URLSearchParams(location.search).get('look');
    if(q){var p=q.split('.');AP.acc=p[0]||'ice';AP.nhl=p[1]||'';AP.icon=p[2]||'ice';AP.look=p[3]||'auto';apSave();
      var u=new URL(location.href);u.searchParams.delete('look');history.replaceState(history.state,'',u.pathname+u.search+u.hash);}}catch(e){}
}
function apSave(){try{localStorage.setItem('fh_look',JSON.stringify(AP));}catch(e){}}
function apHsl(hex){
  var n=parseInt(hex.slice(1),16),r=(n>>16&255)/255,g=(n>>8&255)/255,b=(n&255)/255,mx=Math.max(r,g,b),mn=Math.min(r,g,b),l=(mx+mn)/2,h=0,s=0,d=mx-mn;
  if(d){s=d/(1-Math.abs(2*l-1));h=mx===r?((g-b)/d)%6:mx===g?(b-r)/d+2:(r-g)/d+4;h*=60;if(h<0)h+=360;}
  return [Math.round(h),Math.round(s*100),Math.round(l*100)];
}
function apMe(){var me=null;((typeof D!=="undefined"&&D&&D.teams)||[]).forEach(function(t){if(t.me)me=t;});return me;}
/* the accent as [hue, saturation, lightness], or null for Ice (the stylesheet's own colors) */
function apColor(k,nhl){
  if(k==='team'){var me=apMe();if(!me)return null;var h=teamHue(me);
    return [h,78,46];}
  if(k==='nhl'){var t=NHL_ACC.filter(function(x){return x[0]===nhl;})[0];if(!t)return null;var c=apHsl(t[2]);c.hex=t[2];return c;}
  var a=AP_ACC.filter(function(x){return x[0]===k;})[0];return a&&a[2]?apHsl(a[2]):null;
}
/* NHL teams wear their exact official color (user, 2026-12-18: "i want the exact color for each team... if the hurricanes
   and blackhawks use different reds, i want all of them"): fills are the true hex with only a soft sheen; just the small
   tinted text moves lighter or darker, and only as far as it takes to stay readable (apRead). */
function apLum(h,s,l){s/=100;l/=100;var k=function(n){return (n+h/30)%12;},a=s*Math.min(l,1-l),
  f=function(n){var v=l-a*Math.max(-1,Math.min(k(n)-3,Math.min(9-k(n),1)));return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4);};
  return .2126*f(0)+.7152*f(8)+.0722*f(4);}
function apCon(a,b){return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);}
function apRead(c,bgL,min){var l=c[2],up=bgL<.2;
  while(apCon(apLum(c[0],c[1],l),bgL)<min&&l>2&&l<98)l+=up?2:-2;return l;}
function apSwatch(c){
  if(!c)return 'linear-gradient(135deg,#2f5bff,#1a8cff 52%,#17b2ee)';
  if(c.hex)return 'linear-gradient(135deg,'+c.hex+' 0%,'+c.hex+' 55%,hsl('+c[0]+' '+c[1]+'% '+Math.min(c[2]+9,92)+'%))';
  var h=c[0],s=c[1],l=Math.max(34,Math.min(50,c[2]));
  return 'linear-gradient(135deg,hsl('+h+' '+s+'% '+(l-4)+'%),hsl('+h+' '+s+'% '+(l+4)+'%) 52%,hsl('+((h+6)%360)+' '+s+'% '+Math.min(66,l+10)+'%))';
}
function apCss(c){
  if(!c)return '';
  if(c.hex){var H=c[0],S=c[1],L=c[2],hs=function(ll,a){return 'hsl('+H+' '+S+'% '+ll+'%'+(a!=null?' / '+a:'')+')';},
      ink=apCon(apLum(H,S,L),1)>=2.6?'#fff':'#0b0d12';            /* white on the fill, or near-black on golds and silvers */
    return ':root{--tint:'+hs(apRead(c,1,3))+';--grad:'+apSwatch(c).replace('135deg','120deg')+';--ink:'+ink+';--glow:'+hs(L,.4)
      +';--si-glw:'+hs(L,.16)+';--si-glw2:'+hs(L,.11)+'}'
      +'@media (prefers-color-scheme:dark){:root{--tint:'+hs(apRead(c,apLum(240,3,11),3.2))+';--glow:'+hs(Math.max(L,40),.45)+';--si-glw:'+hs(Math.max(L,30),.3)+';--si-glw2:'+hs(Math.max(L,30),.16)+'}}';}
  var h=c[0],s=Math.max(c[1],8),l=Math.max(34,Math.min(48,c[2])),ld=Math.max(60,Math.min(70,l+20)),h2=(h+6)%360,
      hsl=function(hh,ss,ll,a){return 'hsl('+hh+' '+ss+'% '+ll+'%'+(a!=null?' / '+a:'')+')';};
  return ':root{--tint:'+hsl(h,s,l)+';--grad:'+apSwatch(c).replace('135deg','120deg')+';--glow:'+hsl(h,s,50,.4)
    +';--si-glw:'+hsl(h,s,50,.16)+';--si-glw2:'+hsl(h2,s,55,.11)+'}'
    +'@media (prefers-color-scheme:dark){:root{--tint:'+hsl(h,s,ld)+';--glow:'+hsl(h,s,55,.42)+';--si-glw:'+hsl(h,s,50,.26)+';--si-glw2:'+hsl(h2,s,55,.15)+'}}';
}
function apIconSrc(k){var i=ALT_ICONS.filter(function(x){return x[0]===k;})[0];return (i||ALT_ICONS[0])[2];}
/* Light / Dark: the stylesheets follow the phone with (prefers-color-scheme) blocks, so a forced look rewrites each of
   those conditions to one that is always true or always false (and back, from the text kept on first use). */
var AP_MQ=null;
function apLookApply(){
  var m=AP.look==='light'||AP.look==='dark'?AP.look:'';
  if(!AP_MQ){if(!m)return;AP_MQ=[];
    var walk=function(rules){for(var i=0;i<rules.length;i++){var r=rules[i];
      if(r.media&&r.cssRules&&/prefers-color-scheme/.test(r.media.mediaText))AP_MQ.push([r,r.media.mediaText]);
      if(r.cssRules)walk(r.cssRules);}};
    for(var i=0;i<document.styleSheets.length;i++){try{walk(document.styleSheets[i].cssRules);}catch(e){}}
  }
  AP_MQ.forEach(function(q){var t=!m?q[1]:q[1].replace(/\(\s*prefers-color-scheme\s*:\s*(dark|light)\s*\)/g,function(_,v){return v===m?'(min-width:0px)':'(max-width:0px)';});
    try{if(q[0].media.mediaText!==t)q[0].media.mediaText=t;}catch(e){}});
  document.documentElement.style.colorScheme=m;
  $$('meta[name="theme-color"]').forEach(function(x){
    if(!x._m)x._m=x.getAttribute('media')||'';
    var v=x._m.match(/prefers-color-scheme:\s*(dark|light)/);
    if(v)x.setAttribute('media',!m?x._m:(v[1]===m?'all':'not all'));});
}
function apApply(){
  var st=document.getElementById('apx');
  if(!st){st=document.createElement('style');st.id='apx';document.head.appendChild(st);}
  st.textContent=apCss(apColor(AP.acc,AP.nhl));
  var src=apIconSrc(AP.icon);
  var ln=document.querySelector('link[rel="apple-touch-icon"]');if(ln&&ln.getAttribute('href')!==src)ln.setAttribute('href',src);
  $$('img[data-appic]').forEach(function(i){if(i.getAttribute('src')!==src)i.setAttribute('src',src);});
  apLookApply();
}
function apName(){
  if(AP.acc==='nhl'){var t=NHL_ACC.filter(function(x){return x[0]===AP.nhl;})[0];if(t)return t[1].split(' ').slice(-1)[0];}
  var a=AP_ACC.filter(function(x){return x[0]===AP.acc;})[0];return a?a[1]:'Ice';
}
/* The server's own full pages (Ryft Control) in the iPhone app (user, 2026-12-18: "the app turns black and just freezes
   everytime i open ryft control"). The app's screens live at capacitor://localhost, so going to /admin/control there
   opened the app's launcher in a folder it can't load from, and it drew nothing. In the app the page comes from the
   server with the account's token instead, and shows in a frame that slides over Settings like a pushed iOS page:
   Back (or a swipe from the left edge) slides it away and Settings is right there, where you left it. The web app
   still opens the page itself. */
function natPage(p){
  if(natPage.busy||document.getElementById('natpg'))return;natPage.busy=1;
  RYFT.srv(RYFT.api+p,{cache:'no-store'}).then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.text();})
    .then(function(h){natPage.busy=0;natPageShow(h);})
    .catch(function(){natPage.busy=0;kpToast('Couldn\u2019t open it',{ic:'warn',sub:'Check your connection and try again'});});
}
function natPageShow(h){
  /* a frame has no notch of its own: hand it the screen's safe areas as numbers */
  var pr=document.createElement('div');pr.style.cssText='position:fixed;visibility:hidden;padding-top:env(safe-area-inset-top);padding-bottom:env(safe-area-inset-bottom)';
  document.body.appendChild(pr);var cs=getComputedStyle(pr),st=cs.paddingTop||'0px',sb=cs.paddingBottom||'0px';pr.remove();
  h=h.replace(/env\(safe-area-inset-top\)/g,st).replace(/env\(safe-area-inset-bottom\)/g,sb)
    .replace('<head>','<head><script>window.RYFT={native:true};window.pnBack=function(){try{parent.natPageClose(document.body);}catch(e){}return true;};<\/script>');
  var f=document.createElement('iframe');f.id='natpg';f.setAttribute('title','Ryft Control');
  var dk=document.documentElement.classList.contains('dk')||(!document.documentElement.classList.contains('lt')&&matchMedia('(prefers-color-scheme: dark)').matches);
  f.style.cssText='position:fixed;left:0;top:0;width:100%;height:100%;border:0;z-index:2147483000;background:'+(dk?'#000':'#f2f2f7')
    +';transform:translateX(100%);box-shadow:-8px 0 24px rgba(0,0,0,.18);transition:transform .38s cubic-bezier(.2,.8,.2,1)';
  f.srcdoc=h;document.body.appendChild(f);
  var rm=matchMedia('(prefers-reduced-motion: reduce)').matches;
  f.onload=function(){f.onload=null;if(rm)f.style.transition='none';requestAnimationFrame(function(){f.style.transform='translateX(0)';});};
}
/* Back from the frame. From a swipe, the page inside has already followed the finger: the frame takes over from there
   so the page keeps moving right and never jumps back first. */
window.natPageClose=function(b){
  var f=document.getElementById('natpg');if(!f||f._out)return;f._out=1;
  var dx=0;try{var m=/translateX\(([-\d.]+)px\)/.exec(b.style.transform||'');dx=m?+m[1]:0;
    if(dx)Promise.resolve().then(function(){b.style.transition='none';b.style.transform='';});}catch(e){}
  f.style.transition='none';f.style.transform='translateX('+dx+'px)';f.getBoundingClientRect();
  var rm=matchMedia('(prefers-reduced-motion: reduce)').matches;
  f.style.transition=rm?'none':'transform .3s cubic-bezier(.4,0,.6,1)';f.style.transform='translateX(100%)';
  setTimeout(function(){f.remove();},rm?0:320);
};
function srvOrigin(){return NATIVE?RYFT.api:location.origin;}   /* links people open elsewhere point at the server */
function apLink(){return srvOrigin()+(NATIVE?'/':location.pathname)+'?look='+[AP.acc,AP.nhl,AP.icon,AP.look].map(encodeURIComponent).join('.');}
var AP_CHECK='<svg viewBox="0 0 28 28"><path class="s" d="M7 14.6l4.6 4.6L21.2 9.2"/></svg>';
function apPage(){
  var me=apMe(),tc=apColor('team'),h='<div class="st-t">Accent color</div>';
  h+='<div class="ap-pv" aria-hidden="true"><div class="ap-pvr"><img data-appic="1" src="'+apIconSrc(AP.icon)+'" alt=""><b>RYFT</b></div>'
    +'<div class="ap-chips"><span class="on">Today</span><span>Tomorrow</span><span>Week</span></div><div class="ap-btn">Do it in ESPN</div></div>';
  h+=cfgSec('','<div class="ap-sw">'+AP_ACC.map(function(a){
      var on=AP.acc===a[0];
      return '<button type="button" class="ap-c'+(on?' on':'')+'" data-acc="'+a[0]+'" aria-pressed="'+on+'"><i style="background:'+apSwatch(a[0]==='team'?tc:apColor(a[0]))+'"></i>'+esc(a[1])+'</button>';}).join('')+'</div>'
    +cfgRow('NHL team colors','<span class="st-v">'+(AP.acc==='nhl'?esc(apName()):'Pick a team')+'</span>',{tag:'button',attr:' data-set="nhl"',go:1}),
    'Colors buttons, the day you pick and the Ryft wordmark.'+(me?' Your team uses your league logo’s color.':'')+' Scores, team colors and green/red never change.');
  return h;
}
function apIconPage(){
  var h='<div class="st-t">App icon</div>';
  h+=cfgSec('','<div class="ap-ic">'+ALT_ICONS.map(function(i){var on=AP.icon===i[0];
      return '<button type="button" class="ap-c'+(on?' on':'')+'" data-icon="'+i[0]+'" aria-pressed="'+on+'"><i><img src="'+i[2]+'" alt=""></i>'+esc(i[1])+'</button>';}).join('')+'</div>',
    CFG.icMsg?CFG.icMsg:(NATIVE?'Changes your Home Screen icon too.':'Changes the icon inside Ryft right away. iPhone keeps the Home Screen icon from when you added Ryft, so pick one to see how to swap it.'));
  if(CFG.icMsg&&appStandalone())h+='<div class="sec st-sec ap-re"><div class="grp">'+cfgRow('<span class="st-blue">Copy link for Safari</span>','<span class="st-v" id="apCopy"></span>',{tag:'button',attr:' data-set="apcopy"'})+'</div></div>';
  return h;
}
/* Look sits in Settings itself, as a segmented control (no page of its own) */
function apLookSeg(){
  return '<div class="ap-seg" role="radiogroup" aria-label="Look">'+AP_LOOK.map(function(o){var on=AP.look===o[0];
    return '<button type="button" role="radio" aria-checked="'+on+'"'+(on?' class="on"':'')+' data-lookm="'+o[0]+'">'+o[1]+'</button>';}).join('')+'</div>';
}
function apNhlPage(){
  return '<div class="st-t">NHL team colors</div>'+cfgSec('',NHL_ACC.map(function(t){
    var on=AP.acc==='nhl'&&AP.nhl===t[0];
    return cfgRow(esc(t[1]),on?'<span class="st-ok">'+AP_CHECK+'</span>':'',{tag:'button',attr:' data-nhl="'+t[0]+'"',ic:'<span class="ap-dot" style="background:'+apSwatch(apHsl(t[2]))+'"></span>'});}).join(''),
    'Each team’s main color.');
}
function apPaint(k){var st=cfgTop();
  if(st&&!st.querySelector('.st-acct')){var x=document.createElement('div');x.innerHTML=cfgPage(k);uiMorph(st,x.querySelector('.st').innerHTML);cfgWire();}}
document.addEventListener('click',function(e){
  var t=e.target&&e.target.closest&&e.target.closest('#modal [data-acc],#modal [data-icon],#modal [data-lookm],#modal [data-nhl]');
  if(!t)return;
  if(t.hasAttribute('data-acc')){AP.acc=t.getAttribute('data-acc');AP.nhl='';}
  else if(t.hasAttribute('data-nhl')){AP.acc='nhl';AP.nhl=t.getAttribute('data-nhl');}
  else if(t.hasAttribute('data-lookm'))AP.look=t.getAttribute('data-lookm');
  else if(NATIVE){var ic=t.getAttribute('data-icon');if(ic===AP.icon)return;AP.icon=ic;CFG.icMsg='';RYFT.setIcon(ic);}   /* the real Home Screen icon */
  else{var ic=t.getAttribute('data-icon');if(ic===AP.icon)return;AP.icon=ic;
    CFG.icMsg=appStandalone()?'To put it on your Home Screen: tap Copy link for Safari, open Safari and paste it, tap Share, then Add to Home Screen. Then press and hold the old Ryft icon and remove it.'
      :'To put it on your Home Screen: tap Share, then Add to Home Screen. If Ryft is already there, press and hold the old icon and remove it.';}
  apSave();apApply();
  if(t.hasAttribute('data-lookm')||t.closest('.st-sws'))cfgRepaint();else apPaint(t.hasAttribute('data-nhl')?'nhl':t.hasAttribute('data-icon')?'icon':'acc');
});
apLoad();
try{apApply();}catch(e){}
function cfgPage(k){
  var bk=k==='nhl'?['lookback','Accent color']:['back','Settings'];
  var h='<div class="gm-bk"><button type="button" class="gm-back" data-set="'+bk[0]+'" aria-label="Back to '+bk[1]+'">'+SF.chev+'<span>'+bk[1]+'</span></button></div><div class="st">';
  if(k==='acc')h+=apPage();
  else if(k==='icon')h+=apIconPage();
  else if(k==='nhl')h+=apNhlPage();
  else if(k==='fb'){
    var F=CFG.fb||{},fn=CFG.me&&CFG.me.first;
    h+='<div class="st-t">Send feedback</div>';
    if(F.sent)h+=cfgSec('','<div class="st-fbok"><span class="rr-ic">'+RR_IC+'</span><div><b>Thanks'+(fn?', '+esc(fn):'')+'.</b><span>It went straight to the people building Ryft. If it needs an answer, you’ll hear back.</span></div></div>'
        +cfgRow('<span class="st-blue">Send more</span>','',{tag:'button',attr:' data-set="fbmore"'}));
    else h+=cfgSec('','<div class="st-fb"><textarea id="fbTx" maxlength="2000" rows="6" placeholder="What’s working, what’s rough, what you wish I did…">'+esc(F.text||'')+'</textarea></div>'
        +cfgRow('<span class="st-blue">'+(F.busy?'Sending…':'Send')+'</span>','',{tag:'button',attr:' data-set="fbsend"'}),
      F.err?'<span class="st-red">'+esc(F.err)+'</span>':'Bugs, ideas, anything confusing. It goes straight to the people building Ryft, with your team’s name so we can take a look.');
  }else if(k==='users'){
    var U=CFG.users,tn={};(D.teams||[]).forEach(function(t){tn[t.id]=t.name;});
    h+='<div class="st-t">Friends</div>';
    h+=cfgSec('',U==null?cfgRow('<span class="st-v">Loading…</span>',''):(!U.length?cfgRow('<span class="st-v">No friends have joined yet.</span>',''):
      U.map(function(m){var sub=[m.open?((m.teams||[]).join(', ')||'No team yet'):m.team!=null?(tn[m.team]||'Team '+m.team):'Sees your team',m.seen?'Last opened '+cfgWhen(m.seen):'Not opened yet',m.phones?'Alerts on':''].filter(Boolean).map(esc).join(' &middot; ');
        var ask=m.reset_ask&&Date.now()/1000-m.reset_ask<7*86400?'<span class="st-red">Asked for a password reset</span>':'',RS=CFG.rs||{};
        return cfgRow(esc(m.first||m.name),'<button type="button" class="st-rm'+(CFG.rm===m.name?' on':'')+'" data-rm="'+esc(m.name)+'">'+(CFG.rm===m.name?'Confirm':'Remove')+'</button>',{sub:(m.first?esc(m.name)+'<br>':'')+sub+(ask?'<br>'+ask:'')})
          +cfgRow('<span class="st-blue">'+(RS.name===m.name?(RS.busy?'Making a link…':(RS.err?esc(RS.err):'Reset link ready. Send it again')):'Reset password')+'</span>','',{tag:'button',attr:' data-rs="'+esc(m.name)+'"',cls:'st-ind'});}).join('')),
      CFG.uerr?'<span class="st-red">'+esc(CFG.uerr)+'</span>':'Reset password makes a one-time link (48 hours) to text them. Removing someone signs them out on every device and stops their alerts. Their team in their league isn’t touched.');
    var FB=CFG.fbs||[];
    if(FB.length)h+=cfgSec('Feedback',FB.slice(0,15).map(function(x){
      return cfgRow(esc(x.text),'',{sub:esc([x.first||x.user,x.team,cfgWhen(x.at)].filter(Boolean).join(' · ')),cls:'st-term'});}).join(''),'The newest first. Each one also came to your phone as an alert.');
  }else if(k==='refer'){
    var fr=(CFG.me&&CFG.me.friends)||[],R=CFG.ref||{};
    h+='<div class="st-t">Refer a friend</div>';
    if(R.link)h+=cfgSec('Link for '+esc(R.name),cfgRow('<span class="st-link">'+esc(R.link)+'</span>','',{cls:'st-term'})
      +cfgRow('<span class="st-blue">Send the link</span>','<span class="st-v" id="refMsg"></span>',{tag:'button',attr:' data-set="refsend"'}),
      'Works once, for 7 days. They open it, pick a name and password, and they’re in.');
    h+=cfgSec('Pick their team',(D.teams||[]).filter(function(t){return !t.me;}).map(function(t){
      return cfgRow(esc(t.name),fr.indexOf(t.id)>=0?'<span class="st-v">Joined</span>':(R.busy===t.id?'<span class="st-v">…</span>':''),{tag:'button',attr:' data-ref="'+t.id+'"'});}).join(''),
      R.err?'<span class="st-red">'+esc(R.err)+'</span>':'Each link is for one team. Nothing changes in your league.');
  }else if(k==='add'){
    var C=CFG.connect||{};
    h+='<div class="st-t">Add a team</div>';
    h+=cfgSec('',cfgRow('ESPN','',{tag:'button',attr:' data-go="'+esc(C.espn||'/connect/espn')+'"',sub:'Sign in to ESPN once',go:1,ic:cfgIc('espn')})
      +(C.yahoo?cfgRow('Yahoo','',{tag:'button',attr:' data-go="'+esc(C.yahoo)+'"',sub:'Sign in with Yahoo',go:1,ic:cfgIc('yahoo')})
        :cfgRow('<span class="st-v">Yahoo</span>','<span class="st-v">Coming soon</span>',{ic:cfgIc('yahoo'),cls:'st-dim'})),
      'Every hockey team you have there shows up. Head-to-head points and categories leagues for now.');
  }else if(k==='kind'){
    var R=lkRules(),cur=CFG.lk||(R.set?R.kind:'auto');
    h+='<div class="st-t">League type</div>';
    h+=cfgSec('',[['auto','Automatic','Read from your league: '+lkName(R.read||'redraft')],['redraft','Redraft','Everyone is drafted again next season'],
        ['keeper','Keeper','You keep a few players each season'],['dynasty','Dynasty','You keep your whole roster year to year']].map(function(o){
      return cfgRow(esc(o[1]),cur===o[0]?CFG_OK:'',{tag:'button',attr:' data-lk="'+o[0]+'"',sub:esc(o[2])});}).join(''),
      CFG.lkErr?'<span class="st-red">'+esc(CFG.lkErr)+'</span>':(CFG.lk&&CFG.lk!==(R.set?R.kind:'auto')?'Updating your advice. It takes a minute or two.'
        :'Keeper and dynasty leagues also count the next seasons, from age and draft pick: players worth keeping are never suggested as stream drops, and the Trade lab weighs the long run.'));
  }else if(k==='dhour'){
    var bk=CFG.dhK||briefKey(CFG.apr);
    h+='<div class="st-t">Daily brief</div>';
    h+=cfgSec('',BR_OPTS.map(function(x){var cu=x[0]==='custom';
      return cfgRow(esc(x[0]==='pre'?'2 hours before games':x[1]),cu&&bk==='custom'?'<input type="time" class="st-time" id="dhTm" step="900" min="06:00" max="17:45" value="'+briefHHMM(CFG.apr)+'">':(bk===x[0]?CFG_OK:''),
        {tag:'button',attr:' data-dh="'+x[0]+'"',sub:x[0]==='pre'?'5 PM on a 7 PM night':(cu?'6 AM to 5:45 PM':'')});}).join(''),
      CFG.dhErr?'<span class="st-red">'+esc(CFG.dhErr)+'</span>':({scout:'Your score, last night and any lineup facts, once a day (Eastern time). Scout gets the facts and no picks: every call stays yours.',
        auto:'Your score, last night, what I already set in your lineup, and any add or drop that needs your OK, once a day (Eastern time).'}[hlLevel()]
        ||'Your score, last night, today’s moves and any lineup fix, once a day (Eastern time).')+' I stay quiet until then, except for injury news.'+(bk==='pre'?'':' If the first game starts earlier, it comes 90 minutes before puck drop.'));
  }else if(k==='lvl'){
    var cl=hlLevel();
    h+='<div class="st-t">How you play</div>';
    h+=cfgSec('',hlOpts().map(function(o){
      return cfgRow(esc(o[1]),hlStyle(cl)===o[0]?CFG_OK:'',{tag:'button',attr:' data-lv="'+o[0]+'"',sub:esc(o[2])});}).join(''),
      CFG.lvErr?'<span class="st-red">'+esc(CFG.lvErr)+'</span>':'Scout is for managers who want every number and make every call; Coach tells you what I’d do and why.');
  }else if(k==='rival'){
    var me=apMe(),cur=pzRival();
    h+='<div class="st-t">Rival</div>';
    h+=cfgSec('',cfgRow('None',cur==null?CFG_OK:'',{tag:'button',attr:' data-rv=""'})
      +(D.teams||[]).filter(function(t){return !me||t.id!==me.id;}).map(function(t){
        return cfgRow(esc(t.name),cur===t.id?CFG_OK:'',{tag:'button',attr:' data-rv="'+t.id+'"',sub:esc([t.rec,pzRank(t)?cfgOrd(pzRank(t)):''].filter(Boolean).join(' · '))});}).join(''),
      'Today shows how your rival is doing this week. Only on this phone, and nothing changes in your league.');
  }else if(k==='terms'){
    h+='<div class="st-t">What the terms mean</div>'+cfgSec('',CFG_TERMS.filter(function(t){return pfIsEspn()||t[0]!=='Do it in ESPN';}).map(function(t){return cfgRow('<b>'+esc(t[0])+'</b>','',{sub:esc(t[1]),cls:'st-term'});}).join(''));
  }else{
    var H=D.health||{},lv=cfgHealth();
    h+='<div class="st-t">Data health</div>'+cfgSec('',cfgRow('<span class="'+lv[0]+'">'+lv[1]+'</span>','')+(H.items||[]).map(function(t){return cfgRow(esc(t),'',{cls:'st-term'});}).join(''),
      'Updated '+esc(D.updated)+LK.age()+'. Sources: '+(pfIsEspn()?'ESPN (your league)':pfN()+' (your league), ESPN (player stats)')+', NHL.com, MoneyPuck.com, DailyFaceoff.com.');
  }
  return h+'</div>';
}
/* Personal touches (user, 2026-12-16, "just run them all" on: a "Good evening, Jack" greeting on Today with a line about
   your week, a choice of when the daily alert arrives, and a rival tag that tracks one league rival).
   The greeting uses the phone's clock and your account's first name (kept on the phone so it draws at once). The rival is
   kept per phone and per team (fh_rival:<league>:<your team id>); Today shows their matchup this week under your own. */
var CFG_OK='<span class="st-ok"><svg viewBox="0 0 28 28"><path class="s" d="M7 14.6l4.6 4.6L21.2 9.2"/></svg></span>';
var PZ_HOURS=[8,9,10,11,12,13,14];
function pzHour(h){return h===12?'Noon':((h%12)||12)+(h<12?' AM':' PM');}
function pzName(){try{return localStorage.getItem('fh_name')||'';}catch(e){return '';}}
function pzFirst(n){var w=String(n||'').trim().split(/[\s._@-]+/)[0]||'';return /^[A-Za-z][A-Za-z']{0,14}$/.test(w)?w.charAt(0).toUpperCase()+w.slice(1):'';}
function pzHello(){var h=new Date().getHours();return h>=4&&h<12?'Good morning':(h>=12&&h<17?'Good afternoon':'Good evening');}
/* one plain line about the week, never a number the scoreboard right under it already shows */
function pzLine(){
  var M=D.matchup;if(!M)return '';
  var N=(M.cats||M.solo)?null:muNowMine(),mp=D.gameplan&&D.gameplan.mp;
  if(N&&N.over)return N.me>N.opp?'You won '+(mp?'week '+mp:'this week')+'. Enjoy it.':(N.me<N.opp?(mp?'Week '+mp:'This week')+' is done. Fresh start next week.':(mp?'Week '+mp:'This week')+' ended in a tie.');
  var pw=N?N.pw:M.p_win;if(pw==null)return '';
  return pw>=0.8?'You’re in control this week.':pw>=0.6?'You’re ahead. Keep the pressure on.':pw>0.4?'It’s a coin flip. Every start counts.':pw>0.2?'You’re behind, but there’s time.':'Uphill this week. Moves can still swing it.';
}
/* On Today the line under the large title is the greeting (your team and record are on the scoreboard right below);
   every other tab keeps "team · record" */
function pzHead(){var el=document.querySelector('#lhead .lh-sub');if(!el)return;
  var html=UI.view==='today'?(function(){var sh=bfShown(),n=pzFirst(pzName()),l=sh&&bfHas('week')?'':pzLine();
    var nw=!sh&&bfNew(),re=bfItems().length&&!sh?' <button type="button" class="bf-re'+(nw?' new':'')+'" data-bfre="1"'
      +(nw?' aria-label="Brief, '+nw+' new"':'')+'>'+RR_IC+'Brief</button>':'';
    return '<span class="pz-hi"><b>'+esc(pzHello()+(n?', '+n:''))+re+'</b>'+(l?'<span>'+esc(l)+'</span>':'')+'</span>';})():esc(D.me)+' &middot; '+esc(D.rec);
  if(el.innerHTML!==html)el.innerHTML=html;}
var PZ_ME=0;
function pzSync(){if(PZ_ME)return;PZ_ME=1;
  fetch('/api/me',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(j&&j.user&&j.user.brief&&bfMerge(j.user.brief)&&UI.view==='today'){if(!bfShown())document.querySelectorAll('.bf').forEach(bfFold);pzHead();}
    var n=j&&j.user&&(j.user.first||j.user.name);if(!n||n===pzName())return;   /* email accounts: their first name */
    try{localStorage.setItem('fh_name',n);}catch(e){}
    pzHead();
  }).catch(function(){});}
function pzRivKey(){var me=apMe();return 'fh_rival:'+(D.league||'')+':'+(me?me.id:'');}
function pzRival(){try{var v=localStorage.getItem(pzRivKey());return v==null||v===''?null:+v;}catch(e){return null;}}
function pzRivalSet(id){try{if(id==null)localStorage.removeItem(pzRivKey());else localStorage.setItem(pzRivKey(),String(id));}catch(e){}}
function pzRivalTeam(){var id=pzRival(),me=apMe(),t=null;if(id==null||(me&&id===me.id))return null;(D.teams||[]).forEach(function(x){if(x.id===id)t=x;});return t;}
function pzRank(t){var P=D.playoffs||{},sd=P.seeds||{},T=(D.teams||[]).slice();if(T.length<2)return null;
  var bySeed=T.every(function(x){return sd[x.id];});T.sort(function(a,b){return bySeed?sd[a.id]-sd[b.id]:((b.w-a.w)||(b.pf-a.pf));});
  var i=T.indexOf(t);return i<0?null:i+1;}
/* Today's rival row: who they play, their score and win chance, their season. Tap opens that matchup. When the rival is
   your own opponent the scoreboard already shows it, so the row is skipped and the scoreboard says "Rivalry week". */
/* Your brief (2026-12-16, brief.py): Ryft's short note under the scoreboard: the week's story, one free agent worth a
   look (his name opens his card, the call stays yours), one thing about your roster. Numbers the scoreboard and To do
   already show are never repeated here. The same note's top line is in the morning push. */
function bfItems(){var B=D.brief;return (B&&B.items)||[];}
function bfHas(k){return bfItems().some(function(x){return x.k===k;});}
/* read once (user, 2026-12-16: "I don't really need the brief to stay there. More of a read it once then ok I got it"):
   "Got it" folds the card away for the rest of the day (Eastern). It used to come back whenever the brief's lines
   changed, and the free agent pick and the roster note change with almost every update, so it kept reopening (user,
   2026-12-18: "i have closed the brief like 20 times tonight and it keeps opening"). Now nothing reopens it before
   tomorrow; a line that is genuinely new and matters (one of your players due back, imp) only puts a small dot on
   the "Brief" capsule after the greeting. What you've seen is kept on the phone and on your account (/api/brief/seen),
   so the web app and the iPhone app agree, and the iPhone app keeps it even if iOS clears the page's storage. */
function bfSig(x){return x.k+':'+(x.id||'')+(x.imp?'!':'');}
function bfToday(){return nyIso();}
function bfLoad(){var o=null;
  try{o=JSON.parse(localStorage.getItem('fh_brief_seen2')||'null');}catch(e){}
  if(!o){try{var v=localStorage.getItem('fh_brief_seen')||'',m=/^(\d{4}-\d\d-\d\d)\|(.*)$/.exec(v);   /* the old key (PR 150) */
    if(m)o={d:m[1],s:m[2]?m[2].split(',').map(function(k){var r=/^(week|look|news)(.*)$/.exec(k);return r?r[1]+':'+r[2]:k;}):[]};}catch(e){}}
  return o&&typeof o.d==='string'&&Array.isArray(o.s)?o:{d:'',s:[]};}
var BFS=bfLoad();
function bfMerge(o){   /* a newer day wins; the same day keeps everything either side has seen */
  if(!o||typeof o.d!=='string'||!Array.isArray(o.s)||o.d<BFS.d)return false;
  var s=o.d===BFS.d?BFS.s.slice():[],ch=o.d!==BFS.d;
  o.s.forEach(function(k){if(typeof k==='string'&&s.indexOf(k)<0){s.push(k);ch=true;}});
  if(ch){BFS={d:o.d,s:s};try{localStorage.setItem('fh_brief_seen2',JSON.stringify(BFS));}catch(e){}}
  return ch;}
function bfMark(){   /* everything in today's brief counts as seen, here and on the account */
  var t=bfToday(),o={d:t,s:bfItems().map(bfSig)};bfMerge(o);
  try{fetch('/api/brief/seen',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({d:BFS.d,s:BFS.s})}).catch(function(){});}catch(e){}}
function bfSeen(){return BFS.d===bfToday();}
function bfNew(){if(!bfSeen())return 0;return bfItems().filter(function(x){return x.imp&&BFS.s.indexOf(bfSig(x))<0;}).length;}
var BF={open:false};
function bfShown(){return bfItems().length&&(BF.open||!bfSeen());}
/* ---------- Ask Ryft (user, 2026-12-18: "do all 3"; picked "A: Ask sheet"). Tap Ryft's mark in the nav bar: a sheet opens
   with one line on your week, then you tap a question and Ryft answers in a card: a verdict, the reasons, what would change
   its mind, three numbers and a button to act. Follow-ups sit under each answer and "A player..." asks about anyone.
   Every answer is written from numbers the page already has (game plan, matchup, brief, free agents, Trade finder, luck),
   never by an AI, so a question costs nothing. Scout gets the same questions as facts only: no verdict, no "add him". */
var AK={log:[],v:null,pq:'',pre:{}};
var AK_NW=['no','one','two','three','four','five','six','seven'];
function akSc(){return lvNow()==='scout';}
function akN(x){return x==null||isNaN(x)?'-':String(Math.round(x*10)/10);}
function akPl(p){return '<a class="pl ak-pl" data-noav="1" data-tpl="'+p.id+'">'+esc(p.n)+'</a>';}
function akPlan(){return (typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null;}
function akWk(){
  var R=ryNow(),N=null;try{N=(D.matchup&&!D.matchup.cats&&!D.matchup.solo)?muNowMine():null;}catch(e){}
  var S=D.sb,mi=-1,g=null;try{mi=S&&S.games?muMine():-1;g=mi>=0?muG(S.games[mi],S):null;}catch(e){}
  return {R:R,N:N,me:N?N.me:null,op:N?N.opp:null,pm:N?N.pm:null,po:N?N.po:null,pw:R.pw,nl:R.nl,al:g?g.al:null,bl:g?g.bl:null,gi:mi,opp:R.opp||(D.matchup&&D.matchup.opp_name)||'them'};
}
/* the opening line: the moment, in one or two short sentences (same reading as mvSit / ryNow) */
function akOpener(){
  var W=akWk(),R=W.R,sc=akSc(),M=D.matchup;
  if(!M||M.solo||D.gameplan&&D.gameplan.no_matchup)return '<b>No matchup this week.</b> '+(sc?'The numbers are below.':'Ask me about your roster or next week.');
  if(R.over){var S=mvSit(R.P);return '<b>'+esc(S?S.t:'This week is done')+'.</b> '+(sc?'The numbers are below.':'Ask me about your roster or next week.');}
  var nT=W.nl===1?'one night left':(AK_NW[W.nl]||W.nl)+' nights left',a;
  if(W.me!=null&&W.op!=null){var d=W.me-W.op;
    a=d>=0.05?'You lead by '+akN(d)+' with '+nT+'.':d<=-0.05?'You trail by '+akN(-d)+' with '+nT+'.':'It\u2019s dead even with '+nT+'.';}
  else a=W.pw!=null?'You\u2019re '+Math.round(W.pw*100)+'% to win with '+nT+'.':'This week, '+nT+'.';
  if(sc)return '<b>'+a+'</b> Here are the numbers. Every call is yours.';
  var b=W.pw==null?'Ask me anything below.':R.ml===0?'Your moves are all in, so it\u2019s on the lineup now.'
    :W.pw>=0.85?'This roster should carry it home.':W.pw>=0.6?'It comes down to who plays.':W.pw>0.4?'It\u2019s a coin flip, so every call counts.':'You need a swing, so let\u2019s find one.';
  return '<b>'+a+'</b> '+b;
}
/* ---------- the questions. q = Coach/Autopilot wording, qs = Scout wording (null: not asked on Scout) ---------- */
var AKQ=[
  {id:'add',q:'Who should I add?',qs:'Who\u2019s free with games left?'},
  {id:'week',q:'How\u2019s my week looking?',qs:'How\u2019s my week looking?'},
  {id:'hot',q:'Who\u2019s heating up?',qs:'Who\u2019s heating up?'},
  {id:'goalie',q:'Who\u2019s in net tonight?',qs:'Who\u2019s in net tonight?'},
  {id:'luck',q:'Sell high on anyone?',qs:'Any luck runs on my roster?'},
  {id:'trade',q:'Who should I trade for?',qs:null},
  {id:'thin',q:'Where\u2019s my team thin?',qs:'Where\u2019s my team thin?'},
  {id:'ap',q:'What did I set today?',qs:null,auto:1}
];
function akQs(){var sc=akSc(),au=lvNow()==='auto';
  return AKQ.filter(function(x){return (sc?x.qs:x.q)&&(!x.auto||au);}).map(function(x){return {id:x.id,q:sc?x.qs:x.q};});}
function akQ(id){var o=akQs().filter(function(x){return x.id===id;})[0];return o?o.q:'';}
/* ---------- answers: {v, cls, pill, note, why:[[tone,b,t]], risk, rows:[[name,sub,num]], rh, strip:[[n,label]], acts:[[label,attr,primary]], fu:[ids]} ---------- */
function akAdd(){
  var P=akPlan(),sc=akSc(),C=D.clock||{};
  if(sc){
    var L=faPitch().filter(function(p){return p.grp!=='G'&&!isInj(p)&&(p.gl||0)>0&&p.rec!=null&&(p.rgp||0)>=3;})
      .sort(function(a,b){return b.rec-a.rec;}).slice(0,4);
    var R=ryNow();
    return {cls:'fact',note:'<b>Free agents with games left this week</b>, by points a game over the last 15 days in your league\u2019s scoring.',
      rh:['Player','Pts/gm'],rows:L.map(function(p){return [akPl(p),[p.pos,p.tm,p.rl,(p.gl===1?'1 game':p.gl+' games')+' left'].filter(Boolean).map(esc).join(' \u00b7 '),f(p.rec,1)];}),
      strip:[[R.ml!=null?R.ml:'\u221e','Moves left'],[R.nl,'Nights left'],[R.pw!=null?Math.round(R.pw*100)+'%':'-','Win chance']],fu:['hot','week']};
  }
  if(!P)return {v:'No plan yet',cls:'even',note:'Your game plan hasn\u2019t been built yet. Pull to refresh in a minute.'};
  var ml=P.unlimited?null:P.moves_left;
  if(!P.moves.length||ml===0){
    var S=mvSit(P)||gpQuiet();
    return {v:S.t,cls:'even',note:esc(S.s),strip:akSitStrip(P),fu:['hot','week']};
  }
  var m=P.moves[0],last=lastN(m.drop.n),g=m.gain||0,A=(m.why_add||[]),Dr=(m.why_drop||[]);
  var when=(C.dates&&C.dates[m.t]===etToday())?'today':(tdDayWord(m.t)||dayShort(m.day)).replace(/^Tomorrow$/,'tomorrow');
  var fill=A.filter(function(x){return /^Fills an empty|lineup spot you already fill/.test(x);})[0],
      role=A.filter(function(x){return / is on the /.test(x);})[0],
      lead=A.filter(function(x){return x!==fill&&x!==role&&!/left this week:|^Role change|^Ice time is /.test(x);})[0],why=[];
  var gs=gpShort(m);
  if(gs)why.push(['g',gs.charAt(0).toUpperCase()+gs.slice(1)+'.','']);
  if(role)why.push(['g',role.replace(/^.*? is on the /,'On the ').replace(/\s*\([^)]*\)\.?$/,'.'),lead||'']);
  else if(lead)why.push(['g',lead,'']);
  if(Dr[0])why.push(['n',m.ir?'Why IR':'Why '+last,Dr[0]]);
  var pa=P.matchup&&P.matchup.p_win_after,conf=cMode()?'':(m.close?'Close call':(g>=3?'Clear call':(g>=1.5?'Fairly sure':'Close call')));
  var acts=[['See the move','data-akgo="moves/plan"',1]];
  if(m.close&&m.close.id)acts.push(['Why not '+m.close.n+'?','data-akq="close"']);
  var nm=P.moves.length>1?P.moves.length+' moves in your plan':'';
  return {v:'Add '+m.add.n,cls:'good',pill:'<span class="rr-g good">'+gT(g)+' this week</span>',conf:conf,
    sub:(m.ir?last+' to IR':'for '+last)+', '+when+(nm?' \u00b7 first of '+nm:''),why:why,risk:mvRisk(m),
    strip:[[pa!=null?Math.round(pa*100)+'%':gT(g),pa!=null?'Win chance':'This week'],[m.ga!=null?m.ga+'\u2013'+(m.gd||0):'-','Games left'],[ml!=null?ml:'\u221e','Moves left']],
    acts:acts,fu:['week','hot'],m:m};
}
function akSitStrip(P){var R=ryNow();return [[R.pw!=null?Math.round(R.pw*100)+'%':'-','Win chance'],[R.nl,'Nights left'],[R.ml!=null?R.ml:'\u221e','Moves left']];}
function akClose(){
  var P=akPlan(),m=P&&P.moves[0],c=m&&m.close;if(!c)return akAdd();
  var q=ALL[c.id]||{id:c.id,n:c.n},a=ALL[m.add.id]||m.add;
  var gap=c.gap!=null?(c.gap<0.05?'Dead even this week':f(c.gap,1)+' behind this week'):'';
  return {v:lastN(m.add.n)+', by a nose',cls:'even',sub:gap,
    note:esc(lastN(m.add.n))+' edges '+akPl(q)+esc(c.txt||'.'),
    rh:['Last 15 days','Pts/gm'],rows:[[akPl(a),[a.pos,a.tm,a.rl].filter(Boolean).map(esc).join(' \u00b7 '),f(a.rec,1)],[akPl(q),[q.pos,q.tm,q.rl].filter(Boolean).map(esc).join(' \u00b7 '),f(q.rec,1)]],
    acts:[['Compare them','data-akcmp="'+a.id+','+q.id+'"',1]],fu:['add','hot']};
}
function akWeek(){
  var W=akWk(),R=W.R,sc=akSc(),M=D.matchup||{},pc=W.pw!=null?Math.round(W.pw*100):null;
  if(!M||M.solo||(D.gameplan&&D.gameplan.no_matchup))return {v:'No matchup this week',cls:'even',note:'Nothing counts this week, so it\u2019s a good time to look ahead.',fu:['hot']};
  var strip=[];
  if(W.me!=null)strip.push([akN(W.me)+'\u2013'+akN(W.op),'Score now']);
  if(!R.over&&W.pm!=null)strip.push([Math.round(W.pm)+'\u2013'+Math.round(W.po),'Projected']);
  if(!R.over&&W.al!=null)strip.push([W.al+'\u2013'+W.bl,'Games left']);
  if(pc!=null&&strip.length<3)strip.unshift([pc+'%','Win chance']);
  var acts=W.gi>=0?[['Open the matchup','data-akmu="'+W.gi+'"',1]]:[];
  if(R.over){var S=mvSit(R.P);return {v:S?S.t:'Week done',cls:W.me>W.op?'good':'even',note:S?esc(S.s):'',strip:strip,acts:acts,fu:['hot','thin']};}
  var bw=sc?null:((D.brief&&D.brief.items)||[]).filter(function(x){return x.k==='week';})[0],why=[],risk='';
  if(W.al!=null&&!bw){var gd=W.al-W.bl;
    why.push(['g',gd>0?'You have '+gd+' more game'+(gd===1?'':'s')+' left than '+W.opp:gd<0?W.opp+' has '+(-gd)+' more game'+(gd===-1?'':'s')+' left':'Even on games left',W.al+' to '+W.bl+' over '+(W.nl===1?'the last night':'the last '+(AK_NW[W.nl]||W.nl)+' nights')+'.']);}
  if(W.pm!=null){var pd=W.pm-W.po;why.push([pd>=0?'g':'n','Projected to finish '+(pd>=0?'ahead':'behind')+' by '+akN(Math.abs(pd)),'Your lineup\u2019s math for every game left, '+Math.round(W.pm)+' to '+Math.round(W.po)+'.']);}
  if(sc)return {v:pc!=null?pc+'% to win':'This week',cls:'fact',why:why.map(function(x){return ['n',x[1],x[2]];}),strip:strip,acts:acts,fu:['add','goalie']};
  var v=pc==null?'This week':pc>=85?'You\u2019re in control':pc>=60?'Leaning your way':pc>40?'Coin flip':pc>15?'Uphill, not over':'Long shot';
  if(bw)why.unshift(['g',bw.b,bw.t]);
  if(W.al!=null&&W.al<W.bl&&pc!=null&&pc<95)risk=W.opp+' has more games left, so one big night from them could flip it.';
  else if(pc!=null&&pc<50)risk='A goalie win or a multi-point night tonight would swing this fast.';
  return {v:v,cls:pc>=60?'good':pc>40?'even':'bad',pill:pc!=null?'<span class="rr-g'+(pc>=60?' good':pc<=40?' bad':'')+'">'+pc+'% to win</span>':'',
    why:why.slice(0,3),risk:risk,strip:strip,acts:acts,fu:R.ml===0?['goalie','hot']:['add','goalie']};
}
function akHot(){
  var sc=akSc(),L=faPitch().filter(function(p){return p.grp!=='G'&&!isInj(p)&&p.rec!=null&&(p.rgp||0)>=3&&p.ppg!=null&&p.rec>p.ppg;})
    .sort(function(a,b){return b.rec-a.rec;}).slice(0,4);
  if(!L.length)return {v:sc?'':'Nobody yet',cls:sc?'fact':'even',note:'No free agent is scoring clearly above his season pace right now.',fu:['add']};
  var look=((D.brief&&D.brief.items)||[]).filter(function(x){return x.k==='look'&&x.id;})[0],lp=look&&ALL[look.id];
  var rows=L.map(function(p){var s=[p.pos,p.tm,p.rl].filter(Boolean).map(esc);
    if(p.tr!=null&&p.tr>=1)s.push('<span class="ak-up">ice time +'+f(p.tr,1)+'</span>');else if(p.g7!=null)s.push(p.g7+' games next 7');
    return [akPl(p),s.join(' \u00b7 '),f(p.rec,1)+'<small>'+f(p.ppg,1)+'</small>'];});
  var o={cls:sc?'fact':'good',rh:['Last 15 days','Pts/gm \u00b7 season'],rows:rows,fu:sc?['add','luck']:['add','luck']};
  if(sc){o.note='<b>Free agents scoring above their season pace</b>, last 15 days in your league\u2019s scoring.';return o;}
  if(lp){o.v=(/another/.test(look.b)?'Worth another look: ':'Worth a look: ')+lastName(lp.n);o.note=esc(look.t+(look.d?' '+look.d:''));}
  else{o.v=lastName(L[0].n)+' is hottest';o.note='Free agents scoring above their season pace. Hot runs cool off, so role and ice time matter more than the last week.';}
  return o;
}
function akGoalie(){
  var C=D.clock||{},fi=LK.first(),day=C.labels&&C.labels[fi],rows=[];
  (D.goalies||[]).forEach(function(g){(g.rows||[]).forEach(function(r){if(r.day===day)rows.push({g:g.p,r:r});});});
  rows.sort(function(a,b){return (b.r.sp||0)-(a.r.sp||0);});
  var tw=C.dates&&C.dates[fi]===etToday()?'tonight':'on '+dayShort(day||'');
  if(!rows.length)return {v:akSc()?'':'Your goalies are off '+tw,cls:akSc()?'fact':'even',note:akSc()?'<b>None of your goalies play '+tw+'.</b> Your skaters carry the night.':'Your skaters carry the night.',fu:['week','add']};
  var on=rows.filter(function(x){return x.r.sure&&(x.r.sp||0)>0;});
  return {v:akSc()?'':(on.length?(on.length===1?lastName(on[0].g.n)+' is confirmed':on.length+' confirmed starts'):'Nothing confirmed yet'),cls:akSc()?'fact':on.length?'good':'even',
    note:akSc()?'<b>Your goalies '+tw+'</b>, with the chance each starts.':'Your goalies '+tw+'. Starts are usually confirmed the morning of the game.',
    rh:['Goalie','Start'],rows:rows.map(function(x){var r=x.r,sp=Math.round((r.sp||0)*100);
      return [akPl(x.g),(r.home?'vs ':'@ ')+esc(r.opp)+(r.time?' \u00b7 '+esc(r.time):'')+(r.p!=null?' \u00b7 '+Math.round(r.p*100)+'% to win':''),r.started?'Live':r.sure?(sp>0?'Yes':'No'):sp+'%'];}),
    fu:['week','add']};
}
function akLuck(){
  var sc=akSc(),L=[];(D.mine||[]).forEach(function(p){var t=luckTag(p,true);if(t)L.push([p,t]);});
  L.sort(function(a,b){return (b[1].w==='Sell high')-(a[1].w==='Sell high');});
  var rows=L.map(function(x){return [akPl(x[0]),'<span class="'+(x[1].good?'ak-up':'ak-dn')+'">'+esc(x[1].w)+'</span> \u00b7 '+esc(x[1].why),''];});
  if(!L.length)return {v:sc?'':'Nobody to sell high',cls:sc?'fact':'even',note:'No one on your roster is scoring far above or below his chances (12+ games, 4+ goals of luck either way).',fu:['trade','hot'].filter(function(x){return !sc||x!=='trade';})};
  var hot=L.filter(function(x){return x[1].w==='Sell high';})[0];
  var o={cls:sc?'fact':'good',rows:rows,rh:['Player','Luck run'],fu:sc?['thin','hot']:['trade','thin']};
  if(sc){o.note='<b>Players running well above or below their chances</b>: goals vs expected goals, and linemates\u2019 finishing with him on the ice.';return o;}
  if(hot){o.v='Sell high: '+lastName(hot[0].n);o.note='His scoring is running ahead of his chances, so another manager may pay for the hot streak. Ask while it lasts.';
    o.acts=[['Find a trade for him','data-aktf="'+hot[0].id+'"',1]];}
  else{o.v='Hold, don\u2019t sell low';o.cls='even';o.note='Nobody is running hot, and the cold ones should pick up. Selling now would sell them short.';}
  return o;
}
function akTrade(){
  var best=null;
  try{(D.teams||[]).forEach(function(t){if(t.me)return;var S=teamDeals(t),r=(S&&S.good||[])[0];
    S&&S.good&&S.good.forEach(function(x){var k=x.sc+(x.c2>=0?0.4:0);if(!best||k>best.k)best={r:x,k:k};});});}catch(e){}
  if(!best)return {v:'No deal worth it yet',cls:'even',note:'No trade clearly helps you without costing the other team too much. Rosters change every week, so I keep checking.',acts:[['Open the Trade lab','data-akgo="league/trade"',1]],fu:['luck','thin']};
  var r=best.r,gn=r.get.map(function(p){return lastName(p.n);}).join(' and '),why=[];
  why.push(['g','You get '+r.get.map(function(p){return p.n;}).join(' + '),r.get.map(function(p){return [p.pos,p.tm,p.rl&&rlTxt(p.rl)].filter(Boolean).join(' \u00b7 ');}).join('; ')]);
  why.push(['n','You give '+r.give.map(function(p){return p.n;}).join(' + '),r.give.map(function(p){return [p.pos,p.tm,p.rl&&rlTxt(p.rl)].filter(Boolean).join(' \u00b7 ');}).join('; ')]);
  if(needHelp(r))why.push(['g','Helps your '+NEED_W[teamNeeds().weak],'Your thinnest group in the league.']);
  var risk='',gS=+((D.rules&&D.rules.lineup&&D.rules.lineup.G)||2),gIds=r.give.map(function(p){return p.id;});
  if(r.give.some(function(p){return p.grp==='G';})&&(D.mine||[]).filter(function(p){return p.grp==='G'&&okP(p)&&gIds.indexOf(p.id)<0;}).length+r.get.filter(function(p){return p.grp==='G';}).length<gS)
    risk='It leaves you one goalie short, so you\u2019d need to pick one up. If you\u2019d rather not stream goalies, skip it.';
  r.get.forEach(function(p){var t=luckTag(p,false);if(t&&!t.good&&!risk)risk=lastName(p.n)+' has '+t.why;});
  if(!risk&&r.c2<0)risk='It costs them about '+f(-r.c2,1)+' a week, so they may want a small sweetener.';
  return {v:'Ask for '+gn,cls:'good',pill:'<span class="rr-g good">'+sgn(r.c1,1)+' pts a week</span>',sub:'from '+r.team.name+(r.c2>=0?' \u00b7 they\u2019d likely say yes':' \u00b7 leans your way'),
    why:why,risk:risk,strip:[[sgn(r.c1,1),'You, a week'],[sgn(r.c2,1),'Them, a week'],[r.kind,'Deal']],
    acts:[['Open in Trade lab','data-aklab="'+r.give.map(function(p){return p.id;}).join('+')+','+r.get.map(function(p){return p.id;}).join('+')+','+r.team.id+'"',1]],fu:['luck','thin']};
}
function akThin(){
  var N=null;try{N=teamNeeds();}catch(e){}
  if(!N)return {v:'',cls:'fact',note:'Couldn\u2019t rank the lineups right now.'};
  var me=null;(D.teams||[]).forEach(function(t){if(t.me)me=t;});var n=(D.teams||[]).length,G=[['F','Forwards'],['D','Defense'],['G','Goalies']],rows=[];
  G.forEach(function(x){var g=N.g[x[0]],rk=g&&me&&g.rk?g.rk[me.id]:null;rows.push([esc(x[1]),'Top '+NEED_N[x[0]]+' healthy, rest-of-season points a week',rk?cfgOrd(rk)+'<small>of '+n+'</small>':'-']);});
  var sc=akSc(),o={cls:sc?'fact':'good',rh:['Group','League rank'],rows:rows,fu:sc?['luck','hot']:['trade','hot']};
  if(sc){o.note='<b>Where your lineup ranks</b> in your league, group by group.';return o;}
  if(N.weak){o.v={F:'Forwards are',D:'Defense is',G:'Goalies are'}[N.weak]+' thinnest';o.cls='even';o.note='That\u2019s where a trade helps most. The Trade finder can show only deals that make it better.';o.acts=[['Find deals that fix it','data-akgo="league/trade"',1]];}
  else{o.v='No real hole';o.note='Every group ranks in the top half of your league, so trade for value, not need.';}
  return o;
}
function akAp(){
  var T=(CFG.ap&&CFG.ap.today)||[];
  if(!T.length)return {v:'Nothing yet today',cls:'even',note:'I set your lineup before each night\u2019s first game. What I set shows up here and on Today.',fu:['goalie','week']};
  return {v:T.length===1?'One change today':T.length+' changes today',cls:'good',note:'You can still change any of it in '+pfN()+' until puck drop.',
    rh:['Change','Time'],rows:T.slice().reverse().map(function(r){return [esc(r.what),'Set in '+pfN(),esc(lvApTime(r.at))];}),fu:['goalie','week']};
}
/* a player: who he is to you (yours, a free agent, someone else's) and the facts, with a call on Coach/Autopilot */
function akPlayer(id){
  var p=ALL[id];if(!p)return {v:'',cls:'fact',note:'Couldn\u2019t find that player.'};
  var own=ownerTeam(p.id),mine=!!(own&&own.me),fa=!own,P=akPlan(),sc=akSc(),why=[],risk='',v='',cls='even',note='',acts=[];
  var drop=P&&P.moves.filter(function(m){return m.drop&&m.drop.id===p.id;})[0],add=P&&P.moves.filter(function(m){return m.add&&m.add.id===p.id;})[0];
  var lk=luckOf(p),inj=p.inj&&p.inj!=='ACTIVE';
  if(p.rl&&p.grp!=='G')why.push(['n',(ltRole(p)||rlTxt(p.rl)).replace(/^./,function(c){return c.toUpperCase();})+(p.tm?' for '+p.tm:''),'']);
  if(p.grp==='G'&&p.svp!=null)why.push(['n',f(p.svp,3).replace(/^0/,'')+' save % \u00b7 '+f(p.gaa,2)+' GAA',(p.sp!=null?Math.round(p.sp*100)+'% of starts expected':'')]);
  if(p.toi5!=null&&p.tr!=null&&p.grp!=='G')why.push([p.tr>=1?'g':p.tr<=-1?'o':'n','Ice time '+f(p.toi5,1)+' min a night','Last 5 games, '+(Math.abs(p.tr)<0.3?'right at':sgn(p.tr,1)+' min vs')+' his season average.']);
  if(lk)why.push([lk.hot?'o':'g',lk.hot?'Running hot':'Running cold',lk.why]);
  if(inj)why.push(['o',injLabel(p.inj),retDays(p)!=null?'Due back in about '+retDays(p)+' day'+(retDays(p)===1?'':'s')+'.':'']);
  var strip=[[f(p.rec,1),'Pts/gm, 15 days'],[f(p.ppg,1),'Season'],[p.g7!=null?p.g7:'-','Games next 7']];
  if(!sc){
    if(mine){
      if(drop){v='Next to go';cls='bad';note='He\u2019s the drop in your plan, for '+akPl(ALL[drop.add.id]||drop.add)+', '+((tdDayWord(drop.t)||dayShort(drop.day)).replace(/^Tomorrow$/,'tomorrow'))+'.';
        if(drop.why_drop&&drop.why_drop[0])why.unshift(['n','Why him',drop.why_drop[0]]);acts.push(['See the move','data-akgo="moves/plan"',1]);}
      else if(inj){v='Hold for now';note='Injured players keep their value. Unless you need the spot this week, wait for news.';}
      else if(lk&&lk.hot){v='Sell high';cls='good';note='He\u2019s scoring above his chances. Another manager may pay for the streak.';acts.push(['Find a trade for him','data-aktf="'+p.id+'"',1]);}
      else if(lk){v='Hold, he\u2019s due';cls='good';note='His chances are better than his points. Selling now would sell low.';}
      else if(p.tr!=null&&p.tr<=-1.5){v='Watch his minutes';note='His ice time is sliding. If it keeps going, he\u2019s a drop candidate.';}
      else if(p.rec!=null&&p.ppg!=null&&p.rec>=p.ppg+0.4){v='Riding a hot run';cls='good';note='Keep him in your lineup while it lasts.';}
      else{v='Keep him rolling';cls='good';note='Nothing in his role, minutes or luck says to move him.';}
    }else if(fa){
      var low=(D.mine||[]).filter(function(q){return q.grp===p.grp&&okP(q)&&q.out!=null;}).sort(function(a,b){return a.out-b.out;})[0];
      var look=((D.brief&&D.brief.items)||[]).some(function(x){return x.k==='look'&&x.id===p.id;});
      if(add){v='Add him '+((D.clock.dates[add.t]===etToday())?'today':(tdDayWord(add.t)||dayShort(add.day)).replace(/^Tomorrow$/,'tomorrow'));cls='good';
        note='He\u2019s in your plan, for '+esc(lastN(add.drop.n))+'. '+gT(add.gain)+' this week.';acts.push(['See the move','data-akgo="moves/plan"',1]);}
      else if(inj){v='Not while he\u2019s hurt';note='Check back once he\u2019s cleared.';}
      else if(look||(low&&p.out!=null&&p.out>low.out+0.15&&(p.tr||0)>=0)){v='Worth a look';cls='good';
        note=low?'He projects above '+akPl(low)+', your lowest '+(p.grp==='D'?'D':p.grp==='G'?'goalie':'forward')+' ('+f(p.out,1)+' to '+f(low.out,1)+' a game). Your call.':'Your call.';}
      else{v='Not over who you have';note=low?'Your lowest '+(p.grp==='D'?'D':p.grp==='G'?'goalie':'forward')+', '+akPl(low)+', projects '+f(low.out,1)+' a game to his '+f(p.out,1)+'.':'';}
    }else{
      var t=luckTag(p,false);
      if(t&&t.good){v='Buy low';cls='good';note='His chances are better than his points, so '+esc(own.name)+' may undervalue him.';}
      else if(t){v='Running hot';note='His points are ahead of his chances. Paying for the streak is risky.';}
      else{v='On '+own.name;note='Here\u2019s where he stands. See what a deal for him would take.';}
      acts.push(['Find a trade for him','data-aktf="'+p.id+'"',1]);
    }
  }
  if(sc)note='<b>'+esc(fa?'Free agent':mine?'On your team':'On '+own.name)+'</b> \u00b7 '+esc([p.pos,p.tm].filter(Boolean).join(' \u00b7 '))+(p.own!=null?' \u00b7 '+f(p.own,0)+'% rostered':'');
  acts.push(['Player card','data-tpl="'+p.id+'"',!acts.length]);
  return {v:sc?p.n:v,cls:sc?'fact pl':cls,sub:sc?'':p.n+' \u00b7 '+[p.pos,p.tm].join(' \u00b7 ')+(fa?' \u00b7 free agent':mine?'':' \u00b7 '+own.name),note:note,why:why,risk:risk,strip:strip,acts:acts,fu:['pick']};
}
function akAnswer(id){
  try{
    if(/^p:/.test(id))return akPlayer(+id.slice(2));
    return ({add:akAdd,close:akClose,week:akWeek,hot:akHot,goalie:akGoalie,luck:akLuck,trade:akTrade,thin:akThin,ap:akAp}[id]||akWeek)();
  }catch(e){if(window.console)console.warn('ask',id,e);return {v:'',cls:'fact',note:'I couldn\u2019t work that one out from today\u2019s numbers. Try again after the next update.'};}
}
function akAsked(id){if(/^p:/.test(id)){var p=ALL[+id.slice(2)];return p?(akSc()?'Tell me about '+lastName(p.n):'What\u2019s your read on '+lastName(p.n)+'?'):'';}
  if(id==='close'){var P=akPlan(),m=P&&P.moves[0];return m&&m.close?'Why not '+m.close.n+'?':'';}
  return akQ(id);}
/* ---------- drawing ---------- */
function akCard(a){
  var h='<div class="ak-a rr-'+(a.cls||'even').split(' ')[0]+(/\bpl\b/.test(a.cls||'')?' ak-apl':'')+'"><div class="rr-h"><span class="rr-ic">'+RR_IC+'</span><span>Ryft</span>'+(a.conf?'<em>'+esc(a.conf)+'</em>':'')+'</div>';
  if(a.v)h+='<div class="rr-v">'+esc(a.v)+'</div>';
  if(a.pill||a.sub)h+='<div class="ak-pl1">'+(a.pill||'')+(a.sub?'<span>'+esc(a.sub)+'</span>':'')+'</div>';
  if(a.note)h+='<p class="ak-n">'+a.note+'</p>';
  if(a.why&&a.why.length){h+='<div class="ak-w">';a.why.forEach(function(w){h+='<div class="rr-l"><i class="rr-d '+(w[0]||'g')+'"></i><div><b>'+esc(w[1])+'</b>'+(w[2]?'<span>'+esc(w[2])+'</span>':'')+'</div></div>';});
    if(a.risk)h+='<div class="rr-l rr-r"><i class="rr-d o"></i><div><b>What would change my mind</b><span>'+esc(a.risk)+'</span></div></div>';h+='</div>';}
  else if(a.risk)h+='<div class="ak-w"><div class="rr-l rr-r"><i class="rr-d o"></i><div><b>What would change my mind</b><span>'+esc(a.risk)+'</span></div></div></div>';
  if(a.rows&&a.rows.length){h+='<div class="ak-t">'+(a.rh?'<div class="ak-th"><span>'+esc(a.rh[0])+'</span><span>'+esc(a.rh[1])+'</span></div>':'');
    a.rows.forEach(function(r){h+='<div class="ak-tr"><div><b>'+r[0]+'</b>'+(r[1]?'<span>'+r[1]+'</span>':'')+'</div>'+(r[2]!==''?'<em>'+r[2]+'</em>':'')+'</div>';});h+='</div>';}
  if(a.strip&&a.strip.length)h+='<div class="ak-s">'+a.strip.map(function(s){return '<div><b'+(String(s[0]).length>7?' class="sm"':'')+'>'+esc(String(s[0]))+'</b><span>'+esc(s[1])+'</span></div>';}).join('')+'</div>';
  if(a.acts&&a.acts.length)h+='<div class="ak-ac">'+a.acts.map(function(x){return '<button type="button" class="'+(x[2]?'ak-b1':'ak-b2')+'" '+x[1]+'>'+esc(x[0])+'</button>';}).join('')+'</div>';
  return h+'<div class="ak-ft">'+(akSc()?'Facts only \u00b7 ':'From your league\u2019s numbers \u00b7 ')+'updated '+esc(String(D.updated||'').replace(/^.*?,\s*/,''))+'</div></div>';
}
function akFu(ids,asked){
  var seen={};asked.forEach(function(x){seen[x]=1;});
  var o=(ids||[]).filter(function(x){return x==='pick'||(!seen[x]&&akAsked(x));}).slice(0,2);
  if(!o.length)return '';
  return '<div class="ak-fu">'+o.map(function(x){return x==='pick'?'<button type="button" class="ak-c ak-cpk" data-akpick="1">'+SF.players+'Another player</button>':'<button type="button" class="ak-c" data-akq="'+x+'">'+esc(akAsked(x))+'</button>';}).join('')+'</div>';
}
function akTurn(e,i,asked){
  return '<div class="ak-turn" data-i="'+i+'"><div class="ak-u"><span>'+esc(e.q)+'</span></div>'+(e.a?akCard(e.a)+akFu(e.a.fu,asked):akWaitCard())+'</div>';
}
/* "Who should I trade for?" weighs every deal in the league (tfWarm). It is usually done in the background long before
   anyone asks; if not, the tile says Ryft is on it and the answer card shows a progress line, then fills in place. */
function akWaitHint(){return '<span class="ak-h ak-h-wait"><i></i>Checking deals\u2026</span>';}
function akWaitCard(){var n=tfOthers().length;
  return '<div class="ak-a rr-even ak-wait"><div class="rr-h"><span class="rr-ic">'+RR_IC+'</span><span>Ryft</span></div>'
    +'<div class="rr-v">Running the numbers</div><p class="ak-n">Weighing every deal with the '+(n||'other')+' teams in your league. It only takes this long the first time after an update.</p>'
    +'<div class="ak-pg"><i style="transform:scaleX('+tfProg().toFixed(3)+')"></i></div><div class="ak-ft">From your league\u2019s numbers</div></div>';}
function akTfTick(){var bx=akBox(),b=bx&&bx.querySelector('.ak-wait .ak-pg i');if(b)b.style.transform='scaleX('+tfProg().toFixed(3)+')';}
/* the league search finished: fill the trade tile's line and any answer that was waiting on it, in place */
function akTfReady(){
  AK.log.forEach(function(e){if(e.id==='trade'&&!e.a)e.a=akAnswer('trade');});
  var bx=akBox();if(!bx)return;
  var tl=bx.querySelector('.ak-tile[data-akq="trade"] .ak-h-wait');
  if(tl&&AK.pre&&!AK.pre.trade){var a=AK.pre.trade=akAnswer('trade'),w=document.createElement('div');w.innerHTML=akHintHtml(akHint('trade',a));
    var h=w.firstChild;if(h){tl.replaceWith(h);if(!RM&&h.animate)h.animate([{opacity:0,transform:'translateY(3px)'},{opacity:1,transform:'none'}],{duration:320,easing:'ease-out'});}}
  var lg=bx.querySelector('.ak-log');
  [].forEach.call(bx.querySelectorAll('.ak-turn'),function(t){
    var wc=t.querySelector('.ak-wait'),n=+t.getAttribute('data-i'),e=AK.log[n];if(!wc||!e||!e.a)return;
    var asked=AK.log.slice(0,n).map(function(x){return x.id;}),w=document.createElement('div');
    w.innerHTML=akCard(e.a)+(lg&&t===lg.lastElementChild?akFu(e.a.fu,asked):'');
    wc.replaceWith.apply(wc,[].slice.call(w.childNodes));
    var c=t.querySelector('.ak-a');if(c&&!RM&&c.animate)c.animate([{opacity:0,transform:'translateY(8px) scale(.99)'},{opacity:1,transform:'none'}],{duration:420,easing:'cubic-bezier(.2,.8,.2,1)'});
  });
}
function akChips(){
  /* the tray never repeats a question: the follow-ups live under the answer, and the tray is just the player search (the way back is Ryft's mark at the top, or a swipe from the left edge)
     (user, 2026-12-19: "what's up with the duplicate questions here", the same question under the answer and in the tray) */
  return '<button type="button" class="ak-c ak-cpk ak-tsf" data-akpick="1">'+SF.players+'Ask about any player</button>';
}
/* question glyphs: one ice style, drawn for what each question is about (no stock tiles) */
var AK_IC={
  add:'<svg viewBox="0 0 28 28"><circle class="s" cx="11.5" cy="9.5" r="4"/><path class="s" d="M4 22.5c.6-3.8 3.7-6.3 7.5-6.3 1.4 0 2.7.3 3.8.9M21 15.5v7M17.5 19h7"/></svg>',
  week:'<svg viewBox="0 0 28 28"><path class="s" d="M4.5 19.5l5.5-5.5 4 4 8.5-8.5M17 9.5h5.5V15"/></svg>',
  hot:'<svg viewBox="0 0 28 28"><path class="s" d="M14 24c-4.4 0-7.5-3-7.5-7.1 0-3.4 2.1-5.6 3.9-7.6.3 2.1 1.4 3.4 2.7 4 .2-3.9 1.8-7.1 4.6-9.3-.3 3.4 1 5.7 2.6 7.6 1.3 1.6 1.7 3.2 1.7 5.2 0 4.2-3.3 7.2-8 7.2z"/><path class="s" d="M14 24c-1.8 0-3-1.3-3-3 0-1.6 1.1-2.6 2.3-3.7.3 1.2 1 1.8 1.8 2.1.6-.8 1-1.7 1-2.8 1 1 1.9 2.4 1.9 4.2 0 1.9-1.6 3.2-4 3.2z"/></svg>',
  goalie:'<svg viewBox="0 0 28 28"><path class="s" d="M14 3.8c3.6 0 6.8 1.2 6.8 3.4v6.4c0 4.8-2.9 8.7-6.8 10.6-3.9-1.9-6.8-5.8-6.8-10.6V7.2c0-2.2 3.2-3.4 6.8-3.4z"/><path class="s" d="M10.3 10.2h2.4M15.3 10.2h2.4M10 14.6h8M11 18.2h6M14 14.6v6.6"/></svg>',
  luck:'<svg viewBox="0 0 28 28"><path class="s" d="M12.4 4.5h3.2l7.9 7.9c.9.9.9 2.3 0 3.2l-7.9 7.9c-.9.9-2.3.9-3.2 0L4.5 15.6c-.9-.9-.9-2.3 0-3.2zM14 9.5v9M16.6 11.3c-.5-.8-1.5-1.2-2.6-1.2-1.4 0-2.5.7-2.5 1.8 0 2.6 5.3 1.4 5.3 4.2 0 1.1-1.2 1.9-2.8 1.9-1.2 0-2.3-.5-2.8-1.3"/></svg>',
  trade:SF.swap,
  thin:'<svg viewBox="0 0 28 28"><path class="s" d="M14 4.5l9.5 4.8L14 14 4.5 9.3zM4.5 14l9.5 4.7 9.5-4.7M4.5 18.7l9.5 4.8 9.5-4.8"/></svg>',
  ap:'<svg viewBox="0 0 28 28"><circle class="s" cx="14" cy="14" r="9.5"/><path class="s" d="M9.5 14.3l3 3 6-6.3"/></svg>'
};
/* the live line under each question: the answer's own verdict, so the hint and the answer never disagree */
function akHint(id,a){
  if(!a)return null;var sc=akSc(),n=(a.rows||[]).length,t='',tone=a.cls==='good'?'good':a.cls==='bad'?'bad':'even';
  if(id==='add')t=a.m?'Add '+lastN(a.m.add.n)+' \u00b7 '+gT(a.m.gain||0):sc?(n?n+' free with games left':'Nobody free with games left'):a.v;
  else if(id==='week'){var pc=/(\d+)%/.exec(a.pill||a.v||'');t=pc?pc[1]+'% to win':a.v;if(pc)tone=+pc[1]>=60?'good':+pc[1]<=40?'bad':'even';}
  else if(sc){t=id==='hot'?(n?n+' above season pace':'Nobody yet'):id==='goalie'?(n?n+' playing tonight':'Off tonight'):id==='luck'?(n?n+' on a luck run':'No luck runs'):id==='thin'?'Ranked against your league':a.v;tone='fact';}
  else t=a.v;
  return t?{t:t,tone:tone}:null;
}
function akHintHtml(h){return h?'<span class="ak-h ak-h-'+h.tone+'"><i></i>'+esc(h.t)+'</span>':'';}
/* before the first question: one featured question with Ryft's live read, the rest as tiles, and a player search on top */
function akStart(){
  var qs=akQs(),pre=AK.pre={};
  qs.forEach(function(x){if(x.id!=='trade'||tfAllDone())pre[x.id]=akAnswer(x.id);});
  var hero=pre.add&&pre.add.m?'add':'week',rest=qs.filter(function(x){return x.id!==hero;}),hq=qs.filter(function(x){return x.id===hero;})[0];
  var h='<div class="ak-st"><div class="ak-pkr ak-sf"><div class="ak-sfr"><label class="ak-pin">'+SF.players+'<input type="search" id="akPq" placeholder="Ask about any player" autocomplete="off" autocorrect="off" autocapitalize="words" enterkeyhint="search"></label>'
    +'<button type="button" class="ak-cx" data-akcx="1">Cancel</button></div><div class="ak-sfo"><div class="ak-pkh">Your team</div><div class="ak-pks"></div></div></div>'
    +'<div class="ak-qs">';
  if(hq)h+='<button type="button" class="ak-hero" data-akq="'+hq.id+'"><span class="ak-ho">'+AK_IC[hq.id]+'</span><span class="ak-hm"><b>'+esc(hq.q)+'</b>'+akHintHtml(akHint(hq.id,pre[hq.id]))+'</span><span class="ak-ha">'+SF.chev+'</span></button>';
  h+='<div class="ak-g'+(rest.length%2?' odd':'')+'">'+rest.map(function(x){return '<button type="button" class="ak-tile" data-akq="'+x.id+'"><span class="ak-to">'+(AK_IC[x.id]||SF.chev)+'</span><b>'+esc(x.q)+'</b>'+(pre[x.id]||x.id!=='trade'?akHintHtml(akHint(x.id,pre[x.id])):akWaitHint())+'</button>';}).join('')+'</div></div></div>';
  return h;
}
function akHtml(){
  var sc=akSc(),asked=[],log='';
  AK.log.forEach(function(e,i){log+=akTurn(e,i,asked.slice());asked.push(e.id);});
  /* once an answer is up, Ryft's mark and title are the way back to the questions (user, 2026-12-19: "tapping the top
     left Ryft logo takes you back to the main question page"), with a chevron and "All questions" saying so */
  return '<div class="mhead ak-hd"><div class="ak-hl'+(AK.log.length?' on':'')+'" data-akhome="1" role="button" aria-label="Back to all questions"><span class="ak-bc">'+SF.chev+'</span><span class="rr-ic ak-orb">'+RR_IC+'</span><div class="pc-id"><b>Ask Ryft</b>'
    +'<span class="muted ak-sub"><span class="ak-s1">'+(sc?'Facts only. Every call is yours':'Your assistant')+'</span><span class="ak-s2">All questions</span></span></div></div><button class="x" id="mx">&times;</button></div>'
    +'<div class="ak"><p class="ak-op">'+akOpener()+'</p><div class="ak-log">'+log+'</div>'+(AK.log.length?'':akStart())+'<div class="ak-pk" hidden></div></div>'
    +'<div class="ak-tray'+(AK.log.length?'':' off')+'"><div class="ak-cs">'+akChips()+'</div></div>';
}
function akOpen(){
  if(AK.v!==D.v){AK.log=[];AK.v=D.v;}
  var bx=sheetShow(akHtml());if(!bx)return;
  bx.classList.add('ak-box');
  if(typeof hap==='function')hap('sel');
  if(!tfAllDone())setTimeout(function(){tfWarm(false,akTfReady);},RM?0:450);
  if(AK.log.length)requestAnimationFrame(function(){var t=bx.querySelector('.ak-turn:last-child');if(t)bx.scrollTop=Math.max(0,t.offsetTop-akTop(bx));});
}
/* how far down the sticky header reaches, so a new question lands just under it */
function akTop(bx){var h=bx.querySelector('.ak-hd'),g=bx.querySelector('.grab');return (h?h.offsetHeight:90)+(g?g.offsetHeight:0)+20-18;}
function akBox(){return document.querySelector('#modal.open .ak-box');}
function akAsk(id){
  var bx=akBox();if(!bx)return;
  var q=akAsked(id);if(!q)return;
  var wait=id==='trade'&&!(AK.pre&&AK.pre.trade)&&!tfAllDone();
  var a=wait?null:((AK.pre&&AK.pre[id])||akAnswer(id)),asked=AK.log.map(function(e){return e.id;}),i=AK.log.length;
  if(wait)tfWarm(true,akTfReady);
  AK.log.push({id:id,q:q,a:a});
  var lg=bx.querySelector('.ak-log'),st=bx.querySelector('.ak-st'),pk=bx.querySelector('.ak-pk'),tr=bx.querySelector('.ak-tray');
  AK.pre={};if(st)st.remove();if(pk){pk.hidden=true;pk.innerHTML='';}
  var hl=bx.querySelector('.ak-hl');if(hl)hl.classList.add('on');
  /* the follow-ups under the last answer step aside; the new turn takes their place */
  [].forEach.call(lg.querySelectorAll('.ak-fu'),function(x){x.remove();});
  var w=document.createElement('div');w.innerHTML=akTurn({q:q,a:a},i,asked);var t=w.firstChild;
  if(!RM)t.classList.add('ak-in');
  lg.appendChild(t);
  if(tr){tr.classList.remove('off');tr.querySelector('.ak-cs').innerHTML=akChips();tr.querySelector('.ak-cs').scrollLeft=0;}
  if(typeof hap==='function')hap('sel');
  var y=Math.max(0,t.offsetTop-akTop(bx));
  try{bx.scrollTo({top:y,behavior:RM?'auto':'smooth'});}catch(e){bx.scrollTop=y;}
}
/* "A player...": your roster first, then type any name */
function akPickHtml(){
  var q=AK.pq.trim().toLowerCase(),L;
  if(q.length>=2)L=Object.keys(ALL).map(function(k){return ALL[k];}).filter(function(p){return p&&p.n&&p.n.toLowerCase().indexOf(q)>=0;})
    .sort(function(a,b){var ao=ownerTeam(a.id),bo=ownerTeam(b.id);return ((bo&&bo.me)?1:0)-((ao&&ao.me)?1:0)||(b.own||0)-(a.own||0);}).slice(0,6);
  else L=(D.mine||[]).slice().sort(function(a,b){return (b.out||0)-(a.out||0);});
  return '<div class="ak-pkr"><div class="ak-pin">'+SF.players+'<input type="search" id="akPq" placeholder="Any player" autocomplete="off" autocapitalize="words" value="'+esc(AK.pq)+'"></div>'
    +'<div class="ak-pkh">'+(q.length>=2?'Players':'Your team')+'</div><div class="ak-pks'+(q.length>=2?' q':'')+'">'
    +L.map(function(p){var o=ownerTeam(p.id);return '<button type="button" class="ak-c ak-cp" data-akp="'+p.id+'">'+esc(q.length>=2?p.n:lastName(p.n))+(q.length>=2?'<small>'+esc([p.pos,p.tm,o?(o.me?'yours':''):'FA'].filter(Boolean).join(' \u00b7 '))+'</small>':'')+'</button>';}).join('')
    +(L.length?'':'<span class="ak-none">No player by that name</span>')+'</div></div>';
}
function akPick(){
  var bx=akBox();if(!bx)return;var pk=bx.querySelector('.ak-pk');if(!pk)return;
  AK.pq='';pk.innerHTML=akPickHtml();pk.hidden=false;
  if(!RM){pk.classList.remove('ak-in');void pk.offsetWidth;pk.classList.add('ak-in');}
  var y=Math.max(0,pk.offsetTop-akTop(bx));try{bx.scrollTo({top:y,behavior:RM?'auto':'smooth'});}catch(e){bx.scrollTop=y;}
}
function akGo(fn){sheetCloseNow();fn();}
/* back to the question screen: the answers slide away to the right and the questions come in from the left, like a pop */
function akHome(){
  var bx=akBox();if(!bx||!AK.log.length)return;
  AK.log=[];AK.pq='';SH.dir='l';sheetShow(akHtml());
  var b=akBox();if(b){b.scrollTop=0;b.classList.add('ak-box');}
  if(typeof hap==='function')hap('sel');
  if(!tfAllDone())tfWarm(false,akTfReady);
}
/* a swipe from the left edge does the same, following the finger */
(function(){
  var S=null;
  document.addEventListener('touchstart',function(e){var bx=akBox();if(!bx||!AK.log.length||e.touches.length!==1)return;
    var x=e.touches[0].clientX;if(x>28)return;S={x:x,y:e.touches[0].clientY,dx:0,on:false,bx:bx,el:bx.querySelector('.ak'),tr:bx.querySelector('.ak-tray')};},{passive:true});
  document.addEventListener('touchmove',function(e){if(!S)return;var t=e.touches[0],dx=t.clientX-S.x,dy=t.clientY-S.y;
    if(!S.on){if(Math.abs(dy)>10&&Math.abs(dy)>Math.abs(dx)){S=null;return;}if(dx<10)return;S.on=true;}
    if(e.cancelable)e.preventDefault();S.dx=Math.max(0,dx);
    var v='translateX('+S.dx+'px)',o=String(Math.max(.35,1-S.dx/500));
    [S.el,S.tr].forEach(function(n){if(n){n.style.transition='none';n.style.transform=v;n.style.opacity=o;}});},{passive:false});
  function end(){if(!S)return;var s=S;S=null;if(!s.on)return;
    var go=s.dx>90;[s.el,s.tr].forEach(function(n){if(!n)return;n.style.transition='transform .32s cubic-bezier(.2,.8,.2,1),opacity .25s';
      n.style.transform=go?'translateX(100%)':'';n.style.opacity=go?'0':'';});
    if(go)setTimeout(akHome,RM?0:180);else setTimeout(function(){[s.el,s.tr].forEach(function(n){if(n)n.style.transition='';});},340);}
  document.addEventListener('touchend',end,{passive:true});document.addEventListener('touchcancel',end,{passive:true});
})();
document.addEventListener('input',function(e){var t=e.target;if(!t||t.id!=='akPq')return;AK.pq=t.value;
  akPkFill(t.closest('.ak-pkr'));});
/* refresh a picker's list in place (the field keeps focus and the keyboard stays up) */
function akPkFill(pk){if(!pk)return;var w=document.createElement('div');w.innerHTML=akPickHtml();
  var a=pk.querySelector('.ak-pks'),b=w.querySelector('.ak-pks'),h=pk.querySelector('.ak-pkh');if(a&&b){a.innerHTML=b.innerHTML;a.className=b.className;}if(h)h.textContent=w.querySelector('.ak-pkh').textContent;}
/* the search field on the opening screen: focusing it swaps the questions for your team, typing finds anyone */
document.addEventListener('focusin',function(e){var t=e.target;if(!t||t.id!=='akPq')return;var st=t.closest('.ak-st');if(!st||st.classList.contains('srch'))return;
  AK.pq=t.value||'';akPkFill(t.closest('.ak-pkr'));st.classList.add('srch');if(!RM){st.classList.remove('ak-in');void st.offsetWidth;st.classList.add('ak-in');}});
function akSfClose(){var bx=akBox(),st=bx&&bx.querySelector('.ak-st');if(!st)return;var i=st.querySelector('#akPq');AK.pq='';if(i){i.value='';i.blur();}st.classList.remove('srch');}
document.addEventListener('click',function(e){var t=e.target;if(!t||!t.closest)return;
  if(t.closest('#akbtn')){akOpen();return;}
  if(!t.closest('.ak-box'))return;
  var b=t.closest('[data-akq]');if(b){akAsk(b.getAttribute('data-akq'));return;}
  if(t.closest('[data-akpick]')){akPick();return;}
  if(t.closest('[data-akcx]')){akSfClose();return;}
  if(t.closest('.ak-hl.on')){akHome();return;}
  b=t.closest('[data-akp]');if(b){var inp=document.getElementById('akPq');if(inp)inp.blur();akAsk('p:'+b.getAttribute('data-akp'));return;}
  b=t.closest('[data-akgo]');if(b){var g=b.getAttribute('data-akgo');akGo(function(){showTab(g);});return;}
  b=t.closest('[data-akmu]');if(b){var gi=+b.getAttribute('data-akmu');shOver(function(){muOpen(gi);});return;}
  b=t.closest('[data-akcmp]');if(b){var ids=b.getAttribute('data-akcmp').split(',');if(ALL[ids[0]]&&ALL[ids[1]])cmpOpen(ALL[ids[0]],ALL[ids[1]]);return;}
  b=t.closest('[data-aklab]');if(b){var pr=b.getAttribute('data-aklab').split(',');akGo(function(){showTab('league/trade');setTimeout(function(){openInLab(pr[0].split('+').map(Number),pr[1].split('+').map(Number),+pr[2]);},60);});return;}
  b=t.closest('[data-aktf]');if(b){var id=+b.getAttribute('data-aktf');akGo(function(){showTab('league/trade');setTimeout(function(){
    if(TF.mode==='t')tfMode('p');TF.id=id;TF.q='';var qi=$('#finderQ');if(qi)qi.value='';finderRender();var c=$('#finderOut');if(c&&c.scrollIntoView)c.scrollIntoView({behavior:'smooth',block:'start'});},60);});return;}
});
function bfHtml(){
  var I=bfItems();if(!I.length||!bfShown())return '';
  var at=D.brief.at?'As of '+etTime(D.brief.at):'';
  var h='<div class="sec bf"><div class="rr bf-c"><div class="rr-h"><span class="rr-ic">'+RR_IC+'</span><span>Your brief</span></div>';
  I.forEach(function(x,i){
    var b=esc(x.b),pc='';
    /* the whole item opens its story; his card is a link inside the story, so a tap never does two different things */
    if(x.id&&ALL[x.id]){if(x.d)pc='<a class="pl bf-pc" data-noav="1" data-id="'+x.id+'">'+esc(lastName(ALL[x.id].n))+'\u2019s card \u203a</a>';
      else b=b.replace(esc(ALL[x.id].n),'<a class="pl" data-noav="1" data-id="'+x.id+'">'+esc(ALL[x.id].n)+'</a>');}
    /* brief means brief (user, 2026-12-18: "This explanation is long and this 'brief' isn't so brief"): a headline and
       one short line; the rest of the story (x.d) opens in place when you tap the item */
    var dx=x.d?' data-bfx="1" role="button" tabindex="0" aria-expanded="false"':'';
    h+='<div class="rr-l bf-l'+(x.d?' bf-x':'')+'"'+dx+'><span class="bf-n bf-'+esc(x.k)+'">'+(i+1)+'</span><div class="bf-m"><b>'+b+'</b>'+(x.t?'<span>'+esc(x.t)+'</span>':'')
      +(x.d?'<div class="bf-d"><div><span>'+esc(x.d)+pc+'</span></div></div>':'')+'</div>'+(x.d?'<span class="rchev bf-cv" aria-hidden="true">'+SF.chev+'</span>':'')+'</div>';});
  /* the foot is one row, like the rows above it (user, 2026-12-18: a lone "Got it" left "lotta dead space"): when it was
     written on the left, Got it on the right */
  h+='<div class="bf-ft"><span class="bf-at">'+esc(at)+'</span><button type="button" class="bf-ok" data-bfok="1">'
    +'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7"/></svg>Got it</button></div>';
  return h+'</div></div>';
}
function bfDismiss(btn){
  bfMark();
  BF.open=false;
  var sec=btn.closest('.bf');pzHead();
  if(sec)bfFold(sec);
}
function bfFold(sec){
  var h=sec.offsetHeight,cs=getComputedStyle(sec),mb=parseFloat(cs.marginBottom)||0;
  sec.style.overflow='hidden';
  var a=sec.animate([{height:h+'px',marginBottom:mb+'px',opacity:1,transform:'scale(1)'},{height:'0px',marginBottom:'0px',opacity:0,transform:'scale(.97)'}],
    {duration:matchMedia('(prefers-reduced-motion: reduce)').matches?1:380,easing:'cubic-bezier(.32,.72,0,1)',fill:'forwards'});
  a.onfinish=function(){sec.remove();};
}
function bfReopen(){BF.open=true;if(bfSeen())bfMark();if(UI.view==='today')uiToday();var s=document.querySelector('.bf');if(s){s.animate([{opacity:0,transform:'translateY(-8px)'},{opacity:1,transform:'none'}],{duration:320,easing:'cubic-bezier(.32,.72,0,1)'});}}
document.addEventListener('click',function(e){var t=e.target;if(!t||!t.closest)return;
  var b=t.closest('[data-bfok]');if(b){bfDismiss(b);return;}
  var x=t.closest('[data-bfx]');if(x&&!t.closest('a.pl')){bfToggle(x);return;}
  if(t.closest('[data-bfre]'))bfReopen();});
document.addEventListener('keydown',function(e){var x=e.target&&e.target.closest&&e.target.closest('[data-bfx]');
  if(x&&(e.key==='Enter'||e.key===' ')){e.preventDefault();bfToggle(x);}});
function bfToggle(x){var o=!x.classList.contains('open');x.classList.toggle('open',o);x.setAttribute('aria-expanded',o?'true':'false');}
function pzRivalHtml(){
  var t=pzRivalTeam(),me=apMe();if(!t)return '';
  var S=D.sb,gi=-1;if(S&&S.games)S.games.forEach(function(g,i){if(gi<0&&(g.a===t.id||g.b===t.id))gi=i;});
  var sub=[],right='';
  if(gi>=0){var g=muG(S.games[gi],S),a=g.a===t.id,oid=a?g.b:g.a;if(me&&oid===me.id)return '';
    var ts=a?g.as:g.bs,os=a?g.bs:g.as,w=muWin(g),wp=a?w.a:w.b,ov=muOver();
    sub.push('vs '+muTeam(oid).name);
    right='<span class="pz-r"><span class="pz-sc"><b'+(ts<os?' class="dim"':'')+'>'+f(ts,1)+'</b><i></i><b'+(os<ts?' class="dim"':'')+'>'+f(os,1)+'</b></span>'
      +'<small>'+(ov?(ts>os?'Won':ts<os?'Lost':'Tied'):wp+'% to win')+'</small></span>';
  }else sub.push('No matchup this week');
  var rk=pzRank(t),mr=me?pzRank(me):null,ss=[rk?cfgOrd(rk):'',t.rec||''].filter(Boolean).join(', ')+(rk&&mr?(rk<mr?' · ahead of you':' · behind you'):'');
  return '<div class="sec pz-rv"><div class="sec-h"><span>Rival</span>'+(ss?'<span class="sec-r">'+esc(ss)+'</span>':'')+'</div><div class="grp"><'+(gi>=0?'button type="button" data-mu="'+gi+'"':'div')+' class="row">'+muMono(t)
    +'<div class="row-m"><div class="row-t">'+esc(t.name)+'</div><div class="row-s">'+esc(sub.join(' · '))+'</div></div>'+right+(gi>=0?'<span class="rchev">'+SF.chev+'</span></button>':'</div>')+'</div></div>';
}
/* ---------- team page (user, 2026-12-16: "a team view page for each [team in] my league... clicking on a team within a
   matchup or in standings opens up their individual team page. Shows their league rankings"). One sheet per team, opened
   from Standings, the matchup sheet's team names and Trade finder deals; pushed over the matchup when opened from there.
   Hero: place, record, streak, points a week for and against, the all-play record and one plain line on whether the
   record flatters them (user picked "A and C" over win/loss bars, 2026-12-16). Then what changes a decision: how you stack up
   against them (series, next meeting), their week, where their lineup is deep or thin (the Trade finder's group ranks),
   their recent pickups and the roster with rest-of-season points a week.
   All from data the build already has (D.teams, D.lsch from the league fetch, D.acq, D.sb): no new request. */
function tpTeam(id){id=+id;for(var i=0;i<(D.teams||[]).length;i++)if(D.teams[i].id===id)return D.teams[i];return null;}
/* every finished week of a team, oldest first: {mp, opp, pf, pa, r:'W'|'L'|'T'} */
function tpWeeks(id){
  var o=[];(D.lsch||[]).forEach(function(m){if(!m[5]||(m[1]!==id&&m[2]!==id))return;var h=m[1]===id;
    o.push({mp:m[0],opp:h?m[2]:m[1],pf:h?m[3]:m[4],pa:h?m[4]:m[3],r:m[5]===3?'T':((m[5]===1)===h?'W':'L')});});
  return o.sort(function(a,b){return a.mp-b.mp;});
}
/* season numbers from every finished week: points for and against a week (league rank), and the all-play record: how
   the team would do if it played every other team every week, the fairest read of how good it really is */
function tpSeason(id){
  var wk={};(D.lsch||[]).forEach(function(m){if(!m[5])return;(wk[m[0]]=wk[m[0]]||{})[m[1]]=[m[3],m[4]];wk[m[0]][m[2]]=[m[4],m[3]];});
  var T={};Object.keys(wk).forEach(function(k){var w=wk[k],ids=Object.keys(w);ids.forEach(function(a){var o=T[a]=T[a]||{pf:0,pa:0,n:0,aw:0,al:0,at:0};
    o.pf+=w[a][0];o.pa+=w[a][1];o.n++;ids.forEach(function(b){if(b===a)return;var x=w[a][0],y=w[b][0];if(x>y)o.aw++;else if(x<y)o.al++;else o.at++;});});});
  var ids=Object.keys(T);if(!T[id])return null;
  function rk(fn,desc){var v=ids.map(function(k){return {k:k,v:fn(T[k])};}).sort(function(a,b){return desc?b.v-a.v:a.v-b.v;});for(var i=0;i<v.length;i++)if(+v[i].k===+id)return i+1;}
  var o=T[id],ap=function(q){return (q.aw+q.at/2)/Math.max(1,q.aw+q.al+q.at);};
  return {ppw:o.pf/o.n,ppwR:rk(function(q){return q.pf/q.n;},1),paw:o.pa/o.n,pawR:rk(function(q){return q.pa/q.n;},1),
    aw:o.aw,al:o.al,at:o.at,apR:rk(ap,1),xw:ap(o)*o.n,n:o.n,teams:ids.length};
}
function tpStreak(W){if(!W.length)return '';var r=W[W.length-1].r,n=0;for(var i=W.length-1;i>=0&&W[i].r===r;i--)n++;return r+n;}
function tpPower(t){var r=(D.teams||[]).map(function(x){return {id:x.id,v:lineup(x.players)};}).sort(function(a,b){return b.v-a.v;});
  for(var i=0;i<r.length;i++)if(r[i].id===t.id)return i+1;return null;}
function tpGame(id){var S=D.sb,gi=-1;if(S&&S.games)S.games.forEach(function(g,i){if(gi<0&&(g.a===id||g.b===id))gi=i;});return gi;}
function tpHero(t,W){
  var rk=pzRank(t),n=(D.teams||[]).length,st=tpStreak(W),pw=tpPower(t),rv=pzRivalTeam(),me=apMe();
  var tags=(t.me?'<i class="tp-tag">You</i>':'')+(rv&&rv.id===t.id?'<i class="tp-tag rv">Rival</i>':'');
  var SS=tpSeason(t.id);
  function sc(k,v,s){return '<div class="tp-c"><div class="tp-k">'+k+'</div><div class="tp-v tp-v2">'+v+'</div>'+(s?'<div class="tp-s">'+s+'</div>':'')+'</div>';}
  var low='';
  if(SS)low='<div class="tp-st tp-st2">'+sc('Pts / wk',f(SS.ppw,1),pcOrd(SS.ppwR)+' most')+sc('Against',f(SS.paw,1),pcOrd(SS.pawR)+' most')+sc('All-play',SS.aw+'-'+SS.al,pcOrd(SS.apR)+' best')+'</div>';
  if(SS){var lk=t.w-SS.xw,line;
    var nw=Math.round(Math.abs(lk));
    if(lk>=1)line='<b>Their record flatters them.</b> They\u2019ve won about '+nw+' more game'+(nw===1?'':'s')+' than their scoring earns.';
    else if(lk<=-1)line='<b>Better than their record.</b> Their scoring has earned about '+nw+' more win'+(nw===1?'':'s')+' than they have.';
    else line='<b>Their record is fair.</b> They\u2019ve won about as often as their scoring earns.';
    if(t.me)line=line.replace('than their record','than your record').replace('Their record flatters them','Your record flatters you').replace('Their record','Your record').replace('They\u2019ve','You\u2019ve').replace('their scoring','your scoring').replace('Their scoring','Your scoring').replace('than they have','than you have');
    low+='<div class="tp-read"><span class="rr-ic">'+(typeof RR_IC!=='undefined'?RR_IC:'')+'</span><div>'+line+'</div></div>';}

  function cell(k,v,s){return '<div class="tp-c"><div class="tp-k">'+k+'</div><div class="tp-v">'+v+'</div>'+(s?'<div class="tp-s">'+s+'</div>':'')+'</div>';}
  return '<section class="sb tp-hero" style="--h1:'+teamHue(t)+';--h2:'+((teamHue(t)+40)%360)+'">'
    +'<div class="tp-id">'+muMono(t)+'<div class="tp-nm"><b>'+stName(t.name)+'</b><span>'+tags+(pw?'Power #'+pw+' of '+n:'')+'</span></div></div>'
    +'<div class="tp-st">'+cell('Place',rk?pcOrd(rk):'–',rk?'of '+n:'')+cell('Record',esc(t.rec||'–'),'')+cell('Streak',st||'–','')+'</div>'
    +low+'<div class="sb-ft"><span>Points for</span><b>'+f(t.pf,1)+'</b>'+(me&&!t.me?'<span>&middot; you</span><b>'+f(me.pf,1)+'</b>':'')+'</div></section>';
}
/* this week: their matchup (yours too when it's them), opens the matchup sheet */
function tpWeekHtml(t){
  var S=D.sb,gi=tpGame(t.id);if(gi<0)return '';
  var g=muG(S.games[gi],S),a=g.a===t.id,o=muTeam(a?g.b:g.a),ts=a?g.as:g.bs,os=a?g.bs:g.as,w=muWin(g),wp=a?w.a:w.b,ov=muOver(),me=apMe();
  var vsMe=me&&o.id===me.id;
  return '<div class="sec tp-sec"><div class="sec-h"><span>This week</span>'+(vsMe?'<span class="sec-r">Against you</span>':'')+'</div><div class="grp"><button type="button" class="row tp-wkrow" data-tpmu="'+gi+'">'+muMono(o)
    +'<div class="row-m"><div class="row-t">vs '+esc(o.name)+'</div><div class="row-s">'+(ov?(ts>os?'Won':ts<os?'Lost':'Tied'):wp+'% to win')+'</div></div>'
    +'<span class="pz-sc"><b'+(ts<os?' class="dim"':'')+'>'+f(ts,1)+'</b><i></i><b'+(os<ts?' class="dim"':'')+'>'+f(os,1)+'</b></span><span class="rchev">'+SF.chev+'</span></button></div></div>';
}
/* you against them: the season series, each meeting, and when you meet next */
function tpVsHtml(t,W){
  var me=apMe();if(!me||t.me)return '';
  var mine=W.filter(function(w){return w.opp===me.id;}),cur=D.sb&&D.sb.mp,nx=null;
  (D.lsch||[]).forEach(function(m){if(!m[5]&&m[0]>(cur||0)&&((m[1]===t.id&&m[2]===me.id)||(m[2]===t.id&&m[1]===me.id))&&(nx==null||m[0]<nx))nx=m[0];});
  var ww=0,ll=0,tt=0;mine.forEach(function(w){if(w.r==='L')ww++;else if(w.r==='W')ll++;else tt++;});   /* their loss is your win */
  var h='<div class="sec tp-sec"><div class="sec-h"><span>You vs them</span></div><div class="grp tp-vs">'
    +'<div class="tp-ser"><div><div class="tp-k">Season series</div><div class="tp-v">'+ww+'-'+ll+(tt?'-'+tt:'')+'</div></div>'
    +'<div class="tp-nx"><div class="tp-k">Next meeting</div><div class="tp-nxv">'+(nx?'Week '+nx:(tpGame(t.id)>=0&&D.sb.games[tpGame(t.id)]&&(D.sb.games[tpGame(t.id)].a===me.id||D.sb.games[tpGame(t.id)].b===me.id)?'This week':'Not scheduled'))+'</div></div></div>';
  mine.slice(-3).reverse().forEach(function(w){var you=w.r==='L'?'Won':w.r==='W'?'Lost':'Tied';
    h+='<div class="tp-mt"><span class="tp-res '+(w.r==='L'?'w':w.r==='W'?'l':'')+'">'+you.charAt(0)+'</span><span class="tp-mtw">Week '+w.mp+'</span><span class="tp-mts">'+f(w.pa,1)+' <i>-</i> '+f(w.pf,1)+'</span></div>';});
  if(!mine.length)h+='<div class="tp-mt tp-none">You haven\'t played them yet this season.</div>';
  return h+'</div></div>';
}
/* where their lineup is deep and thin: the Trade finder's group ranks, for this team */
function tpGroupsHtml(t){
  var N=teamNeeds(),G=['F','D','G'].filter(function(g){return N.g[g]&&N.g[g].rk[t.id];});if(!G.length)return '';
  var n=N.g[G[0]].n,rk={};G.forEach(function(g){rk[g]=N.g[g].rk[t.id];});
  var best=G.slice().sort(function(a,b){return rk[a]-rk[b];})[0],worst=G.slice().sort(function(a,b){return rk[b]-rk[a];})[0];
  var h='<div class="sec tp-sec"><div class="sec-h"><span>Lineup strength</span><span class="sec-r">League rank</span></div><div class="tp-gr">';
  G.forEach(function(g){var r=rk[g],cls=r<=3?' top':(r>n/2&&g===worst?' thin':'');
    h+='<div class="tp-g'+cls+'"><div class="tf-ndk">'+NEED_W[g].charAt(0).toUpperCase()+NEED_W[g].slice(1)+'</div><div class="tp-gv">'+pcOrd(r)+'</div><div class="tf-ndn">'+f(N.g[g].rows.filter(function(x){return x.id===t.id;})[0].v,1)+' pts/wk</div></div>';});
  h+='</div>';
  var L=[];
  if(rk[best]<=n/2)L.push((t.me?'You are':'They are')+' deepest at '+NEED_W[best]+' ('+pcOrd(rk[best])+').');
  if(rk[worst]>n/2&&worst!==best)L.push((t.me?'Your':'Their')+' thinnest spot is '+NEED_W[worst]+' ('+pcOrd(rk[worst])+').');
  if(!t.me){
    var my=N.g,fit=[];
    if(N.weak&&rk[N.weak]<=3)fit.push('they have the '+NEED_W[N.weak]+' depth you need');
    if(rk[worst]>n/2&&my[worst]&&my[worst].rank<=n/2)fit.push('you have the '+NEED_W[worst]+' they need');
    if(fit.length)L.push('<b>Trade fit:</b> '+fit.join(', and ')+'.');
  }
  return h+(L.length?'<div class="tp-gl">'+L.join(' ')+'</div>':'')+'</div>';
}
/* recent pickups: players they added or traded for in the last 3 weeks */
function tpMovesHtml(t){
  var A=D.acq||{},now=Date.now(),L=[];
  t.players.forEach(function(p){var a=A[p.id];if(a&&a[0]!=='DRAFT'&&a[1]&&now-a[1]<21*864e5)L.push({p:p,how:a[0],at:a[1]});});
  if(!L.length)return '';
  L.sort(function(a,b){return b.at-a.at;});
  return '<div class="sec tp-sec"><div class="sec-h"><span>Recent pickups</span></div><div class="grp">'+L.slice(0,3).map(function(x){var p=x.p,d=new Date(x.at);
    return '<button type="button" class="row tp-pr" data-tpl="'+p.id+'">'+avHtml(p.id,p.tm)+'<div class="row-m"><div class="row-t">'+esc(p.n)+injChip(p)+'</div><div class="row-s">'+(x.how==='TRADE'?'Traded for':'Added')+' '+d.toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'America/New_York'})+' &middot; '+esc(p.pos)+' &middot; '+esc(p.tm)+'</div></div><span class="tp-pv">'+f(withROS(function(){return val(p);}),1)+'</span></button>';}).join('')+'</div></div>';
}
function tpRosterHtml(t){
  var V={};t.players.forEach(function(p){V[p.id]=withROS(function(){return val(p);});});
  var h='<div class="sec tp-sec"><div class="sec-h"><span>Roster</span><span class="sec-r">Pts / wk</span></div>';
  [['F','Forwards'],['D','Defense'],['G','Goalies'],['IR','Injured reserve']].forEach(function(gp){
    var ps=t.players.filter(function(p){return gp[0]==='IR'?p.slot==='IR':(p.slot!=='IR'&&p.grp===gp[0]);}).sort(function(a,b){return V[b.id]-V[a.id];});
    if(!ps.length)return;
    h+='<div class="tp-gh">'+gp[1]+'</div><div class="grp">'+ps.map(function(p){var bl=t.block&&t.block.indexOf(p.id)>=0;
      return '<button type="button" class="row tp-pr" data-tpl="'+p.id+'">'+avHtml(p.id,p.tm)+'<div class="row-m"><div class="row-t">'+esc(p.n)+injChip(p)+(bl?'<i class="tp-blk">Block</i>':'')+'</div><div class="row-s">'+esc(p.pos)+' &middot; '+esc(p.tm)+(p.rl?' &middot; '+esc(p.rl):'')+'</div></div><span class="tp-pv">'+f(V[p.id],1)+'</span></button>';}).join('')+'</div>';
  });
  return h+'<div class="tp-ft">Rest-of-season points a week, the same estimate the Trade lab uses. Block = on their trading block.</div></div>';
}
function tpHtml(t){
  var W=tpWeeks(t.id);
  return '<div class="mhead"><div class="pc-id"><b>'+(t.me?'Your team':'Team')+'</b><span class="muted">'+esc(D.league||'')+'</span></div><button class="x" id="mx">&times;</button></div>'
    +'<div class="tp" data-tid="'+t.id+'">'+tpHero(t,W)+tpVsHtml(t,W)+tpWeekHtml(t)+tpGroupsHtml(t)+tpMovesHtml(t)+tpRosterHtml(t)+'</div>';
}
function tpOpen(id){
  var t=tpTeam(id);if(!t)return;
  shOver(function(){sheetShow(tpHtml(t));});
}
document.addEventListener('click',function(e){var t=e.target;if(!t||!t.closest)return;
  var a=t.closest('[data-tp]');if(a&&!a.closest('.mu-ghost')){e.stopPropagation();var on=a.closest('.tp');if(on&&on.getAttribute('data-tid')===a.getAttribute('data-tp'))return;tpOpen(a.getAttribute('data-tp'));return;}
  var p=t.closest('[data-tpl]');if(p){var q=ALL[p.getAttribute('data-tpl')];if(q)shOver(function(){modal(q);});return;}
  var m=t.closest('[data-tpmu]');if(m){var gi=+m.getAttribute('data-tpmu');shOver(function(){muOpen(gi);});return;}
},true);
function pzRivalWeek(M){var t=pzRivalTeam();return !!(t&&M&&(M.opp_id===t.id||M.opp_name===t.name));}
/* Settings pages push over Settings like iOS (shlPush): the page on top is what a repaint changes; Settings itself sits
   underneath, untouched until it shows again (cfgUnder) */
function cfgTop(){if(!document.querySelector('#modal.open .st-box'))return null;var sc=shScr();return sc&&sc.querySelector('.st');}
function cfgMainSt(){var bx=document.querySelector('#modal.open .st-box');if(!bx)return null;
  for(var i=0;i<bx.children.length;i++)if(bx.children[i].classList.contains('st'))return bx.children[i];return null;}
function cfgMorph(el,k){if(!el)return;var x=document.createElement('div');x.innerHTML=k?cfgPage(k):cfgHtml();var n=x.querySelector('.st');if(n)uiMorph(el,n.innerHTML);}
/* the page about to show again (a back swipe started, or Back) is brought up to date first, so a value changed on the page
   above (an accent, an hour) is already right as it slides back into view; covered pages keep their ids parked (shlIds) */
function cfgUnder(bx){var s=bx&&bx._shl;if(!s||!bx.classList.contains('st-box'))return;
  var el=s.under?s.under.querySelector('.st'):cfgMainSt(),k=s.under?s.under.getAttribute('data-cfg'):'';
  if(!el||(s.under&&!k))return;cfgMorph(el,k);shlIds(el,1);}
function cfgGo(k){
  var lb=k==='nhl'?'Accent color':'Settings',h=cfgPage(k).replace(/^<div class="gm-bk">[\s\S]*?<\/button><\/div>/,'');
  shlPush(lb,'Back to '+lb,function(){var bx=document.querySelector('#modal .box');
    if(bx&&bx._shl){cfgShow(h);bx._shl.L.setAttribute('data-cfg',k);}else cfgShow(cfgPage(k),'r');});
}
function pzPaint(k){var st=cfgTop();
  if(st&&!st.querySelector('.st-acct')){var x=document.createElement('div');x.innerHTML=cfgPage(k);uiMorph(st,x.querySelector('.st').innerHTML);}}
function cfgShow(html,dir){SH.dir=dir||null;var bx=sheetShow(html);if(bx)bx.classList.add('st-box');cfgWire();return bx;}
function cfgOpen(back){
  cfgShow(cfgHtml(),back?'l':null);
  lvLoad();
  fetch('/api/autopilot',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j||JSON.stringify(j)===JSON.stringify(CFG.ap))return;CFG.ap=j;cfgRepaint();}).catch(function(){});
  fetch('/api/alerts/prefs',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j||JSON.stringify(j)===JSON.stringify(CFG.apr))return;CFG.apr=j;cfgRepaint();}).catch(function(){});
  fetch('/api/me',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j)return;var was=JSON.stringify([CFG.me,CFG.auth]);CFG.me=j.user||null;CFG.auth=!!j.auth;CFG.connect=j.connect||null;
    if(CFG.me&&D.friend)try{localStorage.setItem('fh_espn',CFG.me.espn&&CFG.me.espn.linked?'1':'0');}catch(e){}
    if(CFG.me&&CFG.me.operator)usersLoad();
    if(was!==JSON.stringify([CFG.me,CFG.auth]))cfgRepaint();
  }).catch(function(){});
}
function lkPaint(){var st=cfgTop();
  if(st&&!st.querySelector('.st-acct')){var x=document.createElement('div');x.innerHTML=cfgPage('kind');uiMorph(st,x.querySelector('.st').innerHTML);}}
function cfgRepaint(){
  var st=cfgMainSt(),bx=st&&st.parentNode;
  if(st&&st.querySelector('.st-acct')){if(bx._shl)shlIds(st,0);cfgMorph(st,'');if(bx._shl)shlIds(st,1);else cfgWire();}
}
function cfgWire(){
  var su=document.getElementById('suSw');
  if(su&&!su._w){su._w=1;su.addEventListener('change',function(){var on=su.checked;su.disabled=true;CFG.suErr='';
    fetch('/api/signups',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({open:on})})
      .then(function(r){return r.json().catch(function(){return {error:'The server didn’t answer properly.'};});})
      .then(function(j){su.disabled=false;if(j&&j.ok&&CFG.me){CFG.me.signups=j;}else{su.checked=!on;hap('err');CFG.suErr=(j&&j.error)||'Couldn’t change it.';}cfgRepaint();})
      .catch(function(){su.disabled=false;su.checked=!on;hap('err');CFG.suErr='No connection.';cfgRepaint();});});}
  var ps=document.getElementById('prSw');
  if(ps&&!ps._w){ps._w=1;ps.addEventListener('change',function(){var on=ps.checked;ps.disabled=true;CFG.prErr='';
    fetch('/api/alerts/prefs',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({promo:on})})
      .then(function(r){return r.json().catch(function(){return {error:'The server didn’t answer properly.'};});})
      .then(function(j){ps.disabled=false;if(j&&j.ok){CFG.apr=aprOf(j);}else{ps.checked=!on;hap('err');CFG.prErr=(j&&j.error)||'Couldn’t change it.';}cfgRepaint();})
      .catch(function(){ps.disabled=false;ps.checked=!on;hap('err');CFG.prErr='No connection.';cfgRepaint();});});}
  var aps=document.getElementById('apSw');   /* Coach's "Set my lineup for me" (was the Autopilot level) */
  if(aps&&!aps._w){aps._w=1;aps.addEventListener('change',function(){var on=aps.checked;CFG.lvErr='';hap(on?'ok':'sel');
    hlSet(on?'auto':'coach',function(ok,err){if(!ok){CFG.lvErr=err||'Couldn’t change it.';hap('err');}pzPaint('lvl');cfgRepaint();});pzPaint('lvl');cfgRepaint();});}
  var lv=document.getElementById('lvSw');
  if(lv&&!lv._w){lv._w=1;lv.addEventListener('change',function(){var on=lv.checked;lv.disabled=true;CFG.lvErr='';
    if(!on&&window.RYFT&&RYFT.lact)RYFT.lact.end();
    fetch('/api/live/prefs',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({on:on})})
      .then(function(r){return r.json().catch(function(){return {error:'The server didn’t answer properly.'};});})
      .then(function(j){lv.disabled=false;if(j&&j.ok){CFG.lv=j;hap('ok');if(!on&&CFG.lvp)CFG.lvp.running=0;}else{lv.checked=!on;hap('err');CFG.lvErr=(j&&j.error)||'Couldn’t change it.';}cfgRepaint();
        if(on)setTimeout(lvLoad,8000);})
      .catch(function(){lv.disabled=false;lv.checked=!on;hap('err');CFG.lvErr='No connection.';cfgRepaint();});});}
  var sw=document.getElementById('phSw');
  if(sw&&!sw._w){sw._w=1;sw.addEventListener('change',function(){UI.photos=sw.checked;try{localStorage.setItem('fh_photos',UI.photos?'on':'off');}catch(x){}uiPhotos();});}
}
function cfgWhen(sec){var d=new Date(sec*1000),o={timeZone:'America/New_York'},
    day=d.toLocaleDateString('en-CA',o)===etToday()?'today':d.toLocaleDateString('en-US',Object.assign({month:'short',day:'numeric'},o));
  return day+' '+d.toLocaleTimeString('en-US',Object.assign({hour:'numeric',minute:'2-digit'},o));}
function rsShare(R){var u=(CFG.users||[]).filter(function(m){return m.name===R.name;})[0]||{},
    x='Here’s your link to set a new Ryft password'+(u.first?', '+u.first:'')+'. It works once, for 48 hours:';
  if(navigator.share)navigator.share({title:'Reset your Ryft password',text:x,url:R.link}).catch(function(){});
  else if(navigator.clipboard)navigator.clipboard.writeText(x+' '+R.link).catch(function(){});}
function usersLoad(){fetch('/api/users',{cache:'no-store',credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;})
  .then(function(j){if(j&&j.users){CFG.users=j.users;CFG.fbs=j.feedback||[];usersRepaint();cfgRepaint();}}).catch(function(){});}
function fbPaint(){var st=cfgTop(),tx=document.getElementById('fbTx');if(tx&&CFG.fb)CFG.fb.text=tx.value;
  if(st&&st.querySelector('.st-t')&&st.querySelector('.st-t').textContent==='Send feedback'){var x=document.createElement('div');x.innerHTML=cfgPage('fb');st.innerHTML=x.querySelector('.st').innerHTML;}}
function usersRepaint(){var st=cfgTop();
  if(st&&st.querySelector('.st-t')&&st.querySelector('.st-t').textContent==='Friends'){var x=document.createElement('div');x.innerHTML=cfgPage('users');uiMorph(st,x.querySelector('.st').innerHTML);}}
function refRepaint(){var st=cfgTop();
  if(st&&st.querySelector('[data-ref]')){var x=document.createElement('div');x.innerHTML=cfgPage('refer');uiMorph(st,x.querySelector('.st').innerHTML);}}
document.addEventListener('click',function(e){
  var rs=e.target&&e.target.closest&&e.target.closest('#modal [data-rs]');
  if(rs){var rn=rs.getAttribute('data-rs'),R0=CFG.rs;
    if(R0&&R0.name===rn&&R0.link){rsShare(R0);return;}
    CFG.rs={name:rn,busy:1};usersRepaint();
    fetch('/api/reset/make',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:rn})})
      .then(function(r){return r.json();}).then(function(j){CFG.rs={name:rn,link:j&&j.link,err:j&&j.link?'':((j&&j.error)||'Couldn’t make a link.')};usersRepaint();if(j&&j.link)rsShare(CFG.rs);})
      .catch(function(){CFG.rs={name:rn,err:'No connection.'};usersRepaint();});
    return;}
  var rm=e.target&&e.target.closest&&e.target.closest('#modal [data-rm]');
  if(rm){var nm=rm.getAttribute('data-rm');CFG.uerr='';
    if(CFG.rm!==nm){CFG.rm=nm;usersRepaint();return;}
    CFG.rm=null;fetch('/api/users/remove',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:nm})})
      .then(function(x){return x.json();}).then(function(j){if(j&&j.ok)CFG.users=j.users;else CFG.uerr=(j&&j.error)||'Couldn’t remove them.';usersRepaint();})
      .catch(function(){CFG.uerr='No connection.';usersRepaint();});
    return;}
  var r=e.target&&e.target.closest&&e.target.closest('#modal [data-ref]');
  if(r){var id=+r.getAttribute('data-ref'),tm=(D.teams||[]).filter(function(t){return t.id===id;})[0];
    if(!tm||CFG.ref.busy)return;CFG.ref={busy:id};refRepaint();
    fetch('/api/invite',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({team:id})})
      .then(function(x){return x.json();}).then(function(j){
        CFG.ref=j&&j.code?{link:srvOrigin()+'/join?code='+j.code,name:tm.name}:{err:(j&&j.error)||'Couldn’t make a link.'};refRepaint();})
      .catch(function(){CFG.ref={err:'No connection.'};refRepaint();});
    return;}
  var go=e.target&&e.target.closest&&e.target.closest('#modal [data-go]');
  if(go&&NATIVE&&/^\/admin\//.test(go.getAttribute('data-go'))){natPage(go.getAttribute('data-go'));return;}
  if(go){try{var gx=document.querySelector('#modal .box');sessionStorage.setItem('fh_ret',String(Date.now()));sessionStorage.setItem('fh_ret_k',go.getAttribute('data-ret')||'add');
      sessionStorage.setItem('fh_ret_y',String(gx?Math.round((gx._shl?gx._shl.L:gx).scrollTop):0));
      sessionStorage.setItem('fh_ret_me',JSON.stringify({me:CFG.me,auth:CFG.auth,connect:CFG.connect||null,ap:CFG.ap||null,apr:CFG.apr||null,users:CFG.users||null}));
      sessionStorage.removeItem('fh_pop');}catch(x){}
    location.href=go.getAttribute('data-go');return;}
  var tb=e.target&&e.target.closest&&e.target.closest('#modal [data-team]');
  if(tb){var key=tb.getAttribute('data-team'),cur=((CFG.me&&CFG.me.teams)||[]).filter(function(x){return x.active;})[0];
    if((cur&&cur.key===key)||CFG.sw)return;CFG.sw=key;CFG.swErr='';cfgRepaint();
    fetch('/api/team',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key})})
      .then(function(x){return x.json();}).then(function(j){
        if(j&&j.ok){var go=function(){location.reload();};updForget().then(go,go);setTimeout(go,800);return;}
        CFG.sw=null;CFG.swErr=(j&&j.error)||'Couldn’t switch.';cfgRepaint();})
      .catch(function(){CFG.sw=null;CFG.swErr='No connection.';cfgRepaint();});
    return;}
  var lvb=e.target&&e.target.closest&&e.target.closest('#modal [data-lv]');
  if(lvb){if(lvb.disabled)return;if(lvb.getAttribute('data-lv')===hlStyle()&&lvb.closest('.st-lv'))return;CFG.lvErr='';hlSet(lvb.getAttribute('data-lv'),function(ok,err){if(!ok)CFG.lvErr=err||'Couldn’t change it.';pzPaint('lvl');cfgRepaint();});pzPaint('lvl');cfgRepaint();return;}
  var rvb=e.target&&e.target.closest&&e.target.closest('#modal [data-rv]');
  if(rvb){var rid=rvb.getAttribute('data-rv');pzRivalSet(rid===''?null:+rid);pzPaint('rival');uiToday();return;}
  var dh=e.target&&e.target.closest&&e.target.closest('#modal [data-dh]');
  if(dh){if(e.target.closest('input'))return;var dk=dh.getAttribute('data-dh');CFG.dhErr='';
    if(dk==='custom'){CFG.dhK='custom';pzPaint('dhour');var ti=document.getElementById('dhTm');if(ti){try{ti.showPicker();}catch(_){ti.focus();}}return;}
    CFG.dhK=null;briefSave(briefOf(dk),function(ok,err){if(!ok)CFG.dhErr=err||'Couldn’t change it.';pzPaint('dhour');cfgRepaint();});pzPaint('dhour');
    return;}
  var lk=e.target&&e.target.closest&&e.target.closest('#modal [data-lk]');
  if(lk){var kd=lk.getAttribute('data-lk'),was=CFG.lk;CFG.lk=kd;CFG.lkErr='';lkPaint();
    fetch('/api/league-kind',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:kd})})
      .then(function(r){return r.json().catch(function(){return {ok:false,error:'The server didn’t answer properly.'};});})
      .then(function(j){if(!(j&&j.ok)){CFG.lk=was;CFG.lkErr=(j&&j.error)||'Couldn’t change it.';}lkPaint();})
      .catch(function(){CFG.lk=was;CFG.lkErr='No connection.';lkPaint();});
    return;}
  var t=e.target&&e.target.closest&&e.target.closest('#modal [data-set]');if(!t)return;
  var k=t.getAttribute('data-set');
  if(k==='terms'||k==='health'||k==='add'||k==='kind'){CFG.lkErr='';cfgGo(k);return;}
  if(k==='acc'){cfgGo('acc');return;}
  if(k==='dhour'){CFG.dhErr='';cfgGo('dhour');return;}
  if(k==='rival'){cfgGo('rival');return;}
  if(k==='lvl'){CFG.lvErr='';cfgGo('lvl');return;}
  if(k==='icon'){CFG.icMsg='';cfgGo('icon');return;}
  if(k==='nhl'){cfgGo('nhl');return;}
  if(k==='lookback'){if(shlBox()){shlPop('r');return;}cfgShow(cfgPage('acc'),'l');return;}
  if(k==='apcopy'){var cm=document.getElementById('apCopy'),ln=apLink();
    if(navigator.clipboard)navigator.clipboard.writeText(ln).then(function(){if(cm)cm.textContent='Copied';}).catch(function(){if(cm)cm.textContent=ln;});
    else if(cm)cm.textContent=ln;
    return;}
  if(k==='tour'){closeModal();setTimeout(tourShow,420);return;}
  if(k==='refer'){CFG.ref={};cfgGo('refer');return;}
  if(k==='users'){CFG.rm=null;CFG.uerr='';CFG.rs=null;cfgGo('users');usersLoad();return;}
  if(k==='fb'){if(CFG.fb&&CFG.fb.sent)CFG.fb=null;cfgGo('fb');setTimeout(function(){var x=document.getElementById('fbTx');if(x&&!NATIVE)x.focus();},350);return;}
  if(k==='fbmore'){CFG.fb=null;fbPaint();return;}
  if(k==='fbsend'){var tx=document.getElementById('fbTx'),v=tx?tx.value.trim():'';CFG.fb=CFG.fb||{};CFG.fb.text=v;
    if(CFG.fb.busy)return;if(v.length<2){CFG.fb.err='Write a few words first.';hap('warn');fbPaint();return;}
    CFG.fb.busy=1;CFG.fb.err='';fbPaint();
    fetch('/api/feedback',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:v,where:UI.view||''})})
      .then(function(r){return r.json().catch(function(){return {};});}).then(function(j){CFG.fb.busy=0;
        if(j&&j.ok){CFG.fb={sent:1};hap('ok');}else{CFG.fb.err=(j&&j.error)||'That didn’t send. Try again.';hap('err');}fbPaint();})
      .catch(function(){CFG.fb.busy=0;CFG.fb.err='No connection. It’s saved here; try again in a moment.';fbPaint();});
    return;}
  if(k==='refsend'){var R=CFG.ref||{},m=document.getElementById('refMsg'),
      x='Here’s the fantasy hockey app I’ve been using. Open this on your iPhone in Safari, make an account, then tap Share, Add to Home Screen.';
    if(navigator.share)navigator.share({title:'Ryft',text:x,url:R.link}).catch(function(){});
    else if(navigator.clipboard)navigator.clipboard.writeText(x+' '+R.link).then(function(){if(m)m.textContent='Copied';}).catch(function(){});
    return;}
  if(k==='back'){if(shlBox()){shlPop('r');return;}cfgOpen(true);return;}
  if(k==='in'){location.href='/login?next='+encodeURIComponent(location.pathname+location.search);return;}
  if(k==='del'){if(!CFG.del){CFG.del=1;CFG.delErr='';cfgRepaint();return;}
    fetch('/api/account/delete',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:'{"confirm":"delete"}'})
      .then(function(r){return r.json();}).then(function(j){if(j&&j.ok){updForget();if(NATIVE)RYFT.signOut();location.replace('/login');return;}
        CFG.del=0;CFG.delErr=(j&&j.error)||'That didn’t work.';cfgRepaint();}).catch(function(){CFG.del=0;CFG.delErr='No connection.';cfgRepaint();});
    return;}
  if(k==='out'){updForget();fetch('/api/logout',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:'{}'}).then(function(){location.replace('/login');}).catch(function(){});return;}
  if(k==='alon'){if(CFG.alBusy)return;CFG.alBusy=1;CFG.alAsk='';var o=document.getElementById('stAlOn');if(o)o.textContent='Asking…';
    /* an ask the phone never answers gives up after 10 s instead of hanging */
    Promise.race([alertsAsk(),new Promise(function(r){setTimeout(function(){r(false);},10000);})]).then(function(ok){
      CFG.alBusy=0;CFG.alAsk=ok?'':(cfgAlerts()==='Blocked'?'':'Didn’t turn on. Try again');cfgRepaint();});
    return;}
  if(k==='lvios'){if(window.RYFT&&RYFT.lact)RYFT.lact.settings();return;}
  if(k==='lvnow'){if(CFG.lvGo)return;CFG.lvGo=1;CFG.lvErr='';cfgRepaint();
    fetch('/api/live/restart',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:'{}'})
      .then(function(r){return r.json();}).then(function(j){if(j&&j.ok)CFG.lv=j;else CFG.lvErr='Couldn’t start it. Try again.';})
      .catch(function(){CFG.lvErr='No connection.';})
      .then(function(){var n=0;(function look(){   /* it arrives by Apple push within seconds: watch for it, up to a minute */
        lvPhone().then(function(p){CFG.lvp=p;if((p&&p.running>0)||++n>=12){CFG.lvGo=0;if(!(p&&p.running>0)&&!CFG.lvErr)CFG.lvErr='It didn’t arrive yet. It will start on its own within a few minutes.';
          if(p&&p.running>0)hap('ok');cfgRepaint();return;}setTimeout(look,5000);});})();});
    return;}
  if(k==='test'){var m=document.getElementById('stTest');if(m)m.textContent='Sending…';
    fetch('api/alerts/test',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(function(r){return r.json();}).then(function(j){
      if(m)m.textContent=j.ok?'Sent':'Didn’t arrive';}).catch(function(){if(m)m.textContent='No connection';});}
});

/* Back from Connect ESPN / Yahoo lands on Settings > Add a team, where you left (user, 2026-12-10: "There is no back button
   pages like this all need to have intuitive navigation"). Those pages go back with history.back(); when iOS reloads
   the app instead of restoring it, reopen the page the person tapped from. */
function cfgRetDue(){try{var t=+sessionStorage.getItem('fh_ret')||0,nv=performance.getEntriesByType('navigation')[0];
  return !!t&&Date.now()-t<36e5&&!!nv&&nv.type==='back_forward';}catch(e){return false;}}
function cfgRetClear(){try{['fh_ret','fh_ret_k','fh_ret_y','fh_ret_me','fh_pop'].forEach(function(k){sessionStorage.removeItem(k);});}catch(e){}}
/* The return is drawn on the very first frame, with no slide-up: after iPhone's own swipe back (a picture of this sheet
   sliding in) any motion or wait here would look like a jump. Back tapped on that page (fh_pop) slides the page in from
   the left instead, the way iOS reveals the page underneath. */
function cfgReturn(){
  if(!cfgRetDue()){return;}
  var rk='add',y=0,c=null,pop=0;
  try{rk=sessionStorage.getItem('fh_ret_k')||'add';y=+sessionStorage.getItem('fh_ret_y')||0;c=JSON.parse(sessionStorage.getItem('fh_ret_me')||'null');
    pop=+sessionStorage.getItem('fh_pop')||0;}catch(e){}
  cfgRetClear();
  if(c){CFG.me=c.me;CFG.auth=!!c.auth;CFG.connect=c.connect;if(c.ap)CFG.ap=c.ap;if(c.apr)CFG.apr=c.apr;if(c.users)CFG.users=c.users;}
  var rm=RM;RM=true;
  try{cfgOpen();if(rk!=='main')cfgGo('add');var bx=document.querySelector('#modal .box');if(bx&&y)(bx._shl?bx._shl.L:bx).scrollTop=y;}finally{RM=rm;}
  if(pop&&Date.now()-pop<6e4)cfgPopIn();
}
function cfgPopIn(){if(RM)return;var bx=document.querySelector('#modal.open .box');if(!bx)return;var el=bx._shl?bx._shl.L:bx;
  el.classList.remove('sw-in','sw-r','sw-l');void el.offsetWidth;el.classList.add(bx._shl?'sw-in':'sw-l');}
/* the page came back from memory (iOS keeps it whole): it is already exactly as it was; only a tapped Back slides it in */
window.addEventListener('pageshow',function(e){if(!e.persisted)return;var pop=0;try{pop=+sessionStorage.getItem('fh_pop')||0;}catch(x){}
  cfgRetClear();if(pop&&Date.now()-pop<6e4&&SH.open)cfgPopIn();});
/* Swipe from the left edge goes back on any sheet page with a Back chevron (Settings pages, a player opened from a game),
   like iOS: the page follows the finger and goes back past a third of the width or on a flick. */
(function(){var S=null;
  function put(x,anim){var b=S&&S.bx;if(!b)return;
    if(b._shl){shlSet(b,1-x/(b.clientWidth||390),anim?0.36:0);return;}
    b.classList.add('edg');b.classList.toggle('edg-a',!!anim);b.style.setProperty('--edx',x+'px');}
  function clear(bx){bx.classList.remove('edg','edg-a');bx.style.removeProperty('--edx');bx._swx=false;}
  document.addEventListener('touchstart',function(e){S=null;
    var m=document.getElementById('modal'),p=e.touches[0];
    if(!m||!m.classList.contains('open')||e.touches.length!==1||p.clientX>24)return;
    var bx=m.querySelector('.box');if(bx&&bx._shl&&bx._shl.out)return;
    var bk=bx&&(bx._shl?bx._shl.L:bx).querySelector('.gm-back');if(!bk)return;
    S={bx:bx,bk:bk,x0:p.clientX,y0:p.clientY,dx:0,on:false,t:[[p.clientX,performance.now()]]};},{passive:true,capture:true});
  document.addEventListener('touchmove',function(e){if(!S)return;var p=e.touches[0],d=p.clientX-S.x0;
    if(!S.on){if(Math.abs(p.clientY-S.y0)>Math.abs(d)){S=null;return;}e.stopPropagation();if(d<8)return;S.on=true;S.bx._swx=true;if(S.bx._shl)cfgUnder(S.bx);}
    e.stopPropagation();if(e.cancelable)e.preventDefault();
    S.dx=Math.max(0,d);S.t.push([p.clientX,performance.now()]);if(S.t.length>5)S.t.shift();put(S.dx);},{passive:false,capture:true});
  function end(){if(!S)return;var s=S;S=null;if(!s.on)return;
    var a=s.t[0],b=s.t[s.t.length-1],v=(a&&b&&b[1]>a[1])?(b[0]-a[0])/(b[1]-a[1]):0,W=s.bx.offsetWidth||390;S=s;
    if(s.bx._shl){s.bx._swx=false;if(s.dx>W/3||(v>0.4&&s.dx>30))shlPop('r',v>0.3?Math.max(0.2,Math.min(0.42,(W-s.dx)/(v*1000)*1.6)):0.36);else shlSet(s.bx,1,0.36);return;}
    if(s.dx>W/3||(v>0.4&&s.dx>30)){put(W,true);S=null;setTimeout(function(){clear(s.bx);s.bk.click();},RM?0:240);}
    else{put(0,true);S=null;setTimeout(function(){clear(s.bx);},RM?0:360);}}
  document.addEventListener('touchend',end,true);document.addEventListener('touchcancel',end,true);
})();

/* ---------- Schedule edge: per-team games + opponents + best free agents ---------- */
UI.edgeWin=UI.edgeWin||0;
function uiEdge(){
  var E=D.edge;if(!E||!E.length)return;
  var w=E[Math.min(UI.edgeWin,E.length-1)],h='<div class="stchips">',lv=lvNow(),scout=lv==='scout';
  E.forEach(function(x,i){h+='<button type="button" class="chip-btn'+(i===UI.edgeWin?' on':'')+'" data-ew="'+i+'">'+esc(x.label)+'</button>';});
  h+='</div>';
  /* a day with no games left for any team (today after puck drop) is an empty column: leave it out */
  var used={};w.rows.forEach(function(r){r.opps.forEach(function(o){used[o.d]=1;});});
  /* a day that has already passed (Eastern date) never shows, even on data saved before midnight (user, 2026-12-17) */
  var td=etToday(),gone={};(w.dates||[]).forEach(function(x,i){if(td&&x<td)gone[w.days[i]]=1;});
  var days=w.days.filter(function(d){return used[d]&&!gone[d];});if(!days.length)days=w.days.filter(function(d){return !gone[d];});if(!days.length)days=w.days;
  var di=days.map(function(d){return w.days.indexOf(d);});
  /* the off night: the quietest night of the window, when well under half the league plays (the classic streaming edge) */
  var nhl=w.nhl||[],nn=di.map(function(i){return nhl[i]||0;}),mx=Math.max.apply(null,nn.concat([0])),off=-1;
  if(mx){var lo=Math.min.apply(null,nn.filter(function(v){return v>0;}));if(lo<=Math.min(6,mx*0.6))off=nn.indexOf(lo);}
  var mineBy={};(D.mine||[]).forEach(function(p){if(p.slot!=='IR'&&!isInj(p))mineBy[p.tm]=(mineBy[p.tm]||0)+1;});
  var GA=D.dga||{},gaOf=function(t){var x=GA[t];return x?x[1]:null;};
  /* Heat grid (user, 2026-12-18, picked direction A): every game is a tile tinted by how many goals that opponent
     allows a game, red (stingy) through clear to green (leaky). Falls back to ESPN's easy/tough tag with no NHL table. */
  var tile=function(o){if(!o)return '<td class="hm-c"></td>';
    var g=gaOf(o.o),st='';
    if(g!=null){var x=Math.max(-1,Math.min(1,(g-3.15)/0.72)),ax=Math.abs(x);
      if(ax>=0.16)st=' style="--hm-a:'+(0.1+0.26*ax).toFixed(3)+'"';
      var k=ax<0.16?'':(x>0?'ez':'hd')+(ax>0.42?' hm-s':'');}
    else var k=o.t==='weak'?'ez hm-s':o.t==='strong'?'hd hm-s':'';
    return '<td class="hm-c"><span class="hm-t '+k+'"'+st+'>'+(o.h?'':'<i class="eg-at">@</i>')+esc(o.o)+(o.ob?'<i class="hm-ob" title="Played the night before"></i>':'')+'</span></td>';};
  var hdr=function(gp,ga){var x='<th>Team</th>';days.forEach(function(d,j){x+='<th class="hm-d'+(j===off?' off':'')+'">'+esc(d)+'</th>';});
    return x+(gp?'<th class="hm-n">GP</th>':'')+(ga?'<th class="hm-n hm-ga">Opp GA</th>':'');};
  var keys='<div class="hm-keys"><span class="hm-lg"><span>Tough D</span><i></i><span>Soft D</span></span><span><i class="hm-ob"></i>Opp. B2B</span>'
    +(off>=0?'<span class="hm-offk">'+esc(days[off])+' is the off night</span>':'')+(scout?'':'<span>Tap a team for Ryft&rsquo;s adds</span>')+'</div>';
  var rows=w.rows.slice(),nm=function(n){return String(n||'').split(' ')[0];};
  if(scout){
    /* Scout: the facts. Your starters next to your opponent's, night by night, then every team's week. No picks. */
    if(w.me){
      var sum=function(a,k){return di.reduce(function(s,i){return s+((a[i]||[])[k]||0);},0);};
      var nh='<div class="hm-ns"><table><thead><tr><th></th>'+days.map(function(d,j){return '<th class="'+(j===off?'off':'')+'">'+esc(d)+'</th>';}).join('')+'<th>All</th></tr></thead><tbody>';
      nh+='<tr class="hm-nhl"><td>NHL games</td>'+di.map(function(i,j){return '<td class="'+(j===off?'off':'')+'">'+(nhl[i]||0)+'</td>';}).join('')+'<td>'+nn.reduce(function(a,b){return a+b;},0)+'</td></tr>';
      nh+='<tr class="hm-me"><td>You</td>'+di.map(function(i){return '<td>'+(w.me[i]||[0])[0]+'</td>';}).join('')+'<td>'+sum(w.me,0)+'</td></tr>';
      if(w.op)nh+='<tr class="hm-op"><td>'+esc(nm(w.opn)||'Them')+'</td>'+di.map(function(i){return '<td>'+(w.op[i]||[0])[0]+'</td>';}).join('')+'<td>'+sum(w.op,0)+'</td></tr>';
      nh+='<tr class="hm-open"><td>Open</td>'+di.map(function(i){var v=(w.me[i]||[0,0])[1];return '<td class="'+(v?'':'z')+'">'+v+'</td>';}).join('')+'<td class="'+(sum(w.me,1)?'':'z')+'">'+sum(w.me,1)+'</td></tr>';
      h+='<div class="hm-sec">Starters by night</div>'+nh+'</tbody></table></div>';
    }
    rows.sort(function(a,b){var ga=function(r){var s=0,n=0;r.opps.forEach(function(o){var g=gaOf(o.o);if(g!=null){s+=g;n++;}});return n?s/n:0;};
      return (b.g-a.g)||(ga(b)-ga(a))||(a.tm<b.tm?-1:1);});
  }else{
    /* Coach and Autopilot: Ryft's read on the week, then the best schedules with Ryft's add on each team */
    if(w.me){
      var op=di.map(function(i){return (w.me[i]||[0,0])[1];}),tot=op.reduce(function(a,b){return a+b;},0),
          big=di.filter(function(i,j){return op[j]>=3;}).sort(function(a,b){return op[di.indexOf(b)]-op[di.indexOf(a)];}).slice(0,2)
            .sort(function(a,b){return a-b;}).map(function(i){return w.days[i];});
      /* best fit: the team (in schedule order) whose games land on the most of your emptiest nights, with a free agent */
      var fit=null,fs=-1;rows.forEach(function(r){if(!r.fa.length)return;
        var c=r.opps.filter(function(o){return big.indexOf(o.d)>=0;}).length;if(c>fs){fs=c;fit=r;}});
      var soft=function(r){return r.opps.filter(function(o){var x=GA[o.o];return x&&x[0]>=23;}).length;};
      var lead,sub='';
      if(tot>=3&&big.length){lead='You have '+tot+' open spot'+(tot===1?'':'s')+', most of them '+big.join(' and ')+'.';}
      else lead='Your lineup is full almost every night'+(w.label==='Next week'?' next week':'')+'.';
      if(fit&&tot>=3){var s=soft(fit);sub=esc(fit.tm)+' plays '+fit.g+(big.length?', including '+fit.opps.filter(function(o){return big.indexOf(o.d)>=0;}).map(function(o){return o.d;}).join(' and '):'')+(s?'; '+s+' against bottom\u201110 defenses':'')+'.';}
      else if(tot<3)sub='Adds only help if they replace someone who plays less.';
      h+='<div class="rr hm-rr"><div class="rr-h"><span class="rr-ic">'+RR_IC+'</span><span>Ryft&rsquo;s read</span><em>'+esc(w.label)+'</em></div>'
        +'<div class="hm-lead">'+lead+'</div>'+(sub?'<div class="hm-sub">'+sub+'</div>':'')
        +(fit&&tot>=3?'<a class="hm-fit pl" data-id="'+fit.fa[0].id+'" data-noav="1"><span class="hm-fn">Best fit: <b>'+esc(fit.fa[0].n)+'</b></span><span class="hm-fm">'+esc(fit.fa[0].pos+' · '+fit.tm+' · '+fit.g+' games')+'</span><span class="hm-go">'+(fit.fa[0].w?'On waivers':'See why')+'</span></a>':'')
        +(lv==='auto'?'<div class="hm-ap">I set your lineup each night. Adds and drops still wait for you.</div>':'')+'</div>';
    }
    rows=rows.slice(0,10);
  }
  var ga=scout&&days.length<=5;
  h+='<div class="hm-sec">'+(scout?'Every team&rsquo;s week':'Best schedules')+'</div>'+keys;
  var hd=hdr(true,ga);
  /* pinned copy of the header row (see edgeStick): sits exactly over the real header at rest, stays under the nav bar when scrolling */
  h+='<div class="edge-wrap hm"><div class="edge-sent"></div><div class="edge-sh" aria-hidden="true"><div class="edge-shbg"><div class="edge-shin scroll"><table class="edge hm-tb"><thead><tr>'+hd+'</tr></thead></table></div></div></div>';
  h+='<div class="scroll"><table class="edge hm-tb"><thead><tr>'+hd+'</tr></thead><tbody>';
  rows.forEach(function(r){
    var by={};r.opps.forEach(function(o){by[o.d]=o;});
    var n=mineBy[r.tm]||0,s=0,c=0;r.opps.forEach(function(o){var g=gaOf(o.o);if(g!=null){s+=g;c++;}});
    var op=!scout&&r.fa.length&&UI.hmOpen===r.tm;
    h+='<tr'+(!scout&&r.fa.length?' class="hm-tap'+(op?' on':'')+'" data-hmt="'+esc(r.tm)+'"':'')+'><td><b class="eg-tm'+(n?' own':'')+'">'+esc(r.tm)+'</b></td>';
    days.forEach(function(d){h+=tile(by[d]);});
    h+='<td class="hm-gp">'+r.g+'</td>';
    if(ga){var a=c?s/c:null;h+='<td class="hm-sos'+(a==null?'':a>=3.45?' ez':a<=2.8?' hd':'')+'">'+(a==null?'':a.toFixed(2))+'</td>';}
    h+='</tr>';
    /* Ryft's adds for a team show only when you tap it (user, 2026-12-18: a line under every team "looks cluttered") */
    if(op)h+='<tr class="hm-add"><td></td><td colspan="'+(days.length+1)+'"><span class="rr-ic">'+RR_IC+'</span>Add '
      +r.fa.map(function(p){return '<a class="pl" data-id="'+p.id+'" data-noav="1">'+esc(shortName(p.n).replace(/^[A-Z]\. /,''))+'</a>'+(p.w?'<i class="eg-w">W</i>':'');}).join(' or ')+'</td></tr>';
  });
  h+='</tbody></table></div></div>';
  if(scout)h+='<div class="hm-foot">Tint = goals the opponent allows a game. Opp GA = the average across the week. Your players&rsquo; teams are in blue.</div>';
  uiPut('Schedule advantage',h,{v:'roster',s:'week',c:0});
  edgeStick();
}
/* Schedule advantage: the day header stays pinned while you scroll down the table.
   The table scrolls sideways, and a sideways scroller blocks a plain sticky <th>, so a copy of the header is pinned instead.
   Column widths are copied from the real header whenever the table resizes (ResizeObserver, never in a scroll handler);
   the sideways scroll position is copied on scroll (passive, one property write). */
function edgeStick(){
  if(UI.edgeRO){UI.edgeRO.disconnect();UI.edgeRO=null;}
  if(UI.edgeIO){UI.edgeIO.disconnect();UI.edgeIO=null;}
  var root=document.querySelector('.card[data-ut="Schedule advantage"] .edge-wrap');if(!root)return;
  var sc=root.querySelector(':scope>.scroll'),sh=root.querySelector('.edge-shin'),tb=sc&&sc.querySelector('table.edge'),ct=sh&&sh.querySelector('table.edge');
  if(!sc||!sh||!tb||!ct)return;
  var real=tb.querySelectorAll('thead th'),copy=ct.querySelectorAll('th');
  var sync=function(){
    var w=tb.getBoundingClientRect().width;if(!w)return;
    ct.style.width=w+'px';
    for(var i=0;i<real.length&&i<copy.length;i++)copy[i].style.width=real[i].getBoundingClientRect().width+'px';
    sh.scrollLeft=sc.scrollLeft;
    sh.classList.add('ready');root.classList.add('ready');
  };
  /* hairline under the header only once it is pinned (IntersectionObserver: no scroll handler, no layout reads while scrolling) */
  var bg=root.querySelector('.edge-shbg'),hr=root.querySelector(':scope>.edge-sent');
  if(window.IntersectionObserver&&bg&&hr){
    var pr=document.createElement('div');pr.style.cssText='position:fixed;top:0;height:calc(var(--sat) + 54px);visibility:hidden;pointer-events:none';
    document.body.appendChild(pr);var nav=Math.round(pr.getBoundingClientRect().height);pr.remove();
    UI.edgeIO=new IntersectionObserver(function(es){es.forEach(function(e){
      bg.classList.toggle('pinned',!e.isIntersecting&&e.boundingClientRect.top<nav+1);});},{rootMargin:(-nav-1)+'px 0px 0px 0px',threshold:1});
    UI.edgeIO.observe(hr);
  }
  sc.addEventListener('scroll',function(){sh.scrollLeft=sc.scrollLeft;},{passive:true});
  if(window.ResizeObserver){UI.edgeRO=new ResizeObserver(sync);UI.edgeRO.observe(tb);}
  sync();
}

var _mo=null,_msy=0;
function uiModalWatch(){
  var m=document.getElementById('modal');if(!m||_mo)return;
  _mo=new MutationObserver(function(){
    var open=m.classList.contains('open'),b=document.body;
    if(open&&!b.classList.contains('mlock')){_msy=window.pageYOffset||0;b.style.top=(-_msy)+'px';b.classList.add('mlock');}
    else if(!open&&b.classList.contains('mlock')){b.classList.remove('mlock');b.style.top='';window.scrollTo(0,_msy);}
  });
  _mo.observe(m,{attributes:true,attributeFilter:['class']});
}
function uiStart(){uiModalWatch();
  setInterval(function(){var el=document.getElementById('sub');if(el)el.textContent=D.league+' \u00b7 record '+D.rec+' \u00b7 updated '+D.updated+LK.age();var mu=document.getElementById('muUpd');if(mu)mu.textContent=muUpd();},60000);
  uiBuild();uiLayout();
  var secs=$$('section[id^="t-"]'),q=false;
  var mo=new MutationObserver(function(){if(q)return;q=true;setTimeout(function(){q=false;uiLayout();},0);});
  secs.forEach(function(s){mo.observe(s,{childList:true});});
  var mo2=new MutationObserver(function(){if(!decQ){decQ=true;(window.requestAnimationFrame||setTimeout)(uiDecorate);}});
  mo2.observe(document.body,{childList:true,subtree:true});
  document.addEventListener('click',function(e){
    var t=e.target;if(!t||!t.closest)return;
    var ck=t.closest('[data-chk]');
    if(ck){tdToggle(ck);return;}
    var ew=t.closest('[data-espn]');
    if(ew){ewOpen(ew.getAttribute('data-espn'));return;}
    if(t.closest('[data-espnweek]')){ewOpenWeek();return;}
    var ea=t.closest('[data-espnall]');
    if(ea){ewOpenAll(ea.getAttribute('data-espnall').split('|'));return;}
    var ex=t.closest('[data-exp]');
    if(ex&&!t.closest('a,button:not([data-exp])')){var k=ex.getAttribute('data-exp'),nx=ex.nextElementSibling,x=(nx&&nx.id==='x-'+k)?nx:document.getElementById('x-'+k);/* the same move can be on Today and the Game plan: open the one tapped */UI.exp=UI.exp||{};UI.exp[k]=!UI.exp[k];ex.classList.toggle('open',UI.exp[k]);if(x)rxToggle(x,UI.exp[k]);return;}
    var kb=t.closest('[data-keep]');
    if(kb){kpClick(kb.getAttribute('data-keep'));return;}
    var ts=t.closest('details.tsmall > summary');
    if(ts){UI.open.tsmall=!(ts.parentNode._xp?ts.parentNode._xp.target:ts.parentNode.open);}
    var dsm=t.closest('details > summary');
    if(dsm&&!t.closest('a,button')){e.preventDefault();dtToggle(dsm.parentNode);return;}
    var g=t.closest('[data-go]');
    if(g){showTab(g.getAttribute('data-go'));return;}
    var b=t.closest('[data-st]');
    if(b){var ns=b.getAttribute('data-st'),chg=String(ns)!==String(UI.st.sel);UI.st.sel=ns;uiStreams();if(chg)stSwIn();return;}
    b=t.closest('[data-stpos]');
    if(b){var np=b.getAttribute('data-stpos'),chp=np!==UI.st.pos;UI.st.pos=np;uiStreams();if(chp)stSwIn();return;}
    b=t.closest('[data-ew]');
      if(b){UI.edgeWin=+b.getAttribute('data-ew');uiEdge();return;}
    b=!t.closest('a.pl')&&t.closest('[data-hmt]');
      if(b){var tm=b.getAttribute('data-hmt');UI.hmOpen=UI.hmOpen===tm?'':tm;if(typeof hap==='function')hap('sel');uiEdge();return;}
      b=t.closest('[data-sw]');
    if(b){WI.add=b.getAttribute('data-sw');WI.addQ='';if(typeof streamsRender==='function')streamsRender();showTab('moves/swap');return;}
    var h=t.closest('.card.collapsible > h2');
    if(h){cardToggle(h.parentNode);}
  });
}

/* ---------- player card (redesigned) ---------- */
function pcTrend(p){
  var c=p.own_chg;if(c==null||isNaN(c)||Math.abs(c)<0.1)return '';
  return '<span class="pc-tr '+(c>0?'u':'d')+'">'+(c>0?'\u25B2':'\u25BC')+f(Math.abs(c),1)+'</span>';
}
/* how many ESPN leagues roster and start him: a quick trust check on an add nobody knows */
function ownLine(p){
  if(!p||(p.pst==null&&p.own==null))return '';
  var c=p.own_chg,tr=(c!=null&&Math.abs(c)>=1)?' '+pcTrend(p):'';
  if(p.pst==null)return '<span>Rostered in '+f(p.own,0)+'% of ESPN leagues'+tr+'</span>';
  return '<span>Started in '+f(p.pst,0)+'% of ESPN leagues</span>'+(p.own!=null?' &middot; <span>'+f(p.own,0)+'% rostered'+tr+'</span>':'');
}
function pcTag(p){
  if(p.out==null||p.ppg==null||(p.gp!=null&&p.gp<6))return '';
  var d=p.out-p.ppg;
  return d>=0.25?'<span class="pc-vt u" title="Likely to improve">\u25B2</span>':(d<=-0.25?'<span class="pc-vt d" title="Running hot">\u25BC</span>':'');
}
function pcWeak(grp){
  var a=(D.mine||[]).filter(function(x){return x.grp===grp&&x.slot!=='IR';});
  a.sort(function(x,y){return x.out-y.out;});return a[0]||null;
}
function pcShort(n){return typeof shortName==='function'?shortName(n):n;}
function pcToday(p){
  if(!p.gt)return tile2('No game','Today');
  var now=Date.now(),t=p.gt,s;
  try{s=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',hour:'numeric',minute:'2-digit'}).format(new Date(t));}catch(e){s='';}
  return now>=t?tile2('Started','Today'):tile2(s,'Game tonight (ET)');
}
/* Player rank (ranks.py): where he stands among every NHL forward / defenseman / goalie, by projected points a game
   in this league's scoring. One plain number, his position rank under it, a tier and how he's ranked so far. */
var RK_T=['Elite','Strong starter','Starter','Streamer','Replaceable'];
var RK_G={F:['forward','forwards'],D:['defenseman','defensemen'],G:['goalie','goalies']};
var RK_P={C:'centers',LW:'left wings',RW:'right wings',D:'defensemen',G:'goalies'};
function rkOrd(n){var v=n%100,s=(v>=11&&v<=13)?'th':({1:'st',2:'nd',3:'rd'}[n%10]||'th');return n+s;}
function rkTeams(){return Math.max(1,(D.teams||[]).length||10);}
function rkHtml(p){
  /* one compact row (user, 2026-12-16: "the ranking section takes up a little too much space and gets a little wordy"):
     #rank of pool, group + tier chip, then his position rank and season rank on one muted line, chevron opens Rankings
     (which says what it's ranked by) */
  var r=p.rk;if(!r)return '';
  var g=RK_G[p.grp]||['player','players'],same=(p.pos==='D'||p.pos==='G'),bits=[];
  if(!same)bits.push(rkOrd(r.p)+' of '+r.pn+' '+esc(p.pos));
  if(r.s!==r.g)bits.push(rkOrd(r.s)+' in points so far');
  return '<button type="button" class="rk rk2" id="rkGo" data-rkgo="'+p.id+'" aria-label="See all '+esc(rkPosName(p))+'"><div class="rk-n"><div class="rk-big">#'+r.g+'</div><div class="rk-of">of '+r.gn+'</div></div>'
    +'<div class="rk-b"><div class="rk-h">'+(g[1].charAt(0).toUpperCase()+g[1].slice(1))+' <span class="rk-t t'+r.t+'">'+RK_T[r.t]+'</span></div>'
    +(bits.length?'<div class="rk-l">'+bits.join(' &middot; ')+'</div>':'')+'</div>'
    +'<svg class="rk-chev" viewBox="0 0 8 14"><path d="M1.5 1.5L6.5 7l-5 5.5"/></svg></button>';
}
/* season fantasy points + where he went in the draft and how his team got him (user, 2026-12-08) */
function pcOrd(n){var v=n%100;return n+((v>10&&v<14)?'th':({1:'st',2:'nd',3:'rd'}[n%10]||'th'));}
function pcDay(ms){var d=new Date(ms);return RET_MO[d.getMonth()]+' '+d.getDate();}
function pcTeamName(id){var t=(D.teams||[]).filter(function(x){return String(x.id)===String(id);})[0];return t?(t.me?'you':t.name):'';}
function pcSeason(p){
  var tot=p.tot!=null?p.tot:((p.ppg||0)*(p.gp||0));
  var h='<div class="pc-ss"><div class="pc-t"><div class="pc-tv">'+f(tot,1)+'</div><div class="pc-tk">Fantasy points</div></div>';
  var dr=D.draft&&D.draft[p.id],ac=D.acq&&D.acq[p.id],own=p.slot!=='FA'?ownerTeam(p.id):null,dv=null,dk=null;
  if(dr&&dr[1]){
    var by=pcTeamName(dr[3]);
    dv='Round '+dr[1]+(dr[2]?', pick '+dr[2]:'');
    dk=(dr[0]?pcOrd(dr[0])+' overall':'Drafted')+(by?(by==='you'?' by you':' by '+esc(by)):'')+(dr[4]?' &middot; keeper':'');
  }else if(ac&&ac[0]==='DRAFT'&&own){dv='Drafted';dk=own.me?'by you':'by '+esc(own.name);}
  else if(D.draft&&Object.keys(D.draft).length){dv='Undrafted';dk='Nobody took him in your draft';}
  if(dv)h+='<div class="pc-t"><div class="pc-tv">'+dv+'</div><div class="pc-tk">'+dk+'</div></div>';
  h+='</div>';
  /* how his current team got him, only when it isn't the draft pick already shown */
  if(own&&ac&&ac[1]&&ac[0]!=='DRAFT'){
    var who=own.me?'You':esc(own.name),how=ac[0]==='TRADE'?' traded for him ':' picked him up ';
    h+='<div class="pc-acq">'+who+how+pcDay(ac[1])+'</div>';
  }
  return h;
}
function svTxt(v){return f(v,3).replace(/^0(?=\.)/,'');}   /* .912, the way hockey writes save % */
function tile2(v,k){return '<div class="pc-t"><div class="pc-tv">'+v+'</div><div class="pc-tk">'+k+'</div></div>';}
function modal(p){
  var isG=p.grp==='G',unit=isG?'pts/start':'pts/game';
  function tile(v,k){return '<div class="pc-t"><div class="pc-tv">'+v+'</div><div class="pc-tk">'+k+'</div></div>';}
  function row(k,v,note){return '<div class="pc-r"><div>'+k+(note?'<div class="pc-n">'+note+'</div>':'')+'</div><b>'+v+'</b></div>';}
  var slNow=rdSlNow(p),slot=p.slot==='FA'?({FREEAGENT:'Free agent',WAIVERS:'Waivers'}[p.st]||p.st||'Free agent'):({BN:'Bench',IR:'Injured reserve'}[slNow]||slNow);
  var own=p.slot!=='FA'?ownerTeam(p.id):null;
  if(own&&!own.me)slot='On '+own.name;                    /* someone else's player (opened from search or a matchup) */
  /* his fantasy team opens its team page, like a team name anywhere else (2026-12-19) */
  var sub=[esc(p.pos),esc(p.tm),own&&!own.me&&own.id!=null?'<span class="pc-own" role="button" tabindex="0" data-tp="'+own.id+'">'+esc(slot)+'</span>':esc(slot)];if(p.own!=null)sub.push(f(p.own,0)+'% rostered'+(pcTrend(p)?' '+pcTrend(p):''));
  var h='<div class="mhead'+(pcTeamCol(p.tm)?' pc-tmh':'')+'">'+(typeof avHtml==='function'?avHtml(p.id,p.tm):'')
    +'<div class="pc-id"><b>'+esc(p.n)+'</b><div class="muted">'+sub.join(' &middot; ')+'</div></div>'
    +'<button class="x" id="mx">&times;</button></div>';
  h+=injBox(p,'pc-inj');
  /* Scout (the diehard level) gets a third tab, Deep stats; Coach and Autopilot find it under "More stats" in Overview */
  var scout=lvNow()==='scout',pct=UI.pct==='gl'?'gl':(UI.pct==='ds'&&scout?'ds':'ov');CMP.on=false;UPD.pc=p.id;
  function tb(k,l){return '<button type="button" role="tab" data-pct="'+k+'"'+(pct===k?' class="on"':'')+'>'+l+'</button>';}
  h+='<div class="pcseg'+(!scout&&pct==='gl'?' two':'')+'"'+(scout?' style="--n:3;--i:'+['ov','gl','ds'].indexOf(pct)+'"':'')+' role="tablist"><i class="th"></i>'
    +tb('ov','Overview')+tb('gl','Game log')+(scout?tb('ds','Deep stats'):'')+'</div><div id="pcOv"'+(pct!=='ov'?' hidden':'')+'>';

  /* headline + plain-English verdict */
  var d=(p.out!=null&&p.ppg!=null)?p.out-p.ppg:null,vc='pc-flat',vt='Producing about what we expect';
  /* the season gap alone can mislead: when the last 15 days (4+ games) already sit at or past the projection,
     say so instead of "likely to improve" / "may cool off" (user, 2026-12-16, Simashev 1.42 season, 2.00 lately, 1.79 projected) */
  var rcOk=p.rec!=null&&(p.rgp==null||p.rgp>=4);
  if(p.gp!=null&&p.gp<6){vt='Small sample so far, early read';}
  else if(d!=null&&d>=0.25){if(rcOk&&p.rec>=p.out)vt='Slow start, back on track lately';else{vc='pc-up';vt='▲ Underperforming his role, likely to improve';}}
  else if(d!=null&&d<=-0.25){if(rcOk&&p.rec<=p.out)vt='Hot start, cooled off lately';else{vc='pc-down';vt='▼ Running hot, may cool off';}}
  h+='<div class="pc-hero"><div class="pc-k">Projected '+unit+'</div><div class="pc-big">'+f(p.out)+'</div>'
    +'<div class="pc-sub">Averaging '+f(p.ppg)+' this season'+(p.rec!=null?' &middot; '+f(p.rec)+' over the last 15 days':'')+'</div>'
    +(scout?'':'<span class="pc-chip '+vc+'">'+vt+'</span>')+'</div>';   /* Ryft's read: not on Scout */
  h+=rkHtml(p);

  /* quick tiles */
  var t='';
  if(p.gl!=null)t+=tile(p.gl,'Games left this week');else if(p.g7!=null)t+=tile(p.g7,'Games, next 7 days');
  /* goalies: this row is only about this week (games, start chance, today); GAA / save % live once, in Season.
     His role is the start chance; the "Starter/Backup" word only shows when there is no start chance. */
  if(isG){if(p.sp!=null)t+=tile(Math.round(p.sp*100)+'%','Start chance');else if(p.rl&&p.rl!=='Not listed')t+=tile(esc(rlTxt(p.rl)),'Role');}
  else if(p.rl&&p.rl!=='Not listed')t+=tile(esc(rlTxt(p.rl)),'Line / power play');
  /* ice time / game moved to Usage: three columns fit the phone, four wrapped (2026-12-13) */
  t+=pcToday(p);
  if(t)h+='<div class="pc-tiles">'+t+'</div>';
  h+='<div class="pc-acts">'+cmpBtn(p,null,'Compare with…')+'</div>';

  var wk=null;
  if(p.slot==='FA'){
    wk=pcWeak(p.grp);var u=wk?p.out-wk.out:up(p);
    var wiW=(D.streams&&D.streams.whatif)||null,canSw=!!(wk&&wiW&&wiFind(wiW.fas,p.id));   /* Try swap only knows the free agents the plan scored */
    h+='<div class="pc-vs"><div>'+(wk?'Vs your weakest '+p.grp+', <b>'+esc(pcShort(wk.n))+'</b> ('+f(wk.out)+'): ':'Versus your weakest '+p.grp+': ')
      +'<b class="'+(u>=0.2?'good':(u<0?'bad':''))+'">'+sgn(u)+'</b> '+unit+'</div>'
      +(canSw?'<button type="button" class="pc-swap" id="pcSwap">Try swap</button>':'')+'</div>';
  }

  /* season */
  h+='<div class="pc-h">Season &middot; '+(p.gp==null?'-':p.gp)+' games</div>'+pcSeason(p)+'<div class="pc-grid6'+(isG?' g4':'')+'">';
  if(isG){   /* 2x2, no empty cell; goals against is left out (it is GAA x games) */
    h+=tile(p.gaa==null?'-':f(p.gaa,2),'GAA')+tile(p.svp==null?'-':svTxt(p.svp),'Save %')+tile(p.w==null?'-':p.w,'Wins')
      +tile(p.qs!=null?f(p.qs*100,0)+'%':(p.ga==null?'-':p.ga),p.qs!=null?'Quality starts':'Goals against');
  }else{
    h+=tile(p.g,'Goals')+tile(p.a,'Assists')+tile(p.ppp,'PP points')+tile(p.sog,'Shots')+tile(p.hit,'Hits')+tile(p.blk,'Blocks');
  }
  h+='</div>';

  /* usage */
  var u='';
  if(!isG&&p.toi!=null)u+=row('Ice time',f(p.toi,1)+' min / game');
  if(!isG&&p.tr!=null)u+=row('Ice time, last 5 games',sgn(p.tr,1)+' min','Compared with his season average');
  if(!isG&&p.pp!=null)u+=row('Power-play time',f(p.pp,1)+' min / game');
  if(u)h+='<div class="pc-h">Usage</div>'+u;

  /* advanced: the technical numbers, folded away */
  var a='';
  if(p.exp!=null)a+=row('Luck-adjusted',f(p.exp)+' '+unit,'What he would average if puck luck evened out');
  if(p.proj!=null)a+=row('ESPN projection',f(p.proj)+' '+unit);
  if(!isG&&p.ixg!=null)a+=row('Expected goals',f(p.ixg,1),'Goals his shot quality suggests');
  if(!isG&&p.gx!=null)a+=row('Goals vs expected',sgn(p.gx,1),p.gx>=1?'Scoring more than his chances suggest (may cool)':(p.gx<=-1?'Scoring less than his chances suggest (due to rise)':'In line with his chances'));
  if(!isG&&p.shp!=null)a+=row('Shooting %',f(p.shp*100,0)+'%');
  if(isG&&p.gsax!=null)a+=row('Goals saved vs expected',sgn(p.gsax,1));
  if(a)h+='<details class="pc-det"><summary>Advanced stats</summary>'+a+'</details>';
  if(!scout)h+='<details class="pc-det pc-more"><summary>More stats</summary><div id="pcDs2" data-id="'+p.id+'"></div></details>';

  if(p.fl&&p.fl.length)h+='<div class="pc-h">Notes</div><ul class="pc-fl">'+p.fl.map(function(x){return '<li>'+esc(String(x).replace(' - ',', '))+'</li>';}).join('')+'</ul>';
  h+='</div><div id="pcGl" data-id="'+p.id+'"'+(pct==='gl'?'':' hidden')+'></div>'+(scout?'<div id="pcDs" data-id="'+p.id+'"'+(pct==='ds'?'':' hidden')+'></div>':'');
  shOver(function(){sheetShow(h);});                       /* from inside another card: slides in over it, with Back */
  pcTeamLook(p);
  if(pct!=='ov')pcTabSet(pct);
  var mo=$('#pcDs2'),ms=mo&&mo.parentNode.querySelector('summary');
  if(ms)ms.addEventListener('click',function(){if(!mo._ld){mo._ld=1;dsLoad(mo);}});
  var rg=$('#rkGo');
  if(rg)rg.addEventListener('click',function(){rkvOpen(p);});
  var sw=$('#pcSwap');
  if(sw&&wk)sw.addEventListener('click',function(){
    sheetCloseNow();
    if(typeof showTab==='function')showTab('moves/swap');
    if(typeof wiPick==='function'){wiPick('drop',String(wk.id));wiPick('add',String(p.id));}
    setTimeout(function(){var o=document.getElementById('wiOut');if(o&&o.scrollIntoView){try{o.scrollIntoView({block:'center'});}catch(e){}}glReset();},120);
  });
}

/* Player cards wear their NHL team (user, 2026-12-17: "the light faded hue influenced by team going well with the logo in
   the back"; picked the stronger "A" mockup, /mnt/project-files/screens/player-card-team/). The sheet's glow comes from the
   team's main color with its second color in the top-left corner, and the team logo sits big and faint in the top-right.
   Only the glow changes: layout, numbers and the green/red of good/bad stay as they are. The colors and logo are set as
   variables on the card's own scroll surface (the sheet, or the layer pushed over a matchup or game); app.css paints them
   on that surface, its grab strip and its sticky header at the same offsets, like the normal glow. */
var NHL_TC2={BUF:'#FFB81C',CGY:'#F1BE48',CAR:'#A2AAAD',CHI:'#FF671B',COL:'#236192',CBJ:'#CE1126',DAL:'#8F8F8C',EDM:'#041E42',
  FLA:'#B9975B',MIN:'#A6192E',MTL:'#192168',NSH:'#041E42',NYI:'#F47D30',NYR:'#CE1126',OTT:'#C2912C',SJS:'#EA7200',SEA:'#99D9D9',
  STL:'#FCB514',VAN:'#00843D',VGK:'#C8102E',WSH:'#041E42',WPG:'#AC162C',ANA:'#B9975B'};
var NHL_TAL={LA:'LAK',NJ:'NJD',SJ:'SJS',TB:'TBL',UTAH:'UTA',WAS:'WSH',VEG:'VGK'};
function pcTeamCol(tm){
  var k=String(tm||'').toUpperCase();k=NHL_TAL[k]||k;
  var t=typeof NHL_ACC!=='undefined'?NHL_ACC.filter(function(x){return x[0]===k;})[0]:null;
  return t?[t[2],NHL_TC2[k]||t[2]]:null;
}
function pcTeamLook(p){
  var hs=document.querySelectorAll('#modal .mhead.pc-tmh'),hd=hs[hs.length-1],c=pcTeamCol(p.tm);
  if(!hd||!c)return;
  var sf=hd.parentElement,lp='/i/teamlogos/nhl/500/'+String(p.tm).toLowerCase()+'.png';
  sf.style.setProperty('--tc',c[0]);sf.style.setProperty('--tc2',c[1]);
  sf.style.setProperty('--tlg','url("'+ESPN_RS+lp+'&w=300&h=300")');
}

SF.compare='<svg viewBox="0 0 28 28"><path class="s" d="M8.5 22V12M14 22V6.5M19.5 22v-7.5"/></svg>';

/* ---------- show a sheet, or swap what an open sheet shows (no second slide-up) ---------- */
function sheetShow(h){
  var m=$('#modal'),bx=m.querySelector('.box');
  h=String(h).replace(/ loading="lazy"/g,'');           /* pictures in a sheet load at once (see shEager): never deferred, not even for a frame */
  if(typeof SH!=='undefined'&&SH.open&&bx&&bx._shl&&m.classList.contains('open')&&!m.classList.contains('fading'))return shlShow(bx,h);
  if(typeof SH!=='undefined'&&SH.open&&bx&&m.classList.contains('open')&&!m.classList.contains('fading')){
    bx.innerHTML='<div class="grab"></div>'+h;
    var x=bx.querySelector('#mx');if(x){x.innerHTML=SF.xmark;x.className='x gbtn glass';x.setAttribute('aria-label','Close');}
    var d=SH.dir||'';SH.dir=null;
    bx.scrollTop=0;bx.classList.remove('sw-in','sw-r','sw-l');void bx.offsetWidth;bx.classList.add(d==='r'?'sw-r':(d==='l'?'sw-l':'sw-in'));
  }else{
    m.innerHTML='<div class="box">'+h+'</div>';m.classList.add('open');
    if(typeof sheetOpen==='function')sheetOpen();
  }
  var mx=$('#mx');if(mx)mx.addEventListener('click',closeModal);
  return m.querySelector('.box');
}
/* ---------- a page pushed inside the sheet: a player opened from a matchup or from a game ----------
   (user, 2026-12-15: tapping a player in a matchup "is not smooth at all", and "if you scroll down it just exits you out of
   the matchup"). The player used to REPLACE the matchup (hard cut, scroll lost) and a pull-down closed everything. Now the
   player is its own layer that slides in from the right over the matchup, which stays exactly where it was underneath
   (scroll, day, live scores). Back, a swipe from the left edge or a pull-down at the top slide the layer away and show the
   matchup again; only the close button shuts the whole sheet. Transform and opacity only. */
function shlBox(){var m=document.getElementById('modal'),bx=m&&m.querySelector('.box');return bx&&bx._shl&&!bx._shl.out?bx:null;}
/* the scroll box of the page on top: the top pushed layer, else the sheet itself */
function shScr(){var bx=document.querySelector('#modal .box');return bx&&bx._shl?bx._shl.L:bx;}
/* Pages can stack (matchup > player > compare). The page underneath gives up its element ids while covered, so the page on
   top (often another player card with the same ids) never finds the hidden one, and the hidden page's live repaints pause. */
function shlIds(root,off){
  if(!root)return;
  if(off){[].forEach.call(root.querySelectorAll('[id]'),function(e){e.setAttribute('data-shid',e.id);e.removeAttribute('id');});}
  else{[].forEach.call(root.querySelectorAll('[data-shid]'),function(e){e.id=e.getAttribute('data-shid');e.removeAttribute('data-shid');});}
}
function shlUnder(bx,s){return s.under||[].filter.call(bx.children,function(e){return !e.classList.contains('shl')&&!e.classList.contains('shl-dim')&&!e.classList.contains('grab');});}
/* push a page over whatever the sheet shows now; label = the Back button's text */
function shlPush(label,aria,fill){
  var m=document.getElementById('modal'),bx=m&&m.querySelector('.box');
  if(!bx||!SH.open||m.classList.contains('fading')||(bx._shl&&bx._shl.out)){fill();return;}
  var st=bx._shs||(bx._shs=[]);
  if(st.length>=4||(bx._shl&&bx._shl.fresh)){fill();return;}     /* deep enough: the new page takes the top one's place */
  var prev=bx._shl,L=document.createElement('div'),dm=document.createElement('div');
  dm.className='shl-dim';L.className='shl pushing';
  L.innerHTML='<div class="grab"></div><div class="gm-bk"><button type="button" class="gm-back" data-shback aria-label="'+esc(aria)+'">'+SF.chev+'<span>'+esc(label)+'</span></button></div>';
  var s={L:L,dm:dm,fresh:1,under:prev?prev.L:null};
  dm.style.zIndex=8+st.length*2;L.style.zIndex=9+st.length*2;
  dm.style.top=L.style.top=bx.scrollTop+'px';bx.appendChild(dm);bx.appendChild(L);
  shlIds(prev?prev.L:bx,1);
  /* the layers sit at the sheet's scroll position: if anything scrolls the covered sheet (scrollIntoView, focus), put it back */
  s.y=prev?prev.y:bx.scrollTop;
  if(!bx._shlsc){bx._shlsc=1;bx.addEventListener('scroll',function(){var q=bx._shs;if(q&&q.length&&bx.scrollTop!==q[0].y)bx.scrollTop=q[0].y;},{passive:true});}
  st.push(s);bx._shl=s;bx.classList.add('shl-on');
  L.addEventListener('scroll',function(){shlHy(L);},{passive:true});
  fill();s.fresh=0;shlHy(L);
  if(RM){L.classList.remove('pushing');shlSet(bx,1);return;}
  shlSet(bx,0);void L.offsetWidth;
  requestAnimationFrame(function(){if(bx._shl===s)shlSet(bx,1,0.5);});
  setTimeout(function(){L.classList.remove('pushing');},520);
}
function shlShow(bx,h){
  h=String(h).replace(/ loading="lazy"/g,'');
  var s=bx._shl,L=s.L,bk=L.querySelector('.gm-bk');
  while(bk.nextSibling)L.removeChild(bk.nextSibling);
  bk.insertAdjacentHTML('afterend',h);
  var x=L.querySelector('#mx');if(x){x.innerHTML=SF.xmark;x.className='x gbtn glass';x.setAttribute('aria-label','Close');x.addEventListener('click',closeModal);}
  if(!s.fresh){L.scrollTop=0;L.classList.remove('sw-in');void L.offsetWidth;L.classList.add('sw-in');shlHy(L);}
  SH.dir=null;
  return L;
}
/* where a pushed layer's sticky header sits right now (62 px down at rest, 20 px once pinned), so its glow lines up with the layer's */
/* is anything scrolled under the sheet's (or pushed page's) sticky header? turns on its soft scroll edge (app.css) */
function shEdge(sc){
  var h=sc._mh&&sc._mh.parentNode===sc?sc._mh:(sc._mh=sc.querySelector(':scope>.mhead')),n=h&&h.nextElementSibling;
  var on=!!(n&&n.getBoundingClientRect().top<h.getBoundingClientRect().bottom-1);
  if(on!==!!sc._scu){sc._scu=on;sc.classList.toggle('sc-u',on);}
}
document.addEventListener('scroll',function(e){
  var sc=e.target;if(sc&&sc.classList&&(sc.classList.contains('shl')||(sc.classList.contains('box')&&sc.parentNode&&sc.parentNode.id==='modal')))shEdge(sc);
},{passive:true,capture:true});
function shlHy(L){
  var h=L._hd&&L._hd.parentNode===L?L._hd:(L._hd=L.querySelector(':scope>.mhead'));if(!h)return;
  var y=Math.max(20,h.offsetTop-Math.max(0,L.scrollTop));   /* a bounce past the top moves the art with the header (::before) */if(y!==L._hy){L._hy=y;L.style.setProperty('--hy',y+'px');}
}
/* p = how far the top layer is in (1 = covering the page). The page underneath slides a little to the left and dims, like iOS. */
function shlSet(bx,p,dur){
  var s=bx._shl;if(!s)return;
  var W=bx.clientWidth||390,tr=dur?'transform '+dur+'s var(--soft-spring)':'none',to=dur?'opacity '+dur+'s var(--soft-spring)':'none';
  s.L.style.transition=tr;s.dm.style.transition=to;
  s.L.style.transform=p>=1?'':'translate3d('+((1-p)*W).toFixed(1)+'px,0,0)';
  s.dm.style.opacity=(p*0.12).toFixed(3);
  shlUnderX(bx,s,-0.3*W*p,dur);
}
function shlUnderX(bx,s,x,dur){
  if(s.under){s.under.style.transition=dur?'transform '+dur+'s var(--soft-spring)':'none';s.under.style.transform=x?'translate3d('+x.toFixed(1)+'px,0,0)':'';}
  else{bx.style.setProperty('--shd',dur?dur+'s':'0s');bx.style.setProperty('--shx',x.toFixed(1)+'px');}
}
/* the top layer pulled down from its top: it follows the finger, the page underneath is already in place */
function shlDown(bx,dy,dur){
  var s=bx._shl;if(!s)return;
  var H=bx.clientHeight||700;
  shlUnderX(bx,s,0,0);
  s.L.style.transition=dur?'transform '+dur+'s var(--soft-spring)':'none';s.dm.style.transition=dur?'opacity '+dur+'s var(--soft-spring)':'none';
  s.L.style.transform=dy>0?'translate3d(0,'+dy.toFixed(1)+'px,0)':'';
  s.dm.style.opacity=(0.12*Math.max(0,1-dy/H)).toFixed(3);
}
/* back to the page underneath: 'r' slides the top layer off to the right, 'd' down (after a pull) */
function shlPop(how,dur){
  var bx=shlBox();if(!bx)return;
  var s=bx._shl;if(!bx._swx)cfgUnder(bx);s.out=1;
  var d=RM?0:(dur||(how==='d'?0.38:0.42)),H=bx.clientHeight||700;
  if(how==='d'){shlUnderX(bx,s,0,0);s.L.style.transition=d?'transform '+d+'s cubic-bezier(.25,.6,.35,1)':'none';s.dm.style.transition=d?'opacity '+d+'s ease':'none';
    s.L.style.transform='translate3d(0,'+(H+40)+'px,0)';s.dm.style.opacity='0';}
  else shlSet(bx,0,d);
  shlIds(s.under||bx,0);                                     /* the page underneath is live again at once */
  setTimeout(function(){
    if(s.L.parentNode)s.L.parentNode.removeChild(s.L);if(s.dm.parentNode)s.dm.parentNode.removeChild(s.dm);
    var st=bx._shs||[],i=st.indexOf(s);if(i>=0)st.splice(i,1);
    if(s.under){s.under.style.transition='';s.under.style.transform='';}
    if(bx._shl===s)bx._shl=st[st.length-1]||null;
    if(!bx._shl){bx.classList.remove('shl-on');bx.style.removeProperty('--shx');bx.style.removeProperty('--shd');}
    if(bx.classList.contains('st-box'))cfgWire();
    /* catch up on anything that changed while it was covered */
    if(document.getElementById('muBody')&&typeof muLive==='function'){try{muLive();}catch(e){}}
    if(document.getElementById('gmBody')&&typeof gmLoad==='function'){clearTimeout(GM.tm);gmLoad();}
  },Math.round(d*1000)+20);
}
/* any card opened from inside a sheet (a player from a matchup, a game or Compare; Compare from a player) pushes over it;
   the Back button names the page it returns to */
function shlLabel(){
  var sc=shScr();if(!sc)return 'Back';
  if(sc.querySelector('#muPage'))return 'Matchup';
  if(sc.querySelector('.cm-top,#cmQ'))return 'Compare';
  var b=sc.querySelector('.mhead .pc-id b');var t=b?String(b.textContent||'').trim():'';
  if(!t)return 'Back';
  return t.length>18&&typeof shortName==='function'?shortName(t):t;
}
function shOver(fill){
  var m=document.getElementById('modal');
  if(SH.open&&m&&m.classList.contains('open')&&!m.classList.contains('fading')){var l=shlLabel();shlPush(l,'Back to '+l,fill);}
  else fill();
}
/* Pictures in a sheet load right away, not lazily (2026-12-06, game page: pictures went blank after scrolling to the bottom).
   Safari decides "lazy" by the page's viewport, not the sheet's own scroll box, and a sheet is only a few dozen small
   pictures, so there is nothing to save. */
function shEager(root){if(root&&root.querySelectorAll)[].forEach.call(root.querySelectorAll('img[loading="lazy"]'),function(i){i.loading='eager';});}
/* every way content gets into a sheet (open, swipe, tab, live repaint) goes through one watcher */
(function(){var m=document.getElementById('modal');if(!m||!window.MutationObserver)return;shEager(m);
  new MutationObserver(function(ms){for(var i=0;i<ms.length;i++)for(var j=0;j<ms[i].addedNodes.length;j++){var n=ms[i].addedNodes[j];
    if(n.nodeType===1){if(n.tagName==='IMG'&&n.loading==='lazy')n.loading='eager';else shEager(n);}}}).observe(m,{childList:true,subtree:true});})();

/* a list still loading: gray rows the size of what's coming (app.css .skl), never a spinner and "Loading" (2026-12-15) */
function skPut(el,h){var was=!!el.querySelector('.skl');el.innerHTML=h;if(was)swIn(el);}
function skRows(n,av){var h='<div class="skl" aria-label="Loading">';for(var i=0;i<(n||3);i++)h+='<div class="skl-r">'+(av===false?'':'<i class="sk sk-a"></i>')+'<div class="sk-m"><i class="sk"></i><i class="sk"></i></div><i class="sk sk-v"></i></div>';return h+'</div>';}
/* ---------- game logs: recent games, loaded from gamelog.json only when a card or Compare needs them ---------- */
var GLG={d:null,p:null};
function glLoad(){
  if(GLG.p)return GLG.p;
  if(!D.gl||!D.gl.n||typeof fetch!=='function'){GLG.p=Promise.resolve(null);return GLG.p;}
  GLG.p=fetch('gamelog.json?v='+D.gl.v).then(function(r){return r.ok?r.json():null;}).catch(function(){return null;})
    .then(function(j){GLG.d=(j&&j.p)?j:null;return GLG.d;});
  return GLG.p;
}
function glRows(id){
  id=String(id);var b=(GLG.d&&GLG.d.p&&GLG.d.p[id])||[],F=GLG.f[id];if(!F||!F.length)return b;
  var m=GLG.m[id];if(m&&m.b===b&&m.F===F)return m.r;
  /* the build's recent games win (newer than the cached full season); the full season adds everything before them */
  var have={};b.forEach(function(r){have[muEtd(r[0])]=1;});
  var r=b.concat(F.filter(function(x){return !have[muEtd(x[0])];})).sort(function(x,y){return y[0]-x[0];});
  GLG.m[id]={b:b,F:F,r:r};return r;
}
/* Every game he's played this season, fetched once per card per session when the Game log tab opens, so the chart can
   swipe back past the build's last 15 (gamelog.py keeps those short so gamelog.json stays small). */
GLG.f={};GLG.fx={};GLG.m={};
function glFull(id,cb){
  id=String(id);if(GLG.fx[id]||typeof fetch!=='function'||location.protocol==='file:')return;
  GLG.fx[id]='w';
  fetch('/api/gamelog?full=1&ids='+id,{credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).catch(function(){return null;})
    .then(function(j){var r=j&&j.p&&j.p[id];GLG.fx[id]=r?'y':'f';
      if(r&&r.length>glRows(id).length){GLG.f[id]=r;if(cb)cb();}});
}
/* draw the pane and put its chart back on the page you were looking at */
function glPut(g,html,morph){if(!g)return;if(morph)uiMorph(g,html);else g.innerHTML=html;glcMount(g);}
/* A player the build didn't fetch (deep free agents from search) gets his log from the server on demand, once per
   session: GLG.x[id] = 'w' waiting, 'y' answered (rows may be empty = really no games), 'f' couldn't load. */
GLG.x={};
function glHave(id){return !!(GLG.d&&GLG.d.p&&GLG.d.p[String(id)]);}
function glNeed(ids,cb){
  ids=ids.filter(function(id){id=String(id);return id&&!glHave(id)&&GLG.x[id]!=='w'&&GLG.x[id]!=='y';});
  if(!ids.length||typeof fetch!=='function'||location.protocol==='file:'){ids.forEach(function(id){GLG.x[String(id)]='f';});return false;}
  ids.forEach(function(id){GLG.x[String(id)]='w';});
  fetch('/api/gamelog?ids='+ids.join(','),{credentials:'same-origin'}).then(function(r){return r.ok?r.json():null;}).catch(function(){return null;})
    .then(function(j){
      var p=j&&j.p;
      if(p){if(!GLG.d)GLG.d={p:{},nx:{}};if(!GLG.d.p)GLG.d.p={};}
      ids.forEach(function(id){id=String(id);
        if(p&&p[id]){if(p[id].length)GLG.d.p[id]=p[id];GLG.x[id]='y';}else GLG.x[id]='f';});
      if(cb)cb();
    });
  return true;
}
/* Tonight's game comes from the live box score, never from the build: a build that ran mid-game saved a half-played
   line (2026-12-06: Barron's 12/6 row said 0.0, 0 G, 0:51 TOI while the game page showed his goal). The server now
   leaves unfinished games out; here, any game the live feed has for this player replaces that day's row, with
   ESPN's own points (lvGet) and a Live tag until it's final. Averages, chart and "best" only use finished games. */
function glWithLive(p){
  var rows=glRows(p.id),L=LIVE.pts[p.id];if(!L||!L.c)return rows;
  var e=null;for(var i=0;i<LIVE.ev.length;i++)if(LIVE.ev[i].id===L.g)e=LIVE.ev[i];
  if(!e||e.st==='pre'||!e.start)return rows;
  var tm=lvAb(p.tm),home=e.h.ab===tm?1:0,opp=home?e.a.ab:e.h.ab;
  if(e.h.ab!==tm&&e.a.ab!==tm)return rows;
  var G=lvGet(p.id)||L,c=G.c||L.c,day=muEtd(e.start),r;
  if(L.gk){var won=e.st==='post'&&(home?e.h.w:e.a.w);r=[e.start,opp,home,G.p,won?1:0,c.ga,c.sv,c.sa,0,c.toi];}
  else r=[e.start,opp,home,G.p,c.g,c.a,c.sog,c.hit,c.blk,c.toi,0];
  if(e.st!=='post')r.lv=1;
  return [r].concat(rows.filter(function(x){return muEtd(x[0])!==day;})).sort(function(a,b){return b[0]-a[0];});
}
function glDone(rows){return rows.filter(function(r){return !r.lv;});}
function glLivePaint(){
  var g=document.getElementById('pcGl');if(!g||g.hidden)return;
  var p=ALL[g.getAttribute('data-id')];if(!p||!LIVE.pts[p.id])return;
  glPut(g,glPane(p,!!g._all),true);
}
function glAvg(rows,n){var r=rows.slice(0,n);if(!r.length)return null;return r.reduce(function(s,x){return s+x[3];},0)/r.length;}
function glFmt(ms,o){try{return new Intl.DateTimeFormat('en-US',Object.assign({timeZone:'America/New_York'},o)).format(new Date(ms));}catch(e){return '';}}
function glToi(s){if(!s)return '-';var m=Math.floor(s/60),x=s%60;return m+':'+(x<10?'0':'')+x;}
function glOpp(r){return (r[2]?'':'@')+esc(r[1]);}
function glPts(x){return (Math.round(x*10)/10).toFixed(1);}
/* ---------- Game log chart: swipe back through every game he played (2026-12-17, Jack: "scroll this tab to the left to see
   more games played"; "build it the most intuitive and advanced you can. Maybe some haptics") ----------
   One continuous strip of every game in a native scroller that moves freely and settles on whole bars (user,
   2026-12-18: "what if i could scroll to what i want and just show the average for those shown"; it used to page 10
   at a time). It opens on the latest 10; the row on top always shows the average and dates of the 10 games in view.
   The strip is built from blocks of 10 (glc-pg) only so a season's worth of SVG stays light; they sit edge to edge.
   The bars in view are scaled to those 10 games, as before the chart scrolled, and ease to the next window's scale (glcFit).
   Tapping a bar shows that game on top instead, and touch-and-hold then sliding scrubs across the bars like Stocks.
   "Latest" (shown once you've scrolled back) slides home. GLC.pg = games scrolled back from the latest.
   Haptics: a tick at each bar that scrolls in and each bar while scrubbing, in the iPhone app (RYFT.tick) and on Android. The iPhone
   web app only allows a haptic from a real tap, so there it ticks on tapping a bar or Latest, never on a swipe. */
var GLC={id:null,pg:0,sel:-1,cr:null,p:null,n:0};
/* The bars look the way they did before the chart scrolled (user, 2026-12-18: "ideally nothing at all. And just
   returning the way the bars looked before adding the scroll feature today"; no break marks: "I don't really understand
   what the slash is"): plain bars, sized so the tallest of the 10 games in view (or 1.4x the projection) reaches the
   top. As you scroll, the bars ease to the new window's scale, like Apple Health's axis. Everything is drawn once at
   a base scale (the season's tallest game) times the window's stretch k; glcFit eases k and moves every bar, number,
   line gap and the projection line with it. */
var GLB=0;
function glcWinTop(cr,off,proj){var v=cr.slice(off,off+10).map(function(x){return x[3];});return Math.max.apply(null,v.concat([(proj||0)*1.4,1]));}
/* the window's scale and baseline: its tallest game (or 1.4x the projection) reaches the top and, when it has a negative
   game (a goalie's bad night), its worst one reaches the floor, so a bar never runs into the dates below (2026-12-18 sweep:
   a -6 night under a stretched scale ran off the bottom of the chart with its number cut off) */
function glcWin(cr,off,proj,G){var hi=glcWinTop(cr,off,proj),lo=Math.min.apply(null,cr.slice(off,off+10).map(function(x){return x[3];}).concat([0])),sp=hi-lo||1;
  return {s:G.ch/sp,y:G.top+G.ch*hi/sp};}
function glcFit(sc,off){
  var G=sc&&sc._g;if(!G)return;var w1=glcWin(GLC.cr,off,G.proj,G),w0=sc._w||w1;
  if(sc._w&&Math.abs(w1.s-w0.s)<1e-6&&Math.abs(w1.y-w0.y)<1e-6)return;sc._w=w1;
  var els=sc._els||(sc._els=[].slice.call(sc.querySelectorAll('[data-v]')));
  cancelAnimationFrame(sc._raf);
  if(RM){glcPaintK(els,w1);return;}
  var t0=0,D=380;
  (function step(t){if(!t0)t0=t;var u=Math.min(1,(t-t0)/D),e=1-Math.pow(1-u,3);
    glcPaintK(els,{s:w0.s+(w1.s-w0.s)*e,y:w0.y+(w1.y-w0.y)*e});if(u<1)sc._raf=requestAnimationFrame(step);})(0);
}
/* lay out every bar, number, line gap, the baseline and the projection line at window w (geometry, never a CSS scale, so
   the rounded tops keep their shape) */
function glcPaintK(els,w){
  for(var i=0;i<els.length;i++){var e=els[i],v=+e.getAttribute('data-v'),k=e.getAttribute('data-w'),bh=Math.max(2,Math.abs(v)*w.s),Y=v>=0?w.y-bh:w.y;
    if(k==='b'){e.setAttribute('y',Y);e.setAttribute('height',bh);}
    else if(k==='t')e.setAttribute('y',v>=0?Y-5:Y+bh+11);
    else if(k==='m')e.setAttribute('y',(v>=0?Y-5:Y+bh+11)-10);
    else{var py=w.y-v*w.s;e.setAttribute('y1',py);e.setAttribute('y2',py);}}
}
function glcPages(cr,proj,isG){
  var N=10,pages=Math.max(1,Math.ceil(cr.length/N)),vals=cr.map(function(x){return x[3];}),neg=Math.min.apply(null,vals)<0;
  var W=330,H=neg?140:128,top=18,bot=neg?36:22,ch=H-top-bot,sl=W/N,bw=Math.min(26,sl-6);
  var G={top:top,ch:ch,proj:proj},w=glcWin(cr,GLC.pg,proj,G),y0=w.y,sc=w.s,h='';
  for(var p=pages-1;p>=0;p--){                                   /* oldest block first: the scroller opens at its right end */
    var m=Math.min(N,cr.length-p*N),Wk=m*sl;                     /* the oldest block holds only its m games: no empty slots */
    var s='<svg class="glc" viewBox="0 0 '+Wk+' '+H+'" aria-hidden="true">';
    s+='<line x1="0" x2="'+Wk+'" y1="'+y0+'" y2="'+y0+'" class="glc-base" data-v="0" data-w="z"/>';
    var hits='',lab='';                                          /* lab: gaps in the projection line behind each number */
    for(var i=0;i<m;i++){
      var gi=p*N+(m-1-i),x=cr[gi];if(!x)continue;              /* slot i, left to right = older to newer */
      var v=x[3],bh=Math.max(2,Math.abs(v)*sc),X=i*sl+(sl-bw)/2,Y=v>=0?y0-bh:y0;
      var c=x.lv?'live':(v<0?'neg':(proj!=null&&v>=proj?'hi':'lo'));
      s+='<g data-gb="'+gi+'"><rect data-v="'+v+'" data-w="b" x="'+X+'" y="'+Y+'" width="'+bw+'" height="'+bh+'" rx="'+Math.min(6,bw/3)+'" class="glc-'+c+'"'+(p?'':' style="animation-delay:'+(i*35)+'ms"')+'/>';
      var ty=v>=0?Y-5:Y+bh+11,tw=glPts(v).length*5.6+6;
      s+='<text x="'+(X+bw/2)+'" y="'+ty+'" class="glc-v'+(x.lv?' glc-lv':'')+'" data-v="'+v+'" data-w="t">'+glPts(v)+'</text>';
      lab+='<rect x="'+(X+bw/2-tw/2)+'" y="'+(ty-10)+'" width="'+tw+'" height="13" rx="3" fill="#000" data-v="'+v+'" data-w="m"/>';
      s+='<text x="'+(X+bw/2)+'" y="'+(H-6)+'" class="glc-d'+(x.lv?' glc-lv':'')+'">'+(x.lv?'Live':esc(glFmt(x[0],{month:'numeric',day:'numeric'})))+'</text></g>';
      hits+='<button type="button" class="glc-hit" data-gi="'+gi+'" style="left:'+(i*100/m)+'%;width:'+(100/m)+'%" aria-label="'+esc(glFmt(x[0],{month:'short',day:'numeric'}))+', '+glPts(v)+' points"></button>';
    }
    if(proj!=null&&proj>0){var py=y0-proj*sc,pm='glp'+(++GLB);
      s+='<mask id="'+pm+'" maskUnits="userSpaceOnUse"><rect y="-400" width="'+Wk+'" height="'+(H+800)+'" fill="#fff"/>'+lab+'</mask>'
        +'<line x1="0" x2="'+Wk+'" y1="'+py+'" y2="'+py+'" class="glc-proj" mask="url(#'+pm+')" data-v="'+proj+'" data-w="p"/>';}
    h+='<div class="glc-pg'+(p?'':' glc-old0')+'" data-pg="'+p+'" style="flex-basis:'+(m*10)+'%">'+s+'</svg>'+hits+'</div>';
  }
  GLC.g0={G:G,w:w};
  return '<div class="glc-sc'+(pages>1?' glc-many':'')+'" data-pages="'+pages+'">'+h+'</div>';
}
/* what the row on top says: a page's average and dates, or the game under your finger */
function glcTopHtml(cr,pg,sel,isG){
  if(sel>=0&&cr[sel]){
    var r=cr[sel],ln;
    if(isG)ln=(r[4]?'W':(r[8]?'SO':'L'))+' · '+r[6]+' SV'+(r[7]?' · '+f(r[6]/r[7],3).replace(/^0/,''):'');
    else{ln=[];if(r[4])ln.push(r[4]+' G');if(r[5])ln.push(r[5]+' A');ln.push(r[6]+' SOG');if(r[7])ln.push(r[7]+' HIT');if(r[8])ln.push(r[8]+' BLK');ln=ln.join(' · ');}
    return '<b class="glc-big">'+glPts(r[3])+'</b><span class="glc-cap"><b>'+(r.lv?'Live':esc(glFmt(r[0],{weekday:'short',month:'short',day:'numeric'})))+' '+glOpp(r)+'</b><br>'+esc(ln)+'</span>';
  }
  var a=cr.slice(pg,pg+10).filter(function(x){return !x.lv;});      /* pg = games scrolled back from the latest */
  if(!a.length)a=cr.slice(pg,pg+10);
  var av=a.reduce(function(t,x){return t+x[3];},0)/(a.length||1),o=a[a.length-1],n=a[0];
  var rng=o&&n?(o===n?glFmt(o[0],{month:'short',day:'numeric'}):glFmt(o[0],{month:'short',day:'numeric'})+' – '+glFmt(n[0],{month:'short',day:'numeric'})):'';
  return '<b class="glc-big">'+glPts(av)+'</b><span class="glc-cap"><b>Average</b><br>'+esc(rng)+'</span>';
}
function glcHtml(cr,p,isG){
  var mxo=Math.max(0,cr.length-10);if(GLC.pg>mxo)GLC.pg=mxo;
  GLC.cr=cr;GLC.p=p;GLC.g=isG;GLC.n=mxo;if(GLC.sel>=cr.length)GLC.sel=-1;
  return '<div class="glc-top"><div class="glc-say" aria-live="polite">'+glcTopHtml(cr,GLC.pg,GLC.sel,isG)+'</div>'
    +'<button type="button" class="glc-now"'+(GLC.pg?'':' hidden')+' aria-label="Back to the latest games">Latest'+SF.chev+'</button></div>'
    +glcPages(cr,p.out,isG);
}
/* after the pane is drawn: put the scroller where you were (the latest unless you'd scrolled back) */
function glcMount(root){
  var sc=root&&root.querySelector('.glc-sc');if(!sc)return;
  if(!sc._g&&GLC.g0){sc._g=GLC.g0.G;sc._w=GLC.g0.w;}
  var w=sc.clientWidth;if(!w)return;
  if(sc._pg!=null){glcEdges(sc);glcSelPaint(sc);return;}   /* a live repaint kept this scroller: never yank it mid-swipe */
  sc.scrollLeft=sc.scrollWidth-w-GLC.pg*w/10;sc._pg=GLC.pg;
  glcEdges(sc);glcSelPaint(sc);
}
/* how many games back the window starts: the scroller moves freely (snapping to whole bars), not a page at a time */
function glcOff(sc){var w=sc.clientWidth||1;return Math.max(0,Math.min(GLC.n,Math.round((sc.scrollWidth-w-sc.scrollLeft)/(w/10))));}
function glcEdges(sc){sc.classList.toggle('glc-l',sc._pg<GLC.n);sc.classList.toggle('glc-r',sc._pg>0);}
function glcSay(){var t=document.querySelector('#pcGl .glc-say');if(t&&GLC.cr)t.innerHTML=glcTopHtml(GLC.cr,GLC.pg,GLC.sel,GLC.g);}
function glcSelPaint(sc){
  sc=sc||document.querySelector('#pcGl .glc-sc');if(!sc)return;
  sc.classList.toggle('glc-sel',GLC.sel>=0);
  [].forEach.call(sc.querySelectorAll('[data-gb]'),function(g){g.classList.toggle('on',+g.getAttribute('data-gb')===GLC.sel);});
}
function glcPick(i){
  if(i===GLC.sel)return;GLC.sel=i;glcSelPaint();glcSay();
}
/* a tick you can feel: the iPhone app has real haptics (ryft.js), Android has vibrate; the iPhone web app can't from a swipe */
function glcTick(){hap('sel');}
document.addEventListener('scroll',function(e){
  var sc=e.target;if(!sc||!sc.classList||!sc.classList.contains('glc-sc'))return;
  var pg=glcOff(sc);
  if(pg===sc._pg)return;
  sc._pg=pg;GLC.pg=pg;glcFit(sc,pg);if(GLC.sel>=0){GLC.sel=-1;glcSelPaint(sc);}
  glcSay();glcEdges(sc);glcTick();
  var b=document.querySelector('#pcGl .glc-now');if(b)b.hidden=!pg;
},{passive:true,capture:true});
/* tap a bar: that game on top (tap it again, or anywhere else on the chart, for the average). "Latest" slides home. */
document.addEventListener('click',function(e){
  var t=e.target;if(!t||!t.closest||!t.closest('#pcGl'))return;
  if(t.closest('.glc-now')){var sc=document.querySelector('#pcGl .glc-sc');if(sc){GLC.sel=-1;glcSelPaint(sc);
    var L=sc.scrollWidth-sc.clientWidth;try{sc.scrollTo({left:L,behavior:RM?'auto':'smooth'});}catch(x){sc.scrollLeft=L;}}return;}
  var h=t.closest('.glc-hit');
  if(h){var i=+h.getAttribute('data-gi');glcPick(i===GLC.sel?-1:i);return;}
  if(t.closest('.glc-sc')&&GLC.sel>=0)glcPick(-1);
});
/* touch-and-hold, then slide: scrub across the bars in view like Stocks (scrolling the strip is untouched:
   moving before the hold lands is an ordinary swipe) */
(function(){
  var S=null;
  function at(x){var r0=S.sc.getBoundingClientRect(),best=-1,d=1e9;x=Math.max(r0.left,Math.min(r0.right-1,x));
    [].forEach.call(S.sc.querySelectorAll('.glc-hit'),function(h){var r=h.getBoundingClientRect(),dd=Math.abs((r.left+r.right)/2-x);
      if(dd<d){d=dd;best=+h.getAttribute('data-gi');}});
    return best;}
  document.addEventListener('touchstart',function(e){
    S=null;var t=e.target,h=t&&t.closest&&t.closest('#pcGl .glc-hit');if(!h||e.touches.length!==1)return;
    var p=e.touches[0];S={x:p.clientX,y:p.clientY,on:false,sc:h.closest('.glc-sc')};
    S.tm=setTimeout(function(){if(!S)return;S.on=true;S.sc.classList.add('glc-scrub');var i=at(S.x);hap('tap');if(i>=0&&i!==GLC.sel)glcPick(i);},280);
  },{passive:true});
  document.addEventListener('touchmove',function(e){
    if(!S)return;var p=e.touches[0];
    if(!S.on){if(Math.abs(p.clientX-S.x)>8||Math.abs(p.clientY-S.y)>8){clearTimeout(S.tm);S=null;}return;}
    if(e.cancelable)e.preventDefault();e.stopPropagation();
    var i=at(p.clientX);if(i>=0&&i!==GLC.sel){glcPick(i);glcTick();}
  },{passive:false,capture:true});
  function end(e){if(!S)return;clearTimeout(S.tm);if(S.on){S.sc.classList.remove('glc-scrub');if(e&&e.cancelable)e.preventDefault();S.sc._eat=Date.now();}S=null;}
  document.addEventListener('touchend',end,{passive:false});document.addEventListener('touchcancel',end);
  /* the click that ends a scrub must not toggle the bar back off */
  document.addEventListener('click',function(e){var t=e.target,sc=t&&t.closest&&t.closest('#pcGl .glc-sc');
    if(sc&&sc._eat&&Date.now()-sc._eat<400){sc._eat=0;e.stopPropagation();e.preventDefault();}},true);
})();
function glTable(p,rows,all){
  var isG=p.grp==='G',show=all?rows:rows.slice(0,5);
  var hd=isG?['Date','Opp','Pts','Res','GA','SV','SV%']:['Date','Opp','Pts','G','A','SOG','HIT','BLK','TOI'];
  var nx=GLG.d&&GLG.d.nx&&GLG.d.nx[p.tm],h='';
  if(nx&&nx[0]>Date.now())h+='<div class="gl-nx">'+SF.clock+'<span>Next: <b>'+(nx[2]?'vs ':'@ ')+esc(nx[1])+'</b> &middot; '+esc(glFmt(nx[0],{weekday:'short',month:'numeric',day:'numeric'}))+', '+esc(glFmt(nx[0],{hour:'numeric',minute:'2-digit'}))+' ET</span></div>';
  var cw=isG?[15,16,16,13,12,12,16]:[13,14,15,8,8,10,9,9,14];
  h+='<div class="glt-w"><table class="glt"><colgroup>'+cw.map(function(w){return '<col style="width:'+w+'%">';}).join('')+'</colgroup><thead><tr>'+hd.map(function(x){return '<th>'+x+'</th>';}).join('')+'</tr></thead><tbody>';
  show.forEach(function(r){
    var c=r[3]<0?'neg':(p.out!=null&&r[3]>=p.out?'hi':'');
    if(r.lv)c='live';
    h+='<tr><td>'+(r.lv?'<span class="gl-lv">Live</span>':esc(glFmt(r[0],{month:'numeric',day:'numeric'})))+'</td><td>'+glOpp(r)+'</td><td><span class="glp '+c+'">'+glPts(r[3])+'</span></td>';
    if(isG)h+='<td>'+(r[4]?'<b class="good">W</b>':'<span class="muted">-</span>')+(r[8]?' <span class="muted">SO</span>':'')+'</td><td>'+r[5]+'</td><td>'+r[6]+'</td><td>'+(r[7]?f(r[6]/r[7],3).replace(/^0/,''):'-')+'</td>';
    else h+='<td>'+r[4]+'</td><td>'+r[5]+'</td><td>'+r[6]+'</td><td>'+r[7]+'</td><td>'+r[8]+'</td><td>'+glToi(r[9])+'</td>';
    h+='</tr>';
  });
  h+='</tbody></table></div>';
  if(rows.length>5)h+='<button type="button" class="gbtn2 glt-more" data-glall="'+p.id+'">'+(all?'Show fewer':'Show all '+rows.length+' games')+'</button>';
  return h;
}
function glPane(p,all){
  var isG=p.grp==='G',unit=isG?'pts/start':'pts/game';
  if(!GLG.d){
    if(GLG.p&&!GLG.done)return skRows(4,false);
    return '<div class="gl-none">The game log isn’t here yet. It shows up with the next update, usually within 20 minutes.</div>';
  }
  var all_=glWithLive(p),rows=glDone(all_),gx=GLG.x[String(p.id)];
  if(!all_.length){
    if(gx==='w')return skRows(4,false);
    if(gx==='f')return '<div class="gl-none">Couldn’t load his recent games from ESPN. Try again in a minute.</div>';
    if(gx!=='y')return skRows(4,false);
    return '<div class="gl-none">No games played in the last few weeks.</div>';
  }
  if(!rows.length)return '<div class="pc-h">Game log</div>'+glTable(p,all_,all);     /* only tonight's game so far */
  var a5=glAvg(rows,5),a10=glAvg(rows,10),best=rows.reduce(function(b,r){return r[3]>b[3]?r:b;},rows[0]);
  var d=p.out!=null&&a5!=null?a5-p.out:null;
  var h='<div class="pc-tiles">'+tile2(f(a5,1),'Last '+Math.min(5,rows.length)+' games ('+unit+')')+tile2(f(a10,1),'Last '+Math.min(10,rows.length)+' games')
    +tile2('<span class="'+(d==null?'':(d>=0.2?'good':(d<=-0.2?'bad':'')))+'">'+(d==null?'-':sgn(d,1))+'</span>','Last 5 vs projection')+'</div>';
  var hot=rows.slice(0,5).filter(function(r){return p.out!=null&&r[3]>=p.out;}).length;
  var n5=Math.min(5,rows.length),say=d==null?'':(d>=0.4&&hot*2>n5?'Hot: beating his projection lately.':(d<=-0.4&&hot*2<n5?'Cold: below his projection lately.':(d>=0.4?'Streaky: a big game or two is lifting his average.':(d<=-0.4?'Up and down, and below his projection overall.':'Steady: close to his projection lately.'))));
  h+='<div class="gl-say">'+say
    +' '+hot+' of his last '+n5+' '+(isG?'appearances':'games')+' were at or above it. Best: '+glPts(best[3])+' '+glOpp(best)+' on '+esc(glFmt(best[0],{month:'short',day:'numeric'}))+'.</div>';
  /* tonight's game is the rightmost bar while it's on, marked Live and kept out of the averages (user, 2026-12-11) */
  var lv=all_[0]&&all_[0].lv?all_[0]:null,cr=lv?[lv].concat(rows):rows;
  if(GLC.id!==String(p.id)){GLC.id=String(p.id);GLC.pg=0;GLC.sel=-1;}
  h+='<div class="pc-h">Fantasy points by '+(isG?'appearance':'game')+'</div><div class="glc-w">'+glcHtml(cr,p,isG)+'<div class="glc-lg"><span><i class="sw-hi"></i>At or above projection</span><span><i class="sw-pj"></i>Projected '+f(p.out,1)+'</span>'+(lv?'<span><i class="sw-lv"></i>Live</span>':'')+'</div></div>';
  h+='<div class="pc-h">Game log</div>'+glTable(p,all_,all);
  return h;
}
function pcTabSet(t){
  UI.pct=t;
  /* only the player card on top: a card pushed over a matchup or game page sits in the same sheet, and the page
     underneath has its own segmented control (Tonight / Week), which "#modal .pcseg" found first (2026-12-16) */
  var r=shScr(),b0=r&&r.querySelector('.pcseg [data-pct]'),s=b0&&b0.parentNode;if(!s)return;
  var bs=s.querySelectorAll('button');
  if(bs.length>2)s.style.setProperty('--i',['ov','gl','ds'].indexOf(t));else s.classList.toggle('two',t==='gl');
  [].forEach.call(bs,function(b){var on=b.getAttribute('data-pct')===t;b.classList.toggle('on',on);b.setAttribute('aria-selected',on?'true':'false');});
  var ov=$('#pcOv'),gl=$('#pcGl'),ds=$('#pcDs');if(ov)ov.hidden=t!=='ov';if(gl)gl.hidden=t!=='gl';if(ds)ds.hidden=t!=='ds';
  if(t==='ds'&&ds){dsLoad(ds);return;}
  if(t==='gl'&&gl){
    var id=gl.getAttribute('data-id'),p=ALL[id];if(!p)return;
    if(GLG.x[id]==='f')delete GLG.x[id];            /* a failed try gets another go when the tab is opened again */
    var pr=glLoad();
    var redraw=function(){var g=$('#pcGl');if(g&&g.getAttribute('data-id')===id&&!g.hidden)glPut(g,glPane(p,!!g._all));};
    if(GLG.done&&!glHave(id))glNeed([id],redraw);
    glPut(gl,glPane(p,false));
    pr.then(function(){GLG.done=true;if(!glHave(id))glNeed([id],redraw);redraw();glFull(id,redraw);});
  }
}

/* ---------- Deep stats (help levels, 2026-12-18; user: Scout is for "the diehards that dont want ryft to do everything for
   them that includes more charts and detailed info"). Scout gets a third player card tab; Coach and Autopilot get the
   same pane one tap down, under "More stats" at the end of Overview. Facts only: ice time over his last 15 games, his
   share of his team's power play, shots, shooting vs what his chances suggest, splits and the next 7 nights. Opponent
   defense = goals against a game (D.dga from the NHL standings, rank 1 = fewest). Never a pick, never Ryft's read. ---------- */
function dsRank(ab){var m=D.dga&&D.dga[ab];return m?m[0]:null;}
function dsTone(ab,tag){var k=dsRank(ab);if(k!=null)return k<=10?'hd':(k>=23?'ez':'');return tag==='weak'?'ez':(tag==='strong'?'hd':'');}
function dsMmss(m){return glToi(Math.round(Math.abs(m)*60));}
function dsAvg(a,fn){return a.length?a.reduce(function(s,r){return s+fn(r);},0)/a.length:null;}
/* ---------- Ryft card (user, 2026-12-19: the old "Last 15 games" line "is just the same info as game log"; after eight
   rounds he picked a collectible card: "make this all as custom as possible I don't want any of this to feel cookie cutter").
   Six ratings 0-99, each his percentile against every player of his group (forwards, defensemen or goalies with 10+ games)
   that Ryft has loaded. They're drawn as a faceted ice shard: the solid shard is his last 10 games, the dashed frost line
   is his season, so a shard that grows past the frost line is heating up. The overall leans on fantasy points (that's what
   wins weeks); the archetype is named from the shape. Facts only, no pick: fine on Scout. ---------- */
var RQ={c:{},sel:null};
function rqNum(v){return v!=null&&!isNaN(v)&&isFinite(v);}
function rqPg(q,k){return q.gp&&rqNum(q[k])?q[k]/q.gp:null;}
/* season rate per rating, for any player of the pool; recent rate from his game log rows (null = no game-by-game version) */
var RQ_SK=[
  {k:'Scoring',s:function(q){return q.ppg;},r:function(a){return dsAvg(a,function(r){return r[3];});},
   t:function(v){return f(v,1)+' fantasy pts a game';}},
  {k:'Shooting',s:function(q){return rqPg(q,'sog');},r:function(a){return dsAvg(a,function(r){return r[6];});},
   t:function(v){return f(v,1)+' shots a game';}},
  {k:'Playmaking',s:function(q){return rqPg(q,'a');},r:function(a){return dsAvg(a,function(r){return r[5];});},
   t:function(v){return f(v,2)+' assists a game';}},
  {k:'Physical',s:function(q){var h=rqPg(q,'hit'),b=rqPg(q,'blk');return h!=null||b!=null?(h||0)+(b||0):null;},r:function(a){return dsAvg(a,function(r){return (r[7]||0)+(r[8]||0);});},
   t:function(v){return f(v,1)+' hits + blocks a game';}},
  {k:'Power play',s:function(q){return rqPg(q,'ppp');},r:function(a){return dsAvg(a,function(r){return r[10]||0;});},
   t:function(v){return f(v,2)+' power play pts a game';}},
  {k:'Ice time',s:function(q){return q.toi;},r:function(a){var x=a.filter(function(r){return r[9]>0;});return x.length?dsAvg(x,function(r){return r[9]/60;}):null;},
   t:function(v){return dsMmss(v)+' a game';}}];
var RQ_G=[
  {k:'Scoring',s:function(q){return q.ppg;},r:function(a){return dsAvg(a,function(r){return r[3];});},t:function(v){return f(v,1)+' fantasy pts a start';}},
  {k:'Save %',s:function(q){return q.svp;},r:function(a){var s=0,t=0;a.forEach(function(r){s+=r[6]||0;t+=r[7]||0;});return t?s/t:null;},t:function(v){return svTxt(v)+' save %';}},
  {k:'Wins',s:function(q){return rqPg(q,'w');},r:function(a){return dsAvg(a,function(r){return r[4]?1:0;});},t:function(v){return Math.round(v*100)+'% of starts won';}},
  {k:'Steals',s:function(q){return q.gsax;},r:null,t:function(v){return sgn(v,1)+' goals saved vs expected';}},
  {k:'Quality',s:function(q){return q.qs;},r:null,t:function(v){return Math.round(v*100)+'% quality starts';}},
  {k:'Workload',s:function(q){return q.sp!=null?q.sp:null;},r:null,t:function(v){return Math.round(v*100)+'% start chance';}}];
/* the pool's sorted season values per rating, cached per group until the pool changes size */
function rqPool(grp){
  var keys=Object.keys(ALL),c=RQ.c[grp];if(c&&c.n===keys.length)return c;
  var L=grp==='G'?RQ_G:RQ_SK,pool=[];
  keys.forEach(function(k){var q=ALL[k];if(q&&q.grp===grp&&(q.gp||0)>=10)pool.push(q);});
  c={n:keys.length,pool:pool,v:L.map(function(m){return pool.map(m.s).filter(rqNum).sort(function(a,b){return a-b;});})};
  RQ.c[grp]=c;return c;
}
function rqPct(v,xs){
  if(!rqNum(v)||xs.length<20)return null;
  var lo=0,hi=xs.length;while(lo<hi){var m=(lo+hi)>>1;if(xs[m]<v)lo=m+1;else hi=m;}var below=lo,eq=0;
  while(lo+eq<xs.length&&xs[lo+eq]===v)eq++;
  return Math.max(1,Math.min(99,Math.round((below+eq/2)/xs.length*100)));
}
/* overall: fantasy points carry most of it, role and the rest round it out */
function rqOvr(R,grp){
  var w=grp==='G'?[.55,.15,.1,.1,.05,.05]:[.6,.1,.1,0,.1,.1],s=0,t=0;
  R.forEach(function(v,i){if(v!=null&&w[i]){s+=v*w[i];t+=w[i];}});
  return t?Math.max(1,Math.min(99,Math.round(s/t))):null;
}
function rqArch(R,p){
  var g=function(i){return R[i]==null?0:R[i];},S=g(0);
  if(p.grp==='G'){var sv=g(1),st=g(3),wn=g(2),wk=g(5);
    if(R[5]!=null&&wk<35)return 'Backup';if(sv>=80&&st>=70)return 'Brick wall';if(wn>=80)return 'Win machine';if(wk>=80)return 'Workhorse';return 'Steady hand';}
  var Sh=g(1),Pm=g(2),Ph=g(3),PP=g(4),IT=g(5);
  if(p.grp==='D'){
    if(PP>=75&&(Pm>=65||S>=70))return 'Power play QB';
    if(S>=75&&Sh>=70)return 'Offensive D';
    if(Ph>=75&&S<55)return 'Shutdown';
    if(IT>=85)return 'Workhorse';
    if(S<35)return 'Depth';
    return 'Two-way';
  }
  if(Ph>=75&&S<40)return 'Banger';
  if(Sh>=75&&Pm>=75)return 'Dual threat';
  if(Sh>=65&&Sh>=Pm+8)return 'Sniper';
  if(Pm>=65&&Pm>=Sh+8)return 'Playmaker';
  if(PP>=80&&IT<55)return 'Power play specialist';
  if(Ph>=80)return S>=50?'Power forward':'Banger';
  if(IT>=80)return 'Workhorse';
  if(S<35)return 'Depth';
  return 'All-around';
}
function rqData(p,rows){
  var grp=p.grp,L=grp==='G'?RQ_G:RQ_SK,P=rqPool(grp);
  if(P.pool.length<30||(p.gp||0)<5)return null;
  var r10=rows.slice(0,10),hasR=r10.length>=5;
  var sea=L.map(function(m,i){return rqPct(m.s(p),P.v[i]);});
  if(sea.filter(function(v){return v!=null;}).length<4)return null;
  /* recent: the game-log version where there is one; ratings with no per-game data stay at the season value */
  var rv=L.map(function(m){return hasR&&m.r?m.r(r10):null;});
  var now=L.map(function(m,i){var v=rv[i];return v!=null?rqPct(v,P.v[i]):sea[i];});
  var idx=[];L.forEach(function(m,i){if(sea[i]!=null)idx.push(i);});
  var dl=idx.map(function(i){return rv[i]!=null&&now[i]!=null?now[i]-sea[i]:0;});
  var dS=dl[idx.indexOf(0)]||0,dm=dl.reduce(function(s,x){return s+x;},0)/Math.max(1,dl.filter(function(x,j){return rv[idx[j]]!=null;}).length);
  var form=!hasR?null:(dS>=8||dm>=5?'up':(dS<=-8||dm<=-5?'dn':'eq'));
  var big=-1,bv=0;idx.forEach(function(i,j){if(Math.abs(dl[j])>Math.abs(bv)){bv=dl[j];big=i;}});
  return {L:L,idx:idx,sea:sea,now:now,rv:rv,hasR:hasR,ovr:rqOvr(sea,grp),arch:rqArch(sea,p),form:form,big:Math.abs(bv)>=4?big:-1,n:P.pool.length};
}
function rqGrp(p){return {F:'forwards',D:'defensemen',G:'goalies'}[p.grp]||'players';}
/* the line under the card: the biggest move, or the tapped rating */
/* the default line answers the question that changes a decision: is the move real? A rise or slide in fantasy points
   that comes with more (or less) ice time, power play and shots is a role change; one that doesn't is a streak. */
function rqReal(p,Dd){
  if(!Dd.hasR||!Dd.form||p.grp==='G')return null;
  var d=function(i){return Dd.rv[i]!=null&&Dd.now[i]!=null&&Dd.sea[i]!=null?Dd.now[i]-Dd.sea[i]:0;};
  var sc=d(0),use=[[5,'ice time'],[4,'power play'],[1,'shots']],up=[],dn=[];
  use.forEach(function(u){var x=d(u[0]);if(x>=5)up.push(u[1]);else if(x<=-5)dn.push(u[1]);});
  var j=function(a){return a.length>1?a.slice(0,-1).join(', ')+' and '+a[a.length-1]:a[0];};
  if(Dd.form==='up'||sc>=8){
    if(up.length>=2)return ['Rising, and it&rsquo;s real','More '+j(up)+' than his season. The bigger role is behind the points.'];
    if(up.length===1)return ['Rising, partly real','More '+up[0]+', but the rest of his usage hasn&rsquo;t moved. Some of this is a hot streak.'];
    return ['Rising on a hot streak','Same ice time, power play and shots as his season. The points are running ahead of his role.'];
  }
  if(Dd.form==='dn'||sc<=-8){
    if(dn.length>=2)return ['Falling, and it&rsquo;s real','Less '+j(dn)+' than his season. His role has shrunk, not just his luck.'];
    if(dn.length===1)return ['Falling, partly real','Less '+dn[0]+', but the rest of his usage is steady. Part of this is a cold streak.'];
    return ['Falling on a cold streak','Same ice time, power play and shots as his season. The role is intact, so the points usually come back.'];
  }
  if(up.length>=2)return ['Steady points, bigger role','More '+j(up)+' lately. The points haven&rsquo;t caught up yet.'];
  if(dn.length>=2)return ['Steady points, smaller role','Less '+j(dn)+' lately. Worth watching before the points follow.'];
  return ['Playing like his season','His last 10 games match his season. Tap any rating to see it.'];
}
function rqLine(p,D_,i){
  if(i==null||i<0){var rr=rqReal(p,D_);if(rr)return '<b>'+rr[0]+'</b><span>'+rr[1]+'</span>';if(D_.big>=0)i=D_.big;}
  var m=i>=0?D_.L[i]:null,sv=m&&m.s(p),rv=m&&D_.rv[i],d=m?D_.now[i]-D_.sea[i]:0;
  if(i==null||i<0)return D_.hasR?'<b>Nothing moved much lately</b><span>His last 10 games look like his season. Tap any rating to see it.</span>':'<b>Not enough games lately</b><span>The frost line shows once he has 5 recent games. Tap any rating to see it.</span>';
  var head=m.k+' '+D_.now[i]+(rv!=null&&d?' <i class="'+(d>0?'up':'dn')+'">'+(d>0?'\u25B2':'\u25BC')+Math.abs(d)+'</i>':'');
  var why=(rv!=null?m.t(rv)+' lately, '+m.t(sv).split(' ')[0]+' on the season':m.t(sv)+' this season')+'. Better than '+D_.now[i]+'% of '+rqGrp(p)+'.';
  return '<b>'+head+'</b><span>'+why+'</span>';
}
var RQ_ARR='<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 15 L15 5 M7 5 H15 V13"/></svg>';
function rqCard(p,rows){
  var Dd=rqData(p,rows);if(!Dd)return '';
  var tc=pcTeamCol(p.tm),fm=Dd.form,fl={up:'Rising',eq:'Steady',dn:'Falling'}[fm];
  var sub=Dd.idx.slice().sort(function(a,b){return (Dd.now[b]||0)-(Dd.now[a]||0);}).slice(0,1).map(function(i){var v=Dd.now[i],w=Dd.L[i].k.toLowerCase();return 'Top '+Math.max(1,100-v)+'% '+w;}).join('')+' among '+rqGrp(p);
  RQ.d=Dd;RQ.p=p;RQ.sel=null;
  return '<div class="pc-h">Ryft card</div>'
    +'<div class="rq"'+(tc?' style="--tc:'+tc[0]+'"':'')+'>'
    +'<div class="rq-top"><div class="rq-ovr"><b class="rq-on" data-t="'+Dd.ovr+'">'+Dd.ovr+'</b><span>OVR</span></div>'
    +'<div class="rq-ar"><span class="rq-k">'+esc(p.pos)+' &middot; Archetype</span><b>'+Dd.arch+'</b><span class="rq-s">'+sub+'</span></div>'
    +(fm?'<div class="rq-fm '+fm+'">'+RQ_ARR+fl+'</div>':'')+'</div>'
    +'<div class="rq-sh" role="img" aria-label="'+esc(Dd.idx.map(function(i){return Dd.L[i].k+' '+Dd.now[i];}).join(', '))+'"></div>'
    +'<div class="rq-ft"><span><i class="k1"></i>'+(Dd.hasR?'Last 10 games':'This season')+'</span>'+(Dd.hasR?'<span><i class="k2"></i>Frost line: his season</span>':'')+'<span class="rq-brand">RYFT</span></div>'
    +'</div><div class="rq-why" aria-live="polite">'+rqLine(p,Dd,-1)+'</div>';
}
/* draw the shard at a given blend t between the frost line (season, t=0) and the shard (last 10, t=1) */
function rqDraw(host,Dd,t,sel){
  var W=host.clientWidth,H=286,cx=W/2,cy=146,R=Math.min(84,W*.25),ix=Dd.idx,N=ix.length;
  var P=function(j,v){var a=-Math.PI/2+j*2*Math.PI/N;return [cx+R*v/100*Math.cos(a),cy+R*v/100*Math.sin(a)];};
  var val=function(j){var i=ix[j],s=Dd.sea[i],n=Dd.now[i];return Math.max(6,s+(n-s)*t);};
  var q=function(x){return x[0].toFixed(1)+','+x[1].toFixed(1);};
  var pts=ix.map(function(i,j){return P(j,val(j));}),fac='';
  ix.forEach(function(i,j){var k=(j+1)%N,a=pts[j],b=pts[k],m=[(a[0]+b[0])/2,(a[1]+b[1])/2];
    var lt=function(x,y){var g=Math.atan2((x[1]+y[1])/2-cy,(x[0]+y[0])/2-cx);return Math.round(8+(.5+.5*Math.cos(g+2.3))*84);};
    var on=sel===j||sel===k?' on':'';
    fac+='<polygon class="rq-f'+(sel===j?' on':'')+'" data-rc="'+j+'" style="fill:color-mix(in srgb,#eaf6ff '+lt(a,m)+'%,#1a3fc4)" points="'+cx+','+cy+' '+q(a)+' '+q(m)+'"/>'
       +'<polygon class="rq-f'+(sel===k?' on':'')+'" data-rc="'+k+'" style="fill:color-mix(in srgb,#eaf6ff '+Math.max(0,lt(m,b)-14)+'%,#1a3fc4)" points="'+cx+','+cy+' '+q(m)+' '+q(b)+'"/>';});
  var line=pts.map(q).join(' '),frost=ix.map(function(i,j){return q(P(j,Math.max(6,Dd.sea[i])));}).join(' '),guide=ix.map(function(i,j){return q(P(j,100));}).join(' ');
  var svg='<svg width="'+W+'" height="'+H+'" aria-hidden="true"><defs><radialGradient id="rqH"><stop offset="0" stop-color="#4aa3ff" stop-opacity=".5"/><stop offset="1" stop-color="#4aa3ff" stop-opacity="0"/></radialGradient>'
    +'<filter id="rqB" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="8"/></filter></defs>'
    +'<circle cx="'+cx+'" cy="'+cy+'" r="'+(R*1.2)+'" fill="url(#rqH)"/><polygon class="rq-g" points="'+guide+'"/>'
    +'<polygon class="rq-glow" points="'+line+'" filter="url(#rqB)"/>'+fac
    +ix.map(function(i,j){return '<line class="rq-e" x1="'+cx+'" y1="'+cy+'" x2="'+pts[j][0].toFixed(1)+'" y2="'+pts[j][1].toFixed(1)+'"/>';}).join('')
    +'<polygon class="rq-o" points="'+line+'"/>'+(Dd.hasR?'<polygon class="rq-fr" points="'+frost+'"/>':'')
    +pts.map(function(x,j){return '<circle class="rq-v'+(sel===j?' on':'')+'" cx="'+x[0].toFixed(1)+'" cy="'+x[1].toFixed(1)+'" r="'+(sel===j?5:2.6)+'"/>';}).join('')+'</svg>';
  var lab=ix.map(function(i,j){var p=P(j,124),d=Dd.now[i]-Dd.sea[i],al=Math.abs(p[0]-cx)<10?'c':(p[0]<cx?'r':'l');
    if(al!=='c'){p=P(j,140);var lw=Math.max(Dd.L[i].k.length*8.4,60)+6;      /* side labels sit clear of the corner dot, but never past the card edge */
      if(al==='r')p[0]=Math.max(p[0],lw);else p[0]=Math.min(p[0],W-lw);}
    return '<button type="button" class="rq-lb '+al+(sel===j?' on':'')+'" data-rc="'+j+'" style="left:'+p[0].toFixed(1)+'px;top:'+p[1].toFixed(1)+'px"><b><span class="rq-n">'+Dd.now[i]+'</span>'
      +(Dd.rv[i]!=null&&d?'<i class="'+(d>0?'up':'dn')+'">'+(d>0?'\u25B2':'\u25BC')+Math.abs(d)+'</i>':'')+'</b><span>'+Dd.L[i].k+'</span></button>';}).join('');
  host.innerHTML=svg+lab;
}
/* the shard grows out of the frost line when the card first shows; tap a facet or a rating to light it and read why */
function rqMount(el,anim){
  var host=el&&el.querySelector('.rq-sh');if(!host||!RQ.d)return;
  if(host._m){if(!host.querySelector('svg'))rqDraw(host,RQ.d,1,null);return;}   /* a redraw (uiMorph) emptied it: put it back, no replay */
  host._m=1;var sel=null;
  var why=function(){return el.querySelector('.rq-why');};
  var pick=function(j){var Dd=RQ.d;sel=sel===j?null:j;rqDraw(host,Dd,1,sel);var w=why();if(w)w.innerHTML=rqLine(RQ.p,Dd,sel==null?-1:Dd.idx[sel]);if(typeof hap==='function')hap('sel');};
  host.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-rc]');if(b)pick(+b.getAttribute('data-rc'));});
  var Dd=RQ.d;
  if(!anim||RM||!Dd.hasR||typeof requestAnimationFrame!=='function'){rqDraw(host,Dd,1,null);return;}
  rqDraw(host,Dd,0,null);var t0=null,dur=720;
  var step=function(ts){if(!host.isConnected)return;if(t0==null)t0=ts;var k=Math.min(1,(ts-t0)/dur),e=1-Math.pow(1-k,3);
    if(sel==null)rqDraw(host,Dd,e,null);if(k<1)requestAnimationFrame(step);};
  setTimeout(function(){requestAnimationFrame(step);},180);
  var o=el.querySelector('.rq-on');if(o&&typeof rlSet==='function'){var t=o.getAttribute('data-t');o.textContent=t.replace(/\d/g,'0');rlSet(o,t);}
}
function dsRow(k,v,note){return '<div class="pc-r"><div>'+k+(note?'<div class="pc-n">'+note+'</div>':'')+'</div><b>'+v+'</b></div>';}
function dsTiles(p,rows){
  var t='',h='';
  if(p.grp==='G'){
    if(p.svp!=null)t+=tile2(svTxt(p.svp),'Save %');
    if(p.gaa!=null)t+=tile2(f(p.gaa,2),'GAA');
    if(p.qs!=null)t+=tile2(f(p.qs*100,0)+'%','Quality starts');
    else if(p.sp!=null)t+=tile2(Math.round(p.sp*100)+'%','Start chance');
    if(t)h+='<div class="pc-h">Usage</div><div class="pc-tiles ds-t">'+t+'</div>';
    if(p.gsax!=null)h+='<div class="pc-h">Luck</div>'+dsRow('Goals saved vs expected',sgn(p.gsax,1),'Above 0: stopping more than the shots he faced suggest');
    return h;
  }
  var l10=rows.slice(0,10),n=l10.length;
  if(p.pps!=null)t+=tile2(f(p.pps*100,0)+'%','of '+esc(p.tm)+'&rsquo;s PP time');
  else if(p.pp!=null)t+=tile2(f(p.pp,1),'PP min a game');
  if(p.ppp!=null)t+=tile2(p.ppp,'PP points'+(n>=5?'<br>'+l10.reduce(function(s,r){return s+(r[10]||0);},0)+' in last '+n:''));
  var sg=n>=3?dsAvg(l10,function(r){return r[6];}):null,ss=p.gp?p.sog/p.gp:null;
  if(sg!=null||ss!=null)t+=tile2(f(sg!=null?sg:ss,1),sg!=null?'Shots/gm lately'+(ss!=null?'<br>'+f(ss,1)+' season':''):'Shots a game');
  if(t)h+='<div class="pc-h">Usage</div><div class="pc-tiles ds-t">'+t+'</div>';
  var L='';
  if(p.shp!=null){var ex=(p.ixg!=null&&p.sog)?p.ixg/p.sog:null;L+=dsRow('Shooting %',f(p.shp*100,1)+'%',ex!=null?f(ex*100,1)+'% expected from where he shoots':'');}
  if(p.gx!=null)L+=dsRow('Goals vs expected',sgn(p.gx,1),(p.ixg!=null?f(p.ixg,1)+' expected goals, '+(p.g||0)+' scored':''));
  if(p.ogx!=null)L+=dsRow('Teammates&rsquo; finishing',sgn(p.ogx,1),'Goals vs expected by others with him on the ice (his assist luck)');
  if(p.xgf!=null)L+=dsRow('On-ice expected goals',f(p.xgf*100,0)+'%','His team&rsquo;s share of the chances while he plays');
  if(L)h+='<div class="pc-h">Luck</div>'+L;
  return h;
}
/* last 5, last 10, season, home, away and against the best and worst defenses, over every game he played this season */
function dsSplits(p,rows){
  if(rows.length<3)return '';
  var isG=p.grp==='G',S=[['Last 5',rows.slice(0,5)],['Last 10',rows.slice(0,10)],['Season',rows],['Home',rows.filter(function(r){return r[2];})],['Away',rows.filter(function(r){return !r[2];})]];
  if(D.dga){var nT=Object.keys(D.dga).length;
    S.push(['Vs best 10 D',rows.filter(function(r){var k=dsRank(r[1]);return k!=null&&k<=10;})]);
    S.push(['Vs worst 10 D',rows.filter(function(r){var k=dsRank(r[1]);return k!=null&&k>nT-10;})]);}
  var sv=function(a){var s=0,t=0;a.forEach(function(r){s+=r[6];t+=r[7];});return t?svTxt(s/t):'-';};
  var h='<div class="pc-h">Splits &middot; '+rows.length+' games</div><table class="ds-sp'+(isG?' g':'')+'"><thead><tr><th></th><th>GP</th><th>Pts</th>'+(isG?'<th>SV%</th><th>Wins</th>':'<th>SOG</th><th>TOI</th>')+'</tr></thead><tbody>';
  S.forEach(function(s){var a=s[1],e=!a.length;if(e&&s[0]!=='Season')return;   /* no games vs that group: no row of dashes */
    h+='<tr'+(s[0]==='Season'?' class="ds-sea"':'')+'><td>'+s[0]+'</td><td>'+a.length+'</td><td><b>'+(e?'-':f(dsAvg(a,function(r){return r[3];}),1))+'</b></td>'
      +(isG?'<td>'+sv(a)+'</td><td>'+a.filter(function(r){return r[4];}).length+'</td>'
           :'<td>'+(e?'-':f(dsAvg(a,function(r){return r[6];}),1))+'</td><td>'+(e?'-':glToi(Math.round(dsAvg(a,function(r){return r[9];}))))+'</td>')+'</tr>';});
  return h+'</tbody></table><div class="ds-note">'+(isG?'Pts a start':'Pts and SOG a game')+'. D = defenses ranked by goals against a game.</div>';
}
/* the next 7 nights from the schedule windows (rest of this week + next week), each opponent tinted by its defense,
   with its goals against a game under it */
function dsNext7(p){
  var td=etToday(),days={};
  (D.edge||[]).forEach(function(w){
    (w.dates||[]).forEach(function(dt,i){if(dt&&(!td||dt>=td)&&!days[dt])days[dt]={d:w.days[i],o:null};});
    var r=(w.rows||[]).filter(function(x){return x.tm===p.tm;})[0];
    if(r)r.opps.forEach(function(o){var i=w.days.indexOf(o.d),dt=w.dates&&w.dates[i];if(dt&&days[dt])days[dt].o=o;});
  });
  var k=Object.keys(days).sort().slice(0,7);if(!k.length)return '';
  var n=k.filter(function(x){return days[x].o;}).length;
  var h='<div class="pc-h">Next 7 nights &middot; '+n+' game'+(n===1?'':'s')+'</div><div class="ds-n7">';
  k.forEach(function(x){var e=days[x],o=e.o,g=o&&D.dga&&D.dga[o.o];
    h+='<div><span class="ds-dy">'+esc(String(e.d||'').charAt(0))+'</span>'+(o?'<span class="eg-g ds-g '+dsTone(o.o,o.t)+'">'+(o.h?'':'<i class="eg-at">@</i>')+esc(o.o)+'</span>':'<span class="ds-off"></span>')
      +'<span class="ds-ga">'+(g?f(g[1],1):'')+(o&&o.ob?'<i class="eg-ob" title="Played the night before"></i>':'')+'</span></div>';});
  return h+'</div><div class="sx-key"><span><i class="eg-k ez"></i>Bottom 10 D</span><span><i class="eg-k hd"></i>Top 10 D</span><span><i class="eg-ob"></i>Played the night before</span><span class="ds-by">Goals against a game under each</span></div>';
}
function dsPane(p){
  var rows=[],wait=false;
  if(GLG.d)rows=glDone(glWithLive(p));
  else wait=!!(GLG.p&&!GLG.done)||!GLG.p;
  var gx=GLG.x[String(p.id)];if(!rows.length&&(gx==='w'||(GLG.d&&gx!=='y'&&gx!=='f'&&!glHave(p.id))))wait=true;
  var sk=wait&&!rows.length;
  var h='<div class="ds-chw">'+(sk?skRows(2,false):rqCard(p,rows))+'</div>'+dsTiles(p,rows)+(sk?skRows(3,false):dsSplits(p,rows))+dsNext7(p);
  return h.length>40?h:'<div class="gl-none">No deep stats for him yet.</div>';
}
/* fill a Deep stats container and redraw it when his games (and later his full season) arrive */
/* the card comes alive once: the shard grows out of the frost line, the overall and usage numbers roll up (rlSet) */
function dsMount(el,anim){
  if(!el)return;
  rqMount(el,anim);
  if(!anim||RM)return;
  [].forEach.call(el.querySelectorAll('.ds-t .pc-tv'),function(n){
    var t=n.getAttribute('data-t')||n.textContent;if(!/\d/.test(t))return;n.textContent=t.replace(/\d/g,'0');rlSet(n,t);});
}
function dsLoad(el){
  if(!el)return;var id=el.getAttribute('data-id'),p=ALL[id];if(!p)return;
  var redraw=function(){var g=document.getElementById(el.id);if(g&&g.getAttribute('data-id')===id){var had=!!g.querySelector('.rq-sh svg');uiMorph(g,dsPane(p));dsMount(g,!had&&g.querySelector('.rq-sh')?'all':0);}};
  if(GLG.x[id]==='f')delete GLG.x[id];
  el.innerHTML=el._h=dsPane(p);dsMount(el,el.querySelector('.rq-sh')?'all':0);
  glLoad().then(function(){GLG.done=true;if(!glHave(id))glNeed([id],redraw);redraw();glFull(id,redraw);});
}

/* ---------- Compare: two players side by side ---------- */
var CMP={a:null,b:null,pick:null};
function cmpMine(p){return (D.mine||[]).some(function(x){return x.id===p.id;});}
function cmpGames(p){return p.gl!=null?p.gl:(p.g7||0);}
function cmpWeek(p){return (p.out||0)*cmpGames(p)*(p.grp==='G'?(p.sp||0.5):1)*(isInj(p)?0:1);}
function cmpWho(p){
  if(cmpMine(p))return 'Your team';
  if(p.slot==='FA')return p.st==='WAIVERS'?'Waivers':'Free agent';
  var t=(typeof ownerTeam==='function')?ownerTeam(p.id):null;return t?t.name:'Rostered';
}
function cmpPlanMoves(){var P=(typeof lkPlan==='function'&&D.gameplan)?lkPlan(D.gameplan):null;return (P&&P.moves)||[];}
function cmpDefault(a){
  var mv=cmpPlanMoves(),m;
  if(cmpMine(a)){
    m=mv.filter(function(x){return x.drop.id===a.id;})[0];if(m&&ALL[m.add.id])return ALL[m.add.id];
    var fa=faPitch().filter(function(x){return x.grp===a.grp&&!isInj(x)&&x.id!==a.id;}).sort(function(x,y){return cmpWeek(y)-cmpWeek(x)||y.out-x.out;});
    return fa[0]||null;
  }
  m=mv.filter(function(x){return x.add.id===a.id;})[0];if(m&&ALL[m.drop.id])return ALL[m.drop.id];
  return pcWeak(a.grp);
}
function cmpOpen(a,b){
  if(!a)return;
  CMP.a=a;CMP.b=b||cmpDefault(a);CMP.pick=null;
  var pr=glLoad(),sc=SH.open?shScr():null;
  if(sc&&sc.querySelector('.cm-top,#cmQ'))cmpRender();else shOver(function(){cmpRender();});
  pr.then(function(){GLG.done=true;if(CMP.on)cmpRender(true);
    glNeed([CMP.a,CMP.b].filter(Boolean).map(function(x){return x.id;}),function(){if(CMP.on)cmpRender(true);});});
}
function cmpRows(a,b){
  var G=a.grp==='G'&&b.grp==='G',L=[];
  function per(p,k){return p.gp?(p[k]||0)/p.gp:null;}
  var a5=GLG.d?glAvg(glRows(a.id),5):undefined,b5=GLG.d?glAvg(glRows(b.id),5):undefined;
  L.push(['Projected '+(G?'pts/start':'pts/game'),a.out,b.out,2,'The number every suggestion uses']);
  L.push([G?'Games left (team)':'Games left this week',cmpGames(a),cmpGames(b),0]);
  L.push(['Projected pts this week',cmpWeek(a),cmpWeek(b),1,G?'Per start x games x start chance':'Per game x games left']);
  if(a5!==undefined)L.push(['Last 5 games',a5,b5,1,'Fantasy points per game, most recent']);
  L.push(['Season',a.ppg,b.ppg,2,(G?'Pts/start':'Pts/game')+' so far']);
  L.push(['Last 15 days',a.rec,b.rec,2]);
  if(G){
    L.push(['Start chance',a.sp!=null?a.sp*100:null,b.sp!=null?b.sp*100:null,0,null,'%']);
    L.push(['GAA',a.gaa,b.gaa,2,'Goals against per 60 min, lower is better',null,1]);
    L.push(['Save %',a.svp,b.svp,3]);
    if(a.gsax!=null||b.gsax!=null)L.push(['Goals saved vs expected',a.gsax,b.gsax,1]);
  }else{
    L.push(['Ice time / game',a.toi,b.toi,1,null,' min']);
    L.push(['Power-play time / game',a.pp,b.pp,1,null,' min']);
    L.push(['Shots / game',per(a,'sog'),per(b,'sog'),1]);
    L.push(['Hits / game',per(a,'hit'),per(b,'hit'),1]);
    L.push(['Blocks / game',per(a,'blk'),per(b,'blk'),1]);
  }
  if(a.rk&&b.rk&&a.grp===b.grp)L.push(['Rank among '+(RK_G[a.grp]||['','players'])[1],a.rk.g,b.rk.g,0,'Lower is better',null,1]);
  L.push(['Rostered in ESPN leagues',a.own,b.own,0,null,'%']);
  return L;
}
function cmpRow(r){
  var k=r[0],x=r[1],y=r[2],d=r[3],suf=r[5]||'',ok=x!=null&&y!=null&&!isNaN(x)&&!isNaN(y);
  var lo=!!r[6],wa=ok&&(lo?x<y-1e-9:x>y+1e-9),wb=ok&&(lo?y<x-1e-9:y>x+1e-9),mx=ok?Math.max(Math.abs(x),Math.abs(y),1e-9):1;
  var fa=x==null||isNaN(x)?'-':f(x,d)+suf,fb=y==null||isNaN(y)?'-':f(y,d)+suf;
  var pa=ok&&x>0?Math.round(100*x/mx):0,pb=ok&&y>0?Math.round(100*y/mx):0;
  return '<div class="cm-r"><div class="cm-v'+(wa?' w':'')+'">'+fa+'</div><div class="cm-k">'+esc(k)+(r[4]?'<span>'+esc(r[4])+'</span>':'')+'</div><div class="cm-v r'+(wb?' w':'')+'">'+fb+'</div>'
    +'<div class="cm-bar"><i class="'+(wa?'w':'')+'" style="--w:'+pa+'%"></i><i class="'+(wb?'w b':'b')+'" style="--w:'+pb+'%"></i></div></div>';
}
function cmpSide(p,k){
  return '<div class="cm-p">'+avHtml(p.id,p.tm)+'<a class="pl cm-n" data-noav="1" data-id="'+p.id+'">'+esc(shortName(p.n))+'</a>'
    +'<div class="cm-s">'+esc(p.pos)+' &middot; '+esc(p.tm)+(p.rl&&p.rl!=='Not listed'?' &middot; '+esc(rlTxt(p.rl)):'')+'</div>'
    +'<div class="cm-tag'+(cmpMine(p)?' mine':'')+'">'+esc(cmpWho(p))+'</div>'
    +(p.inj&&p.inj!=='ACTIVE'?'<div class="cm-inj">'+esc(retTxt(p)||injLabel(p.inj))+'</div>':'')
    +'<button type="button" class="cm-chg" data-cmchg="'+k+'">Change</button></div>';
}
function cmpForm(a,b){
  if(!GLG.d)return GLG.p&&!GLG.done?skRows(4,false):'';
  var ra=glRows(a.id).slice(0,8).reverse(),rb=glRows(b.id).slice(0,8).reverse();
  if(!ra.length&&!rb.length)return '';
  var n=Math.max(ra.length,rb.length),W=330,H=118,top=14,bot=18,ch=H-top-bot;
  var all=ra.concat(rb).map(function(r){return r[3];}),mx=Math.max.apply(null,all.concat([1])),mn=Math.min.apply(null,all.concat([0])),span=mx-mn||1,y0=top+ch*mx/span,sc=ch/span;
  var slot=(W-8)/n,bw=Math.min(14,(slot-6)/2);
  var s='<svg class="glc" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Last games side by side"><line x1="0" x2="'+W+'" y1="'+y0+'" y2="'+y0+'" class="glc-base"/>';
  function bars(rr,off,cls){rr.forEach(function(r,i){var j=i+(n-rr.length),v=r[3],h=Math.max(2,Math.abs(v)*sc),X=4+j*slot+slot/2+off,Y=v>=0?y0-h:y0;
    s+='<rect x="'+X+'" y="'+Y+'" width="'+bw+'" height="'+h+'" rx="'+Math.min(5,bw/3)+'" class="'+cls+'" style="animation-delay:'+(j*30)+'ms"><title>'+glPts(v)+' '+(r[2]?'vs ':'@ ')+esc(r[1])+'</title></rect>';});}
  bars(ra,-bw-1,'cmc-a');bars(rb,1,'cmc-b');
  s+='<text x="4" y="'+(H-4)+'" class="glc-d" style="text-anchor:start">Older</text><text x="'+(W-4)+'" y="'+(H-4)+'" class="glc-d" style="text-anchor:end">Latest</text></svg>';
  return '<div class="pc-h">Last '+n+' games</div><div class="cm-lg"><span><i class="cmc-a"></i>'+esc(shortName(a.n))+' '+f(glAvg(glRows(a.id),n),1)+'/g</span><span><i class="cmc-b"></i>'+esc(shortName(b.n))+' '+f(glAvg(glRows(b.id),n),1)+'/g</span></div><div class="glc-w">'+s+'</div>';
}
function cmpVerdict(a,b){
  var wa=cmpWeek(a),wb=cmpWeek(b),dw=wa-wb,dp=(a.out||0)-(b.out||0),na=shortName(a.n),nb=shortName(b.n),ga=cmpGames(a),gb=cmpGames(b);
  var lead=Math.abs(dw)<0.5?'About even this week':(esc(dw>0?na:nb)+' <b class="good">+'+f(Math.abs(dw),1)+'</b> pts this week');
  var why=[];
  if(ga!==gb)why.push(esc(ga>gb?na:nb)+' has '+Math.max(ga,gb)+' games left to '+Math.min(ga,gb));
  if(Math.abs(dp)>=0.1)why.push(esc(dp>0?na:nb)+' is better per game by '+f(Math.abs(dp),2));
  else why.push('they are about even per game');
  var later='';
  if(Math.abs(dw)>=0.5&&Math.abs(dp)>=0.1&&(dw>0)!==(dp>0))later='<div class="cm-note">This week favors '+esc(dw>0?na:nb)+' on games, but '+esc(dp>0?na:nb)+' is the better player after this week.</div>';
  return '<div class="cm-ver"><div class="cm-vl">'+lead+'</div><div class="cm-vs">'+why.join(', ')+'.</div>'+later+'</div>';
}
function cmpPicker(k){
  var o=k==='a'?CMP.b:CMP.a;
  return '<div class="cm-pick"><input type="search" id="cmQ" placeholder="Search any player" autocomplete="off" enterkeyhint="search"><div id="cmList">'+cmpList(k,'',o)+'</div><button type="button" class="gbtn2" data-cmchg="">Cancel</button></div>';
}
function cmpList(k,q,o){
  var n=wiNorm(q).trim(),cur=k==='a'?CMP.a:CMP.b,seen={},out=[];
  Object.keys(ALL).forEach(function(id){var p=ALL[id];if(seen[p.id]||(cur&&p.id===cur.id)||(o&&p.id===o.id))return;seen[p.id]=1;
    if(n){if(wiNorm(p.n).indexOf(n)<0)return;}else if(o&&p.grp!==o.grp)return;
    out.push(p);});
  if(!n){                         /* no search yet: your players and the best free agents at his position */
    var mine=out.filter(function(p){return cmpMine(p)&&p.slot!=='IR';}).sort(function(x,y){return x.out-y.out;}).slice(0,6);
    var fa=out.filter(function(p){return p.slot==='FA'&&!isInj(p);}).sort(function(x,y){return cmpWeek(y)-cmpWeek(x);}).slice(0,6);
    return (mine.length?'<div class="cm-gh">Your team, weakest first</div>'+mine.map(cmpOpt).join(''):'')+(fa.length?'<div class="cm-gh">Best free agents this week</div>'+fa.map(cmpOpt).join(''):'');
  }
  out.sort(function(x,y){return (y.out||0)-(x.out||0);});
  return out.length?out.slice(0,12).map(cmpOpt).join(''):'<div class="muted" style="padding:10px 2px">No player matches.</div>';
}
function cmpOpt(p){
  return '<button type="button" class="cm-opt" data-cmset="'+p.id+'">'+avHtml(p.id,p.tm)+'<span class="cm-on"><b>'+esc(p.n)+'</b><span>'+esc(p.pos)+' &middot; '+esc(p.tm)+' &middot; '+esc(cmpWho(p))+'</span></span><span class="cm-ov">'+f(p.out,2)+'<i>'+(p.grp==='G'?'pts/start':'pts/gm')+'</i></span></button>';
}
function cmpRender(keep){
  var a=CMP.a,b=CMP.b;
  var h='<div class="mhead cm-head"><div class="pc-id"><b>Compare</b><div class="muted">'+(b?'This week and beyond':'Pick a second player')+'</div></div><button class="x" id="mx">&times;</button></div>';
  if(CMP.pick){h+=cmpPicker(CMP.pick);}
  else if(!b){h+='<div class="cm-top">'+cmpSide(a,'a')+'<div class="cm-vsx">vs</div><div class="cm-p cm-empty"><button type="button" class="gbtn2" data-cmchg="b">Choose a player</button></div></div>';}
  else{
    h+='<div class="cm-top">'+cmpSide(a,'a')+'<button type="button" class="cm-vsx" data-cmflip="1" aria-label="Swap sides">'+SF.swap+'</button>'+cmpSide(b,'b')+'</div>';
    h+=cmpVerdict(a,b);
    if(a.grp!==b.grp&&(a.grp==='G'||b.grp==='G'))h+='<div class="cm-note">A goalie and a skater are scored differently, so treat this as a rough guide.</div>';
    h+='<div class="cm-rows">'+cmpRows(a,b).map(cmpRow).join('')+'</div>';
    h+=cmpForm(a,b);
    var mineA=cmpMine(a),mineB=cmpMine(b),fa=mineA&&b.slot==='FA'?[b,a]:(mineB&&a.slot==='FA'?[a,b]:null);
    if(fa)h+='<div class="cm-act"><button type="button" class="pc-swap cm-try" data-cmtry="'+fa[0].id+','+fa[1].id+'">'+SF.swap+' Try add '+esc(shortName(fa[0].n))+', drop '+esc(shortName(fa[1].n))+'</button></div>';
  }
  var y=keep?(shScr()||{}).scrollTop:0;
  var bx=sheetShow(h);CMP.on=true;
  if(keep&&bx&&y)bx.scrollTop=y;
  var q=$('#cmQ');
  if(q){q.addEventListener('input',function(){var l=$('#cmList');if(l)l.innerHTML=cmpList(CMP.pick,q.value,CMP.pick==='a'?CMP.b:CMP.a);});try{q.focus({preventScroll:true});}catch(e){}}
}
function cmpBtn(a,b,label){return '<button type="button" class="gbtn2 cm-btn" data-cmp="'+a.id+(b?','+b.id:'')+'">'+SF.compare+(label||'Compare')+'</button>';}
document.addEventListener('click',function(e){
  var t=e.target;if(!t||!t.closest)return;
  var b=t.closest('[data-cmp]');
  if(b){e.preventDefault();e.stopPropagation();var ids=b.getAttribute('data-cmp').split(',');cmpOpen(ALL[ids[0]],ids[1]?ALL[ids[1]]:null);return;}
  if(!$('#modal').contains(t))return;
  b=t.closest('[data-pct]');if(b){pcTabSet(b.getAttribute('data-pct'));return;}
  b=t.closest('[data-glall]');
  if(b){var g=$('#pcGl'),p=ALL[b.getAttribute('data-glall')];if(g&&p){var all=!g._all;g._all=all;glPut(g,glPane(p,all));}return;}
  b=t.closest('[data-cmchg]');if(b){CMP.pick=b.getAttribute('data-cmchg')||null;cmpRender();return;}
  b=t.closest('[data-cmset]');if(b){var np=ALL[b.getAttribute('data-cmset')];if(np){if(CMP.pick==='a')CMP.a=np;else CMP.b=np;}CMP.pick=null;cmpRender();return;}
  b=t.closest('[data-cmflip]');if(b){var x=CMP.a;CMP.a=CMP.b;CMP.b=x;cmpRender(true);return;}
  b=t.closest('[data-cmtry]');
  if(b){var ids=b.getAttribute('data-cmtry').split(',');sheetCloseNow();
    if(typeof showTab==='function')showTab('moves/swap');
    if(typeof wiPick==='function'){wiPick('drop',ids[1]);wiPick('add',ids[0]);}
    setTimeout(function(){var o=document.getElementById('wiOut');if(o&&o.scrollIntoView){try{o.scrollIntoView({block:'center'});}catch(x){}}glReset();},120);return;}
},true);

/* ---------- tabs + startup ---------- */
var TABS=['overview','roster','free','trade','planner','gameplan','streams','league'];
function showTabOld(n){
  if(TABS.indexOf(n)<0)n='overview';
  TABS.forEach(function(t){$('#t-'+t).style.display=(t===n)?'block':'none';$('#nav-'+t).classList.toggle('on',t===n);});
  try{history.replaceState(null,'','#'+n);}catch(e){}
}
document.addEventListener('click',function(e){
  var a=e.target.closest?e.target.closest('a.pl'):null;
  if(a&&!a.closest('[data-mpl]')){var p=ALL[a.getAttribute('data-id')];if(p)modal(p);return;}
  if(e.target.id==='modal')closeModal();
});
document.addEventListener('keydown',function(e){if(e.key==='Escape'){if(shlBox())shlPop('r');else closeModal();}
  var t=e.target;if((e.key==='Enter'||e.key===' ')&&t&&t.matches&&t.matches('[data-gp]')){e.preventDefault();gmPlayer(t.getAttribute('data-gp'));}});
/* =====================================================================================================
   MATCHUPS: every game in the league this week, and a head-to-head sheet for each one
   ===================================================================================================== */
var MU={tab:'tn',open:-1,day:null,dd:false};   /* day = index of a past matchup day being viewed (null = today); dd = day picker open */
function muTeam(id){for(var i=0;i<D.teams.length;i++)if(D.teams[i].id===id)return D.teams[i];return {id:id,name:'Team '+id,rec:'',players:[]};}
function muInit(n){var w=String(n||'?').replace(/[^A-Za-z0-9 ]/g,' ').trim().split(/\s+/).filter(Boolean);if(!w.length)return '?';return (w[0].charAt(0)+(w[1]?w[1].charAt(0):w[0].charAt(1)||'')).toUpperCase();}
/* ONE color per team, used by every card in the app (Today, matchup sheet, League > Matchups, game page).
   The server reads it from the team's logo (t.hue: the most colorful thing in the picture); a logo it can't read gets a steady color from the team id.
   pairHues() gives the two colors of a head-to-head: your team keeps its own; if the two logos are too alike the other side turns to a clear contrast. */
function teamHue(t){return t&&t.hue!=null?t.hue:(((+(t&&t.id))||1)*67+200)%360;}
function pairHues(ta,tb){
  var a=teamHue(ta),b=teamHue(tb),d=Math.abs(a-b);d=Math.min(d,360-d);
  if(d<40){
    if(ta&&ta.me)b=(b+150)%360;else if(tb&&tb.me)a=(a+150)%360;
    else if((+(tb&&tb.id)||0)>=(+(ta&&ta.id)||0))b=(b+150)%360;else a=(a+150)%360;
  }
  return [a,b];
}
function muHue(id){return teamHue(muTeam(id));}
function muImg(t){return t.logo?'<img src="'+esc(t.logo)+'" loading="lazy" alt="" onerror="this.remove()">':'';}
function muMono(t,cls){return '<span class="mono '+(cls||'')+'" style="--h:'+muHue(t.id)+'">'+esc(muInit(t.name))+muImg(t)+'</span>';}
function muMe(g){var me=null;D.teams.forEach(function(t){if(t.me)me=t.id;});return me!=null&&(g.a===me||g.b===me);}
function muDayTxt(S){var n=S.dates.length,i=Math.min(S.today,n-1);return S.done?'Final':'Day '+(i+1)+' of '+n;}
/* your own matchup uses the same win chance as the Today card (the league scoreboard's figure can differ by a point) */
/* The week is decided: no NHL game left that could change a score (user, 2026-12-13 11:46 PM ET, every game of the week
   final: "I have sealed the win. The app should say 100%"). The build says so (matchup.over / sb.over, which reads the
   NHL's final whistles); between builds the live slate says so once it is the matchup's last day and every game on it is
   final. Then every win chance is the result itself: 100 / 0 (50 for a tie), labelled Final, never a 99% guess. */
function muOver(){
  var M=D.matchup,S=D.sb;if(M&&M.over)return true;if(!S||!S.dates||!S.dates.length)return false;if(S.done||S.over)return true;
  var last=String(S.dates[S.dates.length-1]).replace(/-/g,'');
  return !!(LIVE.at&&LIVE.d===last&&LIVE.ev.length&&LIVE.ev.every(function(e){return e.st==='post';}));
}
function muRes(a,b){return a>b?1:b>a?0:0.5;}
function muWin(g){var a=Math.round(g.pa*100),M=D.matchup;
  if(muOver()){var Nf=muMe(g)?muNowMine():null,mi0=null;D.teams.forEach(function(t){if(t.me)mi0=t.id;});
    a=Nf?Math.round((g.a===mi0?Nf.pw:1-Nf.pw)*100):Math.round(muRes(g.as,g.bs)*100);return {a:a,b:100-a};}
  if(M&&M.p_win!=null&&!(D.sb&&D.sb.done)&&muMe(g)){var Nw=muNowMine(),me=Math.round((Nw?Nw.pw:M.p_win)*100),mi=null;D.teams.forEach(function(t){if(t.me)mi=t.id;});a=g.a===mi?me:100-me;}
  return {a:a,b:100-a};}
/* Your matchup as it stands RIGHT NOW (2026-12-07: Today's scoreboard said 0.2 while Tonight and ESPN said 0.8). The score,
   projected final and win chance were the last build's, so a live game moved Tonight and the matchup sheet but not the big
   numbers. Score = the build's score plus how far today's live count (muG, the same sum the sheet and Tonight use) has moved
   since. Projected final moves with it for games that had started before the build (their points were already in the score,
   not the projection); a game that started after the build was projected whole, so it is left alone. Win chance is redrawn
   from the moved projection with the build's spread. No live movement = the build's exact numbers. */
function muNowMine(){
  var r=muNowLive(),M=D.matchup;
  if(r&&!M.cats&&!M.solo&&muOver()){r=Object.assign({},r);r.pw=muRes(r.me,r.opp);r.pm=r.me;r.po=r.opp;r.over=1;}
  return r;
}
function muNowLive(){
  var M=D.matchup;if(!M)return null;
  var r={me:M.me_now,opp:M.opp_now,pm:M.proj_me,po:M.proj_opp,pw:M.p_win};
  if(M.cats||M.solo)return r;                 /* categories / no opponent: the live points count doesn't apply */
  var S=D.sb,mi=(S&&S.games)?muMine():-1;if(mi<0||S.done)return r;
  var g0=S.games[mi],g=muG(g0,S);if(g===g0)return r;
  var me=null;D.teams.forEach(function(t){if(t.me)me=t.id;});
  var A=g0.a===me,dMe=(A?g.as-g0.as:g.bs-g0.bs)||0,dOp=(A?g.bs-g0.bs:g.as-g0.as)||0;
  var b=(D.clock&&D.clock.built)||0,t=Math.min(S.today,S.dates.length-1);
  function dp(T){var s=0;try{muPl(T,S).forEach(function(p){
    if(['F','D','G','UTIL'].indexOf(muSl(T,p,S))<0)return;var st=muStatus(p,S);if(!st.on||st.up)return;
    var L=lvGet(p.id);if(!L)return;var e=null;LIVE.ev.forEach(function(x){if(x.id===L.g)e=x;});
    if(!e||e.start>=b)return;s+=Math.round(L.p*10)/10-(S.pt&&S.pt[p.id]!=null?+S.pt[p.id]:0);});}catch(x){}return s;}
  var pMe=dp(muTeam(me)),pOp=dp(muTeam(A?g0.b:g0.a));
  r.me=Math.round((M.me_now+dMe)*10)/10;r.opp=Math.round((M.opp_now+dOp)*10)/10;
  r.pm=M.proj_me+pMe;r.po=M.proj_opp+pOp;
  if(M.sd&&(Math.abs(pMe)>=0.05||Math.abs(pOp)>=0.05))r.pw=Math.max(0.01,Math.min(0.99,ncdf((r.pm-r.po)/M.sd)));
  r.mi=mi;r.t=t;return r;
}
/* the line over Today's win bar: a probability while games are left, the result once the week is decided */
function sbWpHead(N){return !N||!N.over?'Win probability':N.pw===1?'Final \u00b7 You won':N.pw===0?'Final \u00b7 You lost':'Final \u00b7 Tied';}
function ncdf(z){var t=1/(1+0.2316419*Math.abs(z)),d=0.3989423*Math.exp(-z*z/2),p=d*t*(0.3193815+t*(-0.3565638+t*(1.781478+t*(-1.821256+t*1.330274))));return z>0?1-p:p;}
/* Today's scoreboard follows the live count between builds, patched in place (numbers, who leads, win bar, projected) */
function sbLive(){
  var el=document.querySelector('section.sb'),N=muNowMine();if(!el||!N||D.matchup.cats||D.matchup.solo)return;
  var nm=el.querySelectorAll('.sb-sc .num'),pw=Math.round(N.pw*100),lead=N.me>=N.opp;
  if(nm.length===2){[N.me,N.opp].forEach(function(v,i){rlSet(nm[i],f(v,1));nm[i].setAttribute('data-cu',v);});
    nm[0].classList.toggle('dim',!lead);nm[1].classList.toggle('dim',lead);}
  var bar=el.querySelector('.wp-bar'),wl=el.querySelectorAll('.wp-l b'),ft=el.querySelectorAll('.sb-ft b'),wh=el.querySelector('.wp-h span'),hd=sbWpHead(N);
  if(wh&&wh.textContent!==hd)wh.textContent=hd;
  if(N.over){var tp=el.querySelector('.sb-top'),mp=D.gameplan&&D.gameplan.mp,tt=(mp?'Week '+mp+' \u00b7 ':'')+'No games left';
    if(tp&&tp.textContent!==tt)tp.textContent=tt;
    var fl=el.querySelector('.sb-ft span');if(fl&&fl.textContent!=='Final')fl.textContent='Final';}
  if(bar&&bar.getAttribute('data-pw')!==String(pw)){bar.setAttribute('style',wpVars(pw));bar.setAttribute('data-pw',pw);}
  if(wl.length===2){wl[0].textContent=pw+'%';wl[0].setAttribute('data-cu',pw);wl[1].textContent=(100-pw)+'%';}
  if(ft.length===2){ft[0].textContent=sbFt(N,N.pm);ft[1].textContent=sbFt(N,N.po);}
}
/* the line under Today's scoreboard: a projection is rounded (119 - 89), but Final repeats the real score, so it reads the
   same as the big numbers above it (77.5, never 78) */
function sbFt(N,v){return N.over?f(v,1):String(Math.round(v));}
/* League > Matchups tiles show the same live score as the sheet */
function muTilesLive(){
  var S=D.sb;if(!S||!S.games)return;
  $$('.mu-tile[data-mu]').forEach(function(el){
    var i=+el.getAttribute('data-mu'),g=S.games[i];if(!g)return;g=muG(g,S);
    var s=el.querySelectorAll('.mu-s'),r=el.querySelectorAll('.mu-r');if(s.length!==2)return;
    rlSet(s[0],muSc(g.as));rlSet(s[1],muSc(g.bs));
    if(r.length===2){r[0].classList.toggle('lead',g.as>g.bs);r[1].classList.toggle('lead',g.bs>g.as);}
    var w=muWin(g),bi=el.querySelector('.mu-bar i'),wl=el.querySelectorAll('.mu-wl span');
    if(bi&&bi.style.width!==w.a+'%')bi.style.width=w.a+'%';
    if(wl.length===3){[w.a+'%',muOver()?'Final':'Win chance',w.b+'%'].forEach(function(t,j){if(wl[j].textContent!==t)wl[j].textContent=t;});}
  });
}
/* categories leagues (scoreboard.py sb.cat): the score is categories won, a whole number; the projection is the projected
   category score, rounded so both sides add up to the number of categories (5.6 - 6.4 reads 6 - 6, never 6 - 7) */
function muSc(v){return D.sb&&D.sb.cat?f(v,0):f(v,1);}
function muProj(g,side){
  var S=D.sb;if(!(S&&S.cat))return f(side?g.bp:g.ap,0);
  var M=D.matchup,rows=catRows(g),n=rows.length,pw=muMe(g)&&M&&M.cats?M.cats.proj_w:g.ap;
  if(pw==null||!n)return null;var a=Math.round(pw);return String(side?n-a:a)+' cats';
}
/* every category of one matchup, seen from side a: yours come from Today's card (the same numbers), others from sb.c */
function catRows(g){
  var M=D.matchup,R={};((D.rules||{}).cats||[]).forEach(function(c){R[c.id]=c;});
  if(muMe(g)&&M&&M.cats&&M.cats.cats)return M.cats.cats;
  return (g.c||[]).map(function(r){var c=R[r[0]]||{l:r[0],n:r[0]};
    return {id:r[0],l:c.l,n:c.n,rev:!!c.rev,now_me:r[1],now_opp:r[2],me:r[3],opp:r[4],p:r[5],c:catCall(r[5])};});
}
/* the matchup sheet's Categories tab: every category with both sides' numbers so far (big) and the projected final (small),
   grouped like Today's card: in play first (closest first), then the ones you have, then the ones out of reach */
function muCats(g,S){
  var rows=catRows(g),fin=muOver(),G=catGroups(rows),mine=muMe(g),h='';
  if(!rows.length)return '<div class="muted mu-note">The category odds could not be worked out this update. The score above is '+pfN()+'\'s.</div>';
  function v(x,id){return x==null?'&ndash;':cVal(x,id);}
  function row(r){
    var k=C_CALL[r.c]||['',''],a=r.now_me,b=r.now_opp,la=a!=null&&b!=null&&a!==b&&((a>b)!==!!r.rev),lb=a!=null&&b!=null&&a!==b&&!la;
    return '<div class="ct-r"><div class="ct-v'+(lb?' dim':'')+'"><b>'+v(a,r.id)+'</b>'+(fin?'':'<span>'+v(r.me,r.id)+'</span>')+'</div>'
      +'<div class="ct-m"><b>'+esc(r.n)+'</b>'+(fin?'':'<span class="'+(k[1]||'')+'">'+k[0]+'</span>')+'</div>'
      +'<div class="ct-v r'+(la?' dim':'')+'"><b>'+v(b,r.id)+'</b>'+(fin?'':'<span>'+v(r.opp,r.id)+'</span>')+'</div></div>';
  }
  function grp(t,L){return L.length?'<div class="mu-gh">'+t+'</div><div class="mu-ct ct">'+L.map(row).join('')+'</div>':'';}
  var k=fin?['Won','Tied','Lost']:[mine?'Yours':'Leaning '+esc(muTeam(g.a).name),'In play',mine?'Out of reach':'Leaning '+esc(muTeam(g.b).name)];
  h+=fin?grp(k[0],G.yours)+grp(k[1],G.play):grp(k[1],G.play)+grp(k[0],G.yours);
  h+=grp(k[2],G.gone);
  h+='<div class="muted mu-note">'+(fin?'Each category as it finished.':'Big numbers are this week so far; small ones are the projected final.'+(mine?' Your moves chase the categories in play.':''))+'</div>';
  return h;
}
function muWk(g,S){return S&&S.cat?muCats(g,S):muWeek(g,S);}
function muTile(g,i,S){
  g=muG(g,S);
  var A=muTeam(g.a),B=muTeam(g.b),w=muWin(g),lead=g.as===g.bs?0:(g.as>g.bs?1:-1),mine=muMe(g);
  function row(t,sc,pr,on,left){
    return '<div class="mu-r'+(on?' lead':'')+'">'+muMono(t,'mu-mono')+'<div class="mu-n"><b>'+esc(t.name)+(t.me?' <i class="mu-you">You</i>':'')+'</b><span>'+esc(t.rec)+' &middot; '+left+' games left'+(pr==null?'':' &middot; proj '+pr)+'</span></div><div class="mu-s">'+muSc(sc)+'</div></div>';}
  return '<button type="button" class="mu-tile'+(mine?' mine':'')+'" data-mu="'+i+'">'
    +row(A,g.as,muProj(g,0),lead>0,g.al)+row(B,g.bs,muProj(g,1),lead<0,g.bl)
    +'<div class="mu-wp"><div class="mu-bar" style="--a:'+pairHues(A,B)[0]+';--b:'+pairHues(A,B)[1]+'"><i style="width:'+w.a+'%"></i><i></i></div>'
    +'<div class="mu-wl"><span>'+w.a+'%</span><span class="mu-wk">'+(muOver()?'Final':'Win chance')+'</span><span>'+w.b+'%</span></div></div></button>';
}
function uiMatchups(){
  var S=D.sb,h='';
  if(!S||!S.games||!S.games.length){
    uiPut('Matchups',emHero('league','Matchups show up soon','Every matchup in the league appears after the next update.'),{v:'league',s:'games',c:0});return;}
  var today=S.labels[Math.min(S.today,S.labels.length-1)]||'';
  h+='<div class="mu-head"><div><div class="mu-h1">Week '+esc(S.mp)+'</div><div class="mu-h2">'+esc(today)+' &middot; '+muDayTxt(S)+'</div></div>'
    +'<div class="mu-dots">'+S.dates.map(function(d,i){return '<i class="'+(i<S.today||S.done?'p':i===S.today?'t':'')+'"></i>';}).join('')+'</div></div>';
  h+=S.games.map(function(g,i){return muTile(g,i,S);}).join('');
  h+='<div class="muted mu-ft">Tap a matchup for tonight\'s lineups, day-by-day scores and top scorers. Scores as of '+esc(D.updated)+'.</div>';
  uiPut('Matchups',h,{v:'league',s:'games',c:0});
}

/* ---- the sheet ---- */
function muStatus(p,S,k){
  if(k!=null)return muFutSt(p,S,k);
  var g=S.tn&&S.tn[p.tm];
  if(!g)return {on:false,t:'No game'};
  var opp=(g[2]?'vs ':'@')+g[1],now=Date.now();
  if(now<g[0]){
    /* a player who is out, or a goalie whose team has another goalie in net, is not going to play: no projection, not counted as playing */
    var gone=p.inj==='OUT'||p.inj==='INJURY_RESERVE'||p.inj==='SUSPENSION',ns=p.grp==='G'&&p.ns;
    var tm=etTime(g[0]).replace(':00','').replace(/\s?PM$/,'p').replace(/\s?AM$/,'a');
    return {on:true,up:true,np:!!(gone||ns),t:opp+' &middot; '+(ns?'<b class="mu-bt">Not starting</b>':tm)};
  }
  var lv=now<g[0]+3*3600e3,dg=[g[0]];
  if(lvDnp(p,dg))return {on:true,np:true,dnp:true,t:opp+' &middot; '+(rdLv(p,dg).st==='post'?'Didn&rsquo;t play':'Not playing')};
  if(lv)return {on:true,t:opp+' &middot; <b class="mu-live">Live</b>',live:true};
  return {on:true,t:opp+' &middot; Final'};
}
/* a later day: his game that day (from S.ws), and no projection if he is out. Goalie starts are not known yet. */
function muFutSt(p,S,k){
  var g=S.ws&&S.ws[p.tm]&&S.ws[p.tm][k];
  if(!g)return {on:false,t:'No game'};
  var gone=p.inj==='OUT'||p.inj==='INJURY_RESERVE'||p.inj==='SUSPENSION';
  var tm=etTime(g[0]).replace(':00','').replace(/\s?PM$/,'p').replace(/\s?AM$/,'a');
  return {on:true,up:true,np:gone,t:(g[2]?'vs ':'@')+g[1]+' &middot; '+tm};
}
/* a team's lineup on a later day: ESPN's own lineup for that day (S.fa) when it was read, else the current one */
/* ONE lineup per team per day (user, 2026-12-14: Roster had Kulich starting today while the BUF at OTT game page said
   Bench). Your own lineup is S.fl, the copy Roster, To do and the lineup changes read and the one the app updates the moment
   ESPN takes a change (ewApplyLocal, ewWeekReplan); S.fa only came with the last update. Every view that shows a team's
   spots (matchup sheet, Today's tiles, game page, live points) reads them here, so your team always shows the S.fl lineup. */
function muDayMap(T,S,k){
  var key=String(k);
  if(T&&T.me&&S&&S.fl&&S.fl[key])return S.fl[key];
  return (S&&S.fa&&S.fa[key]&&S.fa[key][String(T.id)])||null;
}
function muFutKnown(T,S,k){return !!muDayMap(T,S,k);}
/* every day, today included, uses ESPN's own lineup for that day when it was read: a player missing from it is not on the
   team that day ('NA', not shown). 2026-12-01: after midnight the sheet still listed players dropped after Monday's lock,
   because today used the current roster's slots; ESPN had already filed the change for Tuesday. */
function muSl(T,p,S,k){
  var day=k==null?Math.min(S.today,S.dates.length-1):k;
  var d=muDayMap(T,S,day);
  if(d)return d[String(p.id)]||'NA';
  return p.slot;
}
/* a team's players for the sheet: the current roster plus anyone only on a later day's ESPN lineup (sb.xp) */
function muPl(T,S){
  if(T&&T.me&&D.mine)return rdMine();   /* your team: the same roster Roster shows, adds made in the app included (2026-12-14) */
  var x=S&&S.xp&&S.xp[String(T.id)];if(!x||!x.length)return T.players;
  var h={};T.players.forEach(function(p){h[p.id]=1;});return T.players.concat(x.filter(function(p){return !h[p.id];}));
}
/* who a team has playing on a later day and what they are projected to score */
function muFutSum(T,S,k){
  var n=0,pj=0;
  muPl(T,S).forEach(function(p){
    if(['F','D','G','UTIL'].indexOf(muSl(T,p,S,k))<0)return;
    var st=muFutSt(p,S,k);if(!st.on||st.np)return;
    n++;if(p.out!=null)pj+=p.out;
  });
  return {n:n,pj:pj};
}
function muInj(p){return (p.inj&&p.inj!=='ACTIVE')?' <i class="mu-inj">'+esc(injShort(p.inj))+'</i>':'';}
function muPts(p,st,S,k){
  if(st.dnp)return '<span class="mu-dash">&ndash;</span>';
  var v=(k==null&&S.pt)?S.pt[p.id]:undefined,Lg=k==null?lvGet(p.id):null;
  if(Lg&&st.on&&!st.up)v=Math.round(Lg.p*10)/10;
  if(v!=null&&(st.on&&!st.up||v!==0))return muNum(p.id,v,'t');
  if(st.on&&st.up&&!st.np&&p.out!=null)return '<span class="mu-pj">'+f(p.out,1)+'</span>';
  return '<span class="mu-dash">&ndash;</span>';
}
/* the matchup sheet, "Split court" (2026-12-13): each side is its own tinted panel with a gray rail between the two point
   columns, like ESPN but with more contrast. Rows are NOT paired as head-to-head: the higher of two players is never
   highlighted (the user: hockey slots are generic and people don't play every day). Each player shows his NHL team logo, his
   game's state (puck drop, live score and clock, or W/L final) and, once he has played, his stat line. */
function muLogo(tm){
  if(!tm||!/^[A-Za-z]{2,4}$/.test(tm)||tm==='FA')return '';
  var lp='/i/teamlogos/nhl/500/'+String(tm).toLowerCase()+'.png';
  return '<img class="tl" src="'+ESPN_RS+lp+'&w=60&h=60&scale=crop" data-full="https://a.espncdn.com'+lp+'" alt="" onerror="avErr(this)">';
}
/* a finished game's stat line from the game log, worded like the live one ("1G 2A 5 SOG", "28 saves, 2 GA, win") */
function muGlLn(p,r){
  if(!r)return '';
  if(p.grp==='G'){var g=[(+r[6]||0)+' saves',(+r[5]||0)+' GA'];if(+r[4])g.push('win');if(+r[8])g.push('shutout');return g.join(', ');}
  var b=[];if(+r[4])b.push(r[4]+'G');if(+r[5])b.push(r[5]+'A');if(+r[6])b.push(r[6]+' SOG');return b.join(' ')||'No points';
}
function muCourt(rows,ph,cat){return rows?'<div class="mu-ct'+(cat?' cat':'')+'"'+(ph?' style="--ha:'+ph[0]+';--hb:'+ph[1]+'"':'')+'>'+rows+'</div>':'';}
function muRow(ca,pa,pb,cb){return '<div class="mu-lr">'+ca+'<div class="mu-p a">'+pa+'</div><i class="mu-rl" aria-hidden="true"></i><div class="mu-p b">'+pb+'</div>'+cb+'</div>';}
function muName(p,right){
  return '<span class="mu-nm">'+(right?muInj(p):muLogo(p.tm))+'<a class="pl" data-noav="1" data-id="'+p.id+'">'+esc(shortName(p.n))+'</a>'+(right?muLogo(p.tm):muInj(p))+'</span>';
}
/* today: the game line from the Roster day view's own rules (live score and clock, W/L final, puck drop, not starting) */
function muCell(p,S,right,k){
  if(!p)return '<div class="mu-c empty'+(right?' r':'')+'"><span class="mu-dash">Empty</span></div>';
  var st=muStatus(p,S,k),gt=st.t,lv=false,ln='';
  if(k==null){
    var t=rdT(S),rs=rdState(p,t,S);
    if(rs.g){gt=rdGameTxt(p,rs,t,S);lv=rs.st==='live'&&!rs.dnp;}
    /* live: score and clock as two pieces that wrap as a whole ("vs OTT 4-2" / "2nd 7:42"), never mid-clock */
    if(lv&&rs.e&&!rs.np){var e=rs.e,ab=lvAb(p.tm),me=e.h.ab===ab?e.h:e.a,ot=me===e.h?e.a:e.h;
      gt='<span class="mu-nw"><span class="sb-live"></span> '+(rs.g[2]?'vs ':'@')+esc(rs.g[1])+' '+me.sc+'&ndash;'+ot.sc+'</span>'+(e.det?' &middot; <span class="mu-nw">'+esc(String(e.det).replace(/\s*-\s*/,' '))+'</span>':'');}
    if(rs.dnp){}
    else if(rs.st==='live'||rs.st==='final'){var L=lvGet(p.id);if(L&&L.s)ln=L.s.charAt(0).toUpperCase()+L.s.slice(1);}
    /* every game that is over shows its stat line, like ESPN, not only games the live feed read (2026-12-13) */
    if(!ln&&rs.st==='final'&&!rs.dnp)ln=muGlLn(p,glRows(p.id).filter(function(r){return muEtd(r[0])===S.dates[t];})[0]);
  }
  return '<div class="mu-c'+(st.on&&!st.np?'':' off')+(right?' r':'')+'" data-mpl="'+p.id+'">'+muName(p,right)
    +'<span class="mu-g'+(lv?' lv':'')+'">'+gt+'</span>'+(ln?'<span class="mu-sl">'+esc(ln)+'</span>':'')+'</div>';
}
function muGroup(label,A,B,S,k,ph){
  var n=Math.max(A.length,B.length);if(!n)return '';
  var h='';
  for(var i=0;i<n;i++){
    var a=A[i],b=B[i],sa=a?muStatus(a,S,k):null,sb=b?muStatus(b,S,k):null;
    h+=muRow(muCell(a,S,false,k),a&&!S.cat?muPts(a,sa,S,k):'',b&&!S.cat?muPts(b,sb,S,k):'',muCell(b,S,true,k));
  }
  return '<div class="mu-gh">'+label+'</div>'+muCourt(h,ph,S.cat);
}
function muSlots(t,slot,S,k){
  return muPl(t,S).filter(function(p){return muSl(t,p,S,k)===slot;}).sort(function(x,y){
    var sx=muStatus(x,S,k),sy=muStatus(y,S,k),a=sx.on&&!sx.np?1:0,b=sy.on&&!sy.np?1:0;return (b-a)||((y.out||0)-(x.out||0));});
}
function muEtd(ms){try{return new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(ms));}catch(e){return '';}}
/* the day on screen when it is not today (a past day or a later one), or null when it is today */
function muShown(S){var t=Math.min(S.today,S.dates.length-1);return (MU.day!=null&&MU.day>=0&&MU.day<S.dates.length&&MU.day!==t&&!(S.done&&MU.day>t))?MU.day:null;}
var MU_CV='<svg viewBox="0 0 12 8" aria-hidden="true"><path d="M1.5 1.5L6 6l4.5-4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
var MU_CK='<svg viewBox="0 0 14 11" aria-hidden="true"><path d="M1.5 5.5l3.8 3.8L12.5 1.8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
/* the day picker: every day of the matchup with both teams' points. Later days show each side's projected points in gray
   and open that day's lineups. */
function muDayMenu(g,S,t,i){
  if(!MU.dd)return '';
  g=muG(g,S);
  var A=muTeam(g.a),B=muTeam(g.b);
  var h='<div class="mu-dd" role="listbox" aria-label="Matchup day"><div class="mu-dh"><span></span><span>'+esc(muInit(A.name))+'</span><span>'+esc(muInit(B.name))+'</span><span></span></div>';
  var pre=muPreDay(g,S);
  S.dates.forEach(function(d,k){
    var fut=k>t,a=fut?null:g.ad[k],b=fut?null:g.bd[k],tag=k===t?(S.done?'Last day':'Today'):'';
    function sc(v,o){if(S.cat)return '<span class="mu-ds"></span>';return '<span class="mu-ds'+(v!=null&&o!=null&&v>o?' w':'')+'">'+(v==null?'&ndash;':f(v,1))+'</span>';}
    function pj(T){if(S.cat)return '<span class="mu-ds pj"></span>';return '<span class="mu-ds pj">'+f(k===t?muPreSum(T,S).pj:muFutSum(T,S,k).pj,1)+'</span>';}
    if(k===t&&pre){h+='<button type="button" class="mu-dr'+(k===i?' sel':'')+'" data-mud="'+k+'" role="option" aria-selected="'+(k===i?'true':'false')+'">'
      +'<span class="mu-dn"><b>'+esc(dayShort(S.labels[k]))+'</b>'+(tag?'<i>'+tag+'</i>':'')+'</span>'+pj(A)+pj(B)+'<span class="mu-ck">'+(k===i?MU_CK:'')+'</span></button>';return;}
    h+='<button type="button" class="mu-dr'+(k===i?' sel':'')+(fut?' fut':'')+'" data-mud="'+k+'"'+(fut&&S.done?' disabled':'')+' role="option" aria-selected="'+(k===i?'true':'false')+'">'
      +'<span class="mu-dn"><b>'+esc(dayShort(S.labels[k]))+'</b>'+(tag?'<i>'+tag+'</i>':'')+'</span>'+(fut?pj(A)+pj(B):sc(a,b)+sc(b,a))+'<span class="mu-ck">'+(k===i?MU_CK:'')+'</span></button>';
  });
  return h+'</div>';
}
/* Today's points as the rows show them (2026-11-30: the sheet said 2.4 while the rows added to 1.2). The rows use the live
   box-score count while a game is on, but the day/week totals came from the last build, so they drifted apart between builds.
   The totals for today are now the sum of the same per-player numbers the rows show (live count, or ESPN's once it is in), and
   the week score moves with them. With no live data yet, the built ESPN numbers stand. */
function muDayLive(T,S){
  var s=0,any=false;
  muPl(T,S).forEach(function(p){
    if(['F','D','G','UTIL'].indexOf(muSl(T,p,S))<0)return;
    var st=muStatus(p,S);if(!st.on||st.up)return;
    var L=lvGet(p.id),v=L?Math.round(L.p*10)/10:(S.pt?S.pt[p.id]:undefined);
    if(L)any=true;if(v!=null)s+=+v;
  });
  return any?Math.round(s*10)/10:null;
}
/* before today's first puck drop (user, 2026-12-15, Tue showing 0.0 - 0.0 at noon while later days showed projections:
   "Why does this say 0"): until a starter on either side has a game under way, today reads like a later day, each side's
   projected points in gray, from the same per-player numbers the rows show. Live points take over at the first puck drop. */
function muPreDay(g,S){
  if(!S||S.done||!g)return false;
  var A=muTeam(g.a),B=muTeam(g.b),go=false;
  [A,B].forEach(function(T){muPl(T,S).forEach(function(p){
    if(go||['F','D','G','UTIL'].indexOf(muSl(T,p,S))<0)return;
    var st=muStatus(p,S);if(st.on&&!st.up)go=true;
  });});
  return !go;
}
function muPreSum(T,S){
  var n=0,pj=0;
  muPl(T,S).forEach(function(p){
    if(['F','D','G','UTIL'].indexOf(muSl(T,p,S))<0)return;
    var st=muStatus(p,S);if(!st.on||!st.up||st.np)return;
    n++;if(p.out!=null)pj+=p.out;
  });
  return {n:n,pj:pj};
}
function muG(g,S){
  if(!S||S.done||S.cat||!g||g._lv)return g;      /* categories: no live points count (the score is categories won) */
  var t=Math.min(S.today,S.dates.length-1),la,lb;
  try{la=muDayLive(muTeam(g.a),S);lb=muDayLive(muTeam(g.b),S);}catch(e){return g;}
  if(la==null&&lb==null)return g;
  var o={};for(var k in g)o[k]=g[k];o._lv=1;o.ad=g.ad.slice();o.bd=g.bd.slice();
  if(la!=null){o.as=Math.round(((g.as||0)-(g.ad[t]||0)+la)*10)/10;o.ad[t]=la;}
  if(lb!=null){o.bs=Math.round(((g.bs||0)-(g.bd[t]||0)+lb)*10)/10;o.bd[t]=lb;}
  return o;
}
/* starters whose game today has started or finished (categories: the big number is how many play today) */
function muDone(T,S){var n=0;muPl(T,S).forEach(function(p){if(['F','D','G','UTIL'].indexOf(muSl(T,p,S))<0)return;var st=muStatus(p,S);if(st.on&&!st.up&&!st.np)n++;});return n;}
function muTonight(g,S){
  g=muG(g,S);
  var A=muTeam(g.a),B=muTeam(g.b),t=Math.min(S.today,S.dates.length-1),sh=muShown(S),i=sh==null?t:sh,past=sh!=null&&sh<t,fut=sh!=null&&sh>t,k=fut?i:null;
  /* where each side stands today: starters whose game is over, on now, and still to come (rows no longer compete one on one) */
  function playing(T){
    var c={final:0,live:0,up:0};
    muPl(T,S).forEach(function(p){if(['F','D','G','UTIL'].indexOf(muSl(T,p,S))<0)return;var rs=rdState(p,t,S);if(rs.g&&!rs.np&&c[rs.st]!=null)c[rs.st]++;});
    var o=[];if(c.final)o.push(c.final+' done');if(c.live)o.push('<b class="mu-lvn">'+c.live+' live</b>');if(c.up)o.push(c.up+' left');
    return o.length?o.join(' &middot; '):'No games';
  }
  var pill=sh!=null?esc(dayShort(S.labels[i])):(S.done?'Last day':'Today'),pre=sh==null&&muPreDay(g,S);
  function side(T,pts,id){
    if(S.cat){var nn=fut?muFutSum(T,S,k).n:muPreSum(T,S).n+(pre?0:muDone(T,S));
      return '<div><b>'+nn+'</b><span id="'+id+'">'+(fut||pre?'playing':(past?'':playing(T)))+'</span></div>';}
    if(pre){var ps=muPreSum(T,S);return '<div><b class="mu-pjb">'+f(ps.pj,1)+'</b><span id="'+id+'">'+ps.n+' playing &middot; proj</span></div>';}
    if(fut){var fs=muFutSum(T,S,k);return '<div><b class="mu-pjb">'+f(fs.pj,1)+'</b><span id="'+id+'">'+fs.n+' playing &middot; proj</span></div>';}
    return '<div><b>'+(pts==null?'0.0':f(pts,1))+'</b><span id="'+id+'">'+(past?'':playing(T))+'</span></div>';
  }
  var h='<div class="mu-sumw"><div class="mu-sum">'+side(A,g.ad[i],'muPa')
    +'<button type="button" class="mu-sk mu-pick'+(MU.dd?' open':'')+(sh==null&&!S.done?' now':'')+'" data-mud="tg" aria-haspopup="listbox" aria-expanded="'+(MU.dd?'true':'false')+'" aria-label="Choose a day. Showing '+pill+'">'+pill+'<span class="mu-cv">'+MU_CV+'</span></button>'
    +side(B,g.bd[i],'muPb')+'</div>'+muDayMenu(g,S,t,i)+'</div>';
  if(past){return h+'<div id="muPast">'+skRows(5)+'</div>';}
  var ph=pairHues(A,B);
  h+=muGroup('Forwards',muSlots(A,'F',S,k),muSlots(B,'F',S,k),S,k,ph)+muGroup('Defense',muSlots(A,'D',S,k),muSlots(B,'D',S,k),S,k,ph)
    +muGroup('Utility',muSlots(A,'UTIL',S,k),muSlots(B,'UTIL',S,k),S,k,ph)+muGroup('Goalies',muSlots(A,'G',S,k),muSlots(B,'G',S,k),S,k,ph);
  /* Bench and injured reserve share one drop-down, like ESPN's list (user, 2026-12-14: "This page should show the IR
     right?"). IR players never count toward the totals: muDayLive and muFutSum only add F, D, G and UTIL. */
  var bn=muGroup('Bench',muSlots(A,'BN',S,k),muSlots(B,'BN',S,k),S,k,ph),ir=muGroup('Injured reserve',muSlots(A,'IR',S,k),muSlots(B,'IR',S,k),S,k,ph);
  if(bn||ir)h+='<details class="mu-bn"><summary>'+(bn&&ir?'Bench and IR':bn?'Bench':'Injured reserve')+'</summary>'+bn.replace('<div class="mu-gh">Bench</div>','')+(bn?ir:ir.replace('<div class="mu-gh">Injured reserve</div>',''))+'</details>';
  if(fut){
    var miss=[A,B].filter(function(T){return !muFutKnown(T,S,k);}).map(function(T){return esc(T.name);});
    h+='<div class="muted mu-note">Each side\'s lineup for '+esc(dayShort(S.labels[i]))+' as set in '+pfN()+' right now.'+(S.cat?'':' Gray numbers are projected points; goalie starts are not known yet, so every goalie with a game is counted.')
      +(miss.length?' '+pfN()+'\'s lineup for that day could not be read for '+miss.join(' and ')+', so their current lineup is shown instead.':'')+'</div>';
    return h;
  }
  var live=S.pt&&Object.keys(S.pt).length;
  if(S.cat)return h+'<div class="muted mu-note">Who plays today and their stat lines. The Categories tab has the score.</div>';
  h+='<div class="muted mu-note">'+(live?'Points are from the last update ('+esc(D.updated)+'). Gray numbers are projections for games that have not started. Tap a score to see how it was made.':'Gray numbers are projected points for tonight. Final points show in the day totals above and on the Week tab.')+'</div>';
  return h;
}
/* a past day: who played and what they scored. With ESPN's lineup for that day (S.dp) it also says who was on the bench, because
   bench points do not count. Without it (older data, or ESPN would not answer) it falls back to the game logs on today's rosters. */
function muPastFill(g,S,i){
  var el=document.getElementById('muPast');if(!el)return;
  var dp=S.dp&&S.dp[String(i)];
  function go(d){
    el=document.getElementById('muPast');if(!el||muShown(S)!==i||MU.tab!=='tn')return;      /* the person moved on while it loaded */
    var A=muTeam(g.a),B=muTeam(g.b),key=S.dates[i],real=!!(dp&&dp[String(g.a)]&&dp[String(g.b)]);
    function row(id){return glRows(id).filter(function(x){return muEtd(x[0])===key;})[0]||null;}
    /* one list of {p,r,pts,bench} per team */
    function played(T){
      if(real){
        return dp[String(T.id)].map(function(e){
          var k=ALL[e[0]],r=row(e[0]);
          var q=k?{id:k.id,n:k.n,pos:k.pos,tm:k.tm,grp:k.grp,inj:k.inj}:{id:e[0],n:e[3],pos:e[4],tm:e[5],grp:e[4]==='G'?'G':e[4]==='D'?'D':'F'};
          var bench=e[1]==='BN'||e[1]==='IR';
          return {p:q,r:r,pts:e[2],bench:bench,ir:e[1]==='IR'};
        }).filter(function(x){return x.pts!==0||x.r;}).sort(function(x,y){return y.pts-x.pts;});
      }
      return T.players.map(function(p){var r=row(p.id);return r?{p:p,r:r,pts:r[3],bench:false}:null;}).filter(Boolean).sort(function(x,y){return y.pts-x.pts;});
    }
    var pa=played(A),pb=played(B);
    function cnt(L){return L.filter(function(x){return !x.bench;}).length;}
    var ea=document.getElementById('muPa'),eb=document.getElementById('muPb');
    if(ea)ea.textContent=cnt(pa)+' played';if(eb)eb.textContent=cnt(pb)+' played';
    function cell(x,right){
      if(!x)return '<div class="mu-c'+(right?' r':'')+'"></div>';
      var p=x.p,tag=(x.bench&&!x.ir)?'Bench':'';
      return '<div class="mu-c'+(x.bench?' off':'')+(right?' r':'')+'">'+muName(p,right)
        +'<span class="mu-g">'+esc(p.pos)+(x.r?' &middot; '+glOpp(x.r):'')+(tag?' &middot; <b class="mu-bt">'+tag+'</b>':'')+'</span>'+(x.r?'<span class="mu-sl">'+esc(muGlLn(p,x.r))+'</span>':'')+'</div>';
    }
    function pts(x){return x&&!S.cat?muNum(x.p.id,x.pts,'d'+i,x.bench?'mu-bpts':x.pts<0?'mu-neg':''):'';}
    var ph=pairHues(A,B);
    function block(label,la,lb,sub){
      var n=Math.max(la.length,lb.length);if(!n)return '';
      var r='';
      for(var k=0;k<n;k++)r+=muRow(cell(la[k],false),pts(la[k]),pts(lb[k]),cell(lb[k],true));
      return '<div class="mu-gh">'+label+(sub?' <span class="mu-gs">'+sub+'</span>':'')+'</div>'+muCourt(r,ph,S.cat);
    }
    var h='';
    [['F','Forwards'],['D','Defense'],['G','Goalies']].forEach(function(gr){
      function pick(L){return L.filter(function(x){return !x.bench&&x.p.grp===gr[0];});}
      h+=block(gr[1],pick(pa),pick(pb));
    });
    var ba=pa.filter(function(x){return x.bench;}),bb=pb.filter(function(x){return x.bench;});
    h+=block('Bench',ba,bb,'did not count');
    if(!h)h='<div class="muted mu-note">Nobody on these two rosters had a game on '+esc(dayShort(S.labels[i]))+'.</div>';
    var note=S.cat?(real?'Only players in a lineup spot that day count toward the categories.':'Each player\'s game log that day, on today\'s rosters.'):real?'Only players in a lineup spot that day count toward the score. Bench points are shown in gray and left out of the totals.'
      :pfN()+'\'s lineup for this day is not available, so this shows each player\'s game log on today\'s rosters. Anyone who sat on a bench that day is not marked, and the points can differ from the day totals above.';
    if(!d&&!real)note='Game logs are not available right now, so player points for this day cannot be shown. The team totals above are still right.';
    skPut(el,h+'<div class="muted mu-note">'+note+(S.cat?'':' Tap a score to see how it was made.')+'</div>');
  }
  if(typeof glLoad==='function'){glLoad().then(go,function(){go(null);});}else go(null);
}
function muWeek(g,S){
  g=muG(g,S);
  var A=muTeam(g.a),B=muTeam(g.b),ph=pairHues(A,B),mx=1,h='';
  g.ad.concat(g.bd).forEach(function(v){if(v!=null&&v>mx)mx=v;});
  h+='<div class="mu-gh">Points by day</div><div class="mu-bf">';
  S.dates.forEach(function(d,i){
    var a=g.ad[i],b=g.bd[i],fut=a==null&&b==null&&i>S.today,cls=i===S.today&&!S.done?' t':'';
    var lab=String(S.labels[i]||'').split(' ')[0];
    h+='<div class="mu-bfr'+cls+(fut?' fut':'')+'"><div class="mu-bl">'+(a!=null?'<span>'+f(a,1)+'</span><i style="width:'+(a/mx*100)+'%;--h:'+ph[0]+'"></i>':'')+'</div>'
      +'<div class="mu-bd">'+esc(lab)+'</div><div class="mu-br">'+(b!=null?'<i style="width:'+(b/mx*100)+'%;--h:'+ph[1]+'"></i><span>'+f(b,1)+'</span>':'')+'</div></div>';
  });
  h+='</div>';
  h+='<div class="mu-stats"><div><b>'+f(g.ap,1)+'</b><span>Projected</span><b>'+f(g.bp,1)+'</b></div><div><b>'+g.al+'</b><span>Games left</span><b>'+g.bl+'</b></div></div>';
  h+='<div class="mu-gh">Top scorers this week</div><div id="muTop">'+skRows(3)+'</div>';
  return h;
}
function muTopFill(g,S){
  var el=document.getElementById('muTop');if(!el)return;
  function draw(score){
    var A=muTeam(g.a),B=muTeam(g.b);
    function top(T){return T.players.map(function(p){return {p:p,T:T,v:score(p,T)};}).filter(function(x){return x.v!=null&&x.v!==0;}).sort(function(x,y){return y.v-x.v;}).slice(0,5);}
    var ta=top(A),tb=top(B),n=Math.max(ta.length,tb.length),h='';
    if(!n){skPut(el,'<div class="muted" style="padding:8px 2px">Nobody has scored yet. The week starts with the first puck drop.</div>');return;}
    function tc(x,right){return x?'<div class="mu-c'+(right?' r':'')+'">'+muName(x.p,right)+'<span class="mu-g">'+esc(x.p.pos)+((D.sb&&D.sb.dates?muSl(x.T,x.p,D.sb):x.p.slot)==='BN'?' &middot; bench':'')+'</span></div>':'<div class="mu-c'+(right?' r':'')+'"></div>';}
    for(var i=0;i<n;i++){var a=ta[i],b=tb[i];
      h+=muRow(tc(a,false),a?muNum(a.p.id,a.v,'w'):'',b?muNum(b.p.id,b.v,'w'):'',tc(b,true));}
    skPut(el,muCourt(h,pairHues(A,B))+'<div class="muted mu-note">Points on the current roster this week, bench games included. Tap a score to see how it was made.</div>');
  }
  if(S.pw&&Object.keys(S.pw).length){draw(function(p,T){var t=S.pwt&&S.pwt[String(T.id)];return t&&t[p.id]!=null?t[p.id]:S.pw[p.id];});return;}
  if(typeof glLoad!=='function'){skPut(el,'<div class="muted">Not available.</div>');return;}
  var days={};S.dates.forEach(function(d){days[d]=1;});
  function etd(ms){try{return new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(ms));}catch(e){return '';}}
  glLoad().then(function(d){
    if(!d){skPut(el,'<div class="muted">Game logs are not available right now.</div>');return;}
    draw(function(p){var r=glRows(p.id),s=0,k=0;r.forEach(function(x){if(days[etd(x[0])]){s+=x[3];k++;}});return k?s:null;});
  });
}
/* the open matchup sheet follows the live counts: score card and Tonight rows repaint together, unless a score breakdown or
   the day picker is open (those would be wiped by a repaint) */
function muLive(){
  var S=D.sb,pg=document.getElementById('muPage'),b=document.getElementById('muBody');
  if(!S||!pg||!b||MU.dd||b.querySelector('.mu-bk'))return;
  var g=S.games[MU.open];if(!g)return;
  var sc=pg.querySelector('.sb-sc'),G=muG(g,S);
  var ss=sc?sc.querySelectorAll(':scope>span'):[];      /* the numbers change in place, so they roll up instead of jumping */
  if(ss.length===2){rlSet(ss[0],muSc(G.as));rlSet(ss[1],muSc(G.bs));ss[0].className=G.as<G.bs?'dim':'';ss[1].className=G.bs<G.as?'dim':'';}
  else if(sc)sc.innerHTML='<span class="'+(G.as<G.bs?'dim':'')+'">'+muSc(G.as)+'</span><i class="sb-d"></i><span class="'+(G.bs<G.as?'dim':'')+'">'+muSc(G.bs)+'</span>';
  /* the win bar follows too, so the last final turns it into the result without waiting for the next build */
  var w=muWin(G),wb=pg.querySelector('.mu-sb .wp-bar'),wl=pg.querySelectorAll('.mu-sb .wp-l span');
  if(wb&&wb.getAttribute('style')!==wpVars(w.a))wb.setAttribute('style',wpVars(w.a));
  if(wl.length===3){var tx=[w.a+'%',muOver()?'Final':'Win chance',w.b+'%'];tx.forEach(function(t,i){if(wl[i].textContent!==t)wl[i].textContent=t;});}
  if(MU.tab==='tn'&&muShown(S)==null)b.innerHTML=muTonight(g,S);
}
function muBody(){
  var S=D.sb,g=S&&S.games[MU.open],b=document.getElementById('muBody');if(!g||!b)return;
  b.innerHTML=MU.tab==='wk'?muWk(g,S):muTonight(g,S);
  var sg=document.getElementById('muSeg');if(sg){sg.classList.toggle('two',MU.tab==='wk');$$('button',sg).forEach(function(x){x.classList.toggle('on',x.getAttribute('data-mut')===MU.tab);});}
  if(MU.tab==='wk'){if(!S.cat)muTopFill(g,S);}
  else if(muShown(S)==null&&typeof glLoad==='function'&&!(GLG.d&&GLG.d.p))glLoad().then(function(){try{muLive();}catch(e){}},function(){});   /* finals' stat lines */
  else if(muShown(S)!=null&&muShown(S)<Math.min(S.today,S.dates.length-1))muPastFill(g,S,muShown(S));
}
/* ---- tap a score: how it was made ----
   Each number the sheet shows for a player (tonight, a past day, the week's top scorers) is a button. Tapping it opens a card
   under that row: every stat that scored, how many, and the points it was worth in this league's scoring (D.scoring, read from
   ESPN's league settings), from the player's game log. Anything the game log does not carry (plus/minus and the like) is added as
   "Other scoring", so the lines always add up to the number that was tapped. */
var BD_SK=[[4,'13','Goals'],[5,'14','Assists'],[6,'29','Shots on goal'],[7,'31','Hits'],[8,'32','Blocked shots'],[10,'38','Power-play points']];
var BD_GK=[[4,'1','Win'],[6,'6','Saves'],[5,'4','Goals against'],[8,'7','Shutout']];
/* scoring stats with no game-log column; the server adds them as a trailing {stat id: count} on the row (gamelog.EXTRA) */
var BD_EX={'2':'Loss','9':'Overtime loss','22':'Game-winning goals','39':'Short-handed points'},BD_ONE={'Win':1,'Shutout':1,'Loss':1,'Overtime loss':1};
function muNum(id,v,sc,cls){
  return '<button type="button" class="mu-nb'+(f(v,1).length>4?' wd':'')+'" data-bd="'+id+'" data-bs="'+sc+'" data-bv="'+v+'" aria-expanded="false" aria-label="How these '+f(v,1)+' points were scored"><b'+(cls?' class="'+cls+'"':'')+'>'+f(v,1)+'</b></button>';
}
function bdF(x){var r=Math.round(x*100)/100;return Math.abs(r*10-Math.round(r*10))<1e-9?r.toFixed(1):r.toFixed(2);}
function bdKeys(sc,S){
  if(sc==='w')return S.dates;
  if(sc==='t')return [S.dates[Math.min(S.today,S.dates.length-1)]];
  return [S.dates[+sc.slice(1)]];
}
function bdBuild(id,v,sc){
  var S=D.sb,p=ALL[id],keys=bdKeys(sc,S);
  var Lg=sc==='t'?lvGet(id):null;
  if(Lg&&Math.abs(Math.round(Lg.p*10)/10-v)<0.05){var hw=Object.keys(D.scoring||{}).length>0;return {p:p,rows:glRows(id).filter(function(r){return keys.indexOf(muEtd(r[0]))>=0;}),lines:Lg.ln,hasW:hw,live:1};}
  var rows=glRows(id).filter(function(r){return keys.indexOf(muEtd(r[0]))>=0;});
  var hasW=Object.keys(D.scoring||{}).length>0,spec=(p&&p.grp==='G')?BD_GK:BD_SK,lines=[],sum=0;
  spec.forEach(function(s){
    var n=0;rows.forEach(function(r){n+=(+r[s[0]]||0);});
    var w=hasW?lvW(s[1]):0;
    if(n&&(w||!hasW)){var pts=hasW?n*w:null;if(pts!=null)sum+=pts;lines.push({l:s[2],n:BD_ONE[s[2]]?1:n,pts:pts});}
  });
  var ex={};rows.forEach(function(r){var o=r[r.length-1];if(o&&typeof o==='object')for(var k in o)ex[k]=(ex[k]||0)+(+o[k]||0);});
  Object.keys(BD_EX).forEach(function(k){
    var n=ex[k],w=hasW?lvW(k):0;
    if(n&&(w||!hasW)){var pts=hasW?n*w:null;if(pts!=null)sum+=pts;lines.push({l:BD_EX[k],n:BD_ONE[BD_EX[k]]&&n===1?1:n,pts:pts});}
  });
  if(rows.length&&hasW&&Math.abs(v-sum)>=0.05)lines.push({l:'Other scoring',n:1,pts:v-sum});
  return {p:p,rows:rows,lines:lines,hasW:hasW};
}
function bdHtml(id,v,sc,key){
  var b=bdBuild(id,v,sc),p=b.p,games=b.rows.map(function(r){return (r[2]?'vs ':'@')+r[1];}).join(', ');
  var h='<div class="mu-bk" data-bdk="'+key+'"><div class="mu-bkc"><div class="mu-bkh"><b>'+esc(p?p.n:'Player')+'</b><span>'+(sc==='w'?'This week':'')+(sc==='w'&&games?' &middot; ':'')+esc(games)+'</span></div>';
  if(!b.rows.length&&!b.live){
    var L=(sc==='t'&&lvGet(id))||null;
    h+='<div class="mu-bkm">'+(L&&L.s?'So far: '+esc(L.s)+'. The full breakdown shows after the next update.':'The stat line for this game is not in yet. It shows after the next update.')+'</div>';
  }else{
    h+=b.lines.map(function(l){
      return '<div class="mu-bkr"><span>'+esc(l.l)+(l.n>1?' <i>&times;'+l.n+'</i>':'')+'</span>'+(l.pts==null?'':'<b class="'+(l.pts<0?'mu-neg':'')+'">'+(l.pts>=0?'+':'&minus;')+bdF(Math.abs(l.pts))+'</b>')+'</div>';
    }).join('');
    if(!b.lines.length)h+='<div class="mu-bkm">No stats that score points.</div>';
    h+='<div class="mu-bkt"><span>Total</span><b>'+bdF(v)+'</b></div>';
  }
  return h+'</div></div>';
}
/* change the page under a row (fn), and slide everything below it into its new place instead of jumping (transforms only) */
function muFlip(anchor,fn){
  var root=anchor.closest('.mu-page')||document.body,fol=[anchor],vh=window.innerHeight||800;
  for(var el=anchor;el&&el!==root;el=el.parentElement)for(var n=el.nextElementSibling;n;n=n.nextElementSibling)fol.push(n);
  var before=fol.map(function(e){return e.getBoundingClientRect().top;});
  fn();
  if(RM)return;
  var moved=[];
  fol.forEach(function(e,i){
    if(!e.isConnected)return;
    var a=e.getBoundingClientRect().top,d=before[i]-a;
    if(Math.abs(d)<1||Math.min(a,before[i])>vh+40)return;
    e.style.transform='translateY('+d.toFixed(1)+'px)';moved.push(e);
  });
  if(!moved.length)return;
  void root.offsetWidth;
  moved.forEach(function(e){e.classList.add('flip');e.style.transform='';});
  setTimeout(function(){moved.forEach(function(e){e.classList.remove('flip');});},470);
}
function muBd(btn){
  var row=btn.closest('.mu-lr,.rd-r');if(!row)return;
  var id=btn.getAttribute('data-bd'),sc=btn.getAttribute('data-bs'),v=+btn.getAttribute('data-bv'),key=id+'|'+sc;
  var nx=row.nextElementSibling,wasOpen=!!(nx&&nx.classList&&nx.classList.contains('mu-bk')&&nx.getAttribute('data-bdk')===key);
  function go(){
    if(!row.isConnected)return;
    muFlip(row,function(){
      var pg=row.closest('.mu-page')||document;
      $$('.mu-bk',pg).forEach(function(e){e.parentNode.removeChild(e);});
      $$('.mu-nb.on',pg).forEach(function(e){e.classList.remove('on');e.setAttribute('aria-expanded','false');});
      if(!wasOpen){row.insertAdjacentHTML('afterend',bdHtml(id,v,sc,key));btn.classList.add('on');btn.setAttribute('aria-expanded','true');}
    });
  }
  if(typeof glLoad==='function')glLoad().then(go,go);else go();
}
/* win-probability bar: two full-width pills clipped by the rounded track; the split between them is laid out once at its
   final place and both pills slide in from 50/50 together (--t, translateX: compositor only, nothing stretches).
   The old version animated width, which re-laid-out the page every frame for a second each time Today opened. */
function wpVars(a){a=Math.max(0,Math.min(100,+a||0));return '--w:'+a+'%;--t:'+(50-a)+'%';}
/* your own matchup's place in the list (-1 when the league scoreboard is missing) */
function muMine(){var S=D.sb,k=-1;if(S&&S.games)S.games.forEach(function(g,i){if(k<0&&muMe(g))k=i;});return k;}
/* one matchup: the scoreboard, the Tonight / Week switch and the two lineups. This is the part that slides. */
function muPageHtml(i){
  var S=D.sb,g=muG(S.games[i],S),A=muTeam(g.a),B=muTeam(g.b),w=muWin(g);
  function side(t,sc,pr){return '<div class="sb-tm tp-go" role="button" data-tp="'+t.id+'" aria-label="'+esc(t.name)+' team page">'+muMono(t)+'<div class="sb-n">'+esc(t.name)+'</div><div class="sb-r">'+esc(t.rec)+(pr==null?'':' &middot; proj '+pr)+'</div></div>';}
  var ph=pairHues(A,B),h='<div class="sb mu-sb" style="--h1:'+ph[0]+';--h2:'+ph[1]+'"><div class="sb-row">'+side(A,g.as,muProj(g,0))
    +'<div class="sb-sc"><span class="'+(g.as<g.bs?'dim':'')+'">'+muSc(g.as)+'</span><i class="sb-d"></i><span class="'+(g.bs<g.as?'dim':'')+'">'+muSc(g.bs)+'</span></div>'+side(B,g.bs,muProj(g,1))+'</div>'
    +'<div class="wp"><div class="wp-bar" style="'+wpVars(w.a)+'"><i class="a"></i><i class="b"></i></div><div class="wp-l"><span>'+w.a+'%</span><span>'+(muOver()?'Final':'Win chance')+'</span><span>'+w.b+'%</span></div></div></div>';
  h+='<div class="pcseg mu-seg'+(MU.tab==='wk'?' two':'')+'" id="muSeg"><span class="th"></span><button type="button" data-mut="tn"'+(MU.tab==='tn'?' class="on"':'')+'>'+(S.done?'Lineups':'Tonight')+'</button><button type="button" data-mut="wk"'+(MU.tab==='wk'?' class="on"':'')+'>'+(S.cat?'Categories':'Week')+'</button></div>';
  h+='<div class="mu-hh"><span>'+esc(A.name)+'</span><span>'+esc(B.name)+'</span></div><div id="muBody"></div>';
  return h;
}
/* page dots: one per matchup, yours tinted; tap one to jump */
function muDotsHtml(i){
  var S=D.sb,n=S.games.length;if(n<2)return '';
  return '<div class="mu-trk">'+S.games.map(function(g,k){
    var A=muTeam(g.a),B=muTeam(g.b);
    return '<button type="button" class="mu-pd'+(muMe(g)?' me':'')+'" data-mupg="'+k+'" aria-label="Matchup '+(k+1)+' of '+n+': '+esc(A.name)+' vs '+esc(B.name)+'"><i></i></button>';
  }).join('')+'<span class="mu-pl" id="muPill" aria-hidden="true"><i></i><i></i></span></div>';
}
/* The pill sits at "page progress" p (0 = first matchup, n-1 = last; fractions while a finger is dragging). transform only. */
var MPL={me:null};
function muPill(p,tr){
  var el=document.getElementById('muPill'),n=D.sb?D.sb.games.length:0;if(!el||n<2)return;
  p=Math.max(-0.3,Math.min(n-0.7,p));                       /* a little give past the first and last, like the page itself */
  el.style.transition=tr||'none';
  el.style.transform='translate3d('+(p*20).toFixed(1)+'px,0,0)';
  var g=D.sb.games[Math.max(0,Math.min(n-1,Math.round(p)))],me=!!(g&&muMe(g));
  if(me!==MPL.me){MPL.me=me;el.classList.toggle('me',me);}
}
/* Dots are built once per sheet. Later pages only move the pill and the labels. */
function muDotsSync(i){
  var dt=document.getElementById('muDots'),n=D.sb?D.sb.games.length:0;if(!dt)return;
  if(dt.getAttribute('data-n')!==String(n)||!document.getElementById('muPill')){dt.innerHTML=muDotsHtml(i);dt.setAttribute('data-n',n);MPL.me=null;}
  var b=dt.querySelectorAll('.mu-pd');
  for(var k=0;k<b.length;k++){if(k===i)b[k].setAttribute('aria-current','true');else b[k].removeAttribute('aria-current');}
  muPill(i);
}
function muPaint(i){
  var pg=document.getElementById('muPage');if(!pg)return;
  MU.open=i;MU.dd=false;
  pg.innerHTML=muPageHtml(i);
  muDotsSync(i);
  muBody();
}
/* The sheet's "updated" line: when the data was last read from ESPN, with how long ago (2026-12-13: Jack saw "updated 12:12 PM"
   right after the app reloaded at 12:20 and couldn't tell if it was right; it was, a code update reloads the app on the same
   data). Today drops the date so the age fits; it ticks with the page subtitle. */
function muUpd(){var u=String(D.updated||''),C=D.clock,f=function(ms){try{return new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York'}).format(new Date(ms));}catch(e){return '';}};
  if(C&&C.built&&f(C.built)===f(Date.now()))u=u.replace(/^.*?,\s*/,'');
  return 'updated '+u+LK.age();}
/* a player tapped in a matchup slides in over it (shlPush); Back returns to the matchup right where you were */
function muPlayer(id){var p=ALL[id];if(!p)return;shlPush('Matchup','Back to the matchup',function(){modal(p);});}
function muOpen(i){
  var S=D.sb,g=S&&S.games[i];if(!g)return;
  if(SH.open&&document.getElementById('muPage')&&!shlBox()){muGo(i);return;}          /* already on a matchup: page over to it */
  MU.open=i;MU.day=null;MU.dd=false;MU.tab=D.sb&&D.sb.cat?'wk':'tn';   /* categories: the category table first */
  var h='<div class="mhead"><div class="pc-id"><b>Week '+esc(S.mp)+'</b><span class="muted">'+muDayTxt(S)+' &middot; <span id="muUpd">'+esc(muUpd())+'</span></span></div><button class="x" id="mx">&times;</button></div>';
  h+='<div class="mu-pgs" id="muDots" role="group" aria-label="Matchups"></div><div class="mu-pw"><div class="mu-page" id="muPage"></div></div>';
  var bx=sheetShow(h);
  muPaint(i);
  if(bx)muSwipe(bx);
  /* the matchup rows have no headshots, so a player card opened from here used to fetch its picture only on the tap: fetch
     both lineups' pictures quietly once the sheet has settled, so every card opens with its photo */
  setTimeout(function(){
    var g=D.sb&&D.sb.games[i];if(!g||!SH.open)return;
    var ids=[];[g.a,g.b].forEach(function(t){(muTeam(t).players||[]).forEach(function(p){ids.push(p.id!=null?p.id:p);});});
    var k=0;(function next(){if(k>=ids.length||!SH.open)return;for(var n=0;n<4&&k<ids.length;n++,k++)try{avWarm(ids[k]);}catch(x){}
      (window.requestIdleCallback||function(f){setTimeout(f,60);})(next);})();
  },700);
}

/* ---- swipe left / right between matchups ----
   The header and the page dots stay put; the matchup underneath follows your finger like a page in iOS. Past the first
   or last matchup it only stretches. A flick or a drag past about a quarter of the screen turns the page. */
var MSW={on:false,ax:0,x0:0,y0:0,dx:0,t:[],busy:false,g:null,gd:0};
function muRub(d,W){var a=Math.abs(d),r=(1-1/(a*0.55/W+1))*W*0.5;return d<0?-r:r;}
function muScrollsX(el,stop){
  for(;el&&el!==stop;el=el.parentElement){var ox=getComputedStyle(el).overflowX;if((ox==='auto'||ox==='scroll')&&el.scrollWidth>el.clientWidth+1)return true;}
  return false;
}
function muW(){var pg=document.getElementById('muPage'),bx=pg&&pg.closest('.box');return (bx&&bx.clientWidth)||window.innerWidth;}
/* the neighbouring matchup, drawn beside the current one so it slides in with your finger (ids renamed: display only) */
function muGhost(j){
  var pg=document.getElementById('muPage'),S=D.sb;if(!pg||!S||!S.games[j])return null;
  muGhostOff();
  var g=S.games[j],el=document.createElement('div');el.className='mu-page mu-ghost';el.setAttribute('aria-hidden','true');
  el.innerHTML=(muPageHtml(j).replace('<div id="muBody"></div>','<div>'+(MU.tab==='wk'?muWk(g,S):muTonight(g,S))+'</div>')).replace(/ id="/g,' data-gid="');
  pg.parentNode.appendChild(el);MSW.g=el;MSW.gj=j;
  return el;
}
function muGhostOff(){if(MSW.g&&MSW.g.parentNode)MSW.g.parentNode.removeChild(MSW.g);MSW.g=null;MSW.gj=null;}
function muPlace(dx,d,tr){
  var pg=document.getElementById('muPage'),W=muW();if(!pg)return;
  muPill(MU.open-dx/W,tr);                                  /* the dots follow the page, frame for frame */
  pg.style.transform='translate3d('+dx.toFixed(1)+'px,0,0)';
  if(MSW.g)MSW.g.style.transform='translate3d('+(dx+d*W).toFixed(1)+'px,0,0)';
}
/* turn to matchup j: the current page leaves, j arrives (a drag in progress continues from where the finger let go) */
function muGo(j,from){
  var S=D.sb,pg=document.getElementById('muPage');
  if(!S||!S.games[j]||!pg||MSW.busy)return;
  var i=MU.open,bx=pg.closest('.box');
  if(j===i){muBack();return;}
  var d=j>i?1:-1,W=muW();
  if(RM){muGhostOff();muPaint(j);return;}
  MSW.busy=true;
  if(!MSW.g||MSW.gj!==j){muGhost(j);from=0;muPlace(0,d);void pg.offsetWidth;}
  var g=MSW.g,left=W-Math.abs(from||0),dur=Math.round(Math.max(220,Math.min(420,left/W*420)));
  var tr='transform '+dur+'ms cubic-bezier(.25,.9,.3,1)';
  pg.style.transition=tr;g.style.transition=tr;
  muPlace(-d*W,d,tr);
  setTimeout(function(){
    pg.style.transition='none';pg.style.transform='';
    muPaint(j);muGhostOff();
    MSW.busy=false;
    if(bx){var pgs=document.getElementById('muDots'),top=pgs?pgs.offsetTop-80:0;
      if(bx.scrollTop>Math.max(0,top)){try{bx.scrollTo({top:Math.max(0,top),behavior:'smooth'});}catch(x){bx.scrollTop=Math.max(0,top);}}}
  },dur);
}
function muBack(){
  var pg=document.getElementById('muPage');if(!pg)return;
  var g=MSW.g,d=MSW.gd||1,tr='transform .45s var(--spring)';
  pg.style.transition=tr;if(g)g.style.transition=tr;
  muPlace(0,d,tr);
  setTimeout(function(){if(!MSW.on&&!MSW.busy)muGhostOff();pg.style.transition='';},460);
}
function muSwipe(bx){
  if(bx._msw)return;bx._msw=1;
  function page(){return document.getElementById('muPage');}
  bx.addEventListener('touchstart',function(e){
    MSW.on=false;MSW.ax=0;
    if(e.touches.length!==1||MSW.busy||!page()||bx._vdrag||bx._shl)return;     /* a player is open on top */
    var t=e.target;
    if(t.closest&&t.closest('.mu-dd,input,select,textarea'))return;
    if(muScrollsX(t,bx))return;
    MSW.on=true;MSW.x0=e.touches[0].clientX;MSW.y0=e.touches[0].clientY;MSW.dx=0;MSW.t=[[MSW.x0,performance.now()]];
  },{passive:true});
  bx.addEventListener('touchmove',function(e){
    if(!MSW.on||e.touches.length!==1)return;
    var x=e.touches[0].clientX,dx=x-MSW.x0,dy=e.touches[0].clientY-MSW.y0;
    if(!MSW.ax){
      if(Math.abs(dx)<8&&Math.abs(dy)<8)return;
      if(bx._vdrag||Math.abs(dx)<=Math.abs(dy)*1.2){MSW.on=false;return;}         /* scrolling or pulling the sheet down */
      MSW.ax=1;bx._swx=true;MSW.x0=x-(dx>0?8:-8);dx=x-MSW.x0;
      if(MU.dd){MU.dd=false;muBody();}
    }
    if(e.cancelable)e.preventDefault();
    MSW.dx=dx;MSW.t.push([x,performance.now()]);if(MSW.t.length>5)MSW.t.shift();
    var pg=page();if(!pg)return;
    var n=D.sb.games.length,i=MU.open,W=muW(),d=dx<0?1:-1,j=i+d;
    pg.style.transition='none';
    if(j<0||j>=n){muGhostOff();muPlace(muRub(dx,W),d);return;}                   /* first or last: just stretch */
    if(!MSW.g||MSW.gj!==j)muGhost(j);
    MSW.gd=d;MSW.g.style.transition='none';
    muPlace(dx,d);
  },{passive:false});
  function end(){
    if(!MSW.on)return;MSW.on=false;
    if(!MSW.ax)return;
    bx._swx=false;MSW.ax=0;
    if(!page())return;
    var a=MSW.t[0],b=MSW.t[MSW.t.length-1],v=(a&&b&&b[1]>a[1])?(b[0]-a[0])/(b[1]-a[1]):0;
    var dx=MSW.dx,W=muW(),n=D.sb.games.length,i=MU.open,j=i+(dx<0?1:-1);
    var go=Math.abs(dx)>W*0.25||(Math.abs(v)>0.3&&Math.abs(dx)>20&&(v>0)===(dx>0));
    if(go&&j>=0&&j<n)muGo(j,dx);else muBack();
  }
  bx.addEventListener('touchend',end);bx.addEventListener('touchcancel',end);
}
document.addEventListener('keydown',function(e){
  if(!SH.open||!document.getElementById('muPage')||shlBox())return;
  var a=document.activeElement;if(a&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))return;
  var S=D.sb,j=MU.open+(e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0);
  if(j!==MU.open&&S&&S.games[j]){e.preventDefault();muGo(j);}
});
/* the Today scoreboard is a role=button section: Enter or Space opens it too */
document.addEventListener('keydown',function(e){
  var t=e.target;if((e.key==='Enter'||e.key===' ')&&t&&t.matches&&t.matches('.sb.tap[data-mu]')){e.preventDefault();muOpen(+t.getAttribute('data-mu'));}
});
document.addEventListener('click',function(e){
  var t=e.target;if(!t||!t.closest)return;
  var nb=t.closest('.mu-nb');if(nb){muBd(nb);return;}
  var pd=t.closest('[data-mupg]');if(pd){muGo(+pd.getAttribute('data-mupg'));return;}
  if(t.closest('[data-shback]')){shlPop('r');return;}
  var mp=t.closest('[data-mpl]');if(mp){if(!mp.closest('.mu-ghost'))muPlayer(mp.getAttribute('data-mpl'));return;}
  var gb=t.closest('[data-gbd]');if(gb){gmBdTap(gb.getAttribute('data-gbd'),gb);return;}
  var gp=t.closest('[data-gp]');if(gp){gmPlayer(gp.getAttribute('data-gp'));return;}
  var gm=t.closest('[data-gm]');if(gm){gmOpen(gm.getAttribute('data-gm'));return;}
  var a=t.closest('[data-mu]');if(a){muOpen(+a.getAttribute('data-mu'));return;}
  var b=t.closest('[data-mut]');if(b){var nt=b.getAttribute('data-mut'),ch=nt!==MU.tab;MU.tab=nt;MU.dd=false;muBody();if(ch)swIn(document.getElementById('muBody'));return;}
  var d=t.closest('[data-mud]');
  if(d){
    var S=D.sb,v=d.getAttribute('data-mud');
    if(v==='tg')MU.dd=!MU.dd;
    else if(S&&!d.disabled){var k=+v;MU.day=(k===Math.min(S.today,S.dates.length-1))?null:k;MU.dd=false;}
    muBody();return;
  }
  if(MU.dd&&document.getElementById('muBody')&&!t.closest('.mu-dd')){MU.dd=false;muBody();}      /* a tap anywhere else closes the picker */
});

/* ---------- Auto-update: the open app takes in new data or new app code when it's live ----------
   Since 2026-12-17 new data goes into the open page with no reload (updSwap, below updSheet), and new app code waits
   for your next return to the app (UPD.cw), where its reload hides in the app coming back. The notes below are about
   that reload. */
/* The published app has window.FH_CODE (see site_builder.LOADER). It asks version.json every 15 s while open and whenever it
   comes back to the screen.
   - New data and new app code go in right away, even mid-task (user, 2026-12-16: "i am fine updating mid task i just was
     wondering if they could update during the task seemlessly ... this goes for any page"). It only waits out a finger on
     the screen, an open keyboard or picker, and "Do it in ESPN".
   - The page you were on comes back exactly: tab, scroll, open sheet (and a player card pushed over it), every field,
     switch and checkbox, Trade lab and Swap lab picks, segments and open drop-downs (updSnap / updRestore).
   - Never while the app is in the background (2026-11-28): iOS freezes a hidden page soon after you leave, and a reload
     cut off halfway left an empty shell with only the footer. The loader's watchdog (site_builder.LOADER) is the backstop.
   Before reloading it fetches what the new page needs (data.json, or the new app files), so the reload itself is instant,
   and it keeps your tab, scroll and open sections. */
var UPD={t:0,busy:false,want:null,cw:null,tm:null,vis:Date.now(),going:false,down:0,pc:null};   /* want = data to put in, cw = new app code waiting for your return */
function updQuiet(){
  if(document.hidden)return false;   /* never reload in the background: iOS can freeze it halfway and leave an empty page (2026-11-28) */
  if(UPD.down||Date.now()-UPD.t<1500)return false;           /* a finger on the screen, or a scroll still gliding */
  var a=document.activeElement;if(a&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))return false;   /* the keyboard or a picker is up */
  var ew=document.getElementById('ew');if(ew&&ew.classList.contains('open'))return false;        /* mid "Do it in ESPN" */
  if(SH.closing_busy||(typeof TR!=='undefined'&&TR.open)||(typeof WM!=='undefined'&&WM.open))return false;
  return true;
}
function updPrep(w){                                          /* fetch what the new page needs, so the reload shows it at once */
  w=w||UPD.want;var keep=function(txt){if(txt){try{sessionStorage.setItem('fh_pre',txt);}catch(e){}}};
  if(w.k==='data'&&UPD.txt){keep(UPD.txt);return Promise.resolve();}   /* the loader already brought it (FHFresh) */
  if(w.k==='data')return fetch('data.json?t='+Date.now(),{cache:'no-store'}).then(function(r){return r.ok?r.text():null;}).then(keep).catch(function(){});
  var c=w.v.slice(1);
  if(NATIVE)return RYFT.live.fetch(c).catch(function(){});   /* the iPhone app keeps the newest app files itself (ryft.js) */
  /* the new page too, so the service worker's copy (what opens the app instantly) names the new app files */
  return Promise.all(['js','css'].map(function(x){return fetch('app.'+c+'.'+x).catch(function(){});}).concat([fetch('./',{cache:'no-store'}).catch(function(){})])).catch(function(){});
}
function updApply(){
  if(!UPD.want||UPD.going)return;
  clearTimeout(UPD.tm);
  if(!updQuiet()){UPD.tm=setTimeout(updApply,UPD.want.k==='data'?600:3000);return;}
  if(UPD.want.k==='data'){updData();return;}
  UPD.going=true;
  var pr=UPD.want.pre?Promise.resolve():updPrep();
  var done=false,go=function(){
    if(done)return;done=true;
    if(!updQuiet()){UPD.going=false;try{sessionStorage.removeItem('fh_pre');}catch(e){}UPD.cw=UPD.want;UPD.want=null;return;}   /* you touched it meanwhile: wait for your next return */
    var snap={};try{snap=updSnap();}catch(e){}
    try{var el=document.getElementById('data');sessionStorage.setItem('fh_pre',UPD.txt||UPD.raw||(el&&el.textContent));}catch(e){}   /* the newest data this page has */
    try{sessionStorage.setItem('fh_upd',JSON.stringify({k:UPD.want.k,v:UPD.want.v,y:window.pageYOffset||0,pw:updPw(),s:snap}));}catch(e){}
    location.reload();
  };
  pr.then(go,go);setTimeout(go,6000);
}
function updCheck(){
  if(UPD.busy||UPD.going||!window.FH_CODE)return;            /* the one-file test page has nothing to check */
  UPD.busy=true;
  fetch('version.json?t='+Date.now(),{cache:'no-store'}).then(function(r){return r.ok?r.json():null;}).then(function(v){
    UPD.busy=false;if(!v)return;
    var tried=null;try{tried=sessionStorage.getItem('fh_tried');}catch(e){}
    if(v.code&&v.code!==window.FH_CODE&&'c'+v.code!==tried&&!(UPD.cw&&UPD.cw.v==='c'+v.code)){   /* never loop on the same update */
      UPD.cw={k:'code',v:'c'+v.code};updPrep(UPD.cw);}          /* fetched now, so the reload on your return is instant */
    if(v.data&&D.v&&v.data>D.v&&!UPD.want){UPD.want={k:'data',v:'d'+v.data};updApply();}
  }).catch(function(){UPD.busy=false;});
}
/* Instant open (site_builder.LOADER): the app may have been drawn from the phone's last copy of the data. When the newest
   arrives and differs, the loader hands it here. Another team's data (a switch, or someone else signed in) goes in at
   once; otherwise it goes in like any new data (right after opening, once the screen is still for 4 s, keeping tab and
   scroll), with no network needed for the reload. */
function updFresh(txt){
  var j=null;try{j=JSON.parse(txt);}catch(e){return;}
  if(!j||(j.v&&D.v&&j.v===D.v))return;
  UPD.txt=txt;
  if(j.me!==D.me||j.league!==D.league){try{sessionStorage.setItem('fh_pre',txt);}catch(e){}location.reload();return;}
  if(UPD.going)return;                                        /* a code reload is under way, and carries UPD.txt */
  UPD.want={k:'data',v:'d'+(j.v||Date.now())};UPD.vis=Date.now();updApply();
}
window.FHFresh=function(txt){setTimeout(function(){updFresh(txt);},0);};
if(window.FH_FRESH)window.FHFresh(window.FH_FRESH);
/* the phone's copies of the page and data belong to whoever is signed in: drop them on sign out or a team switch */
function updForget(){
  var u=[new URL('data.json',location.href).href,new URL('./',location.href).href];
  try{if(!window.caches)return Promise.resolve();
    return caches.keys().then(function(ks){return Promise.all(ks.map(function(k){return caches.open(k).then(function(c){return Promise.all(u.map(function(x){return c.delete(x);}));});}));}).catch(function(){});
  }catch(e){return Promise.resolve();}
}
/* the Refresh and Keep buttons: their update was asked for, so put it in now (still keeping tab and scroll) */
window.FHUpdateNow=function(){if(UPD.cw&&!UPD.going&&!UPD.want){UPD.want=UPD.cw;UPD.cw=null;updApply();return;}   /* you asked: new app code goes in too */
  UPD.vis=Date.now();UPD.t=0;try{sessionStorage.removeItem('fh_tried');}catch(e){}UPD.want=null;UPD.busy=false;updCheck();};
/* after a swap-in: "Up to date" plus the one thing that moved, your win chance, when it did (2026-12-16) */
function updPw(){var b=document.querySelector('#s-today-main .sb .wp-bar[data-pw]');return b?+b.getAttribute('data-pw'):null;}   /* the number on Today's scoreboard, so it always matches */
function updToast(s){
  if(s.k==='code'){kpToast('Ryft was just updated',{ic:'spark'});return;}
  var a=s.pw,b=updPw();
  kpToast('Up to date',{sub:a!=null&&b!=null&&a!==b?'Win chance '+a+'% \u2192 '+b+'%':b!=null?'Still '+b+'% to win':'Latest from '+pfN()});
}
function updStart(){
  ['pointerdown','touchstart','keydown','scroll'].forEach(function(ev){document.addEventListener(ev,function(){UPD.t=Date.now();},{passive:true,capture:true});});
  document.addEventListener('pointerdown',function(){UPD.down=1;},{passive:true,capture:true});
  ['pointerup','pointercancel','touchend','touchcancel'].forEach(function(ev){document.addEventListener(ev,function(){UPD.down=0;UPD.t=Date.now();},{passive:true,capture:true});});
  try{if('scrollRestoration' in history)history.scrollRestoration='manual';}catch(e){}   /* our own restore only: iOS's own one lands late and elsewhere */
  document.addEventListener('visibilitychange',function(){
    if(document.hidden){UPD.hid=Date.now();return;}
    UPD.vis=Date.now();UPD.down=0;
    if(UPD.cw&&!UPD.going&&!UPD.want){UPD.want=UPD.cw;UPD.want.pre=1;UPD.cw=null;clearTimeout(UPD.tm);updApply();return;}   /* you just came back: new app code goes in now, already fetched */
    updCheck();if(UPD.want&&!UPD.going){clearTimeout(UPD.tm);UPD.tm=setTimeout(updApply,600);}
  });
  setInterval(function(){if(!document.hidden)updCheck();},15000);
  setTimeout(updCheck,3000);
  var s=null;try{s=JSON.parse(sessionStorage.getItem('fh_upd')||'null');sessionStorage.removeItem('fh_upd');if(s)sessionStorage.setItem('fh_tried',s.v);}catch(e){}
  if(!s)return;
  if(s.s)bootSafe(function(){updRestore(s.s);},'updRestore');
  if(s.y){var t0=UPD.t;window.scrollTo(0,s.y);
    [16,120,300,600,1000].forEach(function(ms){setTimeout(function(){if(UPD.t===t0&&!SH.open&&Math.abs((window.pageYOffset||0)-s.y)>2)window.scrollTo(0,s.y);},ms);});}
  if(s.s&&s.s.sh)bootSafe(function(){updSheet(s.s.sh);},'updSheet');   /* after the page scroll: an open sheet holds the page still */
  updToast(s);
}
/* ---------- Keep your place across an update reload (user, 2026-12-16, Trade lab picks lost mid-trade) ----------
   updSnap() writes down everything you set on the page just before the reload; updRestore() puts it back on the new page,
   with no motion, before the first paint you see:
   - the state of each screen's filters (Roster, Players, Streams, Rankings, Trade finder, Swap lab picks), then those
     screens are redrawn from it;
   - every field, switch, checkbox and picker on the page (Trade lab team and both pick lists included), by its id, or by
     the id of the nearest box around it plus its value or place; a restored one fires its own change so the screen reacts;
   - Trade lab's Give/Get segment and every open drop-down;
   - the open sheet: matchup (page, tab, day), game page, Settings or a player card, plus a player card pushed over it,
     and how far the sheet was scrolled. */
var UPD_ST={R:function(){return R;},FA:function(){return FA;},ST:function(){return ST;},RKV:function(){return RKV;},TF:function(){return TF;},WI:function(){return WI;}};
function updKey(el){
  if(el.id)return '#'+el.id;
  var p=el.parentElement;while(p&&!p.id)p=p.parentElement;if(!p)return null;
  var ty=el.tagName==='INPUT'?(el.type||'text').toLowerCase():el.tagName.toLowerCase();
  if((ty==='checkbox'||ty==='radio')&&el.value&&el.value!=='on')return '#'+p.id+'|'+ty+'|'+(el.name||'')+'|'+el.value;
  var same=[].filter.call(p.querySelectorAll(el.tagName),function(x){return !x.id&&(x.type||'')===(el.type||'');});
  return '#'+p.id+'|'+ty+'|@'+same.indexOf(el);
}
function updFind(k){
  if(k.indexOf('|')<0)return document.getElementById(k.slice(1));
  var q=k.split('|'),p=document.getElementById(q[0].slice(1));if(!p||p.closest('#modal'))return null;
  if(q[2]&&q[2].charAt(0)==='@'){var ty=q[1],i=+q[2].slice(1),tag=(ty==='select'||ty==='textarea')?ty:'input';
    var same=[].filter.call(p.querySelectorAll(tag),function(x){return !x.id&&(x.type||tag)===(tag==='input'?ty:x.type);});return same[i]||null;}
  return [].filter.call(p.querySelectorAll('input'),function(x){return (x.type||'')===q[1]&&(x.name||'')===q[2]&&x.value===q[3];})[0]||null;
}
function updSnap(){
  var o={st:{},f:[],dt:[]};
  Object.keys(UPD_ST).forEach(function(n){var v=UPD_ST[n](),c={};if(!v)return;
    Object.keys(v).forEach(function(k){var x=v[k];if(x==null||/^(string|number|boolean)$/.test(typeof x))c[k]=x;});o.st[n]=c;});
  var wrap=document.querySelector('.wrap')||document.body;
  [].forEach.call(wrap.querySelectorAll('input,select,textarea'),function(el){
    if(el.closest('#modal')||el.classList.contains('cbq')||/^(password|hidden|file|button|submit)$/.test(el.type))return;
    var k=updKey(el);if(!k)return;
    if(el.type==='checkbox'||el.type==='radio'){if(el.checked!==el.defaultChecked)o.f.push([k,el.checked?1:0]);}
    else if(el.tagName==='SELECT'){var d=[].filter.call(el.options,function(x){return x.defaultSelected;})[0]||el.options[0];if(!d||el.value!==d.value)o.f.push([k,el.value]);}
    else if(el.value!==el.defaultValue)o.f.push([k,el.value]);
  });
  [].forEach.call(wrap.querySelectorAll('details'),function(d,i){var k=d.parentElement;while(k&&!k.id)k=k.parentElement;
    if(d.open&&k)o.dt.push([k.id,[].indexOf.call(k.querySelectorAll('details'),d)]);});
  var gl=document.getElementById('getList');if(gl&&!gl.hidden)o.tls='get';
  var m=document.getElementById('modal'),bx=m&&m.querySelector('.box');
  if(SH.open&&bx&&!m.classList.contains('fading')){
    var has=function(id){return bx.querySelector('#'+id+',[data-shid="'+id+'"]');},sh=null;
    if(has('muPage'))sh={k:'mu',i:MU.open,t:MU.tab,d:MU.day};
    else if(has('gmBody'))sh={k:'gm',id:GM.id};
    else if(bx.classList.contains('st-box'))sh={k:'cfg',p:[].map.call(bx.querySelectorAll('.shl[data-cfg]'),function(l){return l.getAttribute('data-cfg');})};
    else if(UPD.pc!=null&&bx.querySelector('.pcseg'))sh={k:'p',id:UPD.pc};
    if(sh){sh.y=bx.scrollTop;if(bx._shl&&UPD.pc!=null&&sh.k!=='p'&&bx._shl.L.querySelector('.pcseg'))sh.top=UPD.pc;o.sh=sh;}
  }
  return o;
}
function updRestore(o){
  var redraw={R:'rosterRender',FA:'faRender',ST:'streamsRender',WI:'streamsRender',RKV:'rkvRender',TF:'finderRender'},run={};
  Object.keys(o.st||{}).forEach(function(n){var v=UPD_ST[n]&&UPD_ST[n](),c=o.st[n];if(!v)return;
    var ch=false;Object.keys(c).forEach(function(k){if(v[k]!==c[k]){v[k]=c[k];ch=true;}});if(ch)run[redraw[n]]=1;});
  if(run.finderRender||TF.mode==='t'){delete run.finderRender;bootSafe(function(){tfMode(TF.mode);},'updTF');}
  var fn={rosterRender:rosterRender,faRender:faRender,streamsRender:streamsRender,rkvRender:rkvRender,finderRender:finderRender};
  Object.keys(run).forEach(function(k){if(fn[k])bootSafe(fn[k],'upd '+k);});
  (o.f||[]).forEach(function(x){var el=updFind(x[0]);if(!el)return;   /* one at a time: a restored team pick redraws the list the next ones live in */
    var ev='change';
    if(el.type==='checkbox'||el.type==='radio'){if(el.checked===!!x[1])return;el.checked=!!x[1];}
    else{if(el.value===x[1])return;el.value=x[1];if(el.value!==x[1])return;if(el.tagName!=='SELECT')ev='input';}
    try{el.dispatchEvent(new Event(ev,{bubbles:true}));if(ev==='input'&&el.tagName!=='SELECT')el.dispatchEvent(new Event('change',{bubbles:true}));}catch(e){}
  });
  if(o.tls==='get'){var seg=document.getElementById('tlSeg'),gi=document.getElementById('giveList'),ge=document.getElementById('getList');
    if(seg&&gi&&ge){seg.classList.add('two');$$('button',seg).forEach(function(b){b.classList.toggle('on',b.getAttribute('data-tls')==='get');});gi.hidden=true;ge.hidden=false;}}
  (o.dt||[]).forEach(function(x){var k=document.getElementById(x[0]),d=k&&k.querySelectorAll('details')[x[1]];if(d&&!d.open)d.open=true;});
}
function updSheet(sh){
  var rm=RM;RM=true;                                           /* the sheet is simply there, as you left it: no slide-up */
  try{
    if(sh.k==='mu'&&D.sb&&D.sb.games&&D.sb.games[sh.i]){muOpen(sh.i);if(sh.t!==MU.tab||sh.d!=null){MU.tab=sh.t||'tn';MU.day=sh.d;muBody();}}
    else if(sh.k==='gm'&&sh.id)gmOpen(sh.id);
    else if(sh.k==='cfg'){cfgOpen();(sh.p||[]).forEach(function(k){cfgGo(k);});}
    else if(sh.k==='p'&&ALL[sh.id])modal(ALL[sh.id]);
    var bx=document.querySelector('#modal .box');if(bx&&sh.y)bx.scrollTop=sh.y;
    if(sh.top!=null&&ALL[sh.top]&&SH.open)modal(ALL[sh.top]);
  }finally{RM=rm;}
}

/* ---------- New data goes in place, with no reload (user, 2026-12-17: two updates in the Trade lab "brought me down to
   the bottom of my screen and froze for like 20 seconds... make these updates seemless") ----------
   A data update used to reload the whole app. Now the open page takes the new data in one step: every screen is redrawn
   from it under you, your picks, fields, filters and open drop-downs are put back (updSnap / updRestore), the scroll stays
   where it was and an open matchup sheet redraws in place. Nothing reloads, nothing flashes. New app code (rarer) still
   needs a reload, so it waits for your next return to the app, where the reload hides in the app coming back.
   If anything goes wrong while swapping, the old reload path takes over (it keeps your place too). */
function updData(txt){
  var w=UPD.want,go=function(t){
    if(!t)return;
    if(!updQuiet()){UPD.txt=t;clearTimeout(UPD.tm);UPD.tm=setTimeout(function(){updData(t);},600);return;}
    var ok=false;try{ok=updSwap(t);}catch(e){(window.FH_ERRS=window.FH_ERRS||[]).push('updSwap: '+(e&&e.message||e));}
    UPD.txt=null;
    if(w&&w.k==='data'&&UPD.want===w)UPD.want=null;
    if(!ok){try{sessionStorage.setItem('fh_pre',t);sessionStorage.setItem('fh_upd',JSON.stringify({k:'data',v:'d'+Date.now(),y:window.pageYOffset||0,s:updSnap()}));}catch(e){}location.reload();}
  };
  if(txt)return go(txt);
  if(UPD.txt)return go(UPD.txt);
  UPD.busy=true;
  fetch('data.json?t='+Date.now(),{cache:'no-store'}).then(function(r){return r.ok?r.text():null;}).then(function(t){UPD.busy=false;if(t)go(t);else if(UPD.want===w)UPD.want=null;},function(){UPD.busy=false;if(UPD.want===w)UPD.want=null;});
}
function updSwap(txt){
  var j=JSON.parse(txt);if(!j||!j.mine||!j.teams)return false;
  if(D.v&&j.v&&j.v<=D.v)return true;                          /* already have it (or newer) */
  if(j.me!==D.me||j.league!==D.league)return false;            /* another team: a clean start */
  var y=window.pageYOffset||0,snap=updSnap(),pw=updPw(),pv=D.pool&&D.pool.v,gv=D.gl&&D.gl.v,sel=$('#tradeTeam'),tv=sel&&sel.value,tp=$('#tfTeamPick');
  D=j;allBuild();worstBuild();UPD.raw=txt;
  if(PS.pool&&pv===(D.pool&&D.pool.v))PS.pool.forEach(function(p){if(!ALL[p.id])ALL[p.id]=p;});else{PS.pool=null;PS.pp=null;}
  if(gv!==(D.gl&&D.gl.v)){GLG.d=null;GLG.p=null;}
  BC={};BCP={};BCR={};TFC={};TFJ={};NEEDC=null;WL_C=null;PS.ix=null;setTimeout(function(){bootSafe(tfWarm,'tfWarm');},2500);   /* trade answers ready before anyone asks */
  LK.sync();
  $('#title').textContent=D.me;
  $('#sub').textContent=D.league+' \u00b7 record '+D.rec+' \u00b7 updated '+D.updated+LK.age();
  if(sel){sel.innerHTML=D.teams.filter(function(t){return !t.me;}).map(function(t){return '<option value="'+t.id+'">'+esc(t.name)+'</option>';}).join('');if(tv)sel.value=tv;}
  $('#giveList').innerHTML=listHtml(D.mine);
  if(tp)bootSafe(tfPickOpts,'swap tfPickOpts');
  [['overview',overview],['rosterRender',rosterRender],['faRender',faRender],['tradeTeam',tradeTeam],['blockRender',blockRender],['finderRender',finderRender],
   ['leagueRender',leagueRender],['plannerRender',plannerRender],['gameplanRender',gameplanRender],['streamsRender',streamsRender],['rkvRender',rkvRender]]
    .forEach(function(x){bootSafe(x[1],'swap '+x[0]);});
  var tl=0;snap.f=(snap.f||[]).filter(function(x){            /* Trade lab picks go back quietly, then one redraw instead of one per pick */
    if(!/^#(giveList|getList)\|/.test(x[0]))return true;var el=updFind(x[0]);if(el&&el.type==='checkbox'){el.checked=!!x[1];tl=1;}return false;});
  if(tl)bootSafe(runTrade,'swap runTrade');
  bootSafe(function(){updRestore(snap);},'swap updRestore');
  bootSafe(uiLayout,'swap uiLayout');bootSafe(LK.bar,'swap lockbar');
  if(PS.q)bootSafe(psRender,'swap psRender');
  if(SH.open&&document.getElementById('muPage')&&D.sb&&D.sb.games&&D.sb.games[MU.open])bootSafe(muBody,'swap muBody');
  if(Math.abs((window.pageYOffset||0)-y)>1)window.scrollTo(0,y);
  updToast({k:'data',pw:pw});
  return true;
}

/* ---------- Live repaint without rebuilding (2026-11-25) ----------
   Live scores, points and the game page used to be redrawn with innerHTML every refresh: every tile, logo and bar was thrown
   away and rebuilt (a flash, a tap in progress lost, bars replaying their entrance, scroll positions reset). uiMorph(el, html)
   patches the page in place instead: text and attributes that changed are changed, keyed children (data-k) keep their
   element and slide to a new place when the order changes (data-flip), new pieces fade in, and pictures (headshots, logos)
   are never touched unless the picture itself changed. A split bar whose value moved slides from where it was. */
var MO_NOFLIP=0;   /* set while an expand engine (xpRun) moves the rows instead */
function moAtom(n){return n.nodeType===1&&(n.tagName==='PICTURE'||n.classList.contains('av'));}
function moKey(n){var i=n.querySelector('img');return i?((i._os!=null?i._os:i.getAttribute('src'))||''):'';}
function moBar(o,st){
  var a=/--w:\s*([\d.]+)%/.exec(o.getAttribute('style')||''),b=/--w:\s*([\d.]+)%/.exec(st||'');
  if(!a||!b||RM)return;var d=+b[1]-+a[1];if(Math.abs(d)<.3||!o.animate)return;
  [].forEach.call(o.children,function(i){i.animate([{transform:'translate3d('+(-d)+'%,0,0)'},{transform:'translate3d(0,0,0)'}],{duration:700,easing:'cubic-bezier(.32,.72,0,1)'});});
}
function moAttrs(o,n){
  var i,a;
  for(i=o.attributes.length-1;i>=0;i--){a=o.attributes[i];if(!n.hasAttribute(a.name))o.removeAttribute(a.name);}
  for(i=0;i<n.attributes.length;i++){
    a=n.attributes[i];
    if(o.getAttribute(a.name)!==a.value){if(a.name==='style'&&o.classList.contains('wp-bar'))moBar(o,a.value);o.setAttribute(a.name,a.value);}
  }
}
function moNode(o,n){
  if(o.nodeType!==1){if(o.nodeValue!==n.nodeValue)o.nodeValue=n.nodeValue;return;}
  /* a picture whose file fell back (avErr / lgErr) keeps its fallback: same picture = leave it alone, including the
     .nf class that shows initials (2026-12-06: a repaint used to reset it to the file that had failed, and it went blank) */
  var nf=moAtom(o)&&o.classList.contains('nf');
  moAttrs(o,n);
  if(moAtom(o)){var k=moKey(n);if(o._ak==null)o._ak=moKey(o);if(k!==o._ak){o._ak=k;o.innerHTML=n.innerHTML;}else if(nf)o.classList.add('nf');return;}
  moKids(o,n);
}
function moMark(x){if(x.nodeType!==1)return;if(moAtom(x))x._ak=moKey(x);[].forEach.call(x.querySelectorAll('picture,.av'),function(a){a._ak=moKey(a);});}
function moKids(o,n){
  var ou=[],map={},c,k,had=o.firstChild!=null,flip=!MO_NOFLIP&&o.hasAttribute&&o.hasAttribute('data-flip'),r0={};
  for(c=o.firstChild;c;c=c.nextSibling){k=c.nodeType===1?c.getAttribute('data-k'):null;if(k)map[k]=c;else ou.push(c);}
  if(flip)for(k in map)r0[k]=map[k].getBoundingClientRect().top;
  var ui=0,prev=null,made=[];
  [].slice.call(n.childNodes).forEach(function(x){
    var key=x.nodeType===1?x.getAttribute('data-k'):null,m=null;
    if(key){m=map[key]||null;delete map[key];}
    else{var c2=ou[ui];if(c2&&c2.nodeType===x.nodeType&&(x.nodeType!==1||c2.tagName===x.tagName)){m=c2;ui++;}}
    if(m)moNode(m,x);else{m=x;made.push(x);}
    var want=prev?prev.nextSibling:o.firstChild;
    if(m!==want)o.insertBefore(m,want);
    prev=m;
  });
  for(k in map)o.removeChild(map[k]);
  for(;ui<ou.length;ui++)o.removeChild(ou[ui]);
  made.forEach(function(x){moMark(x);if(had&&x.nodeType===1&&!RM)x.classList.add('mo-in');});
  if(flip&&!RM&&o.animate)for(k in r0){
    var e=o.querySelector(':scope>[data-k="'+k+'"]');if(!e)continue;
    var d=r0[k]-e.getBoundingClientRect().top;
    if(Math.abs(d)>1)e.animate([{transform:'translate3d(0,'+d+'px,0)'},{transform:'translate3d(0,0,0)'}],{duration:480,easing:'cubic-bezier(.32,.72,0,1)'});
  }
}
function uiMorph(el,html){
  if(!el)return;
  if(el._h===html)return;el._h=html;
  var t=document.createElement('template');t.innerHTML=html;
  moKids(el,t.content);
}

/* ---------- Live score roll-up (2026-12-16, Jack approved: "matchup numbers tick up like a scoreboard when points land,
   instead of jumping") ----------
   rlSet(el, text) changes a score in place. Each digit that changes rolls like a scoreboard drum: a strip of the digits in
   between slides up (down for a correction) inside a softly masked window, one transform per digit, all digits together.
   Digits that stay put don't move. When the roll ends the number goes back to plain text. Reduced motion, a hidden page or
   a first value just set it. Used by every live team score: Today's scoreboard, the matchup sheet and League > Matchups. */
var RL_DUR=380,RL_MAX=460,RL_EASE='cubic-bezier(.16,1,.3,1)';   /* every number roll-in and count-up in the app uses this timing */
var RL_DIG='0123456789',RL_BL=' ';      /* a figure space: the empty place a new leading digit rolls in from */
function rlPad(s,n){while(s.length<n)s=RL_BL+s;return s;}
function rlSet(el,txt){
  if(!el)return;txt=String(txt);
  var cur=el.querySelector('.rl-c')?el._rl:el.textContent;el._cuStop=1;el._rl=txt;
  if(cur===txt)return;
  clearTimeout(el._rlT);
  var a0=parseFloat(cur),b0=parseFloat(txt);
  if(RM||!el.animate||document.hidden||isNaN(a0)||isNaN(b0)){el.textContent=txt;return;}
  var up=b0>a0,n=Math.max(cur.length,txt.length),a=rlPad(cur,n),b=rlPad(txt,n),runs=[],h='',long=0;
  for(var i=0;i<n;i++){
    var o=a.charAt(i),c=b.charAt(i),io=RL_DIG.indexOf(o),ic=RL_DIG.indexOf(c);
    if(o===c||(io<0&&o!==RL_BL)||(ic<0&&c!==RL_BL)){h+='<span class="rl-c">'+esc(c)+'</span>';continue;}
    var seq=[o];
    if(io>=0&&ic>=0){var d=io,st=up?1:9;while(d!==ic){d=(d+st)%10;seq.push(RL_DIG.charAt(d));}}
    else seq.push(c);
    if(!up)seq.reverse();                    /* rolling down: the new digit sits on top and slides into view */
    long=Math.max(long,seq.length);
    runs.push(seq.length);
    h+='<span class="rl-c rl-m"><span class="rl-s">'+seq.map(function(x){return '<span>'+esc(x)+'</span>';}).join('')+'</span></span>';
  }
  el.innerHTML=h;
  /* quick and crisp (Jack, 2026-12-19: the roll "takes a while" and the number "compresses" when it settles): about 400 ms
     with a strong ease-out, a touch longer only for a long run of digits. The host is set in tabular figures with no
     kerning (.rl-n in app.css), so every digit column is the same width during the roll and after it: nothing shifts. */
  var dur=Math.min(RL_MAX,RL_DUR+long*8),k=0;
  [].forEach.call(el.querySelectorAll('.rl-s'),function(s){
    var len=runs[k++],end='translate3d(0,'+(-(len-1)/len*100)+'%,0)',beg='translate3d(0,0,0)';
    s.animate(up?[{transform:beg},{transform:end}]:[{transform:end},{transform:beg}],{duration:dur,easing:RL_EASE,fill:'forwards'});
  });
  el._rlT=setTimeout(function(){if(el._rl===txt)el.textContent=txt;},dur+40);
}

/* ---------- Goal flash (2026-12-16, Jack approved: "a quick glow in the team's color on the matchup card when one of your
   players scores") ----------
   After each live refresh the goals of your starters are compared with the last refresh. A new goal glows your side of
   your matchup card in your team's color (you are always the left side) and the card's top line briefly reads
   "Goal · Kucherov". Only goals seen while the app is open: the first refresh just takes note, so opening the app never
   replays goals from earlier. It shows on whichever of your matchup cards is on screen (the open matchup sheet, else
   Today's scoreboard). Android also gives one light buzz; iPhone Safari doesn't let a page start a haptic on its own
   (the switch trick in hapAdd needs a real tap), so iPhone gets the glow only. */
var GF={g:null,tm:null};
function gfCheck(){
  if(!LIVE.at||!D.matchup||D.matchup.cats||D.matchup.solo)return [];
  var me=lvStarters(lvMe()),first=!GF.g,hit=[];
  if(first)GF.g={};
  me.forEach(function(p){
    var L=LIVE.pts[p.id];
    if(!L){                                  /* no box score yet: a game still to start counts from 0 */
      if(GF.g[p.id]==null&&!LIVE.ev.some(function(e){return e.st!=='pre'&&lvIn([p],e).length;}))GF.g[p.id]=0;
      return;
    }
    if(L.gk||!L.c)return;
    var g=+L.c.g||0,o=GF.g[p.id];GF.g[p.id]=g;
    if(!first&&o!=null&&g>o)hit.push(p);
  });
  return hit;
}
function gfCard(){
  var mi=muMine(),pg=document.getElementById('muPage');
  if(pg&&SH.open){return MU.open===mi?pg.querySelector('.mu-sb'):null;}
  var el=document.querySelector('section.sb.tap');if(!el||!el.offsetParent)return null;
  var r=el.getBoundingClientRect();return (r.bottom>0&&r.top<(window.innerHeight||800))?el:null;
}
function gfFire(hit){
  if(!hit.length||document.hidden)return;
  var el=gfCard();if(!el)return;
  var nm=lvLast(hit[0].n)+(hit.length>1?' +'+(hit.length-1):'');
  [].forEach.call(el.querySelectorAll('.gf,.gf-l'),function(x){x.remove();});
  var g=document.createElement('i');g.className='gf';g.setAttribute('aria-hidden','true');
  var l=document.createElement('b');l.className='gf-l';l.setAttribute('role','status');l.textContent='Goal · '+nm;
  el.appendChild(g);el.appendChild(l);el.classList.add('gf-on');      /* the pill takes the top line's place for a moment */
  clearTimeout(GF.tm);GF.tm=setTimeout(function(){el.classList.remove('gf-on');},3150);   /* the top line comes back once the pill has gone */
  setTimeout(function(){g.remove();l.remove();},3400);
  hap('ok');
}

/* ---------- Live: tonight's games and roughly how many points your starters have scored so far ----------
   From ESPN's public scoreboard (the NHL's own feed blocks browser apps). It refreshes every 45 s while a game you
   care about is on and the app is open. Points use your league's scoring for goals, assists, shots, hits, blocks,
   penalty minutes, plus/minus, faceoffs, saves, goals against, wins and shutouts, plus power-play and short-handed points
   from the scoring plays. */
var LIVE={ev:[],pts:{},done:{},fin:{},end:{},bx:{},at:0,tm:null,err:0};
var LV_URL='https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/';
var LV_AL={LA:'LAK',NJ:'NJD',SJ:'SJS',TB:'TBL',UTAH:'UTA',WAS:'WSH',MON:'MTL',CLB:'CBJ',CLS:'CBJ',NAS:'NSH',NSH:'NSH',VEG:'VGK',WIN:'WPG'};
/* skater box score columns and the ESPN fantasy stat each one scores as. PIM, +/- and faceoffs were added 2026-12-11 so a
   league that scores them sees them live, not only after the next full update (each counts only if the league gives it points). */
var LV_SK={goals:'13',assists:'14',shotsTotal:'29',hits:'31',blockedShots:'32',penaltyMinutes:'17',plusMinus:'15',faceoffsWon:'23',faceoffsLost:'24'};
var LV_LB={goals:'Goals',assists:'Assists',shotsTotal:'Shots on goal',hits:'Hits',blockedShots:'Blocked shots',penaltyMinutes:'Penalty minutes',plusMinus:'Plus/minus',faceoffsWon:'Faceoffs won',faceoffsLost:'Faceoffs lost'};
/* time on ice from a box score row ("16:56") in seconds; 0 when ESPN leaves it out */
function lvToi(k,st){var i=k.indexOf('timeOnIce');if(i<0)return 0;var m=String(st[i]||'').match(/^(\d+):(\d\d)$/);return m?(+m[1])*60+(+m[2]):0;}
function lvAb(a){a=String(a||'').toUpperCase();return LV_AL[a]||a;}
function lvDay(ms){try{return new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(ms)).replace(/-/g,'');}catch(e){return '';}}
function lvStarters(list){return (list||[]).filter(function(p){return p.slot!=='BN'&&p.slot!=='IR';});}
/* a team's players with today's spots from that team's one lineup for today (muDayMap), like the matchup sheet. Not named lvDay:
   that is the date helper above, and a second function with the same name replaced it (2026-12-01: the scoreboard was
   asked for dates=undefined, so Tonight's game tiles and live points never loaded). */
/* the matchup day a live game belongs to: its own date in New York (the slate's when no game is given), the same day
   Roster calls Today, never the last update's "today" (user, 2026-12-17: Fiala on the bench on the LAK at PIT game page
   but starting on Roster > Lineup Today; updates had stalled since 1 AM, so the update's today was still Wednesday) */
function lvSlDay(e){
  var S=D.sb;if(!S||!S.dates)return null;
  var ev=e||(typeof LIVE!=='undefined'&&LIVE&&LIVE.ev&&LIVE.ev[0]),d=ev&&ev.start?muEtd(ev.start):'',k=d?S.dates.indexOf(d):-1;
  return k>=0?k:rdNow(S);
}
function lvLineup(t,k){
  var S=D.sb;if(!t)return [];
  if(!S||!S.dates)return t.players;
  if(k==null)k=lvSlDay();
  if(!muDayMap(t,S,k))return t.players;
  return muPl(t,S).map(function(p){var sl=muSl(t,p,S,k);return sl===p.slot?p:Object.assign({},p,{slot:sl});}).filter(function(p){return p.slot!=='NA';});
}
function lvOpp(k){var M=D.matchup;if(!M)return [];var t=(D.teams||[]).filter(function(x){return x.id===M.opp_id;})[0];return t?lvLineup(t,k):[];}
function lvW(id){var S=D.scoring||{};return +S[id]||0;}
function lvBox(e,sm){
  lvPPFix(sm);
  var bp=(sm&&sm.boxscore&&sm.boxscore.players)||[];
  if(bp.length)LIVE.bx[e.id]=1;
  bp.forEach(function(t){
    var ab=lvAb(t.team&&t.team.abbreviation),won=(ab===e.h.ab?e.h.w:(ab===e.a.ab?e.a.w:false))&&e.st==='post',gks=[];
    (t.statistics||[]).forEach(function(g){
      var k=g.keys||[];
      (g.athletes||[]).forEach(function(a){
        var id=+(a.athlete&&a.athlete.id),st=a.stats||[];if(!id)return;
        var val=function(n){var i=k.indexOf(n);return i<0?0:(parseFloat(st[i])||0);};
        if(g.name==='goalies'){
          var ga=val('goalsAgainst'),sv=k.indexOf('saves')>=0?val('saves'):Math.max(0,val('shotsAgainst')-ga);
          var o={id:id,ga:ga,sv:sv,f:sv+ga};gks.push(o);
          var gl=[];if(sv&&lvW('6'))gl.push({l:'Saves',n:sv,pts:sv*lvW('6')});if(ga&&lvW('4'))gl.push({l:'Goals against',n:ga,pts:ga*lvW('4')});
          LIVE.pts[id]={p:sv*lvW('6')+ga*lvW('4'),s:sv+' saves, '+ga+' GA',g:e.id,ln:gl,gk:1,c:{ga:ga,sv:sv,sa:sv+ga,toi:lvToi(k,st)}};
        }else{
          var p=0,bits=[],ln=[];
          for(var n in LV_SK){var x=val(n),w=lvW(LV_SK[n]);p+=x*w;if(x&&w)ln.push({l:LV_LB[n],n:x,pts:x*w});if(x&&(n==='goals'||n==='assists'))bits.push(x+(n==='goals'?'G':'A'));}
          var sog=val('shotsTotal');if(sog)bits.push(sog+' SOG');
          LIVE.pts[id]={p:p,s:bits.join(' ')||'no points yet',g:e.id,ln:ln,
            c:{g:val('goals'),a:val('assists'),sog:sog,hit:val('hits'),blk:val('blockedShots'),toi:lvToi(k,st)}};
        }
      });
    });
    if(won&&gks.length){                     /* the win goes to the goalie who faced the most shots */
      gks.sort(function(a,b){return b.f-a.f;});var w=gks[0],L=LIVE.pts[w.id];
      if(L){L.p+=lvW('1')+(w.ga===0?lvW('7'):0);L.s+=w.ga===0?', win, shutout':', win';
        if(lvW('1'))L.ln.push({l:'Win',n:1,pts:lvW('1')});if(w.ga===0&&lvW('7'))L.ln.push({l:'Shutout',n:1,pts:lvW('7')});}
    }else if(e.st==='post'&&gks.length&&lvOT(e)&&lvW('9')){   /* lost in overtime or a shootout: the overtime-loss point */
      gks.sort(function(a,b){return b.f-a.f;});var L2=LIVE.pts[gks[0].id];
      if(L2){L2.p+=lvW('9');L2.s+=', OT loss';L2.ln.push({l:'Overtime loss',n:1,pts:lvW('9')});}
    }
  });
  /* power-play points (2026-11-28: Robertson's 2 PPP were missing on the game page while ESPN counted them). The box score has
     no PPP column, so they come from the scoring plays: every skater credited on a power-play goal gets one. */
  /* short-handed points (stat 39) come from the scoring plays the same way (2026-12-11) */
  [['38',lvPP,'Power-play points'],['39',lvSH,'Short-handed points']].forEach(function(k){
    var wp=lvW(k[0]);
    if(wp)((sm&&sm.plays)||[]).forEach(function(pl){
      if(!pl.scoringPlay||!k[1](pl))return;
      (pl.participants||[]).forEach(function(x){
        if(x.type&&/goalie/i.test(x.type))return;
        var id=+(x.athlete&&x.athlete.id),L=LIVE.pts[id];if(!L||L.gk)return;
        L.p+=wp;var o=L.ln.filter(function(l){return l.l===k[2];})[0];
        if(o){o.n++;o.pts+=wp;}else L.ln.push({l:k[2],n:1,pts:wp});
      });
    });
  });
  if(e.st==='post'&&!LIVE.fin[e.id])LIVE.fin[e.id]=Date.now();
  if(e.st==='post'&&!LIVE.end[e.id]){         /* when the final horn really sounded: ESPN stamps each play with the wall clock */
    var pls=(sm&&sm.plays)||[],wc=0;
    for(var q=pls.length-1;q>=0&&q>=pls.length-5;q--){var t=Date.parse(pls[q].wallclock||'');if(t>wc)wc=t;}
    if(wc>e.start)LIVE.end[e.id]=wc;
  }
}
/* was this scoring play short-handed? (not an empty-net or shootout goal) */
function lvSH(pl){
  var st=pl.strength||{},t=[st.text,st.abbreviation,st.name,pl.type&&pl.type.text,pl.type&&pl.type.abbreviation].join(' ');
  if(String(st.id)==='703')return true;       /* ESPN's strength ids: 701 even, 702 power play, 703 short-handed */
  return /short[- ]?hand|\bshg?\b/i.test(t)||/\(SHG\)|short[- ]handed goal/i.test(pl.text||'');
}
/* did the game go past regulation? (more than 3 period scores, or ESPN's status says OT / SO) */
function lvOT(e){return (e.h.ls||[]).length>3||(e.a.ls||[]).length>3||/\b(OT|SO)\b/i.test(e.det||'');}
/* was this scoring play on the power play? ESPN marks the strength on the play; read it whichever way it is written */
function lvPP(pl){
  var st=pl.strength||{},t=[st.text,st.abbreviation,st.name,pl.type&&pl.type.text,pl.type&&pl.type.abbreviation].join(' ');
  if(String(st.id)==='702'||pl._pp)return true;   /* 2026-12-16: ESPN can send only the id (702), no words */
  if(String(st.id)==='703'||/short/i.test(t))return false;
  return /power[- ]?play|\bppg?\b/i.test(t)||/\(PPG\)|power[- ]play goal/i.test(pl.text||'');
}
/* when ESPN's plays don't say which goals came on the power play, the box score's team count can: a team whose power-play
   goals cover every one of its goals still unmarked gets them all marked (Rantanen at DAL, 2026-12-16: DAL 1 goal, 1 PPG) */
function lvPPFix(sm){
  var pl=((sm&&sm.plays)||[]).filter(function(p){return p.scoringPlay&&!((p.period&&p.period.number)>=5);}),T=(sm&&sm.boxscore&&sm.boxscore.teams)||[];
  T.forEach(function(x){
    var id=String(x.team&&x.team.id),n=null;
    (x.statistics||[]).forEach(function(q){if(/^powerPlayGoals$/.test(q.name||'')||/^(power ?play goals|ppg)$/i.test(q.label||q.displayName||''))n=parseFloat(q.displayValue!=null?q.displayValue:q.value);});
    if(!(n>0))return;
    var mine=pl.filter(function(p){return String(p.team&&p.team.id)===id;}),have=mine.filter(lvPP).length,open=mine.filter(function(p){return !lvPP(p)&&!lvSH(p)&&!p.emptyNet;});
    if(have<n&&open.length&&open.length===n-have)open.forEach(function(p){p._pp=1;});
  });
}
/* a goal's strength as a short tag for the game page's Goals list: PP, SH, EN or PS, nothing at even strength
   (user, 2026-12-16: Rantanen's power-play goal at DAL showed no sign it was on the power play) */
function gmStr(pl){
  var st=pl.strength||{},t=[st.text,st.abbreviation,st.name].join(' ');
  if(lvPP(pl))return ['PP','Power play'];
  if(lvSH(pl))return ['SH','Short-handed'];
  if(pl.emptyNet||/empty[- ]?net/i.test(t)||/empty[- ]net/i.test(pl.text||''))return ['EN','Empty net'];
  if(/penalty[- ]?shot/i.test(t)||/penalty[- ]shot/i.test(pl.text||''))return ['PS','Penalty shot'];
  return null;
}
/* ONE number per player per game, wherever it shows (game page, Tonight tiles, Roster, matchup sheet). While a game is on it is
   our live count from the box score; once ESPN's own total for the day is in (the update after the final horn), ESPN's number
   wins, so the app always ends on exactly what ESPN fantasy shows. Anything ESPN counts that the box score lacks becomes its
   own line, so the breakdown still adds up. Returns null when there is no live entry for this player in a game on the slate. */
/* Was the last update built after this game ended, so ESPN's number is its final one? 2026-12-17: TOR at NJD started at 7 PM
   and ended near 10:30 PM. The old "3 hours after puck drop" guess took a 10:15 PM update, built mid third period before ESPN
   had given Hellebuyck the win, as final: the card showed ESPN's 2.0 with an "Other scoring -4.0" line to make it add up.
   Now: ESPN's own wall clock on the last play (plus 5 minutes for fantasy to catch up), or the moment this app saw the game
   go final, and only without either a cautious 4.5 hours. */
function lvBuiltAfter(e){
  var b=(D.clock&&D.clock.built)||0,f=LIVE.fin[e.id],end=LIVE.end[e.id];
  if(f&&b>f)return true;
  return end?b>end+5*60e3:b>e.start+4.5*3600e3;
}
/* ESPN's day total is short by exactly the win (and shutout) the box score gives this goalie: ESPN's number is from before
   the final horn, because a win is never taken back. Keep our own count until an update has it. */
function lvNoDecision(L,d){
  if(!L.gk||!(d<0))return false;
  var w=0;L.ln.forEach(function(l){if(l.l==='Win'||l.l==='Shutout'||l.l==='Overtime loss')w+=l.pts;});
  return w>0&&Math.abs(d+w)<0.05;
}
function lvGet(id){
  var L=LIVE.pts[id];if(!L)return null;
  var e=null;for(var i=0;i<LIVE.ev.length;i++)if(LIVE.ev[i].id===L.g)e=LIVE.ev[i];
  if(!e)return null;
  var S=D.sb,sp=S&&S.pt?S.pt[id]:null;
  if(e.st!=='post'||sp==null||!S.dates||muEtd(e.start)!==S.dates[Math.min(S.today,S.dates.length-1)]||!lvBuiltAfter(e))return L;
  var d=Math.round((sp-L.p)*100)/100;
  if(lvNoDecision(L,d))return L;
  var ln=bdFix(L.ln,d,L.gk),st=L.s,c=L.c;
  if(!L.gk&&c){                              /* a goal or assist ESPN took back (or added) changes the stat line under the name too */
    var cnt=function(lb){var o=ln.filter(function(l){return l.l===lb;})[0];return o?o.n:0;};
    var g=lvW('13')?cnt('Goals'):c.g,a=lvW('14')?cnt('Assists'):c.a;
    if(g!==c.g||a!==c.a){
      c=Object.assign({},c,{g:g,a:a});
      var bits=[];if(g)bits.push(g+'G');if(a)bits.push(a+'A');if(c.sog)bits.push(c.sog+' SOG');st=bits.join(' ')||'no points yet';
    }
  }
  return {p:sp,s:st,g:L.g,ln:ln,espn:true,gk:L.gk,c:c};
}
/* ESPN's final number for a player differs from the lines we counted by d points. Put the difference on the stat it belongs to
   instead of a mystery "Other scoring" line. 2026-12-15: Benson's 2nd assist at OTT was taken back after the game (the goal
   became an own goal); ESPN fantasy scored 1 assist while the box score still had 2, and the card showed "Other scoring -1.0".
   Now that reads "Assists x1 +1.0". Points ESPN added are most often power-play points the plays missed; points it took away
   are most often an assist or goal changed after review, sometimes together with the power-play or short-handed point it
   carried. Only "Other scoring" when nothing fits exactly. */
var BD_FIX_UP=[['38','Power-play points'],['22','Game-winning goals'],['39','Short-handed points'],['14','Assists'],['13','Goals']];
var BD_FIX_DN=[['14','Assists'],['13','Goals'],['38','Power-play points'],['39','Short-handed points'],['22','Game-winning goals']];
function bdFix(lines,d,gk){
  var ln=lines.map(function(l){return Object.assign({},l);});
  if(Math.abs(d)<0.05)return ln;
  var at=function(lb){for(var i=0;i<ln.length;i++)if(ln[i].l===lb)return i;return -1;};
  var bump=function(lb,k,pts){
    var i=at(lb);
    if(i<0){ln.push({l:lb,n:k,pts:pts});return;}
    ln[i].n+=k;ln[i].pts+=pts;if(ln[i].n<=0)ln.splice(i,1);
  };
  var fits=function(lb,k){if(k>0)return true;var i=at(lb);return i>=0&&ln[i].n>=-k;};
  if(gk){
    if(lvW('9')&&Math.abs(d-lvW('9'))<0.01){ln.push({l:'Overtime loss',n:1,pts:d});return ln;}
    /* a save or goal against changed after review (a shot taken off his count, a goal moved to the other goalie) */
    var gl=[['6','Saves'],['4','Goals against']];
    for(var g=0;g<gl.length;g++){
      var wg=lvW(gl[g][0]);if(!wg)continue;
      var kg=Math.round(d/wg);
      if(kg&&Math.abs(kg)<=3&&Math.abs(d-kg*wg)<0.01&&fits(gl[g][1],kg)){bump(gl[g][1],kg,d);return ln;}
    }
  }else{
    var list=d>0?BD_FIX_UP:BD_FIX_DN;
    for(var i=0;i<list.length;i++){
      var w=lvW(list[i][0]);if(!w)continue;
      var k=Math.round(d/w);
      if(k&&Math.abs(d-k*w)<0.01&&fits(list[i][1],k)){bump(list[i][1],k,d);return ln;}
    }
    if(d<0){                                 /* an assist or goal taken back along with the PP / SH point it carried */
      var pr=[['14','38'],['14','39'],['13','38'],['13','39']];
      for(var j=0;j<pr.length;j++){
        var a=pr[j][0],b=pr[j][1],la=a==='14'?'Assists':'Goals',lb2=b==='38'?'Power-play points':'Short-handed points';
        if(lvW(a)&&lvW(b)&&Math.abs(d+lvW(a)+lvW(b))<0.01&&fits(la,-1)&&fits(lb2,-1)){bump(la,-1,-lvW(a));bump(lb2,-1,-lvW(b));return ln;}
      }
    }
  }
  ln.push({l:'Other scoring',n:1,pts:d});
  return ln;
}
function lvSum(list){var s=0,n=0;lvStarters(list).forEach(function(p){var L=lvGet(p.id);if(L){s+=L.p;n++;}});return {s:s,n:n};}
/* ---------- Tonight (Today tab): one tile per NHL game of the day, Apple Sports style (2026-11-25; every game since 2026-12-11) ----------
   A sideways row of game tiles so Today stays short: both teams' logos, puck drop / live score / final, your players in
   that game with their gray projection (or live points), and the opponent's starters in the same game. The header sums
   tonight for both sides. Tapping a tile opens the matchup sheet (both full lineups). Projections and "not playing" use
   the matchup sheet's own rules (muStatus, p.out) so the two screens always agree. */
function lvMe(k){var t=(D.teams||[]).filter(function(x){return x.me;})[0];return t?lvLineup(t,k):(D.mine||[]);}
function lvIn(list,e){var a=[e.h.ab,e.a.ab];return (list||[]).filter(function(p){return a.indexOf(lvAb(p.tm))>=0;});}
function lvSt(p){var S=D.sb;if(!S||!S.tn)return {on:true,np:false};try{return muStatus(p,S);}catch(x){return {on:true,np:false};}}
function lvOut(p){return p.inj==='OUT'||p.inj==='INJURY_RESERVE'||p.inj==='SUSPENSION'||(p.grp==='G'&&p.ns);}
function lvPlays(p){return p.slot!=='BN'&&p.slot!=='IR'&&!lvOut(p);}
function lvLogo(t){
  if(!t.lg)return '<span class="tn-lg nl"></span>';
  var lp=String(t.lg).replace(/^https?:\/\/a\.espncdn\.com/,''),rs=function(x){return ESPN_RS+x+'&w=72&h=72&scale=crop';};
  if(lp===t.lg)return '<img class="tn-lg" src="'+esc(t.lg)+'" alt="" onerror="this.style.visibility=\'hidden\'">';
  var dk=lp.replace('/500/','/500-dark/');
  return '<picture class="tn-lgw">'+(dk!==lp?'<source media="(prefers-color-scheme: dark)" srcset="'+rs(dk)+'">':'')
    +'<img class="tn-lg" src="'+rs(lp)+'" data-full="'+esc(t.lg)+'" alt="" onerror="lgErr(this)"></picture>';
}
window.lgErr=function(i){           /* dark logo missing -> light one -> the original file -> nothing (the abbreviation stays) */
  if(i._os==null)i._os=i.getAttribute('src');
  var s=i.parentNode&&i.parentNode.querySelector('source');
  if(s){s.parentNode.removeChild(s);i.src=i.src;return;}
  var f=i.getAttribute('data-full');if(f){i.removeAttribute('data-full');i.src=f;return;}
  i.style.visibility='hidden';
  /* every file failed (often just a dropped connection while the app was in the background): try the original once more
     when the app is back online or visible, instead of leaving the logo blank for good */
  if(!i._lgr&&i._os){i._lgr=1;var again=function(){if(i._lgd)return;i._lgd=1;window.removeEventListener('online',again);document.removeEventListener('visibilitychange',vis);
      if(!i.isConnected)return;i.onerror=function(){i.style.visibility='hidden';};i.onload=function(){i.style.visibility='';};i.src=i._os;},
    vis=function(){if(!document.hidden)again();};
    window.addEventListener('online',again);document.addEventListener('visibilitychange',vis);setTimeout(again,8000);}
};
function lvLast(n){var w=String(n||'').trim().split(/\s+/);return w.length>1?w.slice(1).join(' '):n;}
function lvPts(p,e){
  var L=lvGet(p.id);
  if(e.st!=='pre')return L?'<span class="tn-pv'+(L.p>0?' up':'')+'">'+(L.p>0?'+':'')+L.p.toFixed(1)+'</span>':'<span class="tn-pv z">0.0</span>';
  if(lvOut(p))return '<span class="tn-pv z">&ndash;</span>';
  return p.out!=null?'<span class="tn-pv pj">'+f(p.out,1)+'</span>':'';
}
function lvTile(e,mi){
  var k=lvSlDay(e),mine=lvIn(lvMe(k),e),theirs=lvStarters(lvIn(lvOpp(k),e)),pre=e.st==='pre',fin=e.st==='post';
  var mt={};mine.forEach(function(p){mt[lvAb(p.tm)]=1;});
  mine.sort(function(a,b){return (lvPlays(b)-lvPlays(a))||((b.out||0)-(a.out||0));});
  var st=pre?etTime(e.start):(fin?'Final'+(/OT|SO/.test(e.det)?(/SO/.test(e.det)?'/SO':'/OT'):''):'<span class="sb-live"></span>'+esc(String(e.det||'Live').replace(/\s*-\s*/,' · ')));
  function tm(t,o){
    var win=fin&&t.sc>o.sc;
    return '<span class="tn-tm'+(mt[t.ab]?' my':'')+(fin&&!win?' lo':'')+'">'+lvLogo(t)+'<span class="tn-ab">'+esc(t.ab)+'</span>'+(pre?'':'<span class="tn-sc">'+t.sc+'</span>')+'</span>';
  }
  var show=mine.slice(0,2),more=mine.length-show.length;
  var ps=show.map(function(p){
    var bn=p.slot==='BN'||p.slot==='IR',off=bn||lvOut(p);
    return '<span class="tn-p'+(off?' off':'')+'"><span class="tn-av">'+avHtml(p.id,p.tm)+'</span><span class="tn-pn">'+esc(lvLast(p.n))+(bn?'<i>BN</i>':(p.grp==='G'&&p.ns?'<i>Not starting</i>':''))+'</span>'+(bn?'':lvPts(p,e))+'</span>';
  }).join('');
  if(more>0)ps+='<span class="tn-more">+'+more+' more</span>';
  if(!mine.length)ps='<span class="tn-none">None of yours</span>';
  var op='';
  if(theirs.length){
    var os=0;theirs.forEach(function(p){var L=lvGet(p.id);if(L)os+=L.p;});
    op='<span class="tn-op"><b>'+(pre?'Them':'Them '+(os>0?'+':'')+os.toFixed(1))+'</b>'+esc(theirs.slice(0,2).map(function(p){return lvLast(p.n);}).join(', ')+(theirs.length>2?' +'+(theirs.length-2):''))+'</span>';
  }
  var cls='tn-g'+(e.st==='in'?' live':'')+(fin?' fin':'');
  var lbl=e.a.ab+' at '+e.h.ab+', '+(pre?etTime(e.start):(e.a.sc+' to '+e.h.sc))+'. Yours: '+mine.map(function(p){return lvLast(p.n);}).join(', ');
  return '<button type="button" class="'+cls+'" data-k="t'+esc(e.id)+'" data-gm="'+esc(e.id)+'" aria-label="'+esc(lbl)+'"><span class="tn-st">'+st+'</span>'+tm(e.a,e.h)+tm(e.h,e.a)
    +'<span class="tn-ps">'+ps+'</span>'+op+'</button>';
}
function lvHtml(){
  /* EVERY NHL game of the day gets a tile, whoever is in it (user, 2026-12-11: NYI at CAR was live and missing because
     only games with your players or your opponent's starters were kept). Never filter this list. */
  var me=lvMe(),them=lvStarters(lvOpp());
  var evs=LIVE.ev.slice();
  if(!evs.length)return '';
  var on=evs.some(function(e){return e.st==='in';}),any=evs.some(function(e){return e.st!=='pre';}),M=D.matchup;
  var mi=(typeof muMine==='function'&&D.sb)?muMine():-1;
  var o={in:0,pre:1,post:2};
  evs.sort(function(a,b){return (o[a.st]-o[b.st])||(a.start-b.start)||(lvIn(me,b).length-lvIn(me,a).length);});
  /* the head-to-head for tonight: points so far once a game is on, projected points before */
  var r='';
  if(any){var a=lvSum(me),b=lvSum(them);r='You <b>+'+a.s.toFixed(1)+'</b>'+(M?' &middot; Them <b>+'+b.s.toFixed(1)+'</b>':'');}
  else{
    var pj=function(L){var s=0;L.forEach(function(p){if(!lvPlays(p))return;if(!evs.some(function(e){return lvIn([p],e).length;}))return;var st=lvSt(p);if(st.np)return;s+=p.out||0;});return s;};
    r='Proj <b>'+f(pj(lvStarters(me)),1)+'</b>'+(M?' &ndash; <b>'+f(pj(them),1)+'</b>':'');
  }
  var h='<div class="sec tn" data-k="tn"><div class="sec-h"><span>Tonight</span><span class="sec-r tn-r">'+(on?'<span class="sb-live"></span>':'')+r+'</span></div>';
  h+='<div class="tn-car'+(evs.length<=2?' few':'')+'" id="tnCar">'+evs.map(function(e){return lvTile(e,mi);}).join('')+'</div>';
  var n=lvStarters(me).filter(function(p){return lvPlays(p)&&evs.some(function(e){return lvIn([p],e).length;});}).length;
  h+='<div class="sec-f">'+(any?'Live points count as the game goes; '+pfN()+'\'s own totals take over after each game.':n+' of yours play tonight. Tap a game for the full picture.')+'</div>';
  return h+'</div>';
}
function lvPaint(){
  var el=document.getElementById('livebox');if(!el)return;
  uiMorph(el,lvHtml());                                   /* patched in place: no flash, scroll and taps survive */
  var gh=[];try{gh=gfCheck();}catch(e){}
  try{sbLive();}catch(e){}
  try{muTilesLive();}catch(e){}
  try{rdLive();}catch(e){}
  try{muLive();}catch(e){}
  try{gmPaint();}catch(e){}
  try{glLivePaint();}catch(e){}
  try{gfFire(gh);}catch(e){}
}
/* ---------- Game page (2026-11-25): tap a Tonight tile ----------
   One NHL game through your matchup's eyes. Top to bottom: the game (logos in team colors, score or puck drop, period line
   score), what the game is worth to you (your players' projected or live points against your opponent's in the same game),
   the outlook before puck drop (who is in net from Daily Faceoff, the betting line's win chance and total), both sides'
   players in this game with role and live stat line, every goal with the fantasy points it gave each side, and the team
   stats as mirrored bars. ESPN's game summary is read when the page opens and every 30 s while the game is live; anything
   it does not have is simply left out. */
var GM={id:null,sm:null,tm:null,bd:null};
function gmEv(){for(var i=0;i<LIVE.ev.length;i++)if(LIVE.ev[i].id===GM.id)return LIVE.ev[i];return null;}
function gmHex(c){return /^[0-9a-f]{6}$/i.test(c||'')?c:'';}
function gmLum(c){var n=parseInt(c,16),r=(n>>16)/255,g=(n>>8&255)/255,b=(n&255)/255;return .2126*r+.7152*g+.0722*b;}
function gmColor(t,fb){var c=gmHex(t.c),c2=gmHex(t.c2);if(c&&gmLum(c)<.07&&c2&&gmLum(c2)>gmLum(c))c=c2;return c?'#'+c:fb;}
/* bar colors: each team's own color when it reads on both light and dark backgrounds, and never two that look alike */
function gmRgb(c){var n=parseInt(c,16);return [n>>16,n>>8&255,n&255];}
function gmDist(x,y){var a=gmRgb(x),b=gmRgb(y);return Math.sqrt(Math.pow(a[0]-b[0],2)+Math.pow(a[1]-b[1],2)+Math.pow(a[2]-b[2],2));}
function gmPair(e){
  var ok=function(t){return [t.c,t.c2].filter(function(c){c=gmHex(c);if(!c)return false;var l=gmLum(c);return l>=.05&&l<=.72;});};
  var A=ok(e.a),H=ok(e.h),ca=A[0]||'8e8e93',ch=H.filter(function(c){return gmDist(c,ca)>120;})[0];
  if(!ch){var a2=A.filter(function(c){return H.some(function(h){return gmDist(c,h)>120;});})[0];if(a2){ca=a2;ch=H.filter(function(c){return gmDist(c,ca)>120;})[0];}}
  if(!ch)ch=gmDist('8e8e93',ca)>120?'8e8e93':'c7c7cc';
  return ['#'+ca,'#'+ch];
}
function gmOpen(id,back){
  if(!back){GM.sm=null;GM.sy=0;GM.bd=null;}
  GM.id=String(id);clearTimeout(GM.tm);
  var e=gmEv();if(!e)return;
  var bx=sheetShow('<div class="mhead gm-mh"><div class="pc-id"><b>'+esc(e.a.ab+' at '+e.h.ab)+'</b><span class="muted" id="gmSub">'+esc(gmSub(e))+'</span></div><button class="x" id="mx">&times;</button></div><div id="gmBody">'+gmHtml(e)+'</div>');
  if(back&&bx)bx.scrollTop=GM.sy||0;
  gmLoad();
  psLoad().then(function(j){if(j&&document.getElementById('gmBody'))gmPaint();});   /* ESPN's full list: names outside our league become tappable */
}
/* a player tapped on the game page slides in from the right over it, with a Back that slides it away again (like a push in iOS) */
function gmPlayer(id){
  var p=ALL[id],e=gmEv();if(!p||!e)return;
  shlPush(e.a.ab+' at '+e.h.ab,'Back to the game',function(){modal(p);});
}
function gmSub(e){
  var gi=GM.sm&&GM.sm.gameInfo,v=gi&&gi.venue&&gi.venue.fullName;
  return (e.st==='pre'?'Tonight':(e.st==='in'?'Live':'Final'))+(v?' · '+v:'');
}
function gmLoad(){
  var id=GM.id;if(!document.getElementById('gmBody'))return;
  fetch(LV_URL+'summary?event='+encodeURIComponent(id)).then(lvJ).then(function(sm){
    if(GM.id!==id||!document.getElementById('gmBody'))return;
    GM.sm=sm;var e=gmEv();if(!e)return;
    gmMerge(e,sm);
    if(e.st!=='pre')lvBox(e,sm);
    lvPaint();
  }).catch(function(){}).then(function(){
    var e=gmEv();clearTimeout(GM.tm);
    if(GM.id===id&&document.getElementById('gmBody')&&e&&(e.st==='in'||(e.st==='pre'&&e.start-Date.now()<15*60000)))GM.tm=setTimeout(gmLoad,30000);
  });
}
/* the summary is newer than the scoreboard: take its status, scores and period line */
function gmMerge(e,sm){
  var c=sm.header&&sm.header.competitions&&sm.header.competitions[0];if(!c)return;
  var t=(c.status&&c.status.type)||{};if(t.state){e.st=t.state;e.det=t.shortDetail||e.det;}
  (c.competitors||[]).forEach(function(x){
    var s=x.homeAway==='home'?e.h:(x.homeAway==='away'?e.a:null);if(!s)return;
    if(x.score!=null&&x.score!=='')s.sc=+x.score||0;
    if(x.linescores&&x.linescores.length)s.ls=x.linescores.map(function(l){return l.displayValue!=null?l.displayValue:l.value;});
    if(!s.rec&&x.record&&x.record[0])s.rec=x.record[0].summary||x.record[0].displayValue||'';
  });
}
function gmPaint(force){
  var b=document.getElementById('gmBody'),e=gmEv();if(!b||!e)return;
  if(!force&&gmBdBusy(b)){GM.pend=1;return;}             /* a breakdown is opening/closing: repaint once it settles */
  GM.pend=0;
  uiMorph(b,gmHtml(e));var sb=document.getElementById('gmSub');if(sb)sb.textContent=gmSub(e);
}
function gmMine(e){return lvIn(lvMe(lvSlDay(e)),e);}
function gmEspn(e){
  if(!(e.st==='post'&&!!(D.sb&&D.sb.pt)&&lvBuiltAfter(e)))return false;
  return !gmMine(e).concat(gmTheirs(e)).some(function(p){var L=lvGet(p.id);return L&&!L.espn&&L.g===e.id;});   /* someone still on our count */
}
function gmTheirs(e){return lvStarters(lvIn(lvOpp(lvSlDay(e)),e));}
function gmCounts(p){return lvPlays(p)&&!lvSt(p).np;}
function gmPts(p,e){var L=lvGet(p.id);return e.st==='pre'?(gmCounts(p)?(p.out||0):0):(L&&p.slot!=='BN'&&p.slot!=='IR'?L.p:0);}
function gmHero(e){
  var pre=e.st==='pre',fin=e.st==='post',ca=gmColor(e.a,'#3a3a3c'),ch=gmColor(e.h,'#3a3a3c');
  function side(t,o){
    var lo=fin&&t.sc<o.sc;
    return '<div class="gm-tm'+(lo?' lo':'')+'">'+lvLogo(t).replace(/tn-lg/g,'gm-lg')+'<b>'+esc(t.ab)+'</b><span>'+esc(t.rec||t.nm||'')+'</span></div>';
  }
  var mid;
  if(pre){
    var m=Math.round((e.start-Date.now())/60000);
    mid='<div class="gm-mid"><div class="gm-time">'+esc(etTime(e.start))+'</div><div class="gm-det">'+(m>0&&m<=120?'Puck drop in '+m+' min':(m<=0?'Starting':'Today'))+'</div></div>';
  }else{
    mid='<div class="gm-mid"><div class="gm-sc"><span class="'+(fin&&e.a.sc<e.h.sc?'dim':'')+'">'+e.a.sc+'</span><i></i><span class="'+(fin&&e.h.sc<e.a.sc?'dim':'')+'">'+e.h.sc+'</span></div>'
      +'<div class="gm-det'+(fin?'':' live')+'">'+(fin?'':'<span class="sb-live"></span>')+esc(fin?String(e.det||'Final'):String(e.det||'Live').replace(/\s*-\s*/,' · '))+'</div></div>';
  }
  var h='<section class="gm-hero" data-k="hero" style="--ca:'+ca+';--ch:'+ch+'"><div class="gm-row">'+side(e.a,e.h)+mid+side(e.h,e.a)+'</div>';
  var n=Math.max(e.a.ls?e.a.ls.length:0,e.h.ls?e.h.ls.length:0);
  if(!pre&&n){
    var hd='',ra='',rh='';
    for(var i=0;i<n;i++){hd+='<span>'+(i<3?i+1:(i===3?'OT':'SO'))+'</span>';ra+='<span>'+esc((e.a.ls||[])[i]==null?'':e.a.ls[i])+'</span>';rh+='<span>'+esc((e.h.ls||[])[i]==null?'':e.h.ls[i])+'</span>';}
    h+='<div class="gm-ls" style="--n:'+n+'"><div><span></span>'+hd+'<span>T</span></div><div><span>'+esc(e.a.ab)+'</span>'+ra+'<b>'+e.a.sc+'</b></div><div><span>'+esc(e.h.ab)+'</span>'+rh+'<b>'+e.h.sc+'</b></div></div>';
  }
  return h+'</section>';
}
/* what this game is worth: your side against your opponent's, projected before puck drop and points so far after */
function gmStake(e){
  var M=D.matchup,me=gmMine(e),th=gmTheirs(e),pre=e.st==='pre';
  var a=0,b=0,na=0,nb=0;
  me.forEach(function(p){if(p.slot==='BN'||p.slot==='IR')return;if(pre&&!gmCounts(p))return;na++;a+=gmPts(p,e);});
  th.forEach(function(p){if(pre&&!gmCounts(p))return;nb++;b+=gmPts(p,e);});
  var net=a-b,op=(M&&M.opp_name)||'Them',ph=pairHues(todayTeam(true),todayTeam(false,M)),h1=ph[0],h2=ph[1];
  var tot=a+b,w=tot>0?Math.round(a/tot*100):(na||nb?Math.round(na/(na+nb)*100):50);
  var big=Math.abs(net)<0.05?'Even':(net>0?'+':'−')+f(Math.abs(net),1);
  var lbl=pre?(Math.abs(net)<0.05?'An even game for your matchup':(net>0?'Projected edge for you in this game':'Projected edge for '+op+' in this game'))
    :(e.st==='post'?(Math.abs(net)<0.05?'Even in this game':(net>0?'You won this game':op+' won this game'))
      :(Math.abs(net)<0.05?'Even so far':(net>0?'You’re ahead in this game':op+' is ahead in this game')));
  return '<div class="sec gm-stake" data-k="stake"><div class="grp gm-sk" style="--h1:'+h1+';--h2:'+h2+'">'
    +'<div class="gm-skt"><b class="'+(net>0.05?'up':(net<-0.05?'dn':''))+'">'+big+'</b><span>'+esc(lbl)+'</span></div>'
    +'<div class="wp-bar gm-bar" style="'+wpVars(Math.max(4,Math.min(96,w)))+'"><i class="a"></i><i class="b"></i></div>'
    +'<div class="gm-skl"><span>You <b>'+(pre?f(a,1):(a>=0?'+':'')+f(a,1))+'</b></span><span>'+esc(op)+' <b>'+(pre?f(b,1):(b>=0?'+':'')+f(b,1))+'</b></span></div>'
    +'</div><div class="sec-f">'+(pre?'Projected fantasy points from the players each of you starts in this game.':(e.st==='post'?'Fantasy points from this game'+(gmEspn(e)?', as '+pfN()+' scored them.':' ('+pfN()+'\'s own total replaces this after its next update).'):'Fantasy points from this game so far (close estimate).'))+'</div></div>';
}
/* before puck drop: who is in net (Daily Faceoff) and what the betting line expects */
function gmOutlook(e){
  if(e.st!=='pre')return '';
  var rows='',df=D.df||{},by={};Object.keys(df).forEach(function(k){by[lvAb(k)]=df[k];});
  var mineIds={},theirIds={};lvMe(lvSlDay(e)).forEach(function(p){mineIds[ALL[p.id]?p.id:p.id]=1;});lvOpp(lvSlDay(e)).forEach(function(p){theirIds[p.id]=1;});
  [e.a,e.h].forEach(function(t){
    var g=by[t.ab];if(!g)return;
    var nm=psNorm(g.name),p=null;Object.keys(ALL).some(function(id){var q=ALL[id];if(q&&q.grp==='G'&&psNorm(q.n)===nm){p=q;return true;}return false;});
    var conf=/confirm/i.test(g.status),tag=p&&mineIds[p.id]?'<i class="gm-tag me">Yours</i>':(p&&theirIds[p.id]?'<i class="gm-tag th">Theirs</i>':'');
    rows+='<div class="row" data-k="n'+t.ab+'"'+(p?' data-gp="'+p.id+'" role="button" tabindex="0"':'')+'>'+(p?glAv(p):'<span class="rav">'+lvLogo(t).replace(/\btn-lg\b/g,'gm-sl')+'</span>')+'<div class="row-m"><div class="row-t">'+esc(g.name)+'</div><div class="row-s">'+esc(t.ab)+' in net'+tag+'</div></div>'
      +'<span class="badge '+(conf?'b-start':'b-optional')+'">'+(conf?'Confirmed':esc(/likely|expected/i.test(g.status)?'Likely':'Expected'))+'</span></div>';
  });
  var pc=GM.sm&&GM.sm.pickcenter&&GM.sm.pickcenter[0],odds='';
  if(pc||gmWinOf(e)){pc=pc||{};
    var ml=function(o){var v=o&&(o.moneyLine!=null?o.moneyLine:(o.current&&o.current.moneyLine&&o.current.moneyLine.american));v=parseFloat(v);return isNaN(v)?null:v;};
    var pr=function(v){return v<0?-v/(-v+100):100/(v+100);},am=ml(pc.awayTeamOdds),hm=ml(pc.homeTeamOdds);
    var ow=gmWinOf(e),src=ow?ow.src:'line';   // the goalie rows' number first (gmWinOf); ESPN's live line only without one
    if(ow||(am!=null&&hm!=null)){
      var fa=ow?1-ow.p:(function(){var pa=pr(am),ph=pr(hm);return pa/(pa+ph);})(),fav=fa>=.5?e.a:e.h,fp=Math.round(Math.max(fa,1-fa)*100);
      var dog=fav===e.a?e.h:e.a,close=fp<=55;   // within 45-55% a game is a coin flip: never call one side "favored" (2026-11-27)
      odds+='<div class="row" data-k="fav"><span class="ric gy">'+SF.chart+'</span><div class="row-m"><div class="row-t">'+(close?'Toss-up: '+esc(fav.ab)+' '+fp+'%, '+esc(dog.ab)+' '+(100-fp)+'%':esc(fav.ab)+' favored, '+fp+'% to win')+'</div><div class="row-s">'+(src==='guess'?'From the standings (no betting line yet).':'From the betting line.')+(close?' Either goalie could get the win.':' Winning goalies score more.')+'</div></div></div>';
    }
    if(pc.overUnder){var ou=+pc.overUnder;odds+='<div class="row" data-k="ou"><span class="ric gy">'+SF.goals+'</span><div class="row-m"><div class="row-t">'+f(ou,1)+' goals expected</div><div class="row-s">'+(ou>=6.5?'A high-scoring line: good for skaters.':(ou<=5.5?'A low-scoring line: good for goalies.':'About an average night.'))+'</div></div></div>';}
  }
  if(!rows&&!odds)return '';
  return '<div class="sec" data-k="out"><div class="sec-h"><span>Before puck drop</span></div><div class="grp">'+rows+odds+'</div></div>';
}
/* true = Daily Faceoff has him in net tonight, false = someone else, null = not known */
function gmStarter(p,e){var df=D.df||{},ab=lvAb(p.tm),g=null;Object.keys(df).forEach(function(k){if(lvAb(k)===ab)g=df[k];});
  if(!g||!g.name)return null;return psNorm(g.name)===psNorm(p.n);}
function gmPRow(p,e){
  var pre=e.st==='pre',bn=p.slot==='BN'||p.slot==='IR',st=lvSt(p),L=lvGet(p.id),off=bn||st.np||lvOut(p);
  var bits=[esc(p.pos)];
  var gs=p.grp==='G'?gmStarter(p,e):null,sbn=bn&&gs===true&&pre;
  if(bn)bits.push(sbn?'<b class="gm-warn">Starts tonight, benched</b>':'Bench');
  if(p.grp==='G'&&!sbn){if(p.ns||gs===false)bits.push('Not starting');else if(gs===true)bits.push('Starting');}
  var ij=injChip(p);
  if((pre||!L)&&p.grp!=='G'){var r=rlTxt(p.rl);if(r)bits.push(esc(r));}
  var sub=bits.join(' &middot; ')+ij+(pre&&!sbn?' '+rdForm(p):'');
  if(!pre&&L)sub=bits.join(' &middot; ')+ij+' &middot; <span class="gm-line">'+esc(L.s)+'</span>';
  var v,card='';
  if(bn)v='<span class="gm-v z">&ndash;</span>';
  else if(pre)v=off?'<span class="gm-v z">&ndash;</span>':'<span class="gm-v pj">'+f(p.out||0,1)+'</span>';
  else{
    var open=GM.bd===String(p.id);
    v='<button type="button" class="gm-nb'+(open?' on':'')+'" data-gbd="'+p.id+'" aria-expanded="'+open+'" aria-label="How these points were scored"><span class="gm-v'+(L&&L.p>0?' up':(L&&L.p<0?' dn':''))+'">'+(L?(L.p>0?'+':'')+f(L.p,1):'0.0')+'</span></button>';
    card=open?gmBd(p,L,e):'';
  }
  return '<div class="row gm-pr'+(off?' off':'')+'" data-k="p'+p.id+'" data-gp="'+p.id+'" role="button" tabindex="0">'+glAv(p)+'<div class="row-m"><div class="row-t">'+esc(p.n)+'</div><div class="row-s">'+sub+'</div></div>'+v+'</div>'+card;
}
/* tap a score: how it was made. The card opens under the row (the same card the matchup sheet uses), built from the stat line
   the live game already gave us, so its lines always add up to the number that was tapped. It stays open while the game
   updates and its numbers change with it. */
/* Opening or closing a score breakdown on the game page (2026-11-30). It used to rely on the row FLIP inside the player group
   only, so a card opening under the LAST player (nothing below it in that group) made the sections below jump with no motion;
   it only looked right when another card was already open, because then the row itself slid. Now open and close go through
   the app's one expand engine (xpRun): everything below slides, the card is revealed at the sliding edge and the group's
   rounded bottom glides with it, and a tap mid-motion reverses. Switching straight from one open card to another keeps the
   row slide the user liked. */
function gmBdCard(b,id){return b.querySelector('.mu-bk[data-k="b'+id+'"]');}
function gmBdBusy(b){return [].some.call(b.querySelectorAll('.mu-bk'),function(c){return !!c._xp;});}
function gmBdStop(c){if(c&&c._xp){clearTimeout(c._xp.t);xpClean(c._xp);c._xp=null;}}
function gmBdBtn(btn,on){if(!btn)return;btn.classList.toggle('on',on);btn.setAttribute('aria-expanded',String(on));}
function gmBdRun(c,open,btn){
  var box=xpBox(c);gmBdBtn(btn,open);
  xpRun({host:c,body:c,box:box,rad:box?xpRad(box):'0px',open:open,show:function(){},
    hide:function(){GM.bd=null;gmPaint(1);},
    done:function(){if(GM.pend)setTimeout(function(){gmPaint();},0);}});
}
function gmBdTap(id,btn){
  var b=document.getElementById('gmBody');if(!b){GM.bd=GM.bd===id?null:id;return;}
  var c=gmBdCard(b,id);
  if(!c&&GM.bd===id){GM.bd=null;gmPaint(1);return;}
  if(c&&GM.bd===id){gmBdRun(c,c._xp?c._xp.target===0:false,btn);return;}   /* close it, or reverse mid-motion */
  var other=b.querySelector('.mu-bk');
  if(other){gmBdStop(other);GM.bd=id;gmPaint(1);return;}                    /* switch: the row slide (unchanged) */
  GM.bd=id;MO_NOFLIP=1;try{gmPaint(1);}finally{MO_NOFLIP=0;}
  c=gmBdCard(b,id);if(!c)return;
  c.classList.remove('mo-in');gmBdRun(c,true,btn);
}
function gmBd(p,L,e){
  var ln=(L&&L.ln)||[],fin=e.st==='post',h='<div class="mu-bk" data-k="b'+p.id+'"><div class="mu-bkc"><div class="mu-bkh"><b>'+esc(p.n)+'</b><span>'+esc(e.a.ab+' at '+e.h.ab)+' &middot; '+(fin?'Final':'Live')+'</span></div>';
  h+=ln.map(function(l){return '<div class="mu-bkr"><span>'+esc(l.l)+(l.n>1?' <i>&times;'+l.n+'</i>':'')+'</span><b class="'+(l.pts<0?'mu-neg':'')+'">'+(l.pts>=0?'+':'&minus;')+bdF(Math.abs(l.pts))+'</b></div>';}).join('');
  if(!ln.length)h+='<div class="mu-bkm">No stats that score points yet.</div>';
  h+='<div class="mu-bkt"><span>Total</span><b>'+bdF(L?L.p:0)+'</b></div>';
  if(!(L&&L.espn))h+='<div class="mu-bkm">'+(fin?'Matches '+pfN()+' once its update after the game is in.':'Live count. '+pfN()+'\'s own total replaces it after the game.')+'</div>';
  return h+'</div></div>';
}
function gmPlayers(e){
  var M=D.matchup,me=gmMine(e),th=lvIn(lvOpp(lvSlDay(e)),e),pre=e.st==='pre',h='';
  var ord=function(L){return L.slice().sort(function(a,b){var x=(a.slot==='BN'||a.slot==='IR')-(b.slot==='BN'||b.slot==='IR');return x||(gmPts(b,e)-gmPts(a,e))||((b.out||0)-(a.out||0));});};
  function sec(title,L,key){
    if(!L.length)return '';
    return '<div class="sec" data-k="pl-'+key+'"><div class="sec-h"><span>'+esc(title)+'</span><span class="sec-r">'+L.length+' in this game</span></div><div class="grp" data-flip>'+ord(L).map(function(p){return gmPRow(p,e);}).join('')+'</div></div>';
  }
  h+=sec('Your players',me,'me');
  h+=sec(M?(M.opp_name||'Opponent'):'Opponent',th,'th');
  return h;
}
/* is this play from the shootout? (ESPN: period 5+ in the regular season, or a shootout period type / text) */
function gmSO(p){var pd=p.period||{};return (pd.number||0)>=5&&!(GM.sm&&GM.sm.header&&GM.sm.header.season&&GM.sm.header.season.type===3)||/shootout/i.test(String(pd.type||'')+' '+String(p.type&&p.type.text||''));}
/* split ESPN's "Mark Scheifele Goal (8) Wrist Shot, assists: Kyle Connor (14), Gabriel Vilardi (6)" into
   who scored (bold line), how (sentence case, next to the time) and assists by last name on a quieter line
   (user, 2026-12-06: the one-line "Name Goal Wrist Shot" blobbed together) */
function gmGoalText(s,so){
  s=String(s||'').trim();
  var m=/^(.*?)\s+(?:Shootout\s+)?Goal\b\s*(?:\(\d+\))?\s*(.*)$/i.exec(s);
  if(!m)return {who:s.replace(/\s*\(\d+\)/g,'').split(/,? assist/i)[0]||'Goal',how:'',ast:''};
  var rest=m[2].replace(/^[,\s-]+/,''),ai=rest.search(/,?\s*(assists?:|unassisted)/i);
  var how=(ai<0?rest:rest.slice(0,ai)).replace(/[,\s]+$/,''),tail=ai<0?'':rest.slice(ai).replace(/^[,\s]+/,'');
  how=how?how.charAt(0).toUpperCase()+how.slice(1).toLowerCase():'';
  var ast='',an=[];
  if(/^assists?:/i.test(tail)){
    var names=tail.replace(/^assists?:\s*/i,'').replace(/\s*\(\d+\)/g,'').split(/\s*,\s*|\s+and\s+/).filter(Boolean)
      .map(function(n){var w=n.trim().split(/\s+/);return w.length>1?w.slice(1).join(' '):w[0];});
    if(names.length){ast=(names.length>1?'Assists: ':'Assist: ')+names.join(', ');an=names;}
  }else if(!so)ast='Unassisted';
  /* "Mitch Marner Power Play Goal (9)": the strength is the tag beside the name, not part of it (2026-12-16 bug sweep) */
  var who=m[1].trim().replace(/\s+(power[- ]?play|short[- ]?handed|empty[- ]?net|penalty[- ]?shot)$/i,'');
  return {who:who||'Goal',how:how,ast:ast,an:an};
}
/* Every name on the game page opens that player's card, pushed over the game (user, 2026-12-19, on the Goals list: "Should
   we make all these players tappable?"). ESPN's goal text names the assists by last name; the play's participants give
   their ids in the same order (scorer, then assists). The pair is checked against our own name for that id, so a mixed-up
   order never opens the wrong player. A player we have no card for (not in ESPN fantasy's list) stays plain text: never a
   tap that does nothing. */
function gmKnown(id){return id&&ALL[id]?String(id):null;}
function gmAstId(n,ids){
  var k=psNorm(n),hit=function(id){var q=ALL[id];if(!q)return false;var m=psNorm(q.n);return m===k||m.slice(-k.length-1)===' '+k;};
  return ids.filter(hit)[0]||null;
}
function gmAst(g,ids){
  if(!g.an.length)return esc(g.ast);
  var lb=g.an.length>1?'Assists: ':'Assist: ';
  return esc(lb)+g.an.map(function(n,i){
    var id=(ids[i]&&gmAstId(n,[ids[i]]))||gmAstId(n,ids);   /* same spot first, else whichever participant has that name */
    return id?'<span class="gm-an" data-gp="'+esc(String(id))+'" role="button" tabindex="0" aria-label="'+esc(ALL[id].n)+', player card">'+esc(n)+'</span>':esc(n);
  }).join(', ');
}
/* every goal, newest first, with the fantasy points it gave each side */
function gmGoals(e){
  if(e.st==='pre'||!GM.sm)return '';
  lvPPFix(GM.sm);
  var pl=(GM.sm.plays||[]).filter(function(p){return p.scoringPlay;});
  if(!pl.length)return '';
  var tm={};((GM.sm.header&&GM.sm.header.competitions&&GM.sm.header.competitions[0].competitors)||[]).forEach(function(c){if(c.team)tm[String(c.team.id)]=c.homeAway==='home'?e.h:e.a;});
  var mine={},them={};lvStarters(lvMe(lvSlDay(e))).forEach(function(p){mine[p.id]=1;});lvStarters(lvOpp(lvSlDay(e))).forEach(function(p){them[p.id]=1;});
  var wg=lvW('13'),wa=lvW('14');
  var rows=pl.slice().reverse().map(function(p){
    var t=tm[String(p.team&&p.team.id)]||null,pa=(p.participants||[]).filter(function(x){return !(x.type&&/goalie/i.test(x.type));})
      .map(function(x){return +(x.athlete&&x.athlete.id);}).filter(Boolean);
    /* a shootout goal is not a real goal: no stats and no fantasy points (2026-12-02, RNH's SO goal showed +2.0 them) */
    var so=gmSO(p),sg=so?null:gmStr(p),me=0,th=0;
    /* power-play and short-handed points count in the chip too, so it matches the player's own breakdown */
    var xw=so?0:(lvPP(p)?lvW('38'):(lvSH(p)?lvW('39'):0));
    if(!so)pa.forEach(function(id,i){var w=(i===0?wg:wa)+xw;if(mine[id])me+=w;if(them[id])th+=w;});
    var per=p.period&&p.period.number,pt=(per?(per<=3?'P'+per:(per===4?'OT':'SO')):'')+(p.clock&&p.clock.displayValue?' '+p.clock.displayValue:'');
    var chips=(me?'<i class="gm-tag me">+'+f(me,1)+' you</i>':'')+(th?'<i class="gm-tag th">+'+f(th,1)+' them</i>':'');
    var g=gmGoalText(p.text,so),sid=gmKnown(pa[0]),sp=sid&&ALL[sid];
    /* the scorer's face (team logo on it) when we know him, like every other player row; his team's logo when we don't */
    var av=sp?glAv(sp):(t?'<span class="rav gm-glg">'+lvLogo(t).replace(/\btn-lg\b/g,'gm-sl')+'</span>':'<span class="ric gy">'+SF.clock+'</span>');
    return '<div class="row gm-gl" data-k="g'+(per||0)+'-'+esc(p.clock&&p.clock.displayValue)+'-'+(pa[0]||0)+'"'+(sid?' data-gp="'+esc(sid)+'" role="button" tabindex="0"':'')+'>'+av
      +'<div class="row-m"><div class="row-t gm-glt">'+esc(g.who)+(sg?'<i class="gm-str" title="'+sg[1]+'">'+sg[0]+'</i>':'')+'</div>'
      +'<div class="row-s">'+esc([pt,g.how].filter(Boolean).join(' · '))+'</div>'
      +(g.ast?'<div class="row-s gm-gla">'+gmAst(g,pa.slice(1))+'</div>':'')+'</div>'+(chips?'<span class="gm-gch">'+chips+'</span>':'')+'</div>';
  }).join('');
  return '<div class="sec" data-k="goals"><div class="sec-h"><span>Goals</span></div><div class="grp">'+rows+'</div></div>';
}
/* team stats as mirrored bars, whichever of these ESPN gives */
var GM_ST=[['Shots',/^(shots|shots on goal|sog)$/i,/^(shotsTotal|shotsOnGoal|shots)$/],['Power play',/^(power ?play goals|ppg)$/i,/^powerPlayGoals$/],['Hits',/^hits$/i,/^hits$/],['Blocks',/^blocked shots|^blocks$/i,/^blockedShots$/],['Faceoffs',/faceoff.*%|^fo%$/i,/^faceoffPercent$/],['Takeaways',/^takeaways$/i,/^takeaways$/]];
function gmStats(e){
  if(e.st==='pre'||!GM.sm||!GM.sm.boxscore)return '';
  var T=GM.sm.boxscore.teams||[];if(T.length<2)return '';
  var side=function(x){var ab=lvAb(x.team&&x.team.abbreviation);return ab===e.h.ab?'h':(ab===e.a.ab?'a':(x.homeAway==='home'?'h':'a'));};
  var by={};T.forEach(function(x){by[side(x)]=x.statistics||[];});if(!by.a||!by.h)return '';
  function get(L,s){for(var i=0;i<L.length;i++){var q=L[i];if(s[2].test(q.name||'')||s[1].test(q.label||'')||s[1].test(q.displayName||''))return q.displayValue!=null?q.displayValue:q.value;}return null;}
  var cp=gmPair(e),ca=cp[0],ch=cp[1],rows='';
  GM_ST.forEach(function(s){
    var va=get(by.a,s),vh=get(by.h,s);if(va==null||vh==null)return;
    var na=parseFloat(va)||0,nh=parseFloat(vh)||0,t=na+nh,pa=t>0?na/t:.5;
    rows+='<div class="gm-st" data-k="s'+s[0]+'"><div class="gm-stl"><b class="'+(na>nh?'w':'')+'">'+esc(va)+'</b><span>'+s[0]+'</span><b class="'+(nh>na?'w':'')+'">'+esc(vh)+'</b></div>'
      +'<div class="wp-bar gm-stb" style="'+wpVars(Math.max(3,Math.min(97,pa*100)))+';--c1:'+ca+';--c2:'+ch+'"><i class="a"></i><i class="b"></i></div></div>';
  });
  if(!rows)return '';
  return '<div class="sec" data-k="stats"><div class="sec-h"><span>Team stats</span></div><div class="grp gm-sts"><div class="gm-sth"><span>'+lvLogo(e.a).replace(/\btn-lg\b/g,'gm-sl')+esc(e.a.ab)+'</span><span>'+esc(e.h.ab)+lvLogo(e.h).replace(/\btn-lg\b/g,'gm-sl')+'</span></div>'+rows+'</div></div>';
}
function gmHtml(e){
  return gmHero(e)+gmStake(e)+gmOutlook(e)+gmPlayers(e)+gmGoals(e)+gmStats(e)
    +'<div class="muted gm-ft" data-k="ft">'+(e.st==='pre'?'Gray numbers are projected fantasy points.':(e.st==='post'&&gmEspn(e)?'Points match '+pfN()+' fantasy.':'Live fantasy points count power-play points as they happen; '+pfN()+'\'s own total replaces them after the game.'))+'</div>';
}
function lvLater(ms){clearTimeout(LIVE.tm);LIVE.tm=setTimeout(lvFetch,ms);}
function lvNext(){
  /* every game's score is on screen, so any live game keeps the refresh going, not only games with your players (2026-12-11) */
  var mine=LIVE.ev,now=Date.now();
  if(mine.some(function(e){return e.st==='in';}))return lvLater(45000);
  var pre=mine.filter(function(e){return e.st==='pre';}).map(function(e){return e.start;});
  if(pre.length){var s=Math.min.apply(null,pre);return lvLater(s-now<20*60000?90000:Math.min(15*60000,s-now-10*60000));}
  lvLater(15*60000);                                            /* nothing on: look again later (a new day's slate) */
}
function lvJ(r){if(!r.ok)throw new Error(r.status);return r.json();}
function lvFetch(){
  if(document.hidden){LIVE.wait=true;return;}
  LIVE.wait=false;
  var lvd=lvDay(Date.now()-5*3600000);
  fetch(LV_URL+'scoreboard?limit=100&dates='+lvd).then(lvJ).then(function(s){
    LIVE.d=lvd;LIVE.ev=(s.events||[]).map(function(e){
      var c=(e.competitions||[])[0]||{},cs=c.competitors||[];
      var side=function(w){var x=cs.filter(function(q){return q.homeAway===w;})[0]||{},T=x.team||{};return {ab:lvAb(T.abbreviation),sc:+x.score||0,w:!!x.winner,lg:T.logo||'',nm:T.shortDisplayName||T.name||'',c:T.color||'',c2:T.alternateColor||'',ls:(x.linescores||[]).map(function(l){return l.displayValue!=null?l.displayValue:l.value;}),rec:((x.records||[])[0]||{}).summary||''};};
      var t=(e.status&&e.status.type)||{};
      return {id:e.id,st:t.state||'pre',det:t.shortDetail||'',start:Date.parse(e.date),h:side('home'),a:side('away')};
    });
    var rel={};(D.mine||[]).concat(lvStarters(lvOpp())).forEach(function(p){rel[lvAb(p.tm)]=1;});
    var need=LIVE.ev.filter(function(e){return e.st!=='pre'&&!LIVE.done[e.id]&&(rel[e.h.ab]||rel[e.a.ab]);});
    return Promise.all(need.map(function(e){
      return fetch(LV_URL+'summary?event='+e.id).then(lvJ).then(function(sm){lvBox(e,sm);if(e.st==='post')LIVE.done[e.id]=1;}).catch(function(){});
    }));
  }).then(function(){LIVE.at=Date.now();LIVE.err=0;lvPaint();lvNext();})
    .catch(function(){LIVE.err++;lvLater(Math.min(10,LIVE.err)*60000);});
}
function lvStart(){
  if(!D.matchup&&!(D.mine||[]).length)return;
  document.addEventListener('visibilitychange',function(){if(!document.hidden&&(LIVE.wait||Date.now()-LIVE.at>40000)){clearTimeout(LIVE.tm);lvFetch();}});
  lvFetch();
}

/* =====================================================================================================
   SEARCH: every player in the league, whatever his status (your team, another team, free agent, waivers, injured).
   It lives at the top of the Players tab; the round search button in the tab bar opens it with the keyboard up.
   The page already has every rostered player and the top free agents. pool.json (built with the data) adds the rest
   of ESPN's list and is only loaded once you search. Recent picks are remembered on this phone.
   ===================================================================================================== */
var PS={q:'',scope:'all',more:false,ix:null,pool:null,pp:null,n:0};
var PS_SC=[['all','All'],['fa','Free agents'],['team','On a team'],['inj','Injured']];
function psNorm(x){return wiNorm(x).replace(/[^a-z0-9 ]/g,' ').replace(/\s+/g,' ').trim();}
function psOwn(){var o={};(D.teams||[]).forEach(function(t){t.players.forEach(function(p){o[p.id]=t;});});return o;}
/* who has him: {k: 'me' | 'team' | 'fa' | 'wv', t: label, team} */
function psStat(p,own){
  var t=own[p.id];
  if(t)return t.me?{k:'me',t:'Your team'+(rdSlNow(p)==='BN'?' · Bench':(rdSlNow(p)==='IR'?' · IR':''))}:{k:'team',t:t.name,team:t};
  return p.st==='WAIVERS'?{k:'wv',t:'Waivers'}:{k:'fa',t:'Free agent'};
}
function psIndex(){
  if(PS.ix)return PS.ix;
  var seen={},L=[],own=psOwn();
  function add(p){
    if(!p||seen[p.id])return;seen[p.id]=1;
    var nm=psNorm(p.n),w=nm.split(' ');
    L.push({p:p,nm:nm,w:w,last:w.slice(1).join(' '),tm:String(p.tm||'').toLowerCase(),s:psStat(p,own)});
  }
  (D.teams||[]).forEach(function(t){t.players.forEach(add);});
  (D.mine||[]).forEach(add);(D.fas||[]).forEach(add);
  (PS.pool||[]).forEach(add);
  PS.n=L.length;PS.ix=L;return L;
}
function psLoad(){
  if(PS.pp)return PS.pp;
  if(!D.pool||!D.pool.n||typeof fetch!=='function'||location.protocol==='file:'){PS.pp=Promise.resolve(null);return PS.pp;}   /* file: = the one-file test copy */
  PS.pp=fetch('pool.json?v='+D.pool.v).then(function(r){return r.ok?r.json():null;}).catch(function(){return null;}).then(function(j){
    if(j&&j.p&&j.p.length){
      PS.pool=j.p;j.p.forEach(function(p){if(!ALL[p.id])ALL[p.id]=p;});
      PS.ix=null;psCount();var w=document.getElementById('psw');if(PS.q||(w&&w.classList.contains('on')))psRender();
    }
    return j;
  });
  return PS.pp;
}
function psInScope(e,sc){
  if(sc==='fa')return e.s.k==='fa'||e.s.k==='wv';
  if(sc==='team')return e.s.k==='me'||e.s.k==='team';
  if(sc==='inj')return isInj(e.p)||(e.p.inj&&e.p.inj!=='ACTIVE');
  return true;
}
/* how well a player matches: whole name > last name > a word > anywhere; an NHL team's code lists his team */
function psScore(e,q,toks){
  if(e.nm===q)return 100;
  if(e.nm.indexOf(q)===0)return 90;
  if(e.last&&e.last.indexOf(q)===0)return 85;
  if(toks.every(function(t){return e.w.some(function(w){return w.indexOf(t)===0;});}))return 75;
  if(q.length>=3&&e.nm.replace(/ /g,'').indexOf(q.replace(/ /g,''))>=0)return 50;
  if(toks.length===1&&q.length>=2&&q.length<=3&&e.tm===q)return 40;
  return 0;
}
function psFind(q){
  var toks=q.split(' ').filter(Boolean),out=[];
  psIndex().forEach(function(e){var s=psScore(e,q,toks);if(s)out.push({e:e,s:s});});
  out.sort(function(a,b){return (b.s-a.s)||((b.e.p.own||0)-(a.e.p.own||0))||((b.e.p.out||0)-(a.e.p.out||0));});   /* best-known first: per-start and per-game numbers do not compare */
  return out.map(function(x){return x.e;});
}
function psMark(name,q){
  var toks=q.split(' ').filter(Boolean),w=String(name).split(' ');
  return w.map(function(x){var n=psNorm(x),hit=toks.filter(function(t){return n.indexOf(t)===0;})[0];
    if(!hit||x.length<hit.length)return esc(x);
    return '<b>'+esc(x.slice(0,hit.length))+'</b>'+esc(x.slice(hit.length));}).join(' ');
}
function psRow(e,q){
  var p=e.p,s=e.s,inj=injChip(p,'ps-tg inj');
  var blk=(s.k==='team'&&s.team&&s.team.block&&s.team.block.indexOf(p.id)>=0)?'<i class="ps-tg blk">On the block</i>':'';
  var g=p.gl!=null?p.gl+' game'+(p.gl===1?'':'s')+' left':'';
  return '<button type="button" class="ps-r" data-psid="'+p.id+'">'+avHtml(p.id,p.tm)
    +'<span class="ps-m"><span class="ps-n">'+(q?psMark(p.n,q):esc(p.n))+'</span>'
    +'<span class="ps-s"><span class="ps-st ps-k'+s.k+'">'+esc(s.t)+'</span>'+inj+blk+'</span>'
    +'<span class="ps-d">'+esc(p.pos)+' &middot; '+esc(p.tm)+(g?' &middot; '+g:'')+'</span></span>'
    +'<span class="ps-v"><b>'+f(p.out,1)+'</b><span>'+(p.grp==='G'?'per start':'per game')+'</span></span></button>';
}
var PS_RK='fh_recent_search';
function psRecent(){try{return (JSON.parse(localStorage.getItem(PS_RK)||'[]')||[]).filter(function(id){return ALL[id];});}catch(e){return [];}}
function psRemember(id){try{var r=psRecent().filter(function(x){return String(x)!==String(id);});r.unshift(+id);localStorage.setItem(PS_RK,JSON.stringify(r.slice(0,8)));}catch(e){}}
function psCount(){psIndex();var i=document.getElementById('psQ');if(i&&PS.pool)i.placeholder='Search all '+PS.n.toLocaleString('en-US')+' players';}
function psHint(){psIndex();return PS.pool?'Search all '+PS.n.toLocaleString('en-US')+' players: every team, free agents and waivers':'Search every player in the league';}
function psRender(){
  var box=document.getElementById('psRes'),host=document.getElementById('s-players-main'),w=document.getElementById('psw');if(!box||!host)return;
  var q=psNorm(PS.q),focused=w&&w.classList.contains('on');
  host.classList.toggle('ps-busy',!!q||focused);
  var sc=document.getElementById('psSc');
  if(!q){
    if(sc)sc.hidden=true;
    var rc=psRecent(),own=psOwn(),h='';
    if(focused&&rc.length){
      h='<div class="ps-hd"><span>Recent</span><button type="button" class="ps-clr" data-psclr="1">Clear</button></div><div class="ps-list">'
        +rc.map(function(id){var p=ALL[id];return psRow({p:p,s:psStat(p,own)},'');}).join('')+'</div>';
    }else if(focused)h='<div class="ps-empty">'+esc(psHint())+'.<br>Try a last name, or an NHL team like <b>EDM</b>.</div>';
    box.innerHTML=h;return;
  }
  var all=psFind(q),cnt={};
  PS_SC.forEach(function(x){cnt[x[0]]=all.filter(function(e){return psInScope(e,x[0]);}).length;});
  if(sc){sc.hidden=false;sc.innerHTML=PS_SC.map(function(x){return '<button type="button" class="ps-c'+(PS.scope===x[0]?' on':'')+'" data-pssc="'+x[0]+'">'+x[1]+(cnt[x[0]]?' <i>'+cnt[x[0]]+'</i>':'')+'</button>';}).join('');}
  var rows=all.filter(function(e){return psInScope(e,PS.scope);}),lim=PS.more?200:40;
  var h2='';
  if(!rows.length)h2=emHero('players','No '+(PS.scope==='all'?'':PS_SC.filter(function(x){return x[0]===PS.scope;})[0][1].toLowerCase()+' ')+'players match','Nothing for &ldquo;'+esc(PS.q.trim())+'&rdquo;. Check the spelling or try a last name.','gy',
    PS.scope!=='all'&&cnt.all?'<button type="button" class="ps-more" data-pssc="all">Show all '+cnt.all+' matches</button>':'');
  else{
    h2='<div class="ps-list">'+rows.slice(0,lim).map(function(e){return psRow(e,q);}).join('')+'</div>';
    if(rows.length>lim)h2+='<button type="button" class="ps-more" data-psmore="1">Show '+(Math.min(rows.length,200)-lim)+' more</button>';
  }
  if(PS.pp&&!PS.pool&&D.pool&&D.pool.n)h2+='<div class="ps-foot"><span class="spin"></span>Adding the rest of the free agents</div>';
  box.innerHTML=h2;
}
function psSet(q){PS.q=q;PS.more=false;var x=document.getElementById('psX');if(x)x.hidden=!q;psRender();}
function psFocus(){var i=document.getElementById('psQ');if(i){i.focus();psLoad();}}
/* ---------- Searches start fresh (user, 2026-12-19: "the text in player search should reset when i go to another tab no? i had
   cale makar typed in like 5 mins ago and it was still there that was kinda weird") ----------
   Leaving a page clears every search typed on it (Players, Roster, Free agents, Trade finder, Swap lab's half-typed names),
   the way iOS search fields do: you come back to the list, not to an old query. Coming back to the app after a couple of
   minutes away clears them too. What you picked stays picked (a Swap lab player, a Trade finder player): only the
   unfinished typing goes. An update mid-task still restores the field you are using (updSnap/updRestore). */
var SRCH={away:120000,hid:0};
function srchClear(root){
  if(!root)return;
  var ae=document.activeElement;
  [].forEach.call(root.querySelectorAll('input[type="search"],input[type="text"]'),function(el){
    if(el.closest('#modal'))return;
    if(el===ae)try{el.blur();}catch(e){}
    if(el.classList.contains('cbq')){var b=el.closest('.cb'),k=b&&b.getAttribute('data-kind');
      if(k&&(k==='add'?WI.addQ:WI.dropQ))bootSafe(function(){wiPick(k,k==='add'?WI.add:WI.drop);},'srch wi');
      else if(b)wiClose(b);
      return;}
    if(el.id==='psQ'){var w=document.getElementById('psw');PS.scope='all';if(w)w.classList.remove('on');
      if(el.value||PS.q){el.value='';bootSafe(function(){psSet('');},'srch ps');}else bootSafe(psRender,'srch ps');return;}
    if(!el.value)return;
    el.value='';
    try{el.dispatchEvent(new Event('input',{bubbles:true}));}catch(e){}
  });
}
window.addEventListener('visibilitychange',function(){    /* capture on window: runs before an update on return takes its snapshot */
  if(document.hidden){SRCH.hid=Date.now();return;}
  if(SRCH.hid&&Date.now()-SRCH.hid>=SRCH.away)srchClear(document.querySelector('.wrap')||document.body);
  SRCH.hid=0;
},true);
function psInit(){
  var host=document.getElementById('s-players-main');if(!host||document.getElementById('psw'))return;
  var el=document.createElement('div');el.id='psbox';
  el.innerHTML='<div class="ps-w" id="psw"><label class="ps-f">'+SF.players
    +'<input id="psQ" type="search" placeholder="Search every player" autocomplete="off" autocorrect="off" autocapitalize="words" spellcheck="false" enterkeyhint="search" aria-label="Search every player in the league">'
    +'<button type="button" class="ps-x" id="psX" hidden aria-label="Clear search"><svg viewBox="0 0 20 20"><circle cx="10" cy="10" r="10"/><path d="M6.6 6.6l6.8 6.8M13.4 6.6l-6.8 6.8"/></svg></button></label>'
    +'<button type="button" class="ps-cn" id="psCn">Cancel</button></div>'
    +'<div class="ps-sc" id="psSc" hidden></div><div id="psRes" aria-live="polite"></div>';
  host.insertBefore(el,host.firstChild);
  var i=document.getElementById('psQ'),w=document.getElementById('psw');
  i.addEventListener('focus',function(){w.classList.add('on');psLoad();psRender();});
  i.addEventListener('blur',function(){setTimeout(function(){if(document.activeElement!==i&&!PS.q){w.classList.remove('on');psRender();}},120);});
  i.addEventListener('input',function(){psSet(i.value);});
  i.addEventListener('keydown',function(e){
    if(e.key==='Enter'){e.preventDefault();var r=document.querySelector('#psRes .ps-r');if(PS.q&&r&&psNorm(PS.q).length>2&&document.querySelectorAll('#psRes .ps-r').length===1)r.click();else i.blur();}
    if(e.key==='Escape'){i.value='';psSet('');i.blur();}
  });
  document.addEventListener('click',function(e){
    var t=e.target;if(!t||!t.closest)return;
    if(t.closest('#psX')){i.value='';psSet('');i.focus();return;}
    if(t.closest('#psCn')){i.value='';PS.scope='all';w.classList.remove('on');psSet('');i.blur();return;}
    var b=t.closest('[data-pssc]');if(b){PS.scope=b.getAttribute('data-pssc');PS.more=false;psRender();return;}
    if(t.closest('[data-psmore]')){PS.more=true;psRender();return;}
    if(t.closest('[data-psclr]')){try{localStorage.removeItem(PS_RK);}catch(x){}psRender();i.focus();return;}
    b=t.closest('[data-psid]');
    if(b){var p=ALL[b.getAttribute('data-psid')];if(p){psRemember(p.id);if(document.activeElement===i)i.blur();modal(p);}return;}
    /* the round search button in the tab bar: go to Players with the keyboard up (after showTab has run) */
    if(t.closest('#bn-players'))psFocus();
  });
  psCount();
}

/* =====================================================================================================
   RANKINGS (Players > Rankings): every NHL player in order, from ranks.py. One row of pop-up filters: position (forwards can
   narrow to C, LW or RW), Projected / Season, and Everyone / Free agents / Your team. Tier headers split the list (Elite, Strong starters...).
   The rank box on a player card opens this at his position with his row highlighted.
   ===================================================================================================== */
var RKV={g:'F',pos:'all',who:'all',n:60,hl:null,by:'proj',st:'pts'};
/* Projected (default) ranks by projected points a game; Season ranks by fantasy points scored so far (2026-12-16).
   Each view shows the other rank as a small tag only when the two are far apart, so the list stays quiet. */
function rkvTot(p){return (p.ppg||0)*(p.gp||0);}
function rkvFar(a,b){return Math.abs(a-b)>=Math.max(8,0.35*Math.max(a,b));}
function rkPosName(p){return p.grp==='F'?(RK_P[p.pos]||'forwards'):(RK_G[p.grp]||['','players'])[1];}
function rkvAll(){
  var seen={},L=[];
  function add(p){if(p&&p.rk&&!seen[p.id]){seen[p.id]=1;L.push(p);}}
  (D.mine||[]).forEach(add);(D.teams||[]).forEach(function(t){t.players.forEach(add);});(D.fas||[]).forEach(add);(PS.pool||[]).forEach(add);
  return L;
}
function rkvList(){
  var own=psOwn(),byPos=RKV.g==='F'&&RKV.pos!=='all';
  var L=rkvAll().filter(function(p){return p.grp===RKV.g&&(!byPos||p.pos===RKV.pos);});
  var sp={};
  if(byPos)L.slice().sort(function(a,b){return rkvTot(b)-rkvTot(a)||String(a.n).localeCompare(String(b.n));}).forEach(function(p,i){sp[p.id]=i+1;});
  L=L.map(function(p){var pr=byPos?p.rk.p:p.rk.g,sr=byPos?sp[p.id]:p.rk.s;
    return {p:p,s:psStat(p,own),pr:pr,sr:sr,r:RKV.by==='szn'?sr:pr};});
  if(RKV.who==='fa')L=L.filter(function(e){return e.s.k==='fa'||e.s.k==='wv';});
  else if(RKV.who==='me')L=L.filter(function(e){return e.s.k==='me';});
  if(rkScout()){
    var M=rksSet()[RKV.st],min=RKV.g==='G'?3:5;
    L=L.filter(function(e){e.v=(e.p.gp||0)>=min?M[3](e.p):null;return e.v!=null&&!isNaN(e.v);});
    L.sort(function(a,b){return (b.v-a.v)||(a.pr-b.pr);});L.forEach(function(e,i){e.r=i+1;});
    return L;
  }
  L.sort(function(a,b){return a.r-b.r;});
  return L;
}
var RKV_TH=['Elite','Strong starters','Starters','Streamers','Replaceable'];
/* Scout (help levels, 2026-12-18: "columns for ice time, shots, PP share, shooting luck. Ryft rank column off"): the list is
   the stats, sorted by the one you pick, three numbers a row under labels said once in a pinned header. No Ryft rank, no
   tiers, no "Proj #" tags: those are Ryft's read. Rate stats need 5+ games (goalies 3+) so a hot week can't top a list. */
var RKS={
  F:{pts:['Points','Pts/gm','Fantasy points a game this season',function(p){return p.gp?p.ppg:null;},function(v){return f(v,2);}],
     l15:['Last 15 days','L15','Fantasy points a game, last 15 days',function(p){return (p.rgp||0)>=3?p.rec:null;},function(v){return f(v,2);}],
     toi:['Ice time','TOI','Minutes a game this season',function(p){return p.toi;},function(v){return dsMmss(v);}],
     pp:['PP share','PP%','Share of his team’s power-play time',function(p){return p.pps;},function(v){return f(v*100,0)+'%';}],
     sog:['Shots','SOG','Shots on goal a game',function(p){return p.gp&&p.sog!=null?p.sog/p.gp:null;},function(v){return f(v,1);}],
     lk:['Shooting luck','GAx','Goals above expected, from where he shoots',function(p){return p.gx;},function(v){return sgn(v,1);}]},
  G:{pts:['Points','Pts/st','Fantasy points a start this season',function(p){return p.gp?p.ppg:null;},function(v){return f(v,2);}],
     l15:['Last 15 days','L15','Fantasy points a start, last 15 days',function(p){return (p.rgp||0)>=2?p.rec:null;},function(v){return f(v,2);}],
     svs:['Saves',function(r){return r[7]?r[6]:null;},function(p){return p.gp&&p.svp&&p.svp<1?(p.ga/p.gp)*p.svp/(1-p.svp):null;},function(v){return f(v,1);}],   /* season saves a game from GA and save % (SV = GA x sv%/(1 - sv%)) */
  sv:['Save %','SV%','Saves per shot faced',function(p){return p.svp;},function(v){return svTxt(v);}],
     gsax:['Saved vs expected','GSAx','Goals saved above what his shots faced suggest',function(p){return p.gsax;},function(v){return sgn(v,1);}],
     qs:['Quality starts','QS%','Share of starts that kept his team in it',function(p){return p.qs;},function(v){return f(v*100,0)+'%';}],
     sp:['Start share','Starts','Share of his team’s starts he’s expected to get',function(p){return p.sp;},function(v){return Math.round(v*100)+'%';}]}};
var RKS_FILL={F:['pts','toi','pp','sog'],G:['pts','sv','gsax']};
function rkScout(){return typeof lvNow==='function'&&lvNow()==='scout';}
function rksSet(){var S=RKS[RKV.g==='G'?'G':'F'];if(!S[RKV.st])RKV.st='pts';return S;}
function rksCols(){var S=rksSet(),k=[RKV.st];RKS_FILL[RKV.g==='G'?'G':'F'].forEach(function(x){if(k.length<3&&k.indexOf(x)<0)k.push(x);});return k.map(function(x){return S[x];});}
function rkvTierNote(t){
  var T=rkTeams(),g=(RK_G[RKV.g]||['','players'])[1];
  return ['The top '+T+' '+g,'Start every week','Good enough to start','Worth a spot on a big week','A free agent gives about the same'][t];
}
function rkvRowS(e,C){
  var p=e.p,s=e.s,inj=injChip(p,'ps-tg inj'),own=s.k==='me'?'Yours':(s.k==='fa'?'FA':(s.k==='wv'?'Waivers':''));
  return '<button type="button" class="rkv-r rks-r'+(s.k==='me'?' me':'')+(String(RKV.hl)===String(p.id)?' hl':'')+'" data-rkvid="'+p.id+'">'
    +'<span class="rkv-n">'+e.r+'</span>'+avHtml(p.id,p.tm)
    +'<span class="ps-m"><span class="ps-n">'+esc(shortName(p.n))+'</span>'
    +'<span class="ps-d">'+esc(p.pos)+' &middot; '+esc(p.tm)+(own?' <i class="rks-o ps-k'+s.k+'">'+own+'</i>':'')+inj+'</span></span>'
    +'<span class="rks-cs">'+C.map(function(c,i){var v=c[3](p);return '<b'+(i?'':' class="on"')+'>'+(v==null||isNaN(v)?'\u2013':c[4](v))+'</b>';}).join('')+'</span></button>';
}
function rkvRow(e){
  var p=e.p,s=e.s,inj=injChip(p,'ps-tg inj');
  var szn=RKV.by==='szn';
  var v='<b>'+(szn?f(rkvTot(p),1):f(p.out,2))+'</b>';   /* "per game" / "per start" / "total" is said once, in the header */
  var sh=szn?(p.gp?' &middot; '+f(p.ppg,2)+(p.grp==='G'?' a start':' a game'):''):(p.grp==='G'&&p.rk.sh!=null?' &middot; starts '+Math.round(p.rk.sh*100)+'%':'');
  var o=szn?e.pr:e.sr;
  if(o&&rkvFar(e.pr,e.sr))inj+='<i class="ps-tg rkx">'+(szn?'Proj':'Season')+' #'+o+'</i>';
  return '<button type="button" class="rkv-r'+(s.k==='me'?' me':'')+(String(RKV.hl)===String(p.id)?' hl':'')+'" data-rkvid="'+p.id+'">'
    +'<span class="rkv-n">'+e.r+'</span>'+avHtml(p.id,p.tm)
    +'<span class="ps-m"><span class="ps-n">'+esc(p.n)+'</span>'
    +'<span class="ps-s"><span class="ps-st ps-k'+s.k+'">'+esc(s.t)+'</span>'+inj+'</span>'
    +'<span class="ps-d">'+esc(p.pos)+' &middot; '+esc(p.tm)+sh+'</span></span>'
    +'<span class="ps-v">'+v+'</span></button>';
}
/* Filters (2026-12-16, Jack: the header was "pretty busy"; picked one row): three iOS pop-up buttons, position, Projected /
   Season and who, instead of four segmented rows and an explainer sentence. What each choice means is the menu's own
   subtitle. A pill changed from its default wears the gradient. The menu opens under its pill; a tap anywhere else closes it. */
var RKV_PN={F:'Forwards',C:'C',LW:'LW',RW:'RW',D:'Defense',G:'Goalies'};   /* C / LW / RW on the pill so the row fits a 375 px phone */
function rkvPosKey(){return RKV.g==='F'&&RKV.pos!=='all'?RKV.pos:RKV.g;}
function rkvCtl(what){
  var B={proj:'Projected',szn:'Season'},W={all:'Everyone',fa:'Free agents',me:'Your team'};
  function pl(k,t,ch){return '<button type="button" class="rkv-pl'+(ch?' ch':'')+(RKV.mn===k?' open':'')+'" data-rko="'+k+'" aria-haspopup="menu" aria-expanded="'+(RKV.mn===k)+'">'+t+'<span class="mu-cv">'+MU_CV+'</span></button>';}
  var mid=rkScout()?pl('s',rksSet()[RKV.st][0],RKV.st!=='pts'):pl('b',B[RKV.by],RKV.by!=='proj');
  return '<div class="rkv-ctl"><div class="rkv-pls">'+pl('g',RKV_PN[rkvPosKey()])+mid+pl('w',W[RKV.who],RKV.who!=='all')+'</div>'+(RKV.mn?rkvMenu(RKV.mn,what):'')+'</div>';
}
function rkvMenu(k,what){
  var it,cur;
  if(k==='g'){cur=rkvPosKey();it=[['F','Forwards'],['C','Centers'],['LW','Left wings'],['RW','Right wings'],'-',['D','Defense'],['G','Goalies']];}
  else if(k==='s'){var S=rksSet();cur=RKV.st;it=Object.keys(S).map(function(x){return [x,S[x][0],S[x][2]];});}
  else if(k==='b'){cur=RKV.by;it=[['proj','Projected',RKV.g==='G'?'Points a start from here on, and share of starts':'Points a game from here on'],['szn','Season','Fantasy points scored so far']];}
  else{var gN=(RK_G[RKV.g]||['','players'])[1],w=RKV.g==='F'&&RKV.pos!=='all'?RK_P[RKV.pos]:gN;
    var one=RKV.g==='F'&&RKV.pos!=='all'?{C:'center',LW:'left wing',RW:'right wing'}[RKV.pos]:(RK_G[RKV.g]||['player'])[0];
    cur=RKV.who;it=[['all','Everyone','Every NHL '+one],['fa','Free agents','Ranked among all '+w],['me','Your team','Ranked among all '+w]];}
  return '<div class="rkv-mn'+(it.some(function(x){return x[2];})?' tw':'')+'" role="menu" data-rkmn="'+k+'">'+it.map(function(x){
    if(x==='-')return '<i class="rkv-ms"></i>';
    return '<button type="button" role="menuitemradio" aria-checked="'+(cur===x[0])+'" data-rkm="'+k+':'+x[0]+'"><span class="ck">'+(cur===x[0]?'\u2713':'')+'</span><span class="mt">'+x[1]+(x[2]?'<i>'+esc(x[2])+'</i>':'')+'</span></button>';
  }).join('')+'</div>';
}
function rkvMenuPlace(box){
  var m=box.querySelector('.rkv-mn'),b=m&&box.querySelector('.rkv-pl.open');if(!m||!b)return;
  var c=box.querySelector('.rkv-ctl'),x=b.getBoundingClientRect().left-c.getBoundingClientRect().left;   /* the pills can scroll on narrow phones */
  m.style.left=Math.max(0,Math.min(x,c.clientWidth-m.offsetWidth))+'px';
}
function rkvMenuClose(){
  if(!RKV.mn)return;RKV.mn=null;
  var box=document.getElementById('s-players-rank');if(!box)return;
  box.querySelectorAll('.rkv-pl.open').forEach(function(b){b.classList.remove('open');b.setAttribute('aria-expanded','false');});
  var m=box.querySelector('.rkv-mn');if(m){m.classList.add('out');setTimeout(function(){if(m.parentNode)m.parentNode.removeChild(m);},200);}
}
function rkvRender(){
  var box=document.getElementById('s-players-rank');if(!box)return;
  if(!rkvAll().length){box.innerHTML='<div class="rkv"><div class="ps-empty">Player rankings show up after the next data refresh.</div></div>';return;}
  var L=rkvList(),gN=(RK_G[RKV.g]||['','players'])[1],byPos=RKV.g==='F'&&RKV.pos!=='all';
  var what=byPos?RK_P[RKV.pos]:gN;
  var h='<div class="rkv">'+rkvCtl(what);
  if(!L.length)h+='<div class="ps-empty">'+(RKV.who==='me'?'None of your players are '+esc(what)+'.':'No players here.')+'</div>';
  else{
    var hi=-1;if(RKV.hl!=null)L.forEach(function(e,i){if(String(e.p.id)===String(RKV.hl))hi=i;});
    var n=Math.max(RKV.n,hi+20),lt=-1;
    h+='<div class="rkv-list">';
    if(rkScout()){
      var C=rksCols(),mn=RKV.g==='G'?'3+ starts':'5+ games';
      h+='<div class="rkv-tier rks"><div class="rks-th"><span>'+L.length+' '+esc(what)+' &middot; '+mn+'</span><span class="rks-cs">'+C.map(function(c,i){return '<em'+(i?'':' class="on"')+'>'+c[1]+'</em>';}).join('')+'</span></div><div class="rkv-g">'
        +L.slice(0,n).map(function(e){return rkvRowS(e,C);}).join('')+'</div></div></div>';
      if(L.length>n)h+='<button type="button" class="ps-more" data-rkmore="1">Show more ('+(L.length-n)+' left)</button>';
      h+='</div>';box.innerHTML=h;rkvMenuPlace(box);return;
    }
    if(RKV.by==='szn')h+='<div class="rkv-tier"><div class="rkv-th"><b class="rk-t t0">Season</b><span>Points so far</span><em class="rkv-u">Total</em></div><div class="rkv-g">';
    L.slice(0,n).forEach(function(e){
      if(RKV.by!=='szn'&&e.p.rk.t!==lt){if(lt!==-1)h+='</div></div>';lt=e.p.rk.t;h+='<div class="rkv-tier"><div class="rkv-th"><b class="rk-t t'+lt+'">'+RKV_TH[lt]+'</b><span>'+esc(rkvTierNote(lt))+'</span><em class="rkv-u">'+(RKV.g==='G'?'Per start':'Per game')+'</em></div><div class="rkv-g">';}
      h+=rkvRow(e);
    });
    h+=(RKV.by==='szn'||lt!==-1?'</div></div>':'')+'</div>';
    if(L.length>n)h+='<button type="button" class="ps-more" data-rkmore="1">Show more ('+(L.length-n)+' left)</button>';
  }
  if(PS.pp&&!PS.pool&&D.pool&&D.pool.n)h+='<div class="ps-foot"><span class="spin"></span>Adding the rest of the free agents</div>';
  h+='</div>';
  box.innerHTML=h;
  rkvMenuPlace(box);
}
function rkvLoad(){var pr=psLoad();if(pr&&pr.then)pr.then(function(){rkvRender();});}
/* from a player card: his position's list, scrolled to him, his row flashing once */
function rkvOpen(p){
  RKV.g=p.grp;RKV.pos=p.grp==='F'&&RK_P[p.pos]?p.pos:'all';RKV.who='all';RKV.by='proj';RKV.st='pts';RKV.n=60;RKV.hl=p.id;RKV.mn=null;
  sheetCloseNow();
  showTab('players/rank');rkvRender();rkvLoad();
  setTimeout(function(){
    var r=document.querySelector('#s-players-rank .rkv-r.hl');
    if(r&&r.scrollIntoView){try{r.scrollIntoView({block:'center',behavior:'smooth'});}catch(e){r.scrollIntoView();}}
    if(typeof glReset==='function')glReset();
  },140);
  setTimeout(function(){var r=document.querySelector('#s-players-rank .rkv-r.hl');if(r)r.classList.add('hl-off');},2600);
}
function rkvInit(){
  rkvRender();
  document.addEventListener('click',function(e){
    var t=e.target;if(!t||!t.closest)return;
    if(RKV.mn&&!t.closest('#s-players-rank'))rkvMenuClose();
    if(!t.closest('#s-players-rank, #snav, #bnav, #gnav'))return;
    if(t.closest('[data-go="players/rank"]')){rkvRender();rkvLoad();return;}
    if(!t.closest('#s-players-rank'))return;
    var box0=function(){return document.getElementById('s-players-rank');};
    var rkSw=function(){var bx=document.getElementById('s-players-rank');if(bx)swIn([].slice.call(bx.querySelectorAll('.rkv-list,.rkv .ps-empty,.ps-more')));};
    var b=t.closest('[data-rko]');
    if(b){var k=b.getAttribute('data-rko');if(RKV.mn===k){rkvMenuClose();return;}
      var sc=box0().querySelector('.rkv-pls'),sx=sc?sc.scrollLeft:0;RKV.mn=k;rkvRender();
      sc=box0().querySelector('.rkv-pls');if(sc&&sx){sc.scrollLeft=sx;rkvMenuPlace(box0());}return;}
    b=t.closest('[data-rkm]');
    if(b){var kv=b.getAttribute('data-rkm').split(':'),v=kv[1],was=JSON.stringify([RKV.g,RKV.pos,RKV.by,RKV.who,RKV.st]);
      if(kv[0]==='g'){if(v==='D'||v==='G'){RKV.g=v;RKV.pos='all';}else{RKV.g='F';RKV.pos=v==='F'?'all':v;}}
      else if(kv[0]==='b')RKV.by=v;else if(kv[0]==='s')RKV.st=v;else RKV.who=v;
      RKV.mn=null;
      if(JSON.stringify([RKV.g,RKV.pos,RKV.by,RKV.who,RKV.st])===was){rkvRender();return;}
      RKV.n=60;RKV.hl=null;rkvRender();rkSw();return;}
    if(RKV.mn&&!t.closest('.rkv-mn')){rkvMenuClose();return;}
    if(t.closest('[data-rkmore]')){RKV.n+=100;rkvRender();return;}
    b=t.closest('[data-rkvid]');if(b){var p=ALL[b.getAttribute('data-rkvid')];if(p)modal(p);}
  });
  if(UI._ps==='rank')rkvLoad();
}

/* ---------- Swipe from the left edge goes back (2026-12-15) ----------
   Like iOS: when a button took you to another screen (Full game plan, Try a swap, Swap, a rank on a player card...),
   swiping in from the left edge brings you back where you were, scroll position included. The page follows the finger
   and goes back past a third of the width or on a flick; otherwise it springs back. Tapping the tab bar or the
   segmented control starts fresh, like switching tabs in an iOS app. Sheets have their own edge swipe (sheet pages with
   a Back chevron), so this never runs while a sheet, the ESPN card or the tour is open. */
var NAV={st:[],bar:0,back:false};
function navNote(from,toV){
  if(NAV.back)return;
  if(Date.now()-NAV.bar<400){if(from.split('/')[0]!==toV)NAV.st=[];return;}   /* the tab bar or segmented control */
  NAV.st.push({h:from,y:window.pageYOffset||0});if(NAV.st.length>12)NAV.st.shift();
}
['pointerup','click'].forEach(function(ev){document.addEventListener(ev,function(e){var t=e.target;if(t&&t.closest&&t.closest('#bnav,#snav'))NAV.bar=Date.now();},true);});
function navBackTo(){
  var cur=UI.view+'/'+UI._ps;
  while(NAV.st.length&&NAV.st[NAV.st.length-1].h===cur)NAV.st.pop();
  return NAV.st.length?NAV.st[NAV.st.length-1]:null;
}
function navBack(){
  var to=navBackTo();if(!to)return false;NAV.st.pop();
  NAV.back=true;try{showTab(to.h);}finally{NAV.back=false;}
  window.scrollTo(0,to.y||0);requestAnimationFrame(function(){if(Math.abs((window.pageYOffset||0)-(to.y||0))>2)window.scrollTo(0,to.y||0);if(typeof glScroll==='function')glScroll();});
  return true;
}
/* The page you go back to is really there underneath while you swipe, like iOS (user, 2026-12-16: the swipe back must show
   only "the old page and the page I'm returning to", never an empty gap): a still copy of it (NU.c, the screen built with
   its own title, segmented control and scroll position) sits behind the page you are leaving, a third of the way to the
   left and dimmed, and slides into place with the finger. The page you leave carries the background and a soft shadow on
   its edge. When the swipe lands, the real screen is switched in under the finger at the same frame the copy is removed. */
var NU=null;
function nuBuild(to){
  var w=document.querySelector('.wrap');if(!w)return null;
  var pr=to.h.split('/'),v=pr[0],sb=pr[1],V=VMAP[v];if(!V)return null;sb=(sb&&V.sm[sb])?sb:(UI.sub[v]||V.subs[0].id);
  var box=document.createElement('div');box.className='nu-c';box.setAttribute('aria-hidden','true');
  var c=w.cloneNode(true);c.removeAttribute('style');c.classList.add('nu-w');
  [].forEach.call(c.querySelectorAll('script'),function(e){e.remove();});
  VIEWS.forEach(function(x){var e=c.querySelector('#v-'+x.id);if(e)e.classList.toggle('on',x.id===v);
    x.subs.forEach(function(y){var q=c.querySelector('#s-'+x.id+'-'+y.id);if(q)q.classList.toggle('on',x.id===v&&y.id===sb);});});
  [].forEach.call(c.querySelectorAll('.enter,.enter-l,.enter-r'),function(e){e.classList.remove('enter','enter-l','enter-r');});
  var lt=c.querySelector('#lhT');if(lt)lt.textContent=V.label;
  var ls=document.querySelector('#lhead .lh-sub'),cs=c.querySelector('#lhead .lh-sub');
  if(ls&&cs){var keep=ls.innerHTML,uv=UI.view;try{UI.view=v;pzHead();cs.innerHTML=ls.innerHTML;}catch(e){}finally{UI.view=uv;ls.innerHTML=keep;}}
  var sn=c.querySelector('#snav');
  if(sn){sn.innerHTML=V.subs.length>1?'<div class="thumb nt"></div>'+V.subs.map(function(y){return '<button type="button"'+(y.id===sb?' class="on"':'')+'>'+subLbl(v,y)+'</button>';}).join(''):'';}
  /* the copy keeps the real ids (the page's look is styled by them) but comes after the real page, so lookups still find the real one */
  box.appendChild(c);var dm=document.createElement('div');dm.className='nu-dim';
  var bd=document.createElement('div');bd.className='nu-bd';
  document.body.appendChild(box);document.body.appendChild(dm);document.body.appendChild(bd);
  if(sn){var th=sn.querySelector('.thumb'),on=sn.querySelector('button.on');if(th&&on){th.style.width=on.offsetWidth+'px';th.style.transform='translateX('+on.offsetLeft+'px)';}}
  box.scrollTop=to.y||0;
  bd.style.backgroundPosition='0 '+(-(window.pageYOffset||0))+'px';
  document.documentElement.classList.add('nu-on');
  return {c:box,dm:dm,bd:bd};
}
/* a screen shown again replays its entrance (the scoreboard rising...): the copy already showed it settled, so jump those to their end */
function nuSettle(){var w=document.querySelector('.wrap');if(!w||!w.getAnimations)return;
  w.getAnimations({subtree:true}).forEach(function(a){try{var t=a.effect&&a.effect.getTiming();if(t&&t.iterations!==Infinity)a.finish();}catch(e){}});}
function nuDrop(){if(!NU)return;var n=NU;NU=null;if(n.c.parentNode)n.c.remove();if(n.dm.parentNode)n.dm.remove();if(n.bd.parentNode)n.bd.remove();document.documentElement.classList.remove('nu-on');}
(function(){var S=null;
  var EL=[];   /* everything on the page that scrolls with it (title, banners, the screen), never the fixed bars */
  function els(){return EL;}
  function grab(){var w=document.querySelector('.wrap');EL=w?[].filter.call(w.children,function(el){
    return el.tagName!=='SCRIPT'&&el.offsetParent!==null&&getComputedStyle(el).position!=='fixed';}):[];}
  var EZ='cubic-bezier(.32,.72,0,1)';
  function put(x,anim){var W=window.innerWidth||390,tr=anim?'transform .34s '+EZ:'none',p=Math.min(1,x/W);
    els().forEach(function(el){el.style.transition=tr;el.style.transform=x?'translate3d('+x+'px,0,0)':'';});
    if(NU){NU.bd.style.transition=tr;NU.bd.style.transform='translate3d('+x+'px,0,0)';
      NU.c.style.transition=tr;NU.c.style.transform='translate3d('+(-0.3*W*(1-p)).toFixed(1)+'px,0,0)';
      NU.dm.style.transition=anim?'opacity .34s '+EZ:'none';NU.dm.style.opacity=(0.14*(1-p)).toFixed(3);}}
  function clear(){els().forEach(function(el){el.style.transition='';el.style.transform='';el.style.willChange='';});}
  function busy(){
    var m=document.getElementById('modal');if(m&&m.classList.contains('open'))return true;
    var ew=document.getElementById('ew');if(ew&&ew.classList.contains('open'))return true;
    if(document.documentElement.classList.contains('tour-on')||(typeof TR!=='undefined'&&TR.open))return true;
    return false;
  }
  document.addEventListener('touchstart',function(e){S=null;var p=e.touches[0];
    if(e.touches.length!==1||p.clientX>20||busy()||!navBackTo()||NU)return;
    S={x0:p.clientX,y0:p.clientY,dx:0,on:false,t:[[p.clientX,performance.now()]]};},{passive:true,capture:true});
  document.addEventListener('touchmove',function(e){if(!S)return;var p=e.touches[0],d=p.clientX-S.x0;
    if(!S.on){if(Math.abs(p.clientY-S.y0)>Math.abs(d)){S=null;return;}e.stopPropagation();if(d<8)return;S.on=true;grab();
      try{NU=nuBuild(navBackTo());}catch(x){nuDrop();}
      els().forEach(function(el){el.style.willChange='transform';});}
    e.stopPropagation();if(e.cancelable)e.preventDefault();
    S.dx=Math.max(0,d);S.t.push([p.clientX,performance.now()]);if(S.t.length>5)S.t.shift();put(S.dx);},{passive:false,capture:true});
  function end(){if(!S)return;var s=S;S=null;if(!s.on)return;
    var a=s.t[0],b=s.t[s.t.length-1],v=(a&&b&&b[1]>a[1])?(b[0]-a[0])/(b[1]-a[1]):0,W=window.innerWidth||390;
    if(s.dx>W/3||(v>0.4&&s.dx>30)){
      put(W,true);var had=!!NU;
      setTimeout(function(){
        if(had){NAV.quiet=true;try{navBack();}finally{NAV.quiet=false;}
          nuSettle();requestAnimationFrame(function(){nuSettle();clear();nuDrop();});}   /* the real screen is in place under the copy: swap at one frame */
        else{clear();if(navBack())glEnter(document.getElementById('s-'+UI.view+'-'+UI._ps),-1);}
      },RM?0:340);
    }else{put(0,true);setTimeout(function(){clear();nuDrop();},RM?0:360);}}
  document.addEventListener('touchend',end,true);document.addEventListener('touchcancel',end,true);
})();
/* ---------- Haptics: a light tap you can feel on key actions (2026-12-15) ----------
   iPhone web apps have no vibration API. The one haptic Safari gives a web page (iOS 17.4+) is the tick of a native
   switch (<input type=checkbox switch>) toggled by a real tap; a script can't fire it on its own, and there is only that
   one light tick (no success/warning patterns, nothing on a swipe or a sheet settling). So each key control gets an
   invisible label over it, wired to a hidden switch: the tap lands on the label, the click still bubbles to the control
   (every handler here uses closest()), and the switch ticks. Android phones use navigator.vibrate instead (the ESPN
   flows already send their own success/error patterns there).
   Key actions: checking off a To do item, "Do it in ESPN" and its confirm button, Keep, the Roster day strip, the
   matchup day picker, and tapping a Game log bar or its Latest button (glcTick covers the swipes where it can). Never a link (a label would swallow its navigation) and never a control that is a label already. */
var HAP={ios:!NATIVE&&(/iPad|iPhone|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1)),
  sel:'.tdc,button.tq-opt,button.tq-chip,button.ewb,button.ew-go,button.bf-ok,[data-keep],[data-rday],button.mu-dr,[data-acc],[data-icon],[data-lookm],button.glc-hit,button.glc-now',and:'[data-keep],[data-rday],button.mu-dr,[data-acc],[data-icon],[data-lookm],button.glc-hit,button.glc-now',q:0};
function hapAdd(el){
  if(el.tagName==='A'||el.tagName==='LABEL'||el.closest('label'))return;
  var l=el.lastElementChild;if(l&&l.hasAttribute&&l.hasAttribute('data-hap'))return;
  var old=el.querySelector(':scope>[data-hap]');if(old)old.remove();          /* a repaint moved it: keep it the last child */
  if(getComputedStyle(el).position==='static')el.style.position='relative';
  var lb=document.createElement('label');lb.setAttribute('data-hap','');lb.setAttribute('aria-hidden','true');lb.className='hap';
  var i=document.createElement('input');i.type='checkbox';i.setAttribute('switch','');i.tabIndex=-1;
  i.addEventListener('click',function(e){e.stopPropagation();});
  lb.appendChild(i);el.appendChild(lb);
}
function hapScan(){HAP.q=0;try{$$(HAP.sel).forEach(hapAdd);}catch(e){}}
function hapStart(){
  if(HAP.ios){
    hapScan();
    if(window.MutationObserver)new MutationObserver(function(){if(!HAP.q){HAP.q=1;requestAnimationFrame(hapScan);}}).observe(document.body,{childList:true,subtree:true});
  }else if(NATIVE||navigator.vibrate)hapWire();
}
/* ---------- Haptics in the iPhone app (and Android), the way iOS uses them (2026-12-18, Jack: "have you added all the
   haptics now that this is an app?") ----------
   The iPhone app has Apple's real haptic engine (Capacitor Haptics, through ryft.js), so every control does what the
   same control does in an Apple app, and nothing more:
     'sel'  the selection tick of a picker: tab bar, segmented controls, day pickers, menus and choice rows, Game log bars.
            Only when the choice changes: tapping what is already selected gives nothing, as in iOS.
     'tap'  a light impact: a switch flipping, checking off a To do row, Keep, opening "Do it in ESPN", the Game log scrub
            starting under your finger.
     'ok' / 'warn' / 'err'  the notification haptics: done in ESPN, your last To do row done, one of your players scores;
            part of it went in or it needs one more step; it failed (ESPN said no, a setting didn't save, a problem pop-up).
   Like iOS, nothing on scrolling, sheets opening, closing or being pulled down, pages pushing in or swiping back, and
   nothing for updates that arrive on their own. The app has no pull to refresh (it refreshes on open).
   A light haptic right after a notification one is dropped, so one moment never buzzes twice. Android gets short
   vibrations instead. The iPhone web app keeps its one tick on real taps (hapAdd above). */
var HAPK={sel:4,tap:6,ok:[8,40,8],warn:[10,60,10],err:[12,50,12,50,12]};
function hapNative(){
  if(window.RYFT&&RYFT.hap)return RYFT.hap;
  /* an install whose ryft.js predates RYFT.hap (it gets this file from the server): talk to the plugin directly */
  var C=window.Capacitor,H=C&&C.Plugins&&C.Plugins.Haptics;if(!H)return null;
  var on=false,N={ok:'SUCCESS',warn:'WARNING',err:'ERROR'},q=function(p){if(p&&p.catch)p.catch(function(){});};
  RYFT.hap=function(k){try{
    if(k==='sel'){if(!on){on=true;q(H.selectionStart());}q(H.selectionChanged());}
    else if(N[k])q(H.notification({type:N[k]}));
    else q(H.impact({style:'LIGHT'}));}catch(e){}};
  return RYFT.hap;
}
function hap(k){
  if(HAP.ios||!k)return;
  var now=Date.now(),big=k==='ok'||k==='warn'||k==='err';
  if(!big&&now-(hap.t||0)<90)return;              /* one moment, one haptic */
  hap.t=now;
  try{
    if(NATIVE){var f=hapNative();if(f){f(k);return;}}
    if(navigator.vibrate&&!NATIVE)navigator.vibrate(HAPK[k]||6);
  }catch(e){}
}
/* which tap gets which haptic (capture phase, so the control's own handler hasn't changed what is selected yet) */
var HAP_SEL='#bnav button[data-go],.tbsearch,#snav button,.pcseg button,[role="tab"],[role="option"],[role="menuitemradio"],'
  +'[data-rday],button.mu-dr,[data-acc],[data-icon],[data-lookm],[data-rv],[data-lv],button.glc-hit,button.glc-now';
function hapIsOn(b){
  return b.classList.contains('on')||b.classList.contains('sel')||b.getAttribute('aria-selected')==='true'
    ||b.getAttribute('aria-checked')==='true'||b.getAttribute('aria-current')==='page';
}
function hapWire(){
  document.addEventListener('click',function(e){
    var t=e.target;if(!t||!t.closest||e.defaultPrevented)return;   /* the click that ends a Game log scrub */
    if(t.closest('[data-keep]')){hap('tap');return;}
    var b=t.closest(HAP_SEL);
    if(b&&!b.disabled&&(b.classList.contains('glc-hit')||!hapIsOn(b)))hap('sel');
  },true);
  /* switches: a light impact as the knob flips (a pick list of checkboxes, like Trade lab's, is a selection) */
  document.addEventListener('change',function(e){
    var t=e.target;if(!t||t.type!=='checkbox')return;
    hap(t.closest('.opt')?'sel':'tap');
  },true);
}
/* Boot: first draw of every tab. It runs here, after every top-level variable above has its value (2026-11-28: it used
   to run in the middle of the file, before LIVE existed, so opening the app while a game was on crashed with "LIVE.pts").
   Each draw is guarded on its own: one section that throws must never stop the rest of the app from starting. */
function bootSafe(fn,name){try{fn();}catch(e){(window.FH_ERRS=window.FH_ERRS||[]).push(name+': '+(e&&e.message||e));try{console.error(name,e);}catch(_){}}}
TABS.forEach(function(t){$('#nav-'+t).addEventListener('click',function(){showTab(t);});});
$('#rosterQ').addEventListener('input',function(){R.q=this.value.toLowerCase();rosterRender();});
$('#faQ').addEventListener('input',function(){FA.q=this.value.toLowerCase();faRender();});
$('#faHide').addEventListener('change',function(){FA.hide=this.checked;faRender();});
$('#faGames').addEventListener('change',function(){FA.games=this.checked;faRender();});
$('#faN').addEventListener('change',function(){FA.n=+this.value;faRender();});
$('#title').textContent=D.me;
$('#sub').textContent=D.league+' \u00b7 record '+D.rec+' \u00b7 updated '+D.updated+LK.age();
[['overview',overview],['rosterRender',rosterRender],['faRender',faRender],['tradeInit',tradeInit],['leagueRender',leagueRender],
 ['plannerRender',plannerRender],['gameplanRender',gameplanRender],['streamsRender',streamsRender]].forEach(function(x){bootSafe(x[1],x[0]);});
LK.start();
/* ---------- a push that names a screen opens it (the morning matchup update: ?open=matchup) ----------
   Cold start: the address carries ?open=..., which is then wiped so a reload doesn't reopen it. App already running:
   the service worker posts {fh:'open'} to it. Only "matchup" for now: your own matchup sheet (yours is always first). */
function pushOpen(what){
  if(what!=='matchup'||!(D.sb&&D.sb.games&&D.sb.games.length))return;
  if(SH.open&&document.getElementById('muPage')){muGo(0);return;}
  showTab('today');
  setTimeout(function(){muOpen(0);},250);
}
function pushOpenStart(){
  if(NATIVE)RYFT.onPushOpen=function(url){var m=/[?&]open=(\w+)/.exec(url||'');if(m)pushOpen(m[1]);};   /* a tapped alert */
  var m=/[?&]open=(\w+)/.exec(location.search);
  if(m){
    try{history.replaceState(null,'',location.pathname+location.search.replace(/([?&])open=\w+&?/,'$1').replace(/[?&]$/,'')+location.hash);}catch(e){}
    setTimeout(function(){pushOpen(m[1]);},400);
  }
  if('serviceWorker' in navigator){
    navigator.serviceWorker.addEventListener('message',function(e){var d=e.data||{};if(d.fh==='open')pushOpen(d.what);});
  }
}
/* Opening moment (user, 2026-12-16, picked "B · Alive": opening the app should feel as premium as the sign-in page).
   Only on a real open of Today: the header and each section rise in with the sign-in's motion, the page glow fades up,
   your scores roll up from zero like a live score and both team colors glow once. The nav bar and tab bar are there
   from the first frame, so it never feels slower. Never on a tab switch, a background reload (FH_RELOAD) or with
   reduced motion. html.op-play drives the CSS ("Opening moment" in app.css) and comes off once it's done, so a
   re-render later never replays it. */
function opIntro(){
  if(RM||window.FH_RELOAD||document.hidden||UI.view!=='today'||(window.scrollY||0)>8||cfgRetDue())return;
  var R=document.documentElement;R.classList.add('op-play');
  [].forEach.call(document.querySelectorAll('#v-today .sb-sc .num[data-cu]'),function(el){   /* the roll replaces the count-up */
    var v=parseFloat(el.getAttribute('data-cu'));if(isNaN(v))return;var t=f(v,+(el.getAttribute('data-dec')||0));
    el._cuStop=1;el.textContent=t.replace(/\d/g,'0');
    setTimeout(function(){if(el.isConnected&&el.textContent===t.replace(/\d/g,'0'))rlSet(el,t);else if(el.isConnected&&!el._rl)el.textContent=t;},260);});
  setTimeout(function(){R.classList.remove('op-play');},1900);
}
/* ---------- no pinch zoom, double-tap zoom, text selection or image drag (iOS ignores the viewport tag) ---------- */
(function(){
  var stop=function(e){e.preventDefault();};
  ['gesturestart','gesturechange','gestureend'].forEach(function(t){document.addEventListener(t,stop,{passive:false});});
  document.addEventListener('dblclick',stop,{passive:false});
  document.addEventListener('selectstart',function(e){if(!(e.target.closest&&e.target.closest('input,textarea,[contenteditable=true]')))e.preventDefault();});
  document.addEventListener('dragstart',stop);
  document.addEventListener('contextmenu',function(e){if(!(e.target.closest&&e.target.closest('input,textarea')))e.preventDefault();});
})();
bootSafe(appStart,'appStart');
bootSafe(uiStart,'uiStart');bootSafe(psInit,'psInit');bootSafe(function(){showTab((location.hash||'').slice(1));},'showTab');bootSafe(rkvInit,'rkvInit');setTimeout(function(){bootSafe(hlSync,'hlSync');},5000);
bootSafe(ewResume,'ewResume');bootSafe(espnSync,'espnSync');
bootSafe(updStart,'updStart');bootSafe(hapStart,'hapStart');bootSafe(lvStart,'lvStart');
bootSafe(pushOpenStart,'pushOpenStart');
bootSafe(opIntro,'opIntro');bootSafe(wmMaybe,'wmMaybe');bootSafe(tourMaybe,'tourMaybe');bootSafe(cfgReturn,'cfgReturn');
(function(){var k=document.getElementById('fhsk');if(!k)return;k.classList.add('out');setTimeout(function(){if(k.parentNode)k.parentNode.removeChild(k);},RM?0:320);})();   /* first-ever open: the skeleton fades away */
bootSafe(function(){var w=function(){glLoad();psLoad();setTimeout(function(){bootSafe(tfWarm,'tfWarm');},2500);};if(window.requestIdleCallback)requestIdleCallback(w,{timeout:4000});else setTimeout(w,2500);},'warm');   /* player cards and search open with their data already here */
window.FH_UP=1;try{sessionStorage.removeItem('fh_boot');}catch(e){}   /* the loader's watchdog: the app has drawn */
})();
