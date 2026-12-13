"""Exercise mixed receipts against a real local server with synthetic destinations and external publishing off."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect
from test_ui_audit import AUDIT, CHROME, wait_up

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT.parent / "server"
PORT = 18605
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def check(browser, width, mode, size, exercise):
    page = browser.new_page(viewport={"width": width, "height": 880}, device_scale_factor=1)
    page.set_default_timeout(10000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    req = page.request
    assert req.post(BASE + "/api/auth/login", data={"email": "owner@example.org", "password": "correct horse battery"}).ok
    assert req.put(BASE + "/api/appearance/me", data={"mode": mode, "text_size": size}).ok
    page.goto(BASE + "/api/health")
    page.evaluate("localStorage.setItem('getstarted-hidden:1','1'); localStorage.setItem('tab','today')")
    page.goto(BASE)

    def audit(name, sheet=False):
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        problems = page.evaluate(AUDIT, ".layer" if sheet else None)
        assert not problems and not errors, (width, mode, size, name, problems, errors)
        if SHOTS and size == 100:
            page.screenshot(path=str(SHOTS / f"{name}-{width}-{mode}.png"))

    hero = page.locator(".hero")
    expect(hero).to_contain_text("Revision 1 is scheduled. Revision 3 is waiting for approval.")
    expect(hero).not_to_contain_text("Pending title")
    expect(page.locator("main")).not_to_contain_text("Not ready to air")
    expect(page.locator("main")).to_contain_text("1 sent · 1 to verify")
    audit("home")
    page.locator("nav.nav").get_by_role("button", name="Posts").first.click()
    group = page.get_by_role("region", name="Delivery checks")
    expect(group).to_contain_text("Held")
    expect(group).to_contain_text("Failed")
    expect(group).to_contain_text("1 sent · 1 to verify")
    expect(page.get_by_role("region", name="Ready to schedule")).to_contain_text("A different edition")
    expect(page.get_by_role("region", name="Sent")).not_to_contain_text("Saturday reminder")
    audit("delivery")
    page.get_by_role("tab", name="List").click()
    expect(page.locator("main")).to_contain_text("1 sent · 1 to verify")
    page.get_by_role("tab", name="Board").click()
    group.get_by_role("button", name="Check channels").click()
    sheet = page.locator(".sheet")
    expect(sheet).to_contain_text("1 sent · 1 to verify")
    expect(sheet.get_by_role("button", name="It was posted")).to_have_count(1)
    expect(sheet.get_by_role("button", name="Retry this channel")).to_have_count(0)
    audit("receipt", True)
    sheet.get_by_role("button", name="It was missing").click()
    expect(sheet).to_contain_text("Sending again could create a duplicate")
    expect(sheet.get_by_role("button", name="Retry this channel")).to_have_count(1)
    audit("confirm-retry", True)
    sheet.get_by_role("button", name="Cancel", exact=True).first.click()
    if exercise:
        sheet.get_by_role("button", name="It was posted").click()
        expect(sheet).to_contain_text("2 sent")
        rows = req.get(BASE + "/api/calendar").json()
        entry = next(e for e in rows if e["content_id"] == 4)
        assert entry["status"] == "published"
        assert [d["attempts"] for d in entry["deliveries"]] == [1, 1]
    assert not errors, errors
    page.close()
    print(f"OK mixed delivery {width} {mode} {size}%", flush=True)


def main():
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen([str(SERVER / ".venv/bin/python"), str(ROOT / "tests/seed_server.py"),
                                 str(PORT), str(Path(tmp) / "seed"), "--receipts"], cwd=SERVER)
        try:
            wait_up(BASE + "/api/health")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, headless=True)
                for width in (390, 1280):
                    for mode in ("light", "dark"):
                        for size in (100, 140):
                            check(browser, width, mode, size, (width, mode, size) == (1280, "dark", 140))
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=20)


if __name__ == "__main__":
    main()
