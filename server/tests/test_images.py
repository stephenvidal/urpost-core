"""Generated pictures: own key (sealed), faces switch, monthly cap, library marking, permissions. Fake image service only."""

import base64
import json

import httpx

from conftest import add_person, signed_in

PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 300
KEY = "sk-test-SECRET1234"


def fake(app, calls):
    def handler(req: httpx.Request):
        calls.append((req.headers.get("authorization"), json.loads(req.content)))
        n = calls[-1][1]["n"]
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}] * n})
    app.state.image_transport = httpx.MockTransport(handler)


def test_key_is_sealed_and_never_returned(owner, app):
    assert owner.get("/api/studio/images").json()["configured"] is False
    r = owner.put("/api/studio/images", json={"api_key": KEY})
    assert r.status_code == 200 and r.json()["configured"] and r.json()["key_tail"] == "1234"
    assert KEY not in r.text and KEY not in owner.get("/api/studio/images").text
    owner.put("/api/studio/images", json={"api_key": "", "no_faces": True})  # blank keeps the key
    v = owner.get("/api/studio/images").json()
    assert v["configured"] and v["no_faces"] is True
    assert owner.delete("/api/studio/images/key").json()["configured"] is False


def test_generate_saves_marked_pictures(owner, app):
    calls = []
    fake(app, calls)
    owner.put("/api/studio/images", json={"api_key": KEY})
    r = owner.post("/api/studio/images/generate", json={"prompt": "golden sunrise over a hill", "shape": "portrait", "count": 2})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 2 and all(i["generated"] and i["kind"] == "image" and "sunrise" in i["alt"] for i in items)
    auth, body = calls[0]
    assert auth == f"Bearer {KEY}" and body["size"] == "1024x1536" and "No text" in body["prompt"] and "#0e6b73" in body["prompt"]
    assert owner.get(f"/api/library/{items[0]['id']}/file").content == PNG
    assert r.json()["used"] == 2
    p = owner.patch(f"/api/library/{items[0]['id']}", json={"alt": "A sunrise"})
    assert p.json()["alt"] == "A sunrise" and p.json()["title"].startswith("Generated")
    assert KEY not in json.dumps(owner.get("/api/activity").json() if owner.get("/api/activity").status_code == 200 else "")


def test_faces_switch_blocks_people(owner, app):
    calls = []
    fake(app, calls)
    owner.put("/api/studio/images", json={"api_key": KEY, "no_faces": True})
    r = owner.post("/api/studio/images/generate", json={"prompt": "a crowd of smiling people"})
    assert r.status_code == 422 and "backgrounds and typography" in r.text and not calls
    ok = owner.post("/api/studio/images/generate", json={"prompt": "soft light through a window"})
    assert ok.status_code == 200 and "No people" in calls[0][1]["prompt"]
    owner.put("/api/studio/images", json={"no_faces": False})
    assert owner.post("/api/studio/images/generate", json={"prompt": "people praying"}).status_code == 200


def test_monthly_cap(owner, app):
    fake(app, [])
    owner.put("/api/studio/images", json={"api_key": KEY, "monthly_cap": 3})
    assert owner.post("/api/studio/images/generate", json={"prompt": "blue waves", "count": 2}).status_code == 200
    r = owner.post("/api/studio/images/generate", json={"prompt": "blue waves", "count": 2})
    assert r.status_code == 409 and "limit of 3" in r.text


def test_needs_key_and_service_errors(owner, app):
    assert owner.post("/api/studio/images/generate", json={"prompt": "blue waves"}).status_code == 409
    app.state.image_transport = httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": KEY}}))
    owner.put("/api/studio/images", json={"api_key": KEY})
    r = owner.post("/api/studio/images/generate", json={"prompt": "blue waves"})
    assert r.status_code == 422 and "refused the key" in r.text and KEY not in r.text
    assert owner.get("/api/studio/images").json()["used"] == 0


def test_permissions(owner, app):
    add_person(owner, "v@example.org", "viewer")
    add_person(owner, "p@example.org", "producer")
    v, p = signed_in(app, "v@example.org"), signed_in(app, "p@example.org")
    assert v.get("/api/studio/images").status_code == 200
    assert v.post("/api/studio/images/generate", json={"prompt": "blue waves"}).status_code == 403
    assert p.put("/api/studio/images", json={"api_key": KEY}).status_code == 403


def _catalog(app, attr, status=200):
    seen = []

    def handler(req: httpx.Request):
        seen.append((str(req.url), dict(req.headers)))
        if status != 200:
            return httpx.Response(status, json={"error": {"message": KEY}})
        if req.method == "POST":
            return httpx.Response(200, json={"content": [{"type": "text", "text": "OK"}], "usage": {"input_tokens": 12, "output_tokens": 2}})
        return httpx.Response(200, json={"data": [{"id": i} for i in ("gpt-4o", "gpt-image-1", "dall-e-3", "whisper-1", "text-embedding-3-small", "o3-mini")]})
    setattr(app.state, attr, httpx.MockTransport(handler))
    return seen


def test_picture_models_and_test_connection(owner, app):
    seen = _catalog(app, "image_transport")
    owner.put("/api/studio/images", json={"api_key": KEY})
    r = owner.post("/api/studio/images/models", json={}).json()
    assert r["live"] and r["models"] == ["gpt-image-1", "dall-e-3"] and seen[0][1]["authorization"] == f"Bearer {KEY}"
    assert owner.post("/api/studio/images/test", json={"model": "gpt-image-1"}).json()["ok"]
    bad = owner.post("/api/studio/images/test", json={"model": "gpt-image-9"}).json()
    assert not bad["ok"] and "gpt-image-9" in bad["message"]
    # a saved key is never sent to a different address
    assert owner.post("/api/studio/images/models", json={"base_url": "https://evil.example/v1"}).status_code == 422
    assert owner.post("/api/studio/images/models", json={"base_url": "https://evil.example/v1", "api_key": "typed"}).status_code == 200


def test_picture_models_fall_back_when_the_service_refuses(owner, app):
    _catalog(app, "image_transport", 401)
    owner.put("/api/studio/images", json={"api_key": KEY})
    r = owner.post("/api/studio/images/models", json={}).json()
    assert not r["live"] and "gpt-image-1" in r["models"] and KEY not in str(r)
    t = owner.post("/api/studio/images/test", json={}).json()
    assert not t["ok"] and KEY not in str(t)


def test_text_ai_models_and_test_connection(owner, app):
    seen = _catalog(app, "ai_transport")
    r = owner.post("/api/ask/ai/models", json={"provider": "openai", "api_key": KEY}).json()
    assert r["live"] and r["models"] == ["gpt-4o", "o3-mini"]
    assert not owner.post("/api/ask/ai/models", json={"provider": "anthropic"}).json()["live"]  # no key: built-in list
    t = owner.post("/api/ask/ai/test", json={"provider": "anthropic", "api_key": KEY, "model": "claude-haiku-5-5"}).json()
    assert t["ok"] and "claude-haiku-5-5" in t["message"] and KEY not in str(t)
    assert owner.get("/api/ask/ai").json()["configured"] is False  # testing saves nothing
    assert owner.get("/api/ask/ai").json()["calls"] == 1
