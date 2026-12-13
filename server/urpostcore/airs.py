"""What airs: how one exact revision of a live service plays on air (Phase 2, Dec 9, 2026).

Before Phase 2 a service's intro and closing choice and its blackouts lived on the content item and changed without
approval, while the recording and its cinematic version were part of the revision and did need approval. Five panels,
three rules. Now there is one rule: **everything that changes what viewers see is part of the revision**, and an
Admin approves it like the words, title and thumbnail. An edit writes the next revision; until it is approved the
approved one keeps airing (approving moves the calendar entry to it, `content.follow_approval`).

A revision's `airs` (JSON, additive) holds:
  intro      "own" | "slot" | None   keep the recording's own intro, or play the church's intro slot first (None
                                      follows the church's default in Settings)
  start_s    float | None            where the recording starts on air (moved back to the keyframe at or before it,
                                      so no words are cut). None: from its first second, or with the intro slot, where
                                      the message begins as suggested (program.suggest)
  end_s      float | None            where it stops (None: at its end)
  closing    bool | None             play the closing slot after it (None: yes, when one is set)
  blackouts  [{id, start_s, end_s, preset, note}]   stretches hidden on air (blackout.py)

Times are in the video the revision airs (the recording, its replacement or its cinematic version: `revision.media_id`).

The one exception is an **emergency hide** (`AirHide`): after approval, a person who schedules services may hide a
stretch at once (fade to black, sound off). It can only take picture and sound away, so it needs no approval; it is
audited, the team is told, and it applies to whatever revision airs until someone removes it.

Old revisions (written before this) have `airs` = None and read the item's old `program` and `blackouts` columns,
which are never written again, so a service approved before the upgrade airs exactly as it would have. Every new
revision copies its predecessor's `airs` (models.py `_carry_airs`), so only the oldest ones ever use that fallback."""

from __future__ import annotations

import copy
import uuid
from typing import Any

from sqlalchemy.orm import Session

from .models import AirHide, ContentItem, Revision

INTROS = ("own", "slot")
KEYS = ("intro", "start_s", "end_s", "closing", "blackouts")
MAX_BLACKOUTS = 20
MIN_LENGTH_S = 1.0
MAX_LENGTH_S = 60 * 60
MIN_PLAY_S = 1.0  # what is left between the start and the end


class Invalid(ValueError):
    pass


def _num(v: Any) -> float | None:
    return round(float(v), 2) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def _blackouts(rows: Any) -> list[dict]:
    out = []
    for b in rows or []:
        if not isinstance(b, dict):
            continue
        try:
            a, z = float(b["start_s"]), float(b["end_s"])
        except (KeyError, TypeError, ValueError):
            continue
        if z > a >= 0:
            out.append({"id": str(b.get("id") or "")[:40], "start_s": round(a, 2), "end_s": round(z, 2),
                        "preset": b.get("preset") if isinstance(b.get("preset"), str) else None,
                        "note": str(b.get("note") or "")[:120]})
    return sorted(out, key=lambda b: b["start_s"])


def clean(v: Any) -> dict:
    """A well-formed `airs` value (unknown keys dropped)."""
    v = v if isinstance(v, dict) else {}
    closing = v.get("closing")
    return {"intro": v.get("intro") if v.get("intro") in INTROS else None, "start_s": _num(v.get("start_s")),
            "end_s": _num(v.get("end_s")), "closing": closing if isinstance(closing, bool) else None,
            "blackouts": _blackouts(v.get("blackouts"))}


def legacy(content: ContentItem | None, intro_default: str = "own") -> dict:
    """What an old revision airs: the item's old columns. Its `start_s` only ever applied with the intro slot."""
    p = (content.program if content is not None else None) or {}
    v = clean({**p, "blackouts": getattr(content, "blackouts", None) or []})
    v["end_s"] = None
    if (v["intro"] or intro_default) != "slot":
        v["start_s"] = None
    return v


def of(content: ContentItem | None, rev: Revision | None, intro_default: str = "own") -> dict:
    """How this revision airs."""
    if rev is not None and rev.airs is not None:
        return clean(rev.airs)
    return legacy(content, intro_default)


def is_legacy(rev: Revision | None) -> bool:
    return rev is not None and rev.airs is None


def same(a: dict, b: dict) -> bool:
    return clean(a) == clean(b)


LABELS = {"intro": "intro", "start_s": "where it starts", "end_s": "where it ends", "closing": "closing",
          "blackouts": "blackouts"}


def changes(old: dict, new: dict) -> list[str]:
    """What differs between two `airs` values, in words ("blackouts", "where it starts")."""
    a, b = clean(old), clean(new)
    out = []
    for k in KEYS:
        if k == "blackouts":
            strip = lambda rows: [(r["start_s"], r["end_s"], r["preset"]) for r in rows]  # noqa: E731 (notes don't air)
            if strip(a[k]) != strip(b[k]):
                out.append(LABELS[k])
        elif a[k] != b[k]:
            out.append(LABELS[k])
    return out


def check(v: dict, duration_s: float | None, preset_ids: set[str]) -> dict:
    """Refuses an `airs` value that can't air; returns it cleaned. Blackouts get ids, are sorted and must not overlap."""
    out = clean(v)
    if v.get("intro") not in (None, *INTROS):
        raise Invalid("Keep the recording's intro, or use the intro slot")
    d = duration_s or 0
    a, z = out["start_s"], out["end_s"]
    if a is not None and d and a > d - MIN_PLAY_S:
        raise Invalid("The start has to be inside the recording")
    if z is not None and d and z > d + 0.5:
        raise Invalid("The end has to be inside the recording")
    if z is not None and z < (a or 0) + MIN_PLAY_S:
        raise Invalid("The end comes after the start")
    if z is not None and d and z >= d - 0.05:
        out["end_s"] = None  # the very end: nothing is cut
    rows = v.get("blackouts") or []
    if len(rows) > MAX_BLACKOUTS:
        raise Invalid(f"Up to {MAX_BLACKOUTS} blackouts on one service")
    bl = []
    for r in rows:
        try:
            x, y = float(r["start_s"]), float(r["end_s"])
        except (KeyError, TypeError, ValueError) as e:
            raise Invalid("Every blackout needs a start and an end") from e
        if x < 0 or y <= x:
            raise Invalid("A blackout ends after it starts")
        if y - x < MIN_LENGTH_S:
            raise Invalid("A blackout lasts at least a second")
        if y - x > MAX_LENGTH_S:
            raise Invalid("A blackout lasts up to an hour")
        if d and x >= d:
            raise Invalid(f"{clock(x)} is past the end of the video ({clock(d)})")
        if d:
            y = min(y, d)
        pid = r.get("preset")
        if pid is not None and pid not in preset_ids:
            raise Invalid("That preset no longer exists")
        bl.append({"id": str(r.get("id") or uuid.uuid4().hex[:8])[:40], "start_s": round(x, 2), "end_s": round(y, 2),
                   "preset": pid, "note": str(r.get("note") or "").strip()[:120]})
    bl.sort(key=lambda b: b["start_s"])
    for p, q in zip(bl, bl[1:]):
        if q["start_s"] < p["end_s"]:
            raise Invalid(f"The blackouts at {clock(p['start_s'])} and {clock(q['start_s'])} overlap. Make them one")
    out["blackouts"] = bl
    return out


def clock(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ---- Emergency hides ---------------------------------------------------------------------------------------------
def hides(db: Session, org_id: int, content_id: int | None) -> list[AirHide]:
    if not content_id:
        return []
    return list(db.query(AirHide).filter(AirHide.org_id == org_id, AirHide.content_id == content_id,
                                         AirHide.removed_at.is_(None)).order_by(AirHide.start_s))


def hide_row(h: AirHide) -> dict:
    return {"id": f"hide-{h.id}", "start_s": round(float(h.start_s), 2), "end_s": round(float(h.end_s), 2),
            "preset": h.preset, "note": h.note or "", "hide": True}


def on_air(db: Session, org_id: int, content: ContentItem | None, rev: Revision | None, intro_default: str = "own",
           *, blackouts: list[dict] | None = None) -> list[dict]:
    """Every stretch hidden when this revision airs: its own blackouts plus the emergency hides, overlaps joined
    (an overlapping emergency hide always protects the whole combined stretch)."""
    if blackouts is None:
        blackouts = of(content, rev, intro_default)["blackouts"]
    rows = [dict(b, hide=False) for b in blackouts]
    rows += [hide_row(h) for h in hides(db, org_id, content.id if content is not None else None)]
    rows.sort(key=lambda b: (b["start_s"], b["end_s"]))
    out: list[dict] = []
    for b in rows:
        if out and b["start_s"] < out[-1]["end_s"]:
            last = out[-1]
            last["end_s"] = max(last["end_s"], b["end_s"])
            last["hide"] = last["hide"] or b["hide"]
            if b["note"] and b["note"] not in last["note"]:
                last["note"] = (last["note"] + " · " + b["note"]).strip(" ·")[:120]
            continue
        out.append(copy.deepcopy(b))
    return out
