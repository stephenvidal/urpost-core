"""Invite links go to the new person by email, through the mail login saved in Alerts › Email."""

from fastapi.testclient import TestClient

from test_alerts import smtp  # noqa: F401  (fixture)


def mail_on(owner):
    r = owner.put("/api/alerts/settings", json={"email": {"enabled": False, "host": "smtp.example.org", "to": [],
                                                          "user": "bot@example.org", "sender": "urPost <bot@example.org>",
                                                          "password": "mail-pass"}})
    assert r.status_code == 200, r.text


def test_an_invite_is_emailed_with_a_link_that_works(app, owner, smtp):
    app.state.settings.public_url = "https://core.example.org"
    assert owner.get("/api/people/mail").json()["ready"] is False
    mail_on(owner)
    st = owner.get("/api/people/mail").json()
    assert st["ready"] and st["sender"] == "urPost <bot@example.org>"

    inv = owner.post("/api/people/invites", json={"email": "Jordan@Example.org", "name": "Jordan Lee", "role": "producer"}).json()
    assert inv["emailed"] == "sent"
    msg = smtp.sent[-1]
    assert msg["To"] == "jordan@example.org" and "Join RORE" in msg["Subject"]
    text = msg.get_content()
    assert "Hello Jordan," in text and "as a Producer" in text and inv["url"] in text and "7 days" in text
    assert smtp.logins[-1] == ("bot@example.org", "mail-pass")
    # alert recipients are not copied, and the link in the email opens the join page
    token = inv["url"].split("invite=")[1]
    assert TestClient(app).get(f"/api/invites/{token}").json()["role"] == "producer"
    lines = owner.get("/api/activity").json()
    sent = next(e for e in lines if e["action"] == "person.invite_email")
    assert sent["detail"]["outcome"] == "sent" and token not in str(lines)


def test_without_a_mail_server_or_public_address_the_invite_is_still_made(app, owner, smtp):
    inv = owner.post("/api/people/invites", json={"email": "a@example.org", "role": "viewer"}).json()
    assert inv["emailed"].startswith("not set up:") and "Alerts" in inv["emailed"] and inv["path"]
    mail_on(owner)
    inv = owner.post("/api/people/invites", json={"email": "b@example.org", "role": "viewer"}).json()
    assert inv["emailed"].startswith("not set up:") and "public address" in inv["emailed"]
    assert smtp.sent == []
    assert owner.post("/api/people/invites", json={"email": "c@example.org", "role": "viewer", "send_email": False}).json()["emailed"] == ""


def test_a_failed_send_keeps_the_invite_and_hides_the_password(app, owner, smtp, monkeypatch):
    app.state.settings.public_url = "https://core.example.org"
    mail_on(owner)

    def boom(self, msg):
        raise OSError("535 bad login for mail-pass")
    monkeypatch.setattr(smtp, "send_message", boom)
    inv = owner.post("/api/people/invites", json={"email": "d@example.org", "role": "producer"}).json()
    assert inv["emailed"].startswith("failed:") and "mail-pass" not in inv["emailed"]
    assert [i["email"] for i in owner.get("/api/people/invites").json()] == ["d@example.org"]


def test_someone_added_with_a_password_gets_a_welcome_without_it(app, owner, smtp):
    app.state.settings.public_url = "https://core.example.org"
    mail_on(owner)
    r = owner.post("/api/people", json={"email": "e@example.org", "name": "Erin", "password": "starting-pass-1", "role": "admin", "send_email": True})
    assert r.status_code == 201 and r.json()["emailed"] == "sent"
    text = smtp.sent[-1].get_content()
    assert "as an Admin" in text and "https://core.example.org/" in text and "starting-pass-1" not in text
