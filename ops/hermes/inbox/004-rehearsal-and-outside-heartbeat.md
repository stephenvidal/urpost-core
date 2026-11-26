# 004: M5 rehearsal on test channels, and the outside heartbeat (Cloudflare Worker + Telegram)

Goal, in two parts, both on test targets only:
1. **Rehearsal.** A 10-minute service goes live from core to test destinations, and the M5 control room is exercised for real: stop one platform, rejoin it, stop another, rejoin it, end early. Receipts must be honest.
2. **Outside heartbeat.** The Cloudflare Worker in `deploy/cloudflare/heartbeat/` is deployed (with its KV namespace), wired to the Telegram bot and to core's outside-check key, and a deliberately missed heartbeat of about 3 minutes produces exactly one Telegram message, plus one when it recovers.

Nothing here goes to a church channel. Nothing is committed with a secret in it.

## Before you start
- Core must be running the M5 code: the running image tag must be at or after `06b1aa6` (PR #68; `git merge-base --is-ancestor 06b1aa6 <tag>`). If not, wait for autodeploy; if `/opt/urpost-core/autodeploy/paused` exists, `blocked`.
- Nothing may be on air or scheduled on core in the next 3 hours (`GET /api/calendar`, or `python -m urpostcore.healthcheck quiet`). If a church service is near, `blocked`: this task never competes with a real service.
- Stephen has created the secrets file (see below). If it is missing, or a name you need is empty, result `blocked` and list the missing **names** only.

### The secrets file Stephen creates (never in git, never printed)
`/opt/urpost-core/secrets/hermes-004.env` on the VPS (root, mode 0600), one `NAME=value` per line:

| Name | What it is | How Stephen gets it |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | Token that can deploy a Worker and create a KV namespace | Cloudflare dashboard › profile (top right) › API Tokens › Create Token › template **Edit Cloudflare Workers**. Under Permissions make sure these two exist: *Account · Workers Scripts · Edit* and *Account · Workers KV Storage · Edit*. Account resources: your account only. Create, copy it once. |
| `CLOUDFLARE_ACCOUNT_ID` | Your account id | Cloudflare dashboard › Workers & Pages › the right-hand side shows *Account ID*. |
| `TELEGRAM_BOT_TOKEN` | The bot that will message the team | In Telegram open **@BotFather** › `/newbot` › pick a name and a username ending in `bot` › it replies with a token like `123456:ABC…`. (Or reuse the token of the bot urPost already uses for alerts, if it is in your vault.) |
| `TELEGRAM_CHAT_ID` | Where the messages go | Send any message to the bot (or add the bot to the team group and send one there). Then either use urPost › Settings › Alerts › Telegram › **Find my chat**, or open `https://api.telegram.org/bot<TOKEN>/getUpdates` in your browser and read `message.chat.id` (a group id starts with `-`). |
| `CORE_ADMIN_PASSWORD` | Password of `codex@nsystems.live` (admin), used for the API as in tasks 002 and 003 | From your vault. (If you would rather tell Hermes the password directly, leave this line out and do that.) |
| `HEARTBEAT_TOKEN` | **Leave out.** Hermes makes the outside-check key through the app's own endpoint and appends it to this file | The key is the one from Settings › Alerts › Outside check, shown once. |
| `REHEARSAL_CHANNEL_NAMES` | Optional. Exact names of extra **test** channels already connected in core that Hermes may use, comma separated, e.g. `Stephen Vidal` (your personal YouTube, Unlisted) or `RORE Test` | Settings › Channels. Never list a church channel. |

Make the file with, for example, `install -m 600 /dev/null /opt/urpost-core/secrets/hermes-004.env` and then edit it. Hermes reads it with `set -a; . file; set +a` and never echoes a value.

## Steps

### Part A: the outside heartbeat
1. **Core answers the heartbeat route.** Sign in as `codex@nsystems.live` (the same sign-in call as in task 002; cookie jar in a temp dir, deleted at the end). `GET /api/heartbeat/settings` should say `token_set` true/false. Without a token, `GET /api/heartbeat` with a bogus bearer must be 401. Record both.
2. **Make the outside-check key.** If `HEARTBEAT_TOKEN` is not in the file: if `token_set` is already true, stop with `blocked` and ask Stephen whether replacing the existing key is fine (the old one stops working). Otherwise `POST /api/heartbeat/token`, append `HEARTBEAT_TOKEN=<token>` to the secrets file (still 0600), never print it. Then `curl -s -o /dev/null -w '%{http_code}'` with that bearer against `https://urpost-core.nsystems.live/api/heartbeat` must be `200` (the body names no person, channel or title; record the keys only). Same request with a wrong bearer: `401`.
3. **Telegram reaches the chat.** `POST https://api.telegram.org/bot<token>/sendMessage` with text `urPost setup check from Hermes (task 004). Ignore.`; the answer must have `"ok":true`. Record ok and the message id only. If `"ok":false`, record the `description` text (it holds no secret) and stop: `failed`.
4. **Worker working copy.** Copy `deploy/cloudflare/heartbeat/` to a scratch directory outside the git checkout (so the repo stays clean). Run Wrangler either from golden-eye or from a throwaway `node:22` container with that directory mounted (the VPS has no Node installed; install nothing on the host). Pin a current Wrangler 4.x (`npx wrangler@4`). Export `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` for it. `wrangler whoami` must name the right account (record the account name, not the id) and show Workers and KV permissions.
5. **KV namespace.** `wrangler kv namespace create urpost-heartbeat`; take the `id` it prints and put it in the **scratch** `wrangler.toml` (`[[kv_namespaces]] id`). If a namespace with that title already exists, use it and say so. Also set `TELEGRAM_CHAT_ID` in the scratch `[vars]` (the chat id is not a secret) and leave `CORE_URL` as `https://urpost-core.nsystems.live`. Do not commit either change.
6. **Secrets and deploy.** `wrangler secret put HEARTBEAT_TOKEN` and `wrangler secret put TELEGRAM_BOT_TOKEN` (values piped from the env file, never on a command line or in output). Then `wrangler deploy`. If it fails because the free plan allows 5 cron triggers per account and they are used, do not delete another Worker: `blocked`, list the existing cron triggers by Worker name.
7. **The Worker runs.** Wait 3 minutes. `wrangler tail urpost-heartbeat --format json` (or the dashboard's Triggers › Cron events, if you can read it) shows scheduled runs about every minute with outcome ok and no exceptions. Read the KV key `beat` (`wrangler kv key get --namespace-id <id> beat --remote`): it must be absent or `{"fails":0,"alerted":false}`. During those 3 minutes **no** Telegram message may have been sent by the Worker (Stephen confirms later).

### Part B: the rehearsal (test destinations only)
8. **Pick destinations.** List `GET /api/channels`. Allowed: a channel with provider `test` (create one named `Rehearsal test` with `POST /api/channels {"provider":"test","name":"Rehearsal test"}` if none exists, then `POST /api/channels/{id}/check`) and any channel whose exact name is in `REHEARSAL_CHANNEL_NAMES`. If you cannot tell that a channel is a test channel, do not use it. If `REHEARSAL_CHANNEL_NAMES` is empty, the rehearsal uses two Test-provider channels (`Rehearsal test` and `Rehearsal test 2`); say that no real platform was involved. Use the YouTube channel Unlisted. Facebook live from a Page under 60 days old is refused; if `RORE Test` fails for that reason, record the platform's words and carry on without it.
9. **A recording.** Make a 10-minute H.264/AAC test pattern with ffmpeg (`testsrc2` 1280x720 at 30 fps with a running clock, `sine` audio, `libx264 -preset veryfast -b:v 1500k`, AAC 128k, yuv420p; `nice`, on golden-eye if it has ffmpeg, else on the VPS with `nice -n 19`) and send it to the library through the app's chunked upload (`/api/library/uploads`, 8 MB pieces; the one-request upload is refused over Cloudflare's 100 MB). Record its size and that the library says h264/aac. Name it `Rehearsal 004 test pattern`.
10. **Content and entry.** `POST /api/content` (kind `broadcast`, title `Rehearsal 004`, that recording) and approve its first revision as the admin (this approval is part of the task Stephen asked for and covers only this test item). `POST /api/calendar` for a time about 20 minutes ahead, the chosen channels, privacy `unlisted`. The entry must not carry a church channel; double check by name and print the channel names.
11. **Pre-flight.** `POST /api/broadcasts/{entry}/checks` and wait; record every stage. All must pass, including the 15-second test stream when YouTube is used. A fail is `failed` with the stage's words.
12. **Goes live, once.** At the start time, the broadcast becomes `live` with a destination row per channel. `GET /api/live` shows it. During the run, `GET /api/heartbeat` with the key returns `200` (record two samples, one early, one late). Part A's Worker must raise no alert during the whole rehearsal.
13. **Stop one platform.** About 2 minutes after the start: `POST /api/live/{entry}/destinations/{channel_id}/stop` for the real platform channel (the Test channel if there is none). Within 30 seconds `GET /api/live` shows that destination `stopped`, the other still up, and the log says it was stopped by a person. If YouTube: its event stays open (you stopped a push, not the event).
14. **Rejoin.** About 2 minutes later `POST …/rejoin`. Within 30 seconds the destination is `up` again at the service clock (not from the start): record `behind` or the clock position from `GET /api/live`.
15. **Stop and rejoin a second one** (the Test channel, or the second Test channel) the same way, about 2 minutes apart. The first destination keeps going and shows no new drop.
16. **End early.** About 7 minutes in: `POST /api/broadcasts/{entry}/stop`. Both destinations close, any YouTube event is completed, the broadcast ends well before the recording's 10 minutes.
17. **Receipts are honest.** Read the broadcast and its receipt: each destination ends `ended` (never `failed`) unless a real problem occurred; the one that was stopped by a person says so in its summary ("Stopped by a person at …"); time off air does not count the stopped time as a failure; every platform event that was opened is closed (`closed` true, nothing left upcoming/live on the personal channel — ask the platform, don't guess); the ffmpeg exit code is recorded. Check the calendar entry's status and that **no alert said "not on air" or "couldn't start"** for this run (`GET /api/alerts`, list kinds and titles only).
18. **Nothing reached a church channel.** Read `GET /api/channels` and the audit trail for the run (`GET /api/activity?after=<cursor from step 8>`): every `broadcast`/`delivery` line names only the channels you chose. Anything else is a `failed` with the lines.

### Part C: the missed heartbeat (about 8 minutes, can run before or after Part B but not during it)
19. **Note the start.** Record the time and the KV `beat` value (must be `fails:0, alerted:false`).
20. **Make core look silent to the Worker, without touching core.** Replace only the Worker's `HEARTBEAT_TOKEN` secret with a wrong value (`wrangler secret put HEARTBEAT_TOKEN`, value `wrong-on-purpose-004`): core answers 401 to every check, which the Worker counts as a miss exactly like an outage. Do not stop, restart or block anything on the VPS.
21. **Watch the count.** Read KV `beat` every minute: `fails` rises 1, 2, 3 and at 3 becomes `{"fails":3,"alerted":true}` (a write only when the state changes: fails rises each minute until alerted, then nothing more is written). Record the times. Keep waiting 2 more minutes after `alerted:true`: `fails` stays 3 and `alerted` stays true (no second message).
22. **Restore.** Put the real `HEARTBEAT_TOKEN` back (from the file) with `wrangler secret put`. The next run (within 2 minutes) must flip the state to `{"fails":0,"alerted":false}` and send the "answering again" message. Confirm the Worker is healthy again (state and `GET /api/heartbeat` 200). If restoring fails for any reason, say so loudly: the outside check is blind until it is restored; do not finish with the wrong value in place.
23. **Telegram shows what the state says.** Hermes can't read the chat, so ask Stephen in the result to confirm: exactly **one** "urPost isn't answering (HTTP 401). …Plan B…" message, then exactly **one** "urPost is answering again." message, and none during steps 7 and 12. Until he does, this step is `awaiting Stephen` in the checklist.

## Clean up
- Delete the scratch copy and the cookie jar. Leave the Worker, the KV namespace and the secrets deployed: they are the point of this task.
- Leave the rehearsal content, entry, recording and `Rehearsal test` channel for Stephen to remove in the app (archive and delete as in task 003). Do not delete anything yourself.
- Do not rotate the outside-check key again.

## Result file
`ops/hermes/done/004-rehearsal-and-outside-heartbeat.result.md` on branch `hermes/004`, from `ops/hermes/TEMPLATE.result.md`, with this **checklist at the top** (copy it, one line per row, 🟢 pass, 🔴 fail, 🟡 not run or awaiting Stephen; add the one-line evidence after each):

```
## Checklist
Heartbeat
- [ ] Core heartbeat route answers 200 with the key, 401 without (steps 1-2)
- [ ] Telegram bot reaches the chat (3)
- [ ] KV namespace created (5)
- [ ] Worker deployed, secrets set, cron runs every minute with no errors (6-7)
- [ ] No false alarm during 3 quiet minutes and during the rehearsal (7, 12)
Rehearsal
- [ ] Core is on the M5 build (before you start)
- [ ] Pre-flight passed (11)
- [ ] Went live once, on test channels only (12, 18)
- [ ] Stop one platform: stopped, other kept going (13)
- [ ] Rejoin: back at the service clock (14)
- [ ] Second stop and rejoin (15)
- [ ] End early closed everything (16)
- [ ] Receipts honest: ended not failed, platform events closed (17)
- [ ] Nothing reached a church channel (18)
Missed heartbeat
- [ ] 3 misses flip the state to alerted, no further writes (19-21)
- [ ] Recovery flips it back (22)
- [ ] Telegram: exactly one down message and one up message (23, Stephen confirms)
```

Also record: the commit deployed, the Worker name, the cron expression, the KV namespace title (not secrets), the ffmpeg exit code of each destination, and what you did not verify (for example the real YouTube/Facebook comment reading, which this task does not touch). Use `done` only when every line is 🟢; otherwise `partial` and name the 🔴 and 🟡 lines.
