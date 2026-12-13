"""Dec 10, 2026: the first cinematic study on production rendered for an hour and failed both tries at the very end
with "409 Conflict" on /api/addon/uploads/16/finish. A request's database work was committed when its dependency closed,
which on a real server happens after the answer has gone out. So the add-on heard "all of the file is here" for the
last piece and asked to finish before that piece's count was committed, and core said the file wasn't all here. Each
piece is now committed before it is answered. These run on a real server (uvicorn on a socket), where the race lives."""

import socket
import sys
import time
from pathlib import Path
from threading import Thread

import httpx
import pytest
import uvicorn

from test_addons import make_token, upload

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "addons" / "cinematic"))
import cinematic_addon as cin  # noqa: E402


@pytest.fixture
def served(live_app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    server = uvicorn.Server(uvicorn.Config(live_app, log_level="error", lifespan="off"))
    thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started
    yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    server.should_exit = True
    thread.join(timeout=10)
    sock.close()


@pytest.fixture
def slow_commits():
    """The VPS has one CPU and the render is using it: a commit there can take a moment, which is what opens the gap."""
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    def wait(*_a):  # noqa: ANN002
        time.sleep(0.15)

    event.listen(Session, "before_commit", wait)
    yield
    event.remove(Session, "before_commit", wait)


def test_every_piece_is_committed_before_it_is_answered(live, served, slow_commits, tmp_path, monkeypatch):
    m = upload(live)
    token = make_token(live, kinds=("cinematic",))["token"]
    monkeypatch.setattr(cin, "PIECE", 64 * 1024)
    data = bytes(range(256)) * 256 * 3  # 192 KB: three pieces
    big = tmp_path / "cinematic-study.mp4"
    big.write_bytes(data)
    with httpx.Client(base_url=served, headers={"Authorization": f"Bearer {token}"}, timeout=30) as c:
        for _ in range(2):
            got = cin._attach(c, m["id"], big, "cinematic-study.mp4", "recording", "Study", "video/mp4")
            assert got["size"] == len(data) and got["parent_id"] == m["id"]
            assert c.get(f"/api/addon/media/{got['id']}/file").content == data


def test_a_finish_that_finds_pieces_missing_sends_them_again(live, live_app, tmp_path, monkeypatch):
    """Belt and braces in the add-on: if core says the file isn't all here, send what it lacks and finish again."""
    from fastapi.testclient import TestClient
    m = upload(live)
    c = TestClient(live_app, headers={"Authorization": f"Bearer {make_token(live, kinds=('cinematic',))['token']}"})
    monkeypatch.setattr(cin, "PIECE", 1000)
    monkeypatch.setattr(cin.time, "sleep", lambda s: None)
    big = tmp_path / "cinematic-study.mp4"
    big.write_bytes(bytes(range(256)) * 20)
    real_put, calls = c.put, {"n": 0}

    def lying(url, **kw):  # the last piece is answered as if taken but never reaches core
        calls["n"] += 1
        if kw.get("params", {}).get("offset") == 5000 and calls["n"] < 8:
            return httpx.Response(200, json={"received": 5120, "size": 5120}, request=httpx.Request("PUT", "http://x" + url))
        return real_put(url, **kw)

    monkeypatch.setattr(c, "put", lying)
    got = cin._attach(c, m["id"], big, "cinematic-study.mp4", "recording", "Study", "video/mp4")
    assert got["size"] == 5120 and c.get(f"/api/addon/media/{got['id']}/file").content == big.read_bytes()


def test_a_refusal_is_reported_in_plain_words():
    r = httpx.Response(409, json={"detail": {"message": "The file isn't all here yet", "received": 10}},
                       request=httpx.Request("POST", "http://core:8200/api/addon/uploads/16/finish"))
    words = cin.plain_error(httpx.HTTPStatusError("x", request=r.request, response=r))
    assert "mozilla" not in words.lower() and "The file isn't all here yet" in words and words.startswith("urPost")


def test_login_cookie_is_usable_before_the_first_page_request(live, slow_commits, served):
    """A scheduler opens Services immediately after signing in, even when a commit takes time."""
    from conftest import PASSWORD
    with httpx.Client(base_url=served, timeout=10) as c:
        assert c.post("/api/auth/login", json={"email": "owner@example.org", "password": PASSWORD}).is_success
        r = c.get("/api/series")
        assert r.status_code == 200, r.text
