"""Bottom nav stays pinned after scrolling a long page, and Posts > Archived shows Delete all (real browser, fake API).
Run after `npm run build`:  python tests/test_delete_all_nav.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17894
ME = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Test Church', 'timezone': 'America/New_York',
      'church': {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study',
                 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': True}},
      'permissions': ['content.approve', 'content.delete', 'content.write', 'schedule.edit', 'library.write']}
DELETED = []
def item(i): return {'id': i, 'title': f'Old post {i}', 'kind': 'post', 'media_id': None, 'archived_at': '2026-11-01T12:00:00Z', 'series_id': None,
    'revisions': [{'rev': 1, 'body': 'words', 'approved': False, 'author_kind': 'person', 'created_at': '2026-11-01T12:00:00Z'}]}

def handle(route):
    req = route.request; path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = ME
    elif path.endswith('/api/content'): body = [item(i) for i in range(1, 25)]
    elif path.endswith('/api/content/delete-archived'): DELETED.append(1); body = {'ok': True, 'deleted': 23, 'kept': 1, 'files_removed': 2}
    elif path.endswith(('/api/postplan/services', '/api/calendar', '/api/channels', '/api/library', '/api/alerts', '/api/series')): body = []
    else: body = {'steps': [], 'done': 0, 'total': 0, 'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 800})):
            page = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1).new_page()
            page.route('**/api/**', handle); page.on('pageerror', lambda e: print('ERR', str(e)[:300]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_selector('nav.nav')
            page.locator('nav.nav').get_by_role('button', name='Posts').first.click()
            page.get_by_role('tab', name='List', exact=True).click()
            page.get_by_role('button', name='Archived', exact=True).click()
            page.wait_for_selector('text=Delete all (24)')
            page.evaluate("document.querySelector('.main').scrollTo(0, 99999)"); page.wait_for_timeout(300)
            if name == 'phone':
                box = page.locator('nav.nav').bounding_box()
                assert abs(box['y'] + box['height'] - vp['height']) < 1, f'nav not on the bottom edge: {box}'
            if SHOTS: page.screenshot(path=str(SHOTS / f'1-archived-bottom-{name}.png'))
            page.evaluate("document.querySelector('.main').scrollTo(0, 0)")
            page.get_by_role('button', name='Delete all (24)').click()
            page.wait_for_selector('text=Yes, delete all 24')
            if SHOTS: page.screenshot(path=str(SHOTS / f'2-confirm-{name}.png'))
            page.get_by_role('button', name='Yes, delete all 24').click()
            page.wait_for_selector('text=23 deleted, 1 kept')
            if SHOTS: page.screenshot(path=str(SHOTS / f'3-done-{name}.png'))
        assert DELETED
        print('ok')
finally:
    srv.terminate()
