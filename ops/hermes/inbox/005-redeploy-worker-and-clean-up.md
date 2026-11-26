# 005: Redeploy the heartbeat Worker, and clean up what task 004 left behind

Goal: (A) put the fixed heartbeat Worker (no KV writes after the alert, PR #73) on Cloudflare, and (B) remove the rehearsal leftovers from task 004 using the app's own remove paths, as in task 003. Stephen asked for this clean-up (Nov 26, 2026, project chat). Do not delete rows or files directly. Sign in as the admin account as in 003; never print a password or key.

## Part A: redeploy the Worker
Secrets come from `/opt/urpost-core/secrets/hermes-004.env` as in task 004 (never printed).
A1. Check `deploy/cloudflare/heartbeat/worker.js` in your checkout of `main` contains the line `if (!ok && prev.alerted) return { state: prev, tell: null }`; if not, `blocked` (PR #73 is not merged). Run `node --test deploy/cloudflare/heartbeat/worker.test.mjs` (throwaway `node:22` container if needed): 5 pass.
A2. Before: record KV `beat` (expect `{"fails":0,"alerted":false}` or absent), the cron, and the bindings, vars and secret names of `urpost-heartbeat`. If a service is on air or starts within 30 minutes, wait.
A3. Deploy the new `worker.js` the same way as in task 004 (Workers API, same metadata: KV binding `STATE`, vars, cron `* * * * *`, `workers_dev` false). Do not change or re-enter the two secrets (`HEARTBEAT_TOKEN`, `TELEGRAM_BOT_TOKEN`); confirm they are still listed afterwards. Do not repeat the missed-heartbeat test: it would send two Telegram messages for nothing.
A4. After: download the deployed script and confirm it contains the guard line; cron still attached; `tail` shows two scheduled runs 60 s apart with outcome ok; KV `beat` unchanged; `GET /api/heartbeat` with the key is 200. No Telegram message may result.

## Part B: clean-up
### In scope (check each one's name and created time first; if it does not match the task 004 report, leave it and say so)
- Content **45** `Rehearsal 004`, with its calendar entry **7** and broadcast (completed, so the content cannot be erased: archive it only).
- Library recording **22** `Rehearsal 004 test pattern` (122.9 MB).
- Test channels **7** and **8** (`Rehearsal test`, `Rehearsal test 2`).

### Not in scope
The heartbeat Worker (apart from Part A), its KV namespace, the workers.dev subdomain, the secrets file, every other channel, schedule, recording and alert.

### Steps
1. **Look first.** Read each item; record name, status, created time. If anything is on air or sending, stop.
2. **Content 45.** `POST /api/content/45/archive`. It already aired, so "Delete for good" will answer 409 and stay archived: record that.
3. **Recording 22.** `DELETE /api/library/22`. The archived content still uses it, so 409 is expected: record the reason and leave it (do not work around it).
4. **Channels 7 and 8.** `GET /api/channels/{id}/usage`, then `DELETE /api/channels/{id}`. They keep their row as `removed` so the receipts keep their names. A refusal is recorded, not worked around.
5. **Nothing else changed.** Compare counts before and after for `content_items`, `media_items`, `channels`, `calendar_entries`, `alerts`; say which differences are expected.

## Result
`ops/hermes/done/005-redeploy-worker-and-clean-up.result.md` on branch `hermes/005`, from `ops/hermes/TEMPLATE.result.md`, with a pass/fail line per step of Parts A and B and what is left for Stephen to remove by hand (expected: recording 22 stays while content 45 uses it).
