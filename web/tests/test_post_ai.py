"""AI help on a new post, in a real browser against the built app (API and AI faked).
Run after `npm run build`:  python tests/test_post_ai.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17897
PERMS = ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'library.settings', 'channels.manage', 'jobs.create']
iso = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
CH = lambda i, p, n: {'id': i, 'provider': p, 'name': n, 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'x', 'external_name': n, 'last_error': None, 'last_checked_at': iso(0)}
GOALS = [{'id': k, 'words': k} for k in ('invite', 'encourage', 'announce', 'recap', 'teach', 'pray', 'give', 'welcome', 'other')]
STATE = {'configured': True}
CONTENT, POSTED, ASKED = [], [], []

OPTIONS = {'task': 'write', 'brand_rev': 3, 'hashtags': ['#ChristmasEve', '#GraceChapel'], 'options': [
    {'label': 'Short and direct', 'hook': 'Christmas Eve, by candlelight.', 'text': 'Christmas Eve, by candlelight. Join us Dec 24 at 7 PM for carols, the Christmas story and a quiet moment together. Families welcome, and there is hot chocolate after.', 'gaps': [], 'avoid': [], 'tags': ['#ChristmasEve']},
    {'label': 'Warm', 'hook': 'We saved you a seat.', 'text': 'We saved you a seat this Christmas Eve. Bring the whole family on Dec 24 at 7 PM at [address]. Candles, carols and hot chocolate after.', 'gaps': ['[address]'], 'avoid': [], 'tags': []},
    {'label': 'A question', 'hook': 'Where will you be when the candles are lit?', 'text': 'Where will you be when the candles are lit? Come and celebrate Jesus with us on Christmas Eve, Dec 24 at 7 PM. An amazing night for all ages.', 'gaps': [], 'avoid': ['amazing'], 'tags': []},
]}


def piece(t, tags=()):
    return {'text': t, 'gaps': [], 'avoid': [], 'tags': list(tags)}


def ai_answer(b):
    if b['task'] == 'write': return OPTIONS
    if b['task'] == 'rewrite': return {'task': 'rewrite', 'brand_rev': 3, 'note': 'About half as long', **piece('Christmas Eve by candlelight: Dec 24, 7 PM. Carols, the Christmas story, hot chocolate after. All ages welcome.', ['#ChristmasEve'])}
    if b['task'] == 'versions': return {'task': 'versions', 'brand_rev': 3, 'versions': {
        'facebook': piece('Christmas Eve by candlelight\n\nJoin us Dec 24 at 7 PM for carols, the Christmas story and a quiet moment together. Bring the family: there is hot chocolate after. Share this with someone who needs a place to belong this Christmas.'),
        'instagram': piece('Candles. Carols. Christmas Eve. ✨\n\nDec 24 · 7 PM\nHot chocolate after · all ages\n\nTag someone you\'d like to bring. Details: link in bio.', ['#ChristmasEve', '#GraceChapel'])}}
    return {'task': b['task'], 'brand_rev': 3, 'hooks': ['One', 'Two'], 'hashtags': []}


def handle(route):
    req = route.request; path = req.url.split('?')[0]; m = req.method
    if path.endswith('/api/auth/me'): body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Weekly service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': '', 'default_privacy': 'public', 'saved': True}}, 'permissions': PERMS}
    elif path.endswith('/api/postai/status'): body = {'configured': STATE['configured'], 'over_cap': False, 'spent': 0.04, 'monthly_cap': 2, 'brand_rev': 3, 'platforms': ['facebook', 'instagram'], 'goals': GOALS, 'hows': []}
    elif path.endswith('/api/postai'):
        b = json.loads(req.post_data); ASKED.append(b); body = ai_answer(b)
    elif path.endswith('/api/content') and m == 'POST':
        b = json.loads(req.post_data); POSTED.append(b)
        p = b.get('plan') or {}
        c = {'id': 9, 'title': b['title'], 'kind': 'post', 'media_id': None, 'series_id': None, 'created_at': iso(0), 'archived_at': None, 'latest_rev': 1, 'latest_approved_rev': None,
             'content_plan': {'id': 4, 'kind': 'single', 'name': b['title'], 'goal': p.get('goal', 'other'), 'brief': '', 'starts_on': p.get('starts_on'), 'ends_on': p.get('ends_on'), 'channels': p.get('channels', []), 'items': 1, 'archived': False},
             'revisions': [{'rev': 1, 'body': b['body'], 'title': b['title'], 'approved': False, 'author_kind': 'user', 'created_at': iso(0), 'data': b.get('data', {}), 'media_id': None, 'thumbnail_id': None, 'approved_by': None, 'approved_at': None}]}
        CONTENT.append(c); body = c
    elif path.endswith('/api/content'): body = CONTENT
    elif path.endswith('/api/channels'): body = [CH(1, 'facebook', 'Grace Chapel Page'), CH(2, 'instagram', 'gracechapel')]
    elif path.endswith(('/api/library','/api/postplan/services')): body = []
    elif path.endswith('/api/thumbnail-settings'): body = {'upcoming_thumbnail_id': None, 'version': 0}
    elif path.endswith(('/api/calendar', '/api/alerts', '/api/channels/providers', '/api/designs', '/api/bin', '/api/jobs', '/api/jobs/kinds', '/api/studio/templates', '/api/series')): body = []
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
        for name, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 860})):
            for theme in ('light', 'dark'):
                if name == 'desktop' and theme == 'dark': continue
                CONTENT.clear(); POSTED.clear(); ASKED.clear(); STATE['configured'] = True
                ctx = browser.new_context(viewport=vp, device_scale_factor=2 if name == 'phone' else 1, color_scheme=theme)
                page = ctx.new_page(); page.set_default_timeout(5000); page.route('**/api/**', handle)
                errors = []; page.on('pageerror', lambda e: errors.append(e.stack[:600]))
                page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_selector('nav.nav')
                tag = f'{name}' if theme == 'light' else f'{name}-dark'
                def shot(n, full=False):
                    if SHOTS: page.wait_for_timeout(400); page.add_style_tag(content='.toasts{display:none!important}'); page.locator('.sheet').screenshot(path=str(SHOTS / f'{n}-{tag}.png')) if not full else page.screenshot(path=str(SHOTS / f'{n}-{tag}.png'))
                def scroll_to(sel):
                    page.locator(sel).first.scroll_into_view_if_needed(); page.wait_for_timeout(200)
                page.locator('nav.nav').get_by_role('button', name='Posts').first.click(force=True); page.wait_for_timeout(300)
                page.get_by_role('button', name='New post').first.click(); page.wait_for_selector('.sheet')
                sheet = page.locator('.sheet')
                # the plan: what it is for, when, where (platforms default to the connected ones)
                sheet.get_by_role('button', name='Invite', exact=True).click()
                sheet.get_by_label('Post from').fill('2026-12-14'); sheet.get_by_label('Until').fill('2026-12-24')
                assert sheet.get_by_role('group', name='Where it goes').get_by_role('button', name='Instagram').get_attribute('aria-pressed') == 'true'
                assert sheet.get_by_role('group', name='Where it goes').get_by_role('button', name='YouTube').get_attribute('aria-pressed') == 'false'
                sheet.get_by_label('What is it about?').fill('Christmas Eve candlelight service, Dec 24 at 7 PM, families welcome, hot chocolate after')
                sheet.get_by_role('button', name='Write options').click(); page.wait_for_selector('.ai-opt')
                assert page.locator('.ai-opt').count() == 3
                txt = sheet.inner_text()
                assert 'Fill in [address]' in txt and 'avoids: amazing' in txt and 'brand voice (version 3)' in txt
                assert ASKED[-1]['plan']['goal'] == 'invite' and ASKED[-1]['plan']['starts_on'] == '2026-12-14' and ASKED[-1]['platforms'] == ['facebook', 'instagram']
                scroll_to('.ai-write'); shot('1-write-options')
                page.locator('.ai-opt').first.get_by_role('button', name='Use this').click()
                assert sheet.get_by_label('Text', exact=True).input_value().endswith('#ChristmasEve')
                assert sheet.get_by_label('Title').input_value() == 'Christmas Eve by candlelight'
                # improve: one tap rewrites it a chosen way, shown first, kept only with Use this
                page.locator('.ai-tools').get_by_role('button', name='Shorter').click(); page.wait_for_selector('text=Suggested: About half as long')
                assert ASKED[-1]['task'] == 'rewrite' and ASKED[-1]['how'] == 'shorter'
                scroll_to('.ai-tools'); shot('2-improve-shorter')
                page.locator('.ai-tools').get_by_role('button', name='Use this').click()
                assert sheet.get_by_label('Text', exact=True).input_value().startswith('Christmas Eve by candlelight: Dec 24')
                # a version for each platform
                page.get_by_role('button', name='Write versions with AI').click(); page.wait_for_selector('textarea[aria-label="Instagram version"]')
                assert 'link in bio' in page.get_by_label('Instagram version').input_value()
                scroll_to('.ai-version'); shot('3-platform-versions')
                page.get_by_role('button', name='Save draft').click(); page.wait_for_selector('text=Plan: Invite')
                b = POSTED[-1]
                assert b['plan']['goal'] == 'invite' and b['plan']['channels'] == ['facebook', 'instagram'] and b['plan']['ends_on'] == '2026-12-24'
                assert set(b['data']['versions']) == {'facebook', 'instagram'}
                assert 'Instagram version' in page.locator('.sheet').inner_text()
                shot('4-saved-draft')
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'sideways scroll'
                # without an AI key, the sheet says so in one line and a person can still write by hand
                if theme == 'light':
                    page.keyboard.press('Escape'); page.wait_for_timeout(300)
                    STATE['configured'] = False; page.reload(); page.wait_for_selector('nav.nav')
                    page.locator('nav.nav').get_by_role('button', name='Posts').first.click(force=True); page.wait_for_timeout(300)
                    page.get_by_role('button', name='New post').first.click(); page.wait_for_selector('.sheet')
                    page.wait_for_timeout(300)
                    assert 'AI writing is ready once an AI key is added' in page.locator('.sheet').inner_text()
                    shot('5-no-ai-key')
                assert not errors, errors
                ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
