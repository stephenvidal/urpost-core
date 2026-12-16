"""Run after npm run build and uv sync. Uses a disposable demonstration church only."""
import os
from pathlib import Path
import socket
import subprocess
import tempfile

from playwright.sync_api import expect, sync_playwright
from test_ui_audit import CHROME, wait_up

ROOT = Path(__file__).resolve().parents[2]


def button(page, label):
    return page.get_by_role("button", name=label, exact=True).first


def dates(phone, desktop):
    def open_form(page):
        button(page, "Services").click()
        page.get_by_text("Schedules", exact=True).first.click()
        button(page, "Plan several dates").click()
        return page.get_by_role("dialog").last

    form = open_form(phone)
    form.get_by_text("Suggest a series with AI", exact=True).click()
    form.get_by_role("textbox", name="Theme").fill("Making a place for others")
    button(form, "Suggest topics").click()
    form.get_by_role("button", name="Use suggestion").nth(1).click()
    values = {"Title": "The courage to listen", "Description": "What does it mean to make space for each other?",
              "Guest speaker": "Jordan Ellis"}
    for name, value in values.items():
        form.get_by_role("textbox", name=name, exact=True).first.fill(value)
    button(form, "Review 2 dates").click()
    button(form, "Save 2 dates").click()
    form.wait_for(state="hidden")
    desktop.reload()
    saved = open_form(desktop)
    for name, value in values.items():
        expect(saved.get_by_role("textbox", name=name, exact=True).first).to_have_value(value)
    expect(saved.get_by_role("textbox", name="Title", exact=True).nth(1)).to_have_value("A wider invitation")


def week(desktop, phone):
    def open_week(page):
        button(page, "Create").click()
        page.get_by_role("button", name="Weekly studio").first.click()
        page.get_by_role("button", name="A Place at the Table").first.click()
        page.get_by_text("Source recording", exact=True).wait_for()

    open_week(desktop)
    button(desktop, "Find moments").click()
    button(desktop, "Skip this moment").wait_for()
    button(desktop, "Prepare 2 drafts").click()
    button(desktop, "Review revision 1").wait_for()
    open_week(phone)
    phone.get_by_text("Review & schedule", exact=False).first.click()
    button(phone, "Review revision 1").click()
    button(phone, "Approve").click()
    phone.get_by_text("Include in schedule", exact=True).first.click()
    phone.get_by_text("YouTube · Sample", exact=True).first.click()
    button(phone, "Review selected dates").click()
    button(phone, "Schedule 1 approved post").click()
    expect(phone.get_by_text("Preview & manage", exact=True)).to_have_count(1)
    expect(phone.get_by_role("button", name="Review revision 1")).to_have_count(1)


def design_and_plan(page):
    button(page, "Create").click()
    page.get_by_role("button", name="Design a thumbnail").first.click()
    button(page, "New template").click()
    page.get_by_placeholder("For example: Sunday bold").fill("A place at the table")
    page.get_by_text("AI Design Studio", exact=True).first.click()
    page.get_by_label("Design direction").fill("Bold and readable")
    button(page, "Suggest layouts").click()
    expect(page.get_by_role("button", name="Use layout")).to_have_count(3)
    button(page, "Refine").click()
    page.get_by_label("Design direction").fill("Smaller letters")
    button(page, "Refine layout").click()
    expect(button(page, "Refine layout")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    button(page, "Use layout").click()
    page.locator(".studio-start").wait_for(state="hidden")
    page.reload()
    button(page, "Create").click()
    page.get_by_role("button", name="Weekly studio").first.click()
    page.get_by_role("button", name="A Place at the Table").first.click()
    page.locator("#prepare-week summary").click()
    button(page, "Deeper study").click()
    button(page, "Remove").click()
    page.get_by_role("button", name="Create 4 drafts for review").click()
    button(page, "Review revision 1").wait_for()


def review_prompt(page):
    requests = []
    page.on("request", lambda req: requests.append(req.url) if req.url.endswith(("/enhance", "/generate")) else None)
    button(page, "Create").click()
    button(page, "Files").click()
    button(page, "Make a picture").click()
    box = page.get_by_role("textbox", name="Image prompt", exact=True)
    expect(box).to_have_value("")
    original = "Two blue cups, side by side.\nShow both handles."
    box.fill(original)
    button(page, "Enhance prompt").click()
    button(page, "Decline").click()
    expect(box).to_have_value(original)
    button(page, "Enhance prompt").click()
    button(page, "Accept").wait_for()
    assert box.input_value() != original
    edited = "Two blue cups, both handles facing right."
    box.fill(edited)
    button(page, "Accept").click()
    expect(box).to_have_value(edited)
    page.get_by_text("Preview exact prompt", exact=True).click()
    assert page.locator(".picture-prompt-text").inner_text() == edited + "\n\nNo text, letters, numbers, logos or watermarks."
    assert len(requests) == 2 and all(url.endswith("/enhance") for url in requests)


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="urpost-demo-") as tmp:
        process = subprocess.Popen([".venv/bin/python", str(ROOT / "web/tests/demo_server.py"), str(port), tmp],
                                   cwd=ROOT / "server")
        try:
            wait_up(url + "/api/health")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None)
                errors = []

                def page(width, role):
                    p = browser.new_page(viewport={"width": width, "height": 844 if width == 390 else 960},
                                         is_mobile=width == 390, has_touch=width == 390)
                    p.on("pageerror", lambda error: errors.append(str(error)))
                    p.set_default_timeout(10000)
                    p.goto(url + "/_demo/" + role)
                    return p

                dates(page(390, "producer"), page(1440, "owner"))
                week(page(1440, "owner"), page(390, "owner"))
                review_prompt(page(390, "owner"))
                design_and_plan(page(390, "owner"))
                assert not errors, errors
                browser.close()
                print("Passed phone-to-desktop planning, selective scheduling and prompt review.")
        finally:
            process.terminate()
            process.wait(timeout=15)


if __name__ == "__main__":
    main()
