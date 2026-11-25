# 001: Deploy M2 (streambox) and test the RTMP receiver

Goal: urpost-core with the streambox receiver (MediaMTX) is running on golden-eye, TCP 1935 is reachable from the internet, and a 60-second test push from `deploy/mediamtx/test-push.sh` is recorded and filed in the library. Nothing here goes to any platform.

## Before you start
- M2 (PR #47) is merged, so `deploy/mediamtx/mediamtx.yml` must exist in your checkout of `main`. If not, result `blocked`.
- Autodeploy for core (`/opt/urpost-core`, timer every 10 min) deploys what CI builds from `main`. You do not build anything on the VPS (1 vCPU). If `/opt/urpost-core/autodeploy/paused` exists, report that and stop.
- Stephen supplies two things on golden-eye, outside git. Read them, never print them. File: `/opt/urpost-core/secrets/streambox-test.env` (root, 0600) with two lines:
  - `STREAMBOX_HOST=<DNS name that points straight at this VPS, not a Cloudflare-proxied or tunnel name>`
  - `STREAMBOX_KEY=<a stream key made in the app: Settings > Streambox > Make a new key>`
  The key can only be made once M2 is deployed, so do steps 1 to 5 first and report `partial`; Stephen adds the file afterwards and the task is run again from step 6.

## Steps
1. **Deployed commit.** Wait for autodeploy (or read its status file) until the running core image tag equals the newest `main` commit. Record the tag. If it rolled back or is unhealthy, result `failed` with `docker compose -p urpost-core ps` and the last 40 log lines of `core`.
2. **Port 1935 free.** Run `ss -ltnp | grep ':1935'`. If anything other than mediamtx's docker-proxy holds it, do not stop it: result `blocked`, name the process.
3. **Receiver running.** `docker compose -p urpost-core ps` shows `mediamtx` up and `core` healthy. Record both. `docker compose -p urpost-core logs --tail 30 mediamtx` shows it listening on RTMP :1935 with no errors.
4. **Firewall.** If `ufw` is active and 1935/tcp is not allowed: `ufw allow 1935/tcp comment 'urpost streambox rtmp'`. Change nothing else. If another firewall is in use (a cloud panel), say so and `blocked` with what Stephen must open.
5. **Reachable.** If `STREAMBOX_HOST` is known, `getent hosts "$STREAMBOX_HOST"` must be this VPS's public IP (31.187.72.46), not a Cloudflare address. If you can, check the port answers from outside the VPS; otherwise say it was tested only from the VPS itself.
6. **Test push.** `set -a; . /opt/urpost-core/secrets/streambox-test.env; set +a`, then from the checkout run `deploy/mediamtx/test-push.sh "rtmp://$STREAMBOX_HOST:1935/in" "$STREAMBOX_KEY" 60` (needs `ffmpeg`; if it is not on the host, run the script inside a throwaway ffmpeg container on the host network, or report `blocked`). Do not echo the key. Record the ffmpeg exit code and its last stats line.
7. **Filed.** About a minute after the push ends, check core's log for the recording being filed (`streambox` lines). If a read-only helper for core exists (`/opt/urpost-core/bin/viewer-api GET /api/streambox`), use it and record the feed's status and `duration_s` (about 60); otherwise use the log and say so. Check the library has a new `recording`. A feed that matches no schedule and waits in the library asking where it goes is expected: that is a pass.
8. **Clean up.** Nothing to remove. Leave the test recording in the library (Stephen deletes it). Do not touch the key.

## Expected results
- `mediamtx` and `core` up; 1935 open; host resolves to the VPS.
- Push exits 0; feed `done`; recording about 60 s, `video: h264`, `audio: aac`.
- No alerts, receipts or posts reached any channel.

## Results section
Write it to `ops/hermes/done/001-deploy-m2-and-test-rtmp.result.md` using `ops/hermes/TEMPLATE.result.md`.
