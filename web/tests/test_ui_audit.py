"""The consistency audit (Stephen's rule, Dec 7 2026): every page, every tab and the common sheets, in a real browser
against a real seeded server, at 390 and 1280 wide, light and dark, at 100% and 140% text. It fails on:
  - the page or the page body scrolling sideways, or anything sticking out past the screen edge
  - the bottom bar not pinned to the bottom of the screen at phone width
  - a button, tab, chip or input that isn't one of the two control heights (2.75rem, 2.25rem), or a label cut off
  - a card whose padding isn't the card padding (18 px), unless it is a flush card holding rows (0)
  - a sheet that runs past the screen, scrolls sideways or cuts its content off instead of scrolling inside itself

Run after `npm run build` (needs ffmpeg and the server's uv environment):
    python tests/test_ui_audit.py [screenshot_dir]
With a screenshot directory it also saves every view at phone (light and dark) and desktop width."""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
CHROME = os.environ.get('CHROME') or '/opt/pw-browsers/chromium'
PORT = 18393
BASE = f'http://127.0.0.1:{PORT}'
QUICK = os.environ.get('AUDIT_QUICK', '')  # one pass (phone, light, at this text size or 100%) while fixing

# (name, page, tabs to click in order, sheet openers: buttons by name that open a sheet on that view)
VIEWS = [
    ('home', 'today', [], ['Plan B']),
    ('services-upcoming', 'services', ['Upcoming'], ['Schedule a service']),
    ('services-past', 'services', ['Past'], []),
    ('services-calendar', 'services', ['Calendar'], []),
    ('services-schedules', 'services', ['Schedules'], []),
    ('service-overview', 'service', ['Overview'], ['Review and approve']),
    ('service-what-airs', 'service', ['What airs'], []),
    ('service-words', 'service', ['Words and thumbnail'], []),
    ('service-go-live', 'service', ['Go live'], ['Change date or channels', 'Plan B: go live by hand']),
    ('service-after', 'service', ['After'], []),
    ('posts-board', 'content', ['Board'], ['New post', 'Make posts from a service']),
    ('posts-list', 'content', ['List'], []),
    ('studio-thumbnails', 'library', ['Thumbnails'], []),
    ('studio-templates', 'library', ['Templates'], []),
    ('studio-files', 'library', ['Files'], []),
    ('studio-brand-kit', 'library', ['Brand kit'], []),
    ('studio-brand-voice', 'library', ['Brand voice'], []),
    ('settings', 'settings', [], []),
    ('settings-account', 'account', [], []),
    ('settings-church', 'church', [], []),
    ('settings-team', 'people', [], []),
    ('settings-appearance', 'appearance', [], []),
    ('settings-channels', 'channels', [], []),
    ('settings-streambox', 'streambox', [], []),
    ('settings-alerts', 'alerts', [], []),
    ('settings-presets-schedules', 'presets', ['Schedules'], []),
    ('settings-presets-intro', 'presets', ['Intro and closing'], []),
    ('settings-presets-blackouts', 'presets', ['Blackouts'], []),
    ('settings-presets-cinematic', 'presets', ['Cinematic study'], []),
    ('settings-ai-writing', 'ai', ['Writing'], []),
    ('settings-ai-pictures', 'ai', ['Pictures'], []),
    ('settings-health-status', 'health', ['Status and limits'], []),
    ('settings-health-storage', 'health', ['Storage'], []),
    ('settings-health-backups', 'health', ['Backups'], []),
    ('settings-health-ready', 'health', ['Ready to go live'], []),
    ('settings-addons', 'addons', [], []),
    ('settings-shares', 'shares', [], []),
    ('settings-bin', 'bin', [], []),
    ('control-room', 'live', [], []),
]

AUDIT = r"""(scope) => {
  const P = []
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize)
  const H = [2.75 * rem, 2.25 * rem]
  const vw = document.documentElement.clientWidth, vh = window.innerHeight
  const name = (e) => {
    const t = (e.getAttribute('aria-label') || e.innerText || e.value || e.placeholder || e.className || e.tagName).toString().trim().replace(/\s+/g, ' ').slice(0, 40)
    return `${e.tagName.toLowerCase()}${e.classList.length ? '.' + [...e.classList].join('.') : ''} "${t}"`
  }
  const shown = (e) => { const r = e.getBoundingClientRect(); if (!r.width || !r.height) return false; const cs = getComputedStyle(e); return cs.visibility !== 'hidden' && cs.display !== 'none' }
  const root = scope ? document.querySelector(scope) : document
  if (!root) return ['nothing to check: ' + scope]
  if (!scope) {
    if (document.documentElement.scrollWidth > vw + 1) P.push(`the page scrolls sideways (${document.documentElement.scrollWidth} > ${vw})`)
    const main = document.getElementById('main')
    if (main && main.scrollWidth > main.clientWidth + 1) {
      const wide = [...main.querySelectorAll('*')].filter((e) => e.getBoundingClientRect().right > vw + 1 && ![...e.children].some((k) => k.getBoundingClientRect().right > vw + 1))
      P.push(`the page body scrolls sideways by ${main.scrollWidth - main.clientWidth}px (${wide.slice(0, 3).map(name).join('; ')})`)
    }
    if (vw < 960) {
      const n = document.querySelector('nav.nav'), r = n && n.getBoundingClientRect()
      if (!r || Math.abs(r.bottom - vh) > 1.5 || r.height < 40 || r.left > 1 || Math.abs(r.right - vw) > 1.5) P.push('the bottom bar is not pinned to the bottom of the screen')
    }
  }
  const skip = '.nav, .studio, .lightbox, .tpl-canvas, .designer'
  for (const e of root.querySelectorAll('.btn, .tabs button, .seg button, .icon-btn, .chip-btn, input.input, select, .select')) {
    if (!shown(e) || e.closest(skip)) continue
    const r = e.getBoundingClientRect()
    if (!H.some((x) => Math.abs(x - r.height) < 0.75)) P.push(`${name(e)} is ${r.height.toFixed(1)}px tall (allowed ${H.map((x) => x.toFixed(0)).join(' or ')})`)
    if (e.matches('.btn, .tabs button, .chip-btn') && e.scrollWidth > e.clientWidth + 1) P.push(`${name(e)}: its label is cut off`)
    if (r.right > vw + 1 || r.left < -1) P.push(`${name(e)} sticks out past the screen edge`)
  }
  for (const c of root.querySelectorAll('.card')) {
    if (!shown(c) || c.closest(skip)) continue
    const cs = getComputedStyle(c), pads = [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].map(parseFloat)
    const ok = pads.every((p) => Math.abs(p - 18) < 0.5) || (c.classList.contains('flush') && pads.every((p) => p === 0))
    if (!ok) P.push(`card ${name(c)} has padding ${pads.join('/')} (allowed 18, or 0 when flush)`)
    const r = c.getBoundingClientRect()
    if (r.right > vw + 1 || r.left < -1) P.push(`card ${name(c)} sticks out past the screen edge`)
  }
  for (const s of document.querySelectorAll('.sheet')) {
    const r = s.getBoundingClientRect(), cs = getComputedStyle(s)
    if (r.top < -1 || r.bottom > vh + 1 || r.right > vw + 1 || r.left < -1) P.push(`a sheet runs past the screen (${Math.round(r.top)}..${Math.round(r.bottom)} of ${vh})`)
    if (s.scrollWidth > s.clientWidth + 1) P.push(`a sheet scrolls sideways by ${s.scrollWidth - s.clientWidth}px`)
    if (s.scrollHeight > s.clientHeight + 1 && !/auto|scroll/.test(cs.overflowY)) P.push('a sheet cuts its content off instead of scrolling')
    const close = s.querySelector('.sheet-head .icon-btn')
    if (close) { const cr = close.getBoundingClientRect(); if (cr.top < r.top - 1 || cr.bottom > r.bottom + 1) P.push('a sheet\'s close button is off screen') }
  }
  return P
}"""


def wait_up(url, seconds=90):
    end = time.time() + seconds
    while time.time() < end:
        try: urllib.request.urlopen(url, timeout=.5); return
        except Exception: time.sleep(.3)
    raise SystemExit(f'server did not start at {url}')


def run_combo(args):
    """One look (width, light or dark, text size) in its own browser, signed in as its own admin."""
    n, (dev, vp, mode, size) = args
    problems: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        ctx = browser.new_context(viewport=vp, device_scale_factor=2 if SHOTS and size == 100 else 1)
        page = ctx.new_page(); page.set_default_timeout(6000)
        errs = []; page.on('pageerror', lambda e: errs.append(str(e)[:300]))
        who = 'owner@example.org' if n == 0 else f'audit{n}@example.org'
        assert page.request.post(BASE + '/api/auth/login', data={'email': who, 'password': 'correct horse battery'}).ok
        r = page.request.put(BASE + '/api/appearance/me', data={'mode': mode, 'text_size': size}); assert r.ok, (r.status, r.text()[:200])
        services = [c for c in page.request.get(BASE + '/api/content').json() if c['kind'] == 'broadcast' and c.get('media_id')]
        # the one on the calendar with an emergency hide and a change waiting (Phase 2), so What airs shows everything
        svc_id = next((c['id'] for c in services if page.request.get(f"{BASE}/api/services/{c['id']}").json().get('hides')),
                      next((c for c in services if (c.get('airs') or {}).get('state') == 'scheduled'), services[0])['id'])
        for view, tab, clicks, openers in VIEWS:
            where = f'{view} @ {dev} {mode} {size}%'
            page.goto(BASE + '/api/health')  # same origin, no app: set where the app opens, then open it fresh
            page.evaluate(f"localStorage.setItem('tab', '{tab}'); localStorage.setItem('service-id', '{svc_id}'); localStorage.setItem('getstarted-hidden:1', '1')")
            page.goto(f'{BASE}/?view={view}'); page.wait_for_selector('.page'); page.wait_for_timeout(700)
            try:
                for c in clicks:
                    page.get_by_role('tab', name=c, exact=True).click(); page.wait_for_timeout(450)
            except Exception as e:
                problems.append(f'{where}: could not open the tab ({str(e).splitlines()[0]})')
                continue
            problems += [f'{where}: {p}' for p in page.evaluate(AUDIT, None)]
            if SHOTS and size == 100 and (dev == 'phone' or mode == 'light'):
                shoot(page, SHOTS / f'{view}-{dev}-{mode}.png', vp)
            for opener in (['help'] + openers):  # the title's help sheet, then each named sheet on this view
                btn = page.locator('.page-head .help-btn').first if opener == 'help' else page.get_by_role('button', name=opener, exact=True).first
                if not btn.count() or not btn.is_visible(): continue
                btn.click(); page.wait_for_timeout(600)
                if page.locator('.sheet').count() == 0: continue
                problems += [f'{where} › {opener} sheet: {p}' for p in page.evaluate(AUDIT, '.layer')]
                if SHOTS and size == 100 and mode == 'light' and opener != 'help':
                    page.screenshot(path=str(SHOTS / f'{view}-sheet-{opener.split(":")[0].replace(" ", "-").lower()}-{dev}.png'))
                page.keyboard.press('Escape'); page.wait_for_timeout(300)
        problems += [f'{dev} {mode} {size}%: page error {e}' for e in errs]
        browser.close()
    return problems


def main():
    from multiprocessing import Pool
    data = Path('/tmp/urpost-audit')
    srv = subprocess.Popen(['uv', 'run', 'python', str(ROOT / 'tests' / 'seed_server.py'), str(PORT), str(data)], cwd=ROOT.parent / 'server',
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    combos = [('phone', {'width': 390, 'height': 844}, 'light', int(QUICK) if QUICK.isdigit() else 100)] if QUICK else [
        (n, vp, mode, size) for n, vp in (('phone', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 900}))
        for mode in ('light', 'dark') for size in (100, 140)]
    try:
        wait_up(BASE + '/api/health')
        if SHOTS: SHOTS.mkdir(parents=True, exist_ok=True)
        with Pool(min(4, len(combos))) as pool:
            problems = [p for got in pool.map(run_combo, list(enumerate(combos))) for p in got]
    finally:
        srv.terminate()
    if problems:
        print(f'{len(problems)} problems:')
        for p in problems: print(' -', p)
        sys.exit(1)
    print('ok')


def shoot(page, path, vp):
    """The whole page, not just the screen: the window grows to the page's height for the picture."""
    tall = page.evaluate("(() => { const m = document.getElementById('main'); return m.scrollHeight + (window.innerHeight - m.clientHeight) })()")
    page.set_viewport_size({'width': vp['width'], 'height': min(max(vp['height'], tall), 7000)})
    page.wait_for_timeout(250)
    page.screenshot(path=str(path))
    page.set_viewport_size(vp)


if __name__ == '__main__':
    main()
