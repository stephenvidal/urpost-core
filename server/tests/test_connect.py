"""Signing in to Google and Facebook to connect channels, against in-memory stand-ins for both."""

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from conftest import PASSWORD, add_person, signed_in
from fake_platforms import FB_PAGE, YT_CHANNEL, FakePlatforms
from urpostcore import models
from urpostcore.models import PendingPick, now
from urpostcore.platforms import http as platform_http
from urpostcore.security import hash_password

GOOGLE = {"client_id": "1234567890-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-secret"}
FACEBOOK = {"app_id": "9876543210", "app_secret": "fb-app-secret-value"}


@pytest.fixture
def fake():
    f = FakePlatforms()
    platform_http.set_transport(f.transport())
    yield f
    platform_http.set_transport(None)


def state_of(url: str) -> str:
    return parse_qs(urlparse(url).query)["state"][0]


def callback(client, provider: str, state: str, code: str = "abc"):
    return client.get(f"/api/oauth/{provider}/callback", params={"code": code, "state": state}, follow_redirects=False)


def test_google_sign_in_connects_the_channel(owner, fake):
    assert owner.post("/api/connect/youtube/start").status_code == 409  # the app comes first
    assert owner.put("/api/connect/apps/google", json=GOOGLE).status_code == 200
    apps = owner.get("/api/connect/apps").json()
    assert apps["google"] == {"configured": True, "client_id": GOOGLE["client_id"]}
    assert "GOCSPX" not in str(apps)
    assert apps["redirect_uris"]["google"].endswith("/api/oauth/google/callback")

    url = owner.post("/api/connect/youtube/start").json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["access_type"] == ["offline"] and q["redirect_uri"][0].endswith("/api/oauth/google/callback")

    r = callback(owner, "google", q["state"][0])
    assert r.status_code == 303 and "connected=" in r.headers["location"]
    chans = owner.get("/api/channels").json()
    assert [(c["provider"], c["external_id"], c["status"]) for c in chans] == [("youtube", YT_CHANNEL[0], "connected")]
    assert "rt-1" not in owner.get("/api/channels").text and "GOCSPX" not in owner.get("/api/channels").text

    again = callback(owner, "google", state_of(owner.post("/api/connect/youtube/start").json()["url"]))
    assert "connected=" in again.headers["location"]
    assert len(owner.get("/api/channels").json()) == 1  # same account: refreshed, not duplicated


def test_a_forged_expired_or_borrowed_state_is_refused(app, owner, fake):
    owner.put("/api/connect/apps/google", json=GOOGLE)
    add_person(owner, "other@example.org", "admin")
    state = state_of(owner.post("/api/connect/youtube/start").json()["url"])

    assert "error=" in callback(owner, "google", "forged").headers["location"]
    assert "error=" in callback(owner, "google", "").headers["location"]
    other = signed_in(app, "other@example.org")
    assert "error=" in callback(other, "google", state).headers["location"]  # someone else started it
    assert owner.get("/api/channels").json() == []
    assert not any(c.startswith("google.token") for c in fake.calls)  # nothing was exchanged


def test_only_owners_and_admins_manage_sign_in(app, owner, fake):
    add_person(owner, "ed@example.org", "producer")
    ed = signed_in(app, "ed@example.org")
    assert ed.put("/api/connect/apps/google", json=GOOGLE).status_code == 403
    assert ed.get("/api/connect/apps").status_code == 403
    assert ed.post("/api/connect/youtube/start").status_code == 403


def test_one_facebook_page_connects_straight_away(owner, fake):
    assert owner.post("/api/connect/facebook/start").status_code == 409
    owner.put("/api/connect/apps/facebook", json=FACEBOOK)
    url = owner.post("/api/connect/facebook/start").json()["url"]
    r = callback(owner, "facebook", state_of(url))
    assert "connected=" in r.headers["location"]
    chans = owner.get("/api/channels").json()
    assert [(c["provider"], c["external_id"], c["status"]) for c in chans] == [("facebook", FB_PAGE[0], "connected")]
    assert "page-token" not in owner.get("/api/channels").text and "fb-app-secret" not in str(owner.get("/api/connect/apps").json())


def test_several_pages_ask_which_one(app, owner, fake):
    fake.fb_pages = [FB_PAGE, ("107000000000002", "Youth Page")]
    owner.put("/api/connect/apps/facebook", json=FACEBOOK)
    r = callback(owner, "facebook", state_of(owner.post("/api/connect/facebook/start").json()["url"]))
    nonce = parse_qs(urlparse(r.headers["location"]).query)["fbpick"][0]
    assert owner.get("/api/channels").json() == []  # nothing is connected until someone chooses
    pages = owner.get(f"/api/connect/facebook/pending/{nonce}").json()["pages"]
    assert [p["name"] for p in pages] == [FB_PAGE[1], "Youth Page"] and "token" not in str(pages)

    assert owner.post("/api/connect/facebook/pick", json={"pending": nonce, "page_id": "999"}).status_code == 400
    picked = owner.post("/api/connect/facebook/pick", json={"pending": nonce, "page_id": "107000000000002"})
    assert picked.status_code == 200 and picked.json()["external_name"] == "Youth Page"
    assert owner.get(f"/api/connect/facebook/pending/{nonce}").status_code == 410  # used once


def test_an_expired_page_choice_is_gone(app, owner, fake):
    fake.fb_pages = [FB_PAGE, ("107000000000002", "Youth Page")]
    owner.put("/api/connect/apps/facebook", json=FACEBOOK)
    r = callback(owner, "facebook", state_of(owner.post("/api/connect/facebook/start").json()["url"]))
    nonce = parse_qs(urlparse(r.headers["location"]).query)["fbpick"][0]
    with app.state.session_factory() as db:
        row = db.query(PendingPick).one()
        row.expires_at = now() - timedelta(seconds=1)
        db.commit()
    assert owner.get(f"/api/connect/facebook/pending/{nonce}").status_code == 410


def test_a_page_token_can_still_be_pasted(owner, fake):
    r = owner.post("/api/connect/facebook/token", json={"page_id": FB_PAGE[0], "token": "system-user-token-xxxxxxxxxxxx"})
    assert r.status_code == 200 and r.json()["external_name"] == FB_PAGE[1]
    assert "page-token" not in owner.get("/api/channels").text


def test_each_organization_has_its_own_app(app, owner, fake):
    owner.put("/api/connect/apps/google", json=GOOGLE)
    with app.state.session_factory() as db:
        org = models.Organization(slug="two", name="Two")
        user = models.User(email="b@two.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(models.Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    other = signed_in(app, "b@two.org")
    assert other.get("/api/connect/apps").json()["google"]["configured"] is False
