# Result: 001-deploy-m2-and-test-rtmp

- status: partial
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-25T19:00:00Z / 2026-11-25T19:24:00Z
- urpost-core commit deployed (if relevant): efde42d8922cae09719e81f4a15292674458bea4

Note on topology: `/opt/urpost-core` (stack, autodeploy, `private.env`) is on the VPS `srv1388017` (31.187.72.46), not on golden-eye. Hermes ran the host steps over SSH as root. Nothing outside `/opt/urpost-core` was changed.

## Steps

1. **Deployed commit — pass.** Autodeploy status file `/opt/urpost-core/autodeploy/last.json`:
   `{"at":"2026-11-25T19:12:25Z","commit":"efde42d8922cae09719e81f4a15292674458bea4","result":"deployed"}`
   `URPOST_IMAGE=ghcr.io/stephenvidal/urpost-core:efde42d8922cae09719e81f4a15292674458bea4`, which equals the newest `main` commit (`efde42d`). For sequence: autodeploy deployed the M2 merge `e24cf0c` at 19:01:50Z, then `efde42d` at 19:12:25Z (after its CI passed). No rollback; no `failed-*` marker; autodeploy not paused.
2. **Port 1935 free — pass.** `ss -ltnp | grep :1935`:
   `LISTEN 0 4096 0.0.0.0:1935 0.0.0.0:* users:(("docker-proxy",pid=2879998,fd=8))`
   `LISTEN 0 4096 [::]:1935 [::]:* users:(("docker-proxy",pid=2880002,fd=8))`
   `docker port urpost-core-mediamtx-1` → `1935/tcp -> 0.0.0.0:1935` and `1935/tcp -> [::]:1935`. Only mediamtx's docker-proxy holds it.
3. **Receiver running — pass.** `docker compose -p urpost-core ps`:
   `mediamtx  bluenviron/mediamtx:1.9.3  Up 13 minutes  0.0.0.0:1935->1935/tcp, [::]:1935->1935/tcp`
   `core      ghcr.io/stephenvidal/urpost-core:efde42d…  Up (healthy)  8200/tcp`
   `docker inspect` health: `healthy (failing streak 0)`.
   `logs --tail 30 mediamtx`:
   `INF MediaMTX v1.9.3` / `INF configuration loaded from /mediamtx.yml` / `INF [RTMP] listener opened on :1935` / `INF [API] listener opened on :9997` — no errors; :9997 is only on the compose network.
4. **Firewall — pass.** `ufw status` → `Status: inactive`, so there was nothing to allow. `nft` INPUT policy is `accept` (only `ts-input` jump). Nothing else changed.
5. **Reachable — partly verified.** `STREAMBOX_HOST` is not set yet: `/opt/urpost-core/secrets/streambox-test.env` does not exist, so the DNS name could not be resolved or compared with 31.187.72.46, and step 6 cannot run. The port itself is open from the internet: from golden-eye (a different network, public egress 159.117.160.193) a TCP connect to `31.187.72.46:1935` succeeded in 0.11 s, and sending a bare RTMP C0+C1 got a valid S0+S1 reply from mediamtx (`03000000000000000074c38030e2362e` …). So 1935 reaches the receiver from outside the VPS; only host-name → VPS is outstanding.
6. **Test push — skipped.** Needs `STREAMBOX_KEY` from `/opt/urpost-core/secrets/streambox-test.env`, which Stephen has not written yet. `ffmpeg 6.1.1` *is* on the VPS, so the push can run on the host once the file exists.
7. **Filed — skipped.** Nothing was pushed, so there is no feed to check. Note for the rerun: `/opt/urpost-core/bin/viewer-api` does **not** exist (bin contains only `autodeploy`), so this step has to read core's logs unless that helper is shipped.
8. **Clean up — skipped.** Nothing was created; the key was not touched.

No alerts, receipts or posts went anywhere; no church channel and no personal channel was contacted (nothing was pushed at all).

## What I did not verify

- The 60-second test push, its ffmpeg exit code and last stats line.
- Feed status `done`, recording duration ~60 s, codecs `h264` / `aac`, and the new `recording` in the library.
- That a feed matching no schedule waits in the library asking where it goes (no feed exists).
- `STREAMBOX_HOST` resolution and that it is a direct (non-Cloudflare) name.
- Reachability from a network other than golden-eye; the test above is one external vantage point only.

## Questions for Stephen or Claude

1. Stephen: M2 is live, so the key can be made now — Settings > Streambox > Make a new key, then write `/opt/urpost-core/secrets/streambox-test.env` (root, 0600) with `STREAMBOX_HOST=<a DNS name whose A record points straight at 31.187.72.46 — no Cloudflare proxy or tunnel name>` and `STREAMBOX_KEY=<the key>`. Tell me when it is there and I will run steps 6–8.
2. Claude: `bin/viewer-api` for core does not exist on the VPS. Should step 7 rely on core's `streambox` log lines, or is a read-only helper expected to be deployed?
