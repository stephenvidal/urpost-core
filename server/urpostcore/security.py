from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error

_hasher = PasswordHasher()

ROLES = ("owner", "admin", "producer", "reviewer", "contributor", "viewer", "monitor")

# Who may do what. Fixed roles, no plans or feature gates. Approval is a permission only people hold:
# add-on tokens (a later phase) will never be given it.
PERMISSIONS: dict[str, set[str]] = {
    "organization.manage": {"owner"},  # exports, plan and isolated recovery drills
    "people.manage": {"owner", "admin"},
    "library.write": {"owner", "admin", "producer", "contributor"},
    "library.delete": {"owner", "admin"},
    "library.settings": {"owner", "admin"},
    "content.write": {"owner", "admin", "producer", "contributor"},
    "content.approve": {"owner", "admin"},  # Stephen, Nov 25 2026: an Admin approves
    "content.delete": {"owner", "admin"},  # permanent delete of archived content that never went out
    "schedule.edit": {"owner", "admin", "producer"},
    "channels.manage": {"owner", "admin"},
    "addons.manage": {"owner", "admin"},
    "jobs.create": {"owner", "admin", "producer"},
    "jobs.force": {"owner", "admin"},  # Stephen, Dec 11 2026: only an admin starts held work now (past a service hold or a retry wait)
    "brand.write": {"owner", "admin", "producer"},
    "brand.approve": {"owner", "admin"},
    "alerts.manage": {"owner", "admin"},
    "streambox.manage": {"owner", "admin"},
    # The monitor role (a troubleshooting account, e.g. Claude's) reads jobs, add-on logins (never keys) and the activity
    # log. It holds no write permission at all, and an admin can switch the account off in People.
    "jobs.read": {"owner", "admin", "producer", "monitor"},
    "addons.read": {"owner", "admin", "monitor"},
    "audit.read": {"owner", "admin", "monitor"},
    "limits.read": {"owner", "admin", "monitor"},  # Settings › Limits and status (meters and each part's last sign of life)
}

# What an add-on token can be given. There is deliberately no approval scope: approving is a person's act,
# done by cookie sign-in only, and tests fail if a scope with that meaning is ever added.
ADDON_SCOPES = ("media.read", "media.attach", "drafts.create", "events.read", "jobs.work", "media.offload")


# Roles that may sign in with HTTP Basic (GET/HEAD only) when URPOST_BASIC_VIEWER is on.
BASIC_ROLES = ("viewer", "monitor")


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
