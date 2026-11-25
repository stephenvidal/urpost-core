/* ---------- shared view bits ---------- */
const chNames=a=>a.map(c=>CH[c].n).join(', ');
const tog=(on,act,id,label,extra='')=>`<button class="tog" aria-pressed="${on}" data-act="${act}" data-id="${id}" ${extra}><span class="ck">${on?ic('check'):''}</span>${label}</button>`;
function autoCands(s){
 const look=SERIES[s.series]||'night';const alt=look==='gold'?'night':'gold';
 const sl={title:s.title,series:s.series,speaker:s.speaker,date:s.date};
 return [buildDoc('speaker',sl,look),buildDoc('title',sl,look),buildDoc('bold',sl,alt)];
}
function saveDocToLib(doc,name,tags,usedOn){
 const id='t'+(S.lib.length+1+Math.floor(Math.random()*90));
 S.lib.unshift({id,name,doc:JSON.parse(JSON.stringify(doc)),tags:tags||[],used:usedOn?[usedOn]:[],by:'You'});return id;
}
function checklist(s,dark){
 return readiness(s).map(r=>{
  const state=r.ok?(r.w?'w':''):(r.w?'w':'m');
  const icon=r.ok&&!r.w?ic('check'):r.w?ic('alert'):ic('clock');
  let btn='';
  if(r.act==='auto')btn=`<button class="btn sm pri" data-act="autodesign" data-id="${s.id}">${ic('spark','s')}Auto-design</button> <button class="btn sm" data-act="pick-lib" data-id="${s.id}">Use one from before</button>`;
  if(r.act==='approve-thumb')btn=`<button class="btn sm pri" data-act="approve-thumb" data-id="${s.id}">Approve thumbnail</button> <button class="btn sm" data-act="edit-thumb" data-id="${s.id}">Edit</button>`;
  if(r.act==='tab-details')btn=`<button class="btn sm" data-act="open-service" data-id="${s.id}">Add description</button>`;
  if(r.act==='sim')btn=`<button class="btn sm" data-act="sim-feed" data-id="${s.id}">${ic('play','s')}Simulate the feed</button>`;
  if(r.act==='approve-text')btn=`<button class="btn sm pri" data-act="approve-text" data-id="${s.id}">Approve text</button>`;
  if(r.act==='go-settings')btn=`<button class="btn sm" data-act="goto" data-id="settings:channels">Reconnect</button>`;
  return `<div class="check"><span class="ic ${state}">${icon}</span><div class="tx"><b>${r.label}</b><div class="small muted">${esc(r.detail)}</div>${btn?`<div class="row" style="margin-top:8px">${btn}</div>`:''}</div></div>`;
 }).join('');
}
function svcRow(s){
 const d=s.thumb?libi(s.thumb)?.doc:null;const n=readyCount(s);
 const st=s.status==='done'?'done':s.status==='draft'?'draft':s.approved?'scheduled':'needs';
 const lab=s.status==='scheduled'&&!s.approved?`<span class="pill s-needs">Needs approval</span>`:pill(st==='needs'?'needs':st);
 return `<button class="item" data-act="open-service" data-id="${s.id}"><div class="th" style="aspect-ratio:16/9">${d?thumb(d):`<div style="width:100%;height:100%;display:grid;place-items:center;background:var(--surface2);color:var(--muted);font-size:.7rem;aspect-ratio:16/9">No thumbnail</div>`}</div><div class="tx"><b>${esc(s.title)}</b><span>${s.day?`${s.day} · ${s.time}`:'Not scheduled'} · ${s.waiting?'recording not in yet':s.dur}</span><span>${s.type||'Service'} · ${chNames(s.ch)} · ${s.series}</span>${s.status==='done'?'':`<div class="bar" style="margin-top:6px;max-width:180px"><i style="width:${n/5*100}%"></i></div>`}</div>${lab}${ic('chev')}</button>`;
}
function postRow(p){
 const d=postDoc(p);
 return `<button class="item" data-act="open-post" data-id="${p.id}"><div class="th sq" style="width:64px;aspect-ratio:1">${thumb(d)}</div><div class="tx"><b>${esc(p.type)}${p.clip?' · '+p.clip:''}</b><span>${esc(p.text)}</span><span>${chNames(p.ch)} · ${p.when}</span></div>${pill(p.status)}${ic('chev')}</button>`;
}
function postDoc(p){
 const q=p.text.split(/(?<=[.!?])\s/)[0].slice(0,88);
 if(p.img==='frame')return buildDoc('speaker',{title:q.length>56?q.slice(0,54)+'…':q,series:'Realms of the Spirit',speaker:'Bishop Curtis',date:''},'night','1:1');
 if(p.img==='ai'){const d=buildDoc('quote',{title:q,speaker:'Bishop Curtis'},null,'1:1',AIBG[0]);d.ai=true;return d}
 return buildDoc('quote',{title:q,speaker:'Bishop Curtis'},'night','1:1');
}

/* ---------- screens ---------- */
function vHome(){
 const s=svc('s1');const n=readyCount(s);const needs=S.posts.filter(p=>p.status==='needs');
 const draft=svc('s2');
 return `<div class="head"><div><div class="eyebrow">${NOW}</div><h1>This week</h1><div class="sub">Everything for Sunday, in one place.</div></div><button class="btn pri" data-act="new">${ic('plus')}New</button></div>
 <div class="gap">
 <section class="hero"><div class="herogrid"><div><div class="eyebrow" style="color:var(--on-hero-dim)">Next service · in 4 days</div><h1>${esc(s.title)}</h1>
  <div class="muted">${s.day} · ${s.time} · ${chNames(s.ch)} · ${s.privacy}</div>
  <div style="margin:16px 0 6px" class="row"><b class="num">${n} of 5 ready</b><span class="muted small">${n===5?'It will go live by itself.':'Finish the open items to let it go live by itself.'}</span></div>
  <div class="bar"><i style="width:${n/5*100}%"></i></div>
  <div class="row" style="margin-top:16px"><button class="btn" data-act="open-service" data-id="s1">Open service</button><button class="btn" data-act="makeposts" data-id="s3">Make posts from last week</button></div></div>
  <div>${checklist(s)}</div></div></section>
 ${ingestCard()}
 <div class="cols two">
  <section class="card"><h2>Needs you</h2><div class="list">
   ${CH.fb.warn?`<button class="item alert" data-act="goto" data-id="settings:channels"><span class="ic" style="color:var(--warn)">${ic('alert')}</span><div class="tx"><b>Facebook login expires in 5 days</b><span>Reconnect so Sunday's live stream and posts keep working.</span></div><span class="btn sm">Reconnect</span></button>`:''}
   ${needs.map(p=>`<button class="item" data-act="open-post" data-id="${p.id}"><div class="th sq" style="width:52px;aspect-ratio:1">${thumb(postDoc(p))}</div><div class="tx"><b>Approve: ${esc(p.type)}</b><span>${esc(p.text)}</span></div>${ic('chev')}</button>`).join('')}
   ${draft.status==='draft'?`<button class="item" data-act="schedule-from" data-id="s2"><span class="ic" style="color:var(--info)">${ic('tv')}</span><div class="tx"><b>${esc(draft.title)} is uploaded, not scheduled</b><span>Dec 6 is the next empty Sunday.</span></div><span class="btn sm pri">Schedule</span></button>`:''}
  </div></section>
  <section class="card"><h2>Coming up</h2><div class="week">
   ${[['Wed','25','Midweek reminder posts','5:00 PM',''],['Thu','26','Quote post for Facebook and Instagram','12:00 PM','p'],['Fri','27','Clip caption','6:00 PM','p'],['Sun','29','Live: '+s.title,'10:00 AM ET','l']].map(r=>`<div class="day"><div class="d">${r[0]}<span>Nov ${r[1]}</span></div><div><div class="ev ${r[4]==='l'?'live':''}">${r[4]==='l'?'<i class="lv"></i>':''}${esc(r[2])}</div><div class="small muted">${r[3]}</div></div></div>`).join('')}
  </div></section>
 </div>
 <section class="card"><h2>Last service</h2><div class="row"><div class="th" style="width:140px">${thumb(libi('t1').doc)}</div><div class="grow"><b>${svc('s3').title}</b><div class="small muted">Nov 22 · Ended · 0 drops · 0 s off air · YouTube and Facebook closed cleanly</div></div><button class="btn sm" data-act="open-service" data-id="s3">See receipt</button></div></section>
 </div>`;
}

function vServices(){
 const up=S.services.filter(s=>s.status!=='done'),past=S.services.filter(s=>s.status==='done');
 let body='';
 if(S.svcTab==='upcoming')body=`${ingestCard()}<div class="list">${up.map(svcRow).join('')}</div>${openSlotsList()}`;
 else if(S.svcTab==='past')body=`<div class="list">${past.map(svcRow).join('')}</div>`;
 else if(S.svcTab==='cal')body=vCal();
 else body=vSchedules();
 return `<div class="head"><div><h1>Services</h1><div class="sub">Recordings that premiere as live streams.</div></div><button class="btn pri" data-act="new-schedule">${ic('plus')}Schedule a service</button></div>
 <div style="margin-bottom:14px" class="seg" role="group">${[['upcoming','Upcoming'],['past','Past'],['cal','Calendar'],['sched','Schedules']].map(t=>`<button data-act="svctab" data-id="${t[0]}" aria-pressed="${S.svcTab===t[0]}">${t[1]}</button>`).join('')}</div>${body}`;
}

function vPosts(){
 const f=S.postFilter;const groups=[['needs','Needs your approval'],['draft','Drafts'],['scheduled','Scheduled'],['done','Sent']];
 const list=S.posts.filter(p=>f==='all'||p.status===f);
 return `<div class="head"><div><h1>Posts</h1><div class="sub">Copy and images for Facebook and Instagram, in your voice.</div></div><div class="row"><button class="btn" data-act="compose">${ic('plus')}Write a post</button><button class="btn pri" data-act="makeposts" data-id="s3">${ic('spark')}Make posts from a service</button></div></div>
 <div class="seg" style="margin-bottom:16px">${[['all','All'],['needs','Needs approval'],['draft','Drafts'],['scheduled','Scheduled'],['done','Sent']].map(t=>`<button data-act="postfilter" data-id="${t[0]}" aria-pressed="${f===t[0]}">${t[1]}</button>`).join('')}</div>
 <div class="gap">${groups.map(g=>{const l=list.filter(p=>p.status===g[0]);return l.length?`<section><h3 style="margin-bottom:8px">${g[1]} <span class="muted num" style="font-weight:500">${l.length}</span></h3><div class="list">${l.map(postRow).join('')}</div></section>`:''}).join('')||'<div class="card muted">Nothing here yet.</div>'}</div>`;
}

function vStudio(){
 let body='';
 if(S.studioTab==='library'){
  const tags=['All',...new Set(S.lib.flatMap(l=>l.tags))];
  const items=S.lib.filter(l=>S.libFilter==='All'||l.tags.includes(S.libFilter));
  body=`<div class="chips" style="margin-bottom:14px">${tags.map(t=>`<button class="chip ${S.libFilter===t?'on':''}" data-act="libfilter" data-id="${esc(t)}" style="cursor:pointer">${esc(t)}</button>`).join('')}</div>
  <div class="libgrid">${items.map(l=>`<button class="tile" data-act="open-thumb" data-id="${l.id}">${thumb(l.doc)}<div class="m"><b>${esc(l.name)}</b><span>${l.used.length?'Used '+l.used.join(', '):'Not used yet'} · by ${l.by}</span></div></button>`).join('')}</div>`;
 }else if(S.studioTab==='templates'){
  const sl={title:'Walking in the Realities of the Spirit',series:'Realms of the Spirit',speaker:'Bishop Curtis',date:'Nov 29'};
  body=`<p class="muted" style="margin-bottom:12px">Templates are layouts with named slots (title, series, speaker, date, photo, logo). Change the words and the design re-flows. Save any design as a template from the editor.</p><div class="libgrid">${Object.keys(TPL).map(k=>`<button class="tile" data-act="new-from-tpl" data-id="${k}">${thumb(k==='quote'?buildDoc('quote',{title:'Your next step needs a yes.',speaker:'Bishop Curtis'},'night'):buildDoc(k,sl,'night'))}<div class="m"><b>${TPL[k].name}</b><span>Start with this</span></div></button>`).join('')}</div>`;
 }else{
  body=`<div class="cols two"><section class="card"><h2>Generate an image</h2><label class="f">What should it show?<textarea id="aiprompt">Soft light through stained glass, deep blue and gold, calm and reverent. No faces, no text.</textarea></label><div class="callout" style="margin:12px 0">${ic('info')}<div class="small">The church's brand style (colors, mood, no faces) is added to every prompt. Generated images are always labeled AI.</div></div><div class="row"><button class="btn pri" data-act="gen-images">${ic('spark')}Make 4 options</button><span class="small muted">Uses the free Workers AI image quota</span></div><div id="aigrid" style="margin-top:14px"></div></section>
  <section class="card"><h2>Frames from recordings</h2><p class="small muted" style="margin-bottom:10px">urPost grabs sharp frames while it transcribes, so there is always a speaker photo to design with.</p><div class="frames">${[1,2,3,4,5,6,7,8].map(i=>`<div class="th" style="aspect-ratio:1">${thumb({ratio:'1:1',bg:{css:'#222'},layers:[pho(0,0,100,100,'0'+(i*5)+':1'+i)]})}</div>`).join('')}</div></section></div>`;
 }
 return `<div class="head"><div><h1>Studio</h1><div class="sub">Thumbnails and images, ready to reuse.</div></div><div class="row"><button class="btn" data-act="new-from-tpl" data-id="blank">Blank canvas</button><button class="btn pri" data-act="new-from-tpl" data-id="title">${ic('plus')}Design a thumbnail</button></div></div>
 <div class="seg" style="margin-bottom:16px">${[['library','Thumbnail library'],['templates','Templates'],['images','Images and AI'],['kit','Brand kit']].map(t=>`<button data-act="studiotab" data-id="${t[0]}" aria-pressed="${S.studioTab===t[0]}">${t[1]}</button>`).join('')}</div>${body}`;
}

/* brand voice */
function voiceSample(){
 const {formal,detail,energy}=S.V.sliders;
 const open=formal<40?'You don’t walk into the Spirit by accident.':formal<70?'No one walks into the Spirit by accident.':'One does not enter the Spirit by accident.';
 const mid=detail<40?'It takes one yielded step at a time.':'It takes a decision, then one yielded step after another, in prayer and in the Word.';
 const end=energy<35?'Join us Sunday at 10:00 AM.':energy<70?'Join us live this Sunday at 10:00 AM.':'Be there this Sunday at 10:00 AM, live!';
 return `${open} ${mid} ${end} ${S.V.signoff}`;
}
const chipList=(key,arr)=>`<div class="chips">${arr.map((c,i)=>`<span class="chip">${esc(c)}<button data-act="chipdel" data-key="${key}" data-i="${i}" aria-label="Remove ${esc(c)}">${ic('x','s')}</button></span>`).join('')}<input type="text" data-chipadd="${key}" placeholder="Add and press Enter" style="width:170px;min-height:30px;padding:4px 10px;border-radius:99px"></div>`;
function sliderRow(k,l,a,b){return `<label class="f"><span class="row" style="justify-content:space-between"><span>${l}</span><span class="muted" style="font-weight:500">${a} to ${b}</span></span><input type="range" min="0" max="100" value="${S.V.sliders[k]}" data-slider="${k}"></label>`}
function vBrand(){
 const V=S.V;
 return `<div class="cols two" style="align-items:start"><div class="gap">
 <div class="callout ${V.draft?'w':'g'}" id="vbanner">${ic(V.draft?'alert':'check')}<div>${V.draft?`<b>Draft of v${V.rev+1}.</b> AI keeps using v${V.rev} until an admin approves this draft.`:`<b>v${V.rev} is live.</b> Approved Nov 12 by Pastor Elaine. Every draft is written from this version.`}</div></div>
 <section class="card"><h2>Who we are</h2><div class="gap">
  <div><div class="eyebrow">Names to get right</div>${chipList('names',V.names)}</div>
  <div><div class="eyebrow">Transcript fixes</div><div class="chips">${V.fixes.map(f=>`<span class="chip">${esc(f[0])} ${ic('chev','s')} ${esc(f[1])}</span>`).join('')}</div><div class="tiny muted" style="margin-top:6px">Applied automatically to every transcript, caption and draft.</div></div>
  <div><div class="eyebrow">Words to avoid</div>${chipList('avoid',V.avoid)}</div>
  <label class="f">Scripture rule<textarea data-in="v.scripture" style="min-height:64px">${esc(V.scripture)}</textarea></label></div></section>
 <section class="card"><h2>How we sound</h2><div class="gap">
  ${sliderRow('formal','Tone','Casual','Formal')}${sliderRow('detail','Length','Short','Detailed')}${sliderRow('energy','Energy','Reverent','Excited')}
  <div class="cols eq"><div><div class="eyebrow">Always</div>${chipList('dos',V.dos)}</div><div><div class="eyebrow">Never</div>${chipList('donts',V.donts)}</div></div>
  <div class="cols eq"><label class="f">Sign-off<input type="text" data-in="v.signoff" value="${esc(V.signoff)}"></label><label class="f">Emoji<select data-in="v.emoji">${['None','Sparingly','Freely'].map(o=>`<option ${V.emoji===o?'selected':''}>${o}</option>`).join('')}</select></label></div>
  <div><div class="eyebrow">Hashtags</div>${chipList('hashtags',V.hashtags)}</div></div></section>
 <section class="card"><h2>Per channel</h2><div class="gap">${[['fb','Facebook'],['ig','Instagram'],['yt','YouTube']].map(c=>`<label class="f">${c[1]}<input type="text" data-in="v.ch.${c[0]}" value="${esc(V.ch[c[0]])}"></label>`).join('')}</div></section>
 <section class="card"><h2>Examples</h2><div class="gap"><div><div class="eyebrow">Sounds like us</div>${V.good.map((g,i)=>`<div class="callout g" style="margin-top:6px">${ic('check')}<div class="small grow">${esc(g)}</div>${rmBtn('voice','good:'+i,'icon')}</div>`).join('')}</div><div><div class="eyebrow">Does not sound like us</div>${V.bad.map((g,i)=>`<div class="callout w" style="margin-top:6px">${ic('x')}<div class="small grow">${esc(g)}</div>${rmBtn('voice','bad:'+i,'icon')}</div>`).join('')}</div>
  ${V.learned.length?`<div><div class="eyebrow">Learned from your edits</div>${V.learned.map((g,i)=>`<div class="callout" style="margin-top:6px">${ic('spark')}<div class="small grow">${esc(g)}</div>${rmBtn('voice','learned:'+i,'icon')}</div>`).join('')}</div>`:'<p class="small muted">When you edit a draft, urPost offers to turn the change into a rule or example here.</p>'}</div></section>
 <section class="card"><h2>Versions</h2><table class="tbl"><tbody>${V.hist.map((h,hi)=>`<tr><td><b>${h[0]}</b></td><td>${h[1]}</td><td>${h[2]}</td><td class="muted">${h[3]}</td><td><button class="btn sm ghost" data-act="toast" data-id="This would restore ${h[0]} as a new draft.">Restore</button>${hi?rmBtn('ver',h[0],'icon'):''}</td></tr>`).join('')}</tbody></table></section>
 </div>
 <aside class="sticky-prev gap"><section class="card"><div class="eyebrow">Live preview</div><h2>A post in this voice</h2><p id="vsample" style="font-size:1.02rem;line-height:1.55">${esc(voiceSample())}</p><div class="small muted" style="margin-top:8px">Move a slider and the sample rewrites right away.</div></section>
 <section class="card"><div class="row"><div class="grow"><b>${V.draft?'Unsaved draft':'No changes'}</b><div class="small muted">${V.draft?'Admins approve the exact version they read.':'Edit anything on the left to start a draft.'}</div></div><button class="btn" ${V.draft?'':'disabled'} data-act="voice-discard">Discard</button><button class="btn pri" ${V.draft?'':'disabled'} data-act="voice-approve">Approve v${V.rev+1}</button></div></section></aside></div>`;
}

function vSettings(){
 const tabs=[['channels','Channels'],['box','Streambox'],['brand','Brand voice'],['team','Team'],['ai','AI and images'],['look','Appearance'],['alerts','Alerts'],['cf','Cloudflare and storage'],['bin','Recently removed']];
 let b='';
 if(S.setTab==='brand')b=vBrand();
 else if(S.setTab==='channels')b=`<div class="cols eq"><div class="list">${Object.entries(CH).filter(([k,c])=>!c.removed).map(([k,c])=>`<div class="item"><span class="ic" style="color:${c.warn?'var(--warn)':'var(--ok)'}">${ic(c.warn?'alert':'check')}</span><div class="tx"><b>${c.n}</b><span>${c.sub} · ${c.warn||'Login checked 2 h ago'}</span></div><button class="btn sm" data-act="toast" data-id="${c.n}: sign in again (demo)">${c.warn?'Reconnect':'Check'}</button>${rmBtn('channel',k,'icon')}</div>`).join('')}<button class="btn" data-act="toast" data-id="Sign in with Google or Facebook, no keys to paste (demo)">${ic('plus')}Add a channel</button></div>
  <section class="card"><h2>Website player</h2><p class="small muted" style="margin-bottom:10px">Paste once into the church website. It shows the live service, then the next one with a countdown.</p><textarea readonly style="min-height:70px;font-family:monospace;font-size:.78rem">&lt;iframe src="https://urpost.example/embed/rore" width="100%" height="420" allowfullscreen&gt;&lt;/iframe&gt;</textarea><div class="row" style="margin-top:8px"><button class="btn sm" data-act="toast" data-id="Embed code copied">${ic('copy','s')}Copy</button></div></section></div>`;
 else if(S.setTab==='team')b=`<div class="cols two"><section class="card scroll"><h2>People</h2><table class="tbl"><tr><th>Name</th><th>Role</th><th>Can approve</th><th></th></tr>${S.team.map(u=>`<tr><td>${esc(u.name)}${u.you?' <span class="muted small">(you)</span>':''}</td><td>${u.role}</td><td>${u.role==='Admin'?'Yes':'No'}</td><td>${u.you?'':rmBtn('team',u.id,'Remove')}</td></tr>`).join('')}</table><button class="btn sm" style="margin-top:10px" data-act="toast" data-id="Invite by email (demo)">${ic('plus','s')}Invite someone</button></section><section class="card"><h2>Who approves</h2><div class="list"><button class="opt" aria-pressed="true">${ic('check')}<div><b>Admins only</b><div class="small muted">Services, posts and the brand voice need an Admin to approve them.</div></div></button><button class="opt" aria-pressed="false" data-act="toast" data-id="Demo only: roles are not editable here">${ic('user')}<div><b>Anyone on the team</b><div class="small muted">Faster for small teams. Revisions still bind to what was approved.</div></div></button></div></section></div>`;
 else if(S.setTab==='alerts')b=`<div class="cols eq"><section class="card"><h2>Where alerts go</h2><div class="list">${S.alertDest.map(a=>`<div class="item"><span class="ic">${ic(a.icon)}</span><div class="tx"><b>${esc(a.name)}</b><span>Connected</span></div><span class="dot"></span>${rmBtn('alert',a.id,'icon')}</div>`).join('')}<button class="btn sm" data-act="toast" data-id="Add Telegram or email (demo)">${ic('plus','s')}Add a destination</button></div></section><section class="card"><h2>What the team hears about</h2><div class="gap">${['Service going live, and the receipt','A drop or a missed start','Posts waiting for approval','A login about to expire'].map(t=>`<div class="row" style="justify-content:space-between"><span>${t}</span>${tog(true,'noop','x','On')}</div>`).join('')}</div><div class="callout" style="margin-top:12px">${ic('info')}<div class="small">Messages say what happened, what urPost already did, and the one thing a person should do.</div></div></section></div>`;
 else if(S.setTab==='box')b=`<div class="cols eq"><section class="card gap"><h2>Where the streambox sends</h2><label class="f">Server<input type="text" readonly value="rtmp://ingest.urpost.example:1935/live"></label><label class="f">Standing weekly key<input type="text" readonly value="••••••••••7Q2F"></label><div class="row"><button class="btn sm" data-act="toast" data-id="Key copied">${ic('copy','s')}Copy</button><button class="btn sm" data-act="toast" data-id="New key made. Update the streambox before Sunday (demo).">Make a new key</button><button class="btn sm" data-act="toast" data-id="Test push received: 1080p30, H.264 / AAC, 6.0 Mbps (demo)">${ic('play','s')}Test the box</button></div><div class="callout">${ic('info')}<div class="small">Set this once on the streambox. Every feed is recorded on the VPS without re-encoding, checked, copied to storage and the NAS, and attached by the cadence below.</div></div></section>
 <section class="card gap"><h2>Matching and safety</h2>${tog(true,'noop','x','Attach each feed by the cadence below')}${tog(true,'noop','x','Ask a person when two slots match or none does')}${tog(true,'noop','x','Alert if no feed 10 minutes after the expected start')}${tog(false,'noop','x','Also relay live to YouTube and Facebook (after a rehearsal)')}<div class="scroll"><table class="tbl"><tr><th>Slot</th><th>Own key</th><th>Recording</th></tr>${S.services.filter(s=>s.status!=='done').map(s=>`<tr><td>${esc(s.title)}<div class="tiny muted">${s.day||'No date'}</div></td><td class="num">••••${s.id.toUpperCase()}9K</td><td>${s.waiting?'Waiting':'In'}</td></tr>`).join('')}</table></div></section></div>`;
 else if(S.setTab==='look')b=vLook();
 else if(S.setTab==='bin')b=vBin();
 else if(S.setTab==='ai')b=`<div class="cols eq"><section class="card gap"><h2>Copy writer</h2><label class="f">Provider<select data-in="noop"><option>Anthropic (your key)</option><option>OpenAI</option><option>Other compatible server</option></select></label><div class="row"><span class="pill s-done">Key is set</span><button class="btn sm" data-act="toast" data-id="Paste a new key. It is sealed and never shown again (demo).">Replace key</button></div><div class="callout">${ic('info')}<div class="small">The key lives in a sealed Worker secret. It never appears in the app, in logs or in prompts. AI writes drafts only; an Admin approves.</div></div></section>
 <section class="card gap"><h2>Images</h2><div class="row" style="justify-content:space-between;align-items:flex-start"><div class="grow"><b>Only backgrounds and typography</b><div class="small muted">When on, no generated image or speaker frame shows a face. Quote cards and title cards still work.</div></div>${tog(S.noFaces,'faces','x',S.noFaces?'On':'Off')}</div><div class="callout ${S.noFaces?'w':'g'}">${ic(S.noFaces?'alert':'check')}<div class="small">${S.noFaces?'Faces are blocked. Speaker frames and AI people are turned off everywhere.':'Faces are allowed. Speaker frames from the recording and AI images can include people.'}</div></div></section></div>`;
 else b=`<div class="cols three">
  <section class="card meter"><div class="eyebrow">R2 storage</div><div class="stat"><b class="num">3.2 GB</b><span class="small muted">of 10 GB free, in a new urPost bucket</span></div><div class="bar"><i style="width:32%"></i></div><div class="small muted">Working copies, thumbnails and clips. Masters move to the NAS after they air.</div></section>
  <section class="card meter"><div class="eyebrow">Cron triggers</div><div class="stat"><b class="num">1 of 5</b><span class="small muted">free triggers used</span></div><div class="bar"><i style="width:20%"></i></div><div class="small muted">One tick a minute finds due pre-flights, posts and jobs. No Queues needed.</div></section>
  <section class="card meter"><div class="eyebrow">Workers AI today</div><div class="stat"><b class="num">2,140</b><span class="small muted">of 10,000 free units</span></div><div class="bar"><i style="width:21%"></i></div><div class="small muted">Optional backup for images. Copy uses your own key.</div></section></div>
  <section class="card" style="margin-top:16px"><h2>Connected parts</h2><table class="tbl"><tbody>${[['Transcription Worker (transcribe)','Healthy','Last job 12 min ago, queue empty'],['Scheduler (1 cron tick a minute)','Healthy','Next pre-flight Sat 10:00 AM'],['Database (D1)','Healthy','Services, posts, voice versions, job rows'],['Sign-in','Google','Cloudflare Access is not set up yet'],['Live player (VPS, ffmpeg)','Online','Heartbeat 8 s ago. Idle until Sunday'],['Church PC GPU (optional)','Offline','Transcripts use the Worker']].map(r=>`<tr><td><b>${r[0]}</b></td><td><span class="pill ${r[1]==='Offline'?'s-draft':r[1]==='Google'?'s-needs':'s-done'}">${r[1]}</span></td><td class="muted">${r[2]}</td></tr>`).join('')}</tbody></table><p class="tiny muted" style="margin-top:10px">Demo values. Limits are from your account on Nov 25.</p></section>`;
 return `<div class="head"><div><h1>Settings</h1><div class="sub">Set up once, change in two minutes.</div></div><button class="btn" data-act="tour">${ic('info')}Guided tour</button></div>
 <div class="seg" style="margin-bottom:16px">${tabs.map(t=>`<button data-act="settab" data-id="${t[0]}" aria-pressed="${S.setTab===t[0]}">${t[1]}</button>`).join('')}</div>${b}`;
}

const fmtT=x=>[Math.floor(x/3600),Math.floor(x%3600/60),x%60].map(n=>String(n).padStart(2,'0')).join(':');
function ingestCard(){
 const g=S.ingest;
 if(!g){const w=S.services.find(s=>s.waiting);return w?`<section class="card row" style="margin-bottom:14px"><span class="ic" style="color:var(--muted)">${ic('tv')}</span><div class="grow"><b>Streambox is idle</b><div class="small muted">The next feed is recorded and attached to ${esc(w.title)} (${w.date}). Nothing to upload.</div></div><button class="btn sm" data-act="sim-feed" data-id="${w.id}">${ic('play','s')}Simulate a feed</button></section>`:''}
 return `<section class="card" style="margin-bottom:14px;border-color:var(--live)"><div class="ingest">${ingestInner()}</div></section>`;
}
function ingestInner(){
 const g=S.ingest,s=svc(g.sid);
 if(g.phase==='live')return `<div class="row"><span class="pill s-live">Recording from the streambox</span><b class="num">${fmtT(g.sec)}</b><span class="small muted">6.1 Mbps · 1080p30 · H.264 / AAC</span></div><div class="small" style="margin-top:8px">Attaching to <b>${esc(s.title)}</b> (${s.date}), the open slot for this week. <button class="btn sm ghost" data-act="toast" data-id="Pick another slot or make a new one (demo)">Change slot</button></div>`;
 const steps=['Checking the file','Copying to storage and the NAS','Transcribing','Checking the description against the transcript','Designing three thumbnails'];
 return `<div class="row"><b>Feed ended at ${fmtT(g.sec)}. Preparing ${esc(s.title)}</b></div><div class="gap" style="margin-top:10px;gap:6px">${steps.map((x,i)=>`<div class="row small">${i<g.step?ic('check','s'):i===g.step?'<span class="spin"></span>':'<span class="dot" style="background:var(--line)"></span>'}${x}</div>`).join('')}</div>`;
}
