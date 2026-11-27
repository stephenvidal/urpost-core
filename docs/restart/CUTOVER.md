# Cutover runbook: first real church service from core

Only one system may go live on a channel. This is the order that keeps it so. Nothing here is done until Stephen says go.

## Before the week (Settings › Ready for a real service?)
Every row on that page should read Ready: https address, secure cookies, YouTube and Facebook logins checked, an alert outlet (Telegram or email), the outside check key (and its Cloudflare Worker running), a backup under two days old, and the next live service's pre-flight passed.

## Before the service
1. Use a recording that is H.264 video with AAC audio. Scheduling warns and pre-flight fails if not.
2. Connect the church channels in core (Channels), and run "Check login" on each.
3. Schedule the service Public, on the church channels. Pre-flight runs the day before, an hour before and 15 minutes before. All must pass; "Run checks now" repeats them.
4. Pause the other systems for that service: in urpost-hub, the slot for it; on the old pipeline, its publisher cron.
5. Hold core deploys over the service: `touch /opt/urpost-core/autodeploy/paused` (it also won't deploy within 120 minutes of a broadcast on its own).
6. Open Services › Live room on the phone you will watch with. Keep Plan B open in another tab.

## During
Watch the control room. A destination that drops reconnects by itself. Use Stop or Rejoin on one destination if it misbehaves; End early ends everything. If urPost can't go live before it starts, use Plan B and tap "Sent by hand" once it is up.

## After
- Check the receipt: both destinations `ended`, 0 drops, 0 s off air, events closed.
- If clean, then (and only then) retire urpost-hub and the old pipeline: stop their schedules, keep their data read-only for 30 days, and keep the `viewer-api` access until the hub is removed.
- If not clean, go back to urpost-hub for the next service. Nothing in core deletes the hub's data.

## Rollback
Re-enable the hub's slot and the old publisher cron, and disconnect or pause the church channels in core so it can't also go live.

## Backups and restore
Settings › Backups turns on an encrypted copy of each nightly backup in your R2 bucket (the login is the one saved in Streambox). The recovery key is shown once; keep it in a password manager. "Test a restore" downloads the newest copy, decrypts it and opens it like a restore. To restore on a new machine: download `backups/core-<day>.zip.enc` from the bucket, then `python -m urpostcore.offsite restore <file.enc> <recovery key> <empty data dir>`.
