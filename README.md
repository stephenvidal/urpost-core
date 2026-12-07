# urPost Core

A self-hosted media hub for a church multimedia team. urPost turns **pre-recorded services into unattended live broadcasts** on YouTube and Facebook, then helps the team make and schedule the posts around them: titles, clip captions, study notes, pictures and thumbnails, all in the church's own voice. Nothing goes out until a person has approved the exact words, video and thumbnail.

It is built for one organization (Realms of Revelation Ecclesia, "RORE") and shaped so another church can run its own copy. There are no plans or paywalls.

> **Status:** feature-complete for the restart milestones M1 to M5 plus the pre-cutover polish. Rehearsed on test channels; the first real church service from core waits for the owner's go (see [docs/restart/CUTOVER.md](docs/restart/CUTOVER.md)). Production still runs on [`urpost-hub`](https://github.com/stephenvidal/urpost-hub), which this repo never touches.

## What it does

**Services and live broadcasts**
- Weekly (or one-off) schedules for services, studies and specials, with default title, speaker and description; dates wait for a recording.
- A recording becomes a live broadcast on its date: one service clock, reconnects with backoff, ingest rotation, late joins, restart pick-up, optional YouTube backup feed, and an honest receipt (`ended`, `interrupted`, `failed`) for every destination.
- Pre-flight checks the day before, an hour before, 15 minutes before and on request.
- **Streambox ingest:** the church's hardware encoder pushes RTMP to a MediaMTX receiver; the recording is filed and attached to the right service slot automatically, optionally copied to Cloudflare R2.
- **Control room** for Sunday: health per destination, stop or rejoin one destination, end early, a plain-words log, live comments with prayer-request flags, and **Plan B** (a kit for going live by hand).
- A Cloudflare Worker **heartbeat** watches the app from outside and alerts through Telegram.
- A website player (`/embed/<slug>`) shows the live service or a countdown, ready to paste into the church site.

**Posts, voice and pictures**
- Posts to Facebook Pages, Instagram (pictures and Reels) and YouTube uploads, on a calendar and a Kanban-style board (To review, Ready to schedule, Scheduled, Sent).
- **Post plans** per schedule suggest when each video post, clip and study note should go out after a service airs.
- **Brand voice:** four plain cards (who we are, how we sound, per channel, examples), a live sample post, and "teach the voice" from posts you like. A person approves each version.
- **AI drafts** (add-on): a video post, clip captions and study notes from the transcript, written in the approved voice. Bring your own key (Anthropic, OpenAI or any compatible server).
- **Generated pictures** from your own image-service key, with a switch to allow only backgrounds and typography, and a monthly cap.
- **Ask urPost** (Ctrl/Cmd K): instant search, plus short sentences turned into a plan you confirm with "Do it" and can Undo. It can never approve, go live, or delete for good.

**Studio**
- A designer for thumbnails and title cards (YouTube, square, portrait, story), nine standard and eight artistic templates, a brand kit (colours, fonts, logo), and fields that fill in from the service.
- **Auto design** in the thumbnail builder offers looks built from the service's words and picture; a schedule can remember its look so next week starts from it.

**Team and safety**
- Roles: Owner, Admin, Producer, Contributor, Reviewer, Viewer and a read-only Monitor. Only an Owner or Admin approves.
- Invite links by email, your account page, a "Get set up" checklist, in-app help on every page, and church-wide defaults.
- Anything that can be added can be edited or removed; removals have Undo and a 30-day Recently removed list.
- Alerts to Telegram and email, nightly backups, optional encrypted off-site copies in R2, and a "Ready for a real service?" page.

## The rules that never bend

1. **Approvals bind to a revision.** A revision is never edited; an edit writes the next one, which needs approval again. Add-ons and AI write drafts only.
2. **Schema changes are additive.** No drops, no rewrites.
3. **Secrets are sealed** and never shown in the UI, logs, events or prompts.
4. **Broadcasts start once**, completed slots are final, channel identity is checked before going live, every opened platform event is closed, and a receipt is always written.
5. **Posts never double-send.** Over 2 hours late is held; an unknown state after a restart waits for a person; when an outcome is unclear, ask the platform, never retry blind.
6. **Organization data is reached only through `scope.Scope`.**

The full list, with every built feature's details, is in [docs/modules/](docs/modules/) (one page per module), [docs/CHANGELOG.md](docs/CHANGELOG.md) and, for what has really run, [docs/VERIFY.md](docs/VERIFY.md).

## Architecture

```
 Browser (React app)  ──►  FastAPI server  ──►  SQLite (WAL)  +  media on disk
                              │   ▲
        background threads:   │   │ HTTPS + bearer token (outgoing only)
        Broadcaster, publisher│   │
        Alerter, series,      ▼   │
        streambox, comments   Add-ons: transcripts, AI drafts, clips, NAS
                              │
   MediaMTX :1935 ◄── streambox (RTMP)         YouTube · Facebook · Instagram
   Caddy front :8291 · Cloudflare tunnel · R2 · heartbeat Worker
```

| Part | Where |
|---|---|
| Server: Python 3.11+, FastAPI, SQLAlchemy 2, SQLite WAL, managed with [uv](https://docs.astral.sh/uv/) | `server/urpostcore/` (`api/` routes, `broadcast/` live engine, `platforms/` channel providers) |
| Web app: React 19, Vite, TypeScript; built to `web/dist` and served by the server | `web/src/` |
| Add-ons: separate processes that speak only HTTP with a scoped token and can never approve | `addons/` ([docs/REMOTE-ADDONS.md](docs/REMOTE-ADDONS.md)) |
| Deployment: Docker image, Compose, auto-deploy timer, Caddy, MediaMTX, Cloudflare Worker | `Dockerfile`, `compose.yaml`, `deploy/` |
| Ops tasks for the server operator | `ops/hermes/` |

Organization data is only reached through `scope.Scope`; add-ons read and write through the published job and event contract. See [docs/BLUEPRINT.md](docs/BLUEPRINT.md).

## Quick start (local)

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+, and ffmpeg for broadcast and clip work.

```bash
cd web && npm ci && npm run build          # builds the app into web/dist
cd ../server && uv sync
URPOST_DATA_DIR=./data uv run urpost-core  # app at http://127.0.0.1:8200, API docs at /docs
```

Open the app and create the first owner account. For web development with hot reload, run the server as above, then `cd web && npm run dev` (port 5174).

## Configuration

Every setting is an environment variable with the `URPOST_` prefix (see `server/urpostcore/config.py`), typically in a private env file that is never committed.

**The rule:** anything that is an address, key or token can be set either in the env file **or in the app's Settings** (sealed, shown only as "set" or "not set"), so it can be supplied on a running app without editing a file. Prefer the app for logins and API keys.

Common settings:

| Variable | Purpose |
|---|---|
| `URPOST_DATA_DIR` | Database, media and the sealing key (keep it backed up) |
| `URPOST_PUBLIC_URL` | The public https address: OAuth redirects, alert links, Instagram media links |
| `URPOST_SECURE_COOKIES` | `true` behind https |
| `URPOST_BASIC_VIEWER` | Allow a read-only Viewer or Monitor account to use HTTP Basic (GET only) |
| `URPOST_UPLOAD_LIMIT_MB` | Largest library upload |
| `URPOST_AI_*`, `URPOST_IMAGE_API_*`, `URPOST_R2_*` | Fallbacks for the AI, picture and R2 logins that are normally saved in the app |

Channels (YouTube, Facebook Page, Instagram) are connected in the app with Google or Facebook sign-in or by pasting a key. Never commit `.env`, `data/` or keys.

## Tests

```bash
cd server && uv sync && uv run pytest -q tests     # Python (needs ffmpeg)
cd web && npm ci && npm run build                  # type-check and build the app
```

Tests never touch real platforms; they use fakes in `server/tests/fake_platforms.py`. Some web tests drive a real browser against a fake API (see `web/tests/`).

## Deploying

CI builds the production image, starts it and waits for healthy; on `main` it pushes `ghcr.io/stephenvidal/urpost-core:<commit>` and moves the `deploy` branch. A timer on the VPS pulls that exact image only when nothing is on air or starting within 120 minutes, backs up, switches, and rolls back by itself if unhealthy. Pause it with `touch /opt/urpost-core/autodeploy/paused`.

Add-ons can run on another computer (for example a GPU machine at church) over outgoing HTTPS only: see [deploy/church-pc/](deploy/church-pc/).

## Operations

- [docs/DEPLOY.md](docs/DEPLOY.md): one-time VPS setup, auto-deploy, backups and restore.
- [docs/restart/CUTOVER.md](docs/restart/CUTOVER.md): the order of steps for the first real church service, and the rollback.
- `ops/hermes/`: work that needs the servers goes through a task queue. A task is a markdown file in `ops/hermes/inbox/`; the operator (Hermes) runs it and writes a result on a `hermes/NNN` branch. Tasks never contain secrets. See [ops/hermes/README.md](ops/hermes/README.md).
- Never send rehearsals to the church channels; use the Test channel and the owner's personal channel.

## Documentation

| Document | What it covers |
|---|---|
| [CLAUDE.md](CLAUDE.md) | Short working context for development sessions; per-module detail in [docs/modules/](docs/modules/) |
| [docs/BLUEPRINT.md](docs/BLUEPRINT.md) | The base design and the add-on contract |
| [docs/restart/PLAN.md](docs/restart/PLAN.md) | The product and UX plan, milestones M1 to M7 |
| [docs/restart/prototype.html](docs/restart/prototype.html) | The approved clickable prototype (open in a browser) |
| [docs/DEPLOY.md](docs/DEPLOY.md) | VPS deployment runbook |
| [docs/REMOTE-ADDONS.md](docs/REMOTE-ADDONS.md) | Running add-ons on another computer |
| [docs/SERMON-ARTICLE-STANDARD.md](docs/SERMON-ARTICLE-STANDARD.md) | The standard for sermon study notes |

## Contributing

For each change: branch, commit, open a PR and let CI pass. Follow the rules above; schema changes must be additive and new org-owned tables go in `models.ORG_OWNED`. Every screen must work at phone width and on desktop, in light and dark.

## License

Private repository. All rights reserved by the owner, Stephen Vidal.
