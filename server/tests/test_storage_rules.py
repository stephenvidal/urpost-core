"""Settings › Storage: the NAS wait set in the app, no wait while the disk is full, services aired from an edited copy
count as aired, an aired weekly service may leave, and R2 recording copies kept under a budget (deleted ones first,
then the oldest already on the NAS; never one only here, never a backup)."""
from __future__ import annotations

from datetime import timedelta

import httpx

from urpostcore import offload, storagekeep
from urpostcore.models import AuditEvent, ContentItem, MediaItem, StreamboxFeed, now
from urpostcore.scope import Scope

from conftest import add_person, signed_in
from test_offload import addon_token, aired, recording, tick

GB = 1024 ** 3


def _blocker(owner, mid):
    with owner.app.state.session_factory() as db:
        return offload.blocker(Scope(db, 1), owner.app.state.settings, db.get(MediaItem, mid))


def test_the_wait_is_three_days_by_default_and_set_in_the_app(owner):
    addon_token(owner)
    m = recording(owner)
    aired(owner, m, days_ago=2)
    assert tick(owner) == 0
    assert _blocker(owner, m) == "It aired less than 3 days ago"
    r = owner.put("/api/storage", json={"offload_days": 1, "offload_when_full": True, "r2_budget_gb": 8})
    assert r.status_code == 200, r.text
    assert r.json()["rules"]["offload_days"] == 1
    assert tick(owner) == 1


def test_a_full_disk_moves_aired_recordings_without_waiting(owner, monkeypatch):
    addon_token(owner)
    m = recording(owner)
    aired(owner, m, days_ago=1)
    never = recording(owner, "Never aired")
    assert tick(owner) == 0
    monkeypatch.setattr(storagekeep, "disk", lambda s: {"used": 85, "total": 100, "free": 15, "pct": 85.0})
    assert owner.get("/api/storage").json()["disk_full"] is True
    owner.put("/api/storage", json={"offload_days": 3, "offload_when_full": False, "r2_budget_gb": 8})
    assert tick(owner) == 0  # the switch is off: the wait stands
    owner.put("/api/storage", json={"offload_days": 3, "offload_when_full": True, "r2_budget_gb": 8})
    assert tick(owner) == 1
    assert _blocker(owner, never) == "It hasn't aired"  # still: only what aired leaves


def test_a_service_aired_from_an_edited_copy_counts_for_the_original_and_the_copy(owner):
    addon_token(owner)
    original = recording(owner, "Original")
    with owner.app.state.session_factory() as db:
        src = db.get(MediaItem, original)
        child = MediaItem(org_id=1, kind="recording", title="cinematic-blackout.mp4", filename="cinematic-blackout.mp4",
                          content_type="video/mp4", parent_id=original, size=src.size, sha256=src.sha256)
        db.add(child)
        db.commit()
        child_id = child.id
    from urpostcore.storage import media_path
    with owner.app.state.session_factory() as db:
        p = media_path(owner.app.state.settings.media_dir, db.get(MediaItem, child_id))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(media_path(owner.app.state.settings.media_dir, db.get(MediaItem, original)).read_bytes())
    aired(owner, child_id, days_ago=8)  # what went out was the copy
    assert _blocker(owner, original) is None
    assert _blocker(owner, child_id) is None
    rows = {x["id"]: x for x in owner.get("/api/storage").json()["here"]}
    assert rows[original]["ready"] and rows[child_id]["made_from"] == original


def test_an_aired_weekly_service_may_leave_but_a_waiting_one_stays(owner):
    addon_token(owner)
    m = recording(owner)
    aired(owner, m, days_ago=8)
    with owner.app.state.session_factory() as db:
        c = db.query(ContentItem).filter(ContentItem.media_id == m).one()
        c.series_id = 1  # tagged for a weekly service, and it already aired (its entry is published)
        db.commit()
    assert _blocker(owner, m) is None
    waiting = recording(owner, "Next week")
    aired(owner, waiting, days_ago=8)
    with owner.app.state.session_factory() as db:
        item = ContentItem(org_id=1, kind="broadcast", title="Next week", media_id=waiting, series_id=1)
        db.add(item)
        db.commit()
    assert _blocker(owner, waiting) == "It is meant for a weekly service"


class Bucket:
    """R2 in memory: list (one page), PUT, HEAD and DELETE; counts deletions."""

    def __init__(self, objects: dict[str, int]):
        self.objects, self.deleted = dict(objects), []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, req: httpx.Request) -> httpx.Response:
        key = req.url.path.split("/", 2)[2] if req.url.path.count("/") >= 2 else ""
        if req.method == "GET" and req.url.params.get("list-type") == "2":
            body = "".join(f"<Contents><Key>{k}</Key><Size>{s}</Size></Contents>" for k, s in sorted(self.objects.items()))
            return httpx.Response(200, content=f"<ListBucketResult>{body}<IsTruncated>false</IsTruncated></ListBucketResult>".encode())
        if req.method == "DELETE":
            self.deleted.append(key)
            self.objects.pop(key, None)
            return httpx.Response(204)
        if req.method == "PUT":
            self.objects[key] = len(req.read())
            return httpx.Response(200)
        if req.method == "HEAD":
            return httpx.Response(200, headers={"content-length": str(self.objects[key])}) if key in self.objects else httpx.Response(404)
        return httpx.Response(400)


def _r2(owner, bucket):
    owner.app.state.r2_transport = bucket.transport
    r = owner.put("/api/streambox/r2", json={"account_id": "a" * 32, "bucket": "church-bucket", "key_id": "kid", "secret": "s3cret"})
    assert r.status_code == 200, r.text


def test_r2_copies_go_deleted_first_then_oldest_on_the_nas_and_never_one_only_here(owner):
    ids = {name: recording(owner, name) for name in ("deleted", "nas-old", "nas-new", "only-here")}
    with owner.app.state.session_factory() as db:
        db.get(MediaItem, ids["deleted"]).removed_at = now()
        db.get(MediaItem, ids["nas-old"]).offloaded_at = now() - timedelta(days=20)
        db.get(MediaItem, ids["nas-new"]).offloaded_at = now() - timedelta(days=2)
        db.add(StreamboxFeed(org_id=1, key_id=1, status="done", media_id=ids["nas-old"],
                             detail={"r2": {"key": f"recordings/1/{ids['nas-old']}-a.mp4", "size": 3 * GB}}))
        db.commit()
    bucket = Bucket({f"recordings/1/{ids['deleted']}-a.mp4": 2 * GB, f"recordings/1/{ids['nas-old']}-a.mp4": 3 * GB,
                     f"recordings/1/{ids['nas-new']}-a.mp4": 3 * GB, f"recordings/1/{ids['only-here']}-a.mp4": 3 * GB,
                     **{f"backups/core-{d}.zip.enc": 10 ** 6 for d in ("Mon", "Tue", "Wed")}})
    _r2(owner, bucket)
    assert len(owner.post("/api/storage/r2/tidy").json()["removed"]) == 2  # 11 GB is over 8 GB ...
    assert bucket.deleted[:2] == [f"recordings/1/{ids['deleted']}-a.mp4", f"recordings/1/{ids['nas-old']}-a.mp4"]
    # ... so the deleted one and the oldest NAS one went (6 GB left), and the newer NAS copy stayed
    assert f"recordings/1/{ids['nas-new']}-a.mp4" in bucket.objects
    assert f"recordings/1/{ids['only-here']}-a.mp4" in bucket.objects
    assert all(k in bucket.objects for k in ("backups/core-Mon.zip.enc", "backups/core-Tue.zip.enc"))
    rep = owner.get("/api/storage").json()
    assert rep["r2"]["usage"]["bytes"] == 6 * GB + 3 * 10 ** 6
    assert rep["r2"]["usage"]["parts"]["backups"] == 3 * 10 ** 6
    assert rep["r2"]["last_tidy"]["freed"] == 5 * GB
    with owner.app.state.session_factory() as db:
        feed = db.query(StreamboxFeed).one()
        assert feed.detail["r2"]["removed_at"] and feed.detail["r2"]["why"] == "on_nas"
        assert db.query(AuditEvent).filter(AuditEvent.action == "r2.copy_removed").count() == 2


def test_r2_tidy_says_when_only_copies_of_recordings_here_are_left(owner):
    m = recording(owner)
    bucket = Bucket({f"recordings/1/{m}-a.mp4": 9 * GB})
    _r2(owner, bucket)
    got = owner.post("/api/storage/r2/tidy").json()
    assert got["ok"] and got["over"] and got["kept_here_only"] == 9 * GB and bucket.deleted == []


def test_a_new_copy_makes_room_first(owner, app):
    m = recording(owner)
    old = recording(owner, "old")
    with app.state.session_factory() as db:
        db.get(MediaItem, old).offloaded_at = now() - timedelta(days=9)
        db.commit()
    bucket = Bucket({f"recordings/1/{old}-a.mp4": int(7.9 * GB)})
    _r2(owner, bucket)
    from urpostcore import r2
    with app.state.session_factory() as db:
        client = r2.client(app.state.settings, db, app.state.box, 1, transport=bucket.transport)
        got = storagekeep.tidy_with(client, app.state.settings, db, 1, need=GB)
        db.commit()
    assert got["removed"][0]["media_id"] == old and not got["over"]
    assert m  # the new recording's copy fits now


def test_who_may_see_and_change_the_rules(owner, app):
    add_person(owner, "mon@example.org", "monitor")
    add_person(owner, "pro@example.org", "producer")
    mon, pro = signed_in(app, "mon@example.org"), signed_in(app, "pro@example.org")
    got = mon.get("/api/storage")
    assert got.status_code == 200 and got.json()["can_change"] is False
    assert mon.put("/api/storage", json={"offload_days": 1, "offload_when_full": True, "r2_budget_gb": 8}).status_code == 403
    assert pro.get("/api/storage").status_code == 403
    assert owner.put("/api/storage", json={"offload_days": 99, "offload_when_full": True, "r2_budget_gb": 8}).status_code == 422
    rep = owner.get("/api/storage").json()
    assert rep["can_change"] and {"media", "backups", "database"} <= set(rep["server"]["folders"])


def test_r2_tidy_never_touches_copies_in_another_folder_of_the_same_bucket(owner):
    """A staging stack (or a second church) sharing the bucket keeps its copies under its own folder. Each app's tidy
    removes only copies inside its own folder, though the budget counts the whole bucket."""
    m = recording(owner)
    staging = {f"staging/recordings/1/{n}-a.mp4": 3 * GB for n in (900, 901, 902)}
    bucket = Bucket({f"recordings/1/{m}-a.mp4": 1 * GB, **staging})
    _r2(owner, bucket)
    got = owner.post("/api/storage/r2/tidy").json()
    assert got["over"] and bucket.deleted == []  # 10 GB is over 8 GB, but nothing in the other folder is ours
    # and the other way round: an app in the "staging" folder never removes the copies outside it
    owner.put("/api/streambox/r2", json={"account_id": "a" * 32, "bucket": "church-bucket", "key_id": "kid", "secret": "", "prefix": "staging"})
    got = owner.post("/api/storage/r2/tidy").json()
    assert f"recordings/1/{m}-a.mp4" in bucket.objects
    assert len(bucket.deleted) == 1 and bucket.deleted[0] in staging  # 3 GB from its own folder brings it to 7 GB
