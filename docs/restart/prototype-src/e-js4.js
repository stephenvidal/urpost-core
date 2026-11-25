/* ---------- shell + render ---------- */
const NAV=[['home','Home','home'],['services','Services','tv'],['posts','Posts','chat'],['studio','Studio','brush'],['settings','Settings','gear']];
const badgeFor=r=>r==='posts'?S.posts.filter(p=>p.status==='needs').length:r==='home'?(readyCount(svc('s1'))<5?1:0):0;
function rail(){return `<nav class="rail" aria-label="Main"><div class="brand"><span class="mk">u</span>urPost</div>${NAV.map(n=>`<button class="nv" data-act="nav" data-id="${n[0]}" ${S.route===n[0]?'aria-current="page"':''}>${ic(n[2])}${n[1]}${badgeFor(n[0])?`<span class="badge">${badgeFor(n[0])}</span>`:''}</button>`).join('')}<div class="org"><b>Realms of Revelation Ecclesia</b>Media team · Prototype</div></nav>`}
function topbar(){return `<header class="top"><div class="brand"><span class="mk">u</span>urPost</div><button class="btn sm" data-act="tour">${ic('info','s')}Tour</button></header>`}
function bnav(){return `<nav class="bnav" aria-label="Main">${NAV.map(n=>`<button data-act="nav" data-id="${n[0]}" ${S.route===n[0]?'aria-current="page"':''}>${ic(n[2])}${n[1]}${badgeFor(n[0])?`<span class="badge">${badgeFor(n[0])}</span>`:''}</button>`).join('')}</nav>`}
function screen(){return S.route==='services'?vServices():S.route==='posts'?vPosts():S.route==='studio'?vStudio():S.route==='settings'?vSettings():vHome()}
function render(){
 const sc=[window.scrollY,$('.sheet .body')?.scrollTop||0,$('#dpanel')?.scrollTop||0,$('.dz .stage')?.scrollTop||0];
 $('#app').innerHTML=`<div class="app">${rail()}<div style="min-width:0">${topbar()}<main class="main">${S.demoBar?`<div class="demo"><span>Prototype with sample data. Nothing is sent or saved.</span><button data-act="demo-hide">Hide</button></div>`:''}${screen()}</main></div>${bnav()}</div>${sheetHTML()}${modalHTML()}${designerHTML()}${S.toast?`<div class="toast" role="status">${esc(S.toast)}</div>`:''}`;
 window.scrollTo(0,sc[0]);const a=$('.sheet .body');if(a)a.scrollTop=sc[1];const b=$('#dpanel');if(b)b.scrollTop=sc[2];const c=$('.dz .stage');if(c)c.scrollTop=sc[3];
}
let toastT;
function toast(m){S.toast=m;clearTimeout(toastT);$$('.toast').forEach(x=>x.parentNode.removeChild(x));document.body.insertAdjacentHTML('beforeend',`<div class="toast" role="status">${esc(m)}</div>`);toastT=setTimeout(()=>{S.toast='';$$('.toast').forEach(x=>x.parentNode.removeChild(x))},2600)}
function go(r){S.route=r;S.sheet=null;S.modal=null;try{history.replaceState(null,'','#'+r)}catch(e){}render();window.scrollTo(0,0)}
function openSvc(id){const s=svc(id);if(s.status==='done'&&s.tab==='details')s.tab='receipt';S.sheet={type:'service',id};S.modal=null;render()}
function attachThumb(sid,libId){const s=svc(sid);s.thumb=libId;s.thumbOk=false;if(s.approved){s.approved=false;toast('New thumbnail makes a new revision. Approve it again.')}const l=libi(libId);if(l&&!l.used.includes(s.date))l.used.push(s.date)}
function refreshSvc(){const s=svc(S.sheet.id);const c=$('#svcchecks');if(c)c.innerHTML=checklist(s);const f=$('#sfoot');if(f)f.innerHTML=svcFoot(s);const h=$('#shead');if(h)h.firstElementChild.outerHTML=pill(s.status==='done'?'done':s.status==='draft'?'draft':s.approved?'scheduled':'needs')}
function svcEdited(s){if(s.approved){s.approved=false;toast('Edited. This is a new revision and needs approval again.')}refreshSvc()}
function refreshPost(p){const h=$('#phead');if(h)h.innerHTML=postHead(p);const f=$('#sfoot');if(f)f.innerHTML=postFoot(p);const t=$('#teach');if(t)t.innerHTML=teachHTML(p);const pv=$('#pprev');if(pv)pv.innerHTML=previewHTML(p);const c=$('#pcount');if(c)c.textContent=p.text.length}
function postEdited(p){if(p.status==='scheduled'||p.status==='approved'){p.rev=p.approvedRev+1;p.status='needs';toast('Edited. Revision '+p.rev+' needs approval again.')}refreshPost(p)}
function vRefresh(){const V=S.V;V.draft=true;const b=$('#vbanner');if(b)b.outerHTML=`<div class="callout w" id="vbanner">${ic('alert')}<div><b>Draft of v${V.rev+1}.</b> AI keeps using v${V.rev} until an admin approves this draft.</div></div>`;const s=$('#vsample');if(s)s.textContent=voiceSample();const a=$$('.sticky-prev section.card')[1];if(a)a.innerHTML=`<div class="row"><div class="grow"><b>Unsaved draft</b><div class="small muted">Admins approve the exact version they read.</div></div><button class="btn" data-act="voice-discard">Discard</button><button class="btn pri" data-act="voice-approve">Approve v${V.rev+1}</button></div>`}
const SNAP=()=>JSON.stringify(S.V);let VSNAP=SNAP();

/* ---------- actions ---------- */
const A={
 noop(){},
 nav(el){go(el.dataset.id)},
 goto(el){const [r,t]=el.dataset.id.split(':');if(t)S.setTab=t;D=null;go(r)},
 toast(el){toast(el.dataset.id)},
 'demo-hide'(){S.demoBar=false;render()},
 tour(){S.sheet={type:'tour'};render()},
 'tour-go'(el){const a=el.dataset.a,i=el.dataset.id;S.sheet=null;if(a==='autodesign')A.autodesign({dataset:{id:i}});else if(a==='goto')A.goto({dataset:{id:i}});else if(a==='open-post')openPost(i);else if(a==='new-schedule')A['new-schedule']();else if(a==='makeposts')A.makeposts({dataset:{id:i}})},
 new(){S.modal={type:'new'};render()},
 'close-modal'(){S.modal=null;render()},
 'close-sheet'(){S.sheet=null;S.sched=null;S.slot=null;S.sch=null;render()},
 svctab(el){S.svcTab=el.dataset.id;render()},
 'open-service'(el){openSvc(el.dataset.id)},
 stab(el){svc(S.sheet.id).tab=el.dataset.id;render()},
 'svc-ch'(el){const [id,c]=el.dataset.id.split(':');const s=svc(id);s.ch=s.ch.includes(c)?s.ch.filter(x=>x!==c):[...s.ch,c];if(!s.ch.length)s.ch=[c];svcEdited(s);render()},
 'fill-desc'(el){const s=svc(el.dataset.id);s.desc=`${s.speaker} opens the message "${s.title}" and shows how to take the next step with confidence. Join Realms of Revelation Ecclesia this Sunday at 10:00 AM ET. ${S.V.signoff}`;s.descOk=false;svcEdited(s);const t=$('#sdesc');if(t)t.value=s.desc;toast('Drafted from the transcript in Brand voice v'+S.V.rev+'. Approve it below.')},
 runchecks(el){const s=svc(el.dataset.id);s.checked=true;render();toast('All 6 checks passed')},
 'approve-thumb'(el){const s=svc(el.dataset.id);s.thumbOk=true;toast('Thumbnail approved');refreshSvc();if($('.hero'))render()},
 'approve-air'(el){const s=svc(el.dataset.id);if(s.approved){s.approved=false;toast('Approval withdrawn')}else{s.approved=true;s.descOk=true;toast('Approved. It will go live by itself on '+s.day)}render()},
 autodesign(el){const s=svc(el.dataset.id);const c=autoCands(s);openDesigner({doc:clone(c[0]),cands:c,name:s.title+': thumbnail',ctx:{type:'service',id:s.id}})},
 'edit-thumb'(el){const s=svc(el.dataset.id);const l=libi(s.thumb);openDesigner({doc:clone(l.doc),name:l.name,ctx:{type:'service',id:s.id},libId:l.id})},
 'pick-lib'(el){S.modal={type:'pick',ctx:el.dataset.id};render()},
 'pick-use'(el){const m=S.modal;S.modal=null;if(m.ctx==='sched'){S.sched.thumbDoc=clone(libi(el.dataset.id).doc);S.sched.candIdx=-1;toast('Using an earlier design. You can edit it.');render()}else{attachThumb(m.ctx,el.dataset.id);toast('Thumbnail attached. Approve it to finish.');render()}},
 /* posts */
 postfilter(el){S.postFilter=el.dataset.id;render()},
 'open-post'(el){openPost(el.dataset.id)},
 compose(){const id='p'+(S.posts.length+10);S.posts.unshift({id,type:'Quote post',text:'',orig:'',ch:['fb','ig'],status:'draft',rev:1,approvedRev:0,from:null,when:'Not scheduled',img:'quote',who:'You',taught:false});S.modal=null;openPost(id)},
 'post-ch'(el){const [id,c]=el.dataset.id.split(':');const p=post(id);p.ch=p.ch.includes(c)?p.ch.filter(x=>x!==c):[...p.ch,c];if(!p.ch.length)p.ch=[c];postEdited(p);render()},
 rewrite(el){const p=post(el.dataset.id);const h=el.dataset.h;p.text=h==='Start over'?TRANSCRIPT_QUOTES[(Math.floor(Math.random()*3))]:REW[h](p.text);if(h==='Start over')p.orig=p.text;postEdited(p);const t=$('#ptext');if(t)t.value=p.text},
 'post-img'(el){const p=post(el.dataset.id);p.img=el.dataset.k;postEdited(p);render()},
 'post-gen'(el){const p=post(el.dataset.id);p.img='ai';toast('Making an AI image in the church style');setTimeout(()=>{postEdited(p);if(S.sheet?.id===p.id)render()},700)},
 'post-ready'(el){const p=post(el.dataset.id);if(!p.text.trim()){toast('Write something first');return}p.status='needs';render();toast('Sent for approval')},
 'post-approve'(el){const p=post(el.dataset.id);p.approvedRev=p.rev;p.status=p.when==='Not scheduled'?'approved':'scheduled';render();toast(`Revision ${p.rev} approved. ${p.when==='Not scheduled'?'Pick a time to schedule it.':'It sends '+p.when}`)},
 'post-pause'(el){const p=post(el.dataset.id);p.status='needs';p.rev=p.approvedRev+1;render();toast('Paused. Approve again to send.')},
 'post-discard'(el){S.posts=S.posts.filter(p=>p.id!==el.dataset.id);S.sheet=null;render();toast('Draft discarded')},
 'teach-yes'(el){const p=post(el.dataset.id);p.taught=true;const shorter=p.text.length<p.orig.length*.8;S.V.learned.push(shorter?'Keep posts to one or two sentences.':'Good example: '+p.text);S.V.draft=true;refreshPost(p);toast('Added to the voice as a draft. An admin approves it in Settings.')},
 'teach-no'(el){const p=post(el.dataset.id);p.taught=true;refreshPost(p)},
 makeposts(el){S.mkposts={sid:el.dataset.id||'s3',types:['quote','clip','reminder'],img:'quote',stage:0};S.sheet={type:'mk'};S.modal=null;render()},
 'mk-toggle'(el){const m=S.mkposts;m.types=m.types.includes(el.dataset.id)?m.types.filter(x=>x!==el.dataset.id):[...m.types,el.dataset.id];render()},
 'mk-img'(el){S.mkposts.img=el.dataset.id;render()},
 'mk-go'(){const m=S.mkposts;const run=()=>{m.stage++;if(S.sheet?.type!=='mk')return;if(m.stage<=3){render();setTimeout(run,750)}else finishMk()};run()},
 /* services wizard */
 'new-schedule'(){S.sched={step:0,rec:null,title:'',desc:'',when:0,ch:['yt','fb'],privacy:'Public',cands:[],candIdx:0,thumbDoc:null,uploading:null};S.sheet={type:'sched'};S.modal=null;render()},
 'schedule-from'(el){A['new-schedule']();S.sched.rec=el.dataset.id;const s=svc(el.dataset.id);S.sched.title=s.title;S.sched.desc=s.desc;S.sched.step=1;render()},
 'sched-rec'(el){const w=S.sched,s=svc(el.dataset.id);w.rec=s.id;w.title=s.title;w.desc=s.desc||`${s.speaker} shares a message from the series ${s.series}. Join Realms of Revelation Ecclesia live. ${S.V.signoff}`;render()},
 'sched-upload'(){const w=S.sched;w.uploading=0;const t=setInterval(()=>{w.uploading=Math.min(100,w.uploading+9);if(S.sheet?.type==='sched')render();if(w.uploading>=100){clearInterval(t);const id='s'+(S.services.length+10);S.services.push({id,title:'Sunday service (new upload)',speaker:'Bishop Curtis',series:'Realms of the Spirit',day:'',time:'',date:'Dec 13',dur:'58:44',status:'draft',ch:['yt','fb'],privacy:'Public',thumb:null,thumbOk:false,descOk:false,approved:false,desc:'',rec:{size:'1.6 GB',codec:'H.264 / AAC'},tab:'details'});w.rec=id;w.title='Sunday service (new upload)';w.desc='';w.uploading=null;if(S.sheet?.type==='sched'){render();toast('Uploaded and checked: H.264 / AAC')}}},180)},
 'sched-when'(el){S.sched.when=+el.dataset.id;render()},
 'sched-ch'(el){const w=S.sched,c=el.dataset.id;w.ch=w.ch.includes(c)?w.ch.filter(x=>x!==c):[...w.ch,c];if(!w.ch.length)w.ch=[c];render()},
 'sched-cand'(el){const w=S.sched;w.candIdx=+el.dataset.id;w.thumbDoc=clone(w.cands[w.candIdx]);render()},
 'sched-skip'(){S.sched.thumbDoc=null;S.sched.step=3;render()},
 'sched-edit'(){const w=S.sched;const d=w.thumbDoc||clone(w.cands[0]);const s=svc(w.rec);openDesigner({doc:d,cands:w.cands,name:w.title+': thumbnail',ctx:{type:'sched'}})},
 'sched-back'(){S.sched.step--;render()},
 'sched-next'(){const w=S.sched;if(w.step===1&&!w.cands.length){const s={...svc(w.rec),title:w.title};w.cands=autoCands(s);w.thumbDoc=clone(w.cands[0]);w.candIdx=0}w.step++;render()},
 'sched-finish'(){const w=S.sched,s=svc(w.rec);Object.assign(s,{title:w.title,desc:w.desc,ch:w.ch,privacy:w.privacy,status:'scheduled',day:WHENS[w.when],time:'10:00 AM ET',date:WHENS[w.when].slice(-5),descOk:false});if(w.thumbDoc){const id=saveDocToLib(w.thumbDoc,w.title+': thumbnail',[s.series,TPL[w.thumbDoc.tpl].name],s.date);attachThumb(s.id,id)}S.sched=null;S.route='services';S.svcTab='upcoming';s.tab='details';S.sheet={type:'service',id:s.id};render();toast('Scheduled. It still needs approval before it can go live.')},
 /* studio */
 studiotab(el){S.studioTab=el.dataset.id;render()},
 libfilter(el){S.libFilter=el.dataset.id;render()},
 'open-thumb'(el){S.sheet={type:'thumb',id:el.dataset.id};render()},
 'thumb-edit'(el){const l=libi(el.dataset.id);openDesigner({doc:clone(l.doc),name:l.name,ctx:{type:'lib'},libId:l.id})},
 'thumb-dup'(el){const l=libi(el.dataset.id);const d=clone(l.doc);d.slots.title='New title here';d.slots.date='Dec 6';d.layers.forEach(x=>{if(x.slot==='title')x.text='New title here';if(x.slot==='meta')x.text=metaOf(d.slots)});openDesigner({doc:d,name:l.name+' (copy)',ctx:{type:'lib'}});toast('Copied. Change the words, the look stays.')},
 'thumb-tpl'(el){toast('Saved as a template. It appears in Studio, Templates.')},
 'thumb-use'(el){attachThumb('s1',el.dataset.id);S.sheet=null;S.route='services';openSvc('s1');toast('Attached to Sunday. Approve it to finish.')},
 'thumb-del'(el){const l=libi(el.dataset.id);if(l.used.length){toast('This one was used on a service, so it stays in the library.');return}S.lib=S.lib.filter(x=>x!==l);S.sheet=null;render();toast('Deleted')},
 'new-from-tpl'(el){const k=el.dataset.id;const sl={title:'Your title here',series:'Realms of the Spirit',speaker:'Bishop Curtis',date:'Dec 6'};const d=k==='blank'?{tpl:'title',ratio:'16:9',bg:{css:BGS[0].css,dark:true,id:'night'},slots:sl,layers:[]}:buildDoc(k,k==='quote'?{title:'Your next step needs a yes.',speaker:'Bishop Curtis'}:sl,'night');S.modal=null;openDesigner({doc:d,name:k==='blank'?'Blank canvas':TPL[k].name+' design',ctx:{type:'new'}})},
 'gen-images'(){const g=$('#aigrid');g.innerHTML=`<div class="row"><span class="spin"></span><span class="small muted">Making 4 options in the church's style</span></div>`;setTimeout(()=>{const gg=$('#aigrid');if(gg)gg.innerHTML=`<div class="imgs">${AIBG.map(b=>`<button><div class="th sq" style="background:${b.css}"><span class="ai">AI image</span></div><span>${b.name}</span></button>`).join('')}</div><div class="small muted" style="margin-top:8px">Pick one and it becomes a background in the designer.</div>`},900)},
 settab(el){S.setTab=el.dataset.id;render()},
 chipdel(el){S.V[el.dataset.key].splice(+el.dataset.i,1);S.V.draft=true;render()},
 'approve-text'(el){const s=svc(el.dataset.id);s.descOk=true;toast('Title and description approved');render()},
 'sim-feed'(el){const s=svc(el.dataset.id);if(S.ingest)return;S.ingest={sid:s.id,sec:0,phase:'live',step:0};render();const up=()=>$$('.ingest').forEach(x=>x.innerHTML=ingestInner());
  const t=setInterval(()=>{const g=S.ingest;if(g.phase==='live'){g.sec+=190;if(g.sec>=3730){g.sec=3730;g.phase='prep'}up()}else{g.step++;if(g.step>=5){clearInterval(t);const s=svc(g.sid);s.waiting=false;const c=autoCands(s);attachThumb(s.id,saveDocToLib(c[0],s.title+': thumbnail',[s.series,'Speaker'],s.date));S.ingest=null;render();toast('Recording attached to '+s.date+'. Text and thumbnail wait for an Admin.')}else up()}},300)},
 faces(){S.noFaces=!S.noFaces;if(S.noFaces)S.posts.forEach(p=>{if(p.img==='frame'&&p.status!=='done'){p.img='quote';if(p.status==='scheduled'||p.status==='approved'){p.rev=p.approvedRev+1;p.status='needs'}}});render();toast(S.noFaces?'Faces blocked in all images':'Faces allowed again')},
 'voice-discard'(){S.V=JSON.parse(VSNAP);render();toast('Draft discarded')},
 'voice-approve'(){const V=S.V;V.rev++;V.draft=false;V.hist.unshift(['v'+V.rev,'Nov 25','Pastor Elaine','Your edits today']);VSNAP=SNAP();render();toast(`Voice v${V.rev} approved. New drafts use it.`)},
 /* designer */
 'd-close'(){if(D.dirty&&!D.confirm){D.confirm=true;render()}else{D=null;render()}},
 'd-keep'(){D.confirm=false;render()},
 'd-discard'(){D=null;render()},
 'd-save-close'(){A['d-save']();D=null;render()},
 'd-save'(){const s=D.ctx.type==='service'?svc(D.ctx.id):null;if(D.libId){const l=libi(D.libId);l.doc=clone(D.doc);l.name=D.name}else{D.libId=saveDocToLib(D.doc,D.name,[D.doc.slots.series||'General',TPL[D.doc.tpl].name])}D.dirty=false;D.confirm=false;toast('Saved to the thumbnail library');if($('.dz'))render()},
 'd-use'(){A['d-save']();const id=D.ctx.id;attachThumb(id,D.libId);D=null;S.route='services';openSvc(id);toast('Attached. Approve the thumbnail to finish.')},
 'd-undo'(){if(D.idx){D.idx--;D.doc=JSON.parse(D.hist[D.idx]);D.sel=null;render()}},
 'd-redo'(){if(D.idx<D.hist.length-1){D.idx++;D.doc=JSON.parse(D.hist[D.idx]);D.sel=null;render()}},
 'd-cand'(el){D.candIdx=+el.dataset.id;D.doc=clone(D.cands[D.candIdx]);D.sel=null;dCommit();render()},
 'd-tpl'(el){relayout(D.doc,el.dataset.id);D.cands&&(D.candIdx=-1);D.sel=null;dCommit();render()},
 'd-sel'(el){D.sel=el.dataset.id;D.tab=D.tab==='layers'?'layers':'edit';render()},
 'd-tab'(el){D.tab=el.dataset.id;render()},
 'd-bg'(el){const b=bgById(el.dataset.id);D.doc.bg={css:b.css,dark:b.dark,id:b.id};const ink=tint(b.dark);D.doc.layers.forEach(l=>{if(l.kind==='text'&&['#ffffff','#1b1f3a'].includes(l.color.toLowerCase()))l.color=ink});dCommit();render()},
 'd-ai'(){D.aiBusy=true;D.ai=null;render();setTimeout(()=>{if(!D)return;D.aiBusy=false;D.ai=true;D.doc.ai=false;render()},900)},
 'd-frame'(el){const l=dLayer();l.label='Frame '+el.dataset.id;dCommit();render()},
 'd-align'(el){dLayer().align=el.dataset.id;dCommit();render()},
 'd-color'(el){dLayer().color=el.dataset.id;dCommit();render()},
 'd-toggle'(el){const l=dLayer();l[el.dataset.id]=l[el.dataset.id]?0:1;dCommit();render()},
 'd-del'(){D.doc.layers=D.doc.layers.filter(l=>l.id!==D.sel);D.sel=null;dCommit();render()},
 'd-up'(el){const a=D.doc.layers,i=a.findIndex(l=>l.id===el.dataset.id);if(i<a.length-1){[a[i],a[i+1]]=[a[i+1],a[i]];dCommit();render()}},
 'd-down'(el){const a=D.doc.layers,i=a.findIndex(l=>l.id===el.dataset.id);if(i>0){[a[i],a[i-1]]=[a[i-1],a[i]];dCommit();render()}},
 'd-savetpl'(){toast('Saved as a template with named slots')},
 'd-add'(el){const k=el.dataset.id;const l=k==='text'?tx('free','New text',10,40,60,6,{color:tint(D.doc.bg.dark),name:'Text'}):k==='shape'?shp(10,70,20,3,'#f0b445',{name:'Shape'}):k==='photo'?pho(58,0,42,100):lgo(90,6,6,'#f0b445');D.doc.layers.push(l);D.sel=l.id;D.tab='edit';dCommit();render()}
};
function openPost(id){S.sheet={type:'post',id};S.modal=null;render()}
function finishMk(){
 const m=S.mkposts;const s=svc(m.sid);const mk=(type,text,extra={})=>({id:'p'+Math.random().toString(36).slice(2,7),type,text,orig:text,ch:['fb','ig'],status:'needs',rev:1,approvedRev:0,from:s.id,when:POSTWHEN[Math.floor(Math.random()*3)],img:m.img,who:'Drafted by urPost',taught:false,...extra});
 const out=[];
 if(m.types.includes('quote'))out.push(mk('Quote post',TRANSCRIPT_QUOTES[1]),mk('Quote post',TRANSCRIPT_QUOTES[2]));
 if(m.types.includes('clip'))out.push(mk('Clip caption','Three minutes on staying yielded when the week gets loud. Watch, then pick one step to take today.',{clip:'08:12 to 08:58',img:m.img==='quote'?'frame':m.img}),mk('Clip caption','A short word on why small yeses matter more than big plans.',{clip:'27:30 to 28:14',img:m.img==='quote'?'frame':m.img}),mk('Clip caption','What to do when you do not feel led. Hint: start moving.',{clip:'41:05 to 41:52',img:m.img==='quote'?'frame':m.img}));
 if(m.types.includes('reminder'))out.push(mk('Midweek reminder','Midweek service tonight at 7:00 PM. Come as you are. All are welcome.',{ch:['fb'],img:'quote'}));
 if(m.types.includes('blog'))out.push(mk('Blog recap','Big idea: the Spirit leads on purpose. Three things to carry into your week, and one question for your small group.',{status:'draft',ch:['fb'],when:'Not scheduled'}));
 S.posts.unshift(...out);S.sheet=null;S.mkposts=null;S.route='posts';S.postFilter='all';render();toast(`${out.length} drafts ready. Review and approve each one.`);
}

/* ---------- events ---------- */
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-act]');if(!el||el.disabled)return;
 const a=el.dataset.act;
 if(a==='close-modal'&&e.target.closest('[data-stop]')&&!e.target.closest('button[data-act="close-modal"]'))return;
 if(A[a]){e.preventDefault();A[a](el,e)}
});
document.addEventListener('input',e=>{
 const t=e.target;
 if(t.dataset.slider){S.V.sliders[t.dataset.slider]=+t.value;vRefresh();return}
 const k=t.dataset.in;if(!k)return;
 const v=t.value;
 if(k==='svc.title'||k==='svc.desc'||k==='svc.series'||k==='svc.privacy'){const s=svc(S.sheet.id);const f=k.slice(4);s[f]=v;if(f==='desc'||f==='title')s.descOk=false;svcEdited(s)}
 else if(k==='post.text'){const p=post(S.sheet.id);p.text=v;postEdited(p)}
 else if(k==='post.when'){const p=post(S.sheet.id);p.when=v;postEdited(p)}
 else if(k.startsWith('slot.'))S.slot[k.slice(5)]=v;
 else if(k.startsWith('sch.'))S.sch[k.slice(4)]=v;
 else if(k==='sched.title')S.sched.title=v;
 else if(k==='sched.desc')S.sched.desc=v;
 else if(k==='sched.privacy')S.sched.privacy=v;
 else if(k.startsWith('v.')){const p=k.split('.');if(p.length===2)S.V[p[1]]=v;else S.V[p[1]][p[2]]=v;vRefresh()}
 else if(k==='d.name'){D.name=v;D.dirty=true}
 else if(k.startsWith('l.')){const l=dLayer();const f=k.slice(2);l[f]=(f==='size'||f==='weight')?+v:v;if(f==='text'&&l.slot&&['title','series','speaker','date','meta'].includes(l.slot))D.doc.slots[l.slot]=v;refreshCanvas()}
});
document.addEventListener('change',e=>{const k=e.target.dataset.in;if(!k)return;if(k.startsWith('l.')){dCommit();render()}else if(k==='d.name'){}else if(k==='post.when'||k==='svc.series'||k==='svc.privacy'||k==='v.emoji'){if(k.startsWith('v.'))return;render()}});
document.addEventListener('keydown',e=>{
 const k=e.target.dataset?.chipadd;
 if(k&&e.key==='Enter'&&e.target.value.trim()){S.V[k].push(e.target.value.trim());S.V.draft=true;render();$(`[data-chipadd="${k}"]`)?.focus()}
 if(e.key==='Escape'){if(S.modal){S.modal=null;render()}else if(S.sheet){S.sheet=null;S.sched=null;render()}}
});
/* drag on canvas */
let drag=null;
document.addEventListener('pointerdown',e=>{
 const ly=e.target.closest('#canvas .ly');if(!ly||!D)return;
 const l=D.doc.layers.find(x=>x.id===ly.dataset.layer);const c=$('#canvas').getBoundingClientRect();
 const changed=D.sel!==l.id;D.sel=l.id;
 drag={l,sx:e.clientX,sy:e.clientY,ox:l.x,oy:l.y,w:c.width,h:c.height,moved:false,changed};
 if(changed){refreshCanvas();$('#dpanel').innerHTML=dPanel()}
 e.preventDefault();
});
window.addEventListener('pointermove',e=>{
 if(!drag)return;const dx=(e.clientX-drag.sx)/drag.w*100,dy=(e.clientY-drag.sy)/drag.h*100;
 if(Math.abs(dx)+Math.abs(dy)<.6&&!drag.moved)return;drag.moved=true;
 let x=drag.ox+dx,y=drag.oy+dy;const l=drag.l;
 const cx=x+l.w/2;if(Math.abs(cx-50)<1.4)x=50-l.w/2;
 l.x=Math.round(x*10)/10;l.y=Math.round(y*10)/10;refreshCanvas();
});
window.addEventListener('pointerup',()=>{if(!drag)return;const m=drag.moved;drag=null;if(m){dCommit();render()}});
window.addEventListener('hashchange',()=>{const r=location.hash.slice(1);if(NAV.some(n=>n[0]===r)&&r!==S.route){S.route=r;S.sheet=null;render()}});
{const r=location.hash.slice(1);if(NAV.some(n=>n[0]===r))S.route=r}
