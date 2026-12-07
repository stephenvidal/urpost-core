"""The staging stack says so on every page (signed in or not), and production shows nothing. Real browser against the
built app, API faked. Run after `npm run build`:  python tests/test_staging_ribbon.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17897
ME = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'prefs': {}, 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': False}}, 'permissions': ['content.approve', 'schedule.edit', 'library.write']}


def handler(env, signed_in):
    def handle(route):
        path = route.request.url.split('?')[0]
        status = 200
        if path.endswith('/api/health'): body = {'ok': True, 'build': 'abc1234', 'environment': env}
        elif path.endswith('/api/auth/me'):
            body, status = (ME, 200) if signed_in else ({'detail': 'Sign in'}, 401)
        elif path.endswith('/api/setup/status'): body = {'needs_setup': False}
        elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
        elif path.endswith(('/api/calendar', '/api/content', '/api/channels', '/api/library', '/api/alerts', '/api/series', '/api/channels/providers', '/api/designs', '/api/bin')): body = []
        else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': [], 'meters': [], 'parts': []}
        route.fulfill(status=status, content_type='application/json', body=json.dumps(body))
    return handle


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 800})):
            for scheme in ('light', 'dark'):
                for env, signed_in in (('staging', True), ('staging', False), ('production', True)):
                    ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1, color_scheme=scheme)
                    page = ctx.new_page(); page.set_default_timeout(5000)
                    page.route('**/api/**', handler(env, signed_in))
                    errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
                    page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1500)
                    ribbon = page.locator('.staging-ribbon')
                    if env == 'production':
                        assert ribbon.count() == 0, 'production must show no ribbon'
                        assert not page.title().startswith('Staging')
                    else:
                        assert ribbon.count() == 1 and ribbon.inner_text().lower() == 'staging · test channels only'
                        assert page.title().startswith('Staging · '), page.title()
                        box = ribbon.bounding_box()
                        assert box and box['y'] == 0 and box['width'] == vp['width'] and 18 <= box['height'] <= 30, box
                        # never covers the app: the app (or the sign-in page) starts below the bar
                        top = page.evaluate("() => (document.querySelector('.app') || document.querySelector('main, form, .gate-main'))?.getBoundingClientRect().top ?? -1")
                        assert top >= box['height'] - 0.5, (top, box)
                        if signed_in:  # a sheet starts below the bar too
                            page.keyboard.press('Control+k'); page.wait_for_selector('.layer'); page.wait_for_timeout(800)
                            layer = page.locator('.layer').first.bounding_box()
                            assert layer and layer['y'] >= box['height'] - 0.5, layer
                            if SHOTS and name == 'phone' and scheme == 'light': page.screenshot(path=str(SHOTS / f'staging-sheet-{name}-{scheme}.png'))
                            page.keyboard.press('Escape'); page.wait_for_timeout(300)
                        if signed_in and name == 'phone':  # the page changes title; the ribbon keeps it marked
                            page.locator('nav.nav').get_by_role('button', name='Settings').click(); page.wait_for_timeout(500)
                            assert page.title().startswith('Staging · ') and page.title().count('Staging') == 1, page.title()
                            page.locator('nav.nav').get_by_role('button', name='Home').click(); page.wait_for_timeout(500)
                        if SHOTS and scheme == 'light' or SHOTS and name == 'phone':
                            page.wait_for_timeout(400)
                            page.screenshot(path=str(SHOTS / f"staging-{'home' if signed_in else 'signin'}-{name}-{scheme}.png"))
                    assert not errors, errors
                    ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
