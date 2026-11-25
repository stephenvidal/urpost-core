/* ---------- everything a person makes can be removed (with Undo and a 30-day bin) ---------- */
S.bin=[];
S.team=[{id:'u1',name:'Stephen',role:'Admin',you:true},{id:'u2',name:'Pastor Elaine',role:'Admin'},{id:'u3',name:'Dana',role:'Designer'},{id:'u4',name:'Marcus',role:'Producer'},{id:'u5',name:'Priya',role:'Writer'}];
S.alertDest=[{id:'a1',icon:'chat',name:'Telegram: Media team'},{id:'a2',icon:'bell',name:'Email: media@rore.example'}];
S.schedules.forEach(r=>{r.skips=r.skips||[]});
const chOn=c=>!CH[c].removed;
const rmBtn=(kind,id,label='Remove',cls='btn sm ghost danger')=>`<button class="${cls}" data-act="rm" data-kind="${kind}" data-id="${esc(id)}" aria-label="${label==='icon'?'Remove':esc(label)}">${ic('trash','s')}${label==='icon'?'':label}</button>`;
const spliceOut=(arr,item)=>{const i=arr.indexOf(item);arr.splice(i,1);return ()=>arr.splice(Math.min(i,arr.length),0,item)};
const RM={
 service:{info(id){const s=svc(id);const up=S.posts.filter(p=>p.from===id).length;return {label:s.title,t:`Remove ${s.title}?`,d:s.status==='done'?'It leaves the lists and calendar. Its receipt and recording go to Recently removed.':`It leaves the calendar and the ${s.day||'open'} slot opens again. urPost takes down the YouTube and Facebook events it made for it.`+(up?` ${up} post${up>1?'s':''} made from it stay.`:'')}},
  run(id){const s=svc(id);if(s.status==='live')return 'It is on air. Stop it first.';if(S.ingest&&S.ingest.sid===id)return 'It is recording from the streambox right now. Wait for the feed to end.';return spliceOut(S.services,s)}},
 post:{info(id){const p=post(id);return {label:p.type+': '+p.text.slice(0,40),t:'Remove this post?',d:p.status==='done'?'It stays on Facebook and Instagram. This removes urPost’s copy only.':p.status==='scheduled'?'It will not be sent.':'The draft is removed.'}},
  run(id){return spliceOut(S.posts,post(id))}},
 lib:{info(id){const l=libi(id);const on=S.services.filter(s=>s.thumb===id&&s.status!=='done');return {label:l.name,t:`Remove ${l.name}?`,d:on.length?`It is attached to ${on.map(s=>s.title).join(', ')}, which will need another thumbnail before it can air. Past receipts keep its name.`:'Past receipts keep its name.'}},
  run(id){const l=libi(id);const on=S.services.filter(s=>s.thumb===id&&s.status!=='done');on.forEach(s=>{s.thumb=null;s.thumbOk=false;s.approved=false});const back=spliceOut(S.lib,l);return ()=>{back();on.forEach(s=>{s.thumb=id})}}},
 sched:{info(id){const r=S.schedules.find(x=>x.id===id);return {label:r.name,t:`Remove ${r.name}?`,d:'Its open slots leave the calendar. Slots you already filled in stay as services.'}},
  run(id){return spliceOut(S.schedules,S.schedules.find(x=>x.id===id))}},
 skip:{info(id){const [rid,key]=id.split('|');const r=S.schedules.find(x=>x.id===rid);return {label:`${r.name} on ${key}`,t:`Skip ${key}?`,d:`The ${r.name} slot for ${key} leaves the calendar. The schedule carries on the other weeks.`}},
  run(id){const [rid,key]=id.split('|');const r=S.schedules.find(x=>x.id===rid);r.skips.push(key);return ()=>{r.skips=r.skips.filter(k=>k!==key)}}},
 team:{info(id){const u=S.team.find(x=>x.id===id);return {label:u.name,t:`Remove ${u.name}?`,d:'They are signed out and can no longer open urPost. What they made stays.'}},
  run(id){const u=S.team.find(x=>x.id===id);if(u.you)return 'You can’t remove yourself. Ask another Admin.';if(u.role==='Admin'&&S.team.filter(x=>x.role==='Admin').length<2)return 'Keep at least one Admin, so someone can approve.';return spliceOut(S.team,u)}},
 channel:{info(id){const c=CH[id];const n=S.services.filter(s=>s.status!=='done'&&s.ch.includes(id)).length+S.posts.filter(p=>p.status!=='done'&&p.ch.includes(id)).length;return {label:c.n,t:`Remove ${c.n}?`,d:`urPost signs out of it and stops sending.${n?` It comes off ${n} upcoming service${n>1?'s':''} and post${n>1?'s':''}.`:''} Receipts keep its name.`}},
  run(id){const items=[...S.services,...S.posts,...S.schedules].filter(x=>x.status!=='done'&&x.ch.includes(id));items.forEach(x=>{x.ch=x.ch.filter(c=>c!==id)});CH[id].removed=true;return ()=>{CH[id].removed=false;items.forEach(x=>{if(!x.ch.includes(id))x.ch.push(id)})}}},
 alert:{info(id){const a=S.alertDest.find(x=>x.id===id);return {label:a.name,t:`Remove ${a.name}?`,d:'Alerts stop going there. The other destinations keep working.'}},
  run(id){return spliceOut(S.alertDest,S.alertDest.find(x=>x.id===id))}},
 voice:{info(id){const [k,i]=id.split(':');return {label:'Voice example: '+S.V[k][+i].slice(0,40),t:'Remove this example?',d:'It comes out of the draft voice. AI keeps using the live version until an Admin approves the draft.'}},
  run(id){const [k,i]=id.split(':');const v=S.V[k][+i];const back=spliceOut(S.V[k],v);S.V.draft=true;return back}},
 ver:{info(id){const h=S.V.hist.find(x=>x[0]===id);return {label:'Voice '+h[0],t:`Remove ${h[0]} from history?`,d:'Drafts it wrote keep a note of it. The live version can’t be removed.'}},
  run(id){return spliceOut(S.V.hist,S.V.hist.find(x=>x[0]===id))}}
};
function toastUndo(m){clearTimeout(toastT);$$('.toast').forEach(x=>x.parentNode.removeChild(x));document.body.insertAdjacentHTML('beforeend',`<div class="toast" role="status">${esc(m)}<button data-act="undo-last" style="background:none;border:0;color:inherit;text-decoration:underline;font-weight:700;margin-left:12px">Undo</button></div>`);toastT=setTimeout(()=>$$('.toast').forEach(x=>x.parentNode.removeChild(x)),6000)}
Object.assign(A,{
 rm(el){const k=el.dataset.kind,id=el.dataset.id;S.modal={type:'confirm',kind:k,id,...RM[k].info(id)};render()},
 'rm-yes'(){const m=S.modal;S.modal=null;const r=RM[m.kind].run(m.id);if(typeof r==='string'){render();toast(r);return}
  S.bin.unshift({id:'b'+Math.random().toString(36).slice(2,8),label:m.label,kind:m.kind,when:'Today',restore:r});
  if(['service','post','lib','sched','skip'].includes(m.kind))S.sheet=null;render();toastUndo('Removed: '+m.label)},
 'undo-last'(){const b=S.bin.shift();$$('.toast').forEach(x=>x.parentNode.removeChild(x));if(b){b.restore();render();toast('Restored: '+b.label)}},
 'bin-restore'(el){const i=S.bin.findIndex(b=>b.id===el.dataset.id);if(i<0)return;const b=S.bin.splice(i,1)[0];b.restore();render();toast('Restored: '+b.label)},
 'bin-purge'(el){S.bin=S.bin.filter(b=>b.id!==el.dataset.id);render();toast('Deleted for good')}
});
const KINDN={service:'Service',post:'Post',lib:'Thumbnail',sched:'Schedule',skip:'Skipped date',team:'Person',channel:'Channel',alert:'Alert destination',voice:'Voice example',ver:'Voice version'};
function vBin(){return S.bin.length?`<section class="card scroll"><h2>Recently removed</h2><p class="small muted" style="margin-bottom:8px">Kept for 30 days, then deleted for good. Restore puts it back where it was.</p><table class="tbl"><tr><th>What</th><th>Kind</th><th>Removed</th><th></th></tr>${S.bin.map(b=>`<tr><td>${esc(b.label)}</td><td>${KINDN[b.kind]}</td><td>${b.when}</td><td><div class="row" style="justify-content:flex-end"><button class="btn sm" data-act="bin-restore" data-id="${b.id}">Restore</button><button class="btn sm ghost danger" data-act="bin-purge" data-id="${b.id}">Delete now</button></div></td></tr>`).join('')}</table></section>`:`<div class="card"><h2>Recently removed</h2><p class="muted">Nothing removed in the last 30 days. Anything you remove (services, slots, schedules, posts, thumbnails, people, channels, alert destinations, voice examples) waits here so it can be restored.</p></div>`}
{const f=svcFoot;svcFoot=s=>rmBtn('service',s.id,'Remove','btn danger')+f(s)}
{const f=postFoot;postFoot=p=>rmBtn('post',p.id,'Remove','btn danger')+f(p).replace(/<button class="btn danger" data-act="post-discard"[^>]*>Discard<\/button>/,'')}
{const f=modalHTML;modalHTML=()=>{const m=S.modal;if(m&&m.type==='confirm')return `<div class="modal" data-act="close-modal"><div class="box" data-stop style="max-width:480px"><h2>${esc(m.t)}</h2><p class="muted">${esc(m.d)}</p><p class="small muted">You can undo this right away, or restore it from Settings › Recently removed for 30 days.</p><div class="row" style="justify-content:flex-end"><button class="btn" data-act="close-modal">Keep it</button><button class="btn" style="background:var(--live);border-color:var(--live);color:#fff" data-act="rm-yes">${ic('trash','s')}Remove</button></div></div></div>`;return f()}}
