# 010: Why the VPS is still on cfbcaf5

Goal: PR #112 merged on Dec 7, 2026 05:43 UTC and CI moved branch `deploy` to `3fa7b85`, but the app still shows
version `cfbcaf5` at 06:20 UTC. Find out why autodeploy hasn't switched, and let it switch if nothing should stop it.
#112 also stops the NAS offload/restore loop (009 measured ~115 GB a day each way), so this matters before Saturday.

Never print a key, token or password. Leave the hub and the old pipeline alone.

## Before you start
- If a broadcast is on air or a streambox feed is coming in (Home shows both), stop and write `status: blocked`.

## Steps (read first)
1. `ls -la /opt/urpost-core/autodeploy/` (does `paused` exist? since when?), `systemctl status urpost-autodeploy.timer
   urpost-autodeploy.service --no-pager`, and `journalctl -u urpost-autodeploy --since "2026-12-07 05:30" --no-pager`
   (trim to the lines that say why it didn't deploy: `paused`, `core: …`, `hub: …`, a pull error, a rollback).
2. `git -C /opt/urpost-core/src rev-parse --short origin/deploy` after a fetch, and the image tag compose is running
   (`docker compose -p urpost-core ps --format '{{.Service}} {{.Image}}'`).
3. `df -h /` and `docker system df`. If the journal shows a pull that failed for space, say so and stop there with
   `status: blocked`: freeing space is Stephen's call (list what 008 said could go).

## Step 4 (only if steps 1 to 3 found no blocker that is still true)
4. Run `/opt/urpost-core/bin/autodeploy` once by hand and paste its output. It backs up first and rolls back by itself
   if core isn't healthy. If `paused` exists and was left from the Dec 5 morning (the blackout emergency), do **not**
   remove it yourself: write `status: blocked` and ask Stephen.
5. After it switches: the running image tag, `docker inspect` of mediamtx showing `MTX_READTIMEOUT=30s`, and 15 minutes
   later the `offload.queued` / `offload.restored` audit lines since the switch (the loop should have stopped: no new
   restore of "Walking In The Realities Of The Spirit Part 6" or "God's Wisdom Sets You Apart From The Foolish").

## Result
Write `ops/hermes/done/010-why-deploy-is-stuck.result.md` from the template and push it to branch `hermes/010`.
