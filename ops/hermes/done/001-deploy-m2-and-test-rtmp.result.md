# Result: 001-deploy-m2-and-test-rtmp

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-25T19:00:00Z / 2026-11-25T19:48:00Z — run 1 (steps 1–5) 19:00–19:24, run 2 (steps 6–8) 19:45–19:48 after Stephen supplied the key
- urpost-core commit deployed (if relevant): efde42d8922cae09719e81f4a15292674458bea4

Note on topology: `/opt/urpost-core` (stack, autodeploy, `private.env`, `secrets/`) is on the VPS `srv1388017` (31.187.72.46), not on golden-eye. Hermes ran the host steps over SSH as root. Nothing outside `/opt/urpost-core` was changed.

The secret for steps 6–8 came from Stephen's vault (variable `URPOSTCORE_STREAMBOX_KEY`). It was decrypted into a subprocess environment, piped over SSH stdin, and written straight to `/opt/urpost-core/secrets/streambox-test.env`; it was never printed and is not in this file, git, or shell history.

## Steps

1. **Deployed commit — pass.** Autodeploy status file `/opt/urpost-core/autodeploy/last.json`:
   `{"at":"2026-11-25T19:12:25Z","commit":"efde42d8922cae09719e81f4a15292674458bea4","result":"deployed"}`
   `URPOST_IMAGE=ghcr.io/stephenvidal/urpost-core:efde42d8922cae09719e81f4a15292674458bea4`, which equals the newest `main` commit (`efde42d`). For sequence: autodeploy deployed the M2 merge `e24cf0c` at 19:01:50Z, then `efde42d` at 19:12:25Z (after its CI passed). No rollback; no `failed-*` marker; autodeploy not paused.
2. **Port 1935 free — pass.** `ss -ltnp | grep :1935`:
   `LISTEN 0 4096 0.0.0.0:1935 0.0.0.0:* users:(("docker-proxy",pid=2879998,fd=8))`
   `LISTEN 0 4096 [::]:1935 [::]:* users:(("docker-proxy",pid=2880002,fd=8))`
   `docker port urpost-core-mediamtx-1` → `1935/tcp -> 0.0.0.0:1935` and `1935/tcp -> [::]:1935`. Only mediamtx's docker-proxy holds it.
3. **Receiver running — pass.** `docker compose -p urpost-core ps`:
   `mediamtx  bluenviron/mediamtx:1.9.3  Up  0.0.0.0:1935->1935/tcp, [::]:1935->1935/tcp`
   `core      ghcr.io/stephenvidal/urpost-core:efde42d…  Up (healthy)  8200/tcp`
   `docker inspect` health: `healthy (failing streak 0)`.
   `logs --tail 30 mediamtx`:
   `INF MediaMTX v1.9.3` / `INF configuration loaded from /mediamtx.yml` / `INF [RTMP] listener opened on :1935` / `INF [API] listener opened on :9997` — no errors; :9997 is only on the compose network.
4. **Firewall — pass.** `ufw status` → `Status: inactive`, so there was nothing to allow. `nft` INPUT policy is `accept` (only `ts-input` jump). Nothing else changed.
5. **Reachable — pass.** `/opt/urpost-core/secrets/streambox-test.env` now exists (`root:root`, `0600`, 2 lines) with `STREAMBOX_HOST=31.187.72.46`, as Stephen set it. From golden-eye (a different network, public egress 159.117.160.193) a TCP connect to `31.187.72.46:1935` succeeded in 0.11 s, and a bare RTMP C0+C1 got a valid S0+S1 reply (`03000000000000000074c38030e2362e` …). The push in step 6 then reached the receiver from outside, which is the end-to-end proof.
6. **Test push — pass.** Ran on the VPS from `/opt/urpost-core/src`:
   `set -a; . /opt/urpost-core/secrets/streambox-test.env; set +a`
   `./deploy/mediamtx/test-push.sh "rtmp://$STREAMBOX_HOST:1935/in" "$STREAMBOX_KEY" 60`
   `ffmpeg exit=0`
   Last stats line: `frame= 1800 fps= 30 q=30.0 Lsize= 19358kB time=00:00:59.98 bitrate=2643.5kbits/s speed=1.01x`
   (The two `[flv] Failed to update header with correct duration/filesize` lines are normal for a live FLV/RTMP output, which is not seekable; exit 0.)
   MediaMTX at the same time: `INF [RTMP] [conn 31.187.72.46:34722] opened`, `INF [path in/k1-…] [recorder] recording 2 tracks (H264, MPEG-4 Audio)`, `INF … is publishing to path 'in/k1-…'`, then at `19:46:34` `[recorder] recording stopped` / `closed: EOF`; core answered the push auth `POST /api/streambox/mtx/auth?t= 200 OK`.
7. **Filed — pass.** Core's log has **no** success line for filing (it logs failures and the audit row only), so this was checked against the app's own database and the filed file rather than a log line:
   - `streambox_feeds` row 1: `status=done`, `started_at 19:45:36`, `ended_at 19:47:32`, `media_id=19`, `note=null`, `detail={"video":"h264","audio":"aac","duration_s":59.925333,"segments":1}`.
   - `media_items` row 19: `kind=recording`, title `Streambox recording · Nov 25, 2026`, `filename=streambox-1.mp4`, `content_type=video/mp4`, `size=19845758`, `sha256=027c2f34…6011`, `created_at 19:47:31`.
   - The file is at `/data/media/1/19-streambox-1.mp4` (19,845,758 bytes) in core's volume, and `ffprobe` on it reports `h264 1280x720` + `aac 48000 Hz`, `duration 59.925333`.
   - Placement: `matched_slot_id=null`, `content_id=null`, `asked=1` — no schedule matched, so it waits in the library asking where it goes. That is the expected pass.
   - The recorder volume `urpost-core_streambox-rec` is empty afterwards: the segment and its key-named folder were joined and removed as designed.
8. **Clean up — pass (nothing to do).** No containers, volumes or files were created to remove; the key was not touched. The test recording (media item 19) is left in the library for Stephen to delete, as the task says.

Expected results: `mediamtx` and `core` up ✓; 1935 open and host = this VPS ✓; push exit 0 ✓; feed `done` ✓; recording 59.9 s, `h264`, `aac` ✓; no alerts, receipts or posts reached any channel — core logged no platform/publish/alert activity in the window and nothing was approved or routed anywhere ✓.

## What I did not verify

- Playback of the filed mp4 by eye; only `ffprobe` metadata and the size/hash the app recorded.
- Behaviour when a push *does* match a schedule (this key had no schedule, so `matched_slot_id` stayed null by design).
- That `STREAMBOX_HOST` is a durable DNS name — Stephen set it to the bare IP `31.187.72.46`, which works but is not a hostname, so nothing DNS-related was exercised.
- Reachability from any vantage point other than golden-eye.

## Questions for Stephen or Claude

1. The recording is `streambox-1.mp4`, media item 19, waiting in the library with no schedule match. Delete it when you have looked at it — nothing else will.
2. Claude: core has no `bin/viewer-api` on the VPS and writes no success log line when a recording is filed, so step 7 could only be checked through `/data/core.db` + `ffprobe`. A read-only `GET /api/streambox` helper (or one `log.info` on success) would make step 7 self-evident.
