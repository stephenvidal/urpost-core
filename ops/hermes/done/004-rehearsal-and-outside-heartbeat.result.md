# Result: 004-rehearsal-and-outside-heartbeat

- status: blocked
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-26T17:00:00Z / 2026-11-26T17:03:00Z
- urpost-core commit deployed (if relevant): 06b1aa606ba90ef947634272495ce37678286b7b (autodeploy 16:16:29Z) — M5 code present, `git merge-base --is-ancestor 06b1aa6 <tag>` succeeded

## Checklist

Heartbeat
- [ ] 🟡 Core heartbeat route answers 200 with the key, 401 without (steps 1-2) — not run: blocked before step 1 (see below)
- [ ] 🟡 Telegram bot reaches the chat (3) — not run
- [ ] 🟡 KV namespace created (5) — not run
- [ ] 🟡 Worker deployed, secrets set, cron runs every minute with no errors (6-7) — not run
- [ ] 🟡 No false alarm during 3 quiet minutes and during the rehearsal (7, 12) — not run
Rehearsal
- [x] 🟢 Core is on the M5 build (before you start) — tag `06b1aa6`, ancestor check passed, autodeploy not paused
- [ ] 🟡 Pre-flight passed (11) — not run
- [ ] 🟡 Went live once, on test channels only (12, 18) — not run
- [ ] 🟡 Stop one platform: stopped, other kept going (13) — not run
- [ ] 🟡 Rejoin: back at the service clock (14) — not run
- [ ] 🟡 Second stop and rejoin (15) — not run
- [ ] 🟡 End early closed everything (16) — not run
- [ ] 🟡 Receipts honest: ended not failed, platform events closed (17) — not run
- [ ] 🟡 Nothing reached a church channel (18) — not run
Missed heartbeat
- [ ] 🟡 3 misses flip the state to alerted, no further writes (19-21) — not run
- [ ] 🟡 Recovery flips it back (22) — not run
- [ ] 🟡 Telegram: exactly one down message and one up message (23, Stephen confirms) — not run

## Why blocked

The secrets file `/opt/urpost-core/secrets/hermes-004.env` does not exist on the VPS. The task's "Before you start" says that is `blocked`.

**Missing names** (the file is absent, so all of these; values never seen):

- `CLOUDFLARE_API_TOKEN`
- `CLOUDFLARE_ACCOUNT_ID`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `CORE_ADMIN_PASSWORD`
- `REHEARSAL_CHANNEL_NAMES` (optional; without it the rehearsal uses two Test-provider channels)

`HEARTBEAT_TOKEN` is not in the list on purpose: Hermes creates it through `POST /api/heartbeat/token` and appends it to that same file.

## Checks that did pass before the block

- Deployed tag is exactly `06b1aa6` (the M5 build the task requires), autodeploy ran at 16:16:29Z, no `/opt/urpost-core/autodeploy/paused`.
- The M5 code has what the task needs: `server/urpostcore/api/heartbeat.py` with `GET /api/heartbeat`, `GET /api/heartbeat/settings`, `POST /api/heartbeat/token`, plus `deploy/cloudflare/heartbeat/` (worker.js, wrangler.toml, README).
- Quiet window: `python -m urpostcore.healthcheck quiet --minutes 180` exited 0. No calendar entry, series slot or live broadcast inside the next 3 hours (`calendar_entries` and `series_slots` both empty in that window; no broadcast in scheduled/priming/primed/starting/live/finalizing).
- Outside-check key: no heartbeat state row exists yet, so `token_set` is false and creating the key would not replace a working one.

## What I did not verify

- Anything behind the missing secrets: the Worker deploy, KV, Telegram send, the rehearsal, and the missed-heartbeat sequence are all untouched. No broadcast was started, no channel created, no content uploaded.
- Whether the account's Cloudflare plan has a free cron trigger slot (only matters once deploying).

## Questions for Stephen or Claude

1. Stephen: create the file and the task can run as written:
   `install -m 600 /dev/null /opt/urpost-core/secrets/hermes-004.env`, then fill `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `CORE_ADMIN_PASSWORD`, and optionally `REHEARSAL_CHANNEL_NAMES`. `HEARTBEAT_TOKEN` stays out — I add it.
2. If you would rather not make the file, say so and I can try to source the same values from approved places instead: the vault already holds `CF_ACCOUNT_TOKEN` ("Workers deploy + account analytics") and `URPOST_CORE_CODEX_PASSWORD` (the admin login), and the app itself holds the working Telegram bot token and chat id (Telegram is `enabled`, chat `6548187385`). The open question there is whether that Cloudflare token also carries **Workers KV Storage · Edit**, which the namespace step needs — I would have to try `wrangler whoami` and the namespace create to find out. Tell me which route you want and I will run 004 straight away.
