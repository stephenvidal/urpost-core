from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Literal
from uuid import uuid4

from ..workspace import write, lock

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import postplan
from .. import series as svc
from ..streambox import CADENCES
from ..deps import Auth, current, require
from ..models import CalendarEntry, Channel, ContentItem, Design, Revision, Series, Slot, WorkspaceNote, as_utc, now, title_of

router = APIRouter(prefix="/api/series", tags=["series"])

SHOW_SLOTS = 8  # upcoming slots shown with each series


class AirDefaults(BaseModel):
    intro: Literal["own", "slot"] | None = None
    closing: bool | None = None


class SeriesIn(BaseModel):
    air_defaults: AirDefaults | None = None
    look_design_id: int | None = None
    template_id: int | None = None
    include_follow_up: bool = True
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
    air_defaults: AirDefaults | None = None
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
             x.prefill_description, x.prefill_speaker, s.default_speaker, s.air_defaults, words, s.default_title, s.default_description, s.destinations, s.privacy, chosen and chosen["content_id"]]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()


def _slot_row(auth: Auth, x: Slot) -> dict:
    sr = auth.scope.get(Series, x.series_id)
    rows, _ = _slot_rows(auth, [x], {sr.id: sr} if sr else {})
    return rows[x.id]


def _slot_data(x: Slot, sr: Series | None, tz: ZoneInfo, title: str | None, chosen: dict | None) -> dict:
    words = svc.slot_words(sr, x, tz) if sr else (None, None)
    return {
        "default_title": words[0], "speaker": x.prefill_speaker or (sr.default_speaker if sr else None), "prefill_speaker": x.prefill_speaker, "description": words[1],
        "prefill_title": x.prefill_title, "prefill_description": x.prefill_description,
        "details_key": _details_key(x, sr, words, chosen) if sr else None,
        "schedule_title": svc.fill_text(sr.default_title, as_utc(x.scheduled_at), tz) if sr else None,
        "schedule_description": svc.fill_text(sr.default_description, as_utc(x.scheduled_at), tz) if sr and x.prefill_description else None,
        "id": x.id, "series_id": x.series_id, "scheduled_at": as_utc(x.scheduled_at).isoformat(), "status": x.status,
        "entry_id": x.entry_id, "note": x.note, "title": title, "chosen": chosen,
    }


def _slot_rows(auth: Auth, slots: list[Slot], series: dict[int, Series]) -> tuple[dict[int, dict], dict[int, list[int]]]:
    """Use the calendar version for a filled date and the latest words for a reserved, open date."""
    scope = auth.scope
    tz = svc.org_tz(scope.db, scope.org_id)
    entry_ids = {x.entry_id for x in slots if x.entry_id}
    entries = {e.id: e for e in scope.columns(CalendarEntry, CalendarEntry.id.in_(entry_ids),
               fields=(CalendarEntry.id, CalendarEntry.content_id, CalendarEntry.revision_id))} if entry_ids else {}
    condition = ContentItem.series_id.in_(series) & ContentItem.archived_at.is_(None)
    if entries:
        condition |= ContentItem.id.in_({e.content_id for e in entries.values()})
    items = scope.columns(ContentItem, condition, order_by=ContentItem.id, fields=(
        ContentItem.id, ContentItem.title, ContentItem.series_id, ContentItem.slot_id, ContentItem.archived_at))
    by_id = {c.id: c for c in items}
    tagged, reserved = defaultdict(list), {}
    open_ids = {x.id for x in slots if x.status == "open"}
    for c in items:
        if c.archived_at is None and c.series_id in series:
            tagged[c.series_id].append(c.id)
            if c.slot_id in open_ids:
                reserved.setdefault((c.series_id, c.slot_id), c)
    latest, pinned = {}, {}
    if entries or reserved:
        where = (Revision.id.in_({e.revision_id for e in entries.values()}) |
                 Revision.content_id.in_({c.id for c in reserved.values()}))
        for r in scope.columns(Revision, where, order_by=Revision.rev, fields=(Revision.id, Revision.content_id, Revision.title)):
            latest[r.content_id] = r
            pinned[r.id] = r
    rows = {}
    for x in slots:
        e = entries.get(x.entry_id)
        c = by_id.get(e.content_id) if e else None
        title = title_of(c, pinned.get(e.revision_id)) if c else None
        waiting = reserved.get((x.series_id, x.id))
        chosen = {"content_id": waiting.id, "title": title_of(waiting, latest.get(waiting.id))} if waiting else None
        rows[x.id] = _slot_data(x, series.get(x.series_id), tz, title, chosen)
    return rows, tagged


def _row(auth: Auth, s: Series) -> dict:
    return _rows(auth, [s])[0]


def _rows(auth: Auth, series: list[Series]) -> list[dict]:
    if not series:
        return []
    by_id = {s.id: s for s in series}
    by_series = defaultdict(list)
    for x in auth.scope.all(Slot, Slot.series_id.in_(by_id), Slot.scheduled_at >= now(), order_by=Slot.scheduled_at):
        if len(by_series[x.series_id]) < SHOW_SLOTS:
            by_series[x.series_id].append(x)
    rows, tagged = _slot_rows(auth, [x for group in by_series.values() for x in group], by_id)
    ids = {s.look_design_id for s in series if s.look_design_id}
    designs = {d.id for d in auth.scope.columns(Design, Design.id.in_(ids), fields=(Design.id,))} if ids else set()
    return [_series_data(s, tagged[s.id], [rows[x.id] for x in by_series[s.id]], designs) for s in series]


def _series_data(s: Series, tagged: list[int], slots: list[dict], designs: set[int]) -> dict:
    return {
        "id": s.id, "name": s.name, "weekday": s.weekday, "time": s.time, "destinations": s.destinations,
        "privacy": s.privacy, "active": s.active, "kind": s.kind, "one_date": s.one_date,
        "default_title": s.default_title, "default_speaker": s.default_speaker, "default_description": s.default_description,
        "recording_cadence": s.recording_cadence or "off",
        # A look whose design was deleted is simply gone; nothing else changes.
        "look_design_id": s.look_design_id if s.look_design_id in designs else None,
        "post_plan": s.post_plan, "air_defaults": s.air_defaults,
        "tagged": tagged,
        "slots": slots,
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
    return _rows(auth, svc.live_series(auth.scope))


def _look(auth: Auth, design_id: int | None) -> int | None:
    if design_id is not None:
        d = auth.scope.get(Design, design_id)
        if not d or (d.width, d.height) != (1280, 720):
            raise HTTPException(422, "Choose an available 1280 × 720 thumbnail design")
    return design_id


class SaveTemplate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@router.get("/templates")
def templates(auth: Auth = Depends(require("schedule.edit"))):
    return [{"id": note.id, **note.value} for note in auth.scope.all(WorkspaceNote, WorkspaceNote.topic == "schedule",
                                                                    WorkspaceNote.user_id == 0, order_by=WorkspaceNote.id.desc())]


@router.post("/{series_id}/templates", status_code=201)
def save_template(series_id: int, body: SaveTemplate, auth: Auth = Depends(require("schedule.edit"))):
    lock(auth)
    s = _own(auth, series_id)
    name = body.name.strip()
    if not name or any(t["name"].casefold() == name.casefold() for t in templates(auth)):
        raise HTTPException(409, "Choose a unique name for this template")
    fields = ("weekday", "time", "destinations", "privacy", "kind", "default_title", "default_speaker",
              "default_description", "recording_cadence", "look_design_id", "post_plan", "air_defaults")
    template = write(auth, "schedule", {"name": name, **{k: getattr(s, k) for k in fields}}, 0, str(uuid4()))
    auth.scope.audit("template.create", str(template.id), series_id=series_id)
    return {"id": template.id, **template.value}


def _template(auth: Auth, template_id: int) -> WorkspaceNote:
    t = auth.scope.get(WorkspaceNote, template_id)
    if not t or t.topic != "schedule" or t.user_id != 0:
        raise HTTPException(404, "Template unavailable")
    return t


@router.delete("/templates/{template_id}")
def remove_template(template_id: int, auth: Auth = Depends(require("schedule.edit"))):
    lock(auth)
    note = _template(auth, template_id)
    note.topic, note.value = "removed_schedule", {}
    auth.scope.audit("template.delete", str(template_id))
    return {"removed": True}


@router.post("", status_code=201)
def create(body: SeriesIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    _check_time(body.time)
    _check_privacy(body.privacy)
    _check_kind(body.kind)
    _check_cadence(body.recording_cadence)
    follow_up = None
    if body.template_id:
        template = _template(auth, body.template_id)
        if body.include_follow_up:
            try:
                follow_up = postplan.clean(auth.scope, template.value["post_plan"])
            except postplan.PlanError as err:
                raise HTTPException(422, str(err)) from err
    weekday = _one_date_weekday(body.one_date) if body.one_date else body.weekday
    s = auth.scope.add(Series(name=body.name.strip(), weekday=weekday, time=body.time,
                              destinations=_channels(request, auth, body.destinations), privacy=body.privacy,
                              kind=body.kind, one_date=body.one_date, post_plan=follow_up,
                              look_design_id=_look(auth, body.look_design_id),
                              air_defaults=body.air_defaults.model_dump() if body.air_defaults else None,
                              default_title=body.default_title or None,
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
    if "air_defaults" in body.model_fields_set:
        s.air_defaults = body.air_defaults.model_dump() if body.air_defaults else None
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
    speaker: str | None = Field(default=None, max_length=200)
    expected_key: str = Field(min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=5000)


@router.patch("/slots/{slot_id}/details")
def prepare_details(slot_id: int, body: SlotDetails, auth: Auth = Depends(require("schedule.edit"))):
    row = _prepare(auth, slot_id, body)
    auth.scope.db.commit()
    return row


def _prepare(auth: Auth, slot_id: int, body: SlotDetails):
    """No commits here. The whole batch must succeed or roll back together."""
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
    for field in ("title", "description", "speaker"):
        if field in body.model_fields_set:
            value = (getattr(body, field) or "").strip() or None
            key = f"prefill_{field}"
            if getattr(x, key) != value:
                setattr(x, key, value)
                changed.append(field)
    if changed:
        auth.scope.audit("series.slot_details", str(x.id), series_id=s.id, fields=changed)
    return _slot_row(auth, x)


class Week(SlotDetails):
    slot_id: int


class Batch(BaseModel):
    weeks: list[Week] = Field(min_length=1, max_length=12)


@router.put("/{series_id}/weeks")
def prepare_batch(series_id: int, body: Batch, auth: Auth = Depends(require("schedule.edit"))):
    if len({x.slot_id for x in body.weeks}) != len(body.weeks):
        raise HTTPException(422, "Choose each date once")
    lock(auth)
    _own(auth, series_id)
    rows = []
    for week in body.weeks:
        if _slot(auth, week.slot_id).series_id != series_id:
            raise HTTPException(404, "No such date in this schedule")
        rows.append(_prepare(auth, week.slot_id, week))
    auth.scope.db.commit()
    return rows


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
