import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest

from conftest import add_person, signed_in
from test_creative import source
from test_publishing import entry
from urpostcore.models import now
from urpostcore.platforms import ProviderError, wordpress
from urpostcore.platforms.wordpress import WordPressPosts

LOGIN = {"site_url": "https://church.example", "username": "writer", "app_password": "app-password"}


def test_website_login_and_origin_checks(monkeypatch):
    ch = SimpleNamespace()
    with pytest.raises(ProviderError):
        wordpress.site_address("http://127.0.0.1/admin")
    monkeypatch.setattr(wordpress.socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 0, "", ("10.0.0.1", 443))])
    with pytest.raises(ProviderError):
        wordpress.Site(LOGIN)
    monkeypatch.setattr(wordpress, "_resolve", lambda _: "1.1.1.1")
    for code, retryable in ((301, False), (401, False), (404, False), (500, True)):
        provider = WordPressPosts(httpx.MockTransport(lambda r: httpx.Response(code, text="app-password")))
        with pytest.raises(ProviderError) as exc:
            provider.check(ch, LOGIN)
        assert exc.value.retryable is retryable and "app-password" not in str(exc.value)
    with pytest.raises(ProviderError):
        wordpress.render("{{video}}")
    assert "<script>" not in wordpress.render("<script>alert()</script> [gallery]")


def test_article_timeout_checks_existing_draft_before_public_intent(owner, app, monkeypatch):
    monkeypatch.setattr(wordpress, "_resolve", lambda _: "1.1.1.1")
    posts, creates = [], []

    def wp(r):
        assert r.headers["host"] == "church.example" and r.extensions["sni_hostname"] == "church.example"
        if r.url.path == "/wp-json/":
            assert "authorization" not in r.headers
            return httpx.Response(200, json={"name": "Hope"})
        assert "authorization" in r.headers
        if r.url.path.endswith("/users/me"):
            return httpx.Response(200, json={"id": 7, "name": "Sam"})
        if r.method == "GET":
            return httpx.Response(200, json=posts)
        data = json.loads(r.content)
        if r.url.path.endswith("/posts"):
            assert not creates
            creates.append(data)
            assert data["status"] == "draft" and data["categories"] == [4]
            posts.append({"slug": data["slug"], "id": 12, "link": "https://church.example/article", "status": "draft"})
            raise httpx.ReadTimeout("lost after saving")
        assert r.url.path.endswith("/posts/12") and data["status"] == "publish"
        posts[0]["status"] = "publish"
        return httpx.Response(200, json=posts[0])

    pub = app.state.publisher
    pub.providers["wordpress"] = WordPressPosts(httpx.MockTransport(wp))
    pub.retry_delays_s = (0,)
    channel = owner.post("/api/channels", json={"name": "Website", "provider": "wordpress", "secrets": LOGIN})
    assert channel.status_code == 201 and "app-password" not in channel.text
    cid = channel.json()["id"]
    assert owner.post(f"/api/channels/{cid}/check").json()["status"] == "connected"
    url, pin = source(owner)
    item = owner.post(url + "/draft", json={**pin, "kind": "article", "first": 0, "last": 2}).json()["content_id"]
    plan = {"content_id": item, "rev": 1, "destinations": [cid], "scheduled_at": now().isoformat(), "website": {"category": 4}}
    assert owner.post("/api/calendar", json=plan).status_code == 409
    assert owner.post(f"/api/content/{item}/revisions/1/approve").status_code == 200
    row = owner.post("/api/calendar", json=plan)
    assert row.status_code == 201, row.text
    eid = row.json()["id"]
    assert pub.start(eid)
    pub.wait(eid)
    receipt = entry(owner, eid)["deliveries"][0]
    assert receipt["website"] == "draft" and receipt["url"] == posts[0]["link"] and len(creates) == 1
    fake = owner.post("/api/content", json={"body": "Wrong", "data": {"source": {"kind": "article"}}}).json()["id"]
    owner.post(f"/api/content/{fake}/revisions/1/approve")
    assert owner.post("/api/calendar", json={**plan, "content_id": fake}).status_code == 409
    add_person(owner, "p@example.com", "producer")
    plan.update(website={"publish": True}, scheduled_at=(now()+timedelta(days=2)).isoformat())
    assert signed_in(app, "p@example.com").post("/api/calendar", json=plan).status_code == 403
    eid = owner.post("/api/calendar", json=plan).json()["id"]
    assert pub.start(eid)
    pub.wait(eid)
    assert entry(owner, eid)["deliveries"][0]["website"] == "publish" and len(creates) == 1
