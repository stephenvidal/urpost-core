"""Keeping the server disk and the R2 bucket healthy (Settings › Storage).

Two rules, both set per organization in the app (ServerState `storage:<org>`), with the server's environment as the
default:

* **NAS wait.** A recording that aired moves to the NAS `offload_days` after its broadcast ended (URPOST_OFFLOAD_DAYS,
  3 by default). When the server disk is at or over URPOST_OFFLOAD_FULL_PCT (80%) and `offload_when_full` is on, aired
  recordings move without waiting. Everything else that keeps a file here (Keep, an upcoming use, a broadcast that
  hasn't finished, no NAS add-on) still applies; see `offload.blocker`.

* **R2 budget.** R2 holds a copy of each streambox recording plus at most seven encrypted backups (one per weekday). The
  copies are the only part that grows, so they are kept under `r2_budget_gb` (8 GB by default, under Cloudflare's free
  10 GB). When the bucket is over it, copies are removed oldest first in this order, and only these:
    1. copies of recordings deleted from the library (nothing here needs them any more);
    2. copies of recordings that are safely on the NAS (core checked the NAS copy's checksum before it let its own go).
  A copy of a recording that lives only on this server is never removed, and backups are never touched. If that is
  not enough, the 95% alert on Limits and status says so. A tidy runs with the hourly R2 measurement and before each
  new streambox copy (making room for it first), and on request.
"""

from __future__ import annotations

import logging
import re
import shutil
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .models import MediaItem, ServerState, StreamboxFeed, as_utc
from .scope import Scope

log = logging.getLogger("urpost.storage")

GB = 1024 ** 3
MAX_DAYS = 30
# A recording copy's key relative to the app's own folder (`R2.relative`). Anchored: a copy in another folder of the
# same bucket (a staging stack's, another church's) is never this app's to remove (Dec 7, 2026).
RECORDING_KEY = re.compile(r"^recordings/(\d+)/(\d+)-")


# ---- settings --------------------------------------------------------------------------------------------------

def load(db: Session, settings, org_id: int) -> dict:  # noqa: ANN001
    row = db.get(ServerState, f"storage:{org_id}")
    v = dict(row.value or {}) if row else {}
    days = v.get("offload_days")
    budget = v.get("r2_budget_gb")
    return {
        "offload_days": int(days) if isinstance(days, int) else max(0, min(MAX_DAYS, int(settings.offload_days))),
        "offload_when_full": bool(v.get("offload_when_full", True)),
        "full_pct": int(settings.offload_full_pct),
        "r2_budget_gb": float(budget) if isinstance(budget, (int, float)) else float(settings.r2_budget_gb),
        "r2_free_gb": float(settings.r2_free_gb),
        "saved": bool(v),
    }


def save(db: Session, org_id: int, values: dict) -> None:
    row = db.get(ServerState, f"storage:{org_id}")
    if row is None:
        db.add(ServerState(key=f"storage:{org_id}", value=values))
    else:
        row.value = values


# ---- the server disk -------------------------------------------------------------------------------------------

def disk(settings) -> dict:  # noqa: ANN001
    """The disk the data folder is on. A separate function so tests can say the disk is full."""
    du = shutil.disk_usage(settings.data_dir)
    return {"used": du.used, "total": du.total, "free": du.free, "pct": round(du.used / du.total * 100, 1) if du.total else 0.0}


def disk_full(db: Session, settings, org_id: int) -> bool:  # noqa: ANN001
    s = load(db, settings, org_id)
    if not s["offload_when_full"] or s["full_pct"] <= 0:
        return False
    try:
        return disk(settings)["pct"] >= s["full_pct"]
    except OSError:
        return False


def wait_days(db: Session, settings, org_id: int) -> int:  # noqa: ANN001
    """How long an aired recording stays here before it may move to the NAS: none while the disk is full."""
    return 0 if disk_full(db, settings, org_id) else load(db, settings, org_id)["offload_days"]


# ---- R2 retention ----------------------------------------------------------------------------------------------

def _state(db: Session, org_id: int) -> dict:
    row = db.get(ServerState, f"r2_tidy:{org_id}")
    return dict(row.value or {}) if row else {}


def last_tidy(db: Session, org_id: int) -> dict:
    return _state(db, org_id)


def _note(db: Session, org_id: int, value: dict) -> None:
    row = db.get(ServerState, f"r2_tidy:{org_id}")
    if row is None:
        db.add(ServerState(key=f"r2_tidy:{org_id}", value=value))
    else:
        row.value = value


def copies(client, scope: Scope) -> tuple[list[dict], dict]:  # noqa: ANN001
    """Lists the whole bucket once. Returns this organization's recording copies, each with the library item it copies
    and whether it may be removed (`why`), and the bucket's usage in the shape `limits.refresh_r2` keeps."""
    out, total, count, parts, partial = [], 0, 0, {"recordings": 0, "backups": 0, "other": 0}, False
    for o in client.objects():
        if o.get("partial"):
            partial = True
            continue
        total += o["size"]
        count += 1
        parts[client.part_of(o["key"])] += o["size"]
        rest = client.relative(o["key"])
        found = RECORDING_KEY.match(rest) if rest is not None else None
        if not found or int(found.group(1)) != scope.org_id:
            continue
        m = scope.db.get(MediaItem, int(found.group(2)))
        if m is not None and m.org_id != scope.org_id:
            m = None
        if m is None or m.removed_at is not None:
            why, order, title = "deleted", 0, (m.title if m else "")
            since = as_utc(m.removed_at).isoformat() if m is not None and m.removed_at else ""
        elif m.offloaded_at is not None:
            why, order, title, since = "on_nas", 1, m.title, as_utc(m.offloaded_at).isoformat()
        else:
            why, order, title, since = None, 2, m.title, ""
        out.append({"key": o["key"], "size": o["size"], "media_id": int(found.group(2)), "title": title, "why": why,
                    "order": order, "since": since or o.get("modified", "")})
    usage = {"bytes": total, "objects": count, "parts": parts} | ({"partial": True} if partial else {})
    return out, usage


def tidy(settings, db: Session, box, org_id: int, transport=None, need: int = 0,  # noqa: ANN001
         at: datetime | None = None) -> dict:
    """Removes recording copies oldest first, deleted ones before ones on the NAS, until the bucket plus `need` bytes
    fits the budget. Never a copy of a recording that is only here, never a backup. Records what it did and keeps the
    Limits page's measurement up to date (it had to list the bucket anyway). Raises nothing: an R2 failure is noted."""
    from . import limits, r2

    client = r2.client(settings, db, box, org_id, transport=transport)
    if client is None:
        return {}
    return tidy_with(client, settings, db, org_id, need=need, at=at)


def tidy_with(client, settings, db: Session, org_id: int, need: int = 0, at: datetime | None = None) -> dict:  # noqa: ANN001
    from . import limits, r2

    at = at or datetime.now(timezone.utc)
    scope = Scope(db, org_id)
    budget = int(load(db, settings, org_id)["r2_budget_gb"] * GB)
    removed: list[dict] = []
    try:
        found, usage = copies(client, scope)
        limits.store_r2_usage(db, org_id, usage, at)
        total = usage["bytes"]
        for c in sorted((c for c in found if c["why"]), key=lambda c: (c["order"], c["since"], c["media_id"])):
            if total + need <= budget:
                break
            client.delete(c["key"])
            total -= c["size"]
            removed.append({k: c[k] for k in ("key", "size", "media_id", "title", "why")})
            scope.audit("r2.copy_removed", str(c["media_id"]), title=c["title"], size=c["size"], why=c["why"])
            for feed in scope.all(StreamboxFeed, StreamboxFeed.media_id == c["media_id"]):
                if (feed.detail or {}).get("r2"):
                    feed.detail = {**feed.detail, "r2": {**feed.detail["r2"], "removed_at": at.isoformat(), "why": c["why"]}}
        if removed:
            limits.store_r2_usage(db, org_id, {**usage, "bytes": total, "objects": usage["objects"] - len(removed),
                                               "parts": {**usage["parts"], "recordings": usage["parts"]["recordings"] - sum(r["size"] for r in removed)}}, at)
        over = total + need > budget
        value = {"at": at.isoformat(), "removed": removed, "freed": sum(r["size"] for r in removed), "error": None,
                 "over": over, "need": need, "budget": budget,
                 "kept_here_only": sum(c["size"] for c in found if c["why"] is None)}
    except r2.R2Error as e:
        value = {**_state(db, org_id), "at": at.isoformat(), "error": str(e)[:300], "removed": removed,
                 "freed": sum(r["size"] for r in removed)}
        log.warning("R2 tidy failed for organization %s: %s", org_id, e)
    _note(db, org_id, value)
    return value
