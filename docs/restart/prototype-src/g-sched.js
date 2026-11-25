/* ---------- recurring schedules and calendar slots ---------- */
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],WD=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'],WDL=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
const CALDAYS=Array.from({length:35},(_,i)=>{const d=new Date(2026,10,22+i);return {key:MON[d.getMonth()]+' '+d.getDate(),dow:d.getDay(),n:d.getDate(),long:WD[d.getDay()]+', '+MON[d.getMonth()]+' '+d.getDate(),past:i<3,today:i===3}});
const TIMES=['9:00 AM','10:00 AM','11:00 AM','12:00 PM','6:00 PM','7:00 PM','7:30 PM'];
const TYPES=['Service','Study','Special'];
function slotsOn(day){return S.schedules.filter(r=>r.active&&!(r.skips||[]).includes(day.key)&&(r.rule==='weekly'?r.dow===day.dow:r.date===day.key)).map(r=>({r,s:S.services.find(s=>s.date===day.key&&(s.sched||'r1')===r.id)}))}
function emptySlots(n){const out=[];for(const day of CALDAYS){if(day.past)continue;for(const x of slotsOn(day))if(!x.s)out.push({r:x.r,day})}return out.slice(0,n)}
const ruleText=r=>(r.rule==='weekly'?'Every '+WDL[r.dow]:'Once, '+(CALDAYS.find(d=>d.key===r.date)?.long||r.date))+' · '+r.time+' ET';
function vCal(){
 const posts={'Nov 25':'Reminder post','Nov 26':'Quote post','Nov 27':'Clip post'};
 return `<div class="calwrap"><div class="cal">${WD.map(d=>`<div class="dh">${d}</div>`).join('')}${CALDAYS.map(day=>{const sl=slotsOn(day);return `<div class="c ${day.today?'t':''}"><span class="n">${day.n===1||day.key==='Nov 22'?day.key:day.n}</span>${sl.map(({r,s})=>s?`<button class="e ty-${r.type}" data-act="open-service" data-id="${s.id}">${s.status==='done'?'Aired: ':''}${esc(s.title)}</button>`:day.past?'':`<button class="e o" data-act="slot-open" data-id="${r.id}|${day.key}">+ ${r.type} ${r.time}</button>`).join('')}${posts[day.key]?`<span class="e pp">${posts[day.key]}</span>`:''}</div>`}).join('')}</div></div>
 <div class="row small muted" style="margin-top:10px"><span class="pill ty-Service">Service</span><span class="pill ty-Study">Study</span><span class="pill ty-Special">Special</span><span>A dashed slot comes from a schedule. Tap it to fill in the stream details for that date.</span></div>`;
}
function vSchedules(){
 return `<div class="row" style="justify-content:space-between;margin-bottom:12px"><p class="muted small grow">Each schedule puts open slots on the calendar with its details already filled in. You only change what is different that week.</p><button class="btn pri" data-act="sch-new">${ic('plus')}New schedule</button></div>
 <div class="list">${S.schedules.map(r=>`<button class="item" data-act="sch-open" data-id="${r.id}"><span class="pill ty-${r.type}">${r.type}</span><div class="tx"><b>${esc(r.name)}</b><span>${ruleText(r)} · ${chNames(r.ch)} · ${r.privacy}</span><span>${esc(r.series)} · ${esc(r.speaker)} · ${TPL[r.look].name} thumbnail</span></div>${r.active?'':'<span class="pill s-draft">Paused</span>'}${ic('chev')}</button>`).join('')}</div>`;
}
function openSlotsList(){
 const e=emptySlots(4);if(!e.length)return '';
 return `<h3 style="margin:18px 0 8px">Open slots</h3><div class="list">${e.map(({r,day})=>`<button class="item" style="border-style:dashed" data-act="slot-open" data-id="${r.id}|${day.key}"><span class="pill ty-${r.type}">${r.type}</span><div class="tx"><b>${day.long} · ${r.time}</b><span>${esc(r.name)}. Fill in the details now; the recording can attach later by itself.</span></div>${ic('chev')}</button>`).join('')}</div>`;
}
function slotSheet(){
 const w=S.slot,r=S.schedules.find(x=>x.id===w.rid);
 const body=`<div class="row"><span class="pill ty-${r.type}">${r.type}</span><span class="muted small">${w.long} · ${w.time} ET</span></div>
 <div class="callout">${ic('spark')}<div class="small">Filled in from <b>${esc(r.name)}</b>. Changes here apply to ${w.long} only.</div></div>
 <section class="card gap"><label class="f">Title<input type="text" data-in="slot.title" value="${esc(w.title)}"></label>
  <div class="cols eq"><label class="f">Speaker<input type="text" data-in="slot.speaker" value="${esc(w.speaker)}"></label><label class="f">Series<input type="text" data-in="slot.series" value="${esc(w.series)}"></label></div>
  <label class="f">Description<textarea data-in="slot.desc">${esc(w.desc)}</textarea></label>
  <div class="cols eq"><label class="f">Time<select data-in="slot.time">${TIMES.map(x=>`<option ${w.time===x?'selected':''}>${x}</option>`).join('')}</select></label><label class="f">Privacy<select data-in="slot.privacy">${['Public','Unlisted','Private'].map(k=>`<option ${w.privacy===k?'selected':''}>${k}</option>`).join('')}</select></label></div>
  <div><div class="eyebrow" style="margin-bottom:6px">Goes live on</div><div class="row">${['yt','fb'].filter(chOn).map(c=>tog(w.ch.includes(c),'slot-ch',c,CH[c].n)).join('')}</div></div></section>
 <section class="card gap"><h2>Recording</h2><button class="opt" aria-pressed="${w.src==='box'}" data-act="slot-src" data-id="box">${ic('tv')}<div><b>From the streambox</b><div class="small muted">The feed for this ${r.type.toLowerCase()} attaches here by itself.</div></div></button><button class="opt" aria-pressed="${w.src==='up'}" data-act="slot-src" data-id="up">${ic('up')}<div><b>Upload or pick a file later</b><div class="small muted">Add it from the service page.</div></div></button></section>`;
 return sheetShell('Fill in '+w.long,body,`${rmBtn('skip',w.rid+'|'+w.key,'Skip this date','btn danger')}<button class="btn" data-act="close-sheet">Cancel</button><button class="btn pri" data-act="slot-save">Save slot</button>`,'wide');
}
function schSheet(){
 const r=S.sch,future=CALDAYS.filter(d=>!d.past);
 const body=`<div><div class="eyebrow" style="margin-bottom:6px">Type</div><div class="seg">${TYPES.map(t=>`<button data-act="sch-type" data-id="${t}" aria-pressed="${r.type===t}">${t}</button>`).join('')}</div></div>
 <section class="card gap"><label class="f">Name<input type="text" data-in="sch.name" value="${esc(r.name)}" placeholder="For example, Sunday Service"></label>
  <div><div class="eyebrow" style="margin-bottom:6px">Repeats</div><div class="seg"><button data-act="sch-rule" data-id="weekly" aria-pressed="${r.rule==='weekly'}">Every week</button><button data-act="sch-rule" data-id="date" aria-pressed="${r.rule==='date'}">One date</button></div></div>
  ${r.rule==='weekly'?`<div class="row">${WD.map((d,i)=>`<button class="tog" aria-pressed="${r.dow===i}" data-act="sch-dow" data-id="${i}">${d}</button>`).join('')}</div>`:`<label class="f">Date<select data-in="sch.date">${future.map(d=>`<option value="${d.key}" ${r.date===d.key?'selected':''}>${d.long}</option>`).join('')}</select></label>`}
  <label class="f">Time (Eastern)<select data-in="sch.time">${TIMES.map(x=>`<option ${r.time===x?'selected':''}>${x}</option>`).join('')}</select></label></section>
 <section class="card gap"><h2>Details every slot starts with</h2>
  <label class="f">Title<input type="text" data-in="sch.title" value="${esc(r.title)}"></label>
  <div class="cols eq"><label class="f">Usual speaker<input type="text" data-in="sch.speaker" value="${esc(r.speaker)}"></label><label class="f">Series<input type="text" data-in="sch.series" value="${esc(r.series)}"></label></div>
  <label class="f">Description<textarea data-in="sch.desc">${esc(r.desc)}</textarea></label><div class="tiny muted">{date} is replaced with each slot's date.</div>
  <div class="cols eq"><label class="f">Privacy<select data-in="sch.privacy">${['Public','Unlisted','Private'].map(k=>`<option ${r.privacy===k?'selected':''}>${k}</option>`).join('')}</select></label><label class="f">Thumbnail layout<select data-in="sch.look">${Object.keys(TPL).map(k=>`<option value="${k}" ${r.look===k?'selected':''}>${TPL[k].name}</option>`).join('')}</select></label></div>
  <div><div class="eyebrow" style="margin-bottom:6px">Goes live on</div><div class="row">${['yt','fb'].filter(chOn).map(c=>tog(r.ch.includes(c),'sch-ch',c,CH[c].n)).join('')}</div></div>
  ${r.id?`<div class="row">${tog(!r.active,'sch-pause','x','Paused')}<span class="small muted">A paused schedule makes no new slots. Filled slots stay.</span></div>`:''}</section>`;
 return sheetShell(r.id?r.name:'New schedule',body,`${r.id?rmBtn('sched',r.id,'Remove schedule','btn danger'):''}<button class="btn" data-act="close-sheet">Cancel</button><button class="btn pri" data-act="sch-save">Save schedule</button>`,'wide');
}
Object.assign(A,{
 'slot-open'(el){const [rid,key]=el.dataset.id.split('|');const r=S.schedules.find(x=>x.id===rid);const day=CALDAYS.find(d=>d.key===key);S.slot={rid,key,long:day.long,title:r.title,speaker:r.speaker,series:r.series,desc:r.desc.split('{date}').join(day.long),ch:[...r.ch],privacy:r.privacy,time:r.time,src:'box'};S.sheet={type:'slot'};S.modal=null;render()},
 'slot-ch'(el){const w=S.slot,c=el.dataset.id;w.ch=w.ch.includes(c)?w.ch.filter(x=>x!==c):[...w.ch,c];if(!w.ch.length)w.ch=[c];render()},
 'slot-src'(el){S.slot.src=el.dataset.id;render()},
 'slot-save'(){const w=S.slot,r=S.schedules.find(x=>x.id===w.rid);const id='s'+(S.services.length+20);S.services.push({id,title:w.title,speaker:w.speaker,series:w.series,day:w.long,time:w.time+' ET',date:w.key,dur:'—',status:'scheduled',waiting:true,src:w.src,ch:w.ch,privacy:w.privacy,thumb:null,thumbOk:false,descOk:false,approved:false,desc:w.desc,rec:{size:'1.5 GB',codec:'H.264 / AAC'},tab:'details',sched:r.id,type:r.type});S.slot=null;S.sheet={type:'service',id};render();toast(w.src==='box'?'Slot saved. The streambox recording attaches by itself.':'Slot saved. Add the recording from this page.')},
 'sch-new'(){S.sch={id:null,type:'Service',name:'',rule:'weekly',dow:0,date:'Dec 24',time:'10:00 AM',ch:['yt','fb'],privacy:'Public',series:'',speaker:'',title:'',desc:'Join Realms of Revelation Ecclesia live on {date}. All are welcome.',look:'title',active:true};S.sheet={type:'sch'};render()},
 'sch-open'(el){S.sch=clone(S.schedules.find(x=>x.id===el.dataset.id));S.sheet={type:'sch'};render()},
 'sch-type'(el){S.sch.type=el.dataset.id;if(el.dataset.id==='Special')S.sch.rule='date';render()},
 'sch-rule'(el){S.sch.rule=el.dataset.id;render()},
 'sch-dow'(el){S.sch.dow=+el.dataset.id;render()},
 'sch-ch'(el){const r=S.sch,c=el.dataset.id;r.ch=r.ch.includes(c)?r.ch.filter(x=>x!==c):[...r.ch,c];if(!r.ch.length)r.ch=[c];render()},
 'sch-pause'(){S.sch.active=!S.sch.active;render()},
 'sch-save'(){const r=S.sch;if(!r.name.trim()){toast('Give the schedule a name');return}if(!r.title.trim())r.title=r.name;if(r.rule==='date')r.dow=CALDAYS.find(d=>d.key===r.date)?.dow??r.dow;if(!SERIES[r.series]&&r.series)SERIES[r.series]='night';if(r.id){const i=S.schedules.findIndex(x=>x.id===r.id);S.schedules[i]=r}else{r.id='r'+(S.schedules.length+1+Math.floor(Math.random()*90));S.schedules.push(r)}S.sch=null;S.sheet=null;S.route='services';S.svcTab='cal';render();toast(r.active?'Saved. Open slots are on the calendar.':'Saved and paused.')},
 'theme-set'(el){T.id=el.dataset.id;applyTheme();render();toast(THEMES.find(t=>t.id===T.id).name+' theme on')},
 'theme-mode'(el){T.mode=el.dataset.id;applyTheme();render()}
});
