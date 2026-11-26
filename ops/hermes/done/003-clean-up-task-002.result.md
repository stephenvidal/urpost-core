# Result: 003-clean-up-task-002

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-26T04:18:40Z / 2026-11-26T04:21:00Z
- urpost-core commit deployed: c1b2c15 (unchanged; this task only used the app's API as `codex@nsystems.live`, role `admin`)

Deployed commit on the VPS was not touched, and nothing was deleted in the database or on disk by hand: every removal went through the app's own endpoints.

## Step 1 — look first (all matched the task 002 report)

- Content **44**: `broadcast`, `Streambox Test Sc · Nov 25, 2026`, created `2026-11-25T23:02:46Z`, `archived_at=null`, `latest_approved_rev=1`.
- Calendar entry **6**: `scheduled`, `2026-12-02T23:10Z`, destinations `[2, 6]`, no deliveries.
- Series **4**: `Streambox Test Sc`, Wed 18:10, `week1`, `active=true`, `removed_at=null`.
- Media **20**: `recording`, `streambox-2.mp4`, 19,847,388 bytes, created `22:25:36Z`. Media **21**: `recording`, `streambox-3.mp4`, 19,846,082 bytes, created `23:02:45Z`.
- Broadcast **4**: `scheduled`, `receipt={}` (no platform event had been made), so the gate "stop if it is anything but scheduled" did not apply.
- Slot **21**: `filled` → entry 6. Feeds **1–3**: all `done` (`media_id` 19, 20, 21).

## Step 2 — archive content 44 (pass)

`POST /api/content/44/archive` → **HTTP 200**, `archived_at=2026-11-26T04:19:07.407347Z`, audit `content.archive` (`entries_cancelled: 1`). Afterwards:

- entry 6 → `cancelled`, note "Cancelled because the content was archived";
- broadcast 4 → `canceled`, `receipt={}` — **no YouTube or Facebook event was ever created for entry 6**, so none existed to touch;
- slot 21 → `skipped`, note "Its scheduled entry was cancelled";
- content 44 → `archived_at` set (and `series_id` cleared later by the series removal, as the app does).

## Step 3 — remove series 4 (pass)

`DELETE /api/series/4` → **HTTP 200**, `{"ok": true}`, audit `series.remove` (`name: Streambox Test Sc`). `GET /api/bin` now lists:

- `schedule 4` — `Streambox Test Sc`, removed `2026-11-26T04:20:24Z`, expires `2026-12-26`;
- `content 44` — `Streambox Test Sc · Nov 25, 2026` (Broadcast), removed `2026-11-26T04:19:07Z`, expires `2026-12-26`;
- `schedule 3` — `Streambox test`, removed earlier by Stephen on 2026-11-25.

Saturday Service (1) and Tuesday Bible Study (2) are still active and unremoved (Sat 11:00, Tue 19:30, both `week1`). **They were not touched by this clean-up**, but two edits to them were recorded under Stephen's own account while the run was in progress: audits 315 `series.change` (series 1, actor 1, 04:19:31Z) and 316 (series 2, actor 1, 04:19:33Z). Those are not mine — every call in this task was made as `codex@nsystems.live`, actor 3.

## Step 4 — recordings (pass, one expected 409)

- `DELETE /api/library/20` → **HTTP 200** `{"ok": true}`, audit `media.delete`; the row is gone and `/data/media/1/20-streambox-2.mp4` is gone from disk; `/api/library/20` now 404.
- `DELETE /api/library/21` → **HTTP 409** `{"detail": "Content still uses this file"}` — expected, because archived content 44 still references it. Left in place, not worked around; the file is still there (19,846,082 bytes) and `/api/library/21` still 200.

## Step 5 — feeds 1 to 3 (skipped by design: no remove exists)

Left as history, unchanged by the clean-up:

- feed 1 `done`, `media_id=19` (recording 19, still in scope "leave alone");
- feed 2 `done`, `media_id=20` — that recording is now deleted, so the id is a dangling reference, which the app keeps as history;
- feed 3 `done`, `media_id=21` (recording 21 kept).

## Step 6 — nothing else changed (pass)

Counts before → after:

- `content_items` 44 → 44 (archived, row kept)
- `series` 4 → 4 (removed, row kept)
- `calendar_entries` 6 → 6 (entry 6 cancelled, row kept)
- `channels` 6 → 6
- `media_items` 21 → **20** (media 20 deleted — the only real removal)
- `alerts` 34 → 34 (no alert was created or changed by the clean-up)
- `approvals` 12 → 12, `broadcasts` 4 → 4, `deliveries` 5 → 5

## What is now in Recently removed

Schedule 4 `Streambox Test Sc` (until 2026-12-26) and content 44 `Streambox Test Sc · Nov 25, 2026` (until 2026-12-26); schedule 3 `Streambox test` from earlier sits there until 2026-12-25.

## What could not be removed, and why

- **Recording 21** (`streambox-3.mp4`, 19,846,082 bytes): the app refuses while archived content 44 still uses it. Stephen can delete it in Library once content 44 leaves Recently removed (30 days) — or by restoring and re-archiving is not needed; it is simply blocked until then.
- **Feeds 1–3**: the app has no remove for a feed; they stay as history.
- **The R2 copies** stay in the bucket, as the task says: `recordings/1/20-streambox-2.mp4` (19,847,388 bytes — now orphaned locally) and `recordings/1/21-streambox-3.mp4` (19,846,082 bytes). Removing them is a bucket-side action nobody asked for.

## What I did not verify

- That the deleted recording 20 is also gone from any backup taken before this run (no backup was touched).
- Whether Stephen's two `series.change` edits (series 1 and 2, 04:19:31–33Z) were intended; I only observed them in the audit log.

## Questions for Stephen or Claude

1. Stephen: recording 21 will unblock when content 44 ages out of Recently removed; delete it then if you want it gone. The two R2 objects above are still there.
2. Claude: nothing in the removal paths failed. The only surprise was the two `series.change` audits under actor 1 during the run, from someone editing series 1 and 2 in the app at the same time.
