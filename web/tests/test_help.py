"""Page help and church-wide defaults, against the built app and an empty local church. No external services.
Run after `npm run build`:  python tests/test_help.py [screenshot_dir]"""
import os, subprocess, sys, tempfile
from test_ui_audit import wait_up
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17894
CHURCH = {'service_name': 'Saturday Celebration', 'service_day': 5, 'service_time': '11:30', 'study_name': 'Wednesday Word', 'study_day': 2, 'study_time': '19:00',
          'speaker': 'Pastor Rivera', 'default_privacy': 'unlisted'}
BASE = f'http://127.0.0.1:{PORT}'
PASSWORD = 'sample password for help tests'

# Open every Settings page against real responses. A missing field must fail the check.
data = tempfile.TemporaryDirectory()
srv = subprocess.Popen(['uv', 'run', '--frozen', 'python', str(ROOT / 'tests' / 'seed_server.py'),
                        str(PORT), str(Path(data.name) / 'church'), '--empty'], cwd=ROOT.parent / 'server')
try:
    wait_up(BASE + '/api/health')
    with sync_playwright() as pw:
        api = pw.request.new_context(base_url=BASE)
        owner = {'email': 'owner@example.org', 'password': PASSWORD}
        assert api.post('/api/setup', data={'org_name': 'Grace Chapel', 'slug': 'grace', **owner}).ok
        assert api.post('/api/auth/login', data=owner).ok
        assert api.put('/api/church', data={'name': 'Grace Chapel', 'timezone': 'America/New_York', **CHURCH}).ok
        assert api.post('/api/people', data={'email': 'viewer@example.org', 'name': 'Ana', 'role': 'viewer', 'password': PASSWORD}).ok
        api.dispose()
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 800})):
            for role in ('owner', 'viewer'):
                ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1)
                page = ctx.new_page()
                page.set_default_timeout(6500)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                assert page.request.post(BASE + '/api/auth/login', data={'email': role+'@example.org', 'password': PASSWORD}).ok
                page.goto(BASE + '/api/health')
                page.evaluate("localStorage.setItem('getstarted-hidden:1', '1')")
                page.goto(BASE)
                page.wait_for_selector('nav.nav')
                tag = f'{role}-{name}'
                checked = []
                shot = lambda n: SHOTS and (page.wait_for_timeout(700), page.screenshot)[1](path=str(SHOTS / f'{n}-{tag}.png'))
                def nav(label):
                    page.wait_for_timeout(350)
                    assert not errors, errors
                    page.locator('nav.nav').get_by_role('button', name=label, exact=False).first.click(force=True, timeout=5000)
                sheet = lambda: page.locator('.sheet').inner_text()
                def close(): page.locator('.sheet-head').get_by_role('button', name='Close').click(); page.wait_for_timeout(200)

                page.get_by_role('button', name='Help: Home').click(); page.wait_for_selector('.sheet')
                txt = sheet(); assert 'for you' in txt.lower(), txt
                assert ('approve what is waiting' in txt) == (role == 'owner'), txt
                shot('1-help-home'); close()

                nav('Services'); page.wait_for_timeout(200)
                page.get_by_role('button', name='Help: Upcoming services').click(); page.wait_for_selector('.sheet'); close()
                page.get_by_role('tab', name='Schedules').click(); page.wait_for_timeout(200)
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
                for tab, label in (('Posts', 'Help: Board'), ('Studio', 'Help: Thumbnails')):
                    nav(tab); page.wait_for_timeout(200)
                    assert page.get_by_role('button', name=label).count() == 1, label
                    page.get_by_role('button', name=label).click(); page.wait_for_selector('.sheet'); close()
                nav('Posts'); page.get_by_role('button', name='Help: Board').click(); page.wait_for_selector('.sheet'); shot('5-help-board'); close()
                # no ? may sit alone on a line: every one shares a line with the last word of its title
                def check_inline(where):
                    bad = page.evaluate('''() => [...document.querySelectorAll('.help-btn')].filter(b => b.offsetParent && b.parentElement.firstChild.nodeType === 3).map(b => { const t = b.parentElement.firstChild, g = document.createRange(); g.selectNodeContents(t); const w = g.getBoundingClientRect(), r = b.getBoundingClientRect(); return { dy: Math.abs((r.top + r.bottom) / 2 - (w.top + w.bottom) / 2), hh: w.height } }).filter(m => m.dy > 24)''')
                    assert not bad, (where, name, bad)
                for tab, views in (('Services', ('Upcoming', 'Past', 'Calendar', 'Schedules')), ('Posts', ('Board', 'List')), ('Studio', ('Thumbnails', 'Templates', 'Files', 'Brand kit'))):
                    nav(tab); page.wait_for_timeout(300)
                    for v in views:
                        page.get_by_role('tab', name=v, exact=True).first.click(); page.wait_for_timeout(300); check_inline(f'{tab}/{v}')
                        assert page.locator('.help-btn:visible').count() >= 1, (tab, v)
                    if tab == 'Services': page.get_by_role('tab', name='Past', exact=True).click(); page.wait_for_timeout(700); shot('8-services-past-tab')
                for tab in ('Home', 'Services', 'Posts', 'Studio', 'Settings'):
                    nav(tab); page.wait_for_timeout(250); check_inline(tab)
                if role == 'owner':
                    for sub in ('Church details', 'Team', 'Channels and website player', 'Streambox', 'Alerts', 'Service presets', 'AI providers', 'Add-ons', 'Storage and health', 'Appearance', 'Shared links', 'Recently removed'):
                        nav('Settings')
                        page.get_by_role('button', name=sub).first.click()
                        page.wait_for_selector('.page-head h1')
                        page.wait_for_timeout(300)
                        assert not errors, (sub, errors)
                        check_inline(sub)
                        checked.append(sub)
                        if sub == 'Channels and website player': shot('6-long-title')
                    print('checked at', name, ':', checked)
                    nav('Services')
                    for v in ('Past', 'Calendar', 'Schedules'):
                        page.get_by_role('tab', name=v, exact=True).click()
                        page.wait_for_timeout(200)
                        check_inline(v)
                    nav('Studio')
                    for v in ('Templates', 'Brand kit'):
                        page.get_by_role('tab', name=v, exact=True).click()
                        page.wait_for_timeout(200)
                        check_inline(v)
                    shot('7-studio-tab')
                assert not errors, errors
                ctx.close()
        browser.close()
    print('PASS: help on pages and tabs for owner and viewer; schedule form and church page follow the church defaults')
finally:
    srv.terminate(); srv.wait(timeout=10)
    data.cleanup()
