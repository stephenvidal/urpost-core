"""Login expiry: Facebook's debug_token and Google's Testing-mode refresh tokens become "expires in N days" on a channel,
with one alert at 14 days and one at 3, started over by a reconnect. Fake platforms only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from urpostcore import logins
from urpostcore.alerts import Alerter
from urpostcore.models import Alert, AuditEvent, Channel
from urpostcore.platforms import http

NOW = datetime.now(timezone.utc)


class Fake:
    def __init__(self) -> None:
        self.fb = {"is_valid": True, "expires_at": 0, "data_access_expires_at": int((NOW + timedelta(days=40)).timestamp())}
        self.google = {"access_token": "a", "refresh_token_expires_in": 5 * 86400}
        self.google_status = 200
        self.asked: list[str] = []

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.asked.append(req.url.path)
        if req.url.path.endswith("/debug_token"):
            assert req.url.params["input_token"] == "page-token"
            self.app_token = req.url.params["access_token"]
            return httpx.Response(200, json={"data": self.fb})
        if req.url.host == "oauth2.googleapis.com":
            if self.google_status != 200:
                return httpx.Response(self.google_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json=self.google)
        return httpx.Response(404, json={"error": {"message": "not faked"}})


@pytest.fixture
def fake():
    f = Fake()
    http.set_transport(httpx.MockTransport(f.handle))
    yield f
    http.set_transport(None)


def _channel(app, provider: str, secrets: dict) -> int:
    with app.state.session_factory() as db:
        ch = Channel(org_id=1, provider=provider, name=f"RORE {provider}", external_id="123", status="connected",
                     sealed=app.state.box.seal(secrets))
        db.add(ch)
        db.commit()
        return ch.id


def test_facebook_data_access_window_shows_days(owner, app, fake):
    cid = _channel(app, "facebook", {"token": "page-token"})
    with app.state.session_factory() as db:
        assert logins.refresh(db, app.state.box, db.get(Channel, cid), NOW)
        db.commit()
    row = next(c for c in owner.get("/api/channels").json() if c["id"] == cid)
    assert row["login_expiry_kind"] == "data_access" and row["login_expires_in_days"] in (39, 40)
    assert fake.app_token == "page-token"  # no app saved: asked with the login itself
    # With the organization's Facebook app saved, the app token asks.
    owner.put("/api/connect/apps/facebook", json={"app_id": "55555", "app_secret": "appsecret"})
    with app.state.session_factory() as db:
        logins.refresh(db, app.state.box, db.get(Channel, cid), NOW)
    assert fake.app_token == "55555|appsecret"
    # A token that never expires and no data window: nothing to show.
    fake.fb = {"is_valid": True, "expires_at": 0, "data_access_expires_at": 0}
    with app.state.session_factory() as db:
        logins.refresh(db, app.state.box, db.get(Channel, cid), NOW)
        assert db.get(Channel, cid).login_expires_at is None


def test_google_testing_mode_and_revoked(owner, app, fake):
    cid = _channel(app, "youtube", {"client_id": "c", "client_secret": "s", "refresh_token": "r"})
    with app.state.session_factory() as db:
        ch = db.get(Channel, cid)
        logins.refresh(db, app.state.box, ch, NOW)
        assert ch.login_expiry_kind == "google_testing" and logins.days_left(ch, NOW) == 5
        fake.google = {"access_token": "a"}  # app published: no end date
        logins.refresh(db, app.state.box, ch, NOW)
        assert ch.login_expires_at is None
        fake.google_status = 400  # revoked
        logins.refresh(db, app.state.box, ch, NOW)
        assert logins.days_left(ch, NOW) == 0


def test_unanswerable_keeps_last_date(owner, app, fake):
    cid = _channel(app, "facebook", {"token": "page-token"})
    with app.state.session_factory() as db:
        ch = db.get(Channel, cid)
        logins.refresh(db, app.state.box, ch, NOW)
        known = ch.login_expires_at
        http.set_transport(httpx.MockTransport(lambda r: httpx.Response(500, json={"error": {"message": "busy"}})))
        assert logins.refresh(db, app.state.box, ch, NOW) is False
        assert ch.login_expires_at == known


def test_alerts_at_14_and_3_days_once_each_and_after_reconnect(owner, app, fake):
    cid = _channel(app, "facebook", {"token": "page-token"})
    sf, box = app.state.session_factory, app.state.box
    alerter = Alerter(app.state.settings, sf, box)
    alerter.pass_once()  # cursor
    fake.fb["data_access_expires_at"] = int((NOW + timedelta(days=13, hours=2)).timestamp())
    with sf() as db:
        logins.refresh(db, box, db.get(Channel, cid), NOW)
        assert logins.check_alerts(db, 1, NOW) == [cid]
        assert logins.check_alerts(db, 1, NOW + timedelta(days=5)) == []        # 8 days left: still the 14-day alert
        assert logins.check_alerts(db, 1, NOW + timedelta(days=10, hours=3)) == [cid]  # 3 days left
        assert logins.check_alerts(db, 1, NOW + timedelta(days=11)) == []
        db.commit()
    alerter.pass_once()
    with sf() as db:
        titles = [a.title for a in db.query(Alert).order_by(Alert.id)]
        assert titles == ["Login expires in 13 days: RORE facebook", "Login expires in 2 days: RORE facebook"], titles
        assert "Reconnect" in db.query(Alert).first().body
    # Reconnecting gives a new date, so the next approach alerts again.
    fake.fb["data_access_expires_at"] = int((NOW + timedelta(days=90)).timestamp())
    with sf() as db:
        logins.refresh(db, box, db.get(Channel, cid), NOW)
        assert logins.check_alerts(db, 1, NOW) == []
        assert logins.check_alerts(db, 1, NOW + timedelta(days=77)) == [cid]
        assert db.query(AuditEvent).filter_by(action="channel.expiring").count() == 3


def test_check_route_reads_expiry_and_new_login_clears_it(owner, app, fake):
    cid = _channel(app, "facebook", {"token": "page-token"})
    with app.state.session_factory() as db:
        logins.refresh(db, app.state.box, db.get(Channel, cid), NOW)
        db.commit()
    row = owner.patch(f"/api/channels/{cid}", json={"token": "a-new-page-token-1234567890"}).json()
    assert row["login_expires_at"] is None


def test_watcher_asks_once_a_day(owner, app, fake):
    _channel(app, "facebook", {"token": "page-token"})
    w = logins.LoginWatcher(app.state.session_factory, app.state.box)
    w.tick(NOW)
    w.tick(NOW + timedelta(hours=2))
    assert fake.asked.count("/v26.0/debug_token") == 1
    w.tick(NOW + timedelta(hours=25))
    assert fake.asked.count("/v26.0/debug_token") == 2
