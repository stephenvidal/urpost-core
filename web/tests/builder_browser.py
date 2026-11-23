#!/usr/bin/env python3
"""Browser exercise of the isolated builder. Intercepted APIs are fixtures, not integration proof."""
import json, os, pathlib, subprocess, time
from email.parser import BytesParser
from email.policy import default
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = pathlib.Path(os.environ.get('BUILDER_EVIDENCE', '/home/msn0624c/.hermes/cache/scratch/urpost-builder-evidence'))
OUT.mkdir(parents=True, exist_ok=True)
video = OUT / 'synthetic.webm'
subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=black:s=640x360:r=10:d=1','-f','lavfi','-i','testsrc2=s=640x360:r=10:d=7','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','libvpx','-deadline','realtime','-cpu-used','8',str(video)], check=True)
server = subprocess.Popen(['npm','run','dev','--','--host','127.0.0.1','--port','4179','--strictPort'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
 time.sleep(3)
 with sync_playwright() as pw:
  browser = pw.chromium.launch(executable_path='/home/msn0624c/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome',args=['--no-sandbox'])
  preset = browser.new_page(); preset.goto('http://127.0.0.1:4179/tests/preset.html'); preset.wait_for_function('window.presets')
  assert 'core' in preset.evaluate('window.presets'), 'Core Build preset missing from Canvas starts'
  preset.close(); print('PASS Core Build preset appears in Canvas starts')
  for width,theme in [(390,'light'),(390,'dark'),(1280,'light'),(1280,'dark')]:
   page = browser.new_page(viewport={'width':width,'height':900},color_scheme=theme)
   errors=[]; writes=[]
   page.on('pageerror', lambda e: errors.append(str(e)))
   def route_api(route):
    req=route.request; path=req.url.split('?')[0]
    if path.endswith('/api/library/1/file'):
     data=video.read_bytes(); headers={'Content-Type':'video/webm','Accept-Ranges':'bytes'}
     range_=req.headers.get('range')
     if range_:
      start=int(range_.split('=')[1].split('-')[0]); end=len(data)-1
      headers['Content-Range']=f'bytes {start}-{end}/{len(data)}'
      route.fulfill(status=206,headers=headers,body=data[start:]); return
     route.fulfill(status=200,headers=headers,body=data); return
    if path.endswith('/api/library'):
     route.fulfill(json=[{'id':1,'kind':'recording','title':'Synthetic recording','filename':'synthetic.webm','content_type':'video/webm','size':video.stat().st_size,'sha256':'fixture','parent_id':None,'created_at':'','design_id':None,'keep':False,'offloaded':False,'restoring':False,'moving':False}]); return
    if path.endswith('/api/designs') and req.method=='GET': route.fulfill(json=[{'id':6,'name':'Earlier episode style','width':1280,'height':720,'media_id':88,'version':1,'created_by':1,'created_at':'','updated_at':''}]); return
    if path.endswith('/api/designs/6'):
     doc={'w':1280,'h':720,'bg':{'color':'#15264d','media_id':88,'zoom':1.4,'fx':.7,'fy':.5},'layers':[{'id':'fade','type':'shape','shape':'fade','dir':'left'},{'id':'title','type':'text','name':'core-title','font':'bricolage','weight':800,'size':100,'color':'#f6ecd6','text':'Old episode'}]}
     route.fulfill(json={'id':6,'name':'Earlier episode style','width':1280,'height':720,'media_id':88,'version':1,'created_by':1,'created_at':'','updated_at':'','doc':doc}); return
    if path.endswith('/api/designs/5') and req.method=='GET' and writes:
     route.fulfill(json={'id':5,'name':'fixture','width':1280,'height':720,'media_id':17,'version':1,'created_by':1,'created_at':'','updated_at':'','doc':writes[-1]['doc']}); return
    if path.endswith('/api/designs') and req.method=='POST':
     msg=BytesParser(policy=default).parsebytes(('Content-Type: '+req.headers['content-type']+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+req.post_data_buffer)
     fields={p.get_param('name',header='content-disposition'):p for p in msg.iter_parts()}
     doc=json.loads(fields['doc'].get_content()); frame=fields['frame'].get_payload(decode=True); image=fields['file'].get_payload(decode=True)
     writes.append({'key':fields['create_key'].get_content().strip(),'doc':doc,'frame_bytes':len(frame),'image_bytes':len(image),'frame_jpeg':frame[:2]==b'\xff\xd8','image_jpeg':image[:2]==b'\xff\xd8'})
     if len(writes)==1:
      route.fulfill(status=503,json={'detail':'fixture response lost'}); return
     route.fulfill(json={'id':5,'name':'fixture','width':1280,'height':720,'media_id':17,'version':1,'created_by':1,'created_at':'','updated_at':'','doc':doc}); return
    route.fulfill(status=404,json={'detail':'fixture not found'})
   page.route('**/api/**',route_api)
   page.goto('http://127.0.0.1:4179/tests/builder.html')
   page.wait_for_selector('.tb-samples button',timeout=25000)
   assert not writes, 'preview unexpectedly wrote data'
   page.locator('.tb-samples button').first.click()
   page.get_by_text('Frame selected ·',exact=False).wait_for()
   page.get_by_label('Subtitle').fill('A new beginning')
   page.get_by_label('Part').fill('Part 2')
   page.get_by_role('button',name='Right',exact=True).click()
   page.locator('.tb').evaluate('(el) => el.scrollTop = 0')
   page.screenshot(path=str(OUT / f'builder-{width}-{theme}.png'))
   assert page.evaluate('document.documentElement.scrollWidth <= innerWidth && document.querySelector(".tb").scrollWidth <= innerWidth'), 'horizontal overflow'
   if width == 1280 and theme == 'light':
    # Actual bundled fonts and the renderer's exact wrapping metrics.
    result=page.evaluate('''async () => { await document.fonts.ready; const t=window.coreTest, ctx=document.createElement('canvas').getContext('2d'); let checks=[]; for (const title of ['A short title','The long journey toward a brighter and more generous future','SUPERCALIFRAGILISTICEXPIALIDOCIOUS']) for (const side of ['left','right']) { const d=t.makeCoreDoc(ctx,{title,series:'Sunday gathering',subtitle:'A new beginning',part:'Part 2'},{...t.initialStyle,side},null); const layers=d.layers.filter(l=>l.type==='text'); const boxes=layers.map(t.box); for (let i=0;i<layers.length;i++) {const l=layers[i],b=boxes[i];ctx.font=t.fontString(l); if(b.x<0||b.y<0||b.x+b.w>1280||b.y+b.h>720||t.wrap(ctx,l).some(s=>ctx.measureText(s).width>l.w+0.01)) throw Error('text outside canvas');if(i&&boxes[i-1].y+boxes[i-1].h>b.y)throw Error('overlapping text');} checks.push({title,side,boxes}); } return checks; }''')
    assert len(result)==6
    (OUT/'layout.json').write_text(json.dumps(result,indent=2))
    page.get_by_label('Choose a moment').fill('0')
    page.get_by_text('This frame is too dark.',exact=False).wait_for(timeout=15000)
    for moment in ['1.4','6','3','2']:
     page.get_by_label('Choose a moment').fill(moment)
    page.get_by_text('Frame selected at 0:02.',exact=True).wait_for(timeout=15000)
    page.get_by_label('Reuse a saved style').select_option('6')
    page.get_by_text('Style applied.',exact=False).wait_for()
    assert page.locator('.tb-field textarea').input_value() == 'The Way Forward'
    assert page.get_by_text('Frame selected · 0:02',exact=True).count() == 1
    page.get_by_role('button',name='Save & use').click()
    page.get_by_text('fixture response lost',exact=False).wait_for()
    page.get_by_role('button',name='Save & use').click()
    page.get_by_text('Retry use without saving again.',exact=False).wait_for()
    assert len(writes)==2 and writes[0]['key']==writes[1]['key'] and writes[0]['frame_jpeg'] and writes[0]['image_jpeg']
    assert writes[0]['doc']['bg']['media_id'] is None and writes[0]['doc']['builder']['frame_seconds']==2
    assert writes[0]['frame_bytes'] < 2*1024*1024 and writes[0]['image_bytes'] < 2*1024*1024
    page.get_by_role('button',name='Use saved image').click()
    page.wait_for_function("document.body.dataset.closed === 'true'")
    assert page.evaluate('window.attached') == [17,17] and len(writes)==2
    (OUT/'fixture-write.json').write_text(json.dumps(writes,indent=2))
    print('PASS real synthetic WebM, layout metrics, multipart fixture, attach-only retry')
   elif width == 1280 and theme == 'dark':
    page.get_by_role('button',name='Save to library').click()
    page.get_by_text('fixture response lost',exact=False).wait_for()
    page.get_by_role('button',name='Save to library').click()
    page.get_by_text('Saved to the Library.',exact=False).wait_for()
    assert page.evaluate('window.attached') == [] and len(writes)==2 and writes[0]['key']==writes[1]['key']
    page.get_by_role('button',name='Open in Designer').click()
    page.get_by_label('Design canvas').wait_for(timeout=15000)
    assert page.locator('.tb').count()==0
    print('PASS save-only and Designer handoff against isolated API fixture')
   else:
    page.get_by_role('button',name='Close thumbnail builder').click()
    assert not writes and page.evaluate("document.body.dataset.closed === 'true'")
   assert not errors, errors
   print(f'PASS {width}px {theme}: rendered, no overflow or JS errors, preview no writes')
   page.close()
  browser.close()
finally:
 server.terminate(); server.wait(timeout=10)
print('NOTE: API responses are isolated fixtures; server persistence and content integration are not tested.')
