# urPost Core: blueprint (draft for review)

Draft 1, 2026-10-18. Edit freely; nothing is built until this is agreed.

## 1. Goal

A small, dependable base that does five things well, built for one church first
(RORE) so the real workflow shapes it, and shaped so that hosting many
organizations later is a deployment choice, not a rewrite.

Reference products: Mixpost, Postiz, Buffer, Hootsuite (scheduling, calendar,
approvals, per-platform publishing). What none of them do, and urPost keeps:
unattended live broadcasts from a recording, with receipts.

Out of scope for the first phases: other networks (X, LinkedIn, Threads, TikTok),
billing, plans, comment inbox, analytics dashboards.

## 2. What is in the base

| Area | Contents |
|---|---|
| Organization and people | Organizations, members, roles (owner, admin, producer, reviewer, viewer), sessions, API tokens for add-ons |
| Library | Media items (recordings, images, documents), upload/import, storage, probe and thumbnails |
| Content and approvals | Posts and broadcast descriptions as **revisions**; a person approves one exact revision; edits make a new revision |
| Calendar | Posts and broadcast slots on one calendar, series, weekly rhythm, time zone per organization |
| Publishing | YouTube, Facebook, Instagram posts; YouTube and Facebook live broadcasts; per-publication receipts |
| Connections | OAuth/token storage sealed with Fernet, identity checks before anything goes out |
| Alerts | Telegram and email for failures, drops and decisions needed |
| Job queue and events | The one extension point (section 4) |

## 3. Rules carried over (never bend)

From the production hub's rules, unchanged:

1. Approvals bind to a revision; an approved revision never changes; AI and add-ons can only create drafts.
2. Additive schema changes only; old databases keep working.
3. Secrets sealed, never shown in UI, logs, events or prompts.
4. Broadcasts: conditional-UPDATE claim so a slot starts once; completed slots final; channel identity checked first; every opened platform event closed; a receipt always written; timeout is recording length + 300 s.
5. Posts never double-send. Late by more than 2 h means held. Unknown state after restart waits for a person.
6. Unclear outcome: ask the platform, never retry blind.

New for core: every table that holds organization data carries `org_id` from day one, and every query goes through one scoped session helper, so a missed filter is a test failure, not a leak.

## 4. How add-ons plug in

An add-on is a separate process (worker or service) that never touches the core database or files directly. It uses three things:

- **Jobs.** Core enqueues typed jobs (`transcribe`, `clip.render`, `draft.package`...). An add-on registers the kinds it handles, leases a job, heartbeats, posts the result. Same lease model the production hub uses today.
- **Events.** Core emits events (`media.ready`, `revision.approved`, `broadcast.ended`) over SSE and signed webhooks. Add-ons subscribe to what they need.
- **API with scoped tokens.** An add-on token is limited to named scopes (read media, create draft revisions, attach derived files). There is no scope that approves anything.

Result: turning an add-on off removes a feature without touching broadcasts. An add-on crash cannot hurt Sunday.

Add-on list: AI drafts + brand voice, transcripts, clips, audio repair, blog/study notes + website embed, thumbnails/image studio, video editor, stats sync.

## 5. Reuse from urpost-hub

Production code is about 14,000 lines of Python plus a React PWA. Plan, by area:

| Reuse nearly as is (proven in real services) | Port with cleanup | Becomes an add-on |
|---|---|---|
| `broadcast/` publisher, preflight, YouTube, Facebook, http (about 1,600 lines) | `models.py`, `schedule.py`, `versions.py` (add `org_id`, split into modules) | `ai.py`, `drafts.py`, `brand.py`, `studynotes.py`, `postplan.py`, `textvars.py` |
| `crypto.py`, `notify.py`, `healthcheck.py`, `backup.py` | `posts.py`, `posting.py`, `social/` (YouTube, Meta; Instagram verified in tests) | `transcripts.py`, `clips.py`, `thumbs.py`, `audio_repair.py`, `worker/audiofix.py` |
| Tests: `fake_platforms.py`, `test_broadcast.py`, `test_reliability.py` | `api/` routes, `web/` screens: Today, Calendar, Library, SlotSheet, Compose, Settings, Team | Studio, BrandVoice, AudioRepair, Thumbnails, WeeklyPosts, TextVars screens |

Principle: copy tested behavior and its tests together; do not copy a file without its tests.

## 6. Stack

Same as production so skills and code transfer: Python 3.11, FastAPI, SQLAlchemy 2, SQLite WAL (Postgres-ready by avoiding SQLite-only features), uv; React 19 + Vite + TypeScript PWA; one Docker image; Compose. Phone width first.

## 7. Phases

1. **Skeleton:** repo, CI, auth, orgs, roles, library, revisions and approvals, calendar. No platforms yet.
2. **Publishing:** posts to YouTube, Facebook, Instagram; live broadcasts; receipts. Verified on the Test channel and RORE Test Page only.
3. **Add-on contract:** jobs, events, scoped tokens, one reference worker.
4. **First add-ons:** transcripts, then AI drafts and brand voice; then clips, blog, the rest, in the order the church needs them.
5. **Cutover:** migrate RORE from urpost-hub when core + needed add-ons reach parity, with the old hub as fallback.

## 8. Decisions I need from you

1. Instagram first-class in phase 2 (feed post, Reel), or phase 2 ships YouTube and Facebook with Instagram right after?
2. Is SQLite fine for now, with Postgres only when hosting multiple organizations?
3. Add-ons as separate containers in one Compose file (my recommendation), or in-process plugins?
4. Cutover rule: core replaces urpost-hub only after a clean live church service on it, as the production hub did?
