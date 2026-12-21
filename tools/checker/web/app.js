'use strict';
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = n => (+n || 0).toLocaleString();
const ST = {ok:'Working', blocked:'Blocked', broken:'No video', dead:'Dead', unknown:'Error'};
const TIP = {ok:'Video data received', blocked:'401/403 — may still play in an app', broken:'Manifest but no video',
             dead:'404 or host not found', unknown:'Timeout or server error'};
const COLOR = s => getComputedStyle(document.documentElement).getPropertyValue('--' + s).trim();
const KIND = {m3u:'m3u', xtream:'xt', stalker:'st', text:'m3u', many:'many'};
const KNAME = {m3u:'M3U', xtream:'Xtream', stalker:'Stalker'};
const PAGE = 300;

const state = {mode:'m3u', links:[], job:null, rows:[], since:0, shown:new Set(Object.keys(ST)),
               sortK:'i', sortD:1, limit:PAGE, sel:-1, timer:null, btimer:null, batch:null};

/* ---------- helpers ---------- */
let toastT;
function toast(m){const t=$('#toast');t.textContent=m;t.classList.add('show');clearTimeout(toastT);toastT=setTimeout(()=>t.classList.remove('show'),1700);}
function status(m, err){const s=$('#status');s.hidden=!m;s.classList.toggle('err',!!err);$('#stxt').textContent=m||'';}
async function post(u,b){const r=await fetch(u,{method:'POST',body:JSON.stringify(b)});return r.json();}
const copy = (t,msg='Copied') => navigator.clipboard.writeText(t).then(()=>toast(msg));
const height = r => parseInt(r.resolution) || 0;
const clean = list => (list||[]).filter(x => x[2] !== '' && x[2] != null);
function showOnly(...ids){['welcome','batch','acc','res'].forEach(id=>$('#'+id).hidden=!ids.includes(id));}

/* ---------- theme ---------- */
const themes=['auto','dark','light'];
function setTheme(t){document.documentElement.dataset.theme=t;localStorage.setItem('theme',t);}
setTheme(localStorage.getItem('theme')||'auto');
$('#theme').onclick=()=>{const t=themes[(themes.indexOf(document.documentElement.dataset.theme)+1)%3];setTheme(t);toast('Theme: '+t);if(state.rows.length)render();};

/* ---------- detection ---------- */
let dt=null;
function detect(){clearTimeout(dt);dt=setTimeout(async()=>{
  const v=$('#src').value;let d={kind:'',links:[]};
  if(v.trim()){try{d=await post('/api/detect',{text:v});}catch(e){}}
  const links=state.links=d.links||[];state.mode=KIND[d.kind]||'m3u';let note='Waiting for input';
  if(d.kind==='many'){const c={};links.forEach(l=>c[l.kind]=(c[l.kind]||0)+1);
    note=`${links.length} links — `+Object.entries(c).map(([k,n])=>`${n} ${KNAME[k]}`).join(', ');}
  else if(d.kind==='xtream'){const l=links[0];let s=l.url.replace(/\/(get|player_api)\.php.*$/,'').replace(/\/$/,'');
    try{s=new URL(l.url).origin;}catch(e){}$('#xs').value=s;$('#xu').value=l.user;$('#xp').value=l.pass;note='Xtream account detected';}
  else if(d.kind==='stalker'){if(links[0].mac)$('#sm').value=links[0].mac;note=links[0].mac?'Stalker portal + MAC detected':'Stalker portal — add the MAC address';}
  else if(d.kind==='m3u')note='M3U playlist link';
  else if(d.kind==='text')note=`Pasted playlist — ${fmt((v.match(/^#EXTINF/gm)||[]).length)} entries`;
  const m=state.mode;
  $$('.kind').forEach(t=>t.classList.toggle('on',d.kind==='many'?links.some(l=>KIND[l.kind]===t.dataset.k):!!d.kind&&t.dataset.k===m));
  $('#dtxt').textContent=note;
  $('#detected').hidden=d.kind!=='many';
  $('#detected').innerHTML=d.kind==='many'?links.slice(0,6).map(l=>`<span class="chip"><span class="kind on">${KNAME[l.kind]}</span><span>${esc(mask(l.line,l.pass))}</span></span>`).join('')+(links.length>6?`<span class="chip more">+${links.length-6} more</span>`:''):'';
  $('#x-xt').hidden=m!=='xt';$('#x-st').hidden=m!=='st';
  $('#golbl').textContent={m3u:'Check streams',xt:'Get account info',st:'Check portal',many:`Check ${links.length} links`}[m];
  $('#go2').hidden=m!=='xt';},200);}
const mask=(s,p)=>p?String(s).split(p).join('•••'):String(s);

/* ---------- input & options ---------- */
$('#src').addEventListener('input',detect);
$('#optb').onclick=()=>{const o=$('#x-opt');o.hidden=!o.hidden;$('#optb').classList.toggle('on',!o.hidden);};
$('#eye').onclick=()=>{const p=$('#xp');p.type=p.type==='password'?'text':'password';};
$('#w').oninput=()=>$('#wv').textContent=$('#w').value;
$('#to').oninput=()=>$('#tov').textContent=$('#to').value+'s';
function seg(el,cb){el.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
  el.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));cb&&cb(b.dataset.v);});}
seg($('#lim'));
const limit=()=>+$('#lim .on').dataset.v;
const readFile=f=>{const r=new FileReader();r.onload=()=>{$('#src').value=r.result;detect();toast(`Loaded ${f.name}`);};r.readAsText(f);};
$('#file').onchange=e=>e.target.files[0]&&readFile(e.target.files[0]);
const box=$('#box');let dragN=0;
box.addEventListener('dragenter',e=>{e.preventDefault();dragN++;box.classList.add('drop');});
box.addEventListener('dragover',e=>e.preventDefault());
box.addEventListener('dragleave',()=>{if(--dragN<=0){dragN=0;box.classList.remove('drop');}});
box.addEventListener('drop',e=>{e.preventDefault();dragN=0;box.classList.remove('drop');const f=e.dataTransfer.files[0];f&&readFile(f);});

document.addEventListener('keydown',e=>{
  if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();$('#go').click();return;}
  if(e.key==='Escape'){closeDrawer();closeHistory();$('#exm').classList.remove('open');return;}
  const typing=/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);if(typing)return;
  if(e.key==='/'&&!$('#res').hidden){e.preventDefault();$('#q').focus();}
  else if(e.key==='/'&&!$('#batch').hidden){e.preventDefault();$('#gq').focus();}
  else if(e.key==='o'||e.key==='O')$('#optb').click();
  else if(e.key==='t'||e.key==='T')$('#theme').click();
  else if(e.key==='h'||e.key==='H')openHistory();
});

/* ---------- actions ---------- */
const opts=()=>({workers:+$('#w').value,timeout:+$('#to').value,limit:limit(),live_only:$('#live').checked});
function busy(b){$('#go').disabled=$('#go2').disabled=b;}
function reset(){clearTimeout(state.timer);clearTimeout(state.btimer);closeDrawer();$('#hnote').hidden=true;}

$('#go').onclick=async()=>{
  const v=$('#src').value.trim(),m=state.mode;
  if(!v&&m!=='xt'){status('Paste a link or a playlist first.',true);$('#src').focus();return;}
  busy(true);reset();showOnly();
  try{
    if(m==='many')await runBatch();
    else if(m==='xt'){status('Contacting the server… counting channels can take up to a minute on big servers');
      showAcc(await post('/api/xtream/info',{server:$('#xs').value,user:$('#xu').value,pass:$('#xp').value}),'Xtream account');}
    else if(m==='st'){if(!$('#sm').value.trim()){status('Enter the MAC address for this portal.',true);$('#sm').focus();return;}
      status('Logging in to the portal…');
      showAcc(await post('/api/stalker/info',{portal:(state.links[0]||{}).url||v,mac:$('#sm').value}),'Stalker portal');}
    else{status('Downloading the playlist…');begin(await post('/api/m3u',{source:v,...opts()}));}
  }catch(e){status('Could not reach the checker. Is the script still running?',true);}
  finally{busy(false);}
};
$('#go2').onclick=async()=>{busy(true);reset();status('Downloading the channel list…');
  const u=`${$('#xs').value.replace(/\/$/,'')}/get.php?username=${encodeURIComponent($('#xu').value)}&password=${encodeURIComponent($('#xp').value)}&type=m3u_plus&output=ts`;
  const o=opts();if(!o.limit)o.limit=500;
  try{begin(await post('/api/m3u',{source:u,...o,live_only:true}));}catch(e){status('Could not reach the checker.',true);}finally{busy(false);}};

/* ---------- categories ---------- */
const CAT_T={Live:'📡 Live TV',VOD:'🎬 Movies',Series:'📺 Series'};
const catKinds=c=>Object.keys(CAT_T).filter(k=>c&&c[k]&&c[k].length);
const hl=(t,q)=>{t=String(t);const i=q?t.toLowerCase().indexOf(q):-1;
  return i<0?esc(t):esc(t.slice(0,i))+'<mark>'+esc(t.slice(i,i+q.length))+'</mark>'+esc(t.slice(i+q.length));};
const catChips=(list,q='')=>{const l=(list||[]).filter(([n])=>!q||String(n).toLowerCase().includes(q));
  return l.length?l.map(([n,c])=>`<span class="cat ${c===0?'zero':''}">${hl(n,q)}${c!=null?`<b>${fmt(c)}</b>`:''}</span>`).join(''):'<span class="muted">No matches</span>';};
let gq='';   // global filter, lower case
const catHits=cats=>gq?catKinds(cats).reduce((n,k)=>n+cats[k].filter(([c])=>String(c).toLowerCase().includes(gq)).length,0):0;
const catSummary=c=>catKinds(c).map(k=>`${c[k].length} ${k==='Live'?'live':k==='VOD'?'movie':'series'}`).join(' · ')+' categories';
/* a categories box with Live / Movies / Series tabs and a filter; returns its html and wires it once mounted */
const CATSTATE=new Map();   // key -> {cur, q, scroll}: survives the list being redrawn while a check runs
const COUNTING=new Set();
function catBox(el,cats,{title=true,search=true,key=null,line=''}={}){
  const kinds=catKinds(cats);if(!kinds.length){el.innerHTML='';return false;}
  const mem=key!=null?(CATSTATE.get(key)||{}):{};
  let cur=kinds.includes(mem.cur)?mem.cur:(gq&&kinds.find(k=>cats[k].some(([c])=>String(c).toLowerCase().includes(gq))))||kinds[0],q=mem.q||'';
  const save=()=>{if(key!=null)CATSTATE.set(key,{...(CATSTATE.get(key)||{}),cur,q,scroll:list.scrollTop});};
  el.innerHTML=`<div class="cat-head">${title?'<h3>Categories</h3>':''}<div class="seg">${kinds.map(k=>`<button data-v="${k}" class="${k===cur?'on':''}">${CAT_T[k]} <b>${cats[k].length}</b></button>`).join('')}</div>
    ${search?'<div class="sp"></div><div class="search"><input placeholder="Filter categories"></div><button class="btn ghost sm" data-cc>Copy</button>':''}</div><div class="cat-list"></div>`;
  const list=el.querySelector('.cat-list');
  const draw=()=>{list.innerHTML=catChips(cats[cur],(q||gq).toLowerCase());
    /* Stalker movie / series counts cost one request per category: count only when asked */
    if(!line||cur==='Live')return;
    const f=(q||gq).toLowerCase(),shown=cats[cur].filter(([n])=>!f||String(n).toLowerCase().includes(f));
    const missing=shown.filter(c=>c[1]==null);if(!missing.length)return;
    const ck=line+'|'+cur;
    if(COUNTING.has(ck)){list.insertAdjacentHTML('afterbegin',`<div class="counting"><div class="spin"></div>Counting items… this can take a while on big portals</div>`);return;}
    const n=missing.length,secs=Math.max(2,Math.round(n/4*0.4));
    list.insertAdjacentHTML('afterbegin',`<div class="counting"><button class="btn sec sm" data-count>Count items</button>
      <span>${f?`in ${n} matching categor${n===1?'y':'ies'}`:`in all ${n} categories`} · about ${secs}s</span></div>`);
    list.querySelector('[data-count]').onclick=()=>{
      COUNTING.add(ck);const kind=cur,only=f?missing.map(c=>c[0]):null;draw();
      post('/api/categories',{line,kind,only}).then(d=>{COUNTING.delete(ck);
        if(d.counts){let got=0;cats[kind].forEach(c=>{if(d.counts[c[0]]!=null){c[1]=d.counts[c[0]];got++;}});
          if(!got)toast('The portal did not report item counts');}
        else toast(d.error||'Could not count items');
        if(el.isConnected)draw();})
      .catch(()=>{COUNTING.delete(ck);toast('Could not count items');if(el.isConnected)draw();});};};
  seg(el.querySelector('.seg'),v=>{cur=v;draw();list.scrollTop=0;save();});
  const inp=el.querySelector('input');
  if(inp){inp.value=q;inp.oninput=()=>{q=inp.value;draw();save();};}
  list.onscroll=save;
  const cc=el.querySelector('[data-cc]');if(cc)cc.onclick=()=>copy(cats[cur].map(([n,c])=>c!=null?`${n} (${c})`:n).join('\n'),'Categories copied');
  draw();if(mem.scroll)list.scrollTop=mem.scroll;
  if(inp&&mem.focus){inp.focus();inp.setSelectionRange(mem.caret,mem.caret);}
  return true;
}
/* before a redraw, note which category filter has focus and where the caret is */
function rememberFocus(){const a=document.activeElement,box=a&&a.closest&&a.closest('[data-ckey]');
  CATSTATE.forEach(v=>v.focus=false);
  if(box&&a.tagName==='INPUT'){const v=CATSTATE.get(box.dataset.ckey)||{};CATSTATE.set(box.dataset.ckey,{...v,focus:true,caret:a.selectionStart});}}

/* ---------- batch (many links) ---------- */
let bfilter='all',bview=null,bsort={k:'i',d:1},bopen=new Set();
seg($('#bfilter'),v=>{bfilter=v;state.batch&&drawBatch(state.batch);});
let gqt;$('#gq').oninput=()=>{clearTimeout(gqt);gqt=setTimeout(()=>{gq=$('#gq').value.trim().toLowerCase();state.batch&&drawBatch(state.batch);},150);};
$('#gq').onkeydown=e=>{if(e.key==='Escape'){$('#gq').value='';gq='';state.batch&&drawBatch(state.batch);}};
$('#bsort').onchange=()=>{const [k,d]=$('#bsort').value.split(':');bsort={k,d:+d};state.batch&&drawBatch(state.batch);};
const syncSort=()=>{const v=`${bsort.k}:${bsort.d}`,o=[...$('#bsort').options].find(o=>o.value===v);
  if(!o){let x=$('#bsort').querySelector('[data-custom]');if(!x){x=document.createElement('option');x.dataset.custom=1;$('#bsort').append(x);}
    x.value=v;x.textContent='Sort: '+((BCOLS.find(c=>c[0]===bsort.k)||[])[1]||bsort.k)+(bsort.d<0?' ↓':' ↑');}
  $('#bsort').value=v;};
const BKEY={i:o=>o.i,link:o=>String(macOf(o.x,o.l)||o.l.url||''),ok:o=>o.x?(o.x.ok?1:0):-1,
  days:o=>o.x?(daysOf(o.x)??-9999):-99999,live:o=>num(sval(o.x,'Live Channels')),vod:o=>num(sval(o.x,'VOD')),
  series:o=>num(sval(o.x,'Series')),cats:o=>((o.x&&o.x.categories&&o.x.categories.Live)||[]).length,
  conn:o=>num(sval(o.x,'Max Connections')),s:o=>o.x?+o.x.seconds:1e9};
/* links in the current tab, in the chosen order; links still being checked go last */
function ordered(res,{tab=bfilter,sort=bsort}={}){
  const keep=x=>tab==='all'||(x&&(tab==='ok'?x.ok:!x.ok));
  const match=o=>!gq||(o.x&&(catHits(o.x.categories)>0||[macOf(o.x,o.l),o.x.url,o.l.line,why(o.x)].join(' ').toLowerCase().includes(gq)));
  const rows=res.map((x,i)=>({x,i,l:state.links[i]||{}})).filter(o=>(!o.x?tab==='all'&&!gq:keep(o.x))&&match(o));
  const key=BKEY[sort.k]||BKEY.i;
  return rows.sort((a,b)=>{if(!a.x!==!b.x)return a.x?-1:1;const p=key(a),q=key(b);
    return((typeof p==='string'?p.localeCompare(q):p-q)*sort.d)||a.i-b.i;});
}
seg($('#bview'),v=>{bview=v;state.batch&&drawBatch(state.batch);});
async function runBatch(){
  showOnly('batch');$('#cards').innerHTML='';$('#btbody').innerHTML='';bopen=new Set();CATSTATE.clear();state.bsig='';status('Checking links…');
  const n=state.links.length;bview=n>6?'table':'cards';
  $$('#bview button').forEach(b=>b.classList.toggle('on',b.dataset.v===bview));
  const d=await post('/api/batch',{text:$('#src').value});if(d.error){status(d.error,true);return;}
  if(d.total<n)toast(`Checking the first ${d.total} of ${n} links`);
  const poll=async()=>{let r;try{r=await(await fetch('/api/batch/'+d.batch)).json();}catch(e){status('Lost connection to the checker.',true);return;}
    const sig=r.results.map(x=>x?1:0).join('');
    state.batch=r;if(sig!==state.bsig){state.bsig=sig;drawBatch(r);}
    if(r.done<r.total){status(`Checking links — ${r.done} of ${r.total} done`);state.btimer=setTimeout(poll,1000);}else status('');};
  poll();
}
/* values that carry no information for this account */
const junk=v=>v===''||v==null||v===0||/^(0|n\/a|unknown|none)$/i.test(String(v).trim())||/^0000-00-00/.test(String(v));
const sval=(x,k)=>(clean(x&&x.summary).find(r=>r[1]===k)||[])[2];
const why=x=>x.error||String(sval(x,'Status')||'').replace(/^[✅❌]\s*/,'');
const daysOf=x=>{if(x.days_left!=null)return x.days_left;const m=String(sval(x,'Expiry')||'').match(/\((\d+) days left\)/);return m?+m[1]:null;};
const daysChip=d=>d==null?'':`<span class="days ${d<0?'bad':d<7?'bad':d<30?'warn':''}">${d<0?'expired':d+'d left'}</span>`;
const dateOnly=v=>String(v||'').replace(/\s*\(.*\)/,'').replace(/,?\s*\d{1,2}:\d{2}(:\d{2})?\s*(am|pm)?$/i,'');
const num=v=>{const n=parseInt(String(v??'').replace(/,/g,''));return isNaN(n)?-1:n;};
const macOf=(x,l)=>((x&&x.url||'').match(/MAC\s+(\S+)/)||[])[1]||(l&&l.mac)||'';
/* ---------- copy formats ---------- */
const HANDLED=new Set(['Status','Portal','Host','Port','Expiry','Live Channels','VOD','Series','Movies & Series',
  'Max Connections','Active Connections','Created']);
const now=()=>new Date().toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'});
const sv=(x,k)=>{const v=sval(x,k);return junk(v)||/^unknown$/i.test(String(v))?'':String(v);};
const statusLine=x=>x.error?'❌ '+x.error:x.ok?'✅ Working':'❌ '+(why(x)||'Not working');
const expLine=x=>{const e=sv(x,'Expiry'),d=daysOf(x);if(!e)return '';
  return dateOnly(e)+(d==null?'':d<0?' (expired)':` (${d} day${d===1?'':'s'} left)`);};
const splitUrl=x=>{const [link,mac]=String(x.url||'').split(/\s+·\s+MAC\s+/);return {link:link||'',mac:mac||''};};
/* ---------- copy: every part can be switched on or off ---------- */
const CP_PRESETS={
  full:  {header:1,status:1,link:1,mac:1,expiry:1,counts:1,conn:1,details:1,catsum:1,catnames:0,catcounts:1,layout:'block'},
  cats:  {header:1,status:1,link:1,mac:1,expiry:1,counts:1,conn:1,details:1,catsum:1,catnames:1,catcounts:1,layout:'block'},
  urlmac:{header:0,status:0,link:1,mac:1,expiry:0,counts:0,conn:0,details:0,catsum:0,catnames:0,catcounts:0,layout:'line'},
  line:  {header:1,status:1,link:0,mac:1,expiry:1,counts:1,conn:0,details:0,catsum:0,catnames:0,catcounts:0,layout:'line'},
  md:    {header:1,status:1,link:0,mac:1,expiry:1,counts:1,conn:1,details:0,catsum:1,catnames:0,catcounts:0,layout:'md'},
};
const CP_NAMES={full:'Full summary',cats:'With categories + counts',urlmac:'URL + MAC only',line:'One line each',md:'Markdown table'};
const CP_KEYS=['header','status','link','mac','expiry','counts','conn','details','catsum','catnames','catcounts'];
let cpo;try{cpo={...CP_PRESETS.full,...JSON.parse(localStorage.getItem('copyOpts')||'{}')};}catch(e){cpo={...CP_PRESETS.full};}
/* link without secrets for display; original line (portal + MAC / full link) for pasting back */
function parts(x){const {link,mac}=splitUrl(x);
  if(x.kind==='stalker'){const m=String(x.line||'').match(/https?:\/\/\S+/);return {link:m?m[0]:link,mac};}
  return {link:x.line||link,mac:''};}
const countParts=x=>[['📺 Live',sv(x,'Live Channels')],['🎬 Movies',sv(x,'VOD')||sv(x,'Movies & Series')],['🎞️ Series',sv(x,'Series')]].filter(c=>c[1]);
function catLines(x,o){const L=[],kinds=catKinds(x.categories);
  if(o.catsum&&kinds.length)L.push((o.q?'🗂️ Matching categories: ':'🗂️ Categories: ')+kinds.map(k=>`${x.categories[k].length} ${k==='Live'?'live':k==='VOD'?'movie':'series'}`).join(' · '));
  if(o.q&&!o.catnames&&kinds.length){const m=[];kinds.forEach(k=>x.categories[k].forEach(([n,c])=>m.push(c!=null&&o.catcounts?`${n} (${fmt(c)})`:n)));
    L.push(`🔎 Matching “${o.q}”: ${m.slice(0,20).join(', ')}${m.length>20?` … +${m.length-20} more`:''}`);}
  if(o.catnames)kinds.forEach(k=>{L.push('',`${CAT_T[k]} categories (${x.categories[k].length}):`);
    x.categories[k].forEach(([n,c])=>L.push(`  • ${n}${o.catcounts&&c!=null?` — ${fmt(c)}`:''}`));});
  return L;}
function acctText(x,o=cpo){
  const {link,mac}=parts(x),L=[],add=(icon,k,v)=>{if(v!==''&&v!=null)L.push(`${icon} ${k}: ${v}`);};
  if(o.status)L.push(`${(KNAME[x.kind]||'Link').toUpperCase()} · ${statusLine(x)}`);
  if(o.link)add('🌐',x.kind==='stalker'?'Portal':x.kind==='xtream'?'Server':'Playlist',x.kind==='stalker'?link:splitUrl(x).link);
  if(o.mac)add('🔑','MAC',mac);
  if(x.error)return L.join('\n');
  if(o.expiry)add('📅','Expires',expLine(x));
  if(o.counts){const c=countParts(x);if(c.length)L.push(c.map(([k,v])=>`${k} ${v}`).join(' · '));}
  if(o.conn){const act=sv(x,'Active Connections'),max=sv(x,'Max Connections');add('👥','Connections',max?(act!==''?`${act} / ${max} in use`:`max ${max}`):'');}
  if(o.details)clean(x.summary).filter(([,k,v])=>!HANDLED.has(k)&&!junk(v)).forEach(([i,k,v])=>add(i,k,v));
  L.push(...catLines(x,o));
  return L.join('\n');
}
function lineText(x,o){
  const {link,mac}=parts(x);
  const id=[o.link?link:'',o.mac?mac:''].filter(Boolean).join(' ');
  const onlyId=!o.status&&!o.expiry&&!o.counts&&!o.conn&&!o.catsum;
  if(onlyId)return id;                               // exactly what the checker or a player accepts
  const f=[id||(!o.link&&!o.mac?'':'')];
  if(x.error||!x.ok)f.push(x.error||why(x));
  else{if(o.expiry&&expLine(x))f.push(expLine(x));
    if(o.counts)countParts(x).forEach(([k,v])=>f.push(`${v} ${k.split(' ')[1].toLowerCase()}`));
    if(o.conn&&sv(x,'Max Connections'))f.push(`max ${sv(x,'Max Connections')} conn`);
    if(o.catsum){const n=((x.categories||{}).Live||[]).length;if(n)f.push(`${n} live categories`);}}
  return (o.status?(x.ok?'✅ ':'❌ '):'')+f.filter(Boolean).join('  ·  ');
}
const cardText=x=>acctText(x);
const RULE='━━━━━━━━━━━━━━━━━━━━';
function batchHeader(list,o={}){if(list.length===1)return `IPTV check · ${now()}`;const ok=list.filter(r=>r.x.ok).length,bad=list.length-ok;
  const status=o.f?o.f.status:bfilter,q=o.f?o.f.q.trim():'';
  const tot=[ok?`✅ ${ok} working`:'',bad?`❌ ${bad} not working`:''].filter(Boolean).join(' · ');
  const scope=[status==='ok'&&!bad?'':status==='ok'?'working only':status==='bad'&&ok?'not working only':'',q?`categories “${q}”`:''].filter(Boolean).join(', ');
  return `IPTV check · ${now()}\n${list.length} accounts · ${tot}${scope?` (${scope})`:''}`;}
const mdCell=v=>String(v??'').replace(/\|/g,'\\|')||'–';
function mdText(list,o){
  const cols=[['#',(x,n)=>n+1]];
  if(o.mac||(!o.link))cols.push(['Account',x=>{const {link,mac}=parts(x);return mac||splitUrl(x).link;}]);
  if(o.link)cols.push([list.some(o=>o.x.kind==='stalker')?'Portal':'Link',x=>x.kind==='stalker'?parts(x).link:splitUrl(x).link]);
  if(o.status)cols.push(['Status',x=>x.ok?'✅ Working':'❌ '+(x.error||why(x))]);
  if(o.expiry)cols.push(['Expires',x=>dateOnly(sv(x,'Expiry'))],['Days left',x=>{const d=daysOf(x);return d==null?'':d<0?'expired':d;}]);
  if(o.counts)cols.push(['Live',x=>sv(x,'Live Channels')],['Movies',x=>sv(x,'VOD')||sv(x,'Movies & Series')],['Series',x=>sv(x,'Series')]);
  if(o.conn)cols.push(['Max conn',x=>sv(x,'Max Connections')]);
  if(o.catsum)cols.push(['Live categories',x=>((x.categories||{}).Live||[]).length||'']);
  const right=new Set(['#','Days left','Live','Movies','Series','Max conn','Live categories']);
  return `| ${cols.map(c=>c[0]).join(' | ')} |\n|${cols.map(c=>right.has(c[0])?'---:':'---').join('|')}|\n`+
    list.map(({x},n)=>`| ${cols.map(c=>mdCell(c[1](x,n))).join(' | ')} |`).join('\n');
}
/* keyword list: "nba, us|, -adult" -> any of the plain terms, none of the "-" terms */
function termTest(q){const t=String(q||'').toLowerCase().split(',').map(x=>x.trim()).filter(Boolean);
  const inc=t.filter(x=>!x.startsWith('-')),exc=t.filter(x=>x.startsWith('-')).map(x=>x.slice(1).trim()).filter(Boolean);
  return n=>{n=String(n).toLowerCase();return(!inc.length||inc.some(x=>n.includes(x)))&&!exc.some(x=>n.includes(x));};}
function shapeCats(cats,f){const ok=termTest(f.q),out={};
  for(const k of Object.keys(CAT_T)){if(!cats||!cats[k]||!f.kinds[k])continue;
    let l=cats[k].filter(([n])=>ok(n));
    if(f.catsort==='az')l=[...l].sort((a,b)=>String(a[0]).localeCompare(String(b[0])));
    else if(f.catsort==='items')l=[...l].sort((a,b)=>(b[1]??-1)-(a[1]??-1));
    if(l.length)out[k]=l;}
  return out;}
function copyText(list,o=cpo){
  if(o.f){const f=o.f;list=list.map(r=>({...r,x:{...r.x,categories:shapeCats(r.x.categories,f)}}));
    if(f.q&&f.onlyHits)list=list.filter(r=>catKinds(r.x.categories).length);
    o={...o,q:f.q.trim(),f};}
  const head=o.header?batchHeader(list,o):'';
  let body;
  if(o.layout==='line')body=list.map(({x})=>lineText(x,o)).filter(Boolean).join('\n');
  else if(o.layout==='md')body=mdText(list,o);
  else body=list.map(({x})=>acctText(x,o)).join(list.length>1?'\n'+RULE+'\n':'\n');
  return head?(o.layout==='block'&&list.length>1?head+'\n'+RULE+'\n'+body:head+'\n\n'+body):body;
}

/* ---------- copy dialog ---------- */
let cpList=[],cpBatch=false;
let cpf={q:'',kinds:{Live:1,VOD:1,Series:1},onlyHits:1,catsort:'server',status:'all',sort:{k:'i',d:1}};
try{const k=JSON.parse(localStorage.getItem('copyKinds')||'null');if(k)cpf.kinds=k;cpf.catsort=localStorage.getItem('copyCatSort')||'server';}catch(e){}
function openCopy(list,title,batch=false){
  cpList=list;cpBatch=batch;$('#cpdt').textContent=title||'Copy';
  cpf.q=$('#gq').value.trim();cpf.status=bfilter;cpf.sort={...bsort};
  $('#cpq').value=cpf.q;$('#cpsort').value=`${bsort.k}:${bsort.d}`;if($('#cpsort').value!==`${bsort.k}:${bsort.d}`)$('#cpsort').value='i:1';
  $$('.cp-batch').forEach(e=>e.hidden=!batch);
  syncCopy();$('#cpd').showModal();
}
/* accounts the dialog will copy, with its own status filter and sort */
function cpAccounts(){if(!cpBatch)return cpList;
  return ordered(state.batch.results,{tab:cpf.status,sort:cpf.sort}).filter(o=>o.x);}
function syncCopy(){
  const preset=Object.keys(CP_PRESETS).find(k=>CP_KEYS.every(o=>!!CP_PRESETS[k][o]===!!cpo[o])&&CP_PRESETS[k].layout===cpo.layout)||'custom';
  $$('#cpp button').forEach(b=>b.classList.toggle('on',b.dataset.v===preset));
  $$('#cpd [data-o]').forEach(c=>{c.checked=!!cpo[c.dataset.o];});
  $$('#cpl button').forEach(b=>b.classList.toggle('on',b.dataset.v===cpo.layout));
  $('#cpd [data-o=catnames]').disabled=cpo.layout!=='block';$('#cpd [data-o=details]').disabled=cpo.layout!=='block';
  $('#cpd [data-o=catcounts]').disabled=!cpo.catnames&&!gq;
  $$('#cpst button').forEach(b=>b.classList.toggle('on',b.dataset.v===cpf.status));
  $$('#cpcs button').forEach(b=>b.classList.toggle('on',b.dataset.v===cpf.catsort));
  $$('#cpd [data-kind]').forEach(c=>c.checked=!!cpf.kinds[c.dataset.kind]);$('#cponly').checked=!!cpf.onlyHits;
  $('#cponly').disabled=!cpf.q.trim();
  const opts={...cpo,f:cpf},t=copyText(cpAccounts(),opts);$('#cpdprev').value=t;
  const n=(cpf.q.trim()&&cpf.onlyHits?cpAccounts().filter(r=>catKinds(shapeCats(r.x.categories,cpf)).length):cpAccounts()).length;
  $('#cpdmeta').textContent=n===1?'1 account':`${n} accounts`;
  localStorage.setItem('copyKinds',JSON.stringify(cpf.kinds));localStorage.setItem('copyCatSort',cpf.catsort);
  $('#cpdsize').textContent=`${t.split('\n').length.toLocaleString()} lines · ${t.length.toLocaleString()} characters`;
  localStorage.setItem('copyOpts',JSON.stringify(cpo));
}
$('#cpp').addEventListener('click',e=>{const b=e.target.closest('button');if(!b||b.dataset.v==='custom')return;cpo={...CP_PRESETS[b.dataset.v]};syncCopy();});
$('#cpl').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;cpo.layout=b.dataset.v;syncCopy();});
$$('#cpd [data-o]').forEach(c=>c.onchange=()=>{cpo[c.dataset.o]=c.checked?1:0;if(c.dataset.o==='catnames'&&c.checked)cpo.catsum=1;syncCopy();});
$('#cpdgo').onclick=()=>{copy($('#cpdprev').value,`Copied ${$('#cpdmeta').textContent}`);$('#cpd').close();};
let cpqt;$('#cpq').oninput=()=>{clearTimeout(cpqt);cpqt=setTimeout(()=>{cpf.q=$('#cpq').value;syncCopy();},200);};
$('#cpst').addEventListener('click',e=>{const b=e.target.closest('button');if(b){cpf.status=b.dataset.v;syncCopy();}});
$('#cpcs').addEventListener('click',e=>{const b=e.target.closest('button');if(b){cpf.catsort=b.dataset.v;syncCopy();}});
$('#cpsort').onchange=()=>{const [k,d]=$('#cpsort').value.split(':');cpf.sort={k,d:+d};syncCopy();};
$$('#cpd [data-kind]').forEach(c=>c.onchange=()=>{cpf.kinds[c.dataset.kind]=c.checked?1:0;syncCopy();});
$('#cponly').onchange=()=>{cpf.onlyHits=$('#cponly').checked?1:0;syncCopy();};
$('#cpdx').onclick=$('#cpdcancel').onclick=()=>$('#cpd').close();
$('#cpd').addEventListener('click',e=>{if(e.target===$('#cpd'))$('#cpd').close();});
function drawBatch(r){
  rememberFocus();const y=window.scrollY;
  drawBatchInner(r);
  if(Math.abs(window.scrollY-y)>2)window.scrollTo(0,y);
}
function drawBatchInner(r){
  const res=r.results,ok=res.filter(x=>x&&x.ok).length,bad=res.filter(x=>x&&!x.ok).length;
  const hosts=new Set(state.links.map(l=>{try{return new URL(l.url).host}catch(e){return l.url}}));
  const one=hosts.size===1?[...hosts][0]:'';
  $('#bmeta').textContent=`${ok} working · ${bad} not working`+(r.done<r.total?` · ${r.total-r.done} checking`:'')+(one?` · all on ${one}`:'')
    +(gq?` · ${ordered(res).length} match “${$('#gq').value.trim()}”`:'');
  const list=ordered(res),doneList=list.filter(o=>o.x),tab={all:'all',ok:'working',bad:'not working'}[bfilter];
  $('#copyall').textContent=`Copy ${tab} (${doneList.length})…`;$('#copyall').disabled=!doneList.length;
  $('#copyall').onclick=()=>openCopy([],'Copy links',true);
  syncSort();
  $('#cards').hidden=bview!=='cards';$('#btable').hidden=bview!=='table';
  if(bview==='table')return drawBTable(res,one);
  const same=new Set(one?['Portal','Host','Port','Timezone']:[]);
  $('#cards').innerHTML=list.map(({x,i,l})=>{
    if(!x){
      return `<div class="lc"><div class="lc-h"><span class="kind on">${KNAME[l.kind]||'Link'}</span><div class="sp"></div><div class="spin"></div></div>
        <div class="lc-b"><div class="u">${esc(mask(l.line||'',l.pass))}</div><div class="skel" style="width:80%"></div><div class="skel" style="width:60%"></div></div></div>`;}
    const facts=clean(x.summary).filter(s=>s[1]!=='Status'&&!same.has(s[1])&&!junk(s[2]));
    const cats=catKinds(x.categories);
    return `<div class="lc ${x.ok?'good':'bad'}">
      <div class="lc-h"><span class="kind on">${KNAME[x.kind]||'?'}</span>${x.kind_note?`<span class="kind">${esc(x.kind_note)}</span>`:''}
        <span class="st"><span class="d ${x.ok?'ok':'dead'}"></span>${x.ok?'Working':'Not working'}</span>${daysChip(daysOf(x))}<div class="sp"></div><span class="sub">${x.seconds??''}s</span></div>
      <div class="lc-b"><div class="u">${esc(one&&macOf(x)?'MAC '+macOf(x):x.url)}</div>
        ${x.error?`<div class="errline">${esc(x.error)}</div>`:(!x.ok?`<div class="why">${esc(why(x))}</div>`:'')}
        ${facts.length?`<div class="mini">${facts.map(([e,k,v])=>`<div class="${k==='Expiry'?'full':''}"><span>${e} ${esc(k)}</span><b title="${esc(v)}">${esc(k==='Expiry'?dateOnly(v):v)}</b></div>`).join('')}</div>`:''}
        ${cats.length?`<details class="lc-cats" data-i="${i}" ${bopen.has(i)||catHits(x.categories)?'open':''}><summary>▸ ${esc(catSummary(x.categories))}${catHits(x.categories)?` <span class="hit">${catHits(x.categories)} match</span>`:''}</summary><div class="cbox"></div></details>`:''}</div>
      <div class="lc-a"><button class="btn sec sm" data-copy="${i}">Copy</button>${x.ok&&['xtream','stalker'].includes(x.kind)?`<button class="btn ghost sm" data-pl="${i}">Playlist</button>`:''}<button class="btn ghost sm" data-open="${i}">Open in detail →</button></div></div>`;}).join('')
    || '<div class="empty">Nothing here.</div>';
  $$('.lc-cats').forEach(d=>{const i=+d.dataset.i,fill=()=>catBox(d.querySelector('.cbox'),res[i].categories,{title:false,search:false,key:'c'+i,line:res[i].line});
    if(d.open)fill();d.ontoggle=()=>{d.open?(bopen.add(i),fill()):bopen.delete(i);};});
  wireBatch(res);
}
function wireBatch(res){
  $$('[data-pl]').forEach(b=>b.onclick=e=>{e.stopPropagation();openPlaylist(res[b.dataset.pl]);});
  $$('[data-copy]').forEach(b=>b.onclick=e=>{e.stopPropagation();const x=res[b.dataset.copy];openCopy([{x,l:{}}],'Copy '+(macOf(x)||'account'));});
  $$('[data-open]').forEach(b=>b.onclick=e=>{e.stopPropagation();$('#src').value=res[b.dataset.open].line;showOnly();detect();window.scrollTo({top:0,behavior:'smooth'});});
}
const BCOLS=[['i','#'],['link','Link'],['ok','Status'],['days','Expiry'],['live','Live'],['vod','Movies'],['series','Series'],['cats','Live categories'],['conn','Max conn'],['s','Time']];
const BVAL={live:'Live Channels',vod:'VOD',series:'Series',conn:'Max Connections'};
function drawBTable(res,one){
  const done=res.filter(Boolean),empty=new Set(Object.keys(BVAL).filter(k=>done.length&&done.every(x=>junk(sval(x,BVAL[k])))));
  if(done.length&&done.every(x=>!((x.categories||{}).Live||[]).length))empty.add('cats');
  $('#btable').dataset.hide=[...empty].join(' ');
  $('#bthead').innerHTML='<tr>'+BCOLS.map(([k,t])=>`<th data-k="${k}" data-c="${k}" class="${['live','vod','series','cats','conn','s'].includes(k)?'r':''} ${bsort.k===k?'s':''} ${bsort.k===k&&bsort.d<0?'up':''}">${t}</th>`).join('')+'<th></th></tr>';
  $$('#bthead th[data-k]').forEach(th=>th.onclick=()=>{const k=th.dataset.k;bsort={k,d:bsort.k===k?-bsort.d:(['i','link'].includes(k)?1:-1)};drawBatch(state.batch);});
  const rows=ordered(res);
  const cell=(x,k)=>{const v=sval(x,k);return junk(v)?'<span class="muted">–</span>':esc(v);};
  $('#btbody').innerHTML=rows.map(({x,i,l})=>{
    const label=one&&(macOf(x,l))?`<span class="mac">${esc(macOf(x,l))}</span>`:`<span class="mac">${esc(mask(x?x.url:l.line,l.pass))}</span>`;
    if(!x)return `<tr><td class="num muted">${i+1}</td><td>${label}</td><td colspan="9"><div class="skel" style="width:60%"></div></td></tr>`;
    const d=daysOf(x),exp=sval(x,'Expiry'),lc=(x.categories&&x.categories.Live)||[];
    return `<tr data-b="${i}" class="${x.ok?'':'rowbad'}"><td class="num muted">${i+1}</td><td>${label}</td>
      <td><span class="st"><span class="d ${x.ok?'ok':'dead'}"></span>${x.ok?'Working':'Not working'}</span>${x.ok?'':`<div class="sub">${esc(why(x))}</div>`}</td>
      <td class="exp">${junk(exp)||/^unknown/i.test(exp)?'<span class="muted">–</span>':esc(dateOnly(exp))}${daysChip(d)}</td>
      <td class="num r" data-c="live">${cell(x,'Live Channels')}</td><td class="num r" data-c="vod">${cell(x,'VOD')}</td><td class="num r" data-c="series">${cell(x,'Series')}</td>
      <td class="num r" data-c="cats">${lc.length?`<a href="#" class="catlink" data-cat="${i}">${lc.length} ${bopen.has(i)||catHits(x.categories)?'▾':'▸'}</a>${catHits(x.categories)?`<div><span class="hit">${catHits(x.categories)} match</span></div>`:''}`:'<span class="muted">–</span>'}</td>
      <td class="num r" data-c="conn">${cell(x,'Max Connections')}</td><td class="num r muted">${x.seconds??''}s</td>
      <td><div class="act"><button class="btn ghost sm" data-copy="${i}">Copy</button>${x.ok&&['xtream','stalker'].includes(x.kind)?`<button class="btn ghost sm" data-pl="${i}">Playlist</button>`:''}<button class="btn ghost sm" data-open="${i}">Open</button></div></td></tr>`
      +(bopen.has(i)||catHits(x.categories)?`<tr class="catrow"><td></td><td colspan="10"><div data-cbox="${i}" data-ckey="t${i}"></div></td></tr>`:'');}).join('')
    || '<tr><td colspan="11" class="empty">Nothing here.</td></tr>';
  $$('[data-cbox]').forEach(el=>catBox(el,res[+el.dataset.cbox].categories,{title:false,key:'t'+el.dataset.cbox,line:res[+el.dataset.cbox].line}));
  $$('#btbody tr[data-b]').forEach(tr=>tr.onclick=e=>{e.preventDefault();const i=+tr.dataset.b;
    if(!catKinds(res[i].categories).length)return;bopen.has(i)?bopen.delete(i):bopen.add(i);drawBatch(state.batch);});
  wireBatch(res);
}

/* ---------- account ---------- */
function showAcc(d,title){
  if(d.error){status(d.error,true);return;}status('');
  const list=clean(d.summary),get=k=>(list.find(r=>r[1]===k)||[])[2];
  const st=String(get('Status')||''),good=st.includes('✅');
  const host=get('Host')||get('Portal')||'';
  const exp=String(get('Expiry')||''),days=(exp.match(/\((\d+) days left\)/)||[])[1];
  const maxc=+get('Max Connections')||0,act=+get('Active Connections')||0;
  const meters=[];
  if(days!=null){const pct=Math.min(100,days/365*100);meters.push(`<div class="meter ${days<7?'bad':days<30?'warn':''}"><span>Expires ${esc(exp.replace(/\s*\(.*\)/,''))}<b>${days} days left</b></span><div class="track"><i style="width:${Math.max(2,pct)}%"></i></div></div>`);}
  else if(exp)meters.push(`<div class="meter"><span>Expiry<b>${esc(exp)}</b></span></div>`);
  if(maxc){const pct=act/maxc*100;meters.push(`<div class="meter ${act>=maxc?'bad':''}"><span>Connections in use<b>${act} / ${maxc}</b></span><div class="track"><i style="width:${Math.max(2,pct)}%"></i></div></div>`);}
  $('#acct').textContent=title;
  $('#acchero').innerHTML=`<div class="hero-id"><span class="badge ${good?'good':'bad'}"><i></i>${esc(st.replace(/[✅❌]\s*/,''))||'Unknown'}</span><div class="host">${esc(host)}</div><div class="muted">${esc(title)}${get('Port')?' · port '+esc(get('Port')):''}</div></div>
    <div class="meters">${meters.join('')}</div>
    <div class="meters">${['Live Channels','VOD','Series'].map(k=>get(k)!=null?`<div class="meter"><span>${k}<b>${esc(typeof get(k)==='number'?fmt(get(k)):get(k))}</b></span></div>`:'').join('')}</div>`;
  const skip=new Set(['Status','Host','Portal','Port','Expiry','Max Connections','Active Connections','Live Channels','VOD','Series']);
  $('#sum').innerHTML=list.filter(r=>!skip.has(r[1])).map(([i,k,v])=>`<div class="stat"><span>${i} ${esc(k)}</span><b>${esc(v)}</b></div>`).join('');
  $('#cats').hidden=!catBox($('#cats'),d.categories);
  const acct={kind:title.startsWith('Xtream')?'xtream':'stalker',ok:good,summary:d.summary,categories:d.categories,days_left:d.days_left,
    url:title.startsWith('Xtream')?`${$('#xs').value.replace(/\/$/,'')}  (user ${$('#xu').value})`:`${(state.links[0]||{}).url||''}  ·  MAC ${$('#sm').value.toUpperCase()}`};
  acct.line=title.startsWith('Xtream')
    ?`${$('#xs').value.replace(/\/$/,'')}/get.php?username=${encodeURIComponent($('#xu').value)}&password=${encodeURIComponent($('#xp').value)}`
    :`${(state.links[0]||{}).url||''} ${$('#sm').value.toUpperCase()}`;
  $('#plb').hidden=!good;$('#plb').onclick=()=>openPlaylist(acct);
  $('#copy').onclick=()=>openCopy([{x:acct,l:{}}],'Copy account');
  showOnly('acc');$('#acc').scrollIntoView({behavior:'smooth',block:'start'});
}

/* ---------- stream check ---------- */
function begin(d){
  if(d.error){status(d.error,true);return;}
  Object.assign(state,{job:d.job,rows:[],since:0,sel:-1,limit:PAGE});
  showOnly('res');$('#stopb').hidden=false;$('#grp').innerHTML='<option value="">All groups</option>';
  $('#rmeta').textContent=[`${fmt(d.total)} streams`,`${d.groups} group${d.groups===1?'':'s'}`,
    d.skipped?`${fmt(d.skipped)} movies/series skipped`:'',d.cut?`limited to first ${fmt(d.total)}`:'',d.epg?'EPG available':''].filter(Boolean).join(' · ');
  poll();
}
$('#stopb').onclick=()=>{state.job&&post('/api/stop',{job:state.job});toast('Stopping…');};
async function poll(){
  clearTimeout(state.timer);let d;
  try{d=await(await fetch(`/api/job/${state.job}?since=${state.since}`)).json();}catch(e){status('Lost connection to the checker.',true);return;}
  state.rows.push(...d.rows);state.since+=d.rows.length;
  const pct=Math.round(100*d.done/Math.max(1,d.total));
  status(d.running?`Checking streams — ${fmt(d.done)} of ${fmt(d.total)} (${pct}%)`:'');
  $('#stopb').hidden=!d.running;
  const c=counts();
  $('#prog').classList.toggle('run',d.running);
  $('#prog').innerHTML=Object.keys(ST).map(s=>`<i class="${s}" style="width:${100*(c[s]||0)/Math.max(1,d.total)}%"></i>`).join('');
  const okms=state.rows.filter(r=>r.status==='ok'&&r.ms).map(r=>+r.ms).sort((a,b)=>a-b);
  const rate=d.seconds>0?(d.done/d.seconds).toFixed(1):0;
  const eta=d.running&&rate>0?Math.round((d.total-d.done)/rate):0;
  $('#pmeta').innerHTML=`<span>${fmt(d.done)} / ${fmt(d.total)} checked</span><span>${d.seconds}s elapsed</span>`+
    (d.running&&rate>0?`<span>${rate}/s · ~${eta}s left</span>`:'')+
    (okms.length?`<span>median response ${okms[okms.length>>1]} ms</span>`:'')+(d.running?'':'<span>✓ Done</span>');
  donut(c,d.done);render(c);
  if(d.running)state.timer=setTimeout(poll,900);
}
const counts=()=>state.rows.reduce((a,r)=>(a[r.status]=(a[r.status]||0)+1,a),{});
function donut(c,done){
  const C=2*Math.PI*15.9155;let off=0;const t=Math.max(1,done);
  $('#donut').innerHTML=`<circle cx="21" cy="21" r="15.9155" stroke="var(--sunk)"/>`+Object.keys(ST).map(s=>{
    const len=C*(c[s]||0)/t;const el=`<circle cx="21" cy="21" r="15.9155" stroke="var(--${s})" stroke-dasharray="${len} ${C-len}" stroke-dashoffset="${-off}"/>`;off+=len;return el;}).join('');
  $('#okpct').textContent=done?Math.round(100*(c.ok||0)/done)+'%':'–';
}

function render(c){
  c=c||counts();const rows=state.rows;
  const hd=rows.filter(r=>r.status==='ok'&&height(r)>=720).length;
  $('#kpis').innerHTML=Object.keys(ST).map(s=>`<button class="kpi ${state.shown.has(s)?'':'off'}" data-s="${s}" title="${TIP[s]}"><div class="l"><span class="d ${s}"></span>${ST[s]}</div><div class="v">${fmt(c[s])}</div></button>`).join('')
    +`<div class="kpi info"><div class="l">HD working</div><div class="v">${fmt(hd)}</div></div>`;
  $$('.kpi[data-s]').forEach(k=>k.onclick=()=>{const s=k.dataset.s,sh=state.shown;
    if(sh.size===5)state.shown=new Set([s]);else if(sh.has(s)&&sh.size===1)state.shown=new Set(Object.keys(ST));else sh.has(s)?sh.delete(s):sh.add(s);
    state.limit=PAGE;render();});
  const gs=[...new Set(rows.map(r=>r.group).filter(Boolean))].sort(),cur=$('#grp').value;
  if($('#grp').options.length!==gs.length+1)$('#grp').innerHTML='<option value="">All groups</option>'+gs.map(g=>`<option ${g===cur?'selected':''}>${esc(g)}</option>`).join('');
  const q=$('#q').value.toLowerCase(),g=$('#grp').value,hdo=$('#hdonly').checked;
  const list=rows.filter(r=>state.shown.has(r.status)&&(!g||r.group===g)&&(!hdo||height(r)>=720)&&(!q||(r.name+' '+r.group+' '+r.reason).toLowerCase().includes(q)));
  const {sortK,sortD}=state,num=['ms','i','h'].includes(sortK),key=r=>sortK==='h'?height(r):r[sortK];
  list.sort((a,b)=>{const x=key(a),y=key(b);return(num?((+x||(sortK==='h'?0:1e9))-(+y||(sortK==='h'?0:1e9))):String(x).localeCompare(String(y)))*sortD;});
  $$('th').forEach(th=>{th.classList.toggle('s',th.dataset.k===sortK);th.classList.toggle('up',sortD<0);});
  $('#empty').hidden=list.length>0;
  $('#more').hidden=list.length<=state.limit;$('#moreb').textContent=`Show more (${fmt(list.length-state.limit)} hidden)`;
  state.view=list;
  $('#tb').innerHTML=list.slice(0,state.limit).map(r=>{const h=height(r),ms=+r.ms;
    const mc=ms<800?'ok':ms<2500?'blocked':'dead';
    return `<tr data-i="${r.i}" class="${state.sel===r.i?'sel':''}">
    <td><div class="ch">${logo(r)}<div><div class="nm">${esc(r.name)}</div><div class="sub">${esc(r.group)}</div></div></div></td>
    <td><span class="st"><span class="d ${r.status}"></span>${ST[r.status]}</span><div class="sub">${esc(r.reason)}</div></td>
    <td class="num">${h>=2160?'<span class="q-hd q-4k">4K</span>':h>=720?'<span class="q-hd">HD</span>':''}${esc((r.resolution||'').split(' / ')[0])||'–'}<div class="sub">${esc(r.bitrate)}</div></td>
    <td class="num r">${r.ms!==''&&r.ms!=null?`${esc(r.ms)} ms<span class="ms-bar"><i class="${mc}" style="width:${Math.min(100,ms/40)}%"></i></span>`:'–'}</td>
    <td>${esc(r.type)||'–'}</td></tr>`;}).join('');
}
function logo(r,cls='logo'){const ch=esc((r.name||'?').trim()[0]||'?');
  return r.logo?`<img class="${cls}" loading="lazy" src="${esc(r.logo)}" onerror="this.outerHTML='<div class=${cls}>${ch}</div>'">`:`<div class="${cls}">${ch}</div>`;}
$('#tb').addEventListener('click',e=>{const tr=e.target.closest('tr[data-i]');if(tr)openDrawer(+tr.dataset.i);});
$('#moreb').onclick=()=>{state.limit+=PAGE;render();};
let qt;$('#q').oninput=()=>{clearTimeout(qt);qt=setTimeout(()=>{state.limit=PAGE;render();},120);};
$('#grp').onchange=$('#hdonly').onchange=()=>{state.limit=PAGE;render();};
$$('th[data-k]').forEach(th=>th.onclick=()=>{const k=th.dataset.k;state.sortD=state.sortK===k?-state.sortD:(k==='h'?-1:1);state.sortK=k;render();});
$('#exb').onclick=e=>{e.stopPropagation();$('#exm').classList.toggle('open');};
document.addEventListener('click',()=>{$('#exm').classList.remove('open');});
$$('[data-x]').forEach(li=>li.onclick=()=>state.job&&(location.href=`/api/export/${state.job}?fmt=${li.dataset.x}`));

/* ---------- drawer ---------- */
function openDrawer(i){
  const r=state.rows.find(x=>x.i===i);if(!r)return;state.sel=i;
  $('#dhead').innerHTML=`${logo(r)}<div><div class="nm">${esc(r.name)}</div><div class="sub">${esc(r.group)}</div></div>`;
  const f=[['HTTP code',r.code],['Response',r.ms!==''?r.ms+' ms':''],['Type',r.type],['Resolutions',r.resolution],['Bitrate',r.bitrate],['Variants',r.variants],
    ['Codecs',r.codecs],['Frame rate',r.fps&&r.fps+' fps'],['Server',r.server],['EPG id',r.tvg_id],['Redirects to',r.final_url],['First segment',r.segment]]
    .filter(x=>x[1]!==''&&x[1]!=null);
  $('#dbody').innerHTML=`<div class="reason ${r.status}"><b>${ST[r.status]}</b>${r.reason?' — '+esc(r.reason):''}</div>
    <div><label>Stream URL</label><div class="urlbox">${esc(r.url)}</div></div>
    <div style="display:flex;gap:8px"><button class="btn primary sm" id="durl">Copy URL</button><button class="btn sec sm" id="dext">Copy as #EXTINF</button></div>
    <div class="kv">${f.map(([k,v])=>`<span>${k}</span><b>${esc(v)}</b>`).join('')}</div>`;
  $('#durl').onclick=()=>copy(r.url,'URL copied');
  $('#dext').onclick=()=>copy(`#EXTINF:-1 tvg-id="${r.tvg_id||''}" tvg-logo="${r.logo||''}" group-title="${r.group||''}",${r.name}\n${r.url}`,'Entry copied');
  $('#drawer').classList.add('open');$('#scrim').classList.add('show');$('#drawer').setAttribute('aria-hidden','false');
  $$('#tb tr').forEach(tr=>tr.classList.toggle('sel',+tr.dataset.i===i));
}
function closeDrawer(){$('#drawer').classList.remove('open');$('#scrim').classList.remove('show');$('#drawer').setAttribute('aria-hidden','true');
  state.sel=-1;$$('#tb tr.sel').forEach(tr=>tr.classList.remove('sel'));}
$('#dclose').onclick=$('#scrim').onclick=closeDrawer;

detect();

/* ---------- history ---------- */
const HK={batch:'🔗',streams:'📋',xtream:'🔑',stalker:'📡'};
const HKN={batch:'Links',streams:'Playlist',xtream:'Xtream',stalker:'Stalker'};
let hitems=[],hkind='';
function dayLabel(t){const d=new Date(t.replace(' ','T')),n=new Date(),y=new Date(n-864e5);
  const same=(a,b)=>a.toDateString()===b.toDateString();
  return same(d,n)?'Today':same(d,y)?'Yesterday':d.toLocaleDateString(undefined,{weekday:'short',day:'numeric',month:'short',year:'numeric'});}
async function openHistory(){
  $('#hist').classList.add('open');$('#scrim').classList.add('show');$('#hist').setAttribute('aria-hidden','false');
  $('#hlist').innerHTML='<div class="empty"><div class="spin" style="margin:auto"></div></div>';
  try{hitems=(await(await fetch('/api/history')).json()).items||[];}catch(e){hitems=[];}
  drawHistory();setTimeout(()=>$('#hq').focus(),50);
}
function closeHistory(){$('#hist').classList.remove('open');$('#hist').setAttribute('aria-hidden','true');
  if(!$('#drawer').classList.contains('open'))$('#scrim').classList.remove('show');}
function drawHistory(){
  const q=$('#hq').value.trim().toLowerCase();
  const list=hitems.filter(h=>(!hkind||(hkind==='acct'?['xtream','stalker'].includes(h.kind):h.kind===hkind))&&(!q||(h.title+' '+h.time).toLowerCase().includes(q)));
  $('#hmeta').textContent=`${hitems.length} saved check${hitems.length===1?'':'s'}`;
  $('#hclear').hidden=!hitems.length;
  let day='';
  $('#hlist').innerHTML=list.map(h=>{const dl=dayLabel(h.time),head=dl!==day?`<div class="hday">${dl}</div>`:'';day=dl;
    const res=h.kind==='streams'?`<span class="pill-ok">${fmt(h.ok)} working</span><span class="pill-bad">${fmt(h.bad)} not</span>`
      :h.total>1?`<span class="pill-ok">✅ ${h.ok}</span><span class="pill-bad">❌ ${h.bad}</span>`:(h.ok?'<span class="pill-ok">✅ Working</span>':'<span class="pill-bad">❌ Not working</span>');
    return head+`<div class="hi" data-h="${esc(h.id)}"><div class="ic">${HK[h.kind]||'•'}</div>
      <div class="tx"><div class="tt" title="${esc(h.title)}">${esc(h.title)}</div><div class="mt"><span>${HKN[h.kind]||h.kind} · ${esc(h.time.slice(11,16))}</span>${res}</div></div>
      <button class="del" data-del="${esc(h.id)}" title="Delete">✕</button></div>`;}).join('')
    || `<div class="empty">${hitems.length?'Nothing matches.':'No saved checks yet.<br><span class="sub">Every finished check is saved here automatically.</span>'}</div>`;
}
$('#histb').onclick=openHistory;$('#hclose').onclick=closeHistory;
$('#scrim').addEventListener('click',closeHistory);
$('#hq').oninput=drawHistory;
seg($('#hk'),v=>{hkind=v;drawHistory();});
$('#hlist').addEventListener('click',async e=>{
  const del=e.target.closest('[data-del]');
  if(del){e.stopPropagation();await post('/api/history/delete',{id:del.dataset.del});hitems=hitems.filter(h=>h.id!==del.dataset.del);drawHistory();toast('Deleted');return;}
  const it=e.target.closest('[data-h]');if(it)openSaved(it.dataset.h);
});
$('#hclear').onclick=async()=>{if(!confirm(`Delete all ${hitems.length} saved checks? This cannot be undone.`))return;
  await post('/api/history/delete',{all:true});hitems=[];drawHistory();toast('History cleared');};

/* banner above reopened results, with a way to test again */
function savedNote(rec,again){
  const n=$('#hnote');n.hidden=false;
  n.innerHTML=`<span>📂</span><span>Saved check from <b>${esc(dayLabel(rec.time))}, ${esc(rec.time.slice(11,16))}</b> — results as they were then</span><div class="sp"></div>
    <button class="btn sec sm" id="hagain">Check again</button><button class="btn ghost sm" id="hhide">✕</button>`;
  $('#hagain').onclick=()=>{n.hidden=true;again();};$('#hhide').onclick=()=>n.hidden=true;
}
async function openSaved(id){
  closeHistory();reset();showOnly();status('Opening saved check…');
  let rec;try{rec=await post('/api/history/open',{id});}catch(e){status('Could not reach the checker.',true);return;}
  if(rec.error){status(rec.error,true);return;}
  status('');window.scrollTo({top:0,behavior:'smooth'});
  if(rec.kind==='batch'){
    $('#src').value=rec.text||rec.links.map(l=>l.line).join('\n');
    state.links=rec.links;bopen=new Set();CATSTATE.clear();state.bsig='';
    bview=rec.links.length>6?'table':'cards';$$('#bview button').forEach(b=>b.classList.toggle('on',b.dataset.v===bview));
    const r={results:rec.results,done:rec.results.length,total:rec.results.length};
    state.batch=r;showOnly('batch');drawBatch(r);
    savedNote(rec,()=>{detect();setTimeout(()=>$('#go').click(),300);});
  }else if(rec.kind==='streams'){
    if(rec.source)$('#src').value=rec.source;
    begin(rec);
    savedNote(rec,()=>{if(!rec.source){toast('This was pasted text — paste it again to re-check');return;}detect();setTimeout(()=>$('#go').click(),300);});
  }else{
    const i=rec.input||{};
    if(rec.kind==='xtream'){$('#src').value=`${i.server.replace(/\/$/,'')}/get.php?username=${encodeURIComponent(i.user)}&password=${encodeURIComponent(i.pass)}`;
      $('#xs').value=i.server;$('#xu').value=i.user;$('#xp').value=i.pass;state.mode='xt';}
    else{$('#src').value=`${i.portal} ${i.mac}`;$('#sm').value=i.mac;state.links=[{kind:'stalker',url:i.portal,mac:i.mac,line:`${i.portal} ${i.mac}`}];state.mode='st';}
    showAcc(rec.data,rec.kind==='xtream'?'Xtream account':'Stalker portal');
    savedNote(rec,()=>{detect();setTimeout(()=>$('#go').click(),300);});
  }
}

/* ---------- build a playlist from an Xtream account or a Stalker MAC ---------- */
let pl={x:null,sel:{Live:new Set(),VOD:new Set()},tab:'Live',kinds:{Live:1,VOD:0},fmt:'ts',mode:'proxy',q:'',out:null};
const plCats=k=>((pl.x&&pl.x.categories)||{})[k]||[];
function openPlaylist(x){
  pl.x=x;pl.out=null;pl.tab='Live';pl.q=$('#gq').value.trim();$('#plq').value=pl.q;
  const t=termTest(pl.q);
  for(const k of ['Live','VOD'])pl.sel[k]=new Set(plCats(k).map(c=>c[0]).filter(n=>!pl.q||t(n)));
  pl.kinds={Live:1,VOD:0};
  const {link,mac}=parts(x);
  $('#plsub').textContent=x.kind==='stalker'?`Stalker · ${mac} · ${(()=>{try{return new URL(link).host}catch(e){return link}})()}`:`Xtream · ${splitUrl(x).link}`;
  $$('.pl-x').forEach(e=>e.hidden=x.kind!=='xtream');$$('.pl-s').forEach(e=>e.hidden=x.kind!=='stalker');
  drawPl();$('#pld').showModal();
}
function plCount(k){return plCats(k).filter(([n])=>pl.sel[k].has(n)).reduce((a,[,c])=>a+(c||0),0);}
function drawPl(){
  $$('#plkind [data-k]').forEach(c=>c.checked=!!pl.kinds[c.dataset.k]);
  $$('#plfmt button').forEach(b=>b.classList.toggle('on',b.dataset.v===pl.fmt));
  $$('#plmode button').forEach(b=>b.classList.toggle('on',b.dataset.v===pl.mode));
  const tabs=['Live','VOD'].filter(k=>pl.kinds[k]&&plCats(k).length);
  if(!tabs.includes(pl.tab))pl.tab=tabs[0]||'Live';
  $('#pltabs').innerHTML=tabs.map(k=>`<button data-v="${k}" class="${k===pl.tab?'on':''}">${CAT_T[k]} <b>${pl.sel[k].size}/${plCats(k).length}</b></button>`).join('');
  const t=termTest(pl.q),list=plCats(pl.tab).filter(([n])=>t(n));
  $('#pllist').innerHTML=list.length?list.map(([n,c])=>`<label class="plc"><input type="checkbox" data-n="${esc(n)}" ${pl.sel[pl.tab].has(n)?'checked':''}><span>${hl(n,pl.q.split(',')[0].trim().replace(/^-.*/,'').toLowerCase())}</span>${c!=null?`<b>${fmt(c)}</b>`:''}</label>`).join('')
    :`<div class="empty">${plCats(pl.tab).length?'No categories match.':'This account reported no categories.'}</div>`;
  const nCat=tabs.reduce((a,k)=>a+pl.sel[k].size,0),nItems=tabs.reduce((a,k)=>a+plCount(k),0);
  $('#plsum').textContent=`${fmt(nCat)} categor${nCat===1?'y':'ies'} selected`+(nItems?` · about ${fmt(nItems)} ${pl.kinds.VOD?'items':'channels'}`:'');
  $('#plgo').disabled=!nCat;
  const big=pl.kinds.VOD&&plCount('VOD')>50000;
  $('#plwarn').hidden=!big;
  const o=pl.out;$('#plres').hidden=!o;
  if(o){$('#plinfo').innerHTML=`<b>${fmt(o.count)}</b> entries · ${(o.size/1048576).toFixed(o.size>1048576?1:2)} MB${o.note?`<div class="sub">${esc(o.note)}</div>`:''}`;
    $('#plurl').value=o.url;$('#plprev').value=o.text?o.text.split('\n').slice(0,60).join('\n')+(o.count>30?'\n…':''):'(Too large to preview here — use Download or the playlist URL.)';}
}
$('#plkind').addEventListener('change',e=>{const c=e.target.closest('[data-k]');if(c){pl.kinds[c.dataset.k]=c.checked?1:0;if(!pl.kinds.Live&&!pl.kinds.VOD){pl.kinds[c.dataset.k]=1;}pl.out=null;drawPl();}});
seg($('#plfmt'),v=>{pl.fmt=v;pl.out=null;drawPl();});
seg($('#plmode'),v=>{pl.mode=v;pl.out=null;drawPl();});
$('#pltabs').addEventListener('click',e=>{const b=e.target.closest('button');if(b){pl.tab=b.dataset.v;drawPl();}});
let plqt;$('#plq').oninput=()=>{clearTimeout(plqt);plqt=setTimeout(()=>{pl.q=$('#plq').value;drawPl();},150);};
$('#pllist').addEventListener('change',e=>{const c=e.target.closest('[data-n]');if(!c)return;
  c.checked?pl.sel[pl.tab].add(c.dataset.n):pl.sel[pl.tab].delete(c.dataset.n);pl.out=null;drawPl();});
const plShown=()=>{const t=termTest(pl.q);return plCats(pl.tab).filter(([n])=>t(n)).map(c=>c[0]);};
$('#plall').onclick=()=>{plShown().forEach(n=>pl.sel[pl.tab].add(n));pl.out=null;drawPl();};
$('#plnone').onclick=()=>{plShown().forEach(n=>pl.sel[pl.tab].delete(n));pl.out=null;drawPl();};
$('#plonly').onclick=()=>{pl.sel[pl.tab]=new Set(plShown());pl.out=null;drawPl();};
$('#plgo').onclick=async()=>{
  const kinds=['Live','VOD'].filter(k=>pl.kinds[k]),categories={};
  kinds.forEach(k=>{categories[k]=pl.sel[k].size===plCats(k).length?null:[...pl.sel[k]];});
  $('#plgo').disabled=true;$('#plgo').innerHTML='<div class="spin"></div>Building…';
  try{const d=await post('/api/playlist',{line:pl.x.line,kinds,categories,fmt:pl.fmt,mode:pl.mode});
    if(d.error)toast(d.error);else{pl.out=d;toast(`Playlist ready · ${fmt(d.count)} entries`);}}
  catch(e){toast('Could not reach the checker');}
  finally{$('#plgo').textContent='Build playlist';drawPl();}
};
async function plText(){const o=pl.out;return o.text||await(await fetch(o.url)).text();}
$('#plcopy').onclick=async()=>copy(await plText(),`Playlist copied · ${fmt(pl.out.count)} entries`);
$('#pldl').onclick=async()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([await plText()],{type:'audio/x-mpegurl'}));
  a.download=pl.out.filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),5000);};
$('#plcurl').onclick=()=>copy(pl.out.url,'Playlist URL copied');
$('#plx').onclick=$('#plclose').onclick=()=>$('#pld').close();
$('#pld').addEventListener('click',e=>{if(e.target===$('#pld'))$('#pld').close();});
