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
`publisher.py` sends due calendar entries to channels (`platforms/`: Facebook Page text and photo, and a Test provider that records). Same contracts as the hub: conditional-UPDATE claim, one Delivery receipt per channel, hold if over 2 h late, unknown after a restart until a person decides, only the approved revision's text. A channel must have had its login checked (`connected`) before anything is sent to it. Instagram posts are built (`platforms/instagram.py`, see below). YouTube video posts are built (see below). Not built yet: the website player, live thumbnails, Facebook backup ingest.

## Live broadcasts (built, Oct 18, 2026)
A `broadcast`-kind content item with a library recording, scheduled on the calendar to channels that take a live stream, goes out live. `broadcast/engine.py` (`Broadcaster`) is the hub's proven publisher ported to core's models: one `Broadcast` per calendar entry (conditional-UPDATE claim, only while the exact approved revision is still approved), one `BroadcastDestination` per channel, one service clock, reconnects with backoff, ingest rotation then event re-creation, late joins, stall/lag/overrun detection, restart pick-up at the clock's position, optional YouTube backup feed (`URPOST_YOUTUBE_BACKUP_FEED`), honest receipts (`ended`/`interrupted`/`failed`) written as Deliveries so the calendar shows them. `broadcast/youtube.py` and `facebook.py` are the live providers; `preflight.py` runs the day before, an hour before, 15 minutes before and on request. A missed start (over 15 min) holds the entry for a person; nothing goes live late. Live entries are skipped by the post publisher and can't be retried. Stream keys are masked everywhere (`platforms.http.mask_stream_urls`) and never returned by the API. Tests: `test_broadcast.py`, `test_reliability.py` (the Oct 6 lessons), `test_live_platforms.py` (YouTube/Facebook against fake APIs; no real platform has been run from core yet). Channel logins for kinds with more than a token (YouTube: `client_id`, `client_secret`, `refresh_token`; custom stream: `url`, `key`) go in `secrets` when adding a channel. Not ported yet: the website player, live thumbnails, Facebook backup ingest.

## Sign-in to connect channels (built, Oct 18, 2026)
`api/connect.py`: each organization registers its own Google and Facebook app once (Channels › Add › YouTube or Facebook Page) and its client id and secret are stored in `oauth_apps` (secret sealed, never returned). The sign-in link carries a sealed, expiring state naming the person and organization; the callback completes only for that same signed-in person with `channels.manage`. Google gives a refresh token (`youtube.exchange_code`); Facebook trades the code for a long-lived user token and lists Pages: one Page connects at once, several go to `pending_picks` and the person picks one (the callback sends the browser back to `/?connected=`, `?error=` or `?fbpick=`, which the app shows once and clears). Connecting the same account again refreshes its login. Pasting a key or Page token still works. Set `URPOST_PUBLIC_URL` so the redirect address is the public one. Tests: `test_connect.py` (fakes only; no real Google or Facebook sign-in has been run from core).

## Instagram (built, Oct 18, 2026)
`platforms/instagram.py` posts a picture, or a video as a Reel that also shows in the feed, to a professional account linked to a Facebook Page, with the Page's token. Instagram fetches the media itself, so the hub makes a temporary public link per send (`storage.public_media_url`: a sealed token naming the organization and file, 6 hours, served by the one unauthenticated route `api/public.py`) and needs an https `URPOST_PUBLIC_URL`; without it the post fails at once with nothing created on Instagram. It creates a container, polls until processed, then publishes; a container that errors is final and never published; text alone is skipped (no text posts on Instagram). Connecting a Facebook Page also connects its linked Instagram account. Tests: `test_instagram.py` (fake Instagram only; nothing real has been posted from core).

## YouTube video posts (built, Oct 18, 2026)
`platforms/youtube.py` uploads a library video to the connected YouTube channel (same login as live broadcasts) with the approved text as title and description and the entry's `privacy` (public, unlisted or private; asked for in the Schedule sheet when YouTube is ticked). Text or pictures are skipped for YouTube. The file streams up in chunks over a resumable session. A failure before any bytes arrive is retried; one that breaks while bytes are going up is never retried blindly: the hub asks YouTube about that exact upload (status check). Finished means it is recorded as sent, unfinished means a fresh attempt is safe, and when even that can't be answered the delivery fails with words telling a person to check YouTube Studio and mark it sent or send it again. Tests: `test_youtube_posts.py` (fake YouTube only; nothing real has been uploaded from core). `calendar_entries.privacy` is a new additive column.

## UI
Premium, calm, phone-first (Stephen: better than the hub's). Navy for structure, gold leaf only as the small "next" accent, red only for live and errors; Bricolage Grotesque + Instrument Sans (bundled). Tokens and light/dark live in `web/src/styles.css`; shared pieces in `ui.tsx`; shared state in `store.ts`. Bottom nav on phones, left rail from 960px; sheets become a right drawer on desktop. Times are always the organization's zone. Check every screen at 390px and desktop, light and dark.

## Working agreements
- Show something visible early; every screen works at phone width.
- Be straight about what is verified and what is not.
- For each finished change: commit, push, open a PR. Merge only when Stephen says so.
