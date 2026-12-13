"""Isolated browser test; no application API or external service is contacted."""
import os, subprocess, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROME = os.environ.get('CHROME') or os.path.expanduser('~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome')
p = subprocess.Popen(['./node_modules/.bin/vite', '--host', '127.0.0.1', '--port', '17892', '--strictPort'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            urllib.request.urlopen('http://127.0.0.1:17892/tests/cover-picker.html', timeout=.3)
            break
        except Exception:
            time.sleep(.1)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        page.route('**/api/**', lambda route: route.abort())
        page.goto('http://127.0.0.1:17892/tests/cover-picker.html')
        page.get_by_role('button', name='First').click(timeout=5000)
        assert page.get_by_test_id('writes').inner_text() == '', 'selecting must not write'
        page.keyboard.press('Escape')
        assert page.get_by_test_id('writes').inner_text() == '', 'Escape must not write'
        page.get_by_role('button', name='Open picker').click()
        page.get_by_role('button', name='Second').click()
        page.get_by_role('button', name='Cancel').click()
        assert page.get_by_test_id('writes').inner_text() == '', 'Cancel must not write'
        page.get_by_role('button', name='Open picker').click()
        page.get_by_role('button', name='First').click()
        page.get_by_role('button', name='Use image').click()
        assert page.get_by_test_id('writes').inner_text() == '1', 'Use image must attach exactly once'
        browser.close()
    print('PASS: selection, Escape, cancel and explicit use')
finally:
    p.terminate()
    p.wait(timeout=10)
