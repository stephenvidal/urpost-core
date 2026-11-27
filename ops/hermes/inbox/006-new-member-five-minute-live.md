# 006: A new team member's first service, live 5 minutes after scheduling (test channels only)

Goal: walk the whole chain the way a new scheduling team member would, on production core, and prove each link:
invite link → their own password → a recording from the streambox → its copy in R2 → a picture made by the AI pictures
service → a thumbnail built from it → approval by an Admin → scheduled to go live **5 minutes** after scheduling →
pre-flight → live on test channels → honest receipts → a transcript of what aired.

Nothing here goes to a church channel. Nothing is committed with a secret in it. Never print a password, key, token or
stream key; say "set" or "not set".

## Before you start
- Core must be running the commit that adds invite links (the PR "New team member setup" — check that
  `GET /api/getstarted` answers 401 without a cookie rather than 404). If not, wait for autodeploy; if
  `/opt/urpost-core/autodeploy/paused` exists, `blocked`.
- Nothing may be on air or scheduled on core in the next 3 hours (`python -m urpostcore.healthcheck quiet`, or
  `GET /api/calendar`). If a church service is near, `blocked`.
- Stephen has set these **in the app** (Settings), not in a file. Check each through the app's own reads, signed in as
  the admin `codex@nsystems.live` (password `CORE_ADMIN_PASSWORD` from the secrets file below, as in task 004):
  - AI pictures key: `GET /api/studio/images` says a key is set.
  - R2 login: `GET /api/streambox/r2` says it is set, and `POST /api/streambox/r2/test` passes.
  - Transcripts add-on is live: `GET /api/jobs/kinds` includes `transcribe`.
  - At least one **test** channel for live video exists and is `connected` (see step 7).
  If one is missing, `blocked` and name only the missing setting.
- Secrets file `/opt/urpost-core/secrets/hermes-006.env` (root, 0600), read with `set -a; . file; set +a`, never echoed:
  `CORE_ADMIN_PASSWORD` (vault), and optionally `REHEARSAL_CHANNEL_NAMES` (exact names of test channels, e.g.
  `Stephen Vidal YT`; never a church channel). Hermes appends `TEST_PRODUCER_PASSWORD` itself in step 1. The streambox
  test key is the one already in `/opt/urpost-core/secrets/streambox-test.env` from task 001.

## Steps

### Part A: the new team member joins
1. **Invite.** As the admin: `POST /api/people/invites {"email":"producer-006@nsystems.live","name":"Test Producer 006","role":"producer"}`.
   Record the status code and `expires_at`; take the token from `path` (`/?invite=<token>`) without printing it.
   Also record `emailed` (`sent`, `failed: …` or `not set up: …`): invites are now emailed through the mail login in
   Alerts › Email, to the test address only. `not set up` is 🟡 (Stephen hasn't saved a mail server), `failed` is 🔴 with the words.
   `GET /api/people/invites` lists it. Then, with a **fresh** cookie jar (no admin cookie): `GET /api/invites/<token>`
   must name the organization, the address and role `producer`, `has_account: false`. Make a random 24-character
   password, append `TEST_PRODUCER_PASSWORD=<it>` to the secrets file (still 0600), and
   `POST /api/invites/<token>/accept {"name":"Test Producer 006","password":…}` → 200 and a session cookie.
   `GET /api/auth/me` → role `producer`. The same token again → 404. If Playwright and Chromium are available on
   golden-eye (install nothing on the VPS), also open `https://urpost-core.nsystems.live/?invite=<a second token>` for
   address `producer-006b@nsystems.live` and take a phone-width screenshot of the join page; otherwise 🟡.
2. **What they see first.** As the producer: `GET /api/getstarted`. Record `done`/`total` and, per step, `done` and
   `can`. Expected: `channels`, `alerts`, `kit`, `pictures` have `can: false` (an Admin does them); `schedule`,
   `recording`, `voice` have `can: true`. Anything else is a 🔴 with the row.
3. **Their own password.** As the producer: `POST /api/auth/password {"current":…, "new":…}` with a new random
   password (update the secrets file line), → 200; the old password no longer signs in (401), the new one does.

### Part B: a recording, from the box to R2
4. **Push.** Make a **3-minute** H.264/AAC test pattern push with `deploy/mediamtx/test-push.sh "rtmp://$STREAMBOX_HOST:1935/in" "$STREAMBOX_KEY" 180`
   exactly as in tasks 001/002 (`nice`). It must not be inside any schedule's ±2 h window if a schedule is recorded by
   the streambox (check `GET /api/series`); if one is, push anyway: the feed will be matched and filed as a draft for that
   schedule, which is fine, but say so. Record the exit code.
5. **Filed and copied.** About 90 s after the push ends, `GET /api/streambox` shows the feed `done` with its library
   recording (`media_id`). The feed's `detail.r2` has `key` and `size` equal to the media item's size and no
   `r2_error`; confirm with a HEAD through the app's own client as in task 002
   (`r2.client(settings, db, box, org).size_of(key)`, read-only). Record both sizes. The recording reads as h264/aac.

### Part C: the post, its thumbnail, and approval
6. **A generated picture.** As the producer: `POST /api/studio/images/generate {"prompt":"Warm abstract light rays over soft teal and gold, calm, no text","shape":"landscape","count":1}`.
   Record the status, the new library item's id, its `generated: true` and `alt`. A 409 about the monthly limit or a 422
   from the service is a 🔴 with the words (no secret in them).
7. **Pick destinations.** `GET /api/channels`. Allowed: a channel with provider `test` (create `Rehearsal test` as in
   task 004 if none, and check it), and channels whose exact name is in `REHEARSAL_CHANNEL_NAMES`. Nothing else. Print
   the names you chose. YouTube goes **Unlisted**.
8. **The service.** As the producer: `POST /api/content {"kind":"broadcast","title":"New member test 006","body":"Test service from task 006. Not a church service.","media_id":<the recording>}`
   (if step 4's feed already made a draft for this recording, use that content item instead and say so).
9. **Thumbnail from the generated picture.** Preferred, through the app's own designer (this is what Stephen wants
   proven): in headless Chromium on golden-eye, signed in as the producer at desktop width, open Posts › the item ›
   **Build thumbnail**, choose the generated picture as the background, pick the first template look, keep the title
   it fills in, **Save**. Screenshot the Looks row and the saved result. The item's latest revision now has a
   `thumbnail_id` whose library image is a JPEG of 1280×720 under 2 MB. If no browser is available: as the producer,
   `POST /api/content/{id}/revisions {"body":<same body>,"thumbnail_id":<generated picture id>}` and mark this line 🟡
   ("API path only; designer not exercised") so Stephen does the designer step on his phone.
10. **The producer can't approve.** As the producer: `POST /api/content/{id}/revisions/{latest}/approve` → 403.
11. **An Admin approves.** As the admin, approve the latest revision (this approval is part of the task Stephen asked
    for and covers only this test item).

### Part D: live 5 minutes after scheduling
12. **Schedule.** As the producer, at time T: `POST /api/calendar {"content_id":…, "rev":<approved rev>, "scheduled_at":T+5 min, "destinations":[…], "privacy":"unlisted"}`.
    Record T, the entry id and the answer. No H.264 warning should come back. Print the destination names again.
13. **Pre-flight right away.** A service 5 minutes out never reaches the day-before or 1-hour checks, so run them by
    hand: `POST /api/broadcasts/{entry}/checks` and wait. Record every stage. The YouTube 15-second test stream must
    finish **before** T+5; if it can't, record by how much. A failed stage is 🔴 with its words.
14. **On air once.** At T+5 the broadcast goes `live` (record the second it did) with one destination per channel.
    `GET /api/live` as the producer shows it with the clock moving. The Worker from task 004 raises no alert.
15. **Runs to the end.** The 3-minute recording plays out; the broadcast ends by itself (no End early).
16. **Receipts.** Every destination `ended` (never `failed`), 0 drops or the real count, time off air, ffmpeg exit code,
    every platform event closed (ask YouTube, don't guess). The thumbnail from step 9 is on the YouTube event
    (`detail.thumbnail` on the receipt, or the event's thumbnail URL from the API); a refused thumbnail is a 🔴 with the
    platform's words, not a failed broadcast. No "not on air" or "couldn't start" alert for this run (`GET /api/alerts`,
    kinds and titles only).

### Part E: what aired becomes words
17. **Transcript.** As the producer, ask for the transcript the way the Transcribe button does (`POST /api/jobs` with kind
    `transcribe` and the recording as subject; see `web/src/api.ts` for the exact body). Wait for the job; record
    attempts, the time it took and where it ran (VPS or church PC). Derived items appear under the recording:
    `transcript.json`, `captions.vtt`, `captions.srt`. A sine-tone test pattern has no speech, so the expected outcome is
    `transcript.json` with no segments and **no** caption files (the add-on never writes empty captions); record which
    happened and the job's own words. If Stephen wants real words,
    he can say so and the push uses a speech file instead.
18. **Nothing reached a church channel.** `GET /api/activity?after=<cursor from step 1>`: every broadcast and delivery
    line names only the chosen channels. Anything else is 🔴 with the lines.

## Clean up
- Delete the cookie jars. Leave the test producer accounts, the recording, the picture, the content, the entry and the
  feed for Stephen to remove in the app (Settings › Team › Switch off or Remove; Posts › Archive › Delete for good).
  Do not delete anything yourself.
- Cancel the unused second invite (`producer-006b`) with `DELETE /api/people/invites/{id}` if it wasn't accepted.

## Result file
`ops/hermes/done/006-new-member-five-minute-live.result.md` on branch `hermes/006`, from
`ops/hermes/TEMPLATE.result.md`, with this **checklist at the top** (🟢 pass, 🔴 fail, 🟡 not run or awaiting Stephen,
plus one line of evidence each):

```
## Checklist
New team member
- [ ] Invite link made, opened, accepted; used link refused (1)
- [ ] Invite emailed to the test address (1)
- [ ] Join page screenshot at phone width (1)
- [ ] Get set up list matches the producer's role (2)
- [ ] Own password change signs out the old one (3)
Recording and R2
- [ ] 3-minute push filed as a library recording, h264/aac (4-5)
- [ ] R2 copy present, same size, HEAD confirms (5)
Thumbnail and approval
- [ ] Generated picture made by the AI pictures service (6)
- [ ] Thumbnail built in the designer from that picture (9)
- [ ] Producer refused approval; Admin approved (10-11)
Live 5 minutes later
- [ ] Scheduled 5 minutes ahead, test channels only (12)
- [ ] Pre-flight passed before the start (13)
- [ ] Went live once at T+5 (14)
- [ ] Ran to the end, receipts honest, events closed (15-16)
- [ ] Thumbnail on the YouTube event (16)
After
- [ ] Transcript job ran (17)
- [ ] Nothing reached a church channel (18)
```

Also record the commit deployed, every time in UTC and Stephen's time (America/New_York), and what you did not
verify. Use `done` only when every line is 🟢; otherwise `partial` and name the 🔴 and 🟡 lines.
