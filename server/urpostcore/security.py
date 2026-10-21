from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error

_hasher = PasswordHasher()

ROLES = ("owner", "admin", "producer", "reviewer", "contributor", "viewer")

# Who may do what. Fixed roles, no plans or feature gates. Approval is a permission only people hold:
# add-on tokens (a later phase) will never be given it.
PERMISSIONS: dict[str, set[str]] = {
    "people.manage": {"owner", "admin"},
    "library.write": {"owner", "admin", "producer", "contributor"},
    "library.delete": {"owner", "admin"},
    "library.settings": {"owner", "admin"},
    "content.write": {"owner", "admin", "producer", "contributor"},
    "content.approve": {"owner", "admin", "producer", "reviewer"},
    "schedule.edit": {"owner", "admin", "producer"},
    "channels.manage": {"owner", "admin"},
    "addons.manage": {"owner", "admin"},
    "jobs.create": {"owner", "admin", "producer"},
    "brand.write": {"owner", "admin", "producer"},
    "brand.approve": {"owner", "admin"},
    "alerts.manage": {"owner", "admin"},
}

# What an add-on token can be given. There is deliberately no approval scope: approving is a person's act,
# done by cookie sign-in only, and tests fail if a scope with that meaning is ever added.
ADDON_SCOPES = ("media.read", "media.attach", "drafts.create", "events.read", "jobs.work", "media.offload")


def can(role: str, permission: str) -> bool:
    return role in PERMISSIONS.get(permission, set())


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except Argon2Error:
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
