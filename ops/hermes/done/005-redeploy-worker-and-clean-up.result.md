# Result: 005-redeploy-worker-and-clean-up

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-26T22:02:00Z / 2026-11-26T22:10:00Z
- urpost-core commit deployed: a32a692 (main, includes PR #73 "Heartbeat Worker: stop KV writes after the alert")
- Worker: `urpost-heartbeat`, cron `* * * * *`, KV `urpost-heartbeat` (`412ac1eac8414c87b3022546d5e62154`)

## Part A — redeploy the Worker

**A1 — pass.** `deploy/cloudflare/heartbeat/worker.js` contains `if (!ok && prev.alerted) return { state: prev, tell: null }` (line 13). `node --test deploy/cloudflare/heartbeat/worker.test.mjs` → `# tests 5 / # pass 5 / # fail 0` on Node v20.20.2, no container needed.

**A2 — pass (before).**
- KV `beat`: `{"fails":0,"alerted":false}` (HTTP 200).
- cron: `* * * * *`, unchanged since 2026-11-26T18:45:35Z.
- bindings: `CORE_URL` (plain), `FAIL_AFTER=3` (plain), `TELEGRAM_CHAT_ID` (plain), `STATE` (kv_namespace `412ac1ea…2154`), `HEARTBEAT_TOKEN` (secret_text), `TELEGRAM_BOT_TOKEN` (secret_text); secrets endpoint listed both names.
- Quiet window: `healthcheck quiet --minutes 30` exited 0 — nothing on air and nothing starting within 30 minutes.

**A3 — pass.** Deployed the new `worker.js` through the Workers API with the same metadata as task 004 (KV `STATE`, vars `CORE_URL`/`FAIL_AFTER`/`TELEGRAM_CHAT_ID`, compatibility date 2026-11-01, `workers_dev` false): `upload: 200 success: True`, etag `6c22c24a…f674`. The two secrets were **not** re-entered or changed.

**A4 — pass.**
- Downloaded the deployed script back (`GET /accounts/…/workers/scripts/urpost-heartbeat`): 2920 bytes and it contains `if (!ok && prev.alerted) return { state: prev, tell: null }`.
- cron still `* * * * *`; secrets still `['HEARTBEAT_TOKEN', 'TELEGRAM_BOT_TOKEN']`; bindings unchanged.
- `wrangler tail` (after the deploy) showed four consecutive scheduled runs — **22:04:54Z, 22:05:54Z, 22:06:54Z, 22:07:54Z**, exactly 60 s apart — each `outcome: ok`, `exceptions: []`, cron `* * * * *`.
- KV `beat` unchanged `{"fails":0,"alerted":false}`; `GET /api/heartbeat` with the key → 200. If the secrets had been lost the Worker would have seen 401s and `fails` would have climbed — it did not, so secrets and bindings survived the deploy.
- No Telegram message: no state transition happened (`alerted` never became true), so the Worker had nothing to send. This is also the evidence that the redeploy itself was silent.

Note: the missed-heartbeat test was **not** repeated, as instructed.

## Part B — clean-up

**Step 1 — look first (all matched the 004 report).**
- Content **45** `Rehearsal 004`, created 2026-11-26T18:54:08Z, media 22, `archived_at: null`, rev 1 approved.
- Entry **7**: 2026-11-26T19:14:00Z, `published`, destinations [7, 8]; broadcast **5** `completed`, reason "stopped by a person".
- Recording **22** `Rehearsal 004 test pattern`, 122,920,764 bytes, created 18:53:27Z.
- Channels **7** `Rehearsal test` and **8** `Rehearsal test 2`, provider `test`, `connected`, usage `{"upcoming":[],"busy":null}` — nothing on air or sending.

**Step 2 — archive content 45: pass.** `POST /api/content/45/archive` → 200, `archived_at 2026-11-26T22:03:59.593621Z`.

**Step 2b — delete for good: pass as specified.** `DELETE /api/content/45` → **409** `"It was sent to a channel, so its receipts stay. It remains archived"`, exactly as the task predicted.

**Step 3 — recording 22: pass, but the app allowed it (not the expected 409).** `DELETE /api/library/22` → **200 `{"ok": true}`**. Main now carries PR #72 ("only upcoming use locks a library file"), so an archived broadcast that already aired no longer counts as use: the row remains with `removed_at 22:03:59.982791Z` and `size 0`, and `/data/media/1/22-rehearsal-004.mp4` is gone from disk (confirmed). Nothing was worked around — this is the app's current rule, and the task's 409 expectation is out of date.

**Step 4 — channels 7 and 8: pass.** Usage read first (`{"upcoming":[],"busy":null}` for both), then `DELETE /api/channels/7` → 200 `{"ok": true, "entries_changed": 0, "entries_cancelled": 0}` and the same for 8. Both rows stay with `status: removed`, so the receipts keep their names.

**Step 5 — nothing else changed: pass.** Counts before → after: `content_items` 45 → 45 (archived), `media_items` 12 → 12 (soft-removed, row kept), `channels` 8 → 8 (removed, rows kept), `calendar_entries` 7 → 7, `alerts` 5 → 5. No rows erased, and no other channel, schedule, recording or alert touched.

## What is left for Stephen by hand

- Nothing from this task's list. Recording 22 went with the app's new rule instead of waiting for content 45 to age out; content 45 stays in Recently removed until ~2026-12-26 (it has a receipt, so it cannot be erased).
- The heartbeat Worker, its KV namespace, the workers.dev subdomain and the secrets file stay deployed, as instructed.

## What I did not verify

- That no Telegram message arrived — inferred from the unchanged KV state (no transition, so nothing was sent); the chat itself is yours to glance at.
- The guard line's runtime behaviour after an alert: that is what PR #73 fixes, but re-testing it would send two Telegram messages, which the task forbids.

## Questions for Stephen or Claude

1. Claude: the 409 expectation for recording 22 no longer holds after PR #72 — worth updating task text if similar clean-ups come up.
