# 002: Streambox push that matches a schedule, and the R2 copy

Goal: prove that a push during a schedule's time is matched to it, filed as an unapproved draft that airs one week later, and (if Stephen saved an R2 login in the app) that the recording was copied to R2. Nothing here goes to any platform and nothing is approved.

Run this only after 001 is `done` and the change that adds R2 (this PR) is deployed (the Streambox screen has a "Back up to Cloudflare R2" card).

## Before you start (Stephen does these in the app, then tells Hermes the time)
1. Services › Schedules › New: type Study, **every week on today's weekday**, time = about 20 minutes from now (organization time zone), any non-church channel that takes live video (the Test or personal channel), name `Streambox test`, and under "Recorded by the streambox" choose "Yes, air it a week later".
2. Optional: Settings › Streambox › Back up to Cloudflare R2: save the account id, bucket and the token's key and secret, and press "Test the login". (If skipped, steps 5 and 6 are skipped.)
3. A stream key made in the app and `/opt/urpost-core/secrets/streambox-test.env` exist, as in task 001.

If the schedule does not exist or its time is more than 2 hours from now: result `blocked`.

## Steps
1. **Push inside the window.** Start the push between 10 minutes before the schedule's time and the time itself (the app marks a slot missed 10 minutes after its start when no feed has begun, and raises alerts), run `deploy/mediamtx/test-push.sh "rtmp://$STREAMBOX_HOST:1935/in" "$STREAMBOX_KEY" 60` exactly as in 001 (key from the env file, never printed). Record the exit code.
2. **Matched.** About 90 seconds after the push ends, read the feed row from core's database (read-only): `status=done`, `series_id` = the `Streambox test` schedule, `matched_slot_id` not null, `content_id` not null, `asked=0`.
3. **The draft.** The content item for `content_id`: `kind=broadcast`, `series_id` set, `not_before` about one week after the matched slot minus one minute, and its first revision has `author_kind=streambox`. There must be **no approval** row for it.
4. **Where it will air.** `GET /api/streambox` (or the Streambox screen) shows the feed going to the slot one week later. Record that slot's date. (If a read-only helper is not available, read `series_slots` for that series and say which slot is next week.)
5. **R2 copy** (only if R2 is saved). The feed's `detail.r2` has `key` and `size` equal to the media item's size and `detail.r2_error` is empty. Record both numbers. Do not print the R2 secret; you do not need it.
6. **Failure path** (only if R2 is saved). Do not change the saved login. Just report whether any `streambox.r2_failed` audit event exists.
7. **Nothing else happened.** No calendar entry, broadcast, delivery or alert about a platform was created for this content (it is unapproved, so it must not be scheduled).

## Clean up
Leave everything for Stephen: remove the `Streambox test` schedule (it goes to Recently removed), archive the draft, delete the recording. Do not delete anything yourself.

## Expected results
- Feed `done`, matched to the schedule, draft unapproved, goes to next week's slot, R2 copy present when configured, no platform activity.

## Results section
`ops/hermes/done/002-schedule-match-and-r2.result.md`, from `ops/hermes/TEMPLATE.result.md`.
