"""Back navigation and exit guards, in a real browser against the built app. The API is faked; nothing external is contacted.
Run after `npm run build`:  python tests/test_back_nav.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17893
ME = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Test Church', 'timezone': 'America/New_York'},
      'permissions': ['content.approve', 'channels.manage', 'schedule.edit', 'library.write', 'library.settings', 'brand.write', 'brand.approve', 'alerts.manage', 'people.manage', 'addons.manage']}

def handle(route):
    url = route.request.url
    path = url.split('?')[0]
    if path.endswith('/api/auth/me'): body = {**ME, 'org':{**ME['org'],'church':{'service_name':'Weekly service','service_day':6,'service_time':'11:00','study_name':'Study','study_day':2,'study_time':'19:00','saved':True,'speaker':'','default_privacy':'public'}}}
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith(('/api/postplan/services', '/api/content', '/api/calendar', '/api/channels', '/api/library', '/api/alerts', '/api/series')): body = []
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
            ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
            page = ctx.new_page()
            page.route('**/api/**', handle)
            page.goto('about:blank')
            page.goto(f'http://127.0.0.1:{PORT}/')
            page.wait_for_selector('nav.nav')
            shot = lambda n: SHOTS and page.screenshot(path=str(SHOTS / f'{n}-{name}.png'))
            nav = lambda label: page.locator('nav.nav').get_by_role('button', name=label, exact=False).first.click()
            title = lambda: page.title().split(' · ')[0]
            back = lambda: (page.go_back(), page.wait_for_timeout(250))
            assert title() == 'Home', title()

            # pages: Home -> Services -> Posts, Back walks them in reverse
            nav('Services'); nav('Posts'); page.wait_for_timeout(150)
            assert title() == 'Posts'
            back(); assert title() == 'Services', title()
            back(); assert title() == 'Home', title()

            # a sheet closes before the page changes
            nav('Posts'); page.wait_for_timeout(150)
            page.keyboard.press('Control+k')
            page.wait_for_selector('.sheet'); shot('1-ask-sheet')
            back(); assert page.locator('.sheet').count() == 0 and title() == 'Posts', 'back should close the sheet first'
            # closing with the X leaves no stray entry: one Back goes to the previous page
            page.keyboard.press('Control+k')
            page.wait_for_selector('.sheet'); page.locator('.sheet-head').get_by_role('button', name='Close').click(); page.wait_for_timeout(250)
            back(); assert title() == 'Home', 'after closing with X, Back should go to the previous page: ' + title()

            # at the first page, Back asks before leaving; Stay keeps you here
            back(); page.wait_for_selector('[role=alertdialog]'); shot('2-leave-prompt')
            assert 'Leave urPost?' in page.locator('[role=alertdialog]').inner_text()
            page.get_by_role('button', name='Stay in urPost').click(); assert title() == 'Home'
            back(); page.wait_for_selector('[role=alertdialog]')   # again, still asks
            page.keyboard.press('Escape'); page.wait_for_timeout(100)
            assert page.locator('[role=alertdialog]').count() == 0
            # still navigable after Stay
            nav('Services'); back(); assert title() == 'Home'

            # Leave steps off the app (to about:blank, the page before it)
            back(); page.wait_for_selector('[role=alertdialog]')
            page.get_by_role('button', name='Leave', exact=True).click(); page.wait_for_timeout(500)
            assert page.url == 'about:blank', page.url
            ctx.close()
        browser.close()
    print('PASS: pages, sheets, X-close, leave prompt (stay / leave)')
finally:
    srv.terminate(); srv.wait(timeout=10)
