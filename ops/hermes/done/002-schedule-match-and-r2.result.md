# Result: 002-schedule-match-and-r2

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): run 1 2026-11-25T22:22:00Z–22:31:00Z (partial, wrong schedule setting); run 2 **2026-11-25T22:46:00Z–23:05:00Z** (the result below); then, on Stephen's instruction, an admin approval at 23:19:21Z and the alert-email fix at 23:58Z (both recorded at the end)
- urpost-core commit deployed (if relevant): c1b2c15cab5794f23547c42bc3fd76b4ddac19a1 — autodeploy at 22:18:31Z, equals `main`; the Streambox screen carries the "Back up to Cloudflare R2" card.

Prerequisite: 001 is `done` (its result is on branch `hermes/001`, not merged, so `ops/hermes/done/` on `main` is still empty).

## Setup for this run (read from the app, not changed)

- Stephen removed the earlier one-date series and made **series 4 `Streambox Test Sc`**: Wednesday 18:10 local (23:10 UTC), **recurring weekly** (slots 20–24, through 2026-12-23), **`recording_cadence = week1`** ("Yes, air it a week later"), destinations `Stephen Vidal YT` and `Test (records only)` — both non-church.
- Slot 20 (23:10 UTC) was `open` with `feed_alerted=0` when the run began, so nothing was marked missed before the push. The push went in at 23:00:44–23:01:48, inside the 10-minutes-before / 30-minutes-after window.

## Steps

1. **Push inside the window — pass.** Ran on the VPS from `/opt/urpost-core/src` with `STREAMBOX_HOST`/`STREAMBOX_KEY` from `/opt/urpost-core/secrets/streambox-test.env` (never printed). `ffmpeg exit=0`; last stats `frame= 1800 fps= 30 q=30.0 Lsize= 19358kB time=00:00:59.98 bitrate=2643.5kbits/s`. Feed 3 `started_at 23:00:50`, `ended_at 23:02:46`.
2. **Matched — pass.** Feed 3 row: `status=done`, `series_id=4`, `matched_slot_id=20`, `content_id=44`, `asked=0`, `note=NULL`.
3. **The draft — pass.** Content item 44: `kind=broadcast`, `title="Streambox Test Sc · Nov 25, 2026"`, `series_id=4`, `media_id=21`, **`not_before=2026-12-02 23:09:00`** (next week's slot 23:10 minus one minute). Its single revision, id 48: `rev=1`, **`author_kind=streambox`**, `author_id=NULL`, `body=""` (the series has no default description), `data={}` (no default speaker). **Approvals for it at that moment: 0** (`SELECT COUNT(*) FROM approvals JOIN revisions … content_id=44` → 0). Stephen had it approved afterwards as an admin — see the approval section at the end.
4. **Where it will air — pass.** The destination is series 4's next occurrence, slot **id 21 at 2026-12-02 23:10 UTC**. Confirmed three ways: `series_slots` row 21 (`open`), `content_items.not_before` 2026-12-02 23:09, and audit 307 `streambox.ready` with `when: "2026-12-02T23:10:00+00:00"`. No read-only `viewer-api` helper exists on the VPS, so this came from the database as the task allows.
5. **R2 copy — pass.** Feed 3 `detail.r2 = {"key":"recordings/1/21-streambox-3.mp4","size":19846082,"at":"2026-11-25T23:02:48.468756+00:00"}` and `detail.r2_error` is `None`. Media 21 `size=19846082`, so **19,846,082 bytes → 19,846,082 bytes**. A HEAD to R2 through the app's own client (`r2.client(settings, db, box, 1).size_of(key)`) returned `19846082`. The file on disk is `/data/media/1/21-streambox-3.mp4`, 19,846,082 bytes, `ffprobe` `h264`/`aac`, 59.946 s.
6. **Failure path — pass.** No `streambox.r2_failed` audit event exists; the run's only R2 activity is the successful copy. The saved login was not touched.
7. **Nothing else happened — pass.** For content 44 there is no calendar entry, no broadcast and no delivery (`calendar_entries` 5, `broadcasts` 3, `deliveries` 5 — all still the October rows; `content_items` rose 43 → 44 by exactly this draft; `approvals` stayed 11). No platform was contacted. Audits for the run: `streambox.started` (feed 3, series 4), `streambox.recorded` (media 21), `streambox.ready` (destination slot). App alerts went to Stephen's own Telegram: id 31 "No recording yet: Streambox Test Sc, Wed Nov 25 at 6:10 PM" at 22:45:19 (the pre-feed reminder, before the push) and id 32 "Recording filed: Streambox Test Sc · Nov 25, 2026" at 23:02:47. Email delivery was failing at the time with "Connection unexpectedly closed"; that was fixed afterwards, see the last section.

## Run 1, for the record (2026-11-25T22:22–22:31Z, status partial)

That run used the previous one-date series `Streambox test` (id 3) with `recording_cadence=hold`: the push matched the slot (feed 2, `series_id=3`, `matched_slot_id=19`) and the R2 copy verified (19,847,388 bytes HEAD-confirmed), but the feed was filed and asked instead of drafting (`content_id=NULL`, `asked=1`, `streambox.needs_decision`), and a one-date schedule had no next-week slot to air into. Both behaviours were correct for that configuration. Stephen then removed that series and created series 4, which is what passed above.

## Clean up

Nothing was deleted or archived. Afterwards, on Stephen's instruction, the draft (content 44) was approved as an admin and took the Dec 2 slot; the schedule, the recordings (media 19–21) and feeds 1–3 are otherwise untouched and left for Stephen to clear.

## What I did not verify

- Playback of the recording by eye; only `ffprobe` metadata and the byte counts above.
- That the draft actually airs on 2026-12-02 — it is approved and scheduled (entry 6), but nothing has been primed or sent to YouTube yet, so the airing itself is unproven.
- Anything about R2 retention or deletion (out of scope).

## Questions for Stephen or Claude

1. Stephen: the pass left real remains to clear when you are ready — the approved draft `Streambox Test Sc · Nov 25, 2026` (content 44, now scheduled for Dec 2 unless you cancel it), recording `streambox-3.mp4` (media 21), the earlier recording `streambox-2.mp4` (media 20) and feeds 1–2, and the `Streambox Test Sc` schedule itself if it was only for the test.
2. Claude: `missed` still fires 10 minutes after a slot with no feed, so a task that allows a push up to 30 minutes after the slot will trip the missed-feed alert if the push is late; this run avoided it by pushing before the slot. Worth reconciling the task's window with the alert timing.

## After the run — approval (Stephen's instruction, 2026-11-25T23:19:21Z)

Stephen asked Hermes to approve the draft as an admin. Signed in as `codex@nsystems.live` (`role: admin`; Hermes' own account is `monitor` and cannot approve) and called `POST /api/content/44/revisions/1/approve`:

- Approval **12** on revision 48, `approved_by=3`, at 23:19:21Z; audit `content.approve` (`rev: 1`).
- The approval filled the next week: calendar entry **6**, **2026-12-02 23:10 UTC**, destinations `[2, 6]` (Stephen Vidal YT + Test (records only)), privacy **public**, status `scheduled`; slot 21 `open → filled` (audit `series.filled`); broadcast **4** `scheduled`, 59.95 s.
- Alert "Scheduled: Streambox Test Sc, Wed Dec 2 at 6:10 PM" sent to Stephen's Telegram. No YouTube/Facebook event is created until priming near publish, so the entry can still be cancelled cleanly.
- Slot 20 (23:10 on Nov 25) ended `missed`: the push filed at 23:02 but no approved draft existed by 23:10, so the app took the following week.
- Stephen chose to **keep** the Dec 2 entry. Nothing else was changed; the schedule was not modified.

## After the run — alert email fixed (Stephen's instruction, 2026-11-25T23:58Z)

Every alert since the R2 deploy had `email: "failed: Connection unexpectedly closed"` while Telegram worked, so the saved SMTP password was wrong or stale. Fixed through the app's own settings endpoint, signed in as the admin account (`codex@nsystems.live`), with the password supplied from the vault (`GMAIL_SMTP_PASSWORD`) and never printed:

- `PUT /api/alerts/settings` — kept the rest of the config (kinds, Telegram on with its saved token, `smtp.gmail.com:587`, `starttls`, user and sender `vidalstephen@gmail.com`, to `vidalstephen@gmail.com`) and replaced only the SMTP password. HTTP 200; settings came back `email.has_password: true`, `email.ready: true`; audit `alerts.settings` (telegram on, email on), `alert_settings.updated_by=3` at 23:58:40Z.
- `POST /api/alerts/test {"outlet":"email"}` — `{"email": "sent"}` (HTTP 200, audit `alerts.test`, subject `email`, detail `{"samples": false, "email": "sent"}` at 23:58:43Z). The same `alerts.deliver` → `send_email` path that real alerts use.
- Alerts 31–34 keep `email: "failed"` in their delivery record: that is history, not a live fault. New alerts deliver to both outlets.
