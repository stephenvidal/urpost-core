"""Batch 3 in a real browser against the built app (API faked): reach of the last service on Home, the service sheet's
Details / Pre-flight / Receipt tabs with viewer numbers, learning from an edited AI draft and the thumbs-down, a thumbnail's
schedule, tags, "used on" and "use on the next service", and the designer's words list, layout switch, readable-text
warning and AI background. Run after `npm run build`:  python tests/test_batch3.py [screenshot_dir]"""
import json, os, shutil, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17913
at = lambda d: (datetime.now(timezone.utc) + timedelta(days=d)).isoformat()
CHURCH = {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': 'Pastor Ana', 'default_privacy': 'public', 'saved': True}


def jpeg(size, c0, c1):
    if not shutil.which('ffmpeg'):
        return bytes.fromhex('ffd8ffe000104a46494600010100000100010000ffdb004300' + '01' * 64 + 'ffc0000b080001000101011100ffc4001400010000000000000000000000000000000affda0008010100003f00d2cf20ffd9')
    return subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', f'gradients=s={size}:c0={c0}:c1={c1}:seed=4', '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'mjpeg', 'pipe:1'], check=True, capture_output=True).stdout


WIDE = jpeg('1280x720', '0x15264d', '0xc2783a')


def R(rev, approved, body='', title=None, thumb=None, kind='person', data=None, made=-1):
    return {'rev': rev, 'body': body, 'title': title, 'approved': approved, 'author_kind': kind, 'created_at': at(made), 'author_name': 'AI drafts' if kind == 'addon' else 'Ana', 'approved_by': 1 if approved else None,
            'approved_at': at(made) if approved else None, 'data': data or {}, 'media_id': None, 'thumbnail_id': thumb, 'upcoming_thumbnail_mode': 'custom' if thumb else 'leave_unchanged', 'replay_thumbnail_id': None}


DRAFT = 'Big news, friends!! 🔥🔥 This Sunday Pastor Ana brings an amazing word on faith that answers the door when fear knocks. Bring the whole family and invite a neighbour, you do not want to miss this incredible service! #Faith #Sunday #GraceChapel'
MINE = 'When fear knocks, let faith answer. Sunday at 11.'
DOC = {'w': 1280, 'h': 720, 'bg': {'color': '#1d2a44', 'media_id': None, 'dim': 0},
       'layers': [
           {'id': 't1', 'type': 'text', 'x': 90, 'y': 250, 'w': 1100, 'text': 'Let Faith Answer the Door', 'font': 'montserrat', 'size': 92, 'weight': 800, 'color': '#2a3552', 'align': 'left', 'line': 1.05, 'spacing': 0, 'upper': False, 'shadow': False, 'outline': 0, 'outlineColor': '#000000', 'opacity': 1, 'slot': 'title'},
           {'id': 't2', 'type': 'text', 'x': 90, 'y': 180, 'w': 1100, 'text': 'Faith over fear · Part 2', 'font': 'montserrat', 'size': 40, 'weight': 600, 'color': '#e0a85a', 'align': 'left', 'line': 1.1, 'spacing': 0, 'upper': True, 'shadow': False, 'outline': 0, 'outlineColor': '#000000', 'opacity': 1, 'slot': 'subtitle'},
           {'id': 't3', 'type': 'text', 'x': 90, 'y': 560, 'w': 1100, 'text': 'Pastor Ana', 'font': 'montserrat', 'size': 44, 'weight': 600, 'color': '#ffffff', 'align': 'left', 'line': 1.1, 'spacing': 0, 'upper': False, 'shadow': False, 'outline': 0, 'outlineColor': '#000000', 'opacity': 1, 'slot': 'speaker'},
       ]}


def state():
    return {
        'content': [
            {'id': 1, 'title': 'Let Faith Answer the Door', 'kind': 'broadcast', 'media_id': 5, 'series_id': 3, 'created_at': at(-2), 'latest_rev': 1, 'revisions': [R(1, True, 'Part 2 of Faith over fear.', thumb=80)], 'latest_approved_rev': 1, 'archived_at': None,
             'airs': {'state': 'scheduled', 'at': at(4), 'entry_id': 51, 'rev': 1}},
            {'id': 2, 'title': 'Faith that works', 'kind': 'broadcast', 'media_id': 6, 'series_id': 3, 'created_at': at(-9), 'latest_rev': 1, 'revisions': [R(1, True, 'From James 2: faith shows up in what we do.', thumb=77, made=-9)], 'latest_approved_rev': 1, 'archived_at': None},
            {'id': 3, 'title': 'Sunday invite', 'kind': 'post', 'media_id': None, 'series_id': None, 'created_at': at(-1), 'latest_rev': 2, 'latest_approved_rev': None, 'archived_at': None,
             'revisions': [R(1, False, DRAFT, kind='addon', data={'ai': {'part': 'reminder', 'hook': 'Big news', 'recording_id': 6}}), R(2, False, MINE)]},
        ],
        'entries': [
            {'id': 50, 'content_id': 2, 'rev': 1, 'scheduled_at': at(-3), 'destinations': [1, 2], 'status': 'published', 'note': None, 'acknowledged_at': None, 'live': True, 'deliveries': [{'channel_id': 1, 'status': 'sent', 'sent_at': at(-3), 'url': None, 'error': None}, {'channel_id': 2, 'status': 'sent', 'sent_at': at(-3), 'url': None, 'error': None}]},
            {'id': 51, 'content_id': 1, 'rev': 1, 'scheduled_at': at(4), 'destinations': [1, 2], 'status': 'scheduled', 'note': None, 'acknowledged_at': None, 'live': True, 'deliveries': []},
        ],
        'series': [{'id': 3, 'name': 'Sunday service', 'weekday': 6, 'time': '11:00', 'destinations': [1, 2], 'privacy': 'public', 'active': True, 'kind': 'service', 'one_date': None, 'default_title': 'Sunday service', 'default_speaker': 'Pastor Ana',
                    'default_description': None, 'recording_cadence': 'off', 'tagged': [1, 2], 'slots': []}],
        'channels': [
            {'id': 1, 'provider': 'youtube', 'name': 'Grace YouTube', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'x', 'external_name': 'Grace Chapel', 'last_error': None, 'last_checked_at': at(-1)},
            {'id': 2, 'provider': 'facebook', 'name': 'Grace Chapel', 'status': 'connected', 'removed': False, 'has_login': True, 'external_id': 'y', 'external_name': 'Grace Chapel', 'last_error': None, 'last_checked_at': at(-1)},
        ],
        'designs': [
            {'id': 9, 'name': 'Faith that works', 'width': 1280, 'height': 720, 'media_id': 77, 'version': 2, 'created_by': 1, 'created_at': at(-10), 'updated_at': at(-9), 'template_id': None, 'series_id': 3, 'tags': ['Faith over fear', 'blue'],
             'used_on': [{'content_id': 2, 'title': 'Faith that works', 'kind': 'broadcast', 'at': at(-3), 'aired': True, 'chosen_at': at(-9)}]},
            {'id': 10, 'name': 'Advent title card', 'width': 1280, 'height': 720, 'media_id': 78, 'version': 1, 'created_by': 1, 'created_at': at(-20), 'updated_at': at(-20), 'template_id': None, 'series_id': None, 'tags': [], 'used_on': []},
        ],
    }


def reach(entry, title, live=False):
    ch = lambda cid, name, prov, now, peak, views, likes, com: {'channel_id': cid, 'channel': name, 'provider': prov, 'counted': True, 'live_now': now if live else None, 'peak_live': peak, 'views': views, 'likes': likes, 'comments': com,
                                                                 'checked_at': at(-1), 'error': None, 'watch_url': None, 'next_read_at': None if live else at(4)}
    chans = [ch(1, 'Grace YouTube', 'youtube', 61, 84, 412, 37, 12), ch(2, 'Grace Chapel', 'facebook', 40, 58, 690, 52, 21)]
    tot = lambda k: sum(c[k] for c in chans if c[k] is not None) if any(c[k] is not None for c in chans) else None
    return {'broadcast_id': entry, 'entry_id': entry, 'status': 'live' if live else 'completed', 'title': title, 'started_at': at(-3), 'ended_at': None if live else at(-3), 'any': True, 'channels': chans,
            'totals': {'live_now': tot('live_now'), 'peak_live': tot('peak_live'), 'views': tot('views'), 'likes': tot('likes'), 'comments': tot('comments'), 'live_comments': 33, 'prayer': 4}}


CHECK = lambda ok: {'at': at(-3.2), 'ok': ok, 'items': [{'label': 'Recording reads end to end', 'ok': True, 'detail': '51:38'}, {'label': 'YouTube login and channel', 'ok': True, 'detail': 'Grace Chapel'},
                                                      {'label': 'Facebook live event', 'ok': ok, 'detail': '' if ok else 'The Page token expired'}, {'label': 'Stream servers answer', 'ok': True, 'detail': ''}]}
BC = {50: {'id': 1, 'entry_id': 50, 'status': 'completed', 'privacy': 'public', 'duration_s': 3098, 'note': None, 'publish_at': at(-3), 'started_at': at(-3), 'ended_at': at(-3), 'reason': None, 'checking': False,
           'checks': {'day': CHECK(True), 'hour': CHECK(True), 'final': CHECK(True)},
           'destinations': [{'channel_id': 1, 'channel': 'Grace YouTube', 'status': 'ended', 'watch_url': 'https://youtu.be/x', 'error': None, 'live': None, 'outcome': 'ended', 'summary': 'On air the whole service. 0 drops.', 'drops': 0, 'off_air_s': 0},
                            {'channel_id': 2, 'channel': 'Grace Chapel', 'status': 'ended', 'watch_url': None, 'error': None, 'live': None, 'outcome': 'ended', 'summary': 'On air the whole service. 0 drops.', 'drops': 0, 'off_air_s': 0}]},
      51: {'id': 2, 'entry_id': 51, 'status': 'scheduled', 'privacy': 'public', 'duration_s': 3120, 'note': None, 'publish_at': at(4), 'started_at': None, 'ended_at': None, 'reason': None, 'checking': False,
           'checks': {'day': CHECK(False)}, 'destinations': []}}
LEARN = {'suggestions': [
    {'id': 'shorter', 'label': 'Keep posts short', 'detail': f'You cut it from {len(DRAFT)} to {len(MINE)} characters.'},
    {'id': 'no_emoji', 'label': 'Leave out emoji', 'detail': 'You took the emoji out.'},
    {'id': 'no_hashtags', 'label': 'Leave out hashtags', 'detail': 'You took the hashtags out.'},
    {'id': 'calmer', 'label': 'Calmer, without exclamation marks', 'detail': 'You took out every exclamation mark.'},
    {'id': 'avoid:amazing', 'label': 'Never use “amazing”', 'detail': 'You removed it from the draft.'},
    {'id': 'example', 'label': 'Save your version as an example', 'detail': 'Drafts learn the voice from a few good examples.'}], 'done': False, 'can': True}

S = state(); CALLS = []


def handle(route, req):
    path, m = req.url.split('?')[0], req.method
    if '/file' in path and '/api/library/' in path:
        return route.fulfill(status=200, content_type='image/jpeg', body=WIDE)
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Grace Chapel', 'timezone': 'America/New_York', 'church': CHURCH},
                'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'library.settings', 'channels.manage', 'jobs.create', 'brand.write', 'brand.approve']}
    elif path.endswith('/api/reach/last'):
        body = {'last': reach(50, 'Faith that works'), 'change': {'peak_live': 18, 'views': -6, 'title': 'Grace under pressure'}}
    elif '/api/reach/entry/' in path:
        e = int(path.rsplit('/', 1)[1]); body = reach(e, 'Faith that works')
    elif '/api/broadcasts/' in path and m == 'GET':
        body = BC[int(path.rsplit('/', 1)[1])]
    elif '/api/brand/learn/' in path:
        if m == 'GET': body = LEARN
        elif path.endswith('/dismiss'): CALLS.append(('dismiss',)); body = {'ok': True}
        else: b = json.loads(req.post_data); CALLS.append(('learn', tuple(b['ids']))); body = {'changed': ['shorter posts', 'no emoji']}
    elif path.endswith('/api/brand/not-like-us'):
        CALLS.append(('nope', tuple(json.loads(req.post_data)['reasons']))); body = {'rev': 4}
    elif path.endswith('/covers') and m == 'PUT':
        b = json.loads(req.post_data); CALLS.append(('covers', int(path.split('/')[-2]), b['upcoming_thumbnail_id'])); body = S['content'][0]
    elif path.endswith('/api/content'): body = S['content']
    elif path.endswith('/api/calendar'): body = S['entries']
    elif path.endswith('/api/series'): body = S['series']
    elif path.endswith('/api/channels'): body = S['channels']
    elif path.endswith('/api/designs'): body = S['designs']
    elif '/api/designs/' in path and m == 'GET':
        d = next(x for x in S['designs'] if x['id'] == int(path.rsplit('/', 1)[1])); body = {**d, 'doc': DOC}
    elif '/api/designs/' in path and m == 'PATCH':
        b = json.loads(req.post_data); CALLS.append(('tag', b)); d = next(x for x in S['designs'] if x['id'] == int(path.rsplit('/', 1)[1])); d.update({k: v for k, v in b.items() if k in ('tags', 'series_id')}); body = d
    elif path.endswith('/api/studio/images'): body = {'configured': True, 'key_tail': 'abcd', 'base_url': '', 'model': 'gpt-image-1', 'no_faces': True, 'monthly_cap': 60, 'used': 3, 'max_count': 4}
    elif path.endswith('/api/studio/brand'): body = {'colors': {'primary': '#1d3a6b', 'accent': '#e0a85a', 'light': '#f6efe2', 'dark': '#101a2e'}, 'heading_font': 'bodoni', 'body_font': 'hanken', 'logo_media_id': None, 'saved': True, 'updated_at': None}
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    elif path.endswith('/api/postai/status'): body = {'configured': True, 'over_cap': False, 'spent': 0.02, 'monthly_cap': 2, 'brand_rev': 2, 'platforms': ['facebook', 'instagram', 'youtube'], 'goals': [], 'hows': []}
    elif path.endswith(('/api/library', '/api/alerts', '/api/bin', '/api/plans', '/api/studio/templates', '/api/postplan/services', '/api/jobs', '/api/studio/templates/alike')): body = []
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': [], 'kinds': [], 'state': 'none', 'groups': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


def shot(page, name, el=None):
    if SHOTS:
        page.wait_for_timeout(350)
        (el or page).screenshot(path=str(SHOTS / f'{name}.png'))


def close_sheets(page):
    for _ in range(3):
        if page.locator('.sheet').count(): page.keyboard.press('Escape'); page.wait_for_timeout(300)


def nav(page, name):
    close_sheets(page)
    page.locator('nav.nav').get_by_role('button', name=name).first.click(); page.wait_for_timeout(600)


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 900}, 'light')):
            tag = f'{name}-{scheme}'
            S.clear(); S.update(state()); CALLS.clear()
            ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
            errs = []; page.on('pageerror', lambda e: errs.append(e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1200)
            wide = lambda: page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')

            # ---- Home: reach of the last service ----
            card = page.locator('.reach-card'); card.wait_for(); card.scroll_into_view_if_needed()
            txt = card.inner_text()
            assert '142' in txt and '1,102' in txt and '18%' in txt and '6%' in txt, txt
            shot(page, f'1-home-reach-{tag}', page.locator('section', has=card).first)

            # ---- the service sheet: Receipt, Pre-flight ----
            card.click(); sheet = page.locator('.sheet'); sheet.wait_for(); page.wait_for_timeout(500)
            page.wait_for_timeout(800)
            assert sheet.get_by_role('tab', name='Receipt').get_attribute('aria-selected') == 'true'
            assert 'Most at once' in sheet.inner_text() and '142' in sheet.inner_text() and 'Grace YouTube' in sheet.inner_text()
            assert wide()
            shot(page, f'2-receipt-{tag}')
            sheet.get_by_role('tab', name='Pre-flight').click(); page.wait_for_timeout(300)
            assert '15 minutes before' in sheet.inner_text() and 'All clear' in sheet.inner_text()
            shot(page, f'3-preflight-{tag}')
            sheet.get_by_role('tab', name='Details').click(); page.wait_for_timeout(300)
            assert 'Open the service' in sheet.inner_text()

            # the upcoming one opened from Posts: tabs on the service sheet, a failed check marked
            nav(page, 'Posts')
            page.wait_for_timeout(300)
            page.get_by_text('Let Faith Answer the Door').first.click(); sheet = page.locator('.sheet'); sheet.wait_for(); page.wait_for_timeout(500)
            assert sheet.get_by_role('tab', name='Details').get_attribute('aria-selected') == 'true'
            sheet.get_by_role('tab', name='Pre-flight').click(); page.wait_for_timeout(300)
            assert 'Problems found' in sheet.inner_text() and 'Run checks now' in sheet.inner_text()
            shot(page, f'4-service-preflight-{tag}')
            sheet.get_by_role('tab', name='Receipt').click(); page.wait_for_timeout(200)
            assert 'receipt is written when the service ends' in sheet.inner_text()

            # ---- learning from an edit, and the thumbs-down ----
            close_sheets(page)
            page.get_by_text(MINE[:30]).first.click(); sheet = page.locator('.sheet'); sheet.wait_for(); page.wait_for_timeout(600)
            learn = sheet.locator('.learn'); learn.wait_for(); learn.scroll_into_view_if_needed()
            assert 'Keep posts short?' in learn.inner_text(), learn.inner_text()
            learn.get_by_label('Leave out emoji').check()
            shot(page, f'5-learn-{tag}', learn)
            learn.get_by_role('button', name='Keep these 2').click(); page.wait_for_timeout(400)
            assert ('learn', ('shorter', 'no_emoji')) in CALLS, CALLS
            assert sheet.locator('.learn').count() == 0
            sheet.get_by_role('button', name="Doesn't sound like us").click()
            sheet.get_by_role('button', name='Too much hype').click(); sheet.get_by_role('button', name='Too long').click()
            sheet.get_by_role('button', name="Doesn't sound like us").count()
            box = sheet.get_by_text("What's off?").locator('xpath=..'); box.scroll_into_view_if_needed()
            shot(page, f'6-not-like-us-{tag}', box)
            sheet.get_by_role('button', name='Tell urPost').click(); page.wait_for_timeout(300)
            assert ('nope', ('hype', 'long')) in CALLS, CALLS
            assert wide()

            # ---- Studio thumbnails: schedule, tags, used on, next service ----
            nav(page, 'Studio')
            grid = page.locator('.thumb-grid'); grid.wait_for()
            assert 'Sunday service' in grid.inner_text() and 'Used once' in grid.inner_text()
            assert page.get_by_role('button', name='Every schedule').count() == 1
            shot(page, f'7-thumbnails-{tag}')
            page.get_by_role('button', name='Faith that works').first.click(); sheet = page.locator('.sheet'); sheet.wait_for(); page.wait_for_timeout(300)
            assert 'Aired' in sheet.inner_text() and 'Use as it is on the next service' in sheet.inner_text()
            sheet.get_by_label('Add a tag').fill('Sunday'); sheet.get_by_label('Add a tag').press('Enter'); page.wait_for_timeout(300)
            assert ('tag', {'tags': ['Faith over fear', 'blue', 'Sunday']}) in CALLS, CALLS
            shot(page, f'8-thumbnail-sheet-{tag}')
            sheet.get_by_role('button', name='Use as it is on the next service').click(); page.wait_for_timeout(500)
            assert ('covers', 1, 77) in CALLS, CALLS

            # ---- the designer: words list, readable text, other layouts, AI background ----
            close_sheets(page)
            page.get_by_role('button', name='Faith that works').first.click(); page.locator('.sheet').wait_for()
            page.locator('.sheet').get_by_role('button', name='Edit thumbnail').click()
            studio = page.locator('.studio[role="dialog"]'); studio.wait_for(); page.wait_for_timeout(1500)
            assert studio.get_by_label('Words: ', exact=False).count() == 3
            note = studio.get_by_text('hard to read', exact=False); note.wait_for()
            studio.get_by_role('button', name='Try another layout').click(); page.wait_for_timeout(1500)
            assert studio.locator('.layout-pick').count() == 4
            studio.locator('.layout-strip').scroll_into_view_if_needed()
            shot(page, f'9-designer-panel-{tag}')
            studio.get_by_role('button', name='Make readable').click(); page.wait_for_timeout(300)
            assert studio.get_by_text('hard to read', exact=False).count() == 0
            studio.locator('.layout-pick').first.click(); page.wait_for_timeout(800)
            studio.get_by_role('button', name='Make a background with AI').click(); page.wait_for_timeout(300)
            studio.get_by_placeholder('e.g. sunrise', exact=False).scroll_into_view_if_needed()
            shot(page, f'10-designer-new-layout-{tag}')
            assert wide()
            assert not errs, errs
            ctx.close()
        browser.close()
    print('ok')
finally:
    srv.terminate()
