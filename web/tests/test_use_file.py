"""'Use this for…' on an uploaded file, in a real browser against the built app (API faked).
Run after `npm run build`:  python tests/test_use_file.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17896
PERMS = ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'library.settings', 'channels.manage']
iso = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
M = lambda i, title, fn, ct, kind: {'id': i, 'title': title, 'kind': kind, 'filename': fn, 'content_type': ct, 'size': 2_700_000_000 if kind == 'recording' else 90_000, 'sha256': '', 'parent_id': None, 'created_at': iso(-1), 'design_id': None, 'keep': False, 'offloaded': False, 'restoring': False, 'moving': False, 'generated': False, 'alt': None}
MEDIA = [M(1, 'Sunday message.mp4', 'Sunday message.mp4', 'video/mp4', 'recording'), M(2, 'Logo.png', 'Logo.png', 'image/png', 'image')]
SERIES = [{'id': 1, 'name': 'Sunday service', 'weekday': 6, 'time': '11:00', 'destinations': [1], 'privacy': 'public', 'active': True, 'kind': 'service', 'one_date': None, 'default_title': None, 'default_speaker': None, 'default_description': None, 'recording_cadence': 'off', 'tagged': [], 'slots': [{'id': 7, 'series_id': 1, 'scheduled_at': iso(3), 'status': 'open', 'entry_id': None, 'note': None, 'title': None}, {'id': 8, 'series_id': 1, 'scheduled_at': iso(10), 'status': 'open', 'entry_id': None, 'note': None, 'title': None}]}]
CONTENT = []
POSTED = []

def handle(route):
    req = route.request; path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': False}}, 'permissions': PERMS}
    elif path.endswith('/api/content/from-media'):
        b = json.loads(req.post_data); POSTED.append(b)
        c = {'id': 5, 'title': 'Sunday message', 'kind': 'broadcast', 'media_id': 1, 'series_id': 1, 'created_at': iso(0), 'archived_at': None, 'latest_rev': 1, 'latest_approved_rev': None,
             'revisions': [{'rev': 1, 'body': '', 'approved': False, 'author_kind': 'upload', 'created_at': iso(0), 'data': {}, 'media_id': None, 'thumbnail_id': None}]}
        CONTENT.append(c); body = {**c, 'created': True, 'format_problem': 'video is hevc (needs H.264). Re-encode it to H.264/AAC before it goes live.'}
    elif path.endswith('/api/content'): body = CONTENT
    elif path.endswith('/api/library'): body = MEDIA
    elif path.endswith('/api/series'): body = SERIES
    elif path.endswith('/api/channels'): body = [{'id': 1, 'provider': 'youtube', 'name': 'Church', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'x', 'external_name': 'RORE', 'last_error': None, 'last_checked_at': iso(0)}]
    elif path.endswith(('/api/calendar', '/api/alerts', '/api/channels/providers', '/api/designs', '/api/bin', '/api/jobs', '/api/jobs/kinds', '/api/studio/templates')): body = []
    elif path.endswith('/api/library/limits'): body = {'upload_limit_mb': 4096, 'default_mb': 4096, 'custom': False, 'free_mb': 50000, 'reserve_mb': 2000}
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
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 800})):
            CONTENT.clear(); POSTED.clear()
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
            page = ctx.new_page(); page.set_default_timeout(5000); page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_selector('nav.nav')
            shot = lambda n: SHOTS and (page.wait_for_timeout(600), page.screenshot(path=str(SHOTS / f'{n}-{name}.png')))
            # 1. the empty Schedule sheet points at the way in
            page.locator('nav.nav').get_by_role('button', name='Services').first.click(force=True); page.wait_for_timeout(300)
            page.get_by_role('button', name='Schedule a service').first.click(); page.wait_for_selector('.sheet')
            assert 'From the library' in page.locator('.sheet').inner_text() and 'Upload a new recording' in page.locator('.sheet').inner_text()
            shot('1-schedule-sheet-guidance')
            page.keyboard.press('Escape'); page.wait_for_timeout(300)
            # 2. a video offers "Use as a service"
            page.locator('nav.nav').get_by_role('button', name='Studio').first.click(force=True); page.wait_for_timeout(500)
            page.get_by_role('tab', name='Files', exact=True).click(); page.wait_for_timeout(300)
            page.get_by_text('Sunday message.mp4').first.click(); page.wait_for_selector('.sheet')
            sheet = page.locator('.sheet'); assert 'Use this for' in sheet.inner_text() and 'Use as a service' in sheet.inner_text()
            assert page.get_by_role('button', name='Make a post with this picture').count() == 0
            page.get_by_label('Which date?').select_option(index=2)
            shot('2-video-use-this-for')
            page.get_by_role('button', name='Use as a service').click(); page.wait_for_selector('text=Waiting for approval')
            assert POSTED == [{'media_id': 1, 'slot_id': 8}], POSTED
            assert 'hevc' in page.locator('.sheet').inner_text()
            shot('3-service-draft-made')
            page.keyboard.press('Escape'); page.wait_for_timeout(300)
            # 3. a picture offers the logo and a post
            page.get_by_text('Logo.png').first.click(); page.wait_for_selector('.sheet')
            assert page.get_by_role('button', name='Use as the logo').count() == 1 and page.get_by_role('button', name='Make a post with this picture').count() == 1
            assert page.get_by_role('button', name='Use as a service').count() == 0
            shot('4-picture-use-this-for')
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'sideways scroll'
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
