# 014: Prove the untested parts of the Sunday path on staging (test channels only)

Goal: items 1, 2, 3, 7, 8 and 9 of `docs/VERIFY.md`, the features closest to a church service that have only met fakes:
intro and closing around a live service, blackouts, a restart in the middle of a split service, live comments, replies,
and Plan B. Everything runs on **staging** (`http://127.0.0.1:8292`, task 012) to **Stephen Vidal YT (Unlisted)**, the
**RORE Test** Facebook Page and the Test provider. Nothing touches production or a church channel. Never print a
password, key, token or stream key.

## Before you start
- Task 012 is done and staging runs this task's commit or later (`curl -s 127.0.0.1:8292/api/health`).
- Production is quiet for the next 3 hours (`docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 180`).
  Staging steps aside on its own when production gets busy; if that happens mid-task, stop and write `partial`.
- Stephen has, **in staging's app**: created the organization and an admin account for Hermes (password in
  `/opt/urpost-core-staging/secrets/hermes-014.env` as `STAGING_ADMIN_PASSWORD`, root 0600; read with `set -a; . f; set +a`),
  connected **Stephen Vidal YT** and **RORE Test** (and nothing else but a Test provider channel), and turned on
  live comments in the control room. Check with `GET /api/channels`: the only allowed names are `Stephen Vidal YT`,
  `RORE Test` (any spelling Stephen used for that test Page; never `RORE FB` or `RORE YT` or `RORE IG`) and channels
  with provider `test`. Anything else connected: `blocked`, naming it.
- A recording with speech, H.264/AAC, 4 to 6 minutes, in staging's library: Stephen uploads one he is happy to put on
  his personal channel (Unlisted), or 5 minutes of a public-domain recording. Record its id and length.
- A picture (any 1280×720 JPEG) and a 10-second H.264/AAC video for the intro and closing slots in the library.

## A. Intro and closing (VERIFY 1)
1. `PUT /api/program/settings` with intro = the picture for 6 s, closing = the 10-second video, intro default `slot`.
   Record the answer. Wait until `GET /api/program/settings` says both pieces are ready (encoded) for the recording's size.
2. Make the service: `POST /api/content/from-media {media_id}`, approve its revision as the admin, then
   `PUT /api/content/{id}/program {"intro":"slot","closing":true}`.
3. Schedule it for T+10 min to Stephen Vidal YT (privacy `unlisted`) and RORE Test (`POST /api/calendar`), then
   `POST /api/broadcasts/{entry}/checks`; every stage passes, including the intro/closing lines.
4. It goes live once, runs intro → service → closing and ends by itself. Receipt: `receipt.program` lists the three
   pieces and the total; every destination `ended`, drops, time off air, rc, events closed.
5. In the YouTube replay (and the Facebook one), check the two joins: no frozen frame over 1 s, no sound gap over 0.5 s,
   no repeated stretch. Grab a frame every 2 s around each join with ffmpeg from the replay if `yt-dlp` is available on
   golden-eye (install nothing on the VPS); otherwise 🟡 and Stephen watches the joins.

## B. Blackouts (VERIFY 2)
6. `PUT /api/blackouts/settings` with a second preset "Card" (picture look, the picture from above, message
   "We'll be right back", mute on). On a second service from the same recording:
   `PUT /api/content/{id}/blackouts` with two ranges: 1:00 to 1:20 "Fade to black", 2:30 to 2:45 "Card".
   Wait until the content's blackouts say the pieces are ready.
7. Schedule and air it as in step 3 (T+10, same channels). Receipt notes no left-out piece.
8. In the replay: 1:00 to 1:20 black and silent, 2:30 to 2:45 the card and silent, to within 0.5 s at each edge
   (frames and `ffmpeg -af silencedetect` if the replay can be downloaded; else 🟡 for Stephen).

## C. A restart in the middle (VERIFY 3)
9. A third service: intro slot + one blackout at 2:00 to 2:10, scheduled to the **Test provider channel only**.
   90 s after it goes live: `docker restart urpost-core-staging-core-1` (staging only, never production).
10. After the restart the broadcast resumes (record how long it was off), ends on time, and the receipt shows one
    interruption and the resume position matching the service clock (within 5 s). The Test provider's recorded file
    (`GET /api/broadcasts/{entry}` destination detail) shows the pieces after the resume in order.

## D. Live comments and replies (VERIFY 7, 8)
11. During step 4's broadcast: post one chat message on the YouTube live (from any account Stephen allows; if none can
    be posted automatically, 🟡 and Stephen posts "test prayer request please pray for my family" himself) and one
    comment on the RORE Test live video. Both appear in `GET /api/live/comments` within 60 s, the prayer one marked.
12. Reply once to each from staging (`POST /api/live/comments/{id}/reply {"text":"Thank you, we're praying with you.","checked":false}`).
    Record each `reply_state`. A Facebook refusal about permissions means the RORE Test Page needs signing in again
    for `pages_manage_engagement` (🟡, Stephen). Confirm the reply is visible on the platform.
13. `GET /api/limits` on staging: YouTube units used today are counted.

## E. Plan B (VERIFY 9)
14. A fourth service scheduled for T+30 to Stephen Vidal YT. Once it is `primed`: `GET /api/planb/{entry}` returns the
    kit (title, description, downloads); download the recording link and check its size. Then
    `POST /api/planb/{entry}/sent-by-hand {"channel_ids":[<Stephen Vidal YT>]}`: the primed YouTube event is removed
    (ask YouTube), the entry is `published` with a `sent` by-hand delivery, and the broadcast is `canceled`. A second
    call answers 409. Nothing goes live at T+30.

## Clean up
Leave everything on staging (it is disposable). Delete cookie jars and downloaded replays. In YouTube Studio nothing
needs deleting (Unlisted).

## Result
`ops/hermes/done/014-staging-sunday-path.result.md` on branch `hermes/014`, from the template, with this checklist at
the top (🟢 pass, 🔴 fail, 🟡 not run or for Stephen, one line of evidence each):
```
- [ ] Intro and closing encoded ahead of time (1)
- [ ] Pre-flight passed with intro/closing lines (3)
- [ ] Aired intro → service → closing, receipt lists the running order (4)
- [ ] Joins clean in the replay (5)
- [ ] Blackout pieces ready before the start (6)
- [ ] Black and card shown and silent at the right times (8)
- [ ] Restart mid-service resumed at the clock, one interruption on the receipt (9-10)
- [ ] Live chat and Facebook comment read, prayer marked (11)
- [ ] Replies sent and visible (12)
- [ ] Plan B kit, sent by hand once, nothing went live (14)
- [ ] Nothing touched production or a church channel
```
Times in UTC and America/New_York, the staging commit, and what you did not verify.
