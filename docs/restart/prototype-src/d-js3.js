/* ---------- sheets ---------- */
const WHENS=['Sun, Dec 6','Sun, Dec 13','Sun, Dec 20'];
const clone=o=>JSON.parse(JSON.stringify(o));
function sheetShell(title,body,foot,cls=''){return `<div class="scrim" data-act="close-sheet"></div><aside class="sheet ${cls}" role="dialog" aria-label="${esc(title)}"><header><h2>${esc(title)}</h2><button class="btn ghost sm" data-act="close-sheet" aria-label="Close">${ic('x')}</button></header><div class="body">${body}</div>${foot?`<footer id="sfoot">${foot}</footer>`:''}</aside>`}

function svcFoot(s){
 if(s.status==='done')return `<button class="btn" data-act="makeposts" data-id="${s.id}">${ic('spark')}Make posts from this</button><button class="btn pri" data-act="close-sheet">Done</button>`;
 if(s.status==='draft')return `<button class="btn pri" data-act="schedule-from" data-id="${s.id}">Schedule this service</button>`;
 const others=readiness(s).filter(r=>r.k!=='appr'&&!r.ok).length;
 if(s.approved)return `<span class="small muted grow">Approved. It goes live by itself.</span><button class="btn" data-act="approve-air" data-id="${s.id}">Withdraw approval</button>`;
 return `<span class="small muted grow">${others?`${others} item${others>1?'s':''} left before approval`:'Everything is ready'}</span><button class="btn pri" ${others?'disabled':''} data-act="approve-air" data-id="${s.id}">Approve to air</button>`;
}
function checksTab(s){
 const sets=[['Day before','Sat, Nov 28 · 10:00 AM'],['One hour before','Sun, Nov 29 · 9:00 AM'],['15 minutes before','Sun, Nov 29 · 9:45 AM']];
 const items=['Recording reads end to end','Disk space','Logins and channel identity','Platform events exist','Stream servers answer','15-second private test stream'];
 return `<div class="gap"><div class="row"><div class="grow muted small">urPost rehearses before every service and tells you in plain words if anything is off.</div><button class="btn sm" data-act="runchecks" data-id="${s.id}">Run checks now</button></div>
 ${s.checked?`<div class="callout g">${ic('check')}<div><b>All 6 checks passed</b><div class="small muted">Just now. Facebook login has 5 days left.</div></div></div>`:''}
 ${sets.map(c=>`<section class="card flat"><div class="row" style="justify-content:space-between"><b>${c[0]}</b><span class="small muted">${c[1]}</span></div>${items.map(i=>`<div class="row small" style="padding-top:6px"><span class="dot ${s.checked?'':'w'}" style="${s.checked?'':'background:var(--line)'}"></span>${i}</div>`).join('')}</section>`).join('')}</div>`;
}
function receiptTab(s){
 if(!s.receipt)return `<div class="card muted">After it airs, the receipt lands here: when it started, when each platform showed it live, any drops, and that every platform event was closed.</div>`;
 const r=s.receipt;
 return `<div class="gap"><div class="callout ${r.drops?'w':'g'}">${ic(r.drops?'alert':'check')}<div><b>${r.result}</b><div class="small">Started ${r.start} · ${r.drops} drops · ${r.off} off air</div>${r.note?`<div class="small muted" style="margin-top:4px">${r.note}</div>`:''}</div></div>
 <section class="card scroll"><table class="tbl"><tr><th>Channel</th><th>Went live</th><th>Stream</th><th>Closed</th></tr>${r.dest.map(d=>`<tr><td><b>${d[0]}</b></td><td>${d[1]}</td><td>${d[2]}</td><td>${d[3]}</td></tr>`).join('')}</table></section></div>`;
}
function detailsTab(s){
 const d=s.thumb?libi(s.thumb).doc:null;const ro=s.status==='done';
 return `<div class="gap">
 ${ro?'':`<section class="card"><h2>Ready to air?</h2><div id="svcchecks">${checklist(s)}</div></section>`}
 <section class="card"><h2>Thumbnail</h2><div class="cols eq" style="align-items:center"><div>${d?thumb(d):`<div class="th" style="display:grid;place-items:center;color:var(--muted)">No thumbnail yet</div>`}</div><div class="gap"><div class="small muted">${d?`From the library: ${esc(libi(s.thumb).name)}`:'Start with an auto-designed one, or reuse a design from a past service.'}</div><div class="row">${ro?'':`<button class="btn sm pri" data-act="autodesign" data-id="${s.id}">${ic('spark','s')}Auto-design</button><button class="btn sm" data-act="pick-lib" data-id="${s.id}">${ic('lib','s')}Library</button>${d?`<button class="btn sm" data-act="edit-thumb" data-id="${s.id}">Edit</button>`:''}`}</div></div></div></section>
 <section class="card gap"><h2>Details</h2>
  <label class="f">Title<input type="text" data-in="svc.title" value="${esc(s.title)}" ${ro?'disabled':''}></label>
  <label class="f"><span class="row" style="justify-content:space-between"><span>Description</span>${ro?'':`<button class="btn sm ghost" data-act="fill-desc" data-id="${s.id}" style="margin:-6px 0">${ic('spark','s')}Write from transcript</button>`}</span><textarea id="sdesc" data-in="svc.desc" ${ro?'disabled':''} placeholder="Short summary, who is speaking, and a welcome.">${esc(s.desc)}</textarea></label>
  <div class="cols eq"><label class="f">Series<select data-in="svc.series" ${ro?'disabled':''}>${Object.keys(SERIES).map(k=>`<option ${s.series===k?'selected':''}>${k}</option>`).join('')}</select></label><label class="f">Privacy<select data-in="svc.privacy" ${ro?'disabled':''}>${['Public','Unlisted','Private'].map(k=>`<option ${s.privacy===k?'selected':''}>${k}</option>`).join('')}</select></label></div>
  <div><div class="eyebrow" style="margin-bottom:6px">Goes live on</div><div class="row">${['yt','fb'].filter(chOn).map(c=>tog(s.ch.includes(c),'svc-ch',s.id+':'+c,CH[c].n)).join('')}</div></div>
  <div class="small muted">${s.day?`${s.day} · ${s.time} · recording ${s.dur} · ${s.rec.size}, ${s.rec.codec}`:`Recording ${s.dur} · ${s.rec.size}, ${s.rec.codec}`}</div></section></div>`;
}
function svcSheet(){
 const s=svc(S.sheet.id);const t=s.tab;
 const body=`<div id="shead" class="row">${pill(s.status==='done'?'done':s.status==='draft'?'draft':s.approved?'scheduled':'needs')}<span class="muted small">${s.day?`${s.day} · ${s.time}`:'Not scheduled'}</span></div>
 <div class="tabs" role="tablist">${[['details','Details'],['checks','Pre-flight'],['receipt','Receipt']].map(x=>`<button role="tab" aria-selected="${t===x[0]}" data-act="stab" data-id="${x[0]}">${x[1]}</button>`).join('')}</div>
 ${t==='details'?detailsTab(s):t==='checks'?checksTab(s):receiptTab(s)}`;
 return sheetShell(s.title,body,svcFoot(s),'wide');
}

/* posts */
const REW={'Shorter':t=>t.split(/(?<=[.!?])\s/).slice(0,1).join(' '),'Warmer':t=>t.startsWith('Friends')?t:'Friends, '+t.charAt(0).toLowerCase()+t.slice(1),'Add scripture':t=>t.includes('Romans')?t:t+' (Romans 8:14, NKJV)','Add a next step':t=>t.includes('Sunday')?t:t+' Join us live this Sunday at 10:00 AM.'};
const POSTWHEN=['Thu, Nov 26 · 12:00 PM','Fri, Nov 27 · 6:00 PM','Sat, Nov 28 · 9:00 AM','Not scheduled'];
function postHead(p){return `${pill(p.status)}<span class="small muted">Revision ${p.rev}${p.approvedRev?` · approved revision ${p.approvedRev}`:' · not approved yet'}</span>`}
function postFoot(p){
 if(p.status==='done')return `<button class="btn pri" data-act="close-sheet">Close</button>`;
 if(p.status==='draft')return `<button class="btn danger" data-act="post-discard" data-id="${p.id}">Discard</button><button class="btn pri" data-act="post-ready" data-id="${p.id}">Send for approval</button>`;
 if(p.status==='needs')return `<span class="small muted grow">You approve exactly this text, image and channels.</span><button class="btn pri" data-act="post-approve" data-id="${p.id}">Approve revision ${p.rev}</button>`;
 return `<span class="small muted grow">Editing now makes revision ${p.approvedRev+1}, which needs approval again.</span><button class="btn" data-act="post-pause" data-id="${p.id}">Pause</button>`;
}
function teachHTML(p){
 if(p.taught||p.text===p.orig||!p.orig)return '';
 const shorter=p.text.length<p.orig.length*.8;
 return `<div class="callout">${ic('spark')}<div class="grow"><b>${shorter?'You shortened this draft.':'You changed this draft.'}</b><div class="small muted">${shorter?'Teach the voice to keep posts this short?':'Save your version as a good example?'}</div><div class="row" style="margin-top:8px"><button class="btn sm pri" data-act="teach-yes" data-id="${p.id}">${shorter?'Keep posts short':'Save as example'}</button><button class="btn sm ghost" data-act="teach-no" data-id="${p.id}">Not now</button></div></div></div>`;
}
function previewHTML(p){return `<div class="fbprev"><div class="h"><span class="av">RORE</span><div><b class="small">Realms of Revelation Ecclesia</b><div class="tiny muted">${p.when}</div></div></div><div class="t" id="prevtext">${esc(p.text)||'<span class="muted">Your words appear here.</span>'}</div>${thumb(postDoc(p))}</div>`}
function postSheet(){
 const p=post(S.sheet.id);const ro=p.status==='done';
 const body=`<div id="phead" class="row">${postHead(p)}</div>
 ${p.from?`<div class="small muted">From <b>${esc(svc(p.from).title)}</b> (${svc(p.from).date})${p.clip?` · clip ${p.clip}`:''}</div>`:''}
 <section class="card gap"><div class="row">${['fb','ig'].filter(chOn).map(c=>tog(p.ch.includes(c),'post-ch',p.id+':'+c,CH[c].n,ro?'disabled':'')).join('')}</div>
  <label class="f">Copy<textarea id="ptext" data-in="post.text" ${ro?'disabled':''} style="min-height:130px" placeholder="Write something, or ask urPost for a first draft.">${esc(p.text)}</textarea></label>
  <div class="row" style="justify-content:space-between"><span class="tiny muted"><span id="pcount">${p.text.length}</span> characters · written in Brand voice v${S.V.rev}</span>${ro?'':`<button class="btn sm ghost" data-act="goto" data-id="settings:brand">Open voice</button>`}</div>
  ${ro?'':`<div class="chips">${Object.keys(REW).map(h=>`<button class="chip" style="cursor:pointer" data-act="rewrite" data-id="${p.id}" data-h="${h}">${ic('spark','s')}${h}</button>`).join('')}<button class="chip" style="cursor:pointer" data-act="rewrite" data-id="${p.id}" data-h="Start over">Start over</button></div>`}
  <div id="teach">${teachHTML(p)}</div></section>
 <section class="card gap"><h2>Image</h2><div class="imgs">${[['quote','Quote card'],['frame','Speaker frame'],['ai','AI image']].filter(k=>!(S.noFaces&&k[0]==='frame')).map(k=>`<button aria-pressed="${p.img===k[0]}" ${ro?'disabled':''} data-act="post-img" data-id="${p.id}" data-k="${k[0]}">${thumb(postDoc({...p,img:k[0]}))}<span>${k[1]}</span></button>`).join('')}</div>
  ${ro?'':`<div class="row"><button class="btn sm" data-act="post-gen" data-id="${p.id}">${ic('spark','s')}Make a different AI image</button><button class="btn sm" data-act="toast" data-id="Opens the designer with this quote card (demo)">Edit in designer</button></div>`}</section>
 <section class="card gap"><h2>When</h2><select data-in="post.when" ${ro?'disabled':''}>${POSTWHEN.map(w=>`<option ${p.when===w?'selected':''}>${w}</option>`).join('')}${ro?`<option selected>${p.when}</option>`:''}</select><div class="small muted">Suggested: lunch hour on a weekday. A post more than 2 hours late is held for a person instead of sending.</div></section>
 <section class="gap"><div class="eyebrow">Preview on Facebook</div><div id="pprev">${previewHTML(p)}</div></section>`;
 return sheetShell(p.type,body,postFoot(p),'wide');
}

/* make posts */
const MK=[['quote','Quote posts','2 quotes from the sermon'],['clip','Clip captions','3 moments, with times'],['reminder','Midweek reminder','1 post'],['blog','Blog recap','Study notes style']];
function mkSheet(){
 const m=S.mkposts;const s=svc(m.sid);
 if(m.stage>0)return sheetShell('Writing drafts',`<div class="card gap" style="text-align:center;padding:30px"><span class="spin" style="margin:auto"></span><b>${['','Reading the transcript','Choosing the strongest moments','Writing in Brand voice v'+S.V.rev][m.stage]}</b><div class="bar"><i style="width:${m.stage*33}%"></i></div><div class="small muted">Drafts only. Nothing is sent until a person approves it.</div></div>`,'');
 const body=`<section class="card gap"><div class="small muted">Source</div><div class="row"><div class="th" style="width:130px">${thumb(libi(s.thumb)?.doc)}</div><div class="grow"><b>${esc(s.title)}</b><div class="small muted">${s.date} · transcript ready · ${s.dur}</div></div></div></section>
 <section class="card gap"><h2>What to write</h2>${MK.map(k=>tog(m.types.includes(k[0]),'mk-toggle',k[0],`${k[1]} <span class="muted" style="font-weight:500">${k[2]}</span>`)).join('')}</section>
 <section class="card gap"><h2>Pictures</h2><div class="imgs">${[['quote','Quote cards'],['frame','Speaker frames'],['ai','AI images']].map(k=>`<button aria-pressed="${m.img===k[0]}" data-act="mk-img" data-id="${k[0]}">${thumb(postDoc({text:TRANSCRIPT_QUOTES[0],img:k[0]}))}<span>${k[1]}</span></button>`).join('')}</div></section>`;
 return sheetShell('Make posts from a service',body,`<button class="btn" data-act="close-sheet">Cancel</button><button class="btn pri" ${m.types.length?'':'disabled'} data-act="mk-go">${ic('spark')}Write drafts</button>`,'wide');
}

/* library thumb sheet */
function thumbSheet(){
 const l=libi(S.sheet.id);
 const body=`${thumb(l.doc)}<section class="card gap"><div><b>${esc(l.name)}</b><div class="small muted">By ${l.by} · ${l.doc.ratio} · ${TPL[l.doc.tpl].name} layout</div></div><div class="chips">${l.tags.map(t=>`<span class="chip">${esc(t)}</span>`).join('')}</div><div class="small muted">${l.used.length?'Used on '+l.used.join(', '):'Not used yet'}</div></section>
 <section class="card gap"><h2>Reuse it</h2><button class="opt" data-act="thumb-use" data-id="${l.id}">${ic('check')}<div><b>Use as is on next Sunday's service</b><div class="small muted">Attaches it to Walking in the Realities of the Spirit. It still needs approval.</div></div></button><button class="opt" data-act="thumb-dup" data-id="${l.id}">${ic('copy')}<div><b>Duplicate and update the words</b><div class="small muted">Same look, new title and date.</div></div></button><button class="opt" data-act="thumb-tpl" data-id="${l.id}">${ic('lib')}<div><b>Save as a template</b><div class="small muted">Turns this layout into a reusable one with slots.</div></div></button></section>`;
 return sheetShell('Thumbnail',body,`${rmBtn('lib',l.id,'Remove','btn danger')}<button class="btn pri" data-act="thumb-edit" data-id="${l.id}">Open in editor</button>`);
}

/* schedule wizard */
function schedSheet(){
 const w=S.sched;const steps=['Recording','Details','Thumbnail','Review'];
 let b='',f='';
 const rec=w.rec?svc(w.rec):null;
 if(w.step===0){
  const cands=S.services.filter(s=>s.status==='draft');
  b=`<div class="list">${cands.map(s=>`<button class="opt" aria-pressed="${w.rec===s.id}" data-act="sched-rec" data-id="${s.id}"><span class="ic">${ic('tv')}</span><div class="grow"><b>${esc(s.title)}</b><div class="small muted">Uploaded Nov 23 · ${s.dur} · ${s.rec.size} · ${s.rec.codec} · transcript ready</div></div></button>`).join('')}
  <div class="card gap" style="border-style:dashed"><b>Upload a new recording</b>${w.uploading==null?`<div class="small muted">The file goes straight to storage in small pieces, so large files and bad connections are fine. A dropped connection picks up where it stopped.</div><div><button class="btn" data-act="sched-upload">${ic('up')}Choose a file</button></div>`:`<div class="small">sunday-service-final.mp4 · ${Math.round(w.uploading*16/100)/10} of 1.6 GB</div><div class="bar"><i style="width:${w.uploading}%"></i></div><div class="tiny muted">${w.uploading<100?'Uploading in 8 MB pieces':'Done. Checking it is H.264 and AAC'}</div>`}</div></div>`;
  f=`<button class="btn pri" ${w.rec?'':'disabled'} data-act="sched-next">Continue</button>`;
 }else if(w.step===1){
  b=`<div class="callout">${ic('spark')}<div class="small">Title and description are filled in from the transcript and the church's voice. Change anything.</div></div>
  <label class="f">Title<input type="text" data-in="sched.title" value="${esc(w.title)}"></label>
  <label class="f">Description<textarea id="sdesc2" data-in="sched.desc">${esc(w.desc)}</textarea></label>
  <div><div class="eyebrow" style="margin-bottom:6px">Which Sunday</div><div class="row">${WHENS.map((x,i)=>`<button class="tog" aria-pressed="${w.when===i}" data-act="sched-when" data-id="${i}">${x}${i===0?' (next empty)':''}</button>`).join('')}</div><div class="small muted" style="margin-top:6px">10:00 AM ET, your usual service time.</div></div>
  <div><div class="eyebrow" style="margin-bottom:6px">Goes live on</div><div class="row">${['yt','fb'].filter(chOn).map(c=>tog(w.ch.includes(c),'sched-ch',c,CH[c].n)).join('')}</div></div>
  <label class="f">Privacy<select data-in="sched.privacy">${['Public','Unlisted','Private'].map(k=>`<option ${w.privacy===k?'selected':''}>${k}</option>`).join('')}</select></label>`;
  f=`<button class="btn" data-act="sched-back">Back</button><button class="btn pri" data-act="sched-next">Continue</button>`;
 }else if(w.step===2){
  b=`<div class="callout">${ic('spark')}<div class="small">Three auto-designs from your ${esc(rec.series)} look. Pick one, edit it, or reuse an old one.</div></div>
  <div class="cands">${w.cands.map((d,i)=>`<button aria-pressed="${w.candIdx===i}" data-act="sched-cand" data-id="${i}">${thumb(d)}<span>${['Speaker','Title card','Bold'][i]}</span></button>`).join('')}</div>
  <div class="row"><button class="btn" data-act="sched-edit">Edit this design</button><button class="btn" data-act="pick-lib" data-id="sched">${ic('lib')}Use one from before</button><button class="btn ghost" data-act="sched-skip">Skip for now</button></div>`;
  f=`<button class="btn" data-act="sched-back">Back</button><button class="btn pri" data-act="sched-next">Continue</button>`;
 }else{
  const fake={...rec,title:w.title,descOk:false,thumb:w.thumbDoc?'x':null,thumbOk:false,ch:w.ch,approved:false};
  b=`<section class="card gap"><div class="row"><div class="th" style="width:150px">${thumb(w.thumbDoc)}</div><div class="grow"><b>${esc(w.title)}</b><div class="small muted">${WHENS[w.when]} · 10:00 AM ET · ${chNames(w.ch)} · ${w.privacy}</div></div></div></section>
  <section class="card"><h2>What is left after scheduling</h2><div class="check"><span class="ic">${ic('check')}</span><div class="tx"><b>Recording checked</b></div></div><div class="check"><span class="ic w">${ic('clock')}</span><div class="tx"><b>Title and description need approval</b><div class="small muted">Pastor Elaine gets a note.</div></div></div><div class="check"><span class="ic ${w.thumbDoc?'w':'m'}">${ic(w.thumbDoc?'clock':'clock')}</span><div class="tx"><b>${w.thumbDoc?'Thumbnail needs approval':'Thumbnail still needed'}</b></div></div></section>
  <div class="callout">${ic('info')}<div class="small">Scheduling does not put anything on air. The service goes live only after it is approved and every check is green.</div></div>`;
  f=`<button class="btn" data-act="sched-back">Back</button><button class="btn pri" data-act="sched-finish">Schedule it</button>`;
 }
 const prog=`<div class="steps">${steps.map((x,i)=>`<i class="${i<=w.step?'on':''}"></i>`).join('')}</div><div class="eyebrow">Step ${w.step+1} of 4 · ${steps[w.step]}</div>`;
 return sheetShell('Schedule a service',prog+b,f,'wide');
}
function tourSheet(){
 const t=[['Ask urPost','Type what you need in plain words. urPost shows a plan, you tap Do it','ask:'],['Control room','Watch Sunday live: health, a drop and recovery, comments and prayer requests','live-open:s1'],['One-step approval','See what viewers will see, then approve it all at once','review:s1'],['Activity','Who changed what, and when','activity:'],['Plan B','What the team does if urPost can\'t go live','planb:'],['Streambox cadence','See where the next feed goes, change it, and fill a missed week','goto:services'],['Designer','Open the thumbnail editor with three auto-designs for Sunday','autodesign:s1'],['Reuse','Pick a past thumbnail from the library','goto:studio'],['Approvals','Edit an approved post and watch it become a new revision','open-post:p3'],['Brand voice','Move a slider and see a post rewrite live','goto:settings:brand'],['Schedule','Walk through scheduling a service in four steps','new-schedule:'],['Make posts','Turn last week\'s service into drafts','makeposts:s3'],['Schedules','See Service, Study and Special slots on the calendar','goto:services'],['Themes','Try the six themes, each in light and dark','goto:settings:look']];
 return sheetShell('Guided tour',`<p class="muted">This is a clickable prototype with sample data. Nothing is sent anywhere. Try these:</p><div class="list">${t.map(x=>{const [a,i]=[x[2].slice(0,x[2].indexOf(':')),x[2].slice(x[2].indexOf(':')+1)];return `<button class="item" data-act="tour-go" data-a="${a}" data-id="${i}"><div class="tx"><b>${x[0]}</b><span>${x[1]}</span></div>${ic('chev')}</button>`}).join('')}</div>`,'');
}
function sheetHTML(){
 const t=S.sheet?.type;
 return t==='service'?svcSheet():t==='post'?postSheet():t==='mk'?mkSheet():t==='thumb'?thumbSheet():t==='sched'?schedSheet():t==='tour'?tourSheet():t==='slot'?slotSheet():t==='sch'?schSheet():'';
}
function modalHTML(){
 const m=S.modal;if(!m)return '';
 if(m.type==='new')return `<div class="modal" data-act="close-modal"><div class="box" data-stop><h2>Start something</h2><div class="list">${[['Schedule a service','Premiere a recording as a live stream','new-schedule','tv'],['Write a post','Copy and an image for Facebook and Instagram','compose','chat'],['Design a thumbnail','Auto-design or start from a template','new-from-tpl:title','brush'],['Make posts from a service','Drafts from the transcript','makeposts:s3','spark']].map(x=>`<button class="item" data-act="${x[2].split(':')[0]}" data-id="${x[2].split(':')[1]||''}"><span class="ic">${ic(x[3])}</span><div class="tx"><b>${x[0]}</b><span>${x[1]}</span></div>${ic('chev')}</button>`).join('')}</div><button class="btn" data-act="close-modal">Cancel</button></div></div>`;
 if(m.type==='pick'){
  const ctxS=m.ctx==='sched'?{series:S.sched.title?svc(S.sched.rec).series:''}:svc(m.ctx);
  const ord=[...S.lib].sort((a,b)=>(b.tags.includes(ctxS.series)?1:0)-(a.tags.includes(ctxS.series)?1:0));
  return `<div class="modal" data-act="close-modal"><div class="box" data-stop><div class="row"><h2 class="grow">Thumbnail library</h2><button class="btn ghost sm" data-act="close-modal">${ic('x')}</button></div><div class="pickgrid">${ord.map(l=>`<button class="tile" data-act="pick-use" data-id="${l.id}">${thumb(l.doc)}<div class="m"><b>${esc(l.name)}</b><span>${l.tags.includes(ctxS.series)?'Same series · ':''}${l.used.length?'Used '+l.used.join(', '):'Not used yet'}</span></div></button>`).join('')}</div></div></div>`;
 }
 return '';
}

/* ---------- designer ---------- */
let D=null;
function openDesigner(o){
 D={doc:o.doc,hist:[JSON.stringify(o.doc)],idx:0,sel:null,tab:'edit',name:o.name||'Untitled design',ctx:o.ctx||{type:'new'},cands:o.cands||null,candIdx:0,dirty:false,confirm:false,ai:null,aiBusy:false,libId:o.libId||null};
 S.sheet=null;S.modal=null;render();
}
function dCommit(){const j=JSON.stringify(D.doc);if(j===D.hist[D.idx])return;D.hist=D.hist.slice(0,D.idx+1);D.hist.push(j);D.idx=D.hist.length-1;D.dirty=true}
const dLayer=()=>D.doc.layers.find(l=>l.id===D.sel);
function dPanel(){
 const l=dLayer();let b='';
 if(D.tab==='edit'){
  if(!l)b=`<div class="callout">${ic('info')}<div class="small">Tap any text, shape or photo on the canvas to edit it. Drag to move it.</div></div><div class="gap"><div class="eyebrow">Quick edit</div>${D.doc.layers.filter(x=>x.kind==='text'&&x.slot!=='qm').map(x=>`<button class="layer" data-act="d-sel" data-id="${x.id}">${ic('type','s')}<span class="k">${esc(x.text)}</span></button>`).join('')}</div>`;
  else if(l.kind==='text')b=`<label class="f">Text<textarea id="dtext" data-in="l.text" style="min-height:76px">${esc(l.text)}</textarea></label>
   <label class="f"><span class="row" style="justify-content:space-between"><span>Size</span><span class="muted num">${l.size}</span></span><input type="range" min="2" max="16" step=".2" value="${l.size}" data-in="l.size"></label>
   <div class="cols eq"><label class="f">Font<select data-in="l.font">${[['disp','Bricolage'],['serif','Fraunces'],['body','Instrument']].map(f=>`<option value="${f[0]}" ${l.font===f[0]?'selected':''}>${f[1]}</option>`).join('')}</select></label><label class="f">Weight<select data-in="l.weight">${[[500,'Regular'],[700,'Bold'],[800,'Heavy']].map(f=>`<option value="${f[0]}" ${+l.weight===f[0]?'selected':''}>${f[1]}</option>`).join('')}</select></label></div>
   <div class="row"><div class="seg">${['left','center','right'].map(a=>`<button data-act="d-align" data-id="${a}" aria-pressed="${l.align===a}">${a[0].toUpperCase()+a.slice(1)}</button>`).join('')}</div></div>
   <div><div class="eyebrow" style="margin-bottom:6px">Color</div><div class="sw">${SWATCH.map(c=>`<button style="background:${c}" aria-label="${c}" aria-pressed="${l.color.toLowerCase()===c}" data-act="d-color" data-id="${c}"></button>`).join('')}</div></div>
   <div class="row">${tog(l.upper,'d-toggle','upper','CAPITALS')}${tog(l.shadow,'d-toggle','shadow','Shadow')}</div>
   <button class="btn danger sm" data-act="d-del">${ic('trash','s')}Remove</button>`;
  else if(l.kind==='photo')b=`<div class="eyebrow">Pick a frame from the recording</div><div class="frames">${['05:12','18:40','31:05','41:12','44:50','49:33','52:08','58:20'].map(t=>`<button aria-pressed="${l.label==='Frame '+t}" data-act="d-frame" data-id="${t}"><div class="th" style="aspect-ratio:1">${thumb({ratio:'1:1',bg:{css:'#222'},layers:[pho(0,0,100,100,t)]})}</div></button>`).join('')}</div><button class="btn sm" data-act="toast" data-id="Upload a photo from your device (demo)">${ic('up','s')}Use my own photo</button><button class="btn danger sm" data-act="d-del">${ic('trash','s')}Remove</button>`;
  else b=`<div><div class="eyebrow" style="margin-bottom:6px">Color</div><div class="sw">${SWATCH.map(c=>`<button style="background:${c}" aria-label="${c}" aria-pressed="${l.color.toLowerCase()===c}" data-act="d-color" data-id="${c}"></button>`).join('')}</div></div><button class="btn danger sm" data-act="d-del">${ic('trash','s')}Remove</button>`;
 }else if(D.tab==='bg'){
  b=`<div class="eyebrow">Brand colors</div><div class="bgs">${BGS.map(x=>`<button aria-pressed="${D.doc.bg.id===x.id}" style="background:${x.css}" data-act="d-bg" data-id="${x.id}">${x.name}</button>`).join('')}</div>
  <div><button class="btn" data-act="d-ai" ${D.aiBusy?'disabled':''}>${ic('spark')}Generate a background</button></div>
  ${D.aiBusy?`<div class="row"><span class="spin"></span><span class="small muted">Making 4 options in the church's style</span></div>`:''}
  ${D.ai?`<div class="bgs" style="grid-template-columns:repeat(2,1fr)">${AIBG.map(x=>`<button aria-pressed="${D.doc.bg.id===x.id}" style="background:${x.css};height:70px" data-act="d-bg" data-id="${x.id}">${x.name}</button>`).join('')}</div><div class="tiny muted">AI backgrounds carry an AI label.</div>`:''}
  <div class="callout">${ic('info')}<div class="small">Text color flips to stay readable when you pick a light background.</div></div>`;
 }else if(D.tab==='layers'){
  b=`<div class="gap">${[...D.doc.layers].reverse().map(x=>`<div class="layer" aria-pressed="${D.sel===x.id}"><button class="mini" data-act="d-sel" data-id="${x.id}" style="flex:1;text-align:left;display:flex;gap:8px;align-items:center;color:inherit">${ic(x.kind==='text'?'type':x.kind==='shape'?'shape':x.kind==='photo'?'image':'spark','s')}<span class="k">${esc(x.kind==='text'?x.text:x.name)}</span></button><button class="mini" aria-label="Bring forward" data-act="d-up" data-id="${x.id}">${ic('up','s')}</button><button class="mini" aria-label="Send back" data-act="d-down" data-id="${x.id}">${ic('down','s')}</button></div>`).join('')}</div><button class="btn sm" data-act="d-savetpl">${ic('lib','s')}Save this layout as a template</button>`;
 }else{
  b=`<div class="gap"><button class="btn" data-act="d-add" data-id="text">${ic('type')}Add text</button><button class="btn" data-act="d-add" data-id="shape">${ic('shape')}Add a shape</button><button class="btn" ${S.noFaces?'disabled':''} data-act="d-add" data-id="photo">${ic('image')}${S.noFaces?'Speaker frames are off (faces blocked)':'Add a speaker frame'}</button><button class="btn" data-act="d-add" data-id="logo">${ic('spark')}Add the logo</button></div>`;
 }
 return `<div class="tabs" role="tablist">${[['edit','Edit'],['bg','Background'],['layers','Layers'],['add','Add']].map(t=>`<button role="tab" aria-selected="${D.tab===t[0]}" data-act="d-tab" data-id="${t[0]}">${t[1]}</button>`).join('')}</div><div class="pb">${b}</div>`;
}
function designerHTML(){
 if(!D)return '';
 const s=D.ctx.type==='service'?svc(D.ctx.id):null;
 return `<div class="dz"><header><button class="btn ghost sm" style="color:#fff" data-act="d-close" aria-label="Close editor">${ic('x')}</button><input type="text" data-in="d.name" value="${esc(D.name)}" aria-label="Design name"><span class="grow"></span><button class="btn sm" data-act="d-undo" ${D.idx?'':'disabled'} aria-label="Undo">${ic('undo','s')}</button><button class="btn sm" data-act="d-redo" ${D.idx<D.hist.length-1?'':'disabled'} aria-label="Redo">${ic('redo','s')}</button><button class="btn sm" data-act="d-save">Save</button>${s?`<button class="btn sm pri" data-act="d-use">Use it</button>`:''}</header>
 ${D.confirm?`<div class="confirm"><span>You have changes that are not saved to the library.</span><span class="row"><button class="btn sm" data-act="d-keep">Keep editing</button><button class="btn sm" data-act="d-discard">Discard</button><button class="btn sm pri" data-act="d-save-close">Save and close</button></span></div>`:''}
 <div class="dzb"><div class="stage"><div class="canvaswrap">${thumb(D.doc,{id:'canvas',sel:D.sel})}</div>
  ${D.cands?`<section><div class="eyebrow" style="margin-bottom:6px">Auto-designed for ${esc(s?s.title:'this')}</div><div class="cands">${D.cands.map((d,i)=>`<button aria-pressed="${D.candIdx===i}" data-act="d-cand" data-id="${i}">${thumb(d)}<span>${['Speaker','Title card','Bold'][i]}</span></button>`).join('')}</div></section>`:''}
  <section><div class="eyebrow" style="margin-bottom:6px">Switch layout, your words stay</div><div class="tpls">${Object.keys(TPL).map(k=>`<button aria-pressed="${D.doc.tpl===k}" data-act="d-tpl" data-id="${k}">${thumb(buildDoc(k,D.doc.slots,null,'16:9',D.doc.bg))}<span>${TPL[k].name}</span></button>`).join('')}</div></section></div>
  <div class="panel" id="dpanel">${dPanel()}</div></div></div>`;
}
function refreshCanvas(){const c=$('#canvas');if(c)c.outerHTML=thumb(D.doc,{id:'canvas',sel:D.sel})}
