# Result: 009-why-the-streambox-feed-broke

- status: done
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-12-07T05:53:00Z / 2026-12-07T06:05:00Z
- urpost-core commit deployed (if relevant): cfbcaf536ac0125afa1822926c541c74acd03155 (#111, 2026-12-05T17:19:26Z). `main` is 3fa7b85 (#112, the PR that added this task) and is **not deployed** — CI has no green run for it yet.

Nothing was restarted, changed or deleted. No stream key is printed: paths are shown as `in/k2-…`.

## Steps

### 1. MediaMTX log for the two Saturdays — pass

Coverage: the container logs span **2026-11-25 19:01:34Z → 2026-12-05 17:43:36Z** (json-file, 10 MB × 3), so both windows are fully present.

**Dec 5, 15:40–17:30Z** — 45 `is publishing to path` lines, 47 `opened`, 47 closes.

| closes | reason |
|---|---|
| **34** | `unexpected EOF` |
| 5 | `received type 1 chunk without previous chunk` |
| 2 | `received type 2 chunk without previous chunk` |
| 1 | `received type 3 chunk without previous chunk` |
| 2 | `extended chunk stream IDs are not supported (yet)` |
| 2 | `authentication failed: … dial tcp 172.20.0.6:8200: connect: connection refused` |
| 1 | `EOF` |

**Nov 28, 16:05–17:10Z** — 28 `is publishing to path`, 28 closes: **21 `unexpected EOF`**, 3 `type 2 chunk…`, 2 `type 3 chunk…`, 1 `extended chunk stream IDs…`, 1 `EOF`.

No `read timeout`, no `i/o timeout`, no `connection reset by peer`, and no `terminated` in either window. The only auth failures are the two at **17:19:14 and 17:19:18 on Dec 5**, exactly while the deploy was recreating core (`connect: connection refused`); the push was publishing again at 17:19:21.

Three breaks, trimmed (paths masked):

```
16:22:40 INF [RTMP] [conn 159.117.183.179:16913] opened
16:22:41 INF [path in/k2-…] [recorder] recording 2 tracks (H264, MPEG-4 Audio)
16:22:41 INF [RTMP] [conn 159.117.183.179:16913] is publishing to path 'in/k2-…', 2 tracks
16:23:59 INF [path in/k2-…] [recorder] recording stopped
16:23:59 INF [RTMP] [conn 159.117.183.179:16913] closed: received type 2 chunk without previous chunk
16:23:59 INF [RTMP] [conn 159.117.183.179:15781] opened
16:23:59 INF [path in/k2-…] [recorder] recording 2 tracks (H264, MPEG-4 Audio)

15:55:42 INF [RTMP] [conn 159.117.183.179:16705] opened
15:55:42 INF [path in/k2-…] [recorder] recording stopped
15:55:42 INF [RTMP] [conn 159.117.183.179:16051] closed: unexpected EOF
15:55:43 INF [RTMP] [conn 159.117.183.179:16705] is publishing to path 'in/k2-…'

17:19:11 INF [RTMP] [conn 159.117.183.179:16659] closed: unexpected EOF
17:19:14 INF [RTMP] [conn 159.117.183.179:15789] closed: authentication failed: … connection refused
17:19:16 INF [RTMP] [conn 159.117.183.179:15795] opened
17:19:18 INF [RTMP] [conn 159.117.183.179:15795] closed: authentication failed
17:19:21 INF [RTMP] [conn 159.117.183.179:15503] is publishing to path 'in/k2-…'
```

**Timing.** The box reconnects fast: median gap close→publish **0.56 s**, and **42 of 44 gaps under 1 s** on Dec 5 (one 9.8 s hole at 17:19:11, the deploy; one 19.4-minute hole 15:57:01→16:16:26 between feed 7 and feed 8); median **0.97 s**, max 1.04 s, on Nov 28. Session lengths are spread out — median **79.6 s**, p75 119.6 s, max 657 s on Dec 5 (Nov 28: median 78.7 s). Inside feed 8's span (16:16:30–17:27:37) the log has **41 sessions totalling 3,904 s**, against a 4,267 s span.

**This matters for the 13-second cuts:** the log does **not** show 13 s of connection loss per break — it shows ~0.6 s. MediaMTX's read timeout was at its default 10 s in this build and it never fired, so every break was the *peer* ending the connection before MediaMTX's own timer could. The ~13 s per cut in the app copy is therefore content the box did not resend after reconnecting (its output buffer) or a tail lost by the recorder/joiner — the log alone cannot separate those two.

### 2. What the VPS was doing — pass

- **Kernel log** (132 lines in the window): no OOM kills, no link up/down, no TCP/conntrack drops. The only entries are veth renames at 16:58 and 17:19 (container recreations from the deploy).
- **sar exists** (10-minute samples, 1 vCPU): idle falls from ~68 % (15:50) to **9 %** (17:00–17:10), with **%iowait 14 % → 26 % → 30 %** from 16:50 on. Memory is never under pressure: 24–31 % used, ~2.5 GB available, no OOM.
- **eth0 throughput**: during the push, rx is **1,022–1,120 kB/s (8.2–9.0 Mbps)** at 16:30–16:40 — that is the 9.2 Mbps stream. From 16:50 the box's traffic shares the box with the NAS loop: 16:50 tx 6,291 kB/s, 17:00 rx 6,005 kB/s, 17:10 rx 4,401 / tx 5,165 kB/s (i.e. 35–50 Mbps of offload/restore traffic).
- **core logs**: the container was **recreated at 17:19:10Z** by the deploy, so the 15:40–17:19 portion is gone; docker logs begin at 17:19:18. What survives from 17:19–17:40 shows the MediaMTX auth calls returning 200 and the offload/restore job traffic (`PUT /api/addon/jobs/63/restore?offset=…`).

### 3. The church's address — pass

- The box pushes from **159.117.183.179** (only address in both logs) → rDNS `179.159-117-183-net.sccoast.net`, **AS21565 Horry Telephone Cooperative**, Conway, South Carolina, US.
- The VPS is **Hostinger (AS47583), Manchester, England**.
- `mtr -rwc 100 159.117.183.179` today (2026-12-07 05:55Z): **0 % loss** to the last responding hop, **108 ms average** (Manchester → Cogent → NYC 74 ms → DCA 78 ms → Charlotte 90 ms → Horry 108 ms). One intermediate, 165.166.24.22, reports 65 % loss, but the hop after it is clean at 0 % — that is ICMP de-prioritisation, not path loss.
- `ip -s link` eth0: **0 errors, 0 dropped, 0 carrier** on 581 GB rx / 367 GB tx since boot.

So the path is clean *today*; nothing in it explains an abrupt drop. This is a snapshot, not the Dec 5 path.

### 4. The NAS loop — pass (read only; no broadcast on air, no feed open)

Jobs from `jobs` (payload `size`, statuses 263 `succeeded` / 10 `failed` overall):

| day | offload | bytes | restore | bytes |
|---|---|---|---|---|
| Dec 5 | 27 | 36,345,102,609 | 23 | 31,947,522,168 |
| Dec 6 | **80** | **114,762,159,560** | **80** | **112,499,243,440** |
| Dec 7 (to 05:53Z) | 18 | 25,199,183,968 | 19 | 28,359,184,504 |

The loop has **not stopped** — the fix (#112) is not deployed. The last `offload.queued` for "Walking In The Realities Of The Spirit Part 6" is **2026-12-07T05:39:25Z**, then `offload.done` at 05:44:40 (897,084,416 B) and `offload.restored` at 05:50:27; the same title also cycled at 05:09 → 05:31 → 05:33. That one 897 MB file moves back and forth every ~11 minutes.

### 5. MediaMTX's settings now — pass

- Image **`bluenviron/mediamtx:1.9.3`**, created 2026-11-25T19:01:27Z, started 19:01:33Z — **not recreated since** (up 11 days).
- **`MTX_READTIMEOUT` is not set** on the container, so MediaMTX is using its **default 10 s**. The deployed compose (`cfbcaf5`) has no `MTX_READTIMEOUT` at all; the `30s` line exists only on `main` (#112), waiting for a deploy.
- Recording config from the repo: `recordFormat: mpegts`, `recordSegmentDuration: 24h`, `recordDeleteAfter: 0s`.

## What I did not verify

- **Why the box drops its buffer** (the ~13 s per cut). The log proves the connection comes back in ~0.6 s and that MediaMTX never timed out; it cannot show what the box held back. Confirming it needs either the box's encoder log or byte-level timing on the app's joined file.
- **Whether the Dec 5 path was clean.** `mtr`/`ping` are from today; there is no stored path history (no smokeping/mtr data) for Dec 5. sar keeps network throughput, not loss.
- **The church's uplink capacity.** No access to that router; the only figure is the stream's own 9.2 Mbps.
- **The pre-17:19 core logs** for Dec 5 (container recreated by the deploy).
- **What the `type N chunk without previous chunk` errors are** — protocol desync after abrupt termination, or a quirk of the box's encoder. They are 8 of 47 closes, always at a break, never mid-session with a clean close.

## Questions for Stephen or Claude

1. The `MTX_READTIMEOUT: 30s` in #112 **would not have changed any of these breaks**: MediaMTX never timed out; the box always closed first. It is still a reasonable safety margin, but it is not the fix for the cuts.
2. The VPS was running the NAS loop hard during the same window (up to 48 Mbps of restore/offload traffic on a 1-vCPU box, %iowait 30 %). It is a plausible trigger for ACK delay → the box's send buffer stalls → its own reconnect — but breaks also happened at 15:44–15:55, before the loop ramped. Stopping the loop (#112) is worth doing before blaming the church's uplink.
3. MediaMTX's `MTX_AUTHHTTPADDRESS` token renders **empty** in the container (`…auth?t=`) yet its auth calls return 200. Worth checking that the token is actually validated rather than accepted because the key is wrong-but-empty.

Breaks were closed by: the box
