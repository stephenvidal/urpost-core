"""Control room in a real browser against the built app (API faked): replying to a live comment on YouTube (names the
person, counts down 200 characters) and Facebook, an unclear answer that waits for a person to check the chat, and the
Reach card laid out like the destination cards (padded card under its own heading, no sideways scroll).
Run after `npm run build`:  python tests/test_live_reply.py [screenshot_dir]"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 17931
at = lambda m: (datetime.now(timezone.utc) + timedelta(minutes=m)).isoformat()
CHURCH = {'service_name': 'Sunday service', 'service_day': 6, 'service_time': '11:00', 'study_name': 'Study', 'study_day': 2, 'study_time': '19:00', 'speaker': 'Pastor Ana', 'default_privacy': 'public', 'saved': True}

D = lambda cid, name, prov, v, peak, behind: {'channel_id': cid, 'channel': name, 'provider': prov, 'status': 'live', 'phase': 'live', 'drops': 0, 'off_air_s': 0, 'behind_s': behind, 'watch_url': 'https://example.org',
                                              'error': None, 'outcome': None, 'summary': None, 'stale': False, 'can_stop': True, 'can_rejoin': False, 'viewers': v, 'peak_viewers': peak}
ROOM = {'id': 7, 'entry_id': 70, 'status': 'live', 'title': 'Walking in the Spirit', 'privacy': 'public', 'duration_s': 3600, 'position_s': 1460, 'ended': False, 'running': True, 'started_at': at(-25), 'ends_at': at(35),
        'reason': None, 'content_id': 3, 'destinations': [D(1, 'RORE YT', 'youtube', 14, 19, 4), D(2, 'RORE FB', 'facebook', 6, 8, 14)], 'log': [{'id': 1, 't': 2, 'text': 'On air on RORE YT and RORE FB', 'tone': 'ok'}], 'can_control': True}
ch = lambda cid, name, prov, now, peak, likes, com: {'channel_id': cid, 'channel': name, 'provider': prov, 'counted': True, 'live_now': now, 'peak_live': peak, 'views': None, 'likes': likes, 'comments': com, 'checked_at': at(-1), 'error': None, 'watch_url': None, 'next_read_at': None}
REACH = {'broadcast_id': 7, 'entry_id': 70, 'status': 'live', 'title': ROOM['title'], 'started_at': at(-25), 'ended_at': None, 'any': True, 'channels': [ch(1, 'RORE YT', 'youtube', 14, 19, 9, 5), ch(2, 'RORE FB', 'facebook', 6, 8, 4, 3)],
         'totals': {'live_now': 20, 'peak_live': 27, 'views': None, 'likes': 13, 'comments': 8, 'live_comments': 8, 'prayer': 1}}


def comments():
    c = lambda i, cid, name, prov, who, text, prayer=False, reply=None: {'id': i, 'channel_id': cid, 'channel': name, 'platform': prov, 'author': who, 'text': text, 'at': at(-i), 'prayer': prayer, 'prayer_sent': False, 'reply': reply}
    return [c(4, 1, 'RORE YT', 'youtube', 'Grace Moore', 'Good morning church! Watching from Ohio'),
            c(3, 2, 'RORE FB', 'facebook', 'Ken Lee', 'Amen, this word is for me today'),
            c(2, 1, 'RORE YT', 'youtube', '@tanya.rivers', 'Please pray for my mother, she has surgery Tuesday', True),
            c(1, 2, 'RORE FB', 'facebook', 'Joy Adams', 'Is there a replay later?', reply={'state': 'sent', 'text': 'Yes! The replay stays on the Page.', 'error': None, 'at': at(-1)})]


S = {'comments': comments(), 'fail_next': None}; CALLS = []


def handle(route, req):
    path, m = req.url.split('?')[0], req.method
    if path.endswith('/api/auth/me'):
        body = {'email': 'a@b.c', 'name': 'Ana', 'role': 'owner', 'org': {'id': 1, 'slug': 'o', 'name': 'Realms of Revelation Ecclesia', 'timezone': 'America/New_York', 'church': CHURCH},
                'permissions': ['content.write', 'content.approve', 'schedule.edit', 'library.write', 'library.settings', 'channels.manage', 'alerts.manage']}
    elif path.endswith('/api/live'): body = {'broadcast': ROOM}
    elif path.endswith('/api/live/comments'):
        body = {'on': True, 'prayer_chat_set': True, 'units_used': 520, 'units_cap': 3000, 'reply_units': 50, 'can_reply': True, 'comments': S['comments']}
    elif path.endswith('/reply') and m == 'POST':
        cid = int(path.split('/')[-2]); b = json.loads(req.post_data); CALLS.append((cid, b))
        c = next(x for x in S['comments'] if x['id'] == cid)
        sent = b['text'] if c['platform'] != 'youtube' else f"@{c['author'].lstrip('@')} {' '.join(b['text'].split())}"
        if S['fail_next']:
            S['fail_next'] = None
            c['reply'] = {'state': 'unknown', 'text': sent, 'error': "Youtube didn't say whether it posted (backend error). Check the chat before sending again.", 'at': None}
            return route.fulfill(status=502, content_type='application/json', body=json.dumps({'detail': c['reply']['error']}))
        c['reply'] = {'state': 'sent', 'text': sent, 'error': None, 'at': at(0)}; body = c
    elif '/api/reach/entry/' in path: body = REACH
    elif path.endswith(('/api/content', '/api/calendar', '/api/series', '/api/channels', '/api/library', '/api/alerts', '/api/bin', '/api/plans', '/api/designs', '/api/jobs')): body = []
    elif path.endswith('/api/getstarted'): body = {'steps': [], 'done': 0, 'total': 0}
    else: body = {'feeds': [], 'keys': [], 'missed': [], 'schedules': [], 'receiving': [], 'next': None, 'enabled': False, 'can_manage': False, 'broadcast': None, 'items': [], 'alerts': [], 'kinds': [], 'state': 'none', 'groups': []}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))


def shot(page, name, el=None, full=False):
    if SHOTS:
        page.wait_for_timeout(350)
        (el or page).screenshot(path=str(SHOTS / f'{name}.png'), **({'full_page': True} if full and el is None else {}))


srv = subprocess.Popen(['./node_modules/.bin/vite', 'preview', '--host', '127.0.0.1', '--port', str(PORT), '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen(f'http://127.0.0.1:{PORT}/', timeout=.3); break
        except Exception: time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        for name, vp, scheme in (('phone', {'width': 390, 'height': 844}, 'light'), ('phone', {'width': 390, 'height': 844}, 'dark'), ('desktop', {'width': 1280, 'height': 900}, 'light')):
            tag = f'{name}-{scheme}'
            S['comments'] = comments(); CALLS.clear()
            ctx = browser.new_context(viewport=vp, device_scale_factor=2, color_scheme=scheme)
            ctx.add_init_script("try { localStorage.setItem('tab', 'live') } catch (e) {}")
            page = ctx.new_page(); page.set_default_timeout(6000); page.route('**/api/**', handle)
            errs = []; page.on('pageerror', lambda e: errs.append(e.stack[:600]))
            page.goto(f'http://127.0.0.1:{PORT}/'); page.wait_for_timeout(1500)
            wide = lambda: page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')

            # ---- Reach: its own heading, a padded card like the destination cards, no grey tiles ----
            reach = page.locator('.lr-reach'); reach.wait_for(); reach.scroll_into_view_if_needed()
            dest = page.locator('.lr-dest').first
            pad = lambda el: el.evaluate('e => getComputedStyle(e).paddingLeft')
            assert pad(reach) == pad(dest) == '14px', (pad(reach), pad(dest))
            rb, db_ = reach.bounding_box(), dest.bounding_box()
            assert abs(rb['x'] - db_['x']) < 1, (rb, db_)  # same left edge as the cards above
            assert page.locator('section', has=reach).locator('.h-sec h2').inner_text() == 'Reach'
            assert reach.locator('.stats').count() == 0 and reach.locator('.list').count() == 0  # no tiles, no card in a card
            t = reach.inner_text(); assert '20' in t and 'watching now' in t and 'RORE FB' in t, t
            assert wide()
            shot(page, f'1-reach-{tag}', page.locator('section', has=reach).first)

            # ---- reply on YouTube: names the person, 200 characters with the @name ----
            yt = page.locator('.lr-cmt', has_text='Watching from Ohio')
            yt.get_by_role('button', name='Reply').click()
            box = yt.locator('textarea'); box.fill('Good morning Grace, welcome!')
            assert 'starting with @Grace Moore' in yt.inner_text()
            assert f"{200 - len('@Grace Moore Good morning Grace, welcome!')} left" in yt.inner_text()
            shot(page, f'2-writing-youtube-{tag}', yt)
            yt.get_by_role('button', name='Send reply').click(); page.wait_for_timeout(700)
            assert CALLS[-1] == (4, {'text': 'Good morning Grace, welcome!', 'checked': False})
            assert 'You replied on YouTube chat' in yt.inner_text() and '@Grace Moore Good morning Grace, welcome!' in yt.inner_text()

            # ---- reply on Facebook goes under the comment ----
            fb = page.locator('.lr-cmt', has_text='this word is for me')
            fb.get_by_role('button', name='Reply').click()
            assert 'under Ken Lee comment' in fb.inner_text() or "under Ken Lee" in fb.inner_text()
            fb.locator('textarea').fill('Amen, Ken! God bless you.')
            fb.get_by_role('button', name='Send reply').click(); page.wait_for_timeout(700)
            assert CALLS[-1] == (3, {'text': 'Amen, Ken! God bless you.', 'checked': False}) and 'You replied on Facebook' in fb.inner_text()

            # ---- an unclear answer: shown plainly, sent again only once the person says it isn't there ----
            S['fail_next'] = True
            pr = page.locator('.lr-cmt', has_text='surgery Tuesday')
            pr.get_by_role('button', name='Reply').click()
            pr.locator('textarea').fill('Praying for her with you.')
            pr.get_by_role('button', name='Send reply').click(); page.wait_for_timeout(800)
            assert 'may have gone out' in pr.inner_text() and 'Check the chat' in pr.inner_text()
            shot(page, f'3-unclear-{tag}', pr)
            pr.get_by_role('button', name="It isn't there, send it").click(); page.wait_for_timeout(700)
            assert CALLS[-1] == (2, {'text': 'Praying for her with you.', 'checked': True}), CALLS[-1]
            assert 'You replied' in pr.inner_text()
            assert wide()
            page.locator('.lr-comments').scroll_into_view_if_needed()
            shot(page, f'4-comments-{tag}', page.locator('section', has=page.locator('.lr-comments')).first)
            shot(page, f'5-room-{tag}', full=True)
            assert not errs, errs
            ctx.close()
        browser.close()
    print('live reply: ok')
finally:
    srv.terminate()
