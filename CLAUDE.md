# urPost Core: context for development sessions

urPost turns one approved church recording into the live service, the posts, the clips and the notes, with a volunteer
team and an approval trail. Owner: Stephen Vidal. **This repo is production**: Realms of Revelation Ecclesia (RORE) airs
its services from it since Dec 2, 2026 (`https://urpost-core.nsystems.live`). The old `stephenvidal/urpost-hub` is
retired. Direction: docs/BLUEPRINT.md and the Dec 7, 2026 review (phases 0 to 6, toward a hosted service for small churches).

Read this page, then the module page for what you are changing. This file stays short: the record of what was built
lives in `docs/modules/` and `docs/CHANGELOG.md`.

## Stack
Python 3.11+, FastAPI, SQLAlchemy 2, SQLite WAL, uv. Web: React 19 + Vite + TypeScript in `web/`, built into `web/dist`
and served by the server. One process runs the API and the background threads (publisher, broadcaster, alerts, series,
offload, streambox, comments, reach, limits, logins, cinematic, backups); live pushes are ffmpeg child processes.
Add-ons are separate containers that talk HTTP only. Tests: `cd server && uv sync && uv run pytest -q tests` (about
9 minutes; run only what you touched while working). Web: `cd web && npm ci && npm run build`; browser tests in `web/tests/`.

## Rules that never bend
1. Approvals bind to a revision. A revision is never edited; an edit writes the next one, which needs approval again. Add-ons and AI write drafts only and never approve.
2. Schema changes are additive (`db.add_missing_columns`): no drops, no rewrites.
3. Secrets are sealed, never shown in UI, logs, events or prompts. Never print or commit `.env`, `data/` or keys.
4. Broadcasts: a slot starts once (conditional UPDATE claim); completed slots are final; channel identity checked before going live; every opened platform event closed; a receipt always written.
5. Posts never double-send; a post late by more than 2 h is held; an unknown state after restart waits for a person. When an outside outcome is unclear, ask the platform, never retry blind.
6. Organization data is reached only through `scope.Scope`. Routes in `api/` never query an org-owned model directly; `tests/test_scope.py` enforces it. New org-owned tables go in `models.ORG_OWNED`.
7. **Never send a test to a church channel** (RORE YT, RORE FB, RORE IG). Tests use the Test provider, Stephen's personal YouTube channel (Unlisted), the RORE Test Facebook Page, and staging.

## Configuration rule (Stephen, Nov 25, 2026)
Anything configurable that is an address, key or token must be settable either in `private.env` or in the app (sealed when secret, shown only as set/not set), so it can be supplied on the public app for a test without editing a file. Prefer designs that need no secret in a file at all (as the streambox gate does).

## Where things are
| Module page | Owns |
|---|---|
| [org](docs/modules/org.md) | people, roles, sign-in, invites, church details, appearance, help, back button |
| [library](docs/modules/library.md) | uploads, files, NAS offload, storage rules, R2 copies |
| [content](docs/modules/content.md) | content items, revisions, approvals, post plans, the posts board, share links |
| [services](docs/modules/services.md) | schedules and slots, the calendar, one entry per service, the schedule wizard, Ready to air |
| [publishing](docs/modules/publishing.md) | the post publisher, Facebook/Instagram/YouTube posts, channel sign-in, login expiry |
| [live](docs/modules/live.md) | broadcaster, pre-flight, intro/closing, blackouts, control room, comments, Plan B, heartbeat, player, streambox |
| [studio](docs/modules/studio.md) | designer, templates, brand kit, thumbnails, generated pictures |
| [intelligence](docs/modules/intelligence.md) | brand voice, Ask urPost, AI post help, cinematic study, transcript check |
| [addons](docs/modules/addons.md) | the add-on contract and the included add-ons |
| [ops](docs/modules/ops.md) | deploy, staging, alerts, limits and status, backups |

Also: `docs/VERIFY.md` (what really ran vs. only met fakes, ranked by Sunday risk), `docs/CHANGELOG.md`,
`docs/DEPLOY.md`, `deploy/staging/README.md`, `deploy/logship/README.md`, `docs/STYLE-GUIDE.md`, `ops/hermes/README.md`.

## How a change reaches the church
Merge to `main` → CI (Python, web, ops checks, image built and started) pushes `ghcr.io/stephenvidal/urpost-core:<commit>`
and moves `deploy` → **staging** on the VPS deploys it and, after 30 healthy minutes and a smoke check, marks it proven →
**production** deploys only a proven commit, never within 120 minutes of a service, with a backup first and a rollback
by itself. `/api/health` reports `build` and `environment`. Claude cannot reach the VPS: work there is a Hermes task in
`ops/hermes/inbox/NNN-*.md` (Stephen says "run NNN"; results on branch `hermes/NNN`). Production can be read (GET only)
with the account in `URPOST_CORE_CODEX_USER`/`URPOST_CORE_CODEX_PASSWORD` (cloud sessions; it signs in as an admin, so use GETs only).

## UI
Premium, calm, phone-first. **The style guide is the source of truth: `docs/STYLE-GUIDE.md` (Nov 27, 2026, from the "urPost Advent" prototype); when code and guide disagree, change the guide first.** The accent is the brand colour (follows the church year by default); red means live or broken only. Tokens and light/dark live in `web/src/styles.css` (first-paint defaults) and are all derived in `web/src/theme.ts`; shared pieces in `ui.tsx`; shared state in `store.ts`. Bottom nav on phones (pinned on every page), left rail from 960px; sheets become a right drawer on desktop and never overflow a phone screen. Same height for the same role of button everywhere; cards use the standard padding. Times are always the organization's zone. Check every screen at 390px and desktop, light and dark.

## Working agreements
- Show something visible early; every screen works at phone width.
- Be straight about what is verified and what is not. Update `docs/VERIFY.md` when something first runs for real.
- Every change ships with local screenshots and a short "what to check in production".
- For each finished change: commit, push, open a PR. Merge only when Stephen says so.
- Record what you built on its module page (a dated `##` note at the end) and one line in `docs/CHANGELOG.md`. Don't grow this file.
