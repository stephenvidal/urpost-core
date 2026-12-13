from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import postplan
from .. import series as svc
from ..streambox import CADENCES
from ..deps import Auth, current, require
from ..models import CalendarEntry, Channel, ContentItem, Design, Revision, Series, Slot, as_utc, now, title_of

router = APIRouter(prefix="/api/series", tags=["series"])

SHOW_SLOTS = 8  # upcoming slots shown with each series


class SeriesIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    weekday: int = Field(ge=0, le=6)  # 0 = Monday
    time: str = Field(pattern=r"^\d\d:\d\d$")  # HH:MM in the organization's zone
    destinations: list[int] = Field(default_factory=list)
    privacy: str = "public"
    kind: str = "service"
    one_date: str | None = Field(default=None, pattern=r"^\d{4}-\d\d-\d\d$")  # a single date instead of every week
    default_title: str | None = Field(default=None, max_length=200)
    default_speaker: str | None = Field(default=None, max_length=200)
    default_description: str | None = Field(default=None, max_length=5000)
    recording_cadence: str = "off"  # off | week1 | week2 | week3 | hold (see streambox.py)


class SeriesPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    weekday: int | None = Field(default=None, ge=0, le=6)
    time: str | None = Field(default=None, pattern=r"^\d\d:\d\d$")
    destinations: list[int] | None = None
    privacy: str | None = None
    active: bool | None = None
    kind: str | None = None
    default_title: str | None = Field(default=None, max_length=200)
    default_speaker: str | None = Field(default=None, max_length=200)
    default_description: str | None = Field(default=None, max_length=5000)
    recording_cadence: str | None = None
    look_design_id: int | None = None


KINDS = ("service", "study", "special")


def _check_cadence(value: str) -> None:
    if value not in CADENCES:
        raise HTTPException(422, "Recording cadence must be off, week1, week2, week3 or hold")


def _check_kind(value: str) -> None:
    if value not in KINDS:
        raise HTTPException(422, "Type must be service, study or special")


def _one_date_weekday(value: str) -> int:
    try:
        return datetime.strptime(value, "%Y-%m-%d").weekday()
    except ValueError as err:
        raise HTTPException(422, "Date must be YYYY-MM-DD") from err


def _check_time(value: str) -> None:
    try:
        svc.parse_time(value)
    except ValueError as err:
        raise HTTPException(422, "Time must be HH:MM, like 11:00") from err


def _check_privacy(value: str) -> None:
    if value not in ("public", "unlisted", "private"):
        raise HTTPException(422, "Privacy must be public, unlisted or private")


def _channels(request: Request, auth: Auth, ids: list[int]) -> list[int]:
    live = request.app.state.broadcaster.providers
    for cid in ids:
        ch = auth.scope.get(Channel, cid)
        if not ch or ch.status == "removed":
            raise HTTPException(422, f"No such channel: {cid}")
        if ch.provider not in live:
            raise HTTPException(422, f"{ch.name} can't take a live broadcast")
    return list(dict.fromkeys(ids))


def _details_key(x: Slot, s: Series, words: tuple, chosen: dict | None) -> str:
    """A date can be rescheduled, claimed or edited while the scheduler has the sheet open."""
    state = [s.id, x.id, as_utc(x.scheduled_at).isoformat(), s.active, x.status, x.prefill_title,
             x.prefill_description, words, s.default_title, s.default_description, s.destinations, s.privacy, chosen and chosen["content_id"]]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()


def _slot_row(auth: Auth, x: Slot) -> dict:
    e = auth.scope.get(CalendarEntry, x.entry_id) if x.entry_id else None
    c = auth.scope.get(ContentItem, e.content_id) if e else None
    sr = auth.scope.get(Series, x.series_id)
    tz = svc.org_tz(auth.scope.db, auth.scope.org_id)
    words = svc.slot_words(sr, x, tz) if sr else (None, None)
    chosen = _chosen(auth, x) if x.status == "open" else None
    rev = auth.scope.get(Revision, e.revision_id) if e else None
    return {
        "default_title": words[0], "speaker": sr.default_speaker if sr else None, "description": words[1],
        "prefill_title": x.prefill_title, "prefill_description": x.prefill_description,
        "details_key": _details_key(x, sr, words, chosen) if sr else None,
        "schedule_title": svc.fill_text(sr.default_title, as_utc(x.scheduled_at), tz) if sr else None,
        "schedule_description": svc.fill_text(sr.default_description, as_utc(x.scheduled_at), tz) if sr and x.prefill_description else None,
        "id": x.id, "series_id": x.series_id, "scheduled_at": as_utc(x.scheduled_at).isoformat(), "status": x.status,
        "entry_id": x.entry_id, "note": x.note, "title": title_of(c, rev) if c else None, "chosen": chosen,
    }


def _chosen(auth: Auth, x: Slot) -> dict | None:
    """The service a person chose for this open date, still waiting (usually for approval)."""
    for c in auth.scope.all(ContentItem, ContentItem.slot_id == x.id, ContentItem.archived_at.is_(None)):
        if c.series_id == x.series_id:
            return {"content_id": c.id, "title": title_of(c, svc.latest(auth.scope, c.id))}
    return None


def _row(auth: Auth, s: Series, with_slots: bool = True) -> dict:
    slots = [x for x in auth.scope.all(Slot, Slot.series_id == s.id, order_by=Slot.scheduled_at)
             if as_utc(x.scheduled_at) >= now()][:SHOW_SLOTS] if with_slots else []
    tagged = auth.scope.all(ContentItem, ContentItem.series_id == s.id, ContentItem.archived_at.is_(None))
    return {
        "id": s.id, "name": s.name, "weekday": s.weekday, "time": s.time, "destinations": s.destinations,
        "privacy": s.privacy, "active": s.active, "kind": s.kind, "one_date": s.one_date,
        "default_title": s.default_title, "default_speaker": s.default_speaker, "default_description": s.default_description,
        "recording_cadence": s.recording_cadence or "off",
        # A look whose design was deleted is simply gone; nothing else changes.
        "look_design_id": s.look_design_id if s.look_design_id and auth.scope.get(Design, s.look_design_id) else None,
        "post_plan": s.post_plan,
        "tagged": [c.id for c in tagged],
        "slots": [_slot_row(auth, x) for x in slots],
    }


def _own(auth: Auth, series_id: int) -> Series:
    s = auth.scope.get(Series, series_id)
    if not s or s.removed_at:
        raise HTTPException(404, "Not found")
    return s


def _work(request: Request, auth: Auth) -> None:
    svc.tick_org(auth.scope, request.app.state.broadcaster)


@router.get("")
def list_series(auth: Auth = Depends(current)):
    return [_row(auth, s) for s in svc.live_series(auth.scope)]


@router.post("", status_code=201)
def create(body: SeriesIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    _check_time(body.time)
    _check_privacy(body.privacy)
    _check_kind(body.kind)
    _check_cadence(body.recording_cadence)
    weekday = _one_date_weekday(body.one_date) if body.one_date else body.weekday
    s = auth.scope.add(Series(name=body.name.strip(), weekday=weekday, time=body.time,
                              destinations=_channels(request, auth, body.destinations), privacy=body.privacy,
                              kind=body.kind, one_date=body.one_date, default_title=body.default_title or None,
                              default_speaker=body.default_speaker or None, default_description=body.default_description or None,
                              recording_cadence=body.recording_cadence, created_by=auth.user.id))
    if s.one_date and not svc.occurrences(s, svc.org_tz(auth.scope.db, auth.org_id), now()):
        raise HTTPException(422, "Choose a date and time in the future")
    auth.scope.audit("series.create", str(s.id), name=s.name)
    _work(request, auth)
    result = _row(auth, s)
    auth.scope.db.commit()
    return result


@router.patch("/{series_id}")
def change(series_id: int, body: SeriesPatch, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    s = _own(auth, series_id)
    moved = False
    if body.name is not None:
        s.name = body.name.strip()
    if body.time is not None:
        _check_time(body.time)
        moved |= body.time != s.time
        s.time = body.time
    if body.weekday is not None and not s.one_date:
        moved |= body.weekday != s.weekday
        s.weekday = body.weekday
    if body.destinations is not None:
        s.destinations = _channels(request, auth, body.destinations)
    if body.privacy is not None:
        _check_privacy(body.privacy)
        s.privacy = body.privacy
    if body.kind is not None:
        _check_kind(body.kind)
        s.kind = body.kind
    if body.recording_cadence is not None:
        _check_cadence(body.recording_cadence)
        s.recording_cadence = body.recording_cadence
    if "look_design_id" in body.model_fields_set:
        if body.look_design_id is not None:
            d = auth.scope.get(Design, body.look_design_id)
            if not d:
                raise HTTPException(422, "No such design")
            if (d.width, d.height) != (1280, 720):
                raise HTTPException(422, "A schedule's look must be a YouTube-size design (1280 × 720)")
        s.look_design_id = body.look_design_id
    for field in ("default_title", "default_speaker", "default_description"):
        if field in body.model_fields_set:
            setattr(s, field, (getattr(body, field) or None))
    if body.active is not None and body.active != s.active:
        s.active = body.active
        if not s.active:  # paused: its empty coming weeks are skipped; filled ones are changed in the calendar
            for x in auth.scope.all(Slot, Slot.series_id == s.id, Slot.status == "open"):
                x.status, x.note = "skipped", "The series is paused"
        else:  # resumed: the weeks it paused come back, the ones in the past stay behind
            for x in auth.scope.all(Slot, Slot.series_id == s.id, Slot.status == "skipped", Slot.note == "The series is paused"):
                if as_utc(x.scheduled_at) > datetime.now(timezone.utc):
                    x.status, x.note, x.warned = "open", None, False
            moved = True
    if moved and s.active:
        svc.reschedule(auth.scope, s, datetime.now(timezone.utc))
    auth.scope.audit("series.change", str(s.id))
    _work(request, auth)
    return _row(auth, s)


class PlanLine(BaseModel):
    purpose: str
    weekday: int
    time: str
    channels: list[int] = Field(default_factory=list)


class PlanIn(BaseModel):
    enabled: bool = True
    lines: list[PlanLine] = Field(default_factory=list)


@router.put("/{series_id}/post-plan")
def set_post_plan(series_id: int, body: PlanIn, auth: Auth = Depends(require("schedule.edit"))):
    """What to draft after each service of this schedule airs. No lines clears the plan. Drafts only: nothing here
    approves or sends anything, and the day, time and channels of each line are suggestions on the drafts."""
    s = _own(auth, series_id)
    try:
        s.post_plan = postplan.clean(auth.scope, body.model_dump())
    except postplan.PlanError as err:
        raise HTTPException(422, str(err)) from err
    auth.scope.audit("series.post_plan", str(s.id), lines=len((s.post_plan or {}).get("lines", [])))
    return _row(auth, s)


@router.delete("/{series_id}")
def remove(series_id: int, auth: Auth = Depends(require("schedule.edit"))):
    """Takes the series away. Its empty weeks are dropped and its content untagged. What it already scheduled stays in
    the calendar; change or cancel those there."""
    s = _own(auth, series_id)
    for x in auth.scope.all(Slot, Slot.series_id == s.id, Slot.status == "open"):
        x.status, x.note = "skipped", "The series was removed"
    for c in auth.scope.all(ContentItem, ContentItem.series_id == s.id):
        c.series_id = None
    s.removed_at, s.active = now(), False
    auth.scope.audit("series.remove", str(s.id), name=s.name)
    return {"ok": True}


def _slot(auth: Auth, slot_id: int) -> Slot:
    x = auth.scope.get(Slot, slot_id)
    if not x:
        raise HTTPException(404, "Not found")
    return x


class SlotDetails(BaseModel):
    expected_key: str = Field(min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=5000)


@router.patch("/slots/{slot_id}/details")
def prepare_details(slot_id: int, body: SlotDetails, auth: Auth = Depends(require("schedule.edit"))):
    """Prepare words for one open date. This never creates, edits or approves content or schedules a broadcast."""
    auth.scope.lock_slot(slot_id)
    x = _slot(auth, slot_id)
    s = _own(auth, x.series_id)
    if x.status != "open" or not s.active or as_utc(x.scheduled_at) <= now():
        raise HTTPException(409, "Choose an upcoming open date on an active schedule")
    current_row = _slot_row(auth, x)
    if current_row["chosen"]:
        raise HTTPException(409, "A recording is already chosen. Edit its title and description on the service.")
    if current_row["details_key"] != body.expected_key:
        raise HTTPException(409, "This date changed. Reopen the date to check the latest details.")
    if body.title and ("\n" in body.title or "\r" in body.title):
        raise HTTPException(422, "Keep the title on one line")
    changed = []
    for field in ("title", "description"):
        if field in body.model_fields_set:
            value = (getattr(body, field) or "").strip() or None
            key = f"prefill_{field}"
            if getattr(x, key) != value:
                setattr(x, key, value)
                changed.append(field)
    if changed:
        auth.scope.audit("series.slot_details", str(x.id), series_id=s.id, fields=changed)
    result = _slot_row(auth, x)
    auth.scope.db.commit()
    return result


@router.post("/slots/{slot_id}/skip")
def skip(slot_id: int, auth: Auth = Depends(require("schedule.edit"))):
    """No broadcast this week. To drop one that is already filled, cancel its entry in the calendar."""
    x = _slot(auth, slot_id)
    if x.status != "open":
        raise HTTPException(409, "Only a week that is still waiting for a recording can be skipped")
    x.status, x.note = "skipped", "Skipped by a person"
    auth.scope.audit("series.skip", str(x.id))
    return _slot_row(auth, x)


class UseIn(BaseModel):
    content_id: int
    expected_key: str | None = None
    expected_rev: int | None = Field(default=None, ge=1)
    apply_details: bool = False
    approve: bool = False
    review_key: str | None = Field(default=None, max_length=64)
    timings_checked: bool = False


@router.post("/slots/{slot_id}/use")
def use(slot_id: int, body: UseIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Reserve the date, or have an Admin approve and place the reviewed version in one transaction."""
    auth.scope.lock_content(body.content_id)
    x = _slot(auth, slot_id)
    s = auth.scope.get(Series, x.series_id)
    if x.status != "open" or as_utc(x.scheduled_at) - datetime.now(timezone.utc) <= timedelta(seconds=svc.MIN_LEAD_S):
        raise HTTPException(409, "That date is no longer open")
    if not s or s.removed_at or not s.active:
        raise HTTPException(409, "Its schedule is paused or removed")
    c = auth.scope.get(ContentItem, body.content_id)
    if c is None or c.kind != "broadcast" or request.app.state.broadcaster.live_media(auth.scope.db, c) is None:
        raise HTTPException(422, "Choose a service video")
    if c.archived_at:
        raise HTTPException(409, "It is archived. Restore it first")
    if any(e.status != "cancelled" for e in auth.scope.all(CalendarEntry, CalendarEntry.content_id == c.id)):
        raise HTTPException(409, f"“{c.title}” is already on the calendar. Change its time there instead")
    if body.expected_key is not None and body.expected_key != _slot_row(auth, x)["details_key"]:
        raise HTTPException(409, "The date changed. Check its details and choose again.")
    if body.expected_rev is not None and svc.latest(auth.scope, c.id).rev != body.expected_rev:
        raise HTTPException(409, "The recording changed. Review the latest version before choosing it.")
    if body.approve:
        from .content import ReviewIn, record_approval
        if not body.expected_key or not body.expected_rev or not body.review_key or body.apply_details:
            raise HTTPException(422, "Review the exact date, words and video before approving")
        if not s.destinations or len(svc._usable_channels(auth.scope, request.app.state.broadcaster, s.destinations)) != len(s.destinations):
            raise HTTPException(409, "Check the channels before scheduling")
        record_approval(auth, request, c, svc.latest(auth.scope, c.id),
                        ReviewIn(review_key=body.review_key, timings_checked=body.timings_checked))
    if body.apply_details:
        from .content import RevisionIn, edit_in_transaction
        from ..security import can
        if not can(auth.role, "content.write"):
            raise HTTPException(403, "You need permission to edit this service")
        if body.expected_rev is None or not body.expected_key:
            raise HTTPException(422, "Review the date and the recording before using these words")
        # Explicit opt-in only. Keep any fields the scheduler didn't prepare, and all other revision choices.
        last = svc.latest(auth.scope, c.id)
        title, description = svc.slot_words(s, x, svc.org_tz(auth.scope.db, auth.org_id)) if s.one_date else (x.prefill_title, x.prefill_description)
        edit_in_transaction(c.id, RevisionIn(title=title, body=description or last.body), auth)
    other = next((o for o in auth.scope.all(ContentItem, ContentItem.slot_id == x.id, ContentItem.archived_at.is_(None)) if o.id != c.id), None)
    if other is not None:
        other.slot_id = None  # the person changed their mind about this date: the other one waits for any date again
    c.series_id, c.slot_id, c.not_before = s.id, x.id, as_utc(x.scheduled_at) - timedelta(minutes=1)
    auth.scope.audit("series.use", str(x.id), content=c.id, replaced=other.id if other else None)
    _work(request, auth)
    if body.approve and x.status != "filled":
        raise HTTPException(409, "This service could not be scheduled. Check the recording and channels, then try again.")
    result = _slot_row(auth, x)
    auth.scope.db.commit()
    if result["status"] == "filled":
        from .content import prepare_approval
        prepare_approval(auth, request, c, svc.latest(auth.scope, c.id))
    return result


@router.post("/slots/{slot_id}/reopen")
def reopen(slot_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    x = _slot(auth, slot_id)
    s = auth.scope.get(Series, x.series_id)
    if x.status not in ("skipped", "missed") or as_utc(x.scheduled_at) <= datetime.now(timezone.utc):
        raise HTTPException(409, "Only a skipped week that hasn't started can be reopened")
    if not s or s.removed_at or not s.active:
        raise HTTPException(409, "Its series is paused or removed")
    x.status, x.entry_id, x.note, x.warned = "open", None, None, False
    auth.scope.audit("series.reopen", str(x.id))
    _work(request, auth)
    return _slot_row(auth, x)
