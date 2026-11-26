# 005: Clean up what task 004 left behind

Goal: remove the rehearsal leftovers from task 004 using the app's own remove paths, as in task 003. Stephen asked for this clean-up (Nov 26, 2026, project chat). Do not delete rows or files directly. Sign in as the admin account as in 003; never print a password or key.

## In scope (check each one's name and created time first; if it does not match the task 004 report, leave it and say so)
- Content **45** `Rehearsal 004`, with its calendar entry **7** and broadcast (completed, so the content cannot be erased: archive it only).
- Library recording **22** `Rehearsal 004 test pattern` (122.9 MB).
- Test channels **7** and **8** (`Rehearsal test`, `Rehearsal test 2`).

## Not in scope
The heartbeat Worker, its KV namespace, the workers.dev subdomain, the secrets file, every other channel, schedule, recording and alert.

## Steps
1. **Look first.** Read each item; record name, status, created time. If anything is on air or sending, stop.
2. **Content 45.** `POST /api/content/45/archive`. It already aired, so "Delete for good" will answer 409 and stay archived: record that.
3. **Recording 22.** `DELETE /api/library/22`. The archived content still uses it, so 409 is expected: record the reason and leave it (do not work around it).
4. **Channels 7 and 8.** `GET /api/channels/{id}/usage`, then `DELETE /api/channels/{id}`. They keep their row as `removed` so the receipts keep their names. A refusal is recorded, not worked around.
5. **Nothing else changed.** Compare counts before and after for `content_items`, `media_items`, `channels`, `calendar_entries`, `alerts`; say which differences are expected.

## Result
`ops/hermes/done/005-clean-up-task-004.result.md` on branch `hermes/005`, from `ops/hermes/TEMPLATE.result.md`, with a pass/fail line per step and what is left for Stephen to remove by hand (expected: recording 22 stays while content 45 uses it).
