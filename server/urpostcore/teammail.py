"""Emails to new team members, sent through the mail login saved in Alerts › Email (the same server, user and sealed
password). The invite link itself is never stored or logged: it goes into the message and nowhere else."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import alerts


def mail_status(db: Session, box, org_id: int, public_url: str | None) -> dict[str, Any]:
    """Whether an invite can be emailed, and in plain words why not."""
    cfg, _ = alerts.get_config(db, box, org_id)
    em = cfg["email"]
    if not em.get("host") or not (em.get("sender") or em.get("user")):
        return {"ready": False, "why": "No mail server is saved yet. Add one in Settings › Alerts › Email."}
    if not public_url:
        return {"ready": False, "why": "The app's public address isn't set, so a link in an email would not open."}
    return {"ready": True, "why": "", "sender": em.get("sender") or em.get("user")}


def role_words(role: str) -> str:
    label = role.capitalize()
    return f"{'an' if label[0] in 'AEIOU' else 'a'} {label}"


def _send(db: Session, box, org_id: int, to: str, subject: str, body: str) -> str:
    cfg, sec = alerts.get_config(db, box, org_id)
    return alerts.send_email(cfg["email"], sec.get("smtp_password", ""), subject, body, to=[to])


def send_invite(db: Session, box, org_id: int, *, org: str, to: str, name: str, inviter: str, role: str, url: str,
                days: int) -> str:
    hello = f"Hello {name.split()[0]}," if name.strip() else "Hello,"
    body = (f"{hello}\n\n{inviter} invited you to join {org} on urPost as {role_words(role)}.\n\n"
            f"Open this link to choose your password and join:\n{url}\n\n"
            f"The link works once and for {days} days. If you weren't expecting this, you can ignore this email.")
    return _send(db, box, org_id, to, f"Join {org} on urPost", body)


def send_welcome(db: Session, box, org_id: int, *, org: str, to: str, name: str, inviter: str, role: str,
                 url: str) -> str:
    """For someone an Admin added with a password: says where to sign in. The password is never in the email."""
    hello = f"Hello {name.split()[0]}," if name.strip() else "Hello,"
    body = (f"{hello}\n\n{inviter} added you to {org} on urPost as {role_words(role)}.\n\n"
            f"Sign in here with this email address:\n{url}\n\n"
            f"{inviter} will give you your starting password. You can change it in Settings › Your account.")
    return _send(db, box, org_id, to, f"You're on the {org} team on urPost", body)
