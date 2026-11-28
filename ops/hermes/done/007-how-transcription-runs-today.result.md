# Result: 007-how-transcription-runs-today

- status: partial (Part B 🟡 — the church PC is online on Tailscale but has no shell access from golden-eye)
- run by: Hermes on golden-eye
- started / finished (UTC): 2026-11-28T20:15:00Z / 2026-11-28T20:35:00Z (16:15–16:35 ET)
- urpost-core commit deployed: c7ad88f7ca288e433c704b1f640e8a12699575e5 (autodeploy 2026-11-28T18:35:31Z), which **includes PR #89** (merge f31ba4a, 2026-11-28T05:47:57Z)

Nothing was changed, restarted or queued except the one optional measurement in step 9, whose three files were deleted (verified: 0 remain).

## The six answers

1. **Which worker ran each try of the 11_21 job, and why each try ended.** Every try of both jobs ran on the **VPS transcripts container** (bundle token *Transcripts*, id 9; job 50 names the container `ffa4978c611d`). Each try ended with a **kernel OOM kill** inside the container's 1600 MiB memory cgroup — six kills in 48 h, three per job — so the process died without a heartbeat and core recorded "The add-on stopped answering".
2. **Was the VPS transcripts add-on OOM-killed, and its memory limit?** **Yes.** Limit `mem_limit: 1600m` = **1,677,721,600 bytes**, swap 3,355,443,200 bytes, `cpu_shares: 128`. The killed python processes were at ~**1.61 GB anon-rss** each time (e.g. `anon-rss:1616376kB`), i.e. exactly at the cap.
3. **Is the church PC add-on running, GPU or CPU, and when did it last take work?** **Unknown on the machine itself** — `rore-pc` (Windows) is online on Tailscale (ping 7 ms, port 22 open) but SSH refuses golden-eye's keys (publickey/password), and there is no RustDesk route. From the app side: its `transcribe` token (*Church PC transcripts (replacement)*, id 5) was **revoked 2026-11-27T17:16Z** and last used **2026-11-01T06:58Z**, so it is **not taking work** and has not since Nov 1. GPU/CPU and sleep settings: unknown.
4. **What the Cloudflare `transcribe` Worker accepts, which model, largest practical input.** Input: `POST /transcribe` (or `/`) with **multipart (`file`/`audio`), JSON `{url}` or `{b64|base64}`, or a raw body**; auth by `Authorization: Bearer` or `x-api-key` (401 without; `AUTH_TOKEN` set). Model: default **`@cf/openai/whisper-large-v3-turbo`** (options `whisper`, `tiny`), with `language`, `task`, `prompt`→`initial_prompt`, `vad=1`→`vad_filter`. Largest practical input: the Worker's own **25 MB** cap (`MAX_MB`; 413 above) is a ceiling it cannot actually reach — Workers **Free CPU is 10 ms per request** and **128 MB per isolate**, and the code copies the body into a JS array. The largest input it is *known* to have handled is **138 KB**. At 25 MB the arithmetic would be ≈**139 min** at 24 kbps Opus, ≈52 min at 64 kbps, ≈26 min at 128 kbps, ≈13 min as 16 kHz WAV, and the free 10,000 neurons/day is ≈**214 audio minutes/day** at turbo — see “The Worker option” below for what is really usable.
5. **How long converting the 11_21 recording to 16 kHz audio took, and the sizes.** On the 1-vCPU VPS, `nice -n 19 ionice -c3`, same disk: **WAV 1:14.90 → 149,743,012 B**; **Opus 24 kbps 1:46.30 → 13,666,044 B**; **FLAC 0:31.78 → 154,677,763 B**. Peak RSS stayed under **83 MB** in all three.
6. **What else would make a 3-hour, 8 GB recording fail today.** The 1600 MiB cgroup has to hold the whisper model (464 MB on disk, ≈250–500 MB resident), the ffmpeg child that extracts audio, the downloaded file and the PCM audio at once — that is what killed the 1 h 18 m file already. Add: only 13 GB free on `/` (an 8 GB download + ~230 MB WAV + 464 MB models leaves little room), 3.9 GB RAM with 567 MB of the 2 GB swap already in use, one shared vCPU (cpu_shares 128, the same core serves the app), a 120 s lease/heartbeat, and `URPOST_WHISPER_MODEL=small` / 1 thread — a 3-hour service at "small" on one thread is many hours of CPU even if memory were fixed.

## Part A — the VPS

**1. What is running.**
- core image `ghcr.io/stephenvidal/urpost-core:c7ad88f…` (Up 2 h, healthy); transcripts image `…:c7ad88f…-transcripts` (Up 2 h).
- transcripts `docker inspect`: `Status=running OOMKilled=false RestartCount=0 StartedAt=2026-11-28T18:35:19Z ExitCode=0`, `Memory=1677721600`, `MemorySwap=3355443200`, `CpuShares=128`, `NanoCpus=0` (these are the *current* container's counters; the killed ones are gone from `docker ps -a`).
- `URPOST_TRANSCRIPTS_REPLICAS`: **not set** → compose default **1**.
- Inside the container: `URPOST_WHISPER_MODEL=small`, `URPOST_WHISPER_THREADS=1`, `URPOST_URL=http://core:8200`.
- `ffmpeg -version` inside: **ffmpeg 7.1.5-0+deb13u1** (so PR #89's extract-first path can run).
- Host: **3,915 MB RAM** (2,559 available), **2,047 MB swap** (567 MB used), `/` **48 G, 35 G used, 13 G free (74%)**, Docker data on the same `/dev/sda1`, **nproc 1**, kernel 6.8.0-147, uptime 42 days, load 0.95.
- `whisper-models` volume: **464 MB**.

**2. Its logs.** `docker compose -p urpost-core logs --since 48h transcripts` → **0 lines**. `docker logs urpost-core-transcripts-1` → **0 lines**. There is nothing to paste: the add-on prints only on heartbeat refusals (`heartbeat for job … refused/failed`), so a healthy or silently-killed container says nothing. That is why Claude could not see any logs.
- Kernel OOM (48 h): **6 kills**, all `python`, in two container cgroups, three each:
  `Nov 28 05:17:15`, `05:21:35`, `05:25:45` (cgroup `docker-952965d0c276…`) and `Nov 28 06:30:16`, `06:34:10`, `06:38:43` (cgroup `docker-ffa4978c611d…`). Each: `Memory cgroup out of memory: Killed process … (python) total-vm:5.2–5.5 GB, anon-rss:1.61 GB`, `constraint=CONSTRAINT_MEMCG`.
- `docker events --since 48h --filter event=die` returned nothing (the events have aged out of the local window), and the killed containers no longer exist, so their json-file logs are gone.

**3. The jobs.**
- **Job 48** (media 32): `failed`, attempts 3/3, `progress 0.0`, `worker NULL` (the column was empty for that job), `lease_owner 9` (*Transcripts* bundle), `error "The add-on stopped answering"`, created 05:15:36Z, `not_before` 05:24:30Z, updated 05:27:32Z. OOM kills at 05:17:15 / 05:21:35 / 05:25:45 = its three tries.
- **Job 50** (media 32): `failed`, attempts 3/3, `progress 0.1`, `worker ffa4978c611d`, `lease_owner 9`, `error "ffa4978c611d stopped answering while it was loading the speech model and reading the audio (no words yet; long recordings take a few minutes here) (no sign of life for 120 seconds). The last of 3 tries."`, created 06:28:43Z, updated 06:40:39Z. OOM kills at 06:30:16 / 06:34:10 / 06:38:43 = its three tries.
- **Job 49** (media 33, `intro.mp4`, 227 MB, 87 s): **succeeded** in 32 s on the VPS (05:21:52→05:22:24) — small files finish comfortably.
- Other transcribe jobs: 1 (m6, ok, 2 tries), 2 (m10, ok, 2), 5 (m6, failed, 409 on the media URL), 21 (m5, ok), 24 (m8, ok, 2, one 502 heartbeat), 30 (m12, failed, `open() got an unexpected keyword argument 'metadata_errors'`), 31 (m12, failed, "add-on stopped answering"), 40/41/43/45 (m17/m5/m4/m4, failed, same `metadata_errors` bug), 46 (m4, ok), 47 (m29, ok, 32 s), 48 and 50 as above.
- Tokens that take `transcribe`: *Transcripts* (id 9, bundle `transcripts`, last used 2026-11-28T20:16Z, not revoked); *Transcripts* id 8 (revoked 2026-10-24); *Transcripts* id 1 (revoked 2026-10-19); *Church PC transcripts* id 2 (revoked, last used 2026-10-21); *Church PC transcripts (replacement)* id 5 (last used **2026-11-01T06:58Z**, **revoked 2026-11-27T17:16Z**). So every try of the 11_21 job was the VPS bundle; the church PC key has not been used since Nov 1.

**4. The recordings.**
- **32 — 11_21_2026_Saturday_Service.mp4**: 2,749,058,560 B, **4679.45 s (77 m 59 s)**; h264 **1920×1080, 60 fps, 4,496,988 bps**; aac **stereo, 48 kHz, 157,374 bps**; mp4 (`mov,mp4,…`), **moov before mdat**; not offloaded.
- **46 — Saturday Service · Nov 28**: 3,160,000,536 B, 2760.06 s (46 m 00 s); h264 1920×1080 60 fps 8,988,448 bps; aac stereo 48 kHz 157,328 bps; mp4, moov first; not offloaded.
- **37 — 11_24_2026_Bible_Study.mp4**: 897,084,416 B, 4647.85 s (77 m 28 s); h264 1920×1080 60 fps 1,340,967 bps; aac stereo 48 kHz 157,375 bps; mp4, moov first; not offloaded.
- **33 — intro.mp4**: 227,078,360 B, 87.0 s; h264 1920×1080 30 fps 20,422,739 bps; aac stereo 48 kHz 317,312 bps; mp4, moov first; not offloaded.

**5. The path to the add-on.**
- Included add-on: **`http://core:8200`** on the compose network (its `URPOST_URL`), no tunnel involved.
- Remote add-on: **`https://urpost-core.nsystems.live`** → Cloudflare edge/tunnel → Caddy `front` on `127.0.0.1:8291` → `core:8200`.
- Limits on that path: Cloudflare's **request body limit is 100 MB on Free and Pro** (200 MB Business, up to 5 GB Enterprise) — [Workers limits, request and response limits, fetched 2026-11-28](https://developers.cloudflare.com/workers/platform/limits/); responses are not size-limited by Cloudflare. Caddy as deployed (`deploy/front/Caddyfile`) sets **no read/write timeouts**; only `lb_try_duration 60s` with `lb_try_interval 500ms` for GET/HEAD retries and `flush_interval -1` for streaming; writes are never retried. The tunnel adds no body limit of its own, but Cloudflare's 524 origin-timeout behaviour still applies; I did not confirm its current number from docs (the support page returned no text).

## Part B — the church PC (🟡 not reachable)

- Tailscale: `rore-pc` (Windows) **online**, `100.92.209.9`, direct 100.79.22.79:1222, tx 11.5 MB/rx 5.1 MB; `rore-pc-wsl` also online (100.87.72.93) with port 22 closed.
- `ping 100.92.209.9` → 2/2, **7.2 ms**; **port 22 open**; SSH as `stephen`, `vidal`, `msn0624c` → `Permission denied (publickey,password,keyboard-interactive)`, `administrator` → connection reset. No key in `~/.ssh/config`/`known_hosts`, no RustDesk shell route.
- Therefore: compose state, image tag (cuda/cpu), `gpus: all`, `nvidia-smi`, `ctranslate2.get_cuda_device_count()`, `URPOST_WHISPER_MODEL`/`THREADS`, `URPOST_URL`, key-file existence, host RAM/disk and power plan are **unknown**.
- What the app shows: its transcribe token was revoked on 2026-11-27 and last used 2026-11-01, so it is not leasing jobs.

## Part C — the Cloudflare `transcribe` Worker

**Source.** Two deployments, both 2026-11-14 (04:44:20Z and 04:44:36Z), source `wrangler`; the deployed script is 8,027 bytes. Request handler in outline (no secret appears):

```js
const MODELS = {
  turbo:   { id: "@cf/openai/whisper-large-v3-turbo", neuronsPerMinute: 46.63 },
  whisper: { id: "@cf/openai/whisper",                neuronsPerMinute: 41.14 },
  tiny:    { id: "@cf/openai/whisper-tiny-en",        neuronsPerMinute: 20 }
};
// OPTIONS -> CORS; GET /health -> models + auth + max_mb + free allowance
// POST / or /transcribe:
//   authorised(req, env) -> bearer or x-api-key, constant-time compare, 401 without
//   readAudio: multipart file|audio | JSON {url} | JSON {b64|base64} | raw body; > MAX_MB -> 413
//   input: language, task, prompt->initial_prompt, vad=1->vad_filter
//   env.AI.run(model.id, { ...input, audio: Array.from(bytes) })  // base64 fallback on type errors
//   output: { text, word_count, language, model, filename, bytes, duration_seconds,
//             neurons_estimated, elapsed_ms, segments }, or format=text|vtt|srt
```
The only `env.AI` call is that one `run`; there is no R2, KV, D1 or `fetch` to another service. **Nothing was deployed, edited, re-bound or called with church audio.**

**Input / output.** As above: multipart, JSON `url` or `b64`, or raw bytes; default model `@cf/openai/whisper-large-v3-turbo`; JSON or `text`/`vtt`/`srt`; writes nothing anywhere (no bucket).

**Bindings and settings.** `AI` (Workers AI), plain `ALLOW_ORIGINS=*`, plain `MAX_MB=25`, secret `AUTH_TOKEN` (**set**); compatibility date 2026-11-01, no flags; **workers.dev disabled**; custom domain **`transcribe.nsystems.live`** (zone nsystems.live, production), no `workers/routes` entry on the three zones. Observability on with invocation logs persisted.

**Who calls it today.** Last 7 days from Workers analytics: **80 invocations, 0 errors**, durations in the 0.1–1 ms range (health checks), with one burst of 14 requests at 2026-11-28T05:17:48Z. Workers AI for the same window: **4 calls of whisper-large-v3-turbo on 2026-11-23 between 15:18 and 15:27Z, 5.0 neurons total**, largest input **138,471 bytes**, 2.0 s and 0.5 s inference. No n8n on golden-eye and the only local mention of the hostname is `OPEN-ITEMS.md`; the caller identity is not in the analytics — **unknown**.

**Limits that apply.**
- Request body: **100 MB** on Free/Pro (200 MB Business, up to 5 GB Enterprise) — Workers limits page, fetched 2026-11-28.
- Workers AI ASR rate limit: **720 requests/minute** — [Workers AI limits](https://developers.cloudflare.com/workers-ai/platform/limits/), page last updated **Sep 17, 2026**.
- Free allocation: **10,000 neurons/day**, $0.011 per 1,000 beyond — [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), fetched 2026-11-28.
- The Worker's own **25 MB** cap (`MAX_MB`), and `/health` reports ≈**214 audio minutes/day** at turbo. The Whisper model page states no explicit audio-size limit, so the effective ceiling is the 25 MB cap.
- **CPU: 10 ms per HTTP request on Workers Free; 5 min maximum (30 s default) on Workers Paid** — same limits page, fetched 2026-11-28. Wall time waiting on `env.AI` does not count as CPU; building the request array does.
- Memory: **128 MB per isolate** — same page, fetched 2026-11-28.
- Observed: the largest input it has taken is **138,471 bytes** (the four Nov 23 calls); nothing near the 25 MB cap appears in the seven days of analytics.

**The Worker option for a 2–4 hour, 3–10 GB recording.** This is the part the task exists for, so, plainly:

- **What it is today:** an authenticated bridge from any HTTP caller to Workers AI Whisper. No storage, no chunking, no queue, no R2 pull — the caller has to push the bytes (or give it a public URL).
- **Three ceilings, in the order they bite:** CPU **10 ms/request on Workers Free** (Paid: 30 s default, 5 min max); memory **128 MB/isolate**; the Worker's own **25 MB** cap.
- **Why 25 MB is not reachable as written:** `Array.from(bytes)` turns N bytes into an N-element JS array (~8 B/element) before the call, so 10 MB costs ~80 MB on top of the buffer and 25 MB goes past 128 MB by itself; the `btoa` fallback then needs a 4/3 N character string (~2.7 B each). On Free, that array building alone is far over 10 ms of CPU.
- **Minutes that fit:** at 24 kbps Opus, 1 MB ≈ 5.5 min, 10 MB ≈ 55 min, 25 MB ≈ 139 min. A 3-hour service is ≈32.4 MB and a 4-hour ≈43.2 MB, so both must be **chunked** — practically into 2–3 pieces of ≤10 MB (≈55 min each) unless the code stops copying through `Array.from` and the plan is upgraded.
- **Neurons:** 46.63 per audio minute → 3 h ≈ **8,393** (84 % of the daily 10,000), 4 h ≈ **11,191** (over the free tier; ≈ $0.012 on Workers Paid). Chunking does not change the total.
- **What using it would take:** convert to 24 kbps Opus on the VPS (1:46 for 78 min, step 9), split at silence, POST each chunk with `model=turbo&language=en&vad=1`, offset the returned segment times, stitch. The Worker needs one small change (base64 path first for big bodies) and Workers Paid for the 30 s CPU.

## Part D — the measured conversion (step 9, quiet confirmed first)

Core `healthcheck quiet --minutes 180` exited 0; the hub's calendar had nothing scheduled/starting in the next 3 hours (`now 2026-11-28T20:22:12Z`, 0 near items). Recording read read-only from the volume; work in `/var/tmp/t007`, same filesystem as `/`.

| Output | Wall time | Peak RSS | Size |
|---|---|---|---|
| `-c:a pcm_s16le` (16 kHz mono WAV) | **1:14.90** | 75,280 kB | **149,743,012 B** |
| `-c:a libopus -b:a 24k` (OGG) | **1:46.30** | 75,920 kB | **13,666,044 B** |
| `-c:a flac` (FLAC) | **0:31.78** | 82,704 kB | **154,677,763 B** |

- User/system CPU: WAV 6.77 s / 34.20 s (the first pass paid the cold read of 2.75 GB from disk), Opus 71.75 s / 10.18 s (Opus encoding is the cost), FLAC 9.16 s / 11.52 s.
- All three exited 0; files deleted, **0 remain** (`cleanup: 0 files remain`, 20:25:56Z).
- Reading: decoding this 1080p60 file is not the bottleneck (≈40–70× realtime); 24 kbps Opus costs ~2× the wall time of WAV and gives 11× compression (13.7 MB vs 149.7 MB), which is the interesting trade for chunking or for the 25 MB Worker cap.

## What I did not verify

- The church PC: everything in Part B beyond "online on Tailscale, no shell access".
- The identity of the Worker's callers (analytics has no caller dimension).
- The Worker's real input ceiling: I reasoned from the code, the 10 ms CPU limit and the 128 MB isolate limit; I did not upload synthetic audio to find the exact breaking size (138 KB is the largest proven).
- The current Cloudflare 524 timeout value (docs page returned no text).
- Whether the `metadata_errors` failures on jobs 30/40/41/43/45 are the same cause as the OOMs — they are a different (fixed) add-on bug, listed for completeness.

## Questions for Stephen or Claude

1. Claude: the OOM evidence is unambiguous — every try died at the 1600 MiB cgroup while the model, the ffmpeg child and the download shared it. Raising `mem_limit` (host has 3.9 GB, though core and the hub live there too), using a smaller model, or doing the extraction in core and feeding the add-on small chunks are the levers the numbers support.
2. Claude/Stephen: I can find the Worker's real ceiling with a synthetic tone (1, 5 and 10 MB, no church audio) if that number decides the approach — it costs a few neurons and no code change.
3. Stephen: if you want Part B measured properly, the church PC needs an SSH key from golden-eye (or a RustDesk session); its transcribe token is currently revoked, so it cannot take work even if the machine is healthy.
