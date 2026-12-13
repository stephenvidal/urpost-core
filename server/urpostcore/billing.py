"""Optional Stripe Checkout for a single, separately provisioned installation. Disabled by default."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from . import capacity
from .models import Organization, now
from .scope import Scope
from .workspace import lock, write

EVENTS = {"customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"}
CLOSED = {"canceled", "incomplete_expired"}


def installation(db, settings):
    if not capacity.configured(settings):
        raise HTTPException(404, "Billing is not enabled.")
    orgs = list(db.scalars(select(Organization).limit(2)))
    if len(orgs) != 1 or (settings.installation_slug and settings.installation_slug != orgs[0].slug):
        raise HTTPException(409, "Billing requires a dedicated installation.")
    return orgs[0]


def _call(app, path, fields=None, key=None):
    headers = {"Authorization": "Bearer " + app.state.settings.stripe_key}
    if key:
        headers["Idempotency-Key"] = key
    try:
        with httpx.Client(transport=getattr(app.state, "billing_transport", None), trust_env=False,
                          follow_redirects=False, timeout=15) as client:
            r = client.request("POST" if fields else "GET", "https://api.stripe.com/v1/" + path, data=fields, headers=headers)
            if r.is_success and isinstance(result := r.json(), dict):
                return result
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(502, "Could not confirm the Stripe response. Check the billing configuration.")


def _url(response, expected):
    url = response.get("url", "")
    try:
        parts = urlsplit(url)
        if parts.scheme == "https" and parts.netloc == expected and not re.search(r"[\s\\]", url):
            return {"url": url}
    except (ValueError, TypeError):
        pass
    raise HTTPException(502, "Unexpected Stripe return address.")


def checkout(auth, app, portal=False):
    settings = app.state.settings
    scope, db = auth.scope, auth.scope.db
    org = installation(db, settings)
    if auth.org_id != org.id:
        raise HTTPException(403, "Wrong installation.")
    lock(auth)
    note = capacity.state(scope)
    mode = settings.billing_mode
    data = note.value if note and note.value.get("mode") == mode else {}
    root = settings.public_url.rstrip("/") + "/"
    if portal:
        if not data.get("customer"):
            raise HTTPException(409, "No billing account has been confirmed.")
        db.commit()
        return _url(_call(app, "billing_portal/sessions", {"return_url": root, "customer": data["customer"]}), "billing.stripe.com")
    if data.get("subscription") and data.get("status") not in CLOSED:
        raise HTTPException(409, "A subscription already exists. Manage it in the billing portal.")
    if data.get("checkout"):
        db.commit()
        session = _call(app, "checkout/sessions/" + data["checkout"])
        if session.get("status") == "open":
            return _url(session, "checkout.stripe.com")
        if session.get("status") != "expired":
            raise HTTPException(409, "Checkout already completed. Wait for the signed subscription confirmation.")
        lock(auth)
        db.refresh(note)
        if note.value.get("checkout") != data["checkout"]:
            raise HTTPException(409, "Billing changed. Refresh the page.")
        data = {**data, "intent": None}
    if not data.get("intent") or data.get("status") in CLOSED:
        data = {"mode": mode, "intent": secrets.token_hex(24), "customer": data.get("customer"),
                "price": settings.stripe_price, "root": root}
        note = write(auth, capacity.BILLING, data, note.version if note else 0)
        scope.audit("billing.request", mode)
    db.commit()
    fields = {"mode": "subscription", "line_items[0][price]": data["price"], "line_items[0][quantity]": "1",
              "subscription_data[metadata][urpost_intent]": data["intent"],
              "success_url": data["root"] + "?billing=return", "cancel_url": data["root"] + "?billing=cancel"}
    if data.get("customer"):
        fields["customer"] = data["customer"]
    result = _call(app, "checkout/sessions", fields, key="urpost-" + data["intent"])
    if not re.fullmatch("cs_[a-zA-Z0-9_]+", result.get("id", "")) or result.get("livemode") is not (mode == "live"):
        raise HTTPException(502, "Stripe returned an unexpected checkout.")
    lock(auth)
    db.refresh(note)
    if note.value.get("intent") != data["intent"] or note.value.get("subscription"):
        raise HTTPException(409, "Billing has changed. Check its current status.")
    note.value = {**note.value, "checkout": result["id"]}
    note.version += 1
    return _url(result, "checkout.stripe.com")


def verify(raw, signature, secret):
    try:
        pairs = [s.strip().split("=", 1) for s in signature.split(",") if "=" in s]
        ts = next(v for k, v in pairs if k == "t")
        digest = hmac.new(secret.encode(), ts.encode()+b"."+raw, hashlib.sha256).hexdigest()
        if abs(int(ts) - int(time.time())) <= 300 and any(k == "v1" and hmac.compare_digest(v, digest) for k, v in pairs):
            event = json.loads(raw)
            if isinstance(event, dict) and isinstance(event.get("data", {}).get("object"), dict):
                return event
    except (ValueError, StopIteration, TypeError, AttributeError):
        pass
    raise HTTPException(400, "Invalid Stripe callback.")


def apply(app, db, raw, signature):
    settings = app.state.settings
    org = installation(db, settings)
    event = verify(raw, signature, settings.stripe_webhook_secret)
    if event.get("type") not in EVENTS or event.get("livemode") is not (settings.billing_mode == "live"):
        return
    scope = Scope(db, org.id)
    note = capacity.state(scope)
    if not note or note.value.get("mode") != settings.billing_mode:
        return
    original, version = note.value, note.version
    item = event["data"]["object"]
    event_id, sub, customer = event.get("id"), item.get("id"), item.get("customer")
    if (not event_id or event_id in original.get("events", []) or not re.fullmatch("sub_[a-zA-Z0-9]+", str(sub))
            or not re.fullmatch("cus_[a-zA-Z0-9]+", str(customer))
            or not original.get("intent") or (item.get("metadata") or {}).get("urpost_intent") != original["intent"]
            or original.get("subscription", sub) != sub or original.get("customer") not in (None, customer)
            or original.get("status") in CLOSED):
        return
    db.commit()
    # Resolve to current provider state rather than trusting delayed, out-of-order event snapshots.
    status, until, price = "canceled", 0, None
    if event["type"] != "customer.subscription.deleted":
        actual = _call(app, "subscriptions/" + sub)
        if (actual.get("id") != sub or actual.get("customer") != customer or actual.get("livemode") != event["livemode"]
                or (actual.get("metadata") or {}).get("urpost_intent") != original["intent"]):
            raise HTTPException(409, "Subscription identity did not match.")
        status = actual.get("status")
        for line in actual.get("items", {}).get("data", []):
            if line.get("price", {}).get("id") == settings.stripe_price:
                price = settings.stripe_price
                until = int(line.get("current_period_end") or actual.get("current_period_end") or 0)
                break
    capacity.serialize(scope)
    db.refresh(note)
    if event_id in note.value.get("events", []):
        return
    if note.version != version:
        raise HTTPException(409, "Subscription changed concurrently. Retry the callback.")
    note.value = {**original, "events": [event_id, *original.get("events", [])[:39]], "price": price,
                  "status": status, "until": until, "customer": customer, "subscription": sub, "checkout": None}
    note.version += 1
    note.updated_at = now()
    scope.audit("billing.confirm", settings.billing_mode, status=status)
