"""Control room in a real browser against the built app (API faked): when the comment reader can't read a channel, the
Live comments card says which channel and why, instead of looking like a quiet chat (Dec 7 2026 staging run).
Run after `npm run build`:  python tests/test_comment_reader.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17937
at = lambda m: (datetime.now(timezone.utc) + timedelta(minutes=m)).isoformat()
CHURCH = {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': 'Pastor Ana', 'default_privacy': 'public', 'saved': True}

D = lambda cid, name, prov, v, peak, behind: {'channel_id': cid, 'channel': name, 'provider': prov, 'status': 'live', 'phase': 'live', 'drops': 0, 'off_air_s': 0, 'behind_s': behind, 'watch_url': 'https://example.org',
                                              'error': None, 'outcome': None, 'summary': None, 'stale': False, 'can_stop': True, 'can_rejoin': False, 'viewers': v, 'peak_viewers': peak}
ROOM = {'id': 7, 'entry_id': 70, 'status': 'live', 'title': 'Walking in the Spirit', 'privacy': 'public', 'duration_s': 3600, 'position_s': 1460, 'ended': False, 'running': True, 'started_at': at(-25), 'ends_at': at(35),
        'reason': None, 'content_id': 3, 'destinations': [D(1, 'RORE YT', 'youtube', 14, 19, 4), D(2, 'RORE FB', 'facebook', 6, 8, 14)], 'log': [{'id': 1, 't': 2, 'text': 'On air on RORE YT and RORE FB', 'tone': 'ok'}], 'can_control': True}
ch = lambda cid, name, prov, now, peak, likes, com: {'channel_id': cid, 'channel': name, 'provider': prov, 'counted': True, 'live_now': now, 'peak_live': peak, 'views': None, 'likes': likes, 'comments': com, 'checked_at': at(-1), 'error': None, 'watch_url': None, 'next_read_at': None}
REACH = {'broadcast_id': 7, 'entry_id': 70, 'status': 'live', 'title': ROOM['title'], 'started_at': at(-25), 'ended_at': None, 'any': True, 'channels': [ch(1, 'RORE YT', 'youtube', 14, 19, 9, 5), ch(2, 'RORE FB', 'facebook', 6, 8, 4, 3)],
         'totals': {'live_now': 20, 'peak_live': 27, 'views': None, 'likes': 13, 'comments': 8, 'live_comments': 8, 'prayer': 1}}


READERS = [{'destination_id': 1, 'channel': 'RORE YT', 'platform': 'youtube', 'ok': False, 'detail': 'Waiting for YouTube to open the live chat.', 'at': at(0)},
           {'destination_id': 2, 'channel': 'RORE FB', 'platform': 'facebook', 'ok': True, 'detail': 'Reading.', 'at': at(0)}]
S = {'readers': READERS}


def handle(route, req):
    path = req.url.split('?')[0]
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Realms of Revelation Ecclesia', 'timezone': 'America/New_York', 'church': CHURCH},
                'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'library.settings', 'channels.manage', 'alerts.manage']}
    elif path.endswith('/api/live'): body = {'broadcast': ROOM}
    elif path.endswith('/api/live/comments'):
        body = {'on': True, 'prayer_chat_set': True, 'units_used': 1, 'units_cap': 3000, 'reply_units': 50, 'can_reply': True, 'comments': [], 'readers': S['readers']}
    elif '/api/reach/entry/' in path: body = REACH
    elif path.endswith(('/api/content', '/api/calendar', '/api/series', '/api/channels', '/api/library', '/api/alerts', '/api/bin', '/api/plans', '/api/designs', '/api/jobs')): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': [], 'kinds': [], 'state': 'none', 'groups': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 900}, 'light')):
            S['readers'] = READERS
            ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
            ctx.add_init_script("try { localStorage.setItem('tab', 'live') } catch (e) {}")
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
            errs = []; page.on('pageerror', lambda e: errs.append(e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1500)
            card = page.locator('.lr-comments'); card.wait_for(); card.scroll_into_view_if_needed()
            notes = card.locator('.notice')
            assert notes.count() == 1, notes.count()  # only the channel that isn't reading
            assert notes.first.inner_text().strip() == 'RORE YT: Waiting for YouTube to open the live chat.', notes.first.inner_text()
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            if SHOTS:
                page.wait_for_timeout(350)
                page.locator('section', has=card).first.screenshot(path=str(SHOTS / f'comment-reader-{name}-{scheme}.png'))
            S['readers'] = [dict(r, ok=True, detail='Reading.') for r in READERS]
            page.wait_for_timeout(6500)  # the card reloads every 6 s on air
            assert card.locator('.notice').count() == 0
            assert not errs, errs
            ctx.close()
        browser.close()
    print('comment reader: ok')
finally:
    srv.terminate()
