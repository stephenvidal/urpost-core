"""The Service page's server side (Phase 2): the service in one answer, the What airs editor and emergency hides.

  GET    /api/services/{content_id}               stage, approval and what changed (services.view)
  GET    /api/services/{content_id}/airs          the What airs editor: the newest revision's running order
  PUT    /api/services/{content_id}/airs          change what airs: writes the next revision (needs approval again)
  POST   /api/services/{content_id}/hides         emergency hide: hides at once, no approval (the one exception)
  DELETE /api/services/{content_id}/hides/{id}    shows that part again as approved
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import addons, airs, approved_program, blackout, program, security, services
from ..broadcast.engine import Broadcaster
from ..deps import Auth, current, require
from ..models import AirHide, ContentItem, Revision, now
from .content import airs as placement_for, detail
from .program import LINES_AFTER_S, _on_air, _open_broadcasts, _parts

router = APIRouter(prefix="/api/services", tags=["services"])
LINES_BEFORE_END_S = 240  # transcript lines shown before the end, for choosing where it stops


def _service(auth: Auth, content_id: int) -> ContentItem:
    c = auth.scope.get(ContentItem, content_id)
    if c is None or not services.is_service(c):
        raise HTTPException(404, "That isn't a live service")
    return c


def _latest(auth: Auth, c: ContentItem) -> Revision:
    return max(auth.scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)


def _default(auth: Auth) -> str:
    return program.get_settings(auth.scope.db, auth.scope.org_id)["intro_default"]


@router.get("/{content_id}")
def one(content_id: int, request: Request, auth: Auth = Depends(current)):
    return services.view(auth.scope, _service(auth, content_id), _default(auth), settings=request.app.state.settings)


# ---- What airs ----------------------------------------------------------------------------------------------
def editor(auth: Auth, request: Request, c: ContentItem) -> dict:
    """The newest revision as it would air: the running order, its blackouts and the emergency hides, with what
    differs from the revision that airs now."""
    st = request.app.state.settings
    pub: Broadcaster = request.app.state.broadcaster
    rev = _latest(auth, c)
    main = pub.live_media(auth.scope.db, c, rev)
    if main is None or Broadcaster.sound_only(main) or c.archived_at is not None:
        return {"possible": False, "archived": c.archived_at is not None, "sound_only": bool(main and Broadcaster.sound_only(main))}
    ps = program.get_settings(auth.scope.db, auth.scope.org_id)
    bs = blackout.get_settings(auth.scope.db, auth.scope.org_id)
    pl = program.plan(auth.scope.db, st, auth.scope.org_id, c, rev, main)
    snapshot = pl["snapshot"]
    placement = placement_for(auth, c)
    v = airs.of(c, rev, snapshot["intro_default"])
    sug = program.suggest(auth.scope.db, st, c, rev.data, media_id=main.id)
    cards = pl["presets"]
    v["blackouts"] = snapshot.get("blackouts", v["blackouts"])
    changed_defaults = approved_program.changes(snapshot, approved_program.resolve(auth.scope, st, c, rev, duration=pl["duration"])) if pl["pinned"] else []
    ready: dict[str, bool] = {}
    for p in pl["parts"]:
        for w in p.get("windows") or []:
            ready[w["id"]] = bool(p["ready"])
    revs, approved = services.revisions(auth.scope, c)
    on = services.airing(auth.scope, c, revs, approved)
    rows = [{**b, "preset_name": blackout.effective(b, cards)["name"], "ready": ready.get(b["id"], False),
             "skipped": b["end_s"] <= pl["start"] or b["start_s"] >= pl["end"]} for b in v["blackouts"]]
    hides = []
    for h in airs.hides(auth.scope.db, auth.scope.org_id, c.id):
        r = airs.hide_row(h)
        hides.append({**r, "hide_id": h.id, "preset_name": blackout.DEFAULT_PRESET["name"], "at": h.created_at.isoformat(), "by": h.created_by,
                      "ready": ready.get(r["id"], False) or _hide_ready(pl, r)})
    lines = sug["lines"]
    head = max([v["start_s"] or 0, sug["at"] or 0, pl["start"]]) + LINES_AFTER_S
    tail = (pl["end"] or pl["duration"]) - LINES_BEFORE_END_S
    slots = {}
    for role in program.ROLES:
        asset = snapshot["assets"].get(role, ps[role])
        m = program.usable(auth.scope.db, st, auth.scope.org_id, asset["media_id"])
        slots[role] = {"media_id": m.id, "image": program.is_image(m), "seconds": asset["seconds"], "title": m.title} if m else None
    return {
        "possible": True, "content_id": c.id, "rev": rev.rev, "approved": rev.id in approved,
        "airing_rev": on.rev if on else None, "changes": services.review_changes(auth.scope, c, on, rev, ps["intro_default"], snapshot),
        "placement": placement, "recording": main.title,
        "review_key": approved_program.review_key(auth.scope, c, rev, snapshot, placement),
        "timing_review": approved_program.needs_timing_check(auth.scope, c, rev),
        "settings_changes": changed_defaults,
        "legacy": airs.is_legacy(rev),
        "airs": {**v, "blackouts": rows}, "choice": {k: pl["choice"][k] for k in ("intro", "closing")},
        "hides": hides,
        "parts": _parts(pl), "total": pl["total"], "start": pl["start"], "end": pl["end"], "duration": round(pl["duration"], 2),
        "notes": pl["notes"],
        "hidden": [{"start_s": b["start_s"], "end_s": b["end_s"], "hide": b["hide"],
                    **{k: blackout.effective(b, cards)[k] for k in ("look", "media_id", "mute", "message", "fade_s")}}
                   for b in pl["hidden"]],
        "suggest": {"at": sug["at"], "how": sug["how"]},
        "lines": [ln for ln in lines if ln["start"] <= head][:60], "end_lines": [ln for ln in lines if ln["start"] >= tail][-60:],
        "video_id": main.id, "cinematic": bool(rev.media_id and main.parent_id == c.media_id), "replaced": bool(rev.media_id),
        "slots": slots, "intro_default": snapshot["intro_default"],
        "presets": [{k: p[k] for k in ("id", "name", "fade_s", "look", "media_id", "mute", "message")} for p in bs["presets"]],
        "default_preset": bs["default"],
        "on_air": _on_air(auth, c),
        "can_edit": security.can(auth.role, "schedule.edit"), "can_hide": security.can(auth.role, "schedule.edit"),
        "can_approve": security.can(auth.role, "content.approve"),
        "rule": services.RULE,
    }


def _hide_ready(pl: dict, row: dict) -> bool:
    """A hide that joined a blackout of the revision shares its piece: ready when the piece that covers it is."""
    for p in pl["parts"]:
        for w in p.get("windows") or []:
            if w["start_s"] <= row["start_s"] and w["end_s"] >= row["end_s"]:
                return bool(p["ready"])
    return False


@router.get("/{content_id}/airs")
def get_airs(content_id: int, request: Request, auth: Auth = Depends(current)):
    return editor(auth, request, _service(auth, content_id))


class BlackoutIn(BaseModel):
    id: str | None = Field(None, max_length=40)
    start_s: float
    end_s: float
    preset: str | None = Field(None, max_length=40)
    note: str = Field("", max_length=200)


class AirsIn(BaseModel):
    refresh_settings: bool = False
    expected_rev: int | None = None  # the revision the person was looking at: a newer one in between is a 409
    intro: str | None = None         # own | slot | null (the church's default)
    start_s: float | None = None     # where the recording starts on air; null: its first second (or the suggestion)
    end_s: float | None = None       # where it stops; null: at its end
    closing: bool | None = None
    blackouts: list[BlackoutIn] | None = None


def copy_revision(prev: Revision, author_id: int | None, **over) -> Revision:
    """The next revision: everything `prev` had, with `over` changed. Never approved."""
    fields = dict(content_id=prev.content_id, rev=prev.rev + 1, body=prev.body, title=prev.title, data=prev.data,
                  media_id=prev.media_id, thumbnail_id=prev.thumbnail_id, upcoming_thumbnail_mode=prev.upcoming_thumbnail_mode,
                  thumbnail_default_version=prev.thumbnail_default_version, replay_thumbnail_id=prev.replay_thumbnail_id,
                  replay_thumbnail_intent=prev.replay_thumbnail_intent, airs=prev.airs, author_id=author_id)
    fields.update(over)
    return Revision(**fields)


def write_airs(auth: Auth, request: Request, c: ContentItem, patch: dict, expected_rev: int | None = None) -> tuple[Revision, list[str]]:
    """Changes how the service airs by writing its next revision (which needs approval again; the approved one keeps
    airing until then). Returns the newest revision and what changed ([] when nothing did: no new revision)."""
    auth.scope.lock_content(c.id)  # two saves at once make N+1 and N+2, never two N+1s
    if c.archived_at is not None:
        raise HTTPException(409, "This service is archived")
    prev = _latest(auth, c)
    if expected_rev is not None and prev.rev != expected_rev:
        raise HTTPException(409, f"Someone saved revision {prev.rev} meanwhile. Look again, then make your change")
    pub: Broadcaster = request.app.state.broadcaster
    main = pub.live_media(auth.scope.db, c, prev)
    if main is None or Broadcaster.sound_only(main):
        raise HTTPException(409, "Only a live service with a video can change what airs")
    st = request.app.state.settings
    dflt = _default(auth)
    cur = airs.of(c, prev, dflt)
    want = {**cur, **patch}
    bs = blackout.get_settings(auth.scope.db, auth.scope.org_id)
    from ..broadcast.tools import find_tool, probe_duration
    from ..storage import media_path
    duration = probe_duration(find_tool("ffprobe", st.ffprobe), media_path(st.media_dir, main))
    try:
        new = airs.check(want, duration, {p["id"] for p in bs["presets"]})
    except airs.Invalid as e:
        raise HTTPException(422, str(e)) from e
    if airs.same(new, cur) and not ("blackouts" in patch and [b["note"] for b in new["blackouts"]] != [b["note"] for b in cur["blackouts"]]):
        return prev, []
    what = airs.changes(cur, new) or ["blackout notes"]
    auth.scope.add(copy_revision(prev, auth.user.id, airs=new))
    auth.scope.audit("service.airs", str(c.id), rev=prev.rev + 1, changed=what,
                     ranges=[f"{b['start_s']:.0f}-{b['end_s']:.0f}" for b in new["blackouts"]],
                     start_s=new["start_s"], end_s=new["end_s"], intro=new["intro"], closing=new["closing"])
    addons.emit(auth.scope, "revision.created", content_id=c.id, rev=prev.rev + 1, by="user")
    return _latest(auth, c), what


@router.put("/{content_id}/airs")
def put_airs(content_id: int, body: AirsIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    c = _service(auth, content_id)
    patch = {k: getattr(body, k) for k in ("intro", "start_s", "end_s", "closing") if k in body.model_fields_set}
    if "blackouts" in body.model_fields_set:
        patch["blackouts"] = [b.model_dump() for b in body.blackouts or []]
    if body.refresh_settings:
        auth.scope.lock_content(c.id)
        prev = _latest(auth, c)
        if patch or c.archived_at or prev.rev != body.expected_rev:
            raise HTTPException(409, "Check the current version before using the new settings")
        before = approved_program.saved(auth.scope, prev)
        what = approved_program.changes(before, approved_program.resolve(auth.scope, request.app.state.settings, c, prev))
        if not what:
            raise HTTPException(409, "There are no new settings to apply")
        auth.scope.add(copy_revision(prev, auth.user.id))
        auth.scope.audit("service.settings_draft", str(c.id), rev=prev.rev + 1, changed=what)
        addons.emit(auth.scope, "revision.created", content_id=c.id, rev=prev.rev + 1, by="user")
    else:
        _, what = write_airs(auth, request, c, patch, body.expected_rev)
    auth.scope.db.commit()
    return {**editor(auth, request, c), "saved": what, "content": detail(auth, c)}


# ---- Emergency hides ----------------------------------------------------------------------------------------
class HideIn(BaseModel):
    start_s: float
    end_s: float
    preset: str | None = Field(None, max_length=40)
    note: str = Field("", max_length=200)


def _who(auth: Auth) -> str:
    return (auth.user.name or auth.user.email.split("@")[0]).strip()[:60]


@router.post("/{content_id}/hides", status_code=201)
def add_hide(content_id: int, body: HideIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Hides a stretch at once, without approval: it fades to black with the sound off, on whatever revision airs.
    The one exception to the approval rule, because it can only take picture and sound away."""
    c = _service(auth, content_id)
    auth.scope.lock_content(c.id)
    if c.archived_at is not None:
        raise HTTPException(409, "This service is archived")
    if _on_air(auth, c):
        raise HTTPException(409, "This service is on air now. Its running order was fixed when it started, so a hide can't reach it")
    pub: Broadcaster = request.app.state.broadcaster
    revs, approved = services.revisions(auth.scope, c)
    on = services.airing(auth.scope, c, revs, approved) or (revs[-1] if revs else None)
    main = pub.live_media(auth.scope.db, c, on)
    if main is None or Broadcaster.sound_only(main):
        raise HTTPException(409, "Only a live service with a video can hide parts")
    st = request.app.state.settings
    from ..broadcast.tools import find_tool, probe_duration
    from ..storage import media_path
    duration = probe_duration(find_tool("ffprobe", st.ffprobe), media_path(st.media_dir, main))
    bs = blackout.get_settings(auth.scope.db, auth.scope.org_id)
    existing = [airs.hide_row(h) for h in airs.hides(auth.scope.db, auth.scope.org_id, c.id)]
    if len(existing) >= airs.MAX_BLACKOUTS:
        raise HTTPException(422, f"Up to {airs.MAX_BLACKOUTS} hides on one service")
    try:
        chk = airs.check({"blackouts": [{"start_s": body.start_s, "end_s": body.end_s, "preset": body.preset, "note": body.note}]},
                         duration, {p["id"] for p in bs["presets"]})["blackouts"][0]
    except airs.Invalid as e:
        raise HTTPException(422, str(e)) from e
    for x in existing:
        if chk["start_s"] < x["end_s"] and x["start_s"] < chk["end_s"]:
            raise HTTPException(422, f"That overlaps the hide at {airs.clock(x['start_s'])}. Remove it first, then hide the whole stretch")
    h = auth.scope.add(AirHide(content_id=c.id, start_s=chk["start_s"], end_s=chk["end_s"], preset=chk["preset"],
                               note=chk["note"], created_by=auth.user.id))
    rng = f"{airs.clock(h.start_s)}–{airs.clock(h.end_s)}"
    auth.scope.audit("service.hide", str(c.id), hide=h.id, range=rng, note=h.note, by=_who(auth),
                     rev=on.rev if on else None)
    auth.scope.db.commit()
    pub.prepare_soon(_open_broadcasts(auth, c.id))  # the hidden stretch is made now, not at go-live
    return editor(auth, request, c)


@router.delete("/{content_id}/hides/{hide_id}")
def remove_hide(content_id: int, hide_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    c = _service(auth, content_id)
    auth.scope.lock_content(c.id)
    if _on_air(auth, c):
        raise HTTPException(409, "This service is on air now. It keeps the running order it started with")
    h = auth.scope.get(AirHide, hide_id)
    if h is None or h.content_id != c.id or h.removed_at is not None:
        raise HTTPException(404, "No such hide")
    h.removed_at, h.removed_by = now(), auth.user.id
    auth.scope.audit("service.unhide", str(c.id), hide=h.id, range=f"{airs.clock(h.start_s)}–{airs.clock(h.end_s)}", by=_who(auth))
    auth.scope.db.commit()
    pub: Broadcaster = request.app.state.broadcaster
    pub.prepare_soon(_open_broadcasts(auth, c.id))
    return editor(auth, request, c)
