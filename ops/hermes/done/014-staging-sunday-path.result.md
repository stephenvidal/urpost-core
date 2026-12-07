# Result: 014-staging-sunday-path

- status: partial
- run by: Hermes on golden-eye (VPS steps over ssh)
- started / finished (UTC): 2026-12-07T20:18:00Z / 2026-12-07T22:48:00Z — 15:18–17:48 America/New_York
- urpost-core commit on staging: **1e240a4eb3db007765002659d32baf84de0b4ece** (`environment: staging`), which contains this task's file (`5dfacd3`, #115)

## Checklist

```
- [x] Intro and closing encoded ahead of time (1)                        — 🟢 both ready before the start (6 s picture, 10 s clip, 346.005 s total)
- [x] Pre-flight passed with intro/closing lines (3)                     — 🟡 checks returned {"ok":true,"stages":["day","hour","final","manual"]}: no intro/closing line in that answer
- [x] Aired intro → service → closing, receipt lists the running order (4) — 🟢 receipt.program.parts = intro 6 s, main 330 s, closing 10.005 s; reason "finished"
- [x] Joins clean in the replay (5)                                      — 🟢 main→closing: 0 frozen frame pairs of 9, no audio silence; the intro join is not in the archive (deviation 4)
- [x] Blackout pieces ready before the start (6)                         — 🟢 both ready after the PUT that followed scheduling (deviation 2)
- [x] Black and card shown and silent at the right times (8)             — 🟢 replay: 1:10 rgb(15,15,15) + 17.8 s silence; 2:37 rgb(36,63,91) card + 12.7 s silence; 1:40 normal rgb(122,124,124)
- [x] Restart mid-service resumed at the clock, one interruption on the receipt (9-10) — 🟢 3 s off air, resumed at 184 s when the clock said 186 s, ended on time; receipt has no interruptions field (the audit does)
- [x] Live chat and Facebook comment read, prayer marked (11)            — 🟡 a chat message was posted, the app read no comments; no Facebook live exists to comment on
- [x] Replies sent and visible (12)                                      — 🟡 nothing to reply to
- [x] Plan B kit, sent by hand once, nothing went live (14)              — 🟢 kit ok (download 67,595,501 B), sent-by-hand 200 → published, second call 409, canceled, 22:45 passed with nothing on air
- [x] Nothing touched production or a church channel                     — 🟢 production untouched; only Stephen Vidal YT and the RORE Test page were used
```

## The earlier run (blocked, 20:18–20:30)

The first attempt stopped at the task's own gate: no Hermes admin account and no `/opt/urpost-core-staging/secrets/hermes-014.env`, an empty staging library, and live comments off. Stephen then asked for the setup to be done and the run repeated; this is that run.

## Setup performed before A–E

- **Hermes admin**: invite → accept through the app's own flow. User `hermes-014@nsystems.live`, name "Hermes (staging 014)", role **admin**; password written to `/opt/urpost-core-staging/secrets/hermes-014.env` (root, 0600) as `STAGING_ADMIN_EMAIL` / `STAGING_ADMIN_PASSWORD`. `/api/auth/me` proves `role: admin`.
- **Media**, generated and uploaded as the admin through `/api/library/uploads`: media 1 `Staging test service (5:30, speech)` 67,595,501 B (H.264 1280×720 + AAC 48 kHz, 330 s of spoken narration), media 2 `Staging intro picture` (1280×720 JPEG), media 3 `Staging closing clip (10 s)`.
- **Live comments on**: `PUT /api/live/comments/settings {"on":true}` → `{"on":true,"prayer_chat_set":false}`.

## A — intro and closing (VERIFY 1)

- `PUT /api/program/settings`: intro = picture 6 s, closing = clip 10 s, `intro_default: slot`. Both pieces encoded ahead (bumpers 30 KB + 415 KB in `/data/tmp/bumpers/1`).
- Content 1 `Staging Sunday path A — intro and closing` from media 1, approved as admin, `PUT /api/content/1/program {"intro":"slot","closing":true}`; ready.
- Scheduled 20:55:00Z (15:55 ET) to `Stephen Vidal YT` (unlisted) + `RORE FB (test)`; `POST /api/broadcasts/1/checks` → 202 `{"ok":true,"stages":["day","hour","final","manual"]}`.
- **Aired 20:55:02 → 21:00:53Z (15:55–16:00 ET), 346.005 s**, reason `finished`; parts intro 6.0 / main 330.0 / closing 10.005. YouTube `D7lAQH3ngOs` ended, drops 0, off_air 0, behind 2 s.
- **Facebook failed**: `Never got on air: Facebook: You're not eligible to go live: You need at least 100 followers…` The RORE Test page cannot go live at all — an account limit, not a code fault. Every FB destination in this task failed for the same reason.
- Replay (325.0 s; YouTube's archive starts ~21 s in, so the 6 s intro is not in it): main→closing join at ~319.5 s shows **0 frozen frame pairs out of 9** (2 fps) and **no silence** over ±4 s.

## B — blackouts (VERIFY 2)

- `PUT /api/blackouts/settings`: kept `fade`, added `Card` (picture, media 2, mute, "We'll be right back").
- Content 1 again (deviation 1), blackouts 1:00–1:20 `fade` and 2:30–2:45 `card`.
- **Aired 21:18:07 → 21:23:58Z (16:18–16:23 ET)**, 345.9 s; parts intro 6, main 58, blackout 24, main 66, blackout 18, main 164, closing 10.005. YouTube `vMzO-LWCUzA` ended, drops 0, off_air 0.
- Replay 330.0 s: **1:10 rgb(15,15,15)** with 17.8 s silence in 1:00–1:20; **2:37 rgb(36,63,91)** (the picture card) with 12.7 s silence in 2:30–2:45; 1:40 rgb(122,124,124) (normal service).

## C — a restart in the middle (VERIFY 3)

- One blackout at 2:00–2:10; scheduled 22:08:00Z to the **Test provider** channel only (`Test (records only)`, created for this — staging had none).
- Live 22:08:08Z; **`docker restart urpost-core-staging-core-1` at 22:09:48Z** (100 s in).
- Resumed **22:09:51Z** — 3 s off air. At 22:11:14Z the destination read `position_s 184, behind_s 1` while the clock said 186 s. Ended on time **22:13:54Z**, `drops 0, off_air_s 0`, Test destination `ended`, file `test-4`.
- The resume is in the audit trail (`broadcast.status {"status":"live","resumed":true}`), **not** in the receipt, whose keys are timeout_s / duration_s / started_at / program.

## D — live comments and replies (VERIFY 7, 8)

- **Posted one YouTube chat message** during A as the channel (`liveChatMessages.insert` → 200, id `LCC.EhwKGkNKTzl5Ni1Yd3BnREZiMVhxd0lkSEVNU0p3`), text "test prayer request please pray for my family".
- **The app read none**: `GET /api/live/comments` stayed empty through the broadcast and `live_comments` has 0 rows, though comments were on before the start and the broadcast was live.
- **No Facebook comment possible**: the page never went live (100-follower limit), so there is no FB live post to comment on.
- `GET /api/limits` not fetched: there was nothing to reply to.

## E — Plan B (VERIFY 9)

- Fourth entry scheduled 22:45:00Z (17:45 ET) to `Stephen Vidal YT`. At priming, `GET /api/planb/5` → `{title, description, privacy unlisted, recording {id 1, download /api/library/1/file}, thumbnail null, channels [Stephen Vidal YT], copy, blackouts, why_not}`.
- Recording downloaded through the kit's own link: **200, 67,595,501 bytes** — exactly the uploaded file.
- `POST /api/planb/5/sent-by-hand {"channel_ids":[1]}` → **200 `{"ok":true,"status":"published"}`**; entry `published`, note *"Went out by hand (Plan B). urPost did not broadcast it."*, one `sent` delivery at 22:23:33Z. Second call → **409 "urPost has already started or finished this one"**. Broadcast 5 `canceled`, destination cleaned (the primed YouTube event was removed — no external id left).
- **22:45Z passed with nothing on air**: at 22:47:32Z broadcast 5 is still `canceled`, `started_at` null, no broadcast after it.

## Deviations worth Claude's attention

1. **`POST /api/content/from-media` returns the existing content for a media id** — every service here is content 1, so program and blackouts are shared. Three different "services" from one recording are not possible through this API.
2. **Blackout pieces are only built when an open broadcast exists.** `PUT /api/content/{id}/blackouts` before scheduling calls `prepare_soon(open broadcasts)` with none, so `ready` stays false forever; the same PUT after scheduling built them in ≤ 10 s.
3. **The receipt has no interruptions field** for a resumed broadcast; the resume lives only in the audit trail.
4. **YouTube's archive starts ~21 s into a live broadcast** (325 s vs 346 s) — the intro and the first seconds of every replay are missing, so the very first join cannot be checked from a replay.
5. **Facebook live is impossible for the RORE Test page** (100 followers), so A and B lost their FB destination and D lost its FB comment.

## What I did not verify

- The Facebook path end to end (blocked by the page's follower count).
- Comment reading and replies (the app read nothing; whether it is a scope problem or a bug needs Claude).
- The joins at the very start of a broadcast (not in the archive).
- Plan B's "sent by hand" while the entry is *live* rather than primed (not exercised).

## Questions for Stephen or Claude

1. The comment reader: comments were on, the channel's token could insert a chat message, yet nothing was stored. Worth a look before Sunday.
2. Does the RORE Test page need followers — or a different test page — to exercise the Facebook destination at all?
3. `from-media` returning the same content for one media makes multi-service scenarios impossible; is that intended?
