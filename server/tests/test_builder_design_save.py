"""Builder saves use real decoded JPEGs and a file-backed SQLite database."""
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Thread
from uuid import uuid4

import pytest

from test_designs import layout
from conftest import PASSWORD, add_person, signed_in


@pytest.fixture(scope="module")
def jpeg():
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                           "color=c=blue:s=1280x720", "-frames:v", "1", "-threads", "1",
                           "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"], check=True, capture_output=True).stdout


def builder(c, key, jpeg, *, doc=None, frame=True):
    files = {"file": ("cover.jpg", jpeg, "image/jpeg")}
    if frame:
        files["frame"] = ("frame.jpg", jpeg, "image/jpeg")
    return c.post("/api/designs", data={"name": "Builder", "doc": json.dumps(doc or layout()), "create_key": key}, files=files)


def test_frame_is_saved_as_editable_background_and_replay_is_idempotent(live, jpeg):
    key = str(uuid4())
    first = builder(live, key, jpeg)
    assert first.status_code == 201, first.text
    result = first.json()
    frame_id = result["doc"]["bg"]["media_id"]
    assert frame_id != result["media_id"]
    assert live.get(f"/api/library/{frame_id}/file").content == jpeg
    assert live.get(f"/api/library/{result['media_id']}/file").content == jpeg
    assert live.get(f"/api/designs/{result['id']}").json()["doc"] == result["doc"]
    assert live.delete(f"/api/library/{frame_id}").status_code == 409
    retry = builder(live, key, jpeg)
    assert retry.status_code == 201, retry.text
    assert retry.json()["id"] == result["id"]
    assert len(live.get("/api/designs").json()) == 1
    assert len(live.get("/api/library").json()) == 2



def test_a_template_photo_frame_takes_the_frame_and_the_background_stays_a_colour(live, jpeg):
    frame = {"id": "p", "type": "image", "media_id": -1, "slot": "photo", "x": 80, "y": 80, "w": 400, "h": 400}
    r = builder(live, str(uuid4()), jpeg, doc=layout(layers=[frame]))
    assert r.status_code == 201, r.text
    doc = r.json()["doc"]
    assert doc["bg"].get("media_id") is None
    pic = doc["layers"][0]["media_id"]
    assert pic > 0 and live.get(f"/api/library/{pic}/file").content == jpeg
    assert live.delete(f"/api/library/{pic}").status_code == 409

def test_concurrent_retries_serialize_and_create_only_one_design(live, jpeg):
    key = str(uuid4())
    barrier = Barrier(2)
    def submit():
        barrier.wait()
        return builder(live, key, jpeg)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))
    assert [r.status_code for r in results] == [201, 201]
    assert len({r.json()["id"] for r in results}) == 1
    assert len(live.get("/api/designs").json()) == 1
    assert len(live.get("/api/library").json()) == 2


def test_competing_create_waits_for_uncommitted_same_key(live, live_app, jpeg, monkeypatch):
    from sqlalchemy import event
    from urpostcore.api import designs
    first_in_write, second_begins, release = Event(), Event(), Event()
    begin_count = 0
    write_count = 0
    original = designs._save_image
    def watch_begin(conn, cursor, statement, parameters, context, executemany):
        nonlocal begin_count
        if statement == "BEGIN IMMEDIATE":
            begin_count += 1
            if begin_count == 2:
                second_begins.set()
    def pause_first(*args, **kwargs):
        nonlocal write_count
        write_count += 1
        if write_count == 1:
            first_in_write.set()
            assert release.wait(10)
        return original(*args, **kwargs)
    event.listen(live_app.state.engine, "before_cursor_execute", watch_begin)
    monkeypatch.setattr(designs, "_save_image", pause_first)
    key = str(uuid4())
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(builder, live, key, jpeg)
            assert first_in_write.wait(10)
            second = pool.submit(builder, live, key, jpeg)
            assert second_begins.wait(10)
            assert not second.done()
            release.set()
            responses = [first.result(timeout=30), second.result(timeout=30)]
        assert [r.status_code for r in responses] == [201, 201]
        assert responses[0].json()["id"] == responses[1].json()["id"]
        assert write_count == 2
        assert len(live.get("/api/library").json()) == 2
    finally:
        release.set()
        event.remove(live_app.state.engine, "before_cursor_execute", watch_begin)


def test_same_key_is_scoped_to_the_person(live, live_app, jpeg):
    add_person(live, "builder@example.org", "contributor")
    other = signed_in(live_app, "builder@example.org")
    key = str(uuid4())
    first = builder(live, key, jpeg)
    second = builder(other, key, jpeg)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] != second.json()["id"]


def test_existing_library_background_is_used_without_duplicate_frame(live, jpeg):
    image = live.post("/api/library", files={"file": ("original.jpg", jpeg, "image/jpeg")}, data={"kind": "image"}).json()
    r = builder(live, str(uuid4()), jpeg, frame=False, doc=layout(bg={"media_id": image["id"]}))
    assert r.status_code == 201, r.text
    assert r.json()["doc"]["bg"]["media_id"] == image["id"]
    assert len(live.get("/api/library").json()) == 2


def test_invalid_inputs_never_create_database_or_file_orphans(live, live_app, jpeg):
    root = live_app.state.settings.media_dir
    def files():
        return sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file()) if root.exists() else []
    before = files()
    bad_jpeg = b"\xff\xd8\xff" + b"x" * 100 + b"\xff\xd9"
    wrong_size = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x240", "-frames:v", "1",
                                 "-threads", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
                                check=True, capture_output=True).stdout
    cases = [
        ("not-a-uuid", jpeg, layout(), True),
        (str(uuid4()), bad_jpeg, layout(), True),
        (str(uuid4()), wrong_size, layout(), True),
        (str(uuid4()), jpeg, layout(w=1080), True),
        (str(uuid4()), jpeg, layout(bg={"media_id": 999}), False),
        (str(uuid4()), jpeg, layout(bg={"media_id": 999}), True),
        (str(uuid4()), jpeg + b"x" * (2 * 1024 * 1024), layout(), True),
    ]
    for key, data, doc, frame in cases:
        assert builder(live, key, data, doc=doc, frame=frame).status_code in (413, 422)
        assert live.get("/api/designs").json() == []
        assert live.get("/api/library").json() == []
        assert files() == before


def test_second_file_write_failure_rolls_back_and_removes_first_file(live, live_app, jpeg, monkeypatch):
    from pathlib import Path
    original = Path.write_bytes
    calls = 0
    def fail_second(path, data):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated write failure")
        return original(path, data)
    monkeypatch.setattr(Path, "write_bytes", fail_second)
    with pytest.raises(OSError, match="simulated"):
        builder(live, str(uuid4()), jpeg)
    assert live.get("/api/designs").json() == []
    assert live.get("/api/library").json() == []
    root = live_app.state.settings.media_dir
    assert not [p for p in root.rglob("*") if p.is_file()]


def test_failed_writer_holds_lock_until_its_files_are_cleaned(live, live_app, jpeg, monkeypatch):
    from pathlib import Path
    from sqlalchemy import event
    original_write, original_unlink = Path.write_bytes, Path.unlink
    cleaning, second_begins, second_written, release = Event(), Event(), Event(), Event()
    writes = 0
    begins = 0
    def flaky_write(path, data):
        nonlocal writes
        writes += 1
        if writes == 2:
            raise OSError("interrupted write")
        if writes >= 3:
            second_written.set()
        return original_write(path, data)
    def slow_cleanup(path, *args, **kwargs):
        if not cleaning.is_set():
            cleaning.set()
            assert release.wait(15)
        return original_unlink(path, *args, **kwargs)
    def watch_begin(conn, cursor, statement, parameters, context, executemany):
        nonlocal begins
        if statement == "BEGIN IMMEDIATE":
            begins += 1
            if begins == 2:
                second_begins.set()
    monkeypatch.setattr(Path, "write_bytes", flaky_write)
    monkeypatch.setattr(Path, "unlink", slow_cleanup)
    event.listen(live_app.state.engine, "before_cursor_execute", watch_begin)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(builder, live, str(uuid4()), jpeg)
            assert cleaning.wait(20)
            second = pool.submit(builder, live, str(uuid4()), jpeg)
            assert second_begins.wait(10)
            wrote_while_cleaning = second_written.wait(3)
            release.set()
            assert not wrote_while_cleaning
            with pytest.raises(OSError, match="interrupted write"):
                first.result(timeout=20)
            success = second.result(timeout=20)
        assert success.status_code == 201
        assert live.get(f"/api/library/{success.json()['media_id']}/file").content == jpeg
    finally:
        release.set()
        event.remove(live_app.state.engine, "before_cursor_execute", watch_begin)


def test_builder_rejects_invalid_trailing_bytes_even_when_compression_is_available(live, jpeg):
    at_limit = jpeg + b"x" * (2 * 1024 * 1024 - len(jpeg))
    assert builder(live, str(uuid4()), at_limit).status_code == 422
    assert live.get("/api/designs").json() == []


def test_bad_frame_and_forbidden_role_write_nothing(live, live_app, jpeg):
    add_person(live, "viewer@example.org", "viewer")
    viewer = signed_in(live_app, "viewer@example.org")
    assert builder(viewer, str(uuid4()), jpeg).status_code == 403
    bad = live.post("/api/designs", data={"name": "Builder", "doc": json.dumps(layout()), "create_key": str(uuid4())},
                    files={"file": ("cover.jpg", jpeg, "image/jpeg"),
                           "frame": ("frame.jpg", b"\xff\xd8\xffcorrupt\xff\xd9", "image/jpeg")})
    assert bad.status_code == 422
    assert live.get("/api/designs").json() == []
    assert live.get("/api/library").json() == []
    assert not [p for p in live_app.state.settings.media_dir.rglob("*") if p.is_file()]


def test_same_key_in_distinct_organizations_and_foreign_media_isolation(live, live_app, jpeg):
    from urpostcore.models import Membership, Organization, User
    from urpostcore.security import hash_password
    with live_app.state.session_factory() as db:
        org = Organization(slug="second", name="Second")
        user = User(email="second@example.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    other = signed_in(live_app, "second@example.org")
    key = str(uuid4())
    first = builder(live, key, jpeg).json()
    assert builder(other, str(uuid4()), jpeg, frame=False,
                   doc=layout(bg={"media_id": first["doc"]["bg"]["media_id"]})).status_code == 422
    second = builder(other, key, jpeg)
    assert second.status_code == 201
    assert second.json()["id"] != first["id"]


def test_commit_failure_leaves_no_rows_or_files(live, live_app, jpeg, monkeypatch):
    from sqlalchemy.orm import Session
    from urpostcore.models import Design
    original = Session.commit
    def fail_design_commit(session):
        if any(isinstance(item, Design) for item in session.identity_map.values()):
            raise OSError("commit failed")
        return original(session)
    monkeypatch.setattr(Session, "commit", fail_design_commit)
    with pytest.raises(OSError, match="commit failed"):
        builder(live, str(uuid4()), jpeg)
    assert live.get("/api/designs").json() == []
    assert live.get("/api/library").json() == []
    assert not [p for p in live_app.state.settings.media_dir.rglob("*") if p.is_file()]


def test_upgrade_adds_nullable_key_and_unique_scoped_index(tmp_path):
    from sqlalchemy import create_engine, inspect, text
    from urpostcore.db import init_db
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE designs (id INTEGER PRIMARY KEY, org_id INTEGER, name VARCHAR(200), "
                       "width INTEGER, height INTEGER, doc JSON, media_id INTEGER, version INTEGER, "
                       "created_by INTEGER, created_at DATETIME, updated_at DATETIME)"))
        c.execute(text("INSERT INTO designs (id, org_id, created_by, name) VALUES (1, 1, 1, 'old')"))
    init_db(engine)
    init_db(engine)
    assert "create_key" in {c["name"] for c in inspect(engine).get_columns("designs")}
    assert any(i["name"] == "ix_designs_create_key_scope" and i["unique"] for i in inspect(engine).get_indexes("designs"))
    with engine.begin() as c:
        assert c.execute(text("SELECT name, create_key FROM designs WHERE id=1")).one() == ("old", None)
        c.execute(text("INSERT INTO designs (id, org_id, created_by, name) VALUES (2, 1, 1, 'legacy')"))
        insert = text("INSERT INTO designs (org_id, created_by, create_key, name) VALUES (:org, :user, :key, 'keyed')")
        for org, user in [(1, 1), (1, 2), (2, 1)]:
            c.execute(insert, {"org": org, "user": user, "key": "same-key"})
        from sqlalchemy.exc import IntegrityError
        with pytest.raises(IntegrityError):
            with c.begin_nested():
                c.execute(insert, {"org": 1, "user": 1, "key": "same-key"})


def test_201_is_committed_before_immediate_socket_attach(live, live_app, jpeg):
    import socket
    import time
    import httpx
    import uvicorn
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(live_app, log_level="error", lifespan="off"))
    thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", cookies=dict(live.cookies), timeout=30) as c:
            saved = builder(c, str(uuid4()), jpeg)
            assert saved.status_code == 201, saved.text
            image_id = saved.json()["media_id"]
            attached = c.post("/api/content", json={"title": "Socket attachment", "body": "draft", "thumbnail_id": image_id})
            assert attached.status_code == 201, attached.text
            assert attached.json()["revisions"][-1]["thumbnail_id"] == image_id
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
        assert not thread.is_alive()

def test_builder_fits_large_valid_cover_and_frame(live, jpeg):
    # JPEG comment segments add metadata without changing the decoded dimensions.
    comment = b"\xff\xfe\xff\xff" + b"x" * 65533
    large = jpeg[:2] + comment * 32 + jpeg[2:]
    assert len(large) > 2 * 1024 * 1024
    response = builder(live, str(uuid4()), large)
    assert response.status_code == 201, response.text
    assert len(live.get("/api/library").json()) == 2
    for item in live.get("/api/library").json():
        assert 0 < item["size"] < 2_000_000
        assert item["content_type"] == "image/jpeg"


def test_builder_bounds_input_before_decoding(live, jpeg):
    from urpostcore.api.designs import MAX_IMAGE
    oversized = jpeg + b"x" * (MAX_IMAGE + 1 - len(jpeg))
    assert builder(live, str(uuid4()), oversized, frame=False).status_code == 413
    assert live.get("/api/designs").json() == []
