/* ---------- helpers ---------- */
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const IC={
 home:'M3 11l9-8 9 8M5 10v10h14V10',tv:'M3 6h18v12H3zM8 21h8M12 18v3',chat:'M4 5h16v11H9l-5 4z',brush:'M14 4l6 6-9 9H5v-6zM5 19l-2 2',gear:'M12 8a4 4 0 100 8 4 4 0 000-8zM4 12h2M18 12h2M12 4v2M12 18v2M6.3 6.3l1.4 1.4M16.3 16.3l1.4 1.4M17.7 6.3l-1.4 1.4M7.7 16.3l-1.4 1.4',
 plus:'M12 5v14M5 12h14',check:'M5 12l5 5 9-10',x:'M6 6l12 12M18 6L6 18',chev:'M9 6l6 6-6 6',bell:'M6 17V11a6 6 0 1112 0v6l2 2H4zM10 21h4',
 play:'M7 5l12 7-12 7z',image:'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4',spark:'M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z',copy:'M9 9h11v11H9zM5 15V5h10',
 undo:'M9 14L4 9l5-5M4 9h10a6 6 0 010 12h-3',redo:'M15 14l5-5-5-5M20 9H10a6 6 0 000 12h3',up:'M12 19V5M6 11l6-6 6 6',clock:'M12 7v5l3 2M12 3a9 9 0 100 18 9 9 0 000-18z',
 alert:'M12 4l10 17H2zM12 10v5M12 18v.5',cloud:'M7 18a4 4 0 010-8 5 5 0 019.6-1A4.5 4.5 0 0117 18z',trash:'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13',info:'M12 3a9 9 0 100 18 9 9 0 000-18zM12 11v5M12 8v.5',
 down:'M12 5v14M6 13l6 6 6-6',lib:'M4 4h4v16H4zM10 4h4v16h-4zM16 6l4-1 3 15-4 1z',type:'M5 6V4h14v2M12 4v16M9 20h6',shape:'M4 4h10v10H4zM12 10h8v10h-8z',user:'M12 12a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0',link:'M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1'
};
const ic=(n,c='')=>`<svg class="i ${c}" viewBox="0 0 24 24" aria-hidden="true"><path d="${IC[n]||''}"/></svg>`;
const FONTS={disp:"'Bricolage Grotesque','Segoe UI',sans-serif",serif:"'Fraunces',Georgia,serif",body:"'Instrument Sans','Segoe UI',sans-serif"};
const CH={yt:{n:'YouTube',sub:'Church channel',warn:''},fb:{n:'Facebook',sub:'RORE Page',warn:'Login expires in 5 days'},ig:{n:'Instagram',sub:'@rorecclesia',warn:''}};

/* ---------- thumbnail engine ---------- */
let _id=1; const nid=()=>'L'+(_id++);
const tx=(slot,text,x,y,w,size,o={})=>({id:nid(),kind:'text',slot,text,x,y,w,size,color:o.color||'#ffffff',font:o.font||'disp',weight:o.weight||800,align:o.align||'left',upper:!!o.upper,shadow:o.shadow!==false,lh:o.lh||1.02,ls:o.ls||0,name:o.name||slot});
const shp=(x,y,w,h,color,o={})=>({id:nid(),kind:'shape',x,y,w,h,color,r:o.r||0,name:o.name||'Shape'});
const pho=(x,y,w,h,label)=>({id:nid(),kind:'photo',x,y,w,h,label:label||'Frame 41:12',name:'Speaker frame'});
const lgo=(x,y,w,color)=>({id:nid(),kind:'logo',x,y,w,color,name:'Logo'});
const BGS=[
 {id:'night',name:'Indigo night',css:'linear-gradient(135deg,#171c47,#4a2f8f)',dark:true},
 {id:'ember',name:'Ember',css:'linear-gradient(135deg,#2b0f1c,#c2410c)',dark:true},
 {id:'dawn',name:'Dawn',css:'linear-gradient(135deg,#fbefd5,#eeb273)',dark:false},
 {id:'forest',name:'Forest',css:'linear-gradient(135deg,#0c2420,#1f7a5f)',dark:true},
 {id:'stone',name:'Stone',css:'linear-gradient(135deg,#e6e8f0,#b9bfd6)',dark:false},
 {id:'gold',name:'Gold leaf',css:'linear-gradient(135deg,#2a2208,#d99a1e)',dark:true}];
const AIBG=[
 {id:'ai1',name:'Light through glass',css:'radial-gradient(circle at 72% 28%,rgba(255,220,150,.95),transparent 42%),radial-gradient(circle at 20% 80%,rgba(120,90,255,.5),transparent 50%),linear-gradient(160deg,#1a1f4d,#0b0d24)',dark:true},
 {id:'ai2',name:'Sunrise over hills',css:'radial-gradient(ellipse at 50% 100%,#ffd9a0,transparent 60%),linear-gradient(180deg,#2c3a7a,#e8a56b)',dark:true},
 {id:'ai3',name:'Soft dove grey',css:'radial-gradient(circle at 30% 20%,#ffffff,transparent 55%),linear-gradient(160deg,#dfe3f2,#aab2d4)',dark:false},
 {id:'ai4',name:'Flame and dusk',css:'radial-gradient(circle at 60% 70%,rgba(255,130,40,.85),transparent 45%),linear-gradient(160deg,#2a1033,#0e0a1f)',dark:true}];
const SWATCH=['#ffffff','#f0b445','#14183a','#ff8a5c','#8fb6ff','#7ee0b0'];
const bgById=id=>[...BGS,...AIBG].find(b=>b.id===id)||BGS[0];
const tint=d=>d?'#ffffff':'#1b1f3a';
const metaOf=s=>s.meta!=null?s.meta:[s.speaker,s.date].filter(Boolean).join('  ·  ');
const TPL={
 speaker:{name:'Speaker',fn:(s,dark)=>[lgo(4,6,6,'#f0b445'),tx('series',s.series,4,22,48,2.9,{upper:1,ls:.14,color:'#f0b445',weight:700}),tx('title',s.title,4,32,50,6.4,{color:tint(dark)}),shp(4,80,9,1.4,'#f0b445',{name:'Accent bar'}),tx('meta',metaOf(s),4,85,50,2.8,{weight:600,color:tint(dark),shadow:0}),pho(58,0,42,100)]},
 title:{name:'Title card',fn:(s,dark)=>[lgo(90,6,6,'#f0b445'),tx('series',s.series,5,10,60,3.2,{upper:1,ls:.16,color:'#f0b445',weight:700}),tx('title',s.title,5,34,76,7.4,{color:tint(dark)}),shp(5,86,9,1.4,'#f0b445',{name:'Accent bar'}),tx('meta',metaOf(s),17,84.4,70,3,{weight:600,color:tint(dark),shadow:0})]},
 bold:{name:'Bold',fn:(s,dark)=>[tx('series',s.series,4,9,92,3,{upper:1,ls:.2,color:'#f0b445',weight:700,align:'center'}),tx('title',s.title,4,26,92,10.5,{upper:1,align:'center',color:tint(dark),lh:.98}),shp(42,80,16,1.5,'#f0b445',{name:'Accent bar'}),tx('meta',metaOf(s),4,85,92,3,{weight:600,align:'center',color:tint(dark),shadow:0})]},
 series:{name:'Series banner',fn:(s,dark)=>[lgo(4,6,6,'#f0b445'),tx('series',s.series,4,24,92,11,{color:tint(dark),lh:.95}),shp(4,64,24,7,'#f0b445',{r:1.5,name:'Week chip'}),tx('week','WEEK 3',5.2,65.4,22,3.6,{color:'#1a1405',weight:800,align:'center',shadow:0,ls:.08,name:'Week label'}),tx('title',s.title,4,76,70,3.6,{weight:600,color:tint(dark),shadow:0})]},
 quote:{name:'Quote',fn:(s,dark)=>[tx('qm','“',6,6,12,16,{font:'serif',color:'#f0b445',weight:600,shadow:0,name:'Quote mark'}),tx('title',s.title,9,26,82,6,{font:'serif',weight:600,color:tint(dark),lh:1.18,align:'center',shadow:0}),tx('meta',s.speaker||'',9,82,82,2.9,{upper:1,ls:.14,weight:700,color:'#f0b445',align:'center',shadow:0})]}
};
function buildDoc(tpl,slots,bgId,ratio='16:9',bgObj){
 const bg=bgObj||bgById(bgId||'night');
 const s={title:'',series:'',speaker:'',date:'',...slots};
 return {tpl,ratio,bg:{css:bg.css,dark:bg.dark,id:bg.id},slots:s,layers:TPL[tpl].fn(s,bg.dark)};
}
function relayout(doc,tpl){ // swap template, keep text
 const n=buildDoc(tpl,doc.slots,null,doc.ratio,doc.bg); doc.tpl=tpl; doc.layers=n.layers; return doc;
}
function layerHTML(l,sel){
 const c=sel===l.id?' sel':'';
 if(l.kind==='text')return `<div class="ly t${c}" data-layer="${l.id}" style="left:${l.x}%;top:${l.y}%;width:${l.w}%;font-size:${l.size}cqw;color:${l.color};font-family:${FONTS[l.font]};font-weight:${l.weight};text-align:${l.align};line-height:${l.lh};letter-spacing:${l.ls}em;${l.upper?'text-transform:uppercase;':''}${l.shadow?'text-shadow:0 .3cqw 1.2cqw rgba(0,0,0,.4);':''}">${esc(l.text)}</div>`;
 if(l.kind==='shape')return `<div class="ly${c}" data-layer="${l.id}" style="left:${l.x}%;top:${l.y}%;width:${l.w}%;height:${l.h}%;background:${l.color};border-radius:${l.r}cqw"></div>`;
 if(l.kind==='photo')return `<div class="ly phx${c}" data-layer="${l.id}" style="left:${l.x}%;top:${l.y}%;width:${l.w}%;height:${l.h}%"><i class="hd"></i><i class="bd"></i><i class="tg">${esc(l.label)}</i></div>`;
 return `<div class="ly lg${c}" data-layer="${l.id}" style="left:${l.x}%;top:${l.y}%;width:${l.w}%;color:${l.color}">R</div>`;
}
function thumb(doc,o={}){
 if(!doc)return `<div class="th" style="background:var(--surface2);display:grid;place-items:center;color:var(--muted)">${ic('image')}</div>`;
 return `<div class="th${doc.ratio==='1:1'?' sq':''}" ${o.id?`id="${o.id}"`:''} style="background:${doc.bg.css}">${doc.layers.map(l=>layerHTML(l,o.sel)).join('')}${doc.ai?'<span class="ai">AI image</span>':''}</div>`;
}

/* ---------- data ---------- */
const NOW='Wed, Nov 25';
const SERIES={'Realms of the Spirit':'night','Tribe of Fire':'ember','Advent':'gold','Bible Study':'forest'};
const mk=(tpl,slots,bg,ratio)=>buildDoc(tpl,slots,bg,ratio);
const LIB=[
 {id:'t1',name:'Tribe of Fire: Nov 22 (speaker)',doc:mk('speaker',{title:'Tribe of Fire',series:'Tribe of Fire',speaker:'Bishop Curtis',date:'Nov 22'},'ember'),tags:['Tribe of Fire','Speaker'],used:['Nov 22'],by:'Dana'},
 {id:'t2',name:'Realms of the Spirit: Nov 15',doc:mk('title',{title:'Led by the Spirit',series:'Realms of the Spirit',speaker:'Bishop Curtis',date:'Nov 15'},'night'),tags:['Realms of the Spirit','Title card'],used:['Nov 15'],by:'Dana'},
 {id:'t3',name:'Realms of the Spirit: Nov 8',doc:mk('bold',{title:'Prayer That Moves Heaven',series:'Realms of the Spirit',speaker:'Pastor Elaine',date:'Nov 8'},'night'),tags:['Realms of the Spirit','Bold'],used:['Nov 8'],by:'Marcus'},
 {id:'t4',name:'Series banner: Realms of the Spirit',doc:mk('series',{title:'A six-week journey',series:'Realms of the Spirit',speaker:'',date:''},'night'),tags:['Realms of the Spirit','Series'],used:['Oct 25'],by:'Dana'},
 {id:'t5',name:'Advent: Gold leaf',doc:mk('bold',{title:'Come, Emmanuel',series:'Advent',speaker:'Bishop Curtis',date:'Dec 6'},'gold'),tags:['Advent','Bold'],used:[],by:'Dana'},
 {id:'t6',name:'Dawn prayer morning',doc:mk('title',{title:'Morning Prayer',series:'Prayer',speaker:'Pastor Elaine',date:'Oct 3'},'dawn'),tags:['Prayer','Title card'],used:['Oct 3'],by:'Marcus'}
];
const TRANSCRIPT_QUOTES=['You don’t walk into the Spirit by accident. You walk in on purpose, one yielded step at a time.','Agreement is not weakness. It is where heaven finds a door.','Your next step does not need a whole map. It needs a yes.'];
const S={
 route:'home',sheet:null,designer:null,modal:null,toast:'',tour:false,demoBar:true,postFilter:'all',svcView:'list',noFaces:false,ingest:null,slot:null,sch:null,schedules:[
  {id:'r1',type:'Service',name:'Sunday Service',rule:'weekly',dow:0,date:'',time:'10:00 AM',ch:['yt','fb'],privacy:'Public',series:'Realms of the Spirit',speaker:'Bishop Curtis',title:'Sunday Service',desc:'Join Realms of Revelation Ecclesia live for Sunday Service on {date}. All are welcome.',look:'speaker',active:true},
  {id:'r2',type:'Study',name:'Wednesday Bible Study',rule:'weekly',dow:3,date:'',time:'7:00 PM',ch:['yt'],privacy:'Unlisted',series:'Bible Study',speaker:'Pastor Elaine',title:'Midweek Bible Study',desc:'Midweek Bible study on {date}. Bring your Bible and a question.',look:'title',active:true},
  {id:'r3',type:'Special',name:'Christmas Eve Candlelight',rule:'date',dow:4,date:'Dec 24',time:'7:00 PM',ch:['yt','fb'],privacy:'Public',series:'Advent',speaker:'Bishop Curtis',title:'Christmas Eve Candlelight Service',desc:'A candlelight service for Christmas Eve, {date}. Invite someone.',look:'bold',active:true}],svcTab:'upcoming',setTab:'brand',studioTab:'library',libFilter:'All',
 services:[
  {id:'s1',title:'Walking in the Realities of the Spirit',speaker:'Bishop Curtis',series:'Realms of the Spirit',day:'Sun, Nov 29',time:'10:00 AM ET',date:'Nov 29',dur:'51:38',status:'scheduled',ch:['yt','fb'],privacy:'Public',thumb:null,thumbOk:false,descOk:true,approved:false,desc:'Bishop Curtis opens Romans 8 and shows how the Spirit leads us step by step. Join Realms of Revelation Ecclesia live. All are welcome.',rec:{size:'1.4 GB',codec:'H.264 / AAC'},tab:'details'},
  {id:'s2',title:'The Power of Agreement',speaker:'Pastor Elaine',series:'Realms of the Spirit',day:'Sun, Dec 6',time:'10:00 AM ET',date:'Dec 6',dur:'62:10',status:'scheduled',waiting:true,ch:['yt','fb'],privacy:'Public',thumb:null,thumbOk:false,descOk:false,approved:false,desc:'Pastor Elaine on why agreement opens doors in prayer. Join Realms of Revelation Ecclesia live. All are welcome.',rec:{size:'1.7 GB',codec:'H.264 / AAC'},tab:'details'},
  {id:'s3',title:'Tribe of Fire',speaker:'Bishop Curtis',series:'Tribe of Fire',day:'Sun, Nov 22',time:'10:00 AM ET',date:'Nov 22',dur:'54:02',status:'done',ch:['yt','fb'],privacy:'Public',thumb:'t1',thumbOk:true,descOk:true,approved:true,desc:'A word on carrying fire without burning out.',rec:{size:'1.5 GB',codec:'H.264 / AAC'},tab:'receipt',
   receipt:{start:'10:00:02 AM',result:'Ended',drops:0,off:'0 s',dest:[['YouTube','Live 9 s after start','0 drops','Closed'],['Facebook','Live 14 s after start','0 drops','Closed']]}},
  {id:'s4',title:'Led by the Spirit',speaker:'Bishop Curtis',series:'Realms of the Spirit',day:'Sun, Nov 15',time:'10:00 AM ET',date:'Nov 15',dur:'49:20',status:'done',ch:['yt','fb'],privacy:'Public',thumb:'t2',thumbOk:true,descOk:true,approved:true,desc:'',rec:{size:'1.3 GB',codec:'H.264 / AAC'},tab:'receipt',
   receipt:{start:'10:00:01 AM',result:'Ended with a short drop',drops:2,off:'42 s',note:'Facebook reset the connection twice. urPost reconnected each time and rejoined at the service clock. Viewers lost 42 seconds.',dest:[['YouTube','Live 8 s after start','0 drops','Closed'],['Facebook','Live 12 s after start','2 drops, 42 s off air','Closed']]}},
  {id:'s5',title:'Prayer That Moves Heaven',speaker:'Pastor Elaine',series:'Realms of the Spirit',day:'Sun, Nov 8',time:'10:00 AM ET',date:'Nov 8',dur:'47:55',status:'done',ch:['yt','fb'],privacy:'Public',thumb:'t3',thumbOk:true,descOk:true,approved:true,desc:'',rec:{size:'1.2 GB',codec:'H.264 / AAC'},tab:'receipt',
   receipt:{start:'10:00:03 AM',result:'Ended',drops:0,off:'0 s',dest:[['YouTube','Live 10 s after start','0 drops','Closed'],['Facebook','Live 13 s after start','0 drops','Closed']]}}
 ],
 posts:[
  {id:'p1',type:'Quote post',text:TRANSCRIPT_QUOTES[0],orig:TRANSCRIPT_QUOTES[0],ch:['fb','ig'],status:'needs',rev:1,approvedRev:0,from:'s3',when:'Thu, Nov 26 · 12:00 PM',img:'quote',who:'Drafted by urPost',taught:false},
  {id:'p2',type:'Clip caption',text:'Four minutes on why agreement opens doors. Watch the clip, then tell us where you need a yes this week.',orig:'Four minutes on why agreement opens doors. Watch the clip, then tell us where you need a yes this week.',ch:['fb','ig'],status:'needs',rev:1,approvedRev:0,from:'s3',when:'Fri, Nov 27 · 6:00 PM',img:'frame',who:'Drafted by urPost',clip:'12:40 to 13:22',taught:false},
  {id:'p3',type:'Midweek reminder',text:'Midweek service tonight at 7:00 PM. Bring a friend. All are welcome.',orig:'Midweek service tonight at 7:00 PM. Bring a friend. All are welcome.',ch:['fb'],status:'scheduled',rev:1,approvedRev:1,from:null,when:'Wed, Nov 25 · 5:00 PM',img:'quote',who:'Written by Dana',taught:false},
  {id:'p4',type:'Blog recap',text:'Big idea: the Spirit leads on purpose. Three things to carry into your week, with one question for your small group.',orig:'Big idea: the Spirit leads on purpose. Three things to carry into your week, with one question for your small group.',ch:['fb'],status:'draft',rev:1,approvedRev:0,from:'s3',when:'Not scheduled',img:'frame',who:'Drafted by urPost',taught:false},
  {id:'p5',type:'Quote post',text:'Your next step does not need a whole map. It needs a yes.',orig:'Your next step does not need a whole map. It needs a yes.',ch:['fb','ig'],status:'done',rev:1,approvedRev:1,from:'s4',when:'Sent Nov 18 · 12:00 PM',img:'quote',who:'Drafted by urPost',taught:false}
 ],
 V:{rev:4,draft:false,names:['Realms of Revelation Ecclesia','RORE','Bishop Curtis','Pastor Elaine'],fixes:[['Trabaphire','Tribe of Fire'],['Trobify','Tribe of Fire']],avoid:['bless up','guys','epic'],
  scripture:'Cite book, chapter and verse (NKJV). Never paraphrase a verse as if it were a quote.',sliders:{formal:35,detail:30,energy:55},
  dos:['Speak to you and we','Invite, never pressure','Name one next step'],donts:['Mention giving in posts','Use slang or memes','Use more than two emoji'],
  signoff:'See you Sunday. All are welcome.',emoji:'Sparingly',hashtags:['#RORE','#RealmsOfRevelation'],
  ch:{fb:'Warm, full sentences. Link to the live page.',ig:'Short. Quote first, then one line of context.',yt:'Title under 70 characters. First line says who and what.'},
  good:['Your next step does not need a whole map. It needs a yes. See you Sunday.'],bad:['Epic service this Sunday, guys!!'],learned:[],
  hist:[['v4','Nov 12','Pastor Elaine','Shorter posts, added Midweek note'],['v3','Oct 30','Pastor Elaine','Added misheard names'],['v2','Oct 12','Dana','Scripture rule'],['v1','Oct 2','Dana','First version']]},
 lib:LIB,
 sched:null,mkposts:null
};
const svc=id=>S.services.find(s=>s.id===id);
const post=id=>S.posts.find(p=>p.id===id);
const libi=id=>S.lib.find(l=>l.id===id);
const STATUS={draft:'Draft',needs:'Needs approval',approved:'Approved',scheduled:'Scheduled',live:'Live',done:'Done',person:'Needs a person'};
const pill=s=>`<span class="pill s-${s}">${STATUS[s]}</span>`;
function readiness(s){
 const th=s.thumb?(s.thumbOk?'ok':'review'):'missing';
 const fb=s.ch.includes('fb')&&CH.fb.warn;
 return [
  s.waiting?{k:'rec',ok:0,label:s.src==='up'?'Recording not added yet':'Waiting for the streambox',detail:'The feed is recorded and attached here by itself. No upload needed.',act:'sim'}:{k:'rec',ok:1,label:'Recording checked',detail:`${s.rec.codec} · ${s.dur} · ${s.rec.size} in storage`},
  {k:'text',ok:s.descOk?1:0,label:'Title and description approved',detail:s.descOk?'Approved by Pastor Elaine':s.desc?'Written. An Admin approves the exact words':'Add a description, then approve it',act:s.descOk?'':(s.desc?'approve-text':'tab-details')},
  {k:'thumb',ok:th==='ok'?1:0,w:th==='review',label:th==='ok'?'Thumbnail approved':th==='review'?'Thumbnail waiting for approval':'Thumbnail needed',detail:th==='missing'?'Auto-design one in a few seconds, or pick one used before':th==='review'?'Look it over, then approve':'',act:th==='missing'?'auto':th==='review'?'approve-thumb':''},
  {k:'ch',ok:1,w:!!fb,label:'Channels signed in',detail:s.ch.map(c=>CH[c].n).join(' and ')+(fb?`. Facebook: ${CH.fb.warn.toLowerCase()}`:' are ready'),act:fb?'go-settings':''},
  {k:'appr',ok:s.approved?1:0,label:'Approved to air',detail:s.approved?'Approved. Goes live by itself at '+s.time:'Final sign-off. Approval is tied to this exact title, description and thumbnail',act:''}
 ];
}
const readyCount=s=>readiness(s).filter(r=>r.ok).length;
