"""Settings › Limits and status: meters (R2 bucket listed at most hourly, disk, YouTube units, AI caps), each part's
last sign of life, the 95% alert once per period, and who may read it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx

from urpostcore import comments, images, limits
from urpostcore.alerts import Alerter
from urpostcore.models import Alert, AuditEvent, ServerState

from conftest import add_person, signed_in

GB = 1024 ** 3


class FakeR2:
    """Answers ListObjectsV2 in two pages; counts listings."""

    def __init__(self, sizes: list[int], refuse: bool = False) -> None:
        self.sizes, self.refuse, self.lists = sizes, refuse, 0
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, req: httpx.Request) -> httpx.Response:
        if self.refuse:
            return httpx.Response(403)
        assert req.url.params.get("list-type") == "2"
        assert req.headers["authorization"].startswith("AWS4-HMAC-SHA256 ")
        self.lists += 1
        page = 1 if req.url.params.get("continuation-token") == "next" else 0
        half = len(self.sizes) // 2
        items = self.sizes[:half] if page == 0 else self.sizes[half:]
        body = "".join(f"<Contents><Key>k{i}</Key><Size>{s}</Size></Contents>" for i, s in enumerate(items))
        more = "<IsTruncated>true</IsTruncated><NextContinuationToken>next</NextContinuationToken>" if page == 0 else "<IsTruncated>false</IsTruncated>"
        xml = f'<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{body}{more}</ListBucketResult>'
        return httpx.Response(200, content=xml.encode())


def _r2(owner, app, fake):
    app.state.r2_transport = fake.transport
    r = owner.put("/api/streambox/r2", json={"account_id": "a" * 32, "bucket": "church-bucket", "key_id": "kid", "secret": "s3cret"})
    assert r.status_code == 200, r.text


def _meter(rep, key):
    return next(m for m in rep["meters"] if m["key"] == key)


def test_meters_r2_listed_hourly_and_levels(owner, app):
    fake = FakeR2([3 * GB, 3 * GB, 2 * GB, int(0.5 * GB)])  # 8.5 GB of 10 GB = 85%: amber
    _r2(owner, app, fake)
    rep = owner.get("/api/limits").json()
    assert _meter(rep, "r2")["measured"] is False  # the page itself never lists the bucket
    assert fake.lists == 0
    got = owner.post("/api/limits/r2/measure").json()
    assert got["ok"] and got["bytes"] == int(8.5 * GB) and fake.lists == 2
    r2m = _meter(owner.get("/api/limits").json(), "r2")
    assert r2m["pct"] == 85.0 and r2m["level"] == "near" and "4 files" in r2m["note"]
    sf, box, st = app.state.session_factory, app.state.box, app.state.settings
    with sf() as db:  # the hourly pass does nothing within the hour, and lists again after it
        limits.refresh_r2(st, db, box, 1, transport=fake.transport)
        assert fake.lists == 2
        limits.refresh_r2(st, db, box, 1, transport=fake.transport, at=datetime.now(timezone.utc) + timedelta(minutes=61))
        assert fake.lists == 4
        db.commit()
    rep = owner.get("/api/limits").json()
    assert {m["key"] for m in rep["meters"]} == {"r2", "disk", "youtube", "ai", "pictures"}
    assert "r2" in rep["near"]
    assert "s3cret" not in str(rep)


def test_r2_failure_keeps_last_size_and_says_why(owner, app):
    fake = FakeR2([GB])
    _r2(owner, app, fake)
    owner.post("/api/limits/r2/measure")
    fake.refuse = True
    got = owner.post("/api/limits/r2/measure").json()
    assert not got["ok"] and "refused" in got["error"]
    m = _meter(owner.get("/api/limits").json(), "r2")
    assert m["used"] == GB and m["error"]


def test_youtube_and_pictures_meters_alert_once_at_95(owner, app):
    sf, box, st = app.state.session_factory, app.state.box, app.state.settings
    with sf() as db:
        comments.add_units(db, 1, 2900)  # 96.7% of 3,000
        images.add_used(db, 1, 30)       # 50% of 60
        db.commit()
    rep = owner.get("/api/limits").json()
    yt = _meter(rep, "youtube")
    assert yt["level"] == "over" and yt["limit"] == 3000
    assert _meter(rep, "pictures")["level"] == "ok"
    with sf() as db:
        assert limits.check_alerts(st, db, box, 1) == ["youtube"]
        assert limits.check_alerts(st, db, box, 1) == []  # once a day
        tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
        db.commit()
    alerter = Alerter(st, sf, box)
    alerter.pass_once()  # sets the cursor
    with sf() as db:
        assert limits.check_alerts(st, db, box, 1, at=tomorrow) == ["youtube"]
        db.commit()
    alerter.pass_once()
    with sf() as db:
        a = db.query(Alert).order_by(Alert.id.desc()).first()
        assert a.title == "Nearly at the limit: YouTube units today" and "2,900 units of 3,000 units" in a.body
        assert db.query(AuditEvent).filter_by(action="limits.over").count() == 2


def test_storage_alert_rearms_after_dropping_below_80(owner, app):
    fake = FakeR2([5 * GB, 5 * GB])  # 100%
    _r2(owner, app, fake)
    owner.post("/api/limits/r2/measure")
    sf, box, st = app.state.session_factory, app.state.box, app.state.settings
    with sf() as db:
        assert limits.check_alerts(st, db, box, 1) == ["r2"]
        assert limits.check_alerts(st, db, box, 1) == []
        db.commit()
    fake.sizes = [GB, GB]
    owner.post("/api/limits/r2/measure")
    with sf() as db:
        assert limits.check_alerts(st, db, box, 1) == []
        assert db.get(ServerState, "limit_alert:1:r2") is None
        db.commit()
    fake.sizes = [5 * GB, 5 * GB]
    owner.post("/api/limits/r2/measure")
    with sf() as db:
        assert limits.check_alerts(st, db, box, 1) == ["r2"]


def _part(rep, key):
    return next(p for p in rep["parts"] if p["key"] == key)


def test_parts_status(owner, app):
    rep = owner.get("/api/limits").json()
    assert _part(rep, "player")["state"] == "off"
    assert _part(rep, "heartbeat")["state"] == "off"
    assert _part(rep, "streambox")["state"] == "off"
    assert _part(rep, "addons")["state"] == "off"
    assert _part(rep, "alerts")["state"] == "off"
    assert _part(rep, "backup")["state"] == "broken"  # never made one
    assert _part(rep, "offsite")["state"] == "off"
    # The heartbeat Worker and the website player mark when they last asked.
    token = owner.post("/api/heartbeat/token").json()["token"]
    assert owner.get("/api/heartbeat", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    owner.put("/api/player", json={"enabled": True, "slug": "rore"})
    assert owner.get("/api/public/live/rore").status_code == 200
    rep = owner.get("/api/limits").json()
    assert _part(rep, "heartbeat")["state"] == "ok" and _part(rep, "heartbeat")["last_at"]
    assert _part(rep, "player")["state"] == "ok"
    # A Worker that stopped asking is broken.
    sf = app.state.session_factory
    with sf() as db:
        db.get(ServerState, "seen:heartbeat").value = {"at": (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()}
        db.commit()
    rep = owner.get("/api/limits").json()
    assert _part(rep, "heartbeat")["state"] == "broken" and "heartbeat" in rep["broken"]
    # A channel whose login failed is broken; an add-on key on another computer is listed by name.
    ch = owner.post("/api/channels", json={"provider": "test", "name": "Test channel", "token": "t"}).json()
    with sf() as db:
        from urpostcore.models import Channel
        db.get(Channel, ch["id"]).status = "error"
        db.get(Channel, ch["id"]).last_error = "token expired"
        db.commit()
    owner.post("/api/addons", json={"name": "Church PC", "scopes": ["jobs.work", "media.read"], "kinds": ["transcribe"]})
    rep = owner.get("/api/limits").json()
    assert _part(rep, f"channel:{ch['id']}")["state"] == "broken"
    pc = next(p for p in rep["parts"] if p["label"] == "Church PC")
    assert pc["state"] == "quiet" and "another computer" in pc["detail"]
    # A backup now exists.
    from urpostcore.backup import backup_dir
    backup_dir(app.state.settings).mkdir(parents=True, exist_ok=True)
    (backup_dir(app.state.settings) / "core-20261202T000000000000Z.zip").write_bytes(b"zip")
    assert _part(owner.get("/api/limits").json(), "backup")["state"] == "ok"


def test_who_may_read(owner, app):
    add_person(owner, "mon@example.org", "monitor")
    add_person(owner, "prod@example.org", "producer")
    assert signed_in(app, "mon@example.org").get("/api/limits").status_code == 200
    assert signed_in(app, "mon@example.org").post("/api/limits/r2/measure").status_code == 403
    assert signed_in(app, "prod@example.org").get("/api/limits").status_code == 403
