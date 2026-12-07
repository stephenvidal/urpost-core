# Result: 014-staging-sunday-path

- status: blocked
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-12-07T20:18:00Z / 2026-12-07T20:30:00Z (15:18–15:30 America/New_York)
- urpost-core commit on staging: **1e240a4eb3db007765002659d32baf84de0b4ece** (`environment: staging`), which contains this task's file (`5dfacd3`, #115).

## Checklist

```
- [ ] Intro and closing encoded ahead of time (1)                         — 🟡 not run
- [ ] Pre-flight passed with intro/closing lines (3)                      — 🟡 not run
- [ ] Aired intro → service → closing, receipt lists the running order (4) — 🟡 not run
- [ ] Joins clean in the replay (5)                                       — 🟡 not run
- [ ] Blackout pieces ready before the start (6)                          — 🟡 not run
- [ ] Black and card shown and silent at the right times (8)              — 🟡 not run
- [ ] Restart mid-service resumed at the clock, one interruption on the receipt (9-10) — 🟡 not run
- [ ] Live chat and Facebook comment read, prayer marked (11)             — 🟡 not run
- [ ] Replies sent and visible (12)                                       — 🟡 not run
- [ ] Plan B kit, sent by hand once, nothing went live (14)               — 🟡 not run
- [ ] Nothing touched production or a church channel                      — 🟢 true: nothing was changed at all
```

## Why it is blocked: three of the four "Before you start" items are missing

1. **No admin account for Hermes, and no password file.** `/opt/urpost-core-staging/secrets/hermes-014.env` does not exist (there is no `secrets` directory in `/opt/urpost-core-staging` at all). Staging's `users` table holds exactly one account — `vidalstephen@gmail.com` (id 1, role `owner`, the one created for you earlier today) — and `invites` is empty. The task expects Stephen to have created an admin for Hermes with `STAGING_ADMIN_PASSWORD` in that file.
2. **Staging's library is empty.** `media_items` = 0 and `content_items` = 0: there is no 4–6 minute recording with speech, no 1280×720 JPEG for the intro, and no 10-second H.264/AAC clip for the closing. The task says Stephen uploads the recording he is happy to put on his personal channel (Unlisted), or 5 minutes of a public-domain recording.
3. **Live comments have not been turned on** (or, at least, nothing in `server_state` — only `alerts_cursor` and `r2_usage:1` — records it). It cannot be inspected further without signing in as an admin, which is item 1.

What *is* ready:

- Staging runs the task's commit or later (`1e240a4`, health `{"ok":true,…,"environment":"staging"}`), production was quiet for 3 hours when checked (`healthcheck quiet --minutes 180` exit 0, 2026-12-07T20:19Z).
- Channels are the allowed ones: **Stephen Vidal YT** (`UCAjP3V9fUdBX4jOqH1RjmAQ`, youtube, connected) and the test Page channel `RORE FB (test)` (`1298460660023821`, external name **"RORE Test"**, connected). For the record: this is the *test* page, not the church page `RORE FB` (`107082624261803`), and no `RORE YT` or `RORE IG` exists in staging.

## What I did not verify

- Nothing about the Sunday path itself: no service was created, scheduled or aired; no settings were changed.
- Whether the copied YouTube login carries the scopes for live chat reading and comment replies (`youtube.force-ssl`), and whether the copied Facebook page token can reply to comments (`pages_manage_engagement`). Those only show up in steps 11–12.
- Whether the "RORE Test" page token still has permission to post (production last checked it 2026-12-07 20:17Z: healthy).

## Questions for Stephen or Claude

1. Do you want me to perform the missing setup myself and then run 014? That means: create a Hermes admin account through the app's own invite flow and write its password to `/opt/urpost-core-staging/secrets/hermes-014.env` (root 0600), generate the media (a 5-minute H.264/AAC recording with speech, a 1280×720 JPEG, a 10-second clip) and turn on live comments — then run A–E, which is roughly two hours and four short broadcasts to **Stephen Vidal YT (Unlisted)** and the **RORE Test** Page.
2. If you would rather do the setup yourself, the three items above are all that is missing; say the word when they exist (or tell me the admin password path) and I will run the rest.
3. Nothing here touched production, the church channels, or staging's data beyond reading it.
