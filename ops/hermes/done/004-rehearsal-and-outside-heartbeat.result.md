# Result: 004-rehearsal-and-outside-heartbeat

- status: partial
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-26T18:23:00Z / 2026-11-26T19:33:00Z
- urpost-core commit deployed: 06b1aa606ba90ef947634272495ce37678286b7b (M5; autodeploy 16:16:29Z)
- Worker: `urpost-heartbeat`, cron `* * * * *`, KV namespace `urpost-heartbeat` (`412ac1eac8414c87b3022546d5e62154`)

Stephen authorised substitutes for the missing secrets file and asked me to run 004 with them. `/opt/urpost-core/secrets/hermes-004.env` was created by me (root 0600) with: `CLOUDFLARE_API_TOKEN` ← vault `CF_ACCOUNT_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` ← 2fa8705d…c249, `CORE_ADMIN_PASSWORD` ← vault `URPOST_CORE_CODEX_PASSWORD`, `TELEGRAM_CHAT_ID` ← 6548187385, `TELEGRAM_BOT_TOKEN` ← the app's own saved alert bot (`urpost_notify_bot`, read inside the core container and appended on the VPS, never printed), and `HEARTBEAT_TOKEN` ← minted through the app and appended the same way. No value appeared in output, argv or git.

## Checklist

Heartbeat
- [x] 🟢 Core heartbeat route answers 200 with the key, 401 without (steps 1-2) — settings `token_set=false, env_token=false`; bogus bearer 401; minted a 36-char key; with it 200 (`keys: next_start_s, now, ok, on_air`); wrong key 401
- [x] 🟢 Telegram bot reaches the chat (3) — `getMe ok: true` (bot `urpost_notify_bot`), `sendMessage ok: true` message_id **38**
- [x] 🟢 KV namespace created (5) — `urpost-heartbeat`, id `412ac1eac8414c87b3022546d5e62154` (none existed before)
- [x] 🟢 Worker deployed, secrets set, cron runs every minute with no errors (6-7) — tail showed scheduled runs 60 s apart, `outcome: ok`, `exceptions: []`, cron `* * * * *` (see the deployment note below)
- [x] 🟢 No false alarm during 3 quiet minutes and during the rehearsal (7, 12) — KV `beat` was absent (404) from deploy until Part C, so the Worker never alerted and wrote no state during the rehearsal
Rehearsal
- [x] 🟢 Core is on the M5 build (before you start) — tag `06b1aa6`, ancestor check passed, autodeploy not paused, quiet window passed (healthcheck exit 0, nothing scheduled within 3 h)
- [x] 🟢 Pre-flight passed (11) — stages `hour`, `final`, `manual` all `ok: true`; every item true (ffmpeg, recording present, reads cleanly, disk, both test channel logins)
- [x] 🟢 Went live once, on test channels only (12, 18) — entry 7 at 19:14:00Z, broadcast 5, destinations **Rehearsal test (7)** and **Rehearsal test 2 (8)**, both `provider: test`; no real platform was involved at all
- [x] 🟢 Stop one platform: stopped, other kept going (13) — `POST …/7/stop` at 19:16:00Z, destination 7 `stopped` within 5 s, destination 8 stayed `up`; log "Rehearsal test stopped by Codex (agent). The others keep going."
- [x] 🟢 Rejoin: back at the service clock (14) — rejoin at 19:17:30Z, destination 7 `up` within 5 s at position **215 s**, `behind_s: 2` (not from the start)
- [x] 🟢 Second stop and rejoin (15) — 8 stopped at 19:19:00Z (7 stayed `up`, `drops: 0`), rejoined at 19:20:30Z at position **395 s**, `behind_s: 3`
- [x] 🟢 End early closed everything (16) — `POST /api/broadcasts/7/stop` at 19:21:20Z: broadcast `completed`, reason "stopped by a person", 19:14:00Z → 19:21:22Z, 7 m 22 s of a 600 s recording
- [x] 🟢 Receipts honest: ended not failed, platform events closed (17) — both destinations `ended`, `outcome: ended`, `drops: 0`, `off_air_s: 0`, `closed: true`, ffmpeg `rc: 255` (the stop/end signal, not a fault); events carry `stopped_by_person` at 120 s / 299 s and `rejoined_by_person` at 209 s / 389 s; the control-room log reads "Rehearsal test stopped by Codex (agent)… rejoined at the service clock… Ended early by a person. Events closed. Receipt written." No YouTube or Facebook event was opened, so none had to be closed. Entry 7 ended `published`; alerts for the run were `update` only: "Ready to go: Rehearsal 004" ×2, "Live now", "Finished" — no "not on air" and no "couldn't start". **Caveat:** the per-destination `summary` field is empty for both (Test provider); the "Stopped by a person at 2:00 / 4:59" wording lives in the audit rows and the room log, not in `summary`.
- [x] 🟢 Nothing reached a church channel (18) — the run's audit lines name only "Rehearsal test" and "Rehearsal test 2"; channels used were 7 and 8 (`provider: test`)
Missed heartbeat
- [ ] 🟡 3 misses flip the state to alerted, no further writes (19-21) — the flip happened (fails 1 → 2 → 3 with `alerted: true` at 19:27:19Z, ~2 m 40 s after the wrong secret), **but `fails` kept rising**: two minutes later the key read `{"fails":5,"alerted":true}`. `decide()` increments `fails` on every miss and the state differs each minute, so KV is written every minute while down — about 1,440 writes a day against the free plan's 1,000. No second message was sent (the state never asked for one), but the task's "fails stays 3, no further writes" did not hold.
- [x] 🟢 Recovery flips it back (22) — real `HEARTBEAT_TOKEN` restored at 19:29:19Z; next reads `{"fails":5,"alerted":true}`, then `{"fails":0,"alerted":false}` at 19:30:50Z; `GET /api/heartbeat` with the key returned 200
- [ ] 🟡 Telegram: exactly one down message and one up message (23, Stephen confirms) — the Worker's state asked for exactly one `down` and one `up`; please confirm in the chat that you saw "urPost isn't answering (HTTP 401)… Plan B…" once and "urPost is answering again." once, and nothing during 18:45–19:24Z

## Deployment note (a deviation worth knowing)

`wrangler deploy` could not be used as written. The Worker has no HTTP route and only a cron trigger, and this account has **no workers.dev subdomain**; wrangler refuses to publish a route-less Worker ("You need to register a workers.dev subdomain"), and the schedules API refused the cron with code **10063** for the same reason. To avoid leaving the task stuck:

- I registered the account's workers.dev subdomain as **`nlivesystems`** (PUT /accounts/…/workers/subdomain). Every existing Worker on the account has `workers_dev: false` (checked all six via the API), so nothing became publicly reachable; `urpost-heartbeat` is also `workers_dev: false`.
- I deployed the script through the Workers API with the same metadata as the scratch `wrangler.toml` (KV binding `STATE`, vars `CORE_URL`, `FAIL_AFTER=3`, `TELEGRAM_CHAT_ID`), set both secrets through the API, and set the cron through `PUT …/schedules`. `wrangler whoami` confirmed the right account ("Svidal@nlivesystems.com's Account") and `wrangler kv namespace create` worked.
- A probe route `urpost-heartbeat-internal.nsystems.live/*` was created while testing the gate and **deleted** afterwards (no DNS record was ever made).

## What I did not verify

- That the two Telegram messages are actually in the chat — only the Worker state that drives them; step 23 needs your eyes.
- Real YouTube/Facebook comment reading, R2, or any church platform path — out of scope here and untouched.
- The receipt's per-destination `summary` wording for a real platform (Test channels leave it empty).

## Left for Stephen to clear (I deleted nothing in the app)

Content 45 `Rehearsal 004` (approved, entry 7 published), recording 22 `rehearsal-004.mp4` (122,920,764 bytes), channels 7 `Rehearsal test` and 8 `Rehearsal test 2` — remove them in the app when you are done, as in task 003. The Worker, its KV namespace and its secrets stay deployed: they are the point of the task. The outside-check key was not rotated again.

## Questions for Stephen or Claude

1. Stephen: confirm the two Telegram messages (one down, one up) and that nothing arrived during the quiet period or the rehearsal.
2. Claude: the KV write-on-every-miss behaviour contradicts both the Worker's own comment and step 21 of this task. Either `decide()` should stop writing once `alerted` is true (keep `fails` counting away from KV), or the task should expect rising `fails`. On the free plan a long outage would burn the 1,000 daily writes after about 17 hours.
