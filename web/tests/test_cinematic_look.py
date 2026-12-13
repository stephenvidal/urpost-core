"""Settings › Cinematic Bible study › How it looks, in a real browser against the built app (API faked).
Run after `npm run build`:  python tests/test_cinematic_look.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17897
PERMS = ['library.settings', 'library.write', 'jobs.create', 'addons.manage']
STATE = {'kinds': ['study'], 'auto_transcribe': False, 'auto_recreate': False, 'check_transcript': True, 'since': None, 'intro': 'auto', 'intro_s': None,
         'title_after_intro': False, 'centre_label': 'title', 'types': ['service', 'study', 'special'], 'addon': True, 'transcribe_addon': True,
         'proofread_addon': True, 'ai': True, 'can_edit': True}
SAVED = []

def handle(route):
    req = route.request; path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': False}}, 'permissions': PERMS}
    elif path.endswith('/api/cinematic/settings'):
        if req.method == 'PUT':
            b = json.loads(req.post_data or '{}'); SAVED.append(b)
            if b.get('intro') == 'fixed' and not (b.get('intro_s') or STATE['intro_s']):
                return route.fulfill(status=422, content_type='application/json', body=json.dumps({'detail': "Give the intro's length in seconds"}))
            STATE.update(b)
        body = STATE
    elif path.endswith(('/api/library', '/api/alerts', '/api/series', '/api/channels', '/api/channels/providers', '/api/designs', '/api/bin', '/api/content', '/api/calendar')): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 900})):
            STATE.update(intro='auto', intro_s=None, title_after_intro=False, centre_label='title'); SAVED.clear()
            ctx = browser.new_context(viewport=vp, device_scale_factor=2)
            page = ctx.new_page(); page.set_default_timeout(5000); page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1200)
            page.locator('nav.nav').get_by_role('button', name='Settings').first.click(); page.wait_for_timeout(400)
            page.get_by_text('Service presets', exact=True).first.click()
            page.get_by_role('tab', name='Cinematic study').click()
            page.get_by_role('heading', name='How it looks').wait_for()
            assert page.get_by_role('tab', name='Cinematic study').get_attribute('aria-selected') == 'true'
            assert page.get_by_role('heading', name='Service presets').count() == 1, 'the page shows once'
            assert page.get_by_text('How it looks').count() == 1
            assert page.get_by_label("Keep the recording's own intro").is_checked()
            assert not page.get_by_label('Also show it right after the intro').is_checked()
            assert page.get_by_label('The lesson title').is_checked()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'no sideways scroll'
            look = page.locator('section', has=page.get_by_role('heading', name='How it looks'))
            if SHOTS: page.wait_for_timeout(300); look.screenshot(path=str(SHOTS / f'1-how-it-looks-{name}.png'))
            page.get_by_label('Keep a set length from the start').click(); page.wait_for_timeout(200)
            box = page.get_by_label('Intro length in seconds'); box.fill('87')
            page.get_by_role('button', name='Save').first.click(); page.wait_for_timeout(500)
            assert SAVED[-1] == {'intro': 'fixed', 'intro_s': 87}, SAVED
            page.get_by_label('Also show it right after the intro').click(); page.wait_for_timeout(400)
            assert SAVED[-1] == {'title_after_intro': True}
            page.get_by_label('The schedule name').click(); page.wait_for_timeout(400)
            assert SAVED[-1] == {'centre_label': 'series'} and page.get_by_label('The schedule name').is_checked()
            if SHOTS: page.wait_for_timeout(4500); look.screenshot(path=str(SHOTS / f'2-changed-{name}.png'))   # after the toasts
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
