# Running add-ons on the church computer, with core on the VPS

The ready-to-use files are in `deploy/church-pc/` (compose file, `.env.example`, `update.ps1`, README with the setup steps). Built Oct 20, 2026; nothing here has been run on the church computer yet.

## The short answer

- **The church computer calls core; core never calls the church computer.** Every add-on is a loop that asks core over HTTPS "is there a job for me?", downloads what it needs, does the work, and sends the result back (`/api/addon/*`). So the church computer needs **no open ports, no fixed IP and no shared network**. It works from behind the church's ordinary router.
- **The connection is a URL plus a key.** The URL is core's public address, `https://urpost-core.nsystems.live` (the Cloudflare tunnel that already serves the app). The key is an add-on token (`upa_…`) you make in core under **Add-ons › Connected by hand › Connect an add-on**. It's shown once; you paste it into a file on the church computer. Turning it off in that same list cuts the add-on off at once.
- **Tailscale is optional, not required.** The key is what protects the add-on routes, and the traffic is HTTPS. A tailnet would only matter if you wanted the add-on routes off the public internet, or to get around Cloudflare's upload limit (see "What's missing", item 2).

## How one recording flows

1. You upload a recording to core on the VPS.
2. Core sees that some connected add-on takes `transcribe` and queues a job (`addons.queue_if_taken`).
3. The transcripts add-on on the church computer leases the job (a conditional claim, so only one worker ever gets it), downloads the recording, transcribes it, and attaches `transcript.json`, `captions.vtt` and `captions.srt` back to the recording. It sends a heartbeat while working; if the PC sleeps or loses internet, the lease runs out after 120 s and the job goes back in the queue.
4. Nothing runs by itself. In the Library, tap Transcribe on a recording, then choose what to draft (video title and description, clip captions, website post). The AI drafts add-on (keep this one on the VPS, see below) writes only those, for you to approve.
5. You tap **Make the video** on a clip draft. The clips add-on on the church computer leases the `clip` job, downloads the recording, renders the clip, and uploads the mp4 and poster frame. Core makes it a new revision that needs your approval.

Core still decides everything about timing: it hands out no heavy work (`transcribe`, `clip`) while a broadcast is on air or starts within 20 minutes. That stays useful even with the work on another machine, because every download from the VPS uses the same upload bandwidth the live stream needs.

## What changed to make this smooth (Oct 20, 2026)

- **Large results upload in pieces.** `POST /api/addon/media/{id}/derived/uploads`, then `PUT /api/addon/uploads/{id}?offset=` (at most 8 MB each),
  `POST …/finish`, `DELETE` to give up. They are the Library's upload pieces (`uploads.py`), so a piece for the wrong offset gets 409 with
  where core stands, and the clips add-on carries on from there after a dropped connection. Files over 8 MB use it; smaller ones stay one request.
  This keeps every request under Cloudflare's 100 MB cap.
- **GPU transcripts image.** `addons/transcripts/Dockerfile.cuda` (CUDA 12.4 + cuDNN 9), pushed by CI as `<commit>-transcripts-cuda` and `main-transcripts-cuda`.
  CI proves it imports; **whether it finds the RTX 2060 is untested** until it runs on that PC.
- **Settings for hand-connected add-ons.** A key made by hand for kind `draft` reads the AI drafts settings (`addons.settings_slug`); other keys still get none.
- **Quiet add-on alert.** Work queued 30 minutes with no add-on that takes it asking for jobs in 10 minutes raises one "Waiting on an add-on" alert
  (`Alerter.watch_addons`), and again only after the add-on came back and went quiet anew.
- **Skipping included add-ons on the VPS.** `URPOST_TRANSCRIPTS_REPLICAS`, `URPOST_DRAFTS_REPLICAS`, `URPOST_CLIPS_REPLICAS` in `private.env` (default 1; 0 stops that container).
- **Updates on the PC.** CI also pushes moving tags `main-<add-on>`; `update.ps1` pulls them (scheduled nightly, command in the README).

## Why not the other ways round

- **Core calling the add-ons** would need the PC reachable from the internet or the tailnet, and a missed call would need retrying. Polling avoids both, and a PC that was off catches up.
- **A shared Docker network across machines** (Swarm, overlay) would tie the PC's uptime to the VPS stack and needs open ports. Add-ons never touch core's files; they only use the HTTP API.
