import hmac
import json
import time
from urllib.parse import parse_qs

import httpx
from fastapi.testclient import TestClient

from conftest import PASSWORD, add_person, signed_in
from urpostcore import capacity
from urpostcore.scope import Scope


def test_setup_code_seats_and_reserved_uploads(app, client):
    s = app.state.settings
    s.installation_slug, s.setup_code = "new", "provided offline"
    s.pilot_seats, s.pilot_library_mb = 2, 1
    body = {"email": "first@example.org", "org_name": "New", "password": PASSWORD, "slug": "new"}
    assert client.post("/api/setup", json=body).status_code == 403
    assert s.setup_code not in client.get("/api/setup/status").text
    assert client.post("/api/setup", json={**body, "setup_code": s.setup_code}).status_code == 201
    invite = client.post("/api/people/invites", json={"email": "invite@example.org", "role": "contributor", "send_email": False}).json()
    add_person(client, "volunteer@example.org", "producer")
    assert client.post("/api/people", json={"email": "next@example.org", "password": PASSWORD, "role": "producer"}).status_code == 409
    token = invite["path"].split("=")[1]
    assert TestClient(app).post(f"/api/invites/{token}/accept", json={"password": PASSWORD}).status_code == 409
    first = client.post("/api/library/uploads", json={"filename": "test.mp4", "size": 1024**2, "kind": "recording"})
    assert first.status_code == 201, first.text
    assert client.post("/api/library", files={"file": ("second.txt", b"over")}).status_code == 413
    assert client.delete("/api/library/uploads/" + str(first.json()["id"])).is_success
    assert client.post("/api/library", files={"file": ("second.txt", b"now it fits")}).is_success
    assert client.post("/api/billing/checkout").status_code == 404


def test_only_a_current_signed_subscription_changes_access(app, owner):
    settings = app.state.settings
    settings.public_url = "https://isolated.example"
    settings.pilot_seats, settings.team_seats = 3, 10
    settings.billing_mode, settings.stripe_key = "test", "sk_test_synthetic"
    settings.stripe_price, settings.stripe_webhook_secret = "price_mock", "whsec_synthetic"
    obj = {"id": "sub_1", "customer": "cus_1", "status": "active", "livemode": False, "metadata": {},
           "items": {"data": [{"price": {"id": settings.stripe_price}, "current_period_end": int(time.time())+4000}]}}
    calls = []

    def stripe(r):
        assert r.url.host == "api.stripe.com"
        calls.append(r.url.path)
        if r.url.path.endswith("/checkout/sessions"):
            obj["metadata"]["urpost_intent"] = parse_qs(r.content.decode())["subscription_data[metadata][urpost_intent]"][0]
            assert r.headers["idempotency-key"].endswith(obj["metadata"]["urpost_intent"])
            return httpx.Response(200, json={"id":"cs_test_demo", "livemode": False, "url":"https://checkout.stripe.com/session"})
        if "portal" in r.url.path:
            return httpx.Response(200, json={"url": "https://billing.stripe.com/portal"})
        return httpx.Response(200, json=obj)

    def event(kind, seq, valid=True):
        stamp = str(int(time.time()))
        data = json.dumps({"id": seq, "type": "customer.subscription."+kind, "livemode": False, "data":{"object":obj}}).encode()
        sig = hmac.new(settings.stripe_webhook_secret.encode(), stamp.encode()+b"."+data, "sha256").hexdigest()
        return TestClient(app).post("/api/billing/stripe", content=data,
                                    headers={"Stripe-Signature": f"t={stamp},v1={sig if valid else 'wrong'}"})

    def seats():
        with app.state.session_factory() as db:
            return capacity.plan(Scope(db, 1), settings)["seats"]

    app.state.billing_transport = httpx.MockTransport(stripe)
    add_person(owner, "admin@example.org", "admin")
    assert signed_in(app, "admin@example.org").post("/api/billing/checkout").status_code == 403
    assert owner.post("/api/billing/checkout").json()["url"].endswith("/session") and seats() == 3
    assert event("created", "evt_1", False).status_code == 400 and seats() == 3
    assert event("created", "evt_1").status_code == 200 and seats() == 10
    assert event("created", "evt_1").status_code == 200 and len(calls) == 2
    assert owner.post("/api/billing/checkout").status_code == 409
    assert owner.post("/api/billing/portal").json()["url"].endswith("/portal")
    assert event("deleted", "evt_2").status_code == 200 and seats() == 3
    assert event("created", "evt_old").status_code == 200 and seats() == 3
