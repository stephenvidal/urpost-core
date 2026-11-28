"""White label: the organization's colour, fonts and name (owner/admin) and a person's own mode and text size."""

from fastapi.testclient import TestClient

from conftest import add_person, signed_in


def test_defaults_follow_the_church_year(owner):
    me = owner.get("/api/auth/me").json()
    a = me["org"]["appearance"]
    assert a["colour"] == "year" and a["display_font"] == "bodoni" and a["body_font"] == "hanken" and a["saved"] is False
    assert me["prefs"] == {"mode": "auto", "text_size": 100, "motion": "auto"}


def test_owner_saves_and_everyone_reads(owner, app):
    r = owner.put("/api/appearance", json={"colour": "custom", "custom": "#e0442a", "display_font": "fraunces", "body_font": "inter", "app_name": "Harbor Light Media"})
    assert r.status_code == 200, r.text
    add_person(owner, "viewer@x.org", "viewer")
    v = signed_in(app, "viewer@x.org")
    a = v.get("/api/auth/me").json()["org"]["appearance"]
    assert a["colour"] == "custom" and a["custom"] == "#E0442A" and a["app_name"] == "Harbor Light Media" and a["saved"]


def test_bad_choices_are_refused(owner):
    for body in ({"colour": "teal"}, {"custom": "red"}, {"display_font": "comic"}, {"body_font": "papyrus"}, {"logo_media_id": 99999}):
        assert owner.put("/api/appearance", json=body).status_code == 422, body
    assert owner.get("/api/appearance").json()["saved"] is False


def test_only_owner_or_admin_change_the_church_look(owner, app):
    add_person(owner, "producer@x.org", "producer")
    assert signed_in(app, "producer@x.org").put("/api/appearance", json={"colour": "feast"}).status_code == 403


def test_reset_goes_back_to_defaults(owner):
    owner.put("/api/appearance", json={"colour": "feast"})
    a = owner.put("/api/appearance", json={"reset": True}).json()
    assert a["colour"] == "year" and a["saved"] is False


def test_a_persons_look_is_theirs_alone(owner, app):
    add_person(owner, "viewer@x.org", "viewer")
    v = signed_in(app, "viewer@x.org")
    assert v.put("/api/appearance/me", json={"mode": "dark", "text_size": 140}).status_code == 200
    assert v.get("/api/auth/me").json()["prefs"] == {"mode": "dark", "text_size": 140, "motion": "auto"}
    assert owner.get("/api/auth/me").json()["prefs"]["text_size"] == 100
    for body in ({"mode": "sepia"}, {"text_size": 77}, {"motion": "wild"}):
        assert v.put("/api/appearance/me", json=body).status_code == 422, body


# ---- Google fonts: downloaded to core on pick, served by core, deleted when no longer chosen -----------------------------
import httpx

WOFF2 = b"wOF2" + b"\0" * 64


def _fake_cdn(seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if "missing-font" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, content=WOFF2)
    return httpx.MockTransport(handler)


def test_the_list_is_bundled_with_suggestions(owner):
    d = owner.get("/api/appearance/fonts?kind=display&q=lora").json()
    assert any(f["id"] == "lora" for f in d["fonts"]) and d["suggested"][0]["id"] == "playfair-display"
    assert owner.get("/api/appearance/fonts?category=handwriting&limit=5").json()["fonts"][0]["category"] == "handwriting"
    assert len(owner.get("/api/appearance/fonts?limit=1000").json()["fonts"]) == 100  # capped


def test_a_google_font_is_fetched_once_served_by_core_and_cleaned_up(owner, app):
    seen: list[str] = []
    app.state.font_transport = _fake_cdn(seen)
    r = owner.post("/api/appearance/fonts/lora", json={"kind": "body"})
    assert r.status_code == 200, r.text
    assert all(u.startswith("https://cdn.jsdelivr.net/fontsource/fonts/lora@latest/latin-") for u in seen) and len(seen) == 4  # 400, 500, 700, 400 italic
    n = len(seen)
    owner.post("/api/appearance/fonts/lora", json={"kind": "body"})
    assert len(seen) == n  # files already on disk are not fetched again
    owner.post("/api/appearance/fonts/cinzel", json={"kind": "display"})
    saved = owner.put("/api/appearance", json={"display_font": "g:cinzel", "body_font": "g:lora"}).json()
    assert saved["google"]["lora"]["files"][0]["url"].startswith("/api/public/fonts/") and "cinzel" in saved["google"]
    me = owner.get("/api/auth/me").json()["org"]["appearance"]
    url = me["google"]["lora"]["files"][0]["url"]
    f = TestClient(app).get(url)  # public: no sign-in needed
    assert f.status_code == 200 and f.content[:4] == b"wOF2" and f.headers["content-type"] == "font/woff2"
    # picking something else and saving deletes what is no longer used
    owner.post("/api/appearance/fonts/inter", json={"kind": "body"})
    owner.put("/api/appearance", json={"body_font": "g:inter"})
    assert TestClient(app).get(url).status_code == 404
    assert TestClient(app).get(me["google"]["cinzel"]["files"][0]["url"]).status_code == 200
    owner.put("/api/appearance", json={"display_font": "bodoni", "body_font": "hanken"})
    assert TestClient(app).get(me["google"]["cinzel"]["files"][0]["url"]).status_code == 404  # bundled fonts again: nothing kept
    assert owner.get("/api/appearance").json()["google"] == {}


def test_a_font_that_cannot_be_fetched_changes_nothing(owner, app):
    app.state.font_transport = _fake_cdn([])
    assert owner.put("/api/appearance", json={"display_font": "g:not-a-real-font"}).status_code == 422
    app.state.font_transport = httpx.MockTransport(lambda r: httpx.Response(404))
    r = owner.put("/api/appearance", json={"body_font": "g:lora"})
    assert r.status_code == 422 and "Lora" in r.json()["detail"]
    assert owner.get("/api/appearance").json()["saved"] is False
    assert owner.post("/api/appearance/fonts/lora", json={"kind": "body"}).status_code == 502


def test_font_files_cannot_be_guessed(owner, app):
    c = TestClient(app)
    for path in ("/api/public/fonts/nope/lora/400-normal.woff2", "/api/public/fonts/x/..%2f..%2fetc/passwd", "/api/public/fonts/x/lora/secret.key"):
        assert c.get(path).status_code in (404, 422)


def test_only_owner_or_admin_browse_or_get_fonts(owner, app):
    add_person(owner, "producer@x.org", "producer")
    p = signed_in(app, "producer@x.org")
    assert p.get("/api/appearance/fonts").status_code == 403 and p.post("/api/appearance/fonts/lora", json={}).status_code == 403
