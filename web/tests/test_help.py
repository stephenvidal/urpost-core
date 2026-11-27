"""Page help and church-wide defaults, in a real browser against the built app (API faked, nothing external contacted).
Run after `npm run build`:  python tests/test_help.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17894
CHURCH = {'service_name': 'Saturday Celebration', 'service_day': 5, 'service_time': '11:30', 'study_name': 'Wednesday Word', 'study_day': 2, 'study_time': '19:00',
          'speaker': 'Pastor Rivera', 'default_privacy': 'unlisted', 'saved': True}
PERMS = ['content.approve', 'channels.manage', 'schedule.edit', 'library.write', 'library.settings', 'brand.write', 'brand.approve', 'alerts.manage', 'people.manage', 'addons.manage']
ROLE = {'role': 'owner'}

def me():
    perms = PERMS if ROLE['role'] == 'owner' else []
    return {'email': 'a@b.c', 'name': 'Ana', 'role': ROLE['role'], 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': CHURCH}, 'permissions': perms}

def handle(route):
    path = route.request.url.split('?')[0]
    if path.endswith('/api/auth/me'): body = me()
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith(('/api/content', '/api/calendar', '/api/channels', '/api/library', '/api/alerts', '/api/series', '/api/channels/providers', '/api/designs')): body = []
    elif path.endswith('/api/church'): body = {**CHURCH, 'name': 'Grace Chapel', 'timezone': 'America/New_York'}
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
            for role in ('owner', 'viewer'):
                ROLE['role'] = role
                ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
                page = ctx.new_page(); page.route('**/api/**', handle)
                page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_selector('nav.nav')
                tag = f'{role}-{name}'
                shot = lambda n: SHOTS and (page.wait_for_timeout(700), page.screenshot)[1](path=str(SHOTS / f'{n}-{tag}.png'))
                nav = lambda label: page.locator('nav.nav').get_by_role('button', name=label, exact=False).first.click()
                sheet = lambda: page.locator('.sheet').inner_text()
                def close(): page.locator('.sheet-head').get_by_role('button', name='Close').click(); page.wait_for_timeout(200)

                page.get_by_role('button', name='Help: Home').click(); page.wait_for_selector('.sheet')
                txt = sheet(); assert 'for you' in txt.lower(), txt
                assert ('approve what is waiting' in txt) == (role == 'owner'), txt
                shot('1-help-home'); close()

                nav('Services'); page.wait_for_timeout(200)
                page.get_by_role('button', name='Help: Services').first.click(); page.wait_for_selector('.sheet'); close()
                page.get_by_role('button', name='Schedules').click(); page.wait_for_timeout(200)
                page.get_by_role('button', name='Help: Schedules').click(); page.wait_for_selector('.sheet')
                assert 'weekly pattern' in sheet(); shot('2-help-schedules'); close()
                if role == 'owner':
                    assert 'Saturday at 11:30 AM' in page.locator('.empty').inner_text(), page.locator('.empty').inner_text()
                    page.get_by_role('button', name='New schedule').click(); page.wait_for_selector('.sheet')
                    assert page.get_by_placeholder('Saturday Celebration').count() == 1
                    assert page.get_by_label('Day').input_value() == '5', 'weekday starts from the church default'
                    assert page.get_by_label('Time (').input_value() == '11:30'
                    shot('3-new-schedule-defaults'); close()
                    nav('Settings'); page.get_by_role('button', name='Church details').click(); page.wait_for_selector('text=Main service')
                    assert page.get_by_role('button', name='Help: Church details').count() == 1
                    shot('4-church-details')
                for tab, label in (('Posts', 'Help: Posts'), ('Studio', 'Help: Studio')):
                    nav(tab); page.wait_for_timeout(200)
                    assert page.get_by_role('button', name=label).count() == 1, label
                    page.get_by_role('button', name=label).click(); page.wait_for_selector('.sheet'); close()
                nav('Posts'); page.get_by_role('button', name='Help: Board').click(); page.wait_for_selector('.sheet'); shot('5-help-board'); close()
                ctx.close()
        browser.close()
    print('PASS: help on pages and tabs for owner and viewer; schedule form and church page follow the church defaults')
finally:
    srv.terminate(); srv.wait(timeout=10)
