"""Alerts: the team hears about drops, recoveries, failed starts and decisions, once each, on Telegram and email.

Telegram is faked with httpx.MockTransport and email with a stand-in SMTP class; nothing leaves the test."""

import json
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import add_person, needs_ffmpeg, schedule_live, signed_in
from test_publishing import channel, prov, run, scheduled  # noqa: F401  (prov is a fixture)
from test_reliability import Scripted as LiveScripted, fast, run_to_end, setup  # noqa: F401  (fast is a fixture)
from urpostcore import alerts
from urpostcore.models import Alert, now as utcnow
from urpostcore.platforms import http

TOKEN = "123456:SECRET-bot-token"


class FakeTelegram:
    def __init__(self, status: int = 200, updates: list | None = None):
        self.sent: list[dict] = []
        self.status = status
        self.updates = updates or []

    def handle(self, req: httpx.Request) -> httpx.Response:
        assert req.url.host == "api.telegram.org"
        if req.url.path.endswith("/getUpdates"):
            return httpx.Response(200, json={"ok": True, "result": self.updates})
        self.sent.append(json.loads(req.content))
        if self.status != 200:
            return httpx.Response(self.status, json={"ok": False, "description": "Bad Request: chat not found"})
        return httpx.Response(200, json={"ok": True})

    def texts(self) -> list[str]:
        return [m["text"] for m in self.sent]


@pytest.fixture
def tg():
    fake = FakeTelegram()
    http.set_transport(httpx.MockTransport(fake.handle))
    yield fake
    http.set_transport(None)


class FakeSMTP:
    sent: list = []
    logins: list = []

    def __init__(self, host, port, timeout=None, **_):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, **_):
        pass

    def login(self, user, password):
        FakeSMTP.logins.append((user, password))

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.sent, FakeSMTP.logins = [], []
    monkeypatch.setattr(alerts.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def telegram_on(c: TestClient, **kinds):
    r = c.put("/api/alerts/settings", json={"kinds": kinds, "telegram": {"enabled": True, "chat_id": "-100200", "token": TOKEN}})
    assert r.status_code == 200, r.text
    return r.json()


def start_alerts(app):
    """The first pass starts the cursor at now, so earlier history is never replayed."""
    assert app.state.alerter.pass_once() == []


def titles(app) -> list[str]:
    with app.state.session_factory() as db:
        return [a.title for a in db.query(Alert).order_by(Alert.id)]


# ---- Wording ---------------------------------------------------------------------------------------------

def test_every_broadcast_alert_has_words_and_the_samples_use_the_real_wording():
    got = alerts.samples()
    assert [t for t, _ in got] == [
        "Stream dropped on YouTube: Sunday Service", "Back on air on YouTube: Sunday Service",
        "Couldn't start on Facebook Page: Sunday Service", "Not on air on Facebook Page: Sunday Service",
        "Pre-flight problem (15 minutes before): Sunday Service", "Needs a decision: Sunday Service",
        "Needs a decision: Sunday Service"]
    assert all(b for _, b in got)
    kind, title, _ = alerts.describe("broadcast.destination", {"status": "dropped", "channel": "YouTube"}, "Sunday")
    assert (kind, title) == ("problem", "Stream dropped on YouTube: Sunday")
    assert alerts.describe("broadcast.destination", {"status": "back", "channel": "YouTube"}, "Sunday")[0] == "problem"  # recoveries reach whoever heard about the drop
    assert alerts.describe("broadcast.status", {"status": "live"}, "Sunday")[0] == "update"
    assert alerts.describe("broadcast.status", {"status": "starting"}, "Sunday") is None
    assert alerts.describe("broadcast.status", {"status": "completed", "closed_by": 1}, "Sunday") is None  # a person did it
    fin = alerts.describe("broadcast.status", {"status": "completed"}, "Sunday",
                          receipt={"destinations": {"YouTube": {"status": "interrupted", "summary": "Off air for 0:01:10"}}})
    assert fin[:2] == ("problem", "Finished with problems: Sunday") and "Off air for 0:01:10" in fin[2]
    assert alerts.describe("broadcast.checks", {"stage": "day", "ok": True}, "Sunday") is None  # only the hour-before pass says "ready"


# ---- Settings --------------------------------------------------------------------------------------------

def test_settings_never_show_the_token_or_password_and_blank_keeps_them(owner, app):
    out = telegram_on(owner)
    assert out["telegram"]["has_token"] and out["telegram"]["ready"] and TOKEN not in json.dumps(out)
    r = owner.put("/api/alerts/settings", json={"telegram": {"enabled": True, "chat_id": "-100200"},
                                                 "email": {"enabled": True, "host": "smtp.example.org", "to": ["team@example.org"],
                                                           "user": "bot@example.org", "password": "mail-pass"}})
    body = r.json()
    assert body["telegram"]["has_token"] and body["email"]["has_password"] and body["email"]["ready"]
    assert "mail-pass" not in json.dumps(owner.get("/api/alerts/settings").json())
    r = owner.put("/api/alerts/settings", json={"telegram": {"enabled": True, "chat_id": "-100200", "token": ""}})
    assert r.json()["telegram"]["has_token"] is False and r.json()["telegram"]["ready"] is False  # "" removes it
    assert owner.put("/api/alerts/settings", json={"email": {"enabled": True, "to": ["not-an-address"]}}).status_code == 422


def test_only_owners_and_admins_change_where_alerts_go(owner, app):
    add_person(owner, "prod@example.org", "producer")
    prod = signed_in(app, "prod@example.org")
    assert prod.put("/api/alerts/settings", json={}).status_code == 403
    assert prod.post("/api/alerts/test", json={}).status_code == 403
    assert prod.get("/api/alerts").status_code == 200  # everyone can read what was sent


def test_a_test_alert_and_the_samples_reach_telegram_and_email(owner, tg, smtp):
    assert owner.post("/api/alerts/test", json={}).status_code == 409  # nothing set up yet
    owner.put("/api/alerts/settings", json={
        "telegram": {"enabled": True, "chat_id": "-100200", "token": TOKEN},
        "email": {"enabled": True, "host": "smtp.example.org", "to": ["team@example.org"], "user": "bot@example.org",
                  "password": "mail-pass", "sender": "urPost <bot@example.org>"}})
    r = owner.post("/api/alerts/test", json={})
    assert r.json()["results"] == {"telegram": "sent", "email": "sent"}
    assert tg.sent[0]["chat_id"] == "-100200" and tg.sent[0]["text"].startswith("Test alert from urPost")
    assert smtp.sent[0]["To"] == "team@example.org" and smtp.logins == [("bot@example.org", "mail-pass")]
    r = owner.post("/api/alerts/test", json={"samples": True, "outlet": "telegram"})
    assert r.json()["results"] == {"telegram": "sent"}
    text = tg.texts()[-1]
    assert "Stream dropped on YouTube: Sunday Service" in text and "Back on air" in text and "Needs a decision" in text


def test_a_failed_send_says_why_and_never_shows_the_token(owner):
    def boom(req):
        raise httpx.ConnectError(f"cannot reach {req.url}")
    http.set_transport(httpx.MockTransport(boom))
    try:
        telegram_on(owner)
        got = owner.post("/api/alerts/test", json={}).json()["results"]["telegram"]
    finally:
        http.set_transport(None)
    assert got.startswith("failed:") and TOKEN not in got and "•••" in got


def test_finding_the_telegram_chat_lists_who_messaged_the_bot(owner, tg):
    tg.updates = [{"message": {"chat": {"id": -100200, "title": "RORE Alerts", "type": "supergroup"}}},
                  {"message": {"chat": {"id": 42, "first_name": "Stephen", "type": "private"}}},
                  {"message": {"chat": {"id": 42, "first_name": "Stephen", "type": "private"}}}]
    r = owner.post("/api/alerts/telegram/chats", json={"token": TOKEN})
    assert r.json()["chats"] == [{"id": "-100200", "name": "RORE Alerts", "type": "supergroup"},
                                 {"id": "42", "name": "Stephen", "type": "private"}]
    assert owner.post("/api/alerts/telegram/chats", json={}).status_code == 409  # no token typed or saved


# ---- Real events become alerts, once each ------------------------------------------------------------------

def test_a_post_that_fails_raises_one_alert_and_a_sent_one_an_update(owner, app, prov, tg):
    telegram_on(owner)
    start_alerts(app)
    good, refused = channel(owner, "good"), channel(owner, "refused-1")
    _, eid = scheduled(owner, dest=[good, refused])
    run(app, eid)
    made = app.state.alerter.pass_once()
    assert sorted(titles(app)) == ["Not posted on refused-1: Sunday", "Posted on good: Sunday"]
    assert len(made) == 2 and len(tg.sent) == 2
    assert app.state.alerter.pass_once() == [] and len(tg.sent) == 2  # never twice
    rows = owner.get("/api/alerts").json()
    bad = next(a for a in rows if a["kind"] == "problem")
    assert bad["body"] == "Not allowed" and bad["entry_id"] == eid and bad["delivery"] == {"telegram": "sent"}


def test_a_kind_that_is_turned_off_is_not_sent(owner, app, prov, tg):
    telegram_on(owner, update=False)
    start_alerts(app)
    _, eid = scheduled(owner, dest=[channel(owner, "good")])
    run(app, eid)
    assert app.state.alerter.pass_once() == [] and tg.sent == []


def test_history_from_before_alerts_started_is_not_replayed(owner, app, prov, tg):
    telegram_on(owner)
    _, eid = scheduled(owner, dest=[channel(owner, "refused-1")])
    run(app, eid)
    start_alerts(app)
    assert app.state.alerter.pass_once() == [] and tg.sent == []


def test_work_waiting_for_an_addon_that_has_gone_quiet_raises_one_alert(owner, app, tg):
    from datetime import timedelta
    from urpostcore.models import AddonToken, Job
    telegram_on(owner)
    start_alerts(app)
    key = owner.post("/api/addons", json={"name": "Church PC", "scopes": ["jobs.work"], "kinds": ["transcribe"]}).json()
    old = utcnow() - timedelta(minutes=45)
    with app.state.session_factory() as db:
        org = db.query(AddonToken).first().org_id
        db.add(Job(org_id=org, kind="transcribe", subject={"media_id": 1}, created_at=old, updated_at=old))
        db.commit()
    made = app.state.alerter.pass_once()
    assert len(made) == 1 and titles(app) == ["Waiting on an add-on: transcripts"]
    assert app.state.alerter.pass_once() == []  # told once while it stays quiet
    # It checks in: no longer quiet. When it goes quiet again later, that is news again.
    with app.state.session_factory() as db:
        db.query(AddonToken).update({"last_used_at": utcnow()})
        db.commit()
    assert app.state.alerter.pass_once() == []
    with app.state.session_factory() as db:
        db.query(AddonToken).update({"last_used_at": utcnow() - timedelta(minutes=30)})
        db.commit()
    assert len(app.state.alerter.pass_once()) == 1
    assert key["id"]


def test_an_alert_left_unsent_by_a_restart_is_sent_if_recent_and_skipped_if_old(owner, app, tg):
    telegram_on(owner)
    org_id = owner.get("/api/auth/me").json()["org"]["id"]
    with app.state.session_factory() as db:
        db.add_all([Alert(org_id=org_id, kind="problem", title="Fresh", delivery={"pending": True}),
                    Alert(org_id=org_id, kind="problem", title="Old", delivery={"pending": True},
                          created_at=utcnow() - timedelta(hours=2))])
        db.commit()
    assert app.state.alerter.resend_unsent() == 1
    assert tg.texts() == ["Fresh"]
    rows = {a["title"]: a for a in owner.get("/api/alerts").json()}
    assert rows["Fresh"]["delivery"] == {"telegram": "sent"} and "skipped" in rows["Old"]["delivery"]


def test_the_link_opens_the_entry_when_the_public_address_is_set(owner, app, prov, tg):
    app.state.alerter.settings = app.state.settings.model_copy(update={"public_url": "https://core.example.org/"})
    telegram_on(owner)
    start_alerts(app)
    _, eid = scheduled(owner, dest=[channel(owner, "refused-1")])
    run(app, eid)
    app.state.alerter.pass_once()
    assert tg.texts()[0].endswith(f"https://core.example.org/?entry={eid}")


@needs_ffmpeg
def test_a_drop_and_its_recovery_and_the_finish_are_each_told_once(live, long_video, fast, tg):
    app = live.app
    telegram_on(live)
    start_alerts(app)
    entry = setup(live, long_video, LiveScripted(die_after=[3]))
    run_to_end(live, entry)
    app.state.alerter.pass_once()
    assert titles(app) == ["Live now: Midweek", "Stream dropped on Test channel: Midweek",
                           "Back on air on Test channel: Midweek", "Finished: Midweek"]
    assert "Reconnecting automatically" in tg.texts()[1] and "off air" in tg.texts()[2]
    assert app.state.alerter.pass_once() == []


@needs_ffmpeg
def test_a_destination_that_never_gets_on_air_and_a_missed_start_need_a_person(live, long_video, short_video, fast, tg):
    app = live.app
    telegram_on(live)
    start_alerts(app)
    run_to_end(live, setup(live, long_video, LiveScripted(targets=["dead:primary"])))
    app.state.alerter.pass_once()
    got = titles(app)
    assert "Stream dropped on Test channel: Midweek" in got and got[-1] == "Finished with problems: Midweek"
    ch = live.get("/api/channels").json()[0]["id"]
    entry = schedule_live(live, short_video, [ch], title="Sunday")
    bc = app.state.broadcaster
    at = datetime.fromisoformat(entry["scheduled_at"])
    bc.clock = lambda: at + timedelta(minutes=20)
    assert bc.tick()["missed"] == 1
    app.state.alerter.pass_once()
    assert titles(app)[-1] == "Needs a decision: Sunday" and "pick a new time" in tg.texts()[-1]
