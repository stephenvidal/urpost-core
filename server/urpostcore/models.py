"""Core tables. Every table that holds organization data has org_id and is reached through scope.Scope."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(d: datetime) -> datetime:
    """SQLite hands datetimes back without a zone; everything we store is UTC."""
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    upload_limit_mb: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None: the server's default
    upcoming_thumbnail_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thumbnail_settings_version: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    player_slug: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # the website player's name; None: switched off
    church: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # church-wide defaults (api/church.py); None: built-in defaults
    appearance: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # white-label look (appearance.py); None: urPost defaults
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class User(Base):
    """A person. Belongs to organizations through Membership."""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)  # off = signed out and refused
    prefs: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # this person's mode, text size, motion (appearance.py)


class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Invite(Base):
    """A one-time link that lets a new team member set their own password and join with a role. Only the hash of the
    link's secret is kept; the link is shown once to the person who made it."""

    __tablename__ = "invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MediaItem(Base):
    """A file in the library: recording, image, document."""

    __tablename__ = "media_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="file")  # recording | image | document | file
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the item an add-on made this from
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Kept on this server: never moved to the NAS by the offload add-on.
    keep: Mapped[bool] = mapped_column(Boolean, default=False)
    # Set once the file lives only on the NAS (core deleted its copy after the checksum matched). `offload_where` is the
    # add-on's own name for the place, handed back to it when the file is wanted again.
    offloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    offload_where: Mapped[str] = mapped_column(String(500), default="")
    # A picture an AI service made (always shown as such), and what it shows for people who can't see it.
    generated: Mapped[bool] = mapped_column(Boolean, default=False)
    alt: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Deleted by a person, but kept as a name-only row because history (a revision, an aired broadcast's receipt) still
    # points at it. The file is gone; the library, search and scheduling treat it as not there.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Upload(Base):
    """A file on its way into the library, sent in pieces so a big recording survives proxies with a body cap
    (Cloudflare refuses requests over 100 MB) and a dropped connection resumes where the server says it stopped."""

    __tablename__ = "uploads"
    __table_args__ = {"sqlite_autoincrement": True}  # an id is never reused, so a stale client can't add to a new upload
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="file")
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer)
    received: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # an add-on's upload: the recording it came from
    token_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # ...and the add-on key that is sending it
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ContentItem(Base):
    """Something to publish (a post, a broadcast description). Its text lives in revisions."""

    __tablename__ = "content_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="post")  # post | broadcast
    title: Mapped[str] = mapped_column(String(300), default="")
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_items.id"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Archived content is put away, never deleted: its revisions, approvals and receipts stay. It can be restored.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The recurring service this broadcast is meant for. A series only ever fills its slots from content tagged for it.
    series_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # A recording from the streambox airs no sooner than this (its recording cadence): the series skips it for earlier slots.
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # One open date a person chose for this service: the series keeps that date for it and gives it to no other.
    slot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Post plans (M4): a draft made by a schedule's plan carries the day, time and channels the plan suggests.
    # Only a suggestion; a person approves and schedules it.
    suggest_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suggest_channels: Mapped[list | None] = mapped_column(JSON, nullable=True)
    plan_purpose: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Intro and closing for a live service (program.py): {intro: own|slot, start_s, closing}; unset follows the church's default
    program: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Blackouts on a live service (blackout.py): [{id, start_s, end_s, preset, note}], hidden on air without a re-render
    blackouts: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # The content plan this item belongs to (its goal and dates). Null on items made before plans existed.
    plan_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Revision(Base):
    """One exact version of a content item. Never edited after it is written; an edit adds the next one."""

    __tablename__ = "revisions"
    __table_args__ = (UniqueConstraint("content_id", "rev"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("content_items.id"), index=True)
    rev: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text, default="")
    # The title this revision goes out with (a YouTube or Facebook title). Null on revisions written before titles were
    # part of a revision: those go out with the item's own title (`title_of`).
    title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    # The file this revision publishes, when it isn't the item's own (a clip's rendered video). Approval covers it.
    media_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The picture shown before anyone presses play (a YouTube thumbnail). Part of what is approved.
    thumbnail_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    upcoming_thumbnail_mode: Mapped[str | None] = mapped_column(String(24), nullable=True)
    thumbnail_default_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    replay_thumbnail_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    replay_thumbnail_intent: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Who wrote it: a person, or an add-on drafting on a person's behalf. Add-ons only ever write drafts.
    author_kind: Mapped[str] = mapped_column(String(20), default="user")  # user | addon
    author_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # What airs (airs.py, Phase 2, Dec 9 2026): how this exact revision plays on air: intro and closing choice, where it
    # starts and ends (trims), and its blackouts. Part of what is approved, like the words and the video. Null on
    # revisions written before it existed: those read the item's old `program` and `blackouts` columns instead.
    airs: Mapped[dict | None] = mapped_column(JSON, nullable=True)


def title_of(content: "ContentItem | None", rev: "Revision | None") -> str:
    """The title that goes out with this exact revision: its own, else the item's (older revisions had none)."""
    if rev is not None and rev.title is not None:
        return rev.title
    return content.title if content is not None else ""


class Approval(Base):
    """A person approved one exact revision. Rows are only ever added."""

    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("revision_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id"))
    approved_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Resolved, immutable program settings. Null for posts and approvals predating the startup backfill.
    air_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class CalendarEntry(Base):
    """A scheduled publication: one approved revision, at a time, to destinations."""

    __tablename__ = "calendar_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("content_items.id"))
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id"))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    destinations: Mapped[list] = mapped_column(JSON, default=list)  # channel ids
    privacy: Mapped[str] = mapped_column(String(20), default="public")  # who can watch a YouTube video; live broadcasts too
    website: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # revision-specific WordPress delivery intent
    # scheduled | publishing | published | partial | failed | held (missed its time by over 2 h) | cancelled
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # A person looked at a failed or partly sent entry and put it away. Only hides it from Home's "Needs you";
    # status, receipts and the audit trail are untouched.
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Service(Base):
    """One live service: the anchor the app and the rules talk to (services.py). It points at the content item that
    holds its revisions; its date, broadcast, approval and what airs are read from the tables underneath, so nothing is
    stored twice. Made for every broadcast item with a recording (backfilled at start-up)."""

    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("content_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("content_items.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AirHide(Base):
    """The one exception to "what airs is approved": a stretch hidden in a hurry after approval (fade to black, sound
    off). It can only take picture and sound away, never add or show anything, so it needs no approval; it is audited
    and the team is told. It applies to whatever revision of the service airs, until a person removes it."""

    __tablename__ = "air_hides"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("content_items.id"), index=True)
    start_s: Mapped[float] = mapped_column()
    end_s: Mapped[float] = mapped_column()
    preset: Mapped[str | None] = mapped_column(String(40), nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Series(Base):
    """A service that repeats: every week on a weekday at a time (the organization's zone), to the same destinations."""

    __tablename__ = "series"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    weekday: Mapped[int] = mapped_column(Integer)  # 0 = Monday … 6 = Sunday
    time: Mapped[str] = mapped_column(String(5))  # HH:MM
    destinations: Mapped[list] = mapped_column(JSON, default=list)  # channel ids
    privacy: Mapped[str] = mapped_column(String(20), default="public")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Restart (M1): a schedule has a type, may be for one date only, and carries details its slots start with.
    kind: Mapped[str] = mapped_column(String(20), default="service")  # service | study | special
    one_date: Mapped[str | None] = mapped_column(String(10), nullable=True)  # YYYY-MM-DD: a single slot, no repeat
    default_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    default_speaker: Mapped[str | None] = mapped_column(String(200), nullable=True)
    default_description: Mapped[str | None] = mapped_column(Text, nullable=True)  # {date} becomes the slot's date
    # Removed series are put away, not deleted: the entries they filled keep their receipts.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Streambox (M2): off | week1 | week2 | week3 | hold. Not "off": the church records this schedule, and a feed
    # arriving during it airs that many weeks later (hold: a person says where it goes).
    recording_cadence: Mapped[str] = mapped_column(String(10), default="off")
    # Studio (M3): the saved design this schedule's thumbnails start from (its words are refilled each week).
    look_design_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # New recordings start with these choices. Existing revisions keep their own programme.
    air_defaults: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Posts (M4): what to draft after a service airs, see postplan.py. None = nothing is drafted by itself.
    post_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Slot(Base):
    """One coming occurrence of a series. Filled with a calendar entry made from tagged, approved content."""

    __tablename__ = "series_slots"
    __table_args__ = (UniqueConstraint("series_id", "scheduled_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("series.id"), index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # open (waiting for a recording) | filled | skipped (a person, or its entry was cancelled) | missed (time passed empty)
    status: Mapped[str] = mapped_column(String(20), default="open")
    entry_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    warned: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    feed_alerted: Mapped[bool] = mapped_column(Boolean, default=False)  # no streambox feed arrived for it, and the team was told
    # Optional words for one date, before a recording exists. Null follows the schedule, independently per field.
    prefill_speaker: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prefill_title: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prefill_description: Mapped[str | None] = mapped_column(Text, nullable=True)


class Channel(Base):
    """A connected account a post can go to (a Facebook Page). The login is sealed and never shown."""

    __tablename__ = "channels"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    provider: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    external_id: Mapped[str] = mapped_column(String(100), default="")
    external_name: Mapped[str] = mapped_column(String(200), default="")
    sealed: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="unchecked")  # unchecked | connected | error
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # When the platform says this login stops working (logins.py): None means it doesn't expire or isn't known.
    login_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    login_expiry_kind: Mapped[str | None] = mapped_column(String(30), nullable=True)  # login | data_access | google_testing
    login_expiry_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OAuthApp(Base):
    """The Google or Facebook app this organization registered. The client id is shown; the secret is sealed."""

    __tablename__ = "oauth_apps"
    __table_args__ = (UniqueConstraint("org_id", "provider"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    provider: Mapped[str] = mapped_column(String(20))  # google | facebook
    client_id: Mapped[str] = mapped_column(String(300), default="")
    sealed: Mapped[str] = mapped_column(Text, default="")


class PendingPick(Base):
    """Pages a Facebook sign-in found when there was more than one: the person chooses, then this is deleted."""

    __tablename__ = "pending_picks"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    nonce: Mapped[str] = mapped_column(String(40), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    pages: Mapped[list] = mapped_column(JSON, default=list)  # id and name only
    sealed: Mapped[str] = mapped_column(Text, default="")  # page id -> page token


class Delivery(Base):
    """The receipt for one channel of one calendar entry. Never deleted."""

    __tablename__ = "deliveries"
    __table_args__ = (UniqueConstraint("entry_id", "channel_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("calendar_entries.id"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id"))
    # sending | sent | failed | skipped | unknown (was mid-send when the server stopped; a person decides)
    status: Mapped[str] = mapped_column(String(20), default="sending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Broadcast(Base):
    """A recording going out live: one per calendar entry. Its status moves one way and a completed one is final."""

    __tablename__ = "broadcasts"
    __table_args__ = (UniqueConstraint("entry_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("calendar_entries.id"))
    revision_id: Mapped[int] = mapped_column(ForeignKey("revisions.id"))  # the approved text it goes out with
    media_id: Mapped[int] = mapped_column(ForeignKey("media_items.id"))
    publish_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    privacy: Mapped[str] = mapped_column(String(20), default="public")  # public | unlisted | private
    # scheduled | priming | primed | starting | live | finalizing | completed | recovery_required | canceled
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    duration_s: Mapped[float | None] = mapped_column(nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    receipt: Mapped[dict] = mapped_column(JSON, default=dict)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)  # pre-flight results by stage
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BroadcastDestination(Base):
    """One channel of one broadcast: its platform event, its sealed stream address and its live health."""

    __tablename__ = "broadcast_destinations"
    __table_args__ = (UniqueConstraint("broadcast_id", "channel_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    # pending | primed | live | retrying | reconnecting | ended | failed
    status: Mapped[str] = mapped_column(String(20), default="pending")
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    watch_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sealed: Mapped[str] = mapped_column(Text, default="")  # stream address and key, never shown
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LiveComment(Base):
    """A comment read from a live chat or a live video while a service is on air (control room). Nothing is posted
    back on its own: a person may write one reply (``reply_*``), sent once to the chat or video it came from."""

    __tablename__ = "live_comments"
    __table_args__ = (UniqueConstraint("broadcast_id", "channel_id", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    platform: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(200))
    author: Mapped[str] = mapped_column(String(200), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    prayer: Mapped[bool] = mapped_column(Boolean, default=False)  # marked by the words, or by a person
    prayer_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # One reply from the control room. reply_state: "" (none), "sending" (claimed), "sent", "failed" (the platform
    # refused: safe to try again) or "unknown" (no clear answer: a person checks the chat before sending again).
    reply_state: Mapped[str] = mapped_column(String(20), default="", server_default="")
    reply_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    reply_error: Mapped[str] = mapped_column(Text, default="", server_default="")
    reply_external_id: Mapped[str] = mapped_column(String(200), default="", server_default="")
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replied_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ReachStat(Base):
    """How many people one channel of one broadcast reached: viewers while it was live (read about once a minute) and
    views of the replay afterwards (read a few times over the next week). Read-only numbers from the platform; a read
    that fails keeps the last numbers and says why."""

    __tablename__ = "reach_stats"
    __table_args__ = (UniqueConstraint("broadcast_id", "channel_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    provider: Mapped[str] = mapped_column(String(20))
    live_now: Mapped[int | None] = mapped_column(Integer, nullable=True)   # viewers at the last live read
    peak_live: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the most seen at one read
    peak_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    views_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # only a successful view count
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)      # total views of the video (live and replay)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_id: Mapped[str | None] = mapped_column(String(200), nullable=True)  # Facebook: the replay's own video id
    live_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reads: Mapped[int] = mapped_column(Integer, default=0)  # replay reads done (a few in the week after)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditEvent(Base):
    """Append-only record of who did what."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    subject: Mapped[str] = mapped_column(String(100), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AddonToken(Base):
    """A login for one add-on process. Only the hash is kept; the token is shown once. Scopes never include approval."""

    __tablename__ = "addon_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    kinds: Mapped[list] = mapped_column(JSON, default=list)  # job kinds this add-on takes
    # Set for an add-on that ships with this server (addons.BUNDLED): its key is handed over through a file, not pasted.
    bundle: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Job(Base):
    """Work for an add-on. Leased with a deadline and a heartbeat; an expired lease goes back to the queue."""

    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(60), index=True)
    subject: Mapped[dict] = mapped_column(JSON, default=dict)  # e.g. {"media_id": 3}
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued | leased | succeeded | failed | canceled
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    lease_owner: Mapped[int | None] = mapped_column(Integer, nullable=True)  # AddonToken id
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    progress: Mapped[float] = mapped_column(default=0.0)
    stage: Mapped[str | None] = mapped_column(String(200), nullable=True)  # plain words on what the add-on is doing now
    worker: Mapped[str | None] = mapped_column(String(120), nullable=True)  # which add-on / computer holds the lease
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)  # why the last try stopped (kept while it waits for the next)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # An owner or admin said "Start now": the job skips the app's own holds (a service near, the wait before a retry).
    forced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    forced_by: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Event(Base):
    """Something that happened, for add-ons to follow by cursor. Append-only."""

    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(60))
    subject: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AddonSetting(Base):
    """What a person set for an included add-on (the AI provider and its key). Sealed; only that add-on reads it back."""

    __tablename__ = "addon_settings"
    __table_args__ = (UniqueConstraint("org_id", "bundle"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    bundle: Mapped[str] = mapped_column(String(40))
    sealed: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProfileVersion(Base):
    """A versioned profile a person approves (the brand voice). An approved version never changes; editing
    starts a draft that copies it, and approval names the exact draft seen (its rev and number of saves)."""

    __tablename__ = "profile_versions"
    __table_args__ = (UniqueConstraint("org_id", "scope", "rev"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    scope: Mapped[str] = mapped_column(String(40))  # brand
    rev: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | superseded | discarded
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    edits: Mapped[int] = mapped_column(Integer, default=0)
    based_on_rev: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AlertSetting(Base):
    """Where this organization's alerts go (Telegram, email) and which kinds are on. The bot token and the
    mail password are sealed and never returned."""

    __tablename__ = "alert_settings"
    __table_args__ = (UniqueConstraint("org_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    sealed: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Alert(Base):
    """One message the team was told: made once from an audit event, then sent to each outlet once."""

    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("audit_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    audit_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None for tests and samples
    kind: Mapped[str] = mapped_column(String(20))  # problem | update
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    entry_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the calendar entry it is about
    delivery: Mapped[dict] = mapped_column(JSON, default=dict)  # outlet -> "sent" | "failed: ..."
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AskPlan(Base):
    """What Ask urPost proposed for one sentence. "Do it" runs exactly these checked steps, never anything a browser sends."""

    __tablename__ = "ask_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(String(600))
    say: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[list] = mapped_column(JSON, default=list)  # {action, params, label, ok, why, status, error, undo}
    ignored: Mapped[int] = mapped_column(Integer, default=0)  # asked for, but not something Ask may do
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed | done | undone | dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Design(Base):
    """A picture made in the designer (a thumbnail, a title card). The layout is kept so it can be opened and
    changed; each save renders a new library image, and the design points at the newest one."""

    __tablename__ = "designs"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    doc: Mapped[dict] = mapped_column(JSON, default=dict)  # background and layers, in the design's own pixels
    media_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the image the last save rendered
    version: Mapped[int] = mapped_column(Integer, default=1)  # bumped by each save, so two editors can't overwrite each other
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    create_key: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    template_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the template it was started from (additive)
    # Batch 3 (additive): the schedule it belongs to, a few words to find it by, and the pictures earlier saves left in
    # use (content kept them), so "used on" still finds a thumbnail after it was changed.
    series_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    past_media: Mapped[list | None] = mapped_column(JSON, nullable=True)


class BrandKit(Base):
    """The look every template, auto-design and generated image starts from: colours, two fonts and a logo.
    One row per organization. Changing it never touches a saved design or an approved thumbnail."""

    __tablename__ = "brand_kits"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), unique=True, index=True)
    colors: Mapped[dict] = mapped_column(JSON, default=dict)  # primary, accent, light, dark: "#rrggbb"
    heading_font: Mapped[str] = mapped_column(String(20), default="bricolage")
    body_font: Mapped[str] = mapped_column(String(20), default="instrument")
    logo_media_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class DesignTemplate(Base):
    """A reusable layout. Text and picture layers can carry a slot name (title, subtitle, speaker, date, photo, logo),
    so a new design fills the slots with its own words and picture and keeps the look."""

    __tablename__ = "design_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    doc: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Additive (Dec 2, 2026): a template is changed in place with "Update template"; the version stops a stale editor
    # saving over a newer change. Removing it sets removed_at (Recently removed, 30 days); it is never erased by urPost.
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StreamboxKey(Base):
    """What the streambox is given to push to. The secret is shown once and only its hash is kept. A standing key
    (slot_id null) is matched to a schedule by the time the feed arrives; a per-slot key always means that slot."""

    __tablename__ = "streambox_keys"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    slot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    label: Mapped[str] = mapped_column(String(200), default="")
    secret_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StreamboxFeed(Base):
    """One push from the streambox: recorded without re-encoding, then made into a library recording."""

    __tablename__ = "streambox_feeds"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    key_id: Mapped[int] = mapped_column(Integer, index=True)
    # receiving | finishing | done | failed
    status: Mapped[str] = mapped_column(String(20), default="receiving", index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    series_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the schedule that was running
    matched_slot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the occurrence it was recorded during
    override_slot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # a person chose where it airs
    override_library: Mapped[bool] = mapped_column(Boolean, default=False)  # a person chose to keep it in the library
    media_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    asked: Mapped[bool] = mapped_column(Boolean, default=False)  # the team was asked where it goes
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)  # codecs, duration, segment count


class TranscriptReview(Base):
    """A check of one transcript before it is used (proofread.py): places the church's AI thinks were misheard, and
    words the speech tool itself wasn't sure of, each with a suggestion. A person accepts, edits or keeps each one;
    saving writes the corrected words into the transcript and may teach the brand voice's transcript fixes."""

    __tablename__ = "transcript_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    recording_id: Mapped[int] = mapped_column(Integer, index=True)
    transcript_id: Mapped[int] = mapped_column(Integer, index=True)
    job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | saved | clean (nothing to check) | stale
    items: Mapped[list] = mapped_column(JSON, default=list)
    model: Mapped[str] = mapped_column(String(120), default="")  # the AI that suggested; empty: only the speech tool's doubts
    then_content_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # a cinematic version waits for this check
    then_by: Mapped[str] = mapped_column(String(20), default="person")
    result: Mapped[dict] = mapped_column(JSON, default=dict)  # what saving changed and taught
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    saved_by: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ContentPlan(Base):
    """What a set of posts is for: a goal, a short brief, the dates it runs and the channels it uses. A post written on
    its own is a plan with one item; a campaign (later) is the same plan with a cadence and many items, so nothing about
    posts changes when campaigns arrive. A plan never approves or schedules anything: each item is still approved."""

    __tablename__ = "content_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="single")  # single | campaign
    name: Mapped[str] = mapped_column(String(200), default="")
    goal: Mapped[str] = mapped_column(String(30), default="other")  # plans.GOALS
    brief: Mapped[str] = mapped_column(Text, default="")  # who it is for, what to say, in the person's words
    starts_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    channels: Mapped[list] = mapped_column(JSON, default=list)  # platforms it writes for: facebook | instagram | youtube
    cadence: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # campaigns: how often and on which days (not used yet)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShareLink(Base):
    """A private link to look at or listen to something without signing in: one library file, one post, or a whole
    service (its recording, thumbnail, words, clips, transcript and the posts made from it). Only the hash of the link's
    secret is used to find it; a sealed copy lets the person who made it copy it again. It ends at `expires_at`, or
    when a person turns it off, and it never shows more than the people who can sign in see."""

    __tablename__ = "share_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # media | post | service
    media_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    label: Mapped[str] = mapped_column(String(120), default="")  # who it is for, in the sharer's words
    allow_download: Mapped[bool] = mapped_column(Boolean, default=False)
    # Version ids and file checksums visible to this particular private link, never a token or a path.
    preview: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    token_sealed: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opens: Mapped[int] = mapped_column(Integer, default=0)
    first_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StudioOrigin(Base):
    """Server-owned provenance. Client-editable revision metadata cannot override the link to reviewed speech."""

    __tablename__ = "studio_origins"
    __table_args__ = (UniqueConstraint("org_id", "signature"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    source_id: Mapped[int] = mapped_column(Integer, index=True)
    source_rev: Mapped[int] = mapped_column(Integer)
    source_created: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_id: Mapped[int] = mapped_column(Integer, index=True)
    signature: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32))
    proof: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WorkRequest(Base):
    """A private request about one immutable revision or a specific date still waiting for a recording."""

    __tablename__ = "work_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    content_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rev: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    task: Mapped[str] = mapped_column(String(40))
    assignee: Mapped[int] = mapped_column(Integer)
    requested_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="open")
    messages: Mapped[list] = mapped_column(JSON, default=list)


class WorkspaceNote(Base):
    """One account's unfinished work or an explicitly shared team setting. Each API owns its schema."""

    __tablename__ = "workspace_notes"
    __table_args__ = (UniqueConstraint("org_id", "user_id", "topic", "subject"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[int] = mapped_column(Integer)  # 0 is shared, positive is private
    topic: Mapped[str] = mapped_column(String(48))
    subject: Mapped[str] = mapped_column(String(128), default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_by: Mapped[int] = mapped_column(Integer)


class ServerState(Base):
    """Small values the server keeps for itself, such as how far the alerts have read. Not organization data."""

    __tablename__ = "server_state"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


# Tables that hold one organization's data. scope.py and the tests rely on this list.
ORG_OWNED = (
    Membership, MediaItem, ContentItem, Revision, Approval, CalendarEntry, Channel, Delivery, Broadcast,
    BroadcastDestination, AuditEvent, OAuthApp, PendingPick, AddonToken, Job, Event, AddonSetting, ProfileVersion,
    AlertSetting, Alert, AskPlan, Upload, Design, BrandKit, DesignTemplate, Series, Slot, StreamboxKey, StreamboxFeed, LiveComment, Invite,
    TranscriptReview, ContentPlan, ShareLink, ReachStat, Service, AirHide, WorkspaceNote, WorkRequest, StudioOrigin,
)


# ---- What airs carries forward ------------------------------------------------------------------------------------
# A new revision starts from how the one before it airs (airs.py): saving new words never drops a blackout or a trim.
# Done here, at the one place every revision passes through, so no writer (people, add-ons, the streambox, the
# cinematic version, the video link) can forget it. A writer that sets `airs` itself keeps its own value.
from sqlalchemy import event, select  # noqa: E402
from sqlalchemy.orm import Session as _Session  # noqa: E402


@event.listens_for(_Session, "before_flush")
def _carry_airs(session, _ctx, _instances) -> None:  # noqa: ANN001
    for obj in list(session.new):
        if not isinstance(obj, Revision) or obj.airs is not None or not obj.content_id or (obj.rev or 0) <= 1:
            continue
        with session.no_autoflush:
            prev = session.scalars(select(Revision).where(Revision.content_id == obj.content_id, Revision.rev < obj.rev)
                                   .order_by(Revision.rev.desc()).limit(1)).first()
        if prev is not None and prev.airs is not None:
            obj.airs = json_copy(prev.airs)


def json_copy(v):  # noqa: ANN001, ANN201
    import json
    return json.loads(json.dumps(v))
