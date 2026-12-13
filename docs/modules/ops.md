# Operations: deploy, alerts, limits

Deploying to the VPS (CI image, autodeploy, staging, rollback), alerts to Telegram and e-mail, limits and status, health checks, backups.

**Code:** `alerts.py`, `limits.py`, `healthcheck.py`, `backup.py`, `offsite.py`; `api/alerts.py`, `api/limits.py`, `api/cutover.py`; `Dockerfile`, `compose.yaml`, `deploy/vps/`, `deploy/staging/`, `deploy/front/`, `deploy/logship/`, `.github/workflows/ci.yml`, `ops/hermes/`; web `screens/Alerts.tsx`, `Limits.tsx`, `Backups.tsx`, `Cutover.tsx`

What has really run and what has only met fakes is tracked in [docs/VERIFY.md](../VERIFY.md); a "not yet run" below may be out of date, VERIFY.md wins.

The notes below are the development record, moved here verbatim from CLAUDE.md on Dec 7, 2026 (oldest first). Add new notes at the end of the page that owns the code, and one line to [docs/CHANGELOG.md](../CHANGELOG.md).

## Deploying to the VPS (built, Oct 18, 2026; not yet run on the VPS)

Same shape as the hub's auto-deploy, but the image is built on GitHub, not on the 1-vCPU VPS. Own Compose project `urpost-core` (volume `urpost-core_urpost-data`, port 127.0.0.1:8291), so it never touches the hub. CI's `image` job builds the production image, starts it and waits for healthy; on `main` it pushes `ghcr.io/stephenvidal/urpost-core:<commit>` (private package, `GITHUB_TOKEN`); then the `release` job moves branch `deploy`. `deploy/vps/autodeploy.sh` (systemd timer, every 10 min, installed at `/opt/urpost-core/bin/autodeploy`) pulls that exact tag, only when nothing is on air or starting within 120 min on core (`python -m urpostcore.healthcheck quiet`) and on the hub when its read-only `viewer-api` exists; backs up (`urpostcore.backup`, SQLite backup API, newest 14 kept), switches, and rolls back by itself if unhealthy. The VPS needs a one-time `docker login ghcr.io` with a `read:packages` token (kept in root's docker config, never in `private.env`). Pause: `touch /opt/urpost-core/autodeploy/paused`. Keeps the newest 3 commits' images (`AUTODEPLOY_KEEP_IMAGES`; 5 filled the VPS disk to 82%). Port 8291 belongs to `front` (Caddy, `deploy/front/Caddyfile`), which holds GET/HEAD for up to 60 s while core is recreated and never retries requests with a body (Caddy 2.8 can't resend them: an empty 200 or a mixed-up body with `request_buffers`). `index.html` is `no-cache`, `/assets/*` immutable. `Dockerfile` (web build + python 3.12 + ffmpeg; `test` target adds dev deps; production last), `compose.yaml`, `docs/DEPLOY.md` has the one-time setup. Settings `host` and `port` are new. Tests: `test_deploy.py`. Not yet run: the timer, the GHCR push and the VPS pull.

## Alerts (built, Oct 18, 2026)

`alerts.py` + `api/alerts.py`, ported from the hub's `notify.py`, plus the Alerts screen (`web/src/screens/Alerts.tsx`, the bell in the top bar and rail). A background thread (`Alerter`, every `URPOST_ALERT_TICK_S`, 5 s) reads audit events after a cursor (`server_state` row `alerts_cursor`; the first run starts at now and never replays history) and makes one `Alert` per event (unique `audit_id`), worded by `describe()`: drops, back on air, couldn't start, not on air, new event, needs a decision (recovery or missed start), pre-flight problems, finished with problems, posts not sent or in an unknown state, held entries (kind `problem`); live now, finished, ready to go, posted (kind `update`). Each alert is sent once to Telegram and/or email (SMTP, STARTTLS/SSL/none) per the organization's `alert_settings`; a failure is written on the alert, never retried. Unsent alerts after a restart go out if under 30 min old, else are marked skipped. Bot token and mail password are sealed, shown only as saved/not saved, and masked out of error text. "Find my chat" lists chats from the bot's `getUpdates`. "Send a test" and "Send sample broadcast alerts" (the real wording). The link in each alert opens `/?entry=<id>` when `URPOST_PUBLIC_URL` is set. `alerts.manage`: owner/admin; everyone can read recent alerts. Tests: `test_alerts.py` (fake Telegram and SMTP; no real Telegram or mail has been sent from core).

## Limits and status (built, Dec 2, 2026; not yet run on the VPS or against real R2)

`limits.py` + `api/limits.py`, Settings › AI and storage › **Limits and status** (`web/src/screens/Limits.tsx`, permission `limits.read`: owner/admin/monitor; "Measure now" needs `library.settings`). Meters: R2 bucket size against `URPOST_R2_FREE_GB` (10), listed with ListObjectsV2 (`R2.usage`) at most hourly by `LimitsWatcher` (10-min tick) and kept in ServerState `r2_usage:<org>` (a failed listing keeps the last size and its error); server disk (`data_dir`); YouTube chat units today against `comments.DAILY_UNITS` (3,000); Ask urPost spend against its cap; AI pictures against theirs. Amber at 80%, at 95% one `limits.over` audit event (worded by `limits.describe`, sent by the Alerter) per day (YouTube), per month (AI caps), or per climb (storage re-arms under 80%). Parts, each with last sign of life: website player and heartbeat Worker (`limits.note_seen`, ServerState `seen:<key>`, written at most once a minute from the public live route and `/api/heartbeat`), streambox receiver (`StreamboxWatcher.last_ok_at/last_error`, in memory), each add-on key (bundled = on this server, else another computer; broken only when its work waits and it is quiet), alerts (last delivery), nightly backup (late 26 h, broken 50 h), off-site copy, channel logins. Red only for a broken part, never a meter. Home shows `LimitsNote` when anything is past 80% or broken. Tests: `test_limits.py`, `web/tests/test_limits.py`.

## Phase 0: staging, smoke checks, log shipping, VERIFY list (built, Dec 7, 2026; not yet run on the VPS)
The first phase of the Dec 7 review. **Staging** (`deploy/staging/`): a second Compose project `urpost-core-staging` from
the same `compose.yaml` (port, RTMP address, core's CPU share and add-on replicas are now variables; production's values
are the old defaults), `URPOST_ENVIRONMENT=staging` shows an amber "Staging · test channels only" tab on every page
(`web/src/staging.tsx`). `deploy/vps/autodeploy.sh` serves both stacks (`AUTODEPLOY_STACK`): staging follows `deploy` and
writes `autodeploy/proven` after `AUTODEPLOY_PROVE_MIN` (30) healthy minutes; production takes only a proven commit (or
`autodeploy promote <commit>`; `AUTODEPLOY_PROMOTE=manual`), never steps back by itself, and falls back to `deploy` when no
staging is installed. Both run a **smoke check** after each switch: `/api/health` (now `{ok, build, environment}`, the
image's `URPOST_BUILD` is the commit) must name the target commit, the page loads, `python -m urpostcore.healthcheck
smoke` finds every table and column (`schema_problems`), core hasn't restarted; else rollback. On one CPU (Stephen kept
KVM 1) staging stops its containers while production is busy and starts again after (`AUTODEPLOY_STAGING_YIELD`); one
host-wide lock; neither stack removes the image the other runs. **R2 folders**: `R2.relative` and an anchored
`RECORDING_KEY` make the tidy touch only copies inside its own folder (before this, a second app on the same bucket, even
with its own folder, would have removed the other's copies as "deleted"). **Log shipping** (`deploy/logship/`): Vector
reads Docker's json-file logs read-only (compose's shared `x-logging` adds the project and service labels), keeps only
`urpost-core*` projects, masks secrets (`vector.tests.yaml`, run in CI's `ops` job), and sends logs to Grafana Cloud Loki
and host metrics to Prometheus (settings `URPOST_LOGS_*`/`URPOST_METRICS_*` in production's `private.env`). **VERIFY**:
`docs/VERIFY.md` checked all 43 "not yet run" notes against production on Dec 7. Hermes 012 installs staging, 013 the
shipper, 014 runs the Sunday-path checks on staging. Tests: `test_autodeploy_script.py` (real git, fake docker/curl),
`test_deploy.py`, `test_storage_rules.py`.

## Restore and notification rehearsals (Dec 13, 2026)

`server/tests/test_restore_service.py` restores a synthetic database and key into an empty second installation with publishing disabled. It checks a prepared weekly date, the selected private calendar revision, the unavailable-download state with missing media, the recovered recording against its manifest hash and a playable Plan B file. It samples picture and sound inside a cover and audio on both sides. No service starts. A backup ZIP contains an inventory of media. Keep a separate recoverable recording and every required asset. The contents of a real backup, including any key, stay private.

The outside heartbeat Worker now checks Telegram's response before it records a down or recovered state. On rejection or network failure the prior state stays in KV. If the condition persists it tries again at the next scheduled check. A timeout after acceptance can produce a duplicate notice. The message asks the operator to check for an existing broadcast before using a saved copy. `worker.test.mjs` runs the full scheduled handler with local in-memory responses. No messages leave the test.

Before production use, have the operations team repeat the restore with a protected replica and verified media, external sending disabled. Deploy the Worker separately to a staging-only monitor and observe actual down and recovered notices in its test chat. Local tests do not prove the external route.

## Current browser checks (Dec 13, 2026)

The browser scripts now use the current tabs, review responses, visible button names, layout and date controls. Help uses a temporary empty church and signs in separately as owner and viewer. It checks all twelve Settings sections offered to the owner. Opening a page unsuccessfully or losing navigation fails the script. The local fixture has a new `--empty` option to support this test.

Build the app first. With Python Playwright, Chromium, ffmpeg and the server environment installed, run `cd web && CHROME=/path/to/chromium python tests/test_help.py`. For a read-only check after deployment, compare Home help and Settings for an owner and a viewer. Check the church day, time and service name in a new schedule form, then close without saving.

## Rehearsal evidence (Dec 13, 2026)

[VERIFY](../VERIFY.md#service-preparation-and-approval-local-rehearsal-on-dec-13-2026) separates the local browser, media, timing, restore and notification checks from the checks still needed on staging. Compare the next approved services before and after an upgrade. Capture a backup first and use only isolated test destinations for a rehearsal.

## Verify downloads and expedite the workspace rollout (Dec 13, 2026)

The image build retries interrupted reference downloads and requires the pinned SHA-256 before adding the file to the production image. The Cinematic asset downloader retries truncated transfers as well. Hermes task 017 describes a single promotion for the workspace squash commit, only after a successful release job and staging checks. It makes no persistent timer changes. Compare the exact deployment SHA with both health endpoints and check the backup, rollback state and upcoming services after the switch.

## Promote the cumulative picture release once (Dec 13, 2026)

Task 018 applies the approved one-time promotion procedure to the exact cumulative release that added 018. The 017 target expires when main advances. Both requests leave the deployment timers and protections intact.
