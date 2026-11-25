/* ---------- streambox: recording cadence, choose the slot per feed, missed recordings ---------- */
S.cadence={r1:{mode:'next',weeks:1},r2:{mode:'next',weeks:1},r3:{mode:'ask'}};
S.boxTarget=null;
const EARLIER=[
 {id:'e1',title:'Romans 6: Alive to God',speaker:'Pastor Elaine',series:'Bible Study',rec:'Wed, Nov 4',aired:'Nov 11',dur:'58:40',type:'Study'},
 {id:'e2',title:'Romans 5: Peace with God',speaker:'Pastor Elaine',series:'Bible Study',rec:'Wed, Oct 28',aired:'Nov 4',dur:'61:12',type:'Study'},
 {id:'e3',title:'The Book of Acts, part 9',speaker:'Bishop Curtis',series:'Bible Study',rec:'Wed, Sep 30',aired:'Oct 7',dur:'55:03',type:'Study'}
];
const cadName=c=>!c||c.mode==='ask'?'Hold it and ask which slot':c.weeks===1?'The next one, a week later':`${c.weeks} weeks later`;
const dayIdx=key=>CALDAYS.findIndex(d=>d.key===key);
function slotFor(r,idx){const d=CALDAYS[idx];if(!d)return null;const x=slotsOn(d).find(y=>y.r===r);return x?{r,day:d,s:x.s}:null}
function feedPlan(){
 /* the next feed the box will send, and where the cadence puts it */
 const out=[];
 for(let i=3;i<CALDAYS.length&&out.length<2;i++){const d=CALDAYS[i];for(const x of slotsOn(d)){const c=S.cadence[x.r.id];if(!c||c.mode==='ask'){out.push({r:x.r,day:d,to:null});continue}out.push({r:x.r,day:d,to:slotFor(x.r,i+7*c.weeks)})}}
 return out.slice(0,2);
}
const tgtLabel=t=>t?(t.s?`${t.s.title}, ${t.day.long}`:`${t.r.name}, ${t.day.long}`):'';
function boxTarget(){if(S.boxTarget)return S.boxTarget;const f=feedPlan()[0];return f&&f.to?{kind:f.to.s?'svc':'slot',id:f.to.s?.id,rid:f.r.id,key:f.to.day.key,label:tgtLabel(f.to)}:null}
function mkSlotSvc(rid,key,extra={}){const r=S.schedules.find(x=>x.id===rid),day=CALDAYS.find(d=>d.key===key);const id='s'+(S.services.length+30)+Math.random().toString(36).slice(2,4);
 S.services.push({id,title:r.title,speaker:r.speaker,series:r.series,day:day.long,time:r.time+' ET',date:key,dur:'—',status:'scheduled',waiting:true,src:'box',ch:[...r.ch],privacy:r.privacy,thumb:null,thumbOk:false,descOk:false,approved:false,desc:r.desc.split('{date}').join(day.long),rec:{size:'1.5 GB',codec:'H.264 / AAC'},tab:'details',sched:r.id,type:r.type,...extra});return id}
const resolveTarget=t=>t.kind==='svc'?t.id:mkSlotSvc(t.rid,t.key);
function missedList(){
 /* a slot whose feed never arrived: tonight's study should have aired the Nov 18 recording */
 const out=[];const d=CALDAYS[3];const r=S.schedules.find(x=>x.id==='r2');
 if(r&&r.active&&slotsOn(d).some(x=>x.r===r&&!x.s))out.push({r,day:d,from:'Wed, Nov 18'});
 return out;
}
function missedCard(){return missedList().map(m=>`<section class="card" style="margin-bottom:14px;border-color:var(--warn);background:var(--warn-soft)"><div class="row" style="align-items:flex-start"><span class="ic" style="color:var(--warn)">${ic('alert')}</span><div class="grow"><b>No recording for ${esc(m.r.name)} ${m.day.today?'tonight':m.day.long}</b><div class="small">The feed from ${m.from} never arrived, so the ${m.r.time} slot on ${m.day.long} is empty. Fill it with an earlier recording, or skip this week. The team also got this on Telegram.</div><div class="row" style="margin-top:10px"><button class="btn sm pri" data-act="miss-pick" data-id="${m.r.id}|${m.day.key}">Use an earlier recording</button>${rmBtn('skip',m.r.id+'|'+m.day.key,'Skip this week','btn sm')}</div></div></div></section>`).join('')}
function idleCard(){
 const f=feedPlan();if(!f.length)return '';const t=boxTarget();const a=f[0],b=f[1];
 const when=a.day.today?'tonight at '+a.r.time:a.day.long+' at '+a.r.time;
 const where=t?`<b>${esc(t.label)}</b>${S.boxTarget?' (you chose this for the next feed)':' (your cadence: '+cadName(S.cadence[a.r.id]).toLowerCase()+')'}`:'the library, and urPost asks which slot it is for';
 return `<section class="card" style="margin-bottom:14px"><div class="row" style="align-items:flex-start"><span class="ic" style="color:var(--muted)">${ic('tv')}</span><div class="grow"><b>Streambox is idle</b><div class="small muted">Next feed: ${esc(a.r.name)}, ${when}. It is recorded and attached to ${where}. Nothing to upload.</div>${b&&!S.boxTarget?`<div class="tiny muted" style="margin-top:4px">After that: ${esc(b.r.name)}, ${b.day.long} goes to ${b.to?esc(tgtLabel(b.to)):'the library to ask'}.</div>`:''}<div class="row" style="margin-top:10px"><button class="btn sm" data-act="box-change">Change where it goes</button>${S.boxTarget?`<button class="btn sm ghost" data-act="box-reset">Back to the cadence</button>`:''}<button class="btn sm" data-act="box-sim">${ic('play','s')}Simulate a feed</button></div></div></div></section>`;
}
{const f=ingestCard;ingestCard=()=>missedCard()+(S.ingest?f():idleCard())}
{const f=ingestInner;ingestInner=()=>f().replace(`data-act="toast" data-id="Pick another slot or make a new one (demo)"`,`data-act="box-change"`)}
function boxPickModal(){
 const def=(()=>{const f=feedPlan()[0];return f&&f.to?tgtLabel(f.to):'Ask which slot'})();
 const cur=S.ingest?S.ingest.sid:null;
 const svcs=S.services.filter(s=>s.status!=='done'&&(s.waiting||s.id===cur));
 const slots=emptySlots(8);
 return `<div class="modal" data-act="close-modal"><div class="box" data-stop style="max-width:520px"><div class="row"><h2 class="grow">${S.ingest?'Attach this feed to':'Where should the next feed go?'}</h2><button class="btn ghost sm" data-act="close-modal" aria-label="Close">${ic('x')}</button></div><p class="small muted" style="margin:4px 0 12px">This changes one feed only. The cadence in Settings › Streambox stays as it is.</p><div class="list" style="max-height:56vh;overflow-y:auto">
 ${S.ingest?'':`<button class="item" data-act="box-reset"><span class="ic">${ic('clock')}</span><div class="tx"><b>Follow the cadence</b><span>${esc(def)}</span></div>${!S.boxTarget?ic('check'):''}</button>`}
 ${svcs.map(s=>`<button class="item" data-act="box-set" data-id="svc|${s.id}"><span class="pill ty-${s.type||'Service'}">${s.type||'Service'}</span><div class="tx"><b>${esc(s.title)}</b><span>${s.day} · details filled in, waiting for a recording</span></div>${(S.boxTarget&&S.boxTarget.id===s.id)||cur===s.id?ic('check'):''}</button>`).join('')}
 ${slots.map(({r,day})=>`<button class="item" style="border-style:dashed" data-act="box-set" data-id="slot|${r.id}|${day.key}"><span class="pill ty-${r.type}">${r.type}</span><div class="tx"><b>${esc(r.name)}</b><span>${day.long} · open slot, filled in from the schedule</span></div>${S.boxTarget&&S.boxTarget.key===day.key&&S.boxTarget.rid===r.id?ic('check'):''}</button>`).join('')}
 <button class="item" data-act="box-set" data-id="lib"><span class="ic">${ic('lib')}</span><div class="tx"><b>Keep it in the library</b><span>Attach it to a service later</span></div></button></div></div></div>`;
}
function recPickModal(){const [rid,key]=S.modal.slot.split('|');const r=S.schedules.find(x=>x.id===rid);const day=CALDAYS.find(d=>d.key===key);
 const past=S.services.filter(s=>s.status==='done');
 return `<div class="modal" data-act="close-modal"><div class="box" data-stop style="max-width:520px"><div class="row"><h2 class="grow">Fill ${esc(r.name)}, ${day.long}</h2><button class="btn ghost sm" data-act="close-modal" aria-label="Close">${ic('x')}</button></div><p class="small muted" style="margin:4px 0 12px">Pick a recording to air again. Its title and description become a new draft for an Admin to approve; the original receipt is untouched.</p><div class="list" style="max-height:56vh;overflow-y:auto">
 <div class="eyebrow">Same schedule</div>${EARLIER.map(e=>`<button class="item" data-act="miss-use" data-id="${e.id}"><span class="pill ty-${e.type}">${e.type}</span><div class="tx"><b>${esc(e.title)}</b><span>Recorded ${e.rec} · aired ${e.aired} · ${e.dur}</span></div>${ic('chev')}</button>`).join('')}
 <div class="eyebrow" style="margin-top:6px">Other recordings</div>${past.map(s=>`<button class="item" data-act="miss-use" data-id="${s.id}"><span class="pill ty-Service">Service</span><div class="tx"><b>${esc(s.title)}</b><span>Aired ${s.date} · ${s.dur}</span></div>${ic('chev')}</button>`).join('')}</div></div></div>`}
{const f=modalHTML;modalHTML=()=>S.modal?.type==='boxpick'?boxPickModal():S.modal?.type==='recpick'?recPickModal():f()}
Object.assign(A,{
 'box-change'(){S.modal={type:'boxpick'};render()},
 'box-reset'(){S.boxTarget=null;S.modal=null;render();toast('The next feed follows the cadence')},
 'box-set'(el){const p=el.dataset.id.split('|');S.modal=null;
  if(S.ingest){if(p[0]==='lib'){toast('This feed goes to the library when it ends');render();return}const sid=p[0]==='svc'?p[1]:mkSlotSvc(p[1],p[2]);const old=S.ingest.sid;S.ingest.sid=sid;if(S.ingest.made===old&&old!==sid){S.services.splice(S.services.indexOf(svc(old)),1);S.ingest.made=null}render();toast('This feed now attaches to '+svc(sid).title+', '+svc(sid).date);return}
  if(p[0]==='lib')S.boxTarget={kind:'lib',label:'the library'};
  else if(p[0]==='svc'){const s=svc(p[1]);S.boxTarget={kind:'svc',id:s.id,label:`${s.title}, ${s.day}`}}
  else{const r=S.schedules.find(x=>x.id===p[1]),d=CALDAYS.find(x=>x.key===p[2]);S.boxTarget={kind:'slot',rid:r.id,key:d.key,label:`${r.name}, ${d.long}`}}
  render();toast('The next feed goes to '+S.boxTarget.label)},
 'box-sim'(){const t=boxTarget();if(!t||t.kind==='lib'){toast('With no slot chosen, the feed is kept in the library and urPost asks (demo)');return}const sid=resolveTarget(t);S.boxTarget=null;A['sim-feed']({dataset:{id:sid}});if(t.kind==='slot'&&S.ingest)S.ingest.made=sid},
 'miss-pick'(el){S.modal={type:'recpick',slot:el.dataset.id};render()},
 'miss-use'(el){const [rid,key]=S.modal.slot.split('|');const e=EARLIER.find(x=>x.id===el.dataset.id)||svc(el.dataset.id);S.modal=null;
  const id=mkSlotSvc(rid,key,{title:e.title,speaker:e.speaker,series:e.series,waiting:false,dur:e.dur,desc:`${e.speaker} on ${e.title}. First shared ${e.aired||e.date}; we're airing it again tonight. All are welcome.`,replay:true});
  S.sheet={type:'service',id};render();toast('Attached. Its title and description wait for an Admin before '+svc(id).time)}
});
/* cadence settings (shown under Settings › Streambox) */
function cadenceCard(){
 return `<section class="card gap" style="margin-top:16px"><h2>Recording to live</h2><p class="small muted">When a feed arrives, urPost matches it to the schedule running at that time (within 2 hours of its start), then attaches it to the slot set here. A feed outside every schedule waits in the library and asks.</p>
 <div class="scroll"><table class="tbl"><tr><th>Recorded during</th><th>Airs as LIVE at</th></tr>${S.schedules.filter(r=>r.active).map(r=>{const c=S.cadence[r.id]||{mode:'ask'};const v=c.mode==='ask'?'ask':'w'+c.weeks;return `<tr><td><span class="pill ty-${r.type}">${r.type}</span> <b>${esc(r.name)}</b><div class="tiny muted">${ruleText(r)}</div></td><td><select data-in="cad.${r.id}" aria-label="When ${esc(r.name)} recordings air">${[['w1',r.rule==='weekly'?'The next '+r.name+', a week later':'A week later'],['w2','Two weeks later'],['w3','Three weeks later'],['ask','Hold it and ask which slot']].map(o=>`<option value="${o[0]}" ${v===o[0]?'selected':''}>${esc(o[1])}</option>`).join('')}</select></td></tr>`}).join('')}</table></div>
 ${tog(true,'noop','x','Alert when a recording never arrives, and offer an earlier one for the slot it was meant to fill')}
 <div class="callout">${ic('info')}<div class="small">You can send one feed somewhere else from the Streambox card on Home or Services. The cadence stays as set.</div></div></section>`}
document.addEventListener('change',e=>{const k=e.target.dataset?.in;if(!k||!k.startsWith('cad.'))return;const v=e.target.value;S.cadence[k.slice(4)]=v==='ask'?{mode:'ask'}:{mode:'next',weeks:+v.slice(1)};render();toast('Cadence saved')});
ACT.unshift(['alert','No recording arrived for Wednesday Bible Study (Nov 18). Tonight\'s slot is empty','Today 6:00 AM','Broadcasts']);
