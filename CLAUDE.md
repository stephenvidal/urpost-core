# urPost Core: context for development sessions

The lean base of urPost (see README.md and docs/BLUEPRINT.md). Owner: Stephen Vidal. Production runs on `stephenvidal/urpost-hub`; this repo never touches it. Cutover only after a clean live church service on core.

## Stack
Python 3.11+, FastAPI, SQLAlchemy 2, SQLite WAL, uv. Web: React 19 + Vite + TypeScript in `web/`, built into `web/dist` and served by the server. Tests: `cd server && uv sync && uv run pytest -q tests`. Web check: `cd web && npm ci && npm run build`.

## Rules that never bend
1. Approvals bind to a revision. A revision is never edited; an edit writes the next one, which needs approval again. Add-ons and AI write drafts only and never approve.
2. Schema changes are additive (`db.add_missing_columns`): no drops, no rewrites.
3. Secrets are sealed, never shown in UI, logs, events or prompts. Never print or commit `.env`, `data/` or keys.
4. Broadcasts: a slot starts once (conditional UPDATE claim); completed slots are final; channel identity checked before going live; every opened platform event closed; a receipt always written.
5. Posts never double-send; a post late by more than 2 h is held; an unknown state after restart waits for a person. When an outside outcome is unclear, ask the platform, never retry blind.
6. Organization data is reached only through `scope.Scope`. Routes in `api/` never query an org-owned model directly; `tests/test_scope.py` enforces it. New org-owned tables go in `models.ORG_OWNED`.

## Publishing (built)
`publisher.py` sends due calendar entries to channels (`platforms/`: Facebook Page text and photo, and a Test provider that records). Same contracts as the hub: conditional-UPDATE claim, one Delivery receipt per channel, hold if over 2 h late, unknown after a restart until a person decides, only the approved revision's text. A channel must have had its login checked (`connected`) before anything is sent to it. Not built yet: YouTube and Instagram posts, live broadcasts (port `broadcast/` from urpost-hub with its tests), OAuth connect flows (tokens are pasted for now).

## UI
Premium, calm, phone-first (Stephen: better than the hub's). Navy for structure, gold leaf only as the small "next" accent, red only for live and errors; Bricolage Grotesque + Instrument Sans (bundled). Tokens and light/dark live in `web/src/styles.css`; shared pieces in `ui.tsx`; shared state in `store.ts`. Bottom nav on phones, left rail from 960px; sheets become a right drawer on desktop. Times are always the organization's zone. Check every screen at 390px and desktop, light and dark.

## Working agreements
- Show something visible early; every screen works at phone width.
- Be straight about what is verified and what is not.
- For each finished change: commit, push, open a PR. Merge only when Stephen says so.
