# 007: How transcription runs today (VPS add-on, church PC add-on, Cloudflare `transcribe` Worker)

Goal: give Claude the facts needed to design transcription for much larger recordings (2 to 4 hours, 3 to 10 GB).
Claude will use them to choose between chunking, converting to audio first, sending work to the Cloudflare Worker, or
a mix. This task **only reads and measures**. It changes nothing, restarts nothing and queues no jobs, apart from the one
optional timing in step 9.

Background: on Nov 28, a 1h18m, 2.7 GB recording (`11_21_2026_Saturday_Service.mp4`) sat at "Transcribing 0%" three
times. It then failed with "The add-on stopped answering", which means three silent lease expiries. PR #89 (merged Nov 28)
does these things:
- adds `jobs.stage` and `jobs.worker`
- makes the add-on extract 16 kHz mono audio with ffmpeg before transcribing
- resumes broken downloads
- records why each try stopped

Claude couldn't read any logs, so the real cause is still a guess (the 1600 MB memory limit is the main suspect).

Never print a key, token, password or stream key; say "set" or "not set". Mask anything that looks like `upa_…`, a
bearer token or an account secret in the logs and source you paste.

## Before you start
- Read-only work can run at any time. Step 9 runs only if nothing is on air or starting on core or the hub within 3 hours
  (`python -m urpostcore.healthcheck quiet` in the core container, and the hub's `viewer-api GET /api/calendar`).
  Otherwise, skip step 9 and mark it 🟡.
- Use the admin sign-in from task 004/006 (`/opt/urpost-core/secrets/hermes-006.env`, `CORE_ADMIN_PASSWORD`) for app
  reads, or read the database from a `docker run --rm --network none` container with the volume mounted `:ro`.

## Part A: the VPS (core and its included transcripts add-on)
1. **What is running.** Record the following:
   - the core image tag and commit (whether it includes PR #89)
   - the transcripts container's image tag, `docker inspect` `State` (Status, `OOMKilled`, `RestartCount`, `StartedAt`, `ExitCode`), `HostConfig.Memory`, `CpuShares`
   - the replica count (`URPOST_TRANSCRIPTS_REPLICAS` set or not set, and its value if set)
   - `URPOST_WHISPER_MODEL` and `URPOST_WHISPER_THREADS` as the container sees them
   - whether `ffmpeg -version` runs inside the transcripts container
   
   Also record the host's `free -m`, swap, `df -h` for `/` and the Docker data volume, and `nproc`.
2. **Its logs.** `docker compose -p urpost-core logs --since 48h transcripts`: paste the last 150 lines plus every line
   around a start, a traceback, `Killed`, `heartbeat … failed/refused` or a restart. Also run
   `journalctl -k --since "48 hours ago" | grep -i -E "oom|killed process"` (kernel OOM kills), and
   `docker events --since 48h --filter container=<transcripts> --until now` (die/oom/restart events).
3. **The jobs.** List every `transcribe` job with: id, `subject.media_id`, status, attempts/max_attempts, progress,
   `stage`, `worker`, `lease_owner` (the token's name), `error`, `created_at`, `updated_at` and `not_before`. Then list
   every add-on token that takes `transcribe`: name, bundle (or hand-made), `revoked_at`, `last_used_at`. Say which
   worker (VPS bundle or church PC key) leased each try of the 11_21 recording's job, if the data shows it.
4. **The recordings.** For the 11_21 recording, and for the longest three recordings in the library, record:
   - size and duration
   - `ffprobe` streams: video codec, resolution and bitrate; audio codec, channels, sample rate and bitrate
   - container format, and whether `moov` is at the start (`ffprobe -v trace … 2>&1 | grep -m1 -o "type:'moov'"` early in the output, or `qt-faststart` check)
   - whether the file is offloaded to the NAS
5. **The path to the add-on.** Say how the included add-on reaches core (`http://core:8200` on the Docker network, not the
   tunnel). For a remote add-on, say which public address it uses and whether it goes through the Cloudflare tunnel.
   Then record any limits you know of on that path: the tunnel's request and response size and time limits, and Caddy
   `front`'s timeouts from `deploy/front/Caddyfile` as deployed.

## Part B: the church PC add-on (`rore-pc`, RTX 2060)
If golden-eye can't reach the church PC (Tailscale, SSH or RustDesk shell), mark Part B 🟡 "not reachable" and go on.
6. **What is running there:**
   - `docker compose -p urpost-addons ps`
   - the transcripts image tag (cuda or cpu), `State` (`OOMKilled`, `RestartCount`)
   - whether `gpus: all` is on in its compose
   - `nvidia-smi` on the host, and inside the container (`docker exec … nvidia-smi` or `python3 -c "import ctranslate2; print(ctranslate2.get_cuda_device_count())"`)
   - `URPOST_WHISPER_MODEL`, `URPOST_WHISPER_THREADS`
   - `URPOST_URL` (the address, which isn't secret)
   - whether its key file exists (set or not set)
   - host RAM, free disk, and whether the PC sleeps (power plan)
7. **Its logs:** `docker compose -p urpost-addons logs --since 72h transcripts`, trimmed the same way as step 2. Record
   when it last leased a `transcribe` job, and the download speed it got from core if a log line or `last_used_at`
   timing shows it. If you can, time `curl -o NUL -w "%{speed_download} %{time_total}"` of
   `https://urpost-core.nsystems.live/` (the app shell, just to time the round trip and TLS; not a recording).

## Part C: the Cloudflare `transcribe` Worker
Use `wrangler` on golden-eye if it is logged in to Stephen's account (as in task 004). Otherwise use the dashboard API
token Stephen gave you for 004. If neither is available, mark Part C 🟡 and say what is missing.
8. Describe the existing Worker named `transcribe`. **Do not deploy, edit, re-bind or call it with real church audio.**
   - **Source:** `wrangler deployments list --name transcribe`, then download its current script
     (`GET /accounts/{account}/workers/scripts/transcribe/content`, or the dashboard's "Edit code" view). Paste the
     source with secrets masked, or, if it is long, the request handler and every call to `env.AI`, R2 or `fetch`.
   - **Input:** how a caller gives it audio (raw body, multipart, an R2 key, or a signed URL), the content types and
     formats it accepts, and any size or duration check it makes.
   - **Model:** which Workers AI model it runs (for example `@cf/openai/whisper`, `whisper-large-v3-turbo`,
     `whisper-tiny-en`) and with which options (language, VAD, `initial_prompt`, word timestamps, chunking).
   - **Output:** the shape it returns (plain text, segments with start and end, VTT) and where it writes, if anywhere
     (an R2 bucket name and prefix).
   - **Bindings and settings:** AI, R2 (bucket names), KV/D1, secrets (names only, set or not set), routes or
     workers.dev URL, auth (does it check a token, and if so which header; never the value), and the CPU and usage
     model.
   - **Who calls it today:** n8n or anything else, from the code and the last 7 days of invocations in Workers analytics
     (count, errors, p50/p99 duration, CPU time). Also record Workers AI usage for the last 7 days in neurons, against
     the free 10,000 a day.
   - **Limits that apply:** the request body limit on Stephen's plan, the Workers AI Whisper input limit (the largest
     audio it took or refused, if the logs show it), and the subrequest and duration limits. Quote Cloudflare's docs
     page and date for each limit you state.

## Part D: one measured timing (optional, only when quiet)
9. On the VPS, with `nice -n 19 ionice -c3`, in a temp folder on the same disk as the data volume (and deleted afterwards),
   time `ffmpeg -nostdin -v error -i <11_21 recording> -vn -ac 1 -ar 16000 -c:a pcm_s16le out.wav`. Read the recording
   from the volume read-only. Record:
   - wall time and peak RSS (`/usr/bin/time -v`)
   - the size of `out.wav`
   - the same command again with `-c:a libopus -b:a 24k out.ogg` (size and time)
   - the same command again with `-c:a flac out.flac` (size and time)
   
   Then delete the three files and confirm they are gone. This tells Claude what converting first costs on the 1-vCPU
   VPS, and how small a file chunking or the Worker would need to handle.

## What to write in the result
In addition to the per-step output, answer these directly at the top of the result, one or two lines each, saying
"unknown" where the data didn't show it:
1. Which worker ran each try of the 11_21 job, and why each try ended (OOM kill, crash, network, sleep, or other).
2. Whether the VPS transcripts add-on was OOM-killed, and its memory limit.
3. Whether the church PC add-on is running, on the GPU or the CPU, and when it last took work.
4. What the Cloudflare `transcribe` Worker accepts as input, which model it runs, and its largest practical input
   (size and minutes).
5. How long converting the 11_21 recording to 16 kHz audio took on the VPS, and the wav, opus and flac sizes.
6. Anything else that would make a 3-hour, 8 GB recording fail with today's setup.
