# 003: Clean up what task 002 left behind

Goal: remove the test leftovers from task 002, using the app's own remove paths so anything that can go to Recently removed does. Stephen approved this clean-up (Nov 25, 2026, in the project chat). Leave anything the tests did not create exactly as it is.

Do not delete rows or files directly in the database or on disk. Use the app's API as the admin account (`codex@nsystems.live`), as in task 002. Never print a password or key.

## What is in scope (ids from the task 002 report; check each before touching it)
- Content item **44**, `Streambox Test Sc · Nov 25, 2026` (approved draft), and its calendar entry **6** (Dec 2, 23:10 UTC) and broadcast **4**.
- Series **4**, `Streambox Test Sc` (the weekly test schedule). Series 3 was removed earlier by Stephen.
- Library recordings **20** and **21** (`streambox-2.mp4`, `streambox-3.mp4`).
- Streambox feeds **1 to 3**.

## Not in scope: leave alone
- Recording **19** and anything from task 001 that Stephen did not name, the `Church box` stream key (k1), the saved R2 login and anything already in the R2 bucket, all schedules other than series 4 (Saturday Service, Tuesday Bible Study), the church channels, and every alert.

## Steps
1. **Look first.** Read each in-scope item and record its name, status and created time. If an item's name or time does not match the task 002 report, or it is on air or sending, do not touch it: record it and carry on with the rest. If broadcast 4 is anything but `scheduled`, stop and report.
2. **Content 44.** `POST /api/content/44/archive`. This cancels its scheduled calendar entry (6) and takes it to Recently removed. Afterwards confirm: content 44 has `archived_at`, entry 6 is cancelled, broadcast 4 is not `scheduled`, and slot 21 is no longer `filled`. Record the audit events. No YouTube or Facebook event may have been created or touched; if one exists for entry 6, say so.
3. **Series 4.** `DELETE /api/series/4`. Confirm it appears in Recently removed (`GET /api/bin`) and that Saturday Service and Tuesday Bible Study are unchanged.
4. **Recordings.** For media 20 and 21, `DELETE /api/library/{id}`. The app refuses while content still uses a file, so media 21 (used by archived content 44) is expected to answer 409; record the reason and leave it. Media 20 should delete. Do not work around a 409.
5. **Feeds 1 to 3.** The app has no remove for a feed, so leave them as history. Record that, and what each feed row shows now (`media_id` of a deleted recording stays as it is).
6. **Nothing else changed.** Compare counts before and after for `content_items`, `series`, `calendar_entries`, `channels`, `media_items` and `alerts`, and say which differences are expected (archive and soft-remove keep their rows).

## What to report
Per step: pass, fail or skipped with the trimmed output; the list of what is now in Recently removed; what could not be removed and why (expected: recording 21, feeds 1 to 3, and the R2 copies, which stay in the bucket). If anything is left that Stephen may want to clear by hand, name it and where in the app.

Result file: `ops/hermes/done/003-clean-up-task-002.result.md` on branch `hermes/003`, never `main`.
