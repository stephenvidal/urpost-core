/* ---------- review pass (Nov 25): Ask urPost, control room, one-step review, post plans, brand kit, insights, activity, settings menu, Plan B ---------- */
document.head.insertAdjacentHTML('beforeend',`<style>
.askbtn{display:flex;align-items:center;gap:10px;width:100%;padding:10px 12px;border-radius:var(--rm);border:1px solid var(--chrome-line);background:transparent;color:var(--chrome-ink);margin:4px 0 12px;font:inherit;text-align:left;cursor:pointer}
.askbtn:hover{background:var(--chrome-act)}
.askbtn kbd,.kbd{margin-left:auto;font:600 .68rem/1 var(--f-body,inherit);color:var(--chrome-dim);border:1px solid var(--chrome-line);border-radius:6px;padding:3px 6px}
.askbox{max-width:640px!important;width:100%}
.askin{display:flex;gap:10px;align-items:center;border:1.5px solid var(--navy);border-radius:var(--rl);padding:4px 6px 4px 12px;background:var(--surface)}
.askin input{border:0!important;box-shadow:none!important;outline:0;flex:1;min-width:0;font-size:1rem;background:transparent;min-height:42px;padding:0}
.askres{display:grid;gap:10px;margin-top:12px;max-height:min(56vh,520px);overflow-y:auto}
.askres .item{padding:9px 10px}
.plan{border:1.5px solid var(--amber);border-radius:var(--rl);padding:14px;background:var(--amber-soft);display:grid;gap:10px}
.plan ol{margin:0;padding-left:20px;display:grid;gap:4px}
.costline{font-size:.76rem;color:var(--muted);display:flex;gap:8px;align-items:flex-start;margin-top:12px;border-top:1px solid var(--line);padding-top:10px}
.lvgrid{display:grid;gap:14px}@media(min-width:960px){.lvgrid{grid-template-columns:1.35fr 1fr;align-items:start}}
.dests{display:grid;gap:12px}@media(min-width:620px){.dests{grid-template-columns:1fr 1fr}}
.dest{border:1px solid var(--line);border-radius:var(--rl);padding:14px;background:var(--surface);display:grid;gap:8px}
.dest.bad{border-color:var(--warn);background:var(--warn-soft)}
.dest .big{font-family:var(--f-disp);font-size:1.6rem;line-height:1}
.lvlog{display:grid;gap:6px;max-height:220px;overflow-y:auto;font-size:.84rem}
.lvlog div{display:flex;gap:10px}.lvlog time{color:var(--muted);font-variant-numeric:tabular-nums;min-width:44px}
.cmts{display:grid;gap:8px;max-height:420px;overflow-y:auto}
.cmt{border-radius:var(--rm);padding:8px 10px;background:var(--surface2);font-size:.86rem}
.cmt.pr{background:var(--info-soft);border:1px solid var(--info)}
.clock{font-family:var(--f-disp);font-size:1.15rem;font-variant-numeric:tabular-nums}
.setgrid{display:grid;gap:18px}@media(min-width:960px){.setgrid{grid-template-columns:220px minmax(0,1fr)}}
.setnav{display:grid;gap:2px;align-self:start;position:sticky;top:16px}
.setnav h4{font-size:.7rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:12px 10px 4px}
.setnav h4:first-child{margin-top:0}
.setnav button{display:flex;gap:8px;align-items:center;width:100%;text-align:left;padding:8px 10px;border-radius:var(--rs);background:none;border:0;color:var(--ink);font:inherit;cursor:pointer}
.setnav button[aria-current]{background:var(--surface2);font-weight:650}
.setnav .wdot{width:7px;height:7px;border-radius:9px;background:var(--warn);margin-left:auto}
.setgroup{margin-bottom:18px}.setgroup h4{font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 4px 8px}
.stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:12px}@media(min-width:700px){.stats{grid-template-columns:repeat(4,minmax(0,1fr))}}
.stats div{background:var(--surface2);border-radius:var(--rm);padding:8px 10px;font-size:.76rem;color:var(--muted)}
.stats b{display:block;font-family:var(--f-disp);font-size:1.2rem;color:var(--ink)}
.ytp{display:grid;gap:10px}.ytp .th{border-radius:var(--rm)}
.ytp h3{font-size:1.05rem;margin:0}.ytp .desc{background:var(--surface2);border-radius:var(--rm);padding:10px 12px;font-size:.86rem;white-space:pre-wrap}
.ytp .noth{aspect-ratio:16/9;border:2px dashed var(--line);border-radius:var(--rm);display:grid;place-items:center;text-align:center;padding:12px;color:var(--muted)}
.swatches{display:flex;flex-wrap:wrap;gap:12px}
.sw{display:grid;gap:4px;font-size:.74rem;color:var(--muted);text-align:center}
.sw i{display:block;width:64px;height:64px;border-radius:var(--rm);border:1px solid var(--line)}
.logos{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:10px}
.logo{aspect-ratio:1;border-radius:var(--rm);display:grid;place-items:center;font-family:'Young Serif',serif;font-size:1.6rem;border:1px solid var(--line)}
.onair{display:flex;gap:12px;align-items:center;background:var(--live);color:#fff;border-radius:var(--rl);padding:12px 14px;margin-bottom:14px}
.onair .btn{background:#fff;color:#111;border-color:#fff}
.act{display:grid;gap:8px}.act .item{align-items:flex-start}
</style>`);

/* ===== A. Ask urPost ===== */
S.askUse={n:38,cents:2};
const ASK_SUGG=['Set up Wednesday study for Dec 9 with Pastor Elaine','What is left for Sunday?','Make posts from last Sunday','Design a thumbnail for Sunday','Move the quote post to Friday at noon','Approve everything'];
const SETMENU=[
 ['Church',[['brand','Brand voice','spark','How every post and description sounds'],['team','Team','user','People and who approves']]],
 ['Going live',[['channels','Channels','tv','YouTube, Facebook, Instagram, website player'],['box','Streambox','play','Where the church box sends its feed'],['alerts','Alerts','bell','Telegram and email for the team']]],
 ['AI and storage',[['ai','AI and images','image','Copy writer key, image style, faces'],['assist','Ask urPost','spark','What it may do, monthly cap'],['cf','Cloudflare and storage','cloud','Free-tier use and connected parts']]],
 ['Housekeeping',[['look','Appearance','brush','Six themes, light and dark'],['bin','Recently removed','trash','Restore anything for 30 days']]]
];
const SETFLAT=SETMENU.flatMap(g=>g[1]);
function searchAll(q){
 const w=q.toLowerCase().split(/\s+/).filter(x=>x.length>1);if(!w.length)return [];
 const hit=t=>w.every(x=>t.toLowerCase().includes(x))||w.filter(x=>t.toLowerCase().includes(x)).length>=Math.max(1,Math.ceil(w.length*.6));
 const out=[];
 S.services.forEach(s=>{if(hit([s.title,s.speaker,s.series,s.day,s.date].join(' ')))out.push({k:s.status==='done'?'Aired':'Service',l:s.title,sub:(s.day||'No date')+' · '+s.speaker,act:'open-service',id:s.id})});
 S.posts.forEach(p=>{if(hit(p.type+' '+p.text))out.push({k:'Post',l:p.type,sub:p.text.slice(0,70),act:'open-post',id:p.id})});
 S.lib.forEach(l=>{if(hit(l.name+' '+l.tags.join(' ')))out.push({k:'Thumbnail',l:l.name,sub:l.used.length?'Used '+l.used.join(', '):'Not used yet',act:'open-thumb',id:l.id})});
 S.schedules.forEach(r=>{if(hit(r.name+' '+r.type+' '+r.series))out.push({k:'Schedule',l:r.name,sub:ruleText(r),act:'sch-open',id:r.id})});
 SETFLAT.forEach(x=>{if(hit(x[1]+' '+x[3]))out.push({k:'Settings',l:x[1],sub:x[3],act:'goto',id:'settings:'+x[0]})});
 [['New schedule','Service, Study or Special','sch-new',''],['Write a post','Copy and an image','compose',''],['Design a thumbnail','Start from a template','new-from-tpl','title'],['Activity','Who changed what','activity','']].forEach(c=>{if(hit(c[0]+' '+c[1]))out.push({k:'Action',l:c[0],sub:c[1],act:c[2],id:c[3]})});
 return out.slice(0,8);
}
function nextDayKey(q){
 const m=q.match(/\b(nov|dec)[a-z]*\.?\s+(\d{1,2})/i);if(m){const k=(m[1][0].toUpperCase()+m[1].slice(1,3).toLowerCase())+' '+(+m[2]);return CALDAYS.find(d=>d.key===k&&!d.past)}
 const i=WDL.findIndex(d=>q.includes(d.toLowerCase()));if(i>=0)return CALDAYS.find(d=>!d.past&&d.dow===i);
 if(/tomorrow/.test(q))return CALDAYS[4];
 return null;
}
function parseAsk(raw){
 const q=raw.toLowerCase();const s1=svc('s1');
 if(/approv|sign off|publish everything/.test(q)){
  const wait=[...(!s1.approved?[{l:s1.title,sub:'Service · '+readyCount(s1)+' of 5 ready',act:'review',id:'s1'}]:[]),...S.posts.filter(p=>p.status==='needs').map(p=>({l:p.type,sub:p.text.slice(0,60),act:'open-post',id:p.id}))];
  return {kind:'refuse',title:'Approving stays with an Admin, by hand',text:'Ask urPost can draft, fill in and schedule, but it never approves, goes live or deletes for good. Here is what is waiting for an Admin:',list:wait};
 }
 if(/left|status|ready|missing|what.*need|to do|todo/.test(q)){
  const open=readiness(s1).filter(r=>!r.ok||r.w).map(r=>({l:r.label,sub:r.detail,act:r.k==='thumb'?'autodesign':r.k==='ch'?'goto':'review',id:r.k==='ch'?'settings:channels':'s1'}));
  const np=S.posts.filter(p=>p.status==='needs').length;
  if(np)open.push({l:np+' post'+(np>1?'s':'')+' waiting for approval',sub:'Posts › Needs approval',act:'postgo',id:'needs'});
  return {kind:'answer',title:open.length?`${open.length} thing${open.length>1?'s':''} left before Sunday`:'Nothing left. Sunday is ready.',text:`${s1.title}, ${s1.day} at ${s1.time}. ${readyCount(s1)} of 5 ready.`,list:open};
 }
 if(/thumb/.test(q)){const s=/christmas|candle/.test(q)?null:s1;
  return {kind:'plan',title:'Design a thumbnail',steps:[`Make three designs for "${s1.title}" from the ${s1.series} look and the brand kit`,'Open them in the designer so you can pick one and change anything','Attach nothing until an Admin approves it'],run(){A.autodesign({dataset:{id:'s1'}})}};
 }
 if(/move|resched|change.*time|push/.test(q)&&/post|quote|clip|reminder/.test(q)){
  const kind=/clip/.test(q)?'Clip caption':/remind/.test(q)?'Midweek reminder':'Quote post';
  const p=S.posts.find(x=>x.type===kind&&x.status!=='done');if(!p)return {kind:'answer',title:'No '+kind.toLowerCase()+' to move',text:'Nothing upcoming of that kind.',list:[]};
  const d=nextDayKey(q)||CALDAYS[5];const tm=/noon|12/.test(q)?'12:00 PM':/evening|6/.test(q)?'6:00 PM':/morning|9/.test(q)?'9:00 AM':'12:00 PM';
  const to=`${d.long} · ${tm}`,from=p.when;
  return {kind:'plan',title:'Move a post',steps:[`Move the ${kind.toLowerCase()} "${p.text.slice(0,48)}…"`,`From ${from} to ${to}`,'The words stay the same, so its approval stands'],run(){p.when=to;S.askUndo=()=>{p.when=from};openPost(p.id);askDone('Moved to '+to)}};
 }
 if(/post|caption|quote|clip/.test(q)&&/make|create|write|draft|from|turn/.test(q)){
  const s3=svc('s3');
  return {kind:'plan',title:'Make posts from a service',steps:[`Read the transcript of "${s3.title}" (Nov 22)`,`Draft 2 quote posts, 3 clip captions and a midweek reminder in Brand voice v${S.V.rev}`,'Put them in Posts, each waiting for an Admin. Nothing is sent.'],run(){A.makeposts({dataset:{id:'s3'}});A['mk-go']()}};
 }
 if(/study|service|special|set ?up|schedule|slot|stream/.test(q)){
  const type=/study|bible/.test(q)?'Study':/special|christmas|candle|eve/.test(q)?'Special':'Service';
  const r=S.schedules.find(x=>x.type===type&&x.active)||S.schedules[0];
  let day=nextDayKey(q);
  if(day&&!(r.rule==='weekly'?r.dow===day.dow:r.date===day.key))return {kind:'answer',title:`${day.long} is not a ${r.name} day`,text:`${r.name} runs ${ruleText(r).toLowerCase()}. Pick one of its dates, or make a one-off Special for ${day.long}.`,list:[{l:'Make a one-off Special',sub:'New schedule, one date',act:'sch-new',id:''},{l:'Open '+r.name,sub:ruleText(r),act:'sch-open',id:r.id}]};
  if(!day)day=CALDAYS.find(d=>!d.past&&slotsOn(d).some(x=>x.r===r&&!x.s));
  const filled=day&&slotsOn(day).find(x=>x.r===r);
  if(filled&&filled.s)return {kind:'answer',title:`${day.long} is already set up`,text:`"${filled.s.title}" is in that slot.`,list:[{l:filled.s.title,sub:'Open it',act:'open-service',id:filled.s.id}]};
  if(!day)return {kind:'answer',title:'No open '+type.toLowerCase()+' slot in the next five weeks',text:'Every slot is filled.',list:[]};
  const speaker=/elaine/.test(q)?'Pastor Elaine':/curtis|bishop/.test(q)?'Bishop Curtis':r.speaker;
  const privacy=/unlisted/.test(q)?'Unlisted':/private/.test(q)?'Private':r.privacy;
  const tm=raw.match(/["“](.+?)["”]/);const title=tm?tm[1]:r.title;
  return {kind:'plan',title:'Set up a slot',steps:[`Fill the ${r.name} slot for ${day.long} at ${r.time} ET`,`Title "${title}", speaker ${speaker}, ${privacy}, on ${chNames(r.ch)}`,`Use the schedule's description with ${day.long} filled in`,'Attach the streambox feed that day by itself. An Admin still approves before it airs.'],
   run(){A['slot-open']({dataset:{id:r.id+'|'+day.key}});Object.assign(S.slot,{speaker,privacy,title});A['slot-save']();const made=S.services[S.services.length-1];S.askUndo=()=>{S.services.splice(S.services.indexOf(made),1);S.sheet=null};askDone('Slot set up for '+day.long)}};
 }
 return {kind:'none',title:'Not sure what to do with that',text:'Try one of the suggestions, or pick a match below.',list:[]};
}
function askDone(m){setTimeout(()=>{clearTimeout(toastT);$$('.toast').forEach(x=>x.parentNode.removeChild(x));document.body.insertAdjacentHTML('beforeend',`<div class="toast" role="status">${esc(m)}<button data-act="ask-undo" style="background:none;border:0;color:inherit;text-decoration:underline;font-weight:700;margin-left:12px">Undo</button></div>`);toastT=setTimeout(()=>$$('.toast').forEach(x=>x.parentNode.removeChild(x)),7000)},60)}
const itemBtn=x=>`<button class="item" data-act="${x.act}" data-id="${esc(x.id||'')}">${x.k?`<span class="pill s-draft">${x.k}</span>`:''}<div class="tx"><b>${esc(x.l)}</b><span>${esc(x.sub||'')}</span></div>${ic('chev')}</button>`;
function askResults(){
 const m=S.modal,q=m.q.trim(),r=m.res;let h='';
 if(r){
  if(r.kind==='plan')h+=`<div class="plan"><div class="row"><span class="pill s-scheduled">${ic('spark','s')}Plan</span><b class="grow">${esc(r.title)}</b></div><div class="small">urPost will:</div><ol class="small">${r.steps.map(x=>`<li>${esc(x)}</li>`).join('')}</ol><div class="row"><button class="btn pri" data-act="ask-do">${ic('check','s')}Do it</button><button class="btn" data-act="ask-edit">Change the request</button><span class="tiny muted grow" style="text-align:right">You can undo it right after.</span></div></div>`;
  else h+=`<div class="callout ${r.kind==='refuse'?'w':r.kind==='none'?'':'g'}">${ic(r.kind==='refuse'?'alert':r.kind==='none'?'info':'check')}<div><b>${esc(r.title)}</b><div class="small">${esc(r.text)}</div></div></div>${r.list.length?`<div class="list">${r.list.map(itemBtn).join('')}</div>`:''}`;
 }
 const found=q?searchAll(q):[];
 if(found.length)h+=`<div class="eyebrow" style="margin-top:4px">${r?'Also found':'Matches'}</div><div class="list">${found.map(itemBtn).join('')}</div>`;
 if(!q&&!r)h+=`<div class="eyebrow">Try</div><div class="chips">${ASK_SUGG.map(s=>`<button class="chip" style="cursor:pointer" data-act="ask-sugg" data-id="${esc(s)}">${esc(s)}</button>`).join('')}</div>`;
 if(q&&!r&&!found.length)h+=`<p class="small muted">Press Enter and urPost works out what you mean.</p>`;
 return h;
}
function askModal(){const m=S.modal;return `<div class="modal" data-act="close-modal"><div class="box askbox" data-stop><div class="askin">${ic('spark')}<input id="askq" data-ask autocomplete="off" placeholder="Ask or tell urPost what you need" value="${esc(m.q)}" aria-label="Ask urPost"><button class="btn sm pri" data-act="ask-run">Go</button><button class="btn sm ghost" data-act="close-modal" aria-label="Close">${ic('x')}</button></div><div class="askres" id="askres">${askResults()}</div><div class="costline">${ic('info','s')}<span>Search and quick actions are free. Working out a sentence uses your own AI key with a small model, about $0.0005 each. This month: ${S.askUse.n} requests, $0.${String(S.askUse.cents).padStart(2,'0')} of your $2 cap. It never approves, goes live or deletes for good.</span></div></div></div>`}
function openAsk(q=''){S.modal={type:'ask',q,res:null};S.sheet=S.sheet&&S.sheet.type==='tour'?null:S.sheet;render();setTimeout(()=>{const i=$('#askq');if(i){i.focus();i.setSelectionRange(i.value.length,i.value.length)}},30)}
function runAsk(){const m=S.modal;if(!m||!m.q.trim())return;m.res=parseAsk(m.q);S.askUse.n++;if(S.askUse.n%20===0)S.askUse.cents++;const b=$('#askres');if(b)b.innerHTML=askResults();else render()}
Object.assign(A,{
 ask(){openAsk()},
 'ask-run'(){runAsk()},
 'ask-sugg'(el){S.modal.q=el.dataset.id;const i=$('#askq');if(i)i.value=el.dataset.id;runAsk()},
 'ask-edit'(){S.modal.res=null;$('#askres').innerHTML=askResults();$('#askq')?.focus()},
 'ask-do'(){const r=S.modal.res;S.modal=null;r.run()},
 'ask-undo'(){$$('.toast').forEach(x=>x.parentNode.removeChild(x));if(S.askUndo){S.askUndo();S.askUndo=null;render();toast('Undone')}},
 postgo(el){S.postFilter=el.dataset.id;go('posts')}
});
document.addEventListener('click',e=>{const el=e.target.closest('[data-act]');if(!el||!S.modal||S.modal.type!=='ask')return;if(!el.closest('.askbox'))return;const a=el.dataset.act;if(!a.startsWith('ask')&&a!=='close-modal')S.modal=null},true);
document.addEventListener('input',e=>{if(e.target.dataset&&'ask' in e.target.dataset){S.modal.q=e.target.value;S.modal.res=null;$('#askres').innerHTML=askResults()}});
document.addEventListener('keydown',e=>{
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();openAsk()}
 else if(e.key==='Enter'&&e.target.id==='askq'){e.preventDefault();runAsk()}
});

/* ===== B. Sunday control room ===== */
let LIVE=null,liveT=null;
const CMTS=[['Grace M.','Good morning church! Watching from Atlanta'],['Joel','Audio sounds great today'],['Tanya R.','Please pray for my mother, she has surgery on Tuesday',1],['Ken','Amen! Romans 8 is my favorite chapter'],['Abi','Where can I find the notes from last week?'],['Marcus D.','Praying for everyone who is out of work this season',1],['Lydia','Watching with my kids from the car'],['Sam','Could you pray for my son, he is far from God right now',1],['Ruth','This word is for me today']];
function liveOpen(sid){if(!LIVE)LIVE={sid,t:0,min:false,conf:false,ended:false,d:{yt:{st:'live',v:0,dr:0,off:0,on:true},fb:{st:'live',v:0,dr:0,off:0,on:true}},log:[[0,'Both platforms live 6 s after the start. YouTube active at 5 s.']],c:[],sent:[]};LIVE.min=false;clearInterval(liveT);liveT=setInterval(liveTick,1000);render()}
function liveTick(){
 const L=LIVE;if(!L||L.ended){clearInterval(liveT);return}
 L.t+=20;const dur=51*60+38;
 for(const k of ['yt','fb']){const d=L.d[k];if(d.st==='live')d.v=Math.min(k==='yt'?190:62,d.v+(k==='yt'?14:5)+Math.floor(Math.random()*5));}
 if(L.t===300&&L.d.fb.st==='live'){L.d.fb.st='recon';L.d.fb.dr++;L.log.unshift([L.t,'Facebook connection dropped. Reconnecting at the service clock (try 1).'])}
 if(L.d.fb.st==='recon'){L.d.fb.off+=20;if(L.t>=340){L.d.fb.st='live';L.log.unshift([L.t,`Facebook back on air after ${L.d.fb.off} s, in step with YouTube. Alert sent to the team.`])}}
 const ci=Math.floor(L.t/60);if(L.t%60===0&&ci<CMTS.length)L.c.unshift({i:ci,from:CMTS[ci][2]&&ci%2?'Facebook':'YouTube'});
 if(L.t===900)L.log.unshift([L.t,'Halfway check: both destinations in step (0 s behind the clock).']);
 if(L.t>=dur){L.t=dur;L.ended=true;for(const k in L.d)if(L.d[k].st!=='stopped')L.d[k].st='ended';L.log.unshift([L.t,'Ended on time. Both events closed. Receipt written.']);clearInterval(liveT)}
 const r=$('#liveroot');if(r)r.innerHTML=liveInner();else if(S.route==='home'&&!S.sheet&&!S.modal&&!D){const b=$('#onair');if(b)b.outerHTML=onAirBar()}
}
const mmss=x=>Math.floor(x/60)+':'+String(x%60).padStart(2,'0');
function onAirBar(){const L=LIVE;if(!L||!L.min)return '';return `<div class="onair" id="onair"><span class="pill" style="background:#fff;color:var(--live)">${L.ended?'Ended':'On air'}</span><b class="grow">${esc(svc(L.sid).title)} · ${mmss(L.t)}</b><button class="btn sm" data-act="live-open" data-id="${L.sid}">Open control room</button></div>`}
function liveInner(){
 const L=LIVE,s=svc(L.sid),dur=51*60+38;
 const st={live:['s-live','On air'],recon:['s-warn','Reconnecting'],stopped:['s-draft','Stopped'],ended:['s-done','Ended']};
 const dest=k=>{const d=L.d[k];const [c,t]=st[d.st];return `<div class="dest ${d.st==='recon'?'bad':''}"><div class="row"><b class="grow">${CH[k].n}</b><span class="pill ${c}">${t}</span></div><div><span class="big num">${d.v}</span> <span class="small muted">watching now</span></div><div class="small muted">${d.st==='live'||d.st==='recon'?'6.1 Mbps · ':''}${d.dr} drop${d.dr===1?'':'s'} · ${d.off} s off air · 0 s behind</div>${L.ended?'':d.st==='stopped'?`<button class="btn sm" data-act="live-dest" data-id="${k}">Rejoin at the service clock</button>`:`<button class="btn sm ghost danger" data-act="live-dest" data-id="${k}">Stop this one</button>`}</div>`};
 return `<div class="row" style="margin-bottom:4px"><span class="clock">${mmss(L.t)} <span class="muted small">of ${s.dur}</span></span><div class="bar grow" style="min-width:120px"><i style="width:${L.t/dur*100}%"></i></div></div>
 <div class="callout" style="margin:8px 0 14px">${ic('info')}<div class="small">Preview with sample data. Time runs 20 times faster, and a Facebook drop at 5:00 shows what recovery looks like.</div></div>
 <div class="lvgrid"><div class="gap">
  <div class="dests">${dest('yt')}${dest('fb')}</div>
  <section class="card"><h2>What happened</h2><div class="lvlog">${L.log.map(x=>`<div><time>${mmss(x[0])}</time><span>${esc(x[1])}</span></div>`).join('')}</div></section>
  ${L.ended?`<section class="card"><h2>Done</h2><p class="small muted" style="margin-bottom:10px">The receipt is on the service. Posts from this service can be drafted now.</p><div class="row"><button class="btn pri" data-act="makeposts" data-id="s3">${ic('spark','s')}Make posts from this</button><button class="btn" data-act="live-close">Close</button></div></section>`:L.conf?`<section class="card" style="border-color:var(--live)"><b>End for everyone now?</b><p class="small muted" style="margin:6px 0 10px">Both streams stop at ${mmss(L.t)} and the events close. Viewers see the replay. This can't be undone.</p><div class="row"><button class="btn" data-act="live-conf">Keep it on air</button><button class="btn" style="background:var(--live);border-color:var(--live);color:#fff" data-act="live-end">End for everyone</button></div></section>`:`<div class="row"><button class="btn ghost danger" data-act="live-conf">End early…</button><button class="btn" data-act="planb">${ic('alert','s')}Plan B</button><span class="tiny muted grow" style="text-align:right">It ends by itself at ${s.dur}.</span></div>`}
 </div>
 <section class="card"><div class="row"><h2 class="grow">Live comments</h2><span class="tiny muted">YouTube and Facebook</span></div><p class="small muted" style="margin:4px 0 10px">urPost marks prayer requests so nobody misses one.</p><div class="cmts">${L.c.length?L.c.map(x=>{const c=CMTS[x.i];const sent=L.sent.includes(x.i);return `<div class="cmt ${c[2]?'pr':''}"><div class="row"><b class="small grow">${esc(c[0])}</b><span class="tiny muted">${x.from}</span></div><div>${esc(c[1])}</div>${c[2]?`<div class="row" style="margin-top:6px"><span class="pill s-scheduled">Prayer request</span>${sent?`<span class="tiny muted">Sent to the prayer team</span>`:`<button class="btn sm" data-act="live-pray" data-id="${x.i}">Send to prayer team</button>`}</div>`:''}</div>`}).join(''):'<p class="small muted">Comments show up here as they arrive.</p>'}</div></section></div>`;
}
function liveHTML(){const L=LIVE;if(!L||L.min)return '';return `<div class="dz" role="dialog" aria-label="Control room"><header><span class="pill" style="background:var(--live);color:#fff">${L.ended?'Ended':'Live'}</span><b style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(svc(L.sid).title)}</b><span class="grow"></span><button class="btn sm" data-act="live-min">Minimize</button></header><div class="dzb"><div class="stage" id="liveroot">${liveInner()}</div></div></div>`}
Object.assign(A,{
 'live-open'(el){S.sheet=null;S.modal=null;liveOpen(el.dataset.id||'s1')},
 'live-min'(){LIVE.min=true;render();toast('Still on air. Open it again from Home.')},
 'live-close'(){LIVE=null;clearInterval(liveT);render()},
 'live-conf'(){LIVE.conf=!LIVE.conf;$('#liveroot').innerHTML=liveInner()},
 'live-end'(){const L=LIVE;L.ended=true;L.conf=false;for(const k in L.d)if(L.d[k].st!=='stopped')L.d[k].st='ended';L.log.unshift([L.t,'Ended early by Stephen. Both events closed. Receipt says "ended early".']);clearInterval(liveT);$('#liveroot').innerHTML=liveInner()},
 'live-dest'(el){const d=LIVE.d[el.dataset.id];if(d.st==='stopped'){d.st='live';LIVE.log.unshift([LIVE.t,CH[el.dataset.id].n+' rejoined at the service clock.'])}else{d.st='stopped';d.v=0;LIVE.log.unshift([LIVE.t,CH[el.dataset.id].n+' stopped by a person. The other keeps going.'])}$('#liveroot').innerHTML=liveInner()},
 'live-pray'(el){LIVE.sent.push(+el.dataset.id);$('#liveroot').innerHTML=liveInner();toast('Sent to the prayer team on Telegram, first name only')}
});
{const f=designerHTML;designerHTML=()=>LIVE&&!LIVE.min?liveHTML():f()}

/* ===== C. One-step review ===== */
function reviewSheet(){
 const s=svc(S.sheet.id);const l=s.thumb&&libi(s.thumb);const rd=readiness(s);const recOk=rd[0].ok;
 const body=`<p class="muted small">This is what viewers will see. Approving signs off this exact title, description and thumbnail together. Any later edit makes a new revision that needs approval again.</p>
 <div class="ytp">${l?`<div class="th">${thumb(l.doc)}</div>`:`<div class="noth"><div><b>No thumbnail yet</b><div class="small" style="margin:6px 0 10px">Auto-design takes a few seconds.</div><button class="btn sm pri" data-act="autodesign" data-id="${s.id}">${ic('spark','s')}Auto-design</button></div></div>`}
  <h3>${esc(s.title)}</h3><div class="small muted">Realms of Revelation Ecclesia · Premieres ${s.day}, ${s.time} · ${s.privacy}</div>
  <div class="desc">${esc(s.desc||'No description yet.')}</div>
  <div class="row small">${s.ch.map(c=>`<span class="pill s-done">${CH[c].n}</span>`).join('')}<span class="muted">${s.dur} · ${s.rec?.codec||''}</span></div></div>
 <section class="card"><h2>Checks</h2><div class="gap" style="gap:6px">${rd.filter(r=>r.k!=='appr').map(r=>`<div class="row small">${r.ok&&!r.w?ic('check','s'):ic(r.w?'alert':'clock','s')}<span class="grow">${esc(r.label)}</span></div>`).join('')}</div>${CH.fb.warn&&s.ch.includes('fb')?`<div class="callout w" style="margin-top:10px">${ic('alert')}<div class="small">Facebook's login expires in 5 days. Approving is fine; reconnect before Sunday.</div></div>`:''}</section>`;
 const can=recOk&&l&&s.desc;
 const foot=s.approved?`<span class="small muted grow">Approved. It goes live by itself.</span><button class="btn pri" data-act="close-sheet">Done</button>`:`<span class="tiny muted grow">${can?'Admin sign-off':!recOk?'Waiting for the recording':!l?'Needs a thumbnail first':'Needs a description'}</span><button class="btn" data-act="open-service" data-id="${s.id}">Edit</button><button class="btn pri" data-act="review-ok" data-id="${s.id}" ${can?'':'disabled'}>${ic('check','s')}Approve all</button>`;
 return sheetShell('Review and approve',body,foot,'wide');
}
Object.assign(A,{
 review(el){S.sheet={type:'review',id:el.dataset.id||'s1'};S.modal=null;render()},
 'review-ok'(el){const s=svc(el.dataset.id);s.descOk=true;s.thumbOk=true;s.approved=true;render();toast('Approved in one step. It goes live by itself on '+s.day)}
});
{const f=checklist;checklist=(s,dk)=>f(s,dk)+(s.status!=='done'&&!s.approved&&!s.waiting?`<div class="row" style="margin-top:10px"><button class="btn sm pri" data-act="review" data-id="${s.id}">${ic('check','s')}Review and approve in one step</button></div>`:'')}

/* ===== D. Post plan per schedule ===== */
S.schedules.forEach(r=>{r.plan=r.plan||(r.type==='Service'?{quote:true,clip:true,reminder:true,blog:false}:r.type==='Study'?{quote:true,clip:false,reminder:false,blog:true}:{quote:true,clip:true,reminder:false,blog:false})});
function planCard(r){const p=r.plan||(r.plan={quote:true,clip:true,reminder:true,blog:false});return `<section class="card gap"><h2>Posts after it airs</h2><p class="small muted">urPost drafts these from the transcript once it airs. Each waits for an Admin; nothing posts without approval.</p>${[['quote','2 quote posts','Thursday and Saturday at noon'],['clip','3 clip captions','One a day, 6:00 PM'],['reminder','Midweek reminder','The day before the next one'],['blog','Study notes for the website','A recap with key points and questions']].map(x=>`<div class="row" style="justify-content:space-between"><div class="grow"><b class="small">${x[1]}</b><div class="tiny muted">${x[2]}</div></div>${tog(p[x[0]],'sch-plan',x[0],p[x[0]]?'On':'Off')}</div>`).join('')}</section>`}
A['sch-plan']=el=>{const p=S.sch.plan||(S.sch.plan={quote:true,clip:true,reminder:true,blog:false});p[el.dataset.id]=!p[el.dataset.id];render()};

/* ===== E. Brand kit ===== */
function vKit(){return `<div class="cols two"><div class="gap">
 <section class="card"><h2>Logos</h2><div class="logos"><div class="logo" style="background:#14213D;color:#F0B445">RORE</div><div class="logo" style="background:#fff;color:#14213D">RORE</div><div class="logo" style="background:#0E6B73;color:#fff">R</div><button class="logo" style="border-style:dashed;background:none;font:inherit;color:var(--muted);cursor:pointer" data-act="toast" data-id="Upload an SVG or PNG (demo)">${ic('plus')}</button></div></section>
 <section class="card"><h2>Church colors</h2><div class="swatches">${[['#14213D','Navy'],['#F0B445','Gold'],['#0E6B73','Teal'],['#F6F1E7','Cream'],['#B23A48','Crimson']].map(c=>`<div class="sw"><i style="background:${c[0]}"></i>${c[1]}<span>${c[0]}</span></div>`).join('')}</div></section>
 <section class="card"><h2>Fonts</h2><div class="gap" style="gap:8px"><div><span style="font-family:'Young Serif',serif;font-size:1.4rem">Walking in the Spirit</span><div class="tiny muted">Titles: Young Serif</div></div><div><span style="font-family:'Instrument Sans',sans-serif">Join us live this Sunday at 10:00 AM.</span><div class="tiny muted">Text: Instrument Sans</div></div></div></section>
 </div><section class="card gap"><h2>How it is used</h2><div class="callout g">${ic('check')}<div class="small">Templates, auto-design and AI images all start from this kit, so every thumbnail and post looks like the church without anyone picking colors.</div></div><div class="callout">${ic('info')}<div class="small">Changing a color here changes future designs only. Approved thumbnails never change.</div></div>${tog(true,'noop','x','Put the small logo in the corner of every thumbnail')}${tog(true,'noop','x','Keep text inside the YouTube safe area')}</section></div>`}
{const f=vStudio;vStudio=()=>{const h=f();if(S.studioTab!=='kit')return h;const i=h.indexOf('<div class="seg"');const j=h.indexOf('</div>',i)+6;return h.slice(0,j)+vKit()}}

/* ===== F. Insights ===== */
{const f=vHome;vHome=()=>{let h=f();h=h.replace('See receipt</button></div></section>',`See receipt</button></div><div class="stats"><div><b class="num">247</b>Peak live viewers</div><div><b class="num">1,940</b>Replay views in 7 days</div><div><b class="num">38 min</b>Average watch</div><div><b class="num">3.1k</b>Views on the top clip</div></div><div class="small muted" style="margin-top:8px">Live viewers up 12% on the Sunday before. Clips posted at 6:00 PM did best.</div></section>`);h=h.replace('Make posts from last week</button>',`Make posts from last week</button><button class="btn" data-act="live-open" data-id="s1">${ic('play','s')}Preview the control room</button>`);return h.replace('<div class="gap">',`<div class="gap">${onAirBar()}`)}}
{const f=receiptTab;receiptTab=s=>{const h=f(s);if(!s.receipt)return h;return `<section class="card" style="margin-bottom:12px"><h2>Reach</h2><div class="stats"><div><b class="num">247</b>Peak live</div><div><b class="num">1,940</b>Replays, 7 days</div><div><b class="num">38 min</b>Average watch</div><div><b class="num">41</b>Comments, 3 prayer requests</div></div></section>`+h}}

/* ===== G. Activity ===== */
const ACT=[['check','Pastor Elaine approved the description for Walking in the Realities of the Spirit','2 h ago','Approvals'],['spark','urPost drafted 6 posts from The Spirit Leads','Mon 9:14 AM','Posts'],['brush','Dana edited the quote post. Revision 2 needs approval','Mon 8:02 AM','Posts'],['tv','Streambox feed recorded (1:12:04) and attached to Sunday Service, Nov 22','Sun 11:14 AM','Broadcasts'],['check','The Spirit Leads ended on time. 0 drops, both events closed','Sun 10:52 AM','Broadcasts'],['user','Marcus added the Christmas Eve Candlelight schedule','Fri 4:40 PM','Schedules'],['spark','Stephen asked urPost to set up Wednesday study for Nov 25','Thu 7:12 PM','Ask urPost']];
function activitySheet(){const f=S.actF||'All';const ks=['All','Approvals','Broadcasts','Posts','Schedules','Ask urPost'];return sheetShell('Activity',`<div class="chips" style="margin-bottom:12px">${ks.map(k=>`<button class="chip ${f===k?'on':''}" style="cursor:pointer" data-act="act-f" data-id="${k}">${k}</button>`).join('')}</div><div class="list act">${ACT.filter(a=>f==='All'||a[3]===f).map(a=>`<div class="item"><span class="ic">${ic(a[0])}</span><div class="tx"><b style="font-weight:550">${esc(a[1])}</b><span>${a[2]}</span></div></div>`).join('')}</div><p class="tiny muted" style="margin-top:12px">Kept for a year. Approvals keep their exact revision forever.</p>`,'')}
Object.assign(A,{activity(){S.sheet={type:'activity'};S.modal=null;render()},'act-f'(el){S.actF=el.dataset.id;render()}});

/* ===== I. Plan B ===== */
function planBSheet(){return sheetShell('Plan B',`<p class="muted small">If urPost or the server can't go live, the service still goes out. Practise this once a quarter.</p><div class="list">${[['bell','urPost warns you first','Pre-flight runs the day before, an hour before and 15 minutes before. A separate free Cloudflare check alerts the team if the server goes quiet for 3 minutes.'],['down','Grab everything in one tap','"Copy for Plan B" gives the approved recording link, title, description and thumbnail.'],['tv','Go live from YouTube Studio','Upload and Premiere it there, or stream it from the church PC with OBS using the key saved as preset 2 on the streambox.'],['check','Tell urPost it went out','Mark it "Sent by hand" so the receipt is honest and posts still get drafted.']].map((x,i)=>`<div class="item"><span class="ic">${ic(x[0])}</span><div class="tx"><b>${i+1}. ${x[1]}</b><span>${x[2]}</span></div></div>`).join('')}</div>`,`<button class="btn" data-act="toast" data-id="Copied: recording link, title, description, thumbnail (demo)">${ic('copy','s')}Copy for Plan B</button><button class="btn pri" data-act="close-sheet">Got it</button>`)}
A.planb=()=>{if(LIVE&&!LIVE.min)LIVE.min=true;S.sheet={type:'planb'};render()};

{const f=sheetHTML;sheetHTML=()=>{const t=S.sheet?.type;if(t==='review')return reviewSheet();if(t==='activity')return activitySheet();if(t==='planb')return planBSheet();let h=f();if(t==='sch'){const k='</div><footer id="sfoot">';const i=h.lastIndexOf(k);if(i>0)h=h.slice(0,i)+planCard(S.sch)+h.slice(i)}return h}}
{const f=modalHTML;modalHTML=()=>S.modal&&S.modal.type==='ask'?askModal():f()}

/* ===== H. Settings as a grouped menu ===== */
S.setOpen=false;
const wide=()=>window.innerWidth>=960;
function assistSettings(){return `<div class="cols eq"><section class="card gap"><h2>What Ask urPost may do</h2>${tog(true,'noop','x','Fill in calendar slots and schedules')}${tog(true,'noop','x','Draft posts, captions and thumbnails')}${tog(true,'noop','x','Move post times (words unchanged)')}<div class="callout w">${ic('alert')}<div class="small"><b>Never, and not a setting:</b> approve anything, go live, end a stream, remove people or channels, or delete for good. Those stay a person's tap.</div></div><div class="callout">${ic('info')}<div class="small">It always shows its plan first and does nothing until someone taps Do it. Every action has Undo and lands in Activity under the person who asked.</div></div></section>
 <section class="card gap"><h2>Cost</h2><div class="meter"><div class="stat"><b class="num">$0.${String(S.askUse.cents).padStart(2,'0')}</b><span class="small muted">of $2 this month · ${S.askUse.n} requests</span></div><div class="bar"><i style="width:${Math.max(2,S.askUse.cents/2)}%"></i></div></div><label class="f">Monthly cap<select data-in="noop"><option>$2</option><option>$5</option><option>$10</option><option>Off (search and quick actions only)</option></select></label><label class="f">Model<select data-in="noop"><option>Small and fast (recommended)</option><option>Larger, for long requests</option></select></label><div class="small muted">Search, suggestions and the buttons are free. Only working out a typed sentence calls your AI key, with the app's current state trimmed to what the request needs. At the cap, Ask keeps searching and stops reading sentences until the 1st.</div></section></div>`}
{const f=vSettings;vSettings=()=>{
 const tab=S.setTab||'channels';let h;
 if(tab==='assist'){S.setTab='cf';h=f();S.setTab='assist';const i=h.indexOf('<div class="seg" style="margin-bottom:16px">');h=h.slice(0,i)+'<div class="seg" style="margin-bottom:16px"></div>'+assistSettings()}else h=f();
 const i=h.indexOf('<div class="seg" style="margin-bottom:16px">');const j=h.indexOf('</div>',i)+6;const head=h.slice(0,i),body=h.slice(j)+(tab==='box'?cadenceCard():'');
 const warn=k=>k==='channels'&&CH.fb.warn;
 if(wide())return head+`<div class="setgrid"><nav class="setnav" aria-label="Settings">${SETMENU.map(g=>`<h4>${g[0]}</h4>${g[1].map(x=>`<button data-act="settab" data-id="${x[0]}" ${tab===x[0]?'aria-current="page"':''}>${ic(x[2],'s')}${x[1]}${warn(x[0])?'<span class="wdot" aria-label="Needs attention"></span>':''}</button>`).join('')}`).join('')}</nav><div style="min-width:0">${body}</div></div>`;
 if(!S.setOpen)return head+SETMENU.map(g=>`<div class="setgroup"><h4>${g[0]}</h4><div class="list">${g[1].map(x=>`<button class="item" data-act="settab" data-id="${x[0]}"><span class="ic" ${warn(x[0])?'style="color:var(--warn)"':''}>${ic(warn(x[0])?'alert':x[2])}</span><div class="tx"><b>${x[1]}</b><span>${warn(x[0])?'Facebook login expires in 5 days':x[3]}</span></div>${ic('chev')}</button>`).join('')}</div></div>`).join('');
 const cur=SETFLAT.find(x=>x[0]===tab);
 return `<div class="head"><div><button class="btn sm ghost" data-act="set-back" style="margin-left:-8px">‹ Settings</button><h1>${cur?cur[1]:'Settings'}</h1></div></div>`+body;
}}
Object.assign(A,{
 settab(el){S.setTab=el.dataset.id;S.setOpen=true;render();if(!wide())window.scrollTo(0,0)},
 'set-back'(){S.setOpen=false;render();window.scrollTo(0,0)}
});
{const f=A.goto;A.goto=el=>{if(el.dataset.id.includes(':'))S.setOpen=true;f(el)}}
{const f=A.nav;A.nav=el=>{if(el.dataset.id==='settings')S.setOpen=false;f(el)}}
let lastWide=wide();window.addEventListener('resize',()=>{if(wide()!==lastWide){lastWide=wide();render()}});

/* ===== shell: Ask, Activity in rail and top bar ===== */
{const f=rail;rail=()=>f().replace('</div>',`</div><button class="askbtn" data-act="ask">${ic('spark')}Ask urPost<kbd>Ctrl K</kbd></button>`).replace('<div class="org">',`<button class="nv" data-act="activity">${ic('bell')}Activity</button><button class="nv" data-act="tour">${ic('info')}Guided tour</button><div class="org">`)}
topbar=()=>`<header class="top"><div class="brand"><span class="mk">u</span>urPost</div><div class="row" style="gap:6px"><button class="btn sm" data-act="ask">${ic('spark','s')}Ask</button><button class="btn sm ghost" data-act="activity" aria-label="Activity">${ic('bell','s')}</button><button class="btn sm ghost" data-act="tour" aria-label="Guided tour">${ic('info','s')}</button></div></header>`;

/* ===== J. Tour ===== */
{const f=A['tour-go'];A['tour-go']=el=>{const a=el.dataset.a,i=el.dataset.id;if(['ask','live-open','review','activity','planb'].includes(a)){S.sheet=null;if(a==='ask')openAsk(i);else A[a]({dataset:{id:i}})}else f(el)}}
