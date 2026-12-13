"""Dec 7, 2026: a streambox feed that broke while it came in says it skips, and the service's recording can be replaced
with the box's own SD-card copy (a new revision for an Admin to approve). Real browser against the built app, API
faked. Run after `npm run build`:  python tests/test_replace_recording.py [screenshot_dir]"""

import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17933
at = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
TITLE = 'Spiritual Weapons That Produces Spiritual Growth'


def rev(n, approved, media_id=None):
    return {'rev': n, 'body': 'Saturday Service (LIVE). Join us as Bishop Curtis teaches.', 'title': TITLE, 'approved': approved, 'author_kind': 'person',
            'created_at': at(-1), 'author_name': 'Ana', 'approved_by': 1 if approved else None, 'approved_at': at(-1) if approved else None, 'data': {},
            'media_id': media_id, 'thumbnail_id': 82, 'upcoming_thumbnail_mode': 'leave_unchanged', 'replay_thumbnail_id': None}


FEED = {'id': 8, 'status': 'done', 'started_at': at(-2), 'ended_at': at(-2), 'bytes': 61992223, 'series': 'Saturday Service', 'matched': None,
        'goes_to': {'where': 'slot', 'why': 'Saturday Service airs a recording a week later', 'slot': {'id': 15, 'series_id': 1, 'series': 'Saturday Service', 'status': 'filled', 'scheduled_at': at(5)}},
        'waiting': False, 'chosen': False, 'media_id': 79, 'content_id': 50, 'note': None, 'duration_s': 3616.5, 'r2': 'copied', 'r2_error': None,
        'drops': None, 'missing_s': 591, 'gaps': []}
ORIGINAL = {'id': 79, 'title': TITLE, 'filename': 'streambox-8.mp4', 'size': 4142591799, 'duration_s': 3616.48, 'created_at': at(-2), 'offloaded': False}
SD = {'id': 83, 'title': '12_05_2026_Saturday_Service_Recording.mp4', 'filename': '12_05_2026_Saturday_Service_Recording.mp4', 'size': 2443305984,
      'duration_s': 4155.8, 'created_at': at(0), 'offloaded': False, 'used_by_another': False}
OLD = {'id': 46, 'title': "God's Wisdom Sets You Apart From The Foolish", 'filename': 'streambox-5.mp4', 'size': 3160000536, 'duration_s': 2760.06,
       'created_at': at(-9), 'offloaded': True, 'used_by_another': True}
STATE = {'revs': [rev(1, True)]}
PUTS = []


def content():
    revs = STATE['revs']
    return {'id': 50, 'title': TITLE, 'kind': 'broadcast', 'media_id': 79, 'series_id': 1, 'created_at': at(-2), 'latest_rev': revs[-1]['rev'],
            'latest_approved_rev': max(r['rev'] for r in revs if r['approved']), 'archived_at': None, 'revisions': revs, 'plan': None, 'content_plan': None,
            'airs': {'state': 'scheduled', 'at': at(5), 'entry_id': 17, 'rev': 1, 'series': 'Saturday Service', 'destinations': [1, 2]}}


def recording():
    last = STATE['revs'][-1]
    return {'content_id': 50, 'rev': last['rev'], 'approved': last['approved'], 'original': ORIGINAL,
            'airing': SD if last['media_id'] == 83 else None, 'feed': {'id': 8, 'drops': None, 'missing_s': 591, 'gaps': []},
            'choices': [x for x in (SD, OLD) if x['id'] != last['media_id']], 'blackouts': 0}


def handle(route, req):
    path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': {'service_name': 'Saturday Service', 'service_day': 5, 'service_time': '11:00', 'study_name': 'Bible Study', 'study_day': 1, 'study_time': '19:30', 'speaker': '', 'default_privacy': 'public', 'saved': True}},
                'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'streambox.manage']}
    elif path.endswith('/api/services/50/airs'):
        v=recording()
        mid=(v['airing'] or v['original'])['id']
        dur=4156 if v['airing'] else 3616
        body=dict(possible=True,content_id=50,rev=v['rev'],approved=v['approved'],airing_rev=1,changes=[] if v['approved'] else ['video'],
            legacy=False,airs={'intro':'own','closing':False,'start_s':None,'end_s':None,'blackouts':[]},
            choice={'intro':'own','closing':False},hides=[],hidden=[],notes=[],total=dur,duration=dur,start=0,end=dur,
            parts=[dict(role='main',seconds=dur,media_id=mid,inpoint=0,image=False,ready=True)],suggest={'at':None,'how':''},
            lines=[],end_lines=[],video_id=mid,cinematic=False,replaced=bool(v['airing']),slots={'intro':None,'closing':None},
            intro_default='own',presets=[dict(id='black',name='Fade to black',fade_s=.5,look='black',media_id=None,mute=True,message='')],
            default_preset='black',on_air=False,can_edit=True,can_hide=True,can_approve=True,rule='Test service')
    elif path.endswith('/api/content/50/recording'):
        if req.method == 'PUT':
            mid = json.loads(req.post_data or '{}')['media_id']; PUTS.append(mid)
            STATE['revs'] = STATE['revs'] + [rev(STATE['revs'][-1]['rev'] + 1, False, None if mid == 79 else mid)]
            body = {**content(), 'changed': True, 'format_problem': None}
        else: body = recording()
    elif path.endswith('/api/content'): body = [content()]
    elif path.endswith('/api/content/50'): body = content()
    elif path.endswith('/api/content/50/cinematic'): body = {'possible': False}
    elif path.endswith('/api/calendar'):
        body = [{'id': 17, 'content_id': 50, 'rev': 1, 'scheduled_at': at(5), 'destinations': [1, 2], 'status': 'scheduled', 'note': None, 'acknowledged_at': None, 'live': True, 'deliveries': []}]
    elif '/api/broadcasts/' in path:
        body = {'id': 14, 'entry_id': 17, 'status': 'scheduled', 'privacy': 'public', 'duration_s': 3616, 'note': None, 'publish_at': at(5), 'started_at': None, 'ended_at': None, 'reason': None,
                'checking': False, 'checks': {}, 'destinations': []}
    elif path.endswith('/api/streambox'):
        body = {'enabled': True, 'address': 'rtmp://example.org:1935/in', 'host': 'example.org', 'host_from_env': False, 'can_manage': True, 'receiving': [],
                'keys': [], 'feeds': [FEED], 'next': None, 'missed': [], 'schedules': []}
    elif path.endswith('/api/streambox/r2'): body = {'account_id': '', 'bucket': '', 'prefix': '', 'key_id_tail': '', 'secret_set': False, 'configured': False}
    elif path.endswith(('/api/channels', '/api/series', '/api/library', '/api/alerts', '/api/bin', '/api/plans', '/api/designs', '/api/postplan/services', '/api/jobs')): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'items': [], 'alerts': [], 'kinds': [], 'state': 'none', 'groups': [], 'last': None, 'presets': [], 'ranges': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 900}, 'light')):
            STATE['revs'] = [rev(1, True)]; PUTS.clear()
            ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
            errs = []; page.on('pageerror', lambda e: errs.append(str(e)[:400]))
            tag = f'{name}-{scheme}'
            shot = lambda loc, n: SHOTS and (loc.scroll_into_view_if_needed(), page.wait_for_timeout(300), page.screenshot(path=str(SHOTS / f'{n}-{tag}.png')))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1500)
            page.locator('nav.nav').get_by_role('button', name='Posts').first.click(); page.wait_for_timeout(600)
            page.get_by_text(TITLE).first.click()
            page.get_by_role('tab',name='What airs').click()
            page.get_by_test_id('recording-panel').wait_for()
            page.wait_for_timeout(700)
            panel = page.get_by_test_id('recording-panel')
            txt = panel.inner_text()
            assert 'This recording skips' in txt and 'about 10 minutes' in txt and '1:00:16' in txt, txt
            shot(panel, '1-skips')
            panel.get_by_role('button', name='Replace the recording').click(); page.wait_for_timeout(300)
            chooser = page.get_by_test_id('replace-chooser')
            assert '1:09:16' in chooser.inner_text() and 'on the NAS' in chooser.inner_text()
            assert page.get_by_role('button', name='Use this recording').is_disabled()
            chooser.get_by_text('12_05_2026_Saturday_Service_Recording.mp4').click()
            shot(chooser, '2-choose')
            page.get_by_role('button', name='Use this recording').click(); page.wait_for_timeout(900)
            assert PUTS == [83], PUTS
            panel = page.get_by_test_id('recording-panel')
            txt = panel.inner_text()
            assert 'Replacement, not approved' in txt and 'It replaces the feed recording' in txt and 'This recording skips' not in txt, txt
            assert 'Revision 2 waits for approval' in page.get_by_test_id('airs-approval').inner_text()
            page.get_by_role('tab',name='Overview').click()
            assert 'Revision 2 needs approval' in page.locator('main').inner_text()
            shot(panel, '3-replaced')
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            page.keyboard.press('Escape'); page.wait_for_timeout(300)
            if page.locator('.sheet').count(): page.locator('.sheet button[aria-label="Close"]').first.click(); page.wait_for_timeout(300)
            page.locator('nav.nav').get_by_role('button', name='Settings').first.click(); page.wait_for_timeout(500)
            page.get_by_text('Streambox').first.click(); page.wait_for_timeout(800)
            row = page.locator('.row', has_text='Saturday Service').first
            assert 'never arrived' in row.inner_text() and 'Skips' in row.inner_text(), row.inner_text()
            shot(row, '4-streambox')
            assert not errs, errs
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
