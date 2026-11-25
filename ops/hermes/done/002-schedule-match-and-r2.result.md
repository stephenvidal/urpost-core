# Result: 002-schedule-match-and-r2

- status: partial
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-25T22:22:00Z / 2026-11-25T22:31:00Z
- urpost-core commit deployed (if relevant): c1b2c15cab5794f23547c42bc3fd76b4ddac19a1 — autodeploy at 22:18:31Z, equals `main`; the Streambox screen carries the "Back up to Cloudflare R2" card.

Prerequisite: 001 is `done` (its result is on branch `hermes/001`, not merged, so `ops/hermes/done/` on `main` is still empty).

Setup I found before running (read from the app, not changed):
- Series 3 `Streambox test`: one-date `2026-11-25`, Wednesday 17:00 (slot at 22:00 UTC), destinations `Stephen Vidal YT` and `Test (records only)` — both non-church, correct. **`recording_cadence = hold`** ("Yes, hold it and ask me"), not "Yes, air it a week later", and it has a single slot, so there is no next-week occurrence to air into.
- The slot's time had already passed: at 22:10:04Z the app marked slot 19 `missed`, note "Nothing was ready for it", `feed_alerted=1`, after three "problem" alerts to Stephen's Telegram (21:43 "No recording yet", 22:00 "Nothing went live", 22:10 "No feed arrived").
- Because it was 22:23 and the window closes at 22:30, I ran step 1 instead of stopping. A push is harmless and the result shows exactly what the `hold` setting does.

## Steps

1. **Push inside the window — pass.** Ran on the VPS from `/opt/urpost-core/src` with `STREAMBOX_HOST`/`STREAMBOX_KEY` from `/opt/urpost-core/secrets/streambox-test.env` (never printed). `ffmpeg exit=0`; last stats `frame= 1800 fps= 30 q=30.0 Lsize= 19358kB time=00:00:59.98 bitrate=2643.5kbits/s`. Feed 2 `started_at 22:23:41`, `ended_at 22:25:37` — inside the allowed 10-minutes-before / 30-minutes-after window around 22:00.
2. **Matched — fail (two assertions).** Feed 2 row: `status=done` ✓, `series_id=3` ✓, `matched_slot_id=19` ✓, but `content_id=NULL` ✗ and `asked=1` ✗. Cause is the schedule's setting, not the matching: with `recording_cadence=hold`, `planned()` returns `{"where":"ask","why":"Streambox test is set to hold recordings and ask"}`, so the feed is filed and put in the library for a decision. Audit 301 `streambox.needs_decision` (`why: "Streambox test is set to hold recordings and ask"`) and alert 30 "Where should it go? Streambox test · Nov 25, 2026" sent at 22:25:41.
3. **The draft — not run.** No content item was created (`content_id` is null), so there is no `kind=broadcast` item, no revision, and nothing with `author_kind=streambox`. Newest content item is still 43 from 2026-10-22.
4. **Where it will air — fail as specified.** There is no slot a week later: `series_slots` for series 3 holds one row, id 19 at `2026-11-25 22:00` (`missed`). A one-date schedule has no next-week occurrence, so nothing a week on could be named.
5. **R2 copy — pass.** Feed 2 `detail.r2 = {"key":"recordings/1/20-streambox-2.mp4","size":19847388,"at":"2026-11-25T22:25:40.523600+00:00"}` and `detail.r2_error` is `None`. Media 20 `size=19847388`, so key and size agree; **19,847,388 bytes → 19,847,388 bytes**. I also asked R2 itself through the app's own client (`r2.client(settings, db, box, 1).size_of(key)`): `19847388`. The recording on disk is `/data/media/1/20-streambox-2.mp4`, 19,847,388 bytes, `ffprobe` `h264`/`aac`, 60.031 s.
6. **Failure path — pass.** No `streambox.r2_failed` audit event exists. The only R2 audit row is `streambox.r2.save` (`bucket: streambox`, actor 1). The saved login was not touched.
7. **Nothing else happened — pass.** No content item, so no calendar entry, broadcast or delivery was created for it: newest `content_items` id 43 (2026-10-22), `calendar_entries` 5 (2026-10-21), `broadcasts` 3 (2026-10-21), `deliveries` 5 (2026-10-18). No platform was contacted and nothing was approved (0 approvals for any streambox content). Caveat: four app "problem" alerts reached Stephen's own Telegram about the missing recording and where the file should go; email delivery failed with "Connection unexpectedly closed" (existing alert config, unrelated to this task).

## What I did not verify

- The draft, `not_before = one week later`, and the next-week slot — the schedule was not configured for them, so those code paths never ran.
- Playback of the recording by eye; only `ffprobe` metadata and the byte counts above.
- Anything about R2 retention or deletion (out of scope).

## Questions for Stephen or Claude

1. Stephen: to exercise the real path, make the schedule **recurring weekly** (every Wednesday, 17:00) with **"Yes, air it a week later"**, and set its time 20–30 minutes ahead of when Hermes will run, so the app has not already marked the feed missed. Then say run 002 again. With `hold` the app is behaving exactly as configured — it asks instead of drafting — and a one-date schedule has no next week to air into.
2. Claude: nothing here looks like a code fault. Matching bound the feed to slot 19 (`series_id`, `matched_slot_id` set), the recording filed, and the R2 copy landed and verified byte-for-byte. But `missed` fires 10 minutes after a slot with no feed, so a task that allows a push up to 30 minutes after the slot will always trip the missed-feed alert first if the push comes late; the task's window and the alert timing want reconciling.
