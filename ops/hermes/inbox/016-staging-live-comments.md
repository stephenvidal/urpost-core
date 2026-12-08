# 016: Why staging read no live comments on Dec 7, and prove the fix (test channels only)

Goal: task 014 step D. On Dec 7 a chat message was posted on the YouTube live of service A, yet staging stored no
comment. The likely cause, now fixed in the commit that adds this file: the reader asks YouTube for the broadcast's live
chat id once, and if YouTube has none yet (the reader starts as soon as the push is up, before the event goes live) it
remembered "no chat" for the rest of the service. Part 1 checks that from what Dec 7 left behind; part 2 proves the fix.
Everything runs on **staging** to **Stephen Vidal YT (Unlisted)** and the Test provider. Nothing touches production or a
church channel. Never print a password, key, token or stream key.

## Before you start
- Staging runs this task's commit or later (`curl -s 127.0.0.1:8292/api/health`, `build`). If not yet, wait for it.
- Production is quiet for the next 90 minutes (`docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 90`).
- Sign in to staging as the 014 admin (`/opt/urpost-core-staging/secrets/hermes-014.env`). `GET /api/channels`: only
  `Stephen Vidal YT`, `RORE FB (test)`/`RORE Test` and Test-provider channels may exist; anything else: `blocked`.
- Live comments are on (`GET /api/live/comments` → `"on": true`).

## Part 1: what Dec 7 left behind (read only)
1. Staging core logs from Dec 7 20:50 to 22:50 UTC: `docker logs --since 2026-12-07T20:50:00Z --until 2026-12-07T22:50:00Z urpost-core-staging-core-1 2>&1 | grep -i "comments"`.
   Paste the lines (mask anything that looks like a token). The container was restarted at 22:09:48Z for step C, so
   older lines may be gone: say so if empty.
2. The YouTube chat ledger for Dec 7: read the database read-only (`docker run --rm --network none -v urpost-core-staging_urpost-data:/data:ro <the running image> python -c ...`)
   and report `server_state` rows whose key starts with `ytchat_used:` (value only: `{"day":..., "units":...}`).
   Reading: `units` 0 or missing = the reader never asked YouTube; 1 = it asked for the chat id once and got none
   (the cached "no chat"); 6 or more = it read the chat (then the cause is elsewhere: say so plainly).

## Part 2: prove the fix
3. A service from the 014 recording (content 1 is fine), no intro, no blackouts, scheduled T+10 min to
   **Stephen Vidal YT** only, privacy `unlisted`. Live comments on.
4. From the moment the broadcast is `live`, every 10 s for the first 3 minutes: record `GET /api/live/comments` →
   `readers` (channel, ok, detail) and the number of comments. Expected: possibly "Waiting for YouTube to open the
   live chat." at first, then "Reading." without anyone touching anything.
5. Once YouTube shows the event live, post one chat message as the channel: "test prayer request please pray for my family".
   It appears in `GET /api/live/comments` within 60 s, marked `prayer: true`. Record the delay.
6. Reply to it once from staging: `POST /api/live/comments/{id}/reply {"text":"Thank you, we're praying with you.","checked":false}`.
   Record `reply.state` (expected `sent`) and confirm with `liveChatMessages.list` that the reply is in the chat, starting
   with the `@` name.
7. Post a second chat message "Good morning from staging". It appears within 60 s, `prayer: false`, and the first one is
   not stored twice.
8. `GET /api/limits`: YouTube units used today are counted. Let the service end by itself; receipt `finished`.

## Result
Write `ops/hermes/done/016-staging-live-comments.result.md` on branch `hermes/016`: status (`done` / `partial` /
`blocked`), the Part 1 answer (which reading of the ledger), the readers timeline from step 4, each step with 🟢/🟡/🔴,
and anything surprising. Facebook comments stay unverified: the RORE Test Page can't go live under 100 followers.
