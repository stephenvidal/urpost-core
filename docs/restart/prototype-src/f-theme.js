/* ---------- themes (urPost Hub is the main one; each has light and dark) ---------- */
const THEMES=[
 {id:'hub',name:'urPost Hub',note:'The hub’s calm teal with serif titles',p:'#0E6B73',pd:'#4FB3BA',acc:'#D18A12',accd:'#E8A93A',font:'young',r:'soft',base:'warm',chrome:'light'},
 {id:'navy',name:'Navy and Gold',note:'Deep navy sidebar, gold accents',p:'#1A2050',pd:'#F0B445',acc:'#C98A12',accd:'#F0B445',font:'brico',r:'soft',base:'cool',chrome:'solid'},
 {id:'ember',name:'Ember',note:'Bold and friendly, rounded',p:'#C8431A',pd:'#FF8A5C',acc:'#2346C8',accd:'#8FA2FF',font:'fredoka',r:'round',base:'warm',chrome:'light'},
 {id:'crimson',name:'Crimson',note:'Clean and modern, sharp corners',p:'#A3263A',pd:'#E86A7D',acc:'#B7861B',accd:'#E2B04A',font:'brico',r:'sharp',base:'warm',chrome:'light'},
 {id:'cobalt',name:'Cobalt',note:'Crisp blue with a strong sidebar',p:'#2346C8',pd:'#8C9EFF',acc:'#F0B445',accd:'#F0B445',font:'brico',r:'soft',base:'cool',chrome:'solid'},
 {id:'forest',name:'Forest',note:'Quiet green with serif titles',p:'#2E7D4F',pd:'#62C990',acc:'#B7861B',accd:'#E2B04A',font:'young',r:'round',base:'warm',chrome:'light'}];
const TFONT={young:["'Young Serif',Georgia,serif",400,'-0.01em'],brico:["'Bricolage Grotesque','Segoe UI',sans-serif",800,'-0.02em'],fredoka:["'Fredoka','Nunito',system-ui,sans-serif",600,'0em']};
const TRAD={soft:[8,12,18],round:[12,18,26],sharp:[3,5,8]};
const TBASE={warm:{light:{bg:'#F5F4F0',surface:'#FFFFFF',surface2:'#EEECE7',line:'#E1DED7',ink:'#18171C',muted:'#6B6862'},dark:{bg:'#0F0F11',surface:'#18181B',surface2:'#232327',line:'#2D2D32',ink:'#F3F2EE',muted:'#9C9992'}},
 cool:{light:{bg:'#F2F3F8',surface:'#FFFFFF',surface2:'#E9EBF4',line:'#D9DCEA',ink:'#14183A',muted:'#5B6285'},dark:{bg:'#0C0F21',surface:'#151A36',surface2:'#1D2447',line:'#293060',ink:'#ECEEFB',muted:'#9BA2C8'}}};
const TSEM={light:{ok:'#1E6B45',okS:'#E3F1E8',warn:'#8A5300',warnS:'#FBEFD9',live:'#C62A1F',liveS:'#FBE5E2'},dark:{ok:'#6FD39D',okS:'#173A28',warn:'#F2C266',warnS:'#3D2E12',live:'#FF7B70',liveS:'#45201D'}};
const hexRgb=h=>[0,2,4].map(i=>parseInt(h.replace('#','').slice(i,i+2),16));
const rgbHex=c=>'#'+c.map(v=>Math.max(0,Math.min(255,Math.round(v))).toString(16).padStart(2,'0')).join('');
const mix=(a,b,t)=>{const x=hexRgb(a),y=hexRgb(b);return rgbHex(x.map((v,i)=>v+(y[i]-v)*t))};
const lum=h=>{const c=hexRgb(h).map(v=>{const s=v/255;return s<=.03928?s/12.92:Math.pow((s+.055)/1.055,2.4)});return .2126*c[0]+.7152*c[1]+.0722*c[2]};
const contrast=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
const ensure=(fg,bgs,toward)=>{let c=fg;for(let i=0;i<16;i++){if(bgs.every(b=>contrast(c,b)>=4.6))return c;c=mix(c,toward,.12)}return c};
const onColor=c=>contrast('#FFFFFF',c)>=contrast('#141414',c)?'#FFFFFF':'#141414';
function themeVars(t,mode){
 const b=TBASE[t.base][mode],s=TSEM[mode],f=TFONT[t.font],r=TRAD[t.r],dark=mode==='dark';
 const p=dark?t.pd:t.p,acc=dark?t.accd:t.acc;
 const psoft=mix(b.surface,p,dark?.22:.11);
 const ptext=ensure(p,[psoft,b.bg,b.surface],dark?'#FFFFFF':'#000000');
 const solid=t.chrome==='solid';
 const chrome=solid?(dark?mix(t.p,'#000000',.55):t.p):b.surface;
 const hero=dark?mix(t.p,'#000000',.4):mix(t.p,'#000000',t.base==='cool'&&solid?0:.14);
 const mk=solid?acc:p;
 return {'--bg':b.bg,'--surface':b.surface,'--surface2':b.surface2,'--line':b.line,'--ink':b.ink,'--muted':b.muted,
  '--navy':p,'--navy2':mix(p,dark?'#FFFFFF':'#000000',.12),'--on-navy':onColor(p),'--amber':acc,'--on-amber':onColor(acc),'--amber-soft':mix(b.surface,acc,dark?.25:.18),
  '--live':s.live,'--live-soft':s.liveS,'--ok':s.ok,'--ok-soft':s.okS,'--warn':s.warn,'--warn-soft':s.warnS,'--info':ptext,'--info-soft':psoft,
  '--chrome':chrome,'--chrome-ink':solid?'#FFFFFF':b.ink,'--chrome-dim':solid?'rgba(255,255,255,.72)':b.muted,'--chrome-hi':solid?'rgba(255,255,255,.13)':psoft,'--chrome-line':solid?'rgba(255,255,255,.14)':b.line,'--chrome-act':solid?'#FFFFFF':ptext,
  '--mk':mk,'--on-mk':onColor(mk),'--hero':hero,'--on-hero':'#FFFFFF','--on-hero-dim':'rgba(255,255,255,.76)',
  '--f-disp':f[0],'--dw':String(f[1]),'--dt':f[2],'--rs':r[0]+'px','--rm':r[1]+'px','--rl':r[2]+'px',
  '--shadow':dark?'0 10px 30px rgba(0,0,0,.5)':'0 1px 2px rgba(24,23,28,.05),0 8px 24px rgba(24,23,28,.08)','color-scheme':mode};
}
const T={id:'hub',mode:'auto'};
try{const v=JSON.parse(localStorage.getItem('urpost-theme')||'null');if(v&&THEMES.some(t=>t.id===v.id)){T.id=v.id;T.mode=v.mode||'auto'}}catch(e){}
function resolvedMode(){if(T.mode!=='auto')return T.mode;const a=document.documentElement.getAttribute('data-theme');if(a==='dark'||a==='light')return a;return window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'}
function applyTheme(){const v=themeVars(THEMES.find(t=>t.id===T.id),resolvedMode());const st=document.documentElement.style;for(const k in v)st.setProperty(k,v[k]);try{localStorage.setItem('urpost-theme',JSON.stringify(T))}catch(e){}}
try{matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if(T.mode==='auto')applyTheme()})}catch(e){}
try{new MutationObserver(()=>{if(T.mode==='auto')applyTheme()}).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']})}catch(e){}
applyTheme();
function themePrev(t,mode){const v=themeVars(t,mode);const st=Object.entries(v).map(([k,x])=>`${k}:${x}`).join(';');return `<div class="tprev" style="${st}"><i class="tr"><i class="tmk"></i></i><div class="tm"><b>Sunday Service</b><span class="tb"></span><span class="tbtn">Approve</span></div></div>`}
function vLook(){
 return `<div class="gap"><div class="row"><span class="muted">Light or dark</span><div class="seg">${[['auto','Match device'],['light','Light'],['dark','Dark']].map(m=>`<button data-act="theme-mode" data-id="${m[0]}" aria-pressed="${T.mode===m[0]}">${m[1]}</button>`).join('')}</div></div>
 <div class="tgrid">${THEMES.map(t=>`<button class="tcard" data-act="theme-set" data-id="${t.id}" aria-pressed="${T.id===t.id}"><div class="row" style="justify-content:space-between"><b>${t.name}</b>${t.id==='hub'?'<span class="pill s-scheduled">Main</span>':''}</div><span class="small muted">${t.note}</span><div class="tpair"><div>${themePrev(t,'light')}<span class="tiny muted">Light</span></div><div>${themePrev(t,'dark')}<span class="tiny muted">Dark</span></div></div></button>`).join('')}</div>
 <p class="small muted">Each person picks their own look on their own device. Thumbnails and posts keep the church's brand colors whatever theme is on.</p></div>`;
}
