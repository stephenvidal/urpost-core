# Add-ons on the church computer

Runs the transcripts and clips add-ons on a computer other than the one running core. The add-ons call core over
HTTPS (outgoing only), so the computer needs internet but no open ports, fixed address or VPN. The reasoning and
the flow of one recording are in `docs/REMOTE-ADDONS.md`.

## One-time setup (Windows, Docker Desktop with the WSL 2 backend)

1. Copy this folder to the computer, e.g. `C:\urpost-addons`. Set Docker Desktop to start at sign-in and the
   computer never to sleep while plugged in.
2. In core, **Add-ons › Add** twice (one key per add-on, so each can be turned off alone):
   - "Church PC transcripts": work `transcribe`; permissions take jobs, read library files, add files it makes.
   - "Church PC clips": work `clip`; permissions take jobs, read library files, add files it makes, write drafts.
   Each key is shown once. Save it, with no spaces or newline, as `keys\transcripts\token` and `keys\clips\token`.
3. Copy `.env.example` to `.env` and check the address.
4. Image access: `docker login ghcr.io -u stephenvidal` with a token that has `read:packages` (the images are private).
5. `docker compose up -d`. In core's Add-ons list, each key should say "Last heard from …" within seconds.
6. With an NVIDIA card: in `compose.yaml` keep `main-transcripts-cuda` and uncomment `gpus: all`. Without one, change the image to
   `main-transcripts`. Whether the card is used shows in `docker compose logs transcripts` and in how fast the first transcript arrives.

On the VPS, stop the same add-ons running there so the two don't compete: put `URPOST_TRANSCRIPTS_REPLICAS=0` and
`URPOST_CLIPS_REPLICAS=0` in `/opt/urpost-core/private.env`; the next deploy leaves them off. Turn on **AI drafts** on the VPS
as usual (it is light, and reads its AI key from core's settings). Set the replicas back to 1 to move an add-on home again.

## Updates

`update.ps1` pulls and restarts what changed. Schedule it nightly (PowerShell as administrator):

    schtasks /Create /TN "urPost add-ons update" /SC DAILY /ST 03:30 /RL HIGHEST /TR "powershell -NoProfile -File C:\urpost-addons\update.ps1"

A restart mid-job is safe: the job's lease runs out after two minutes and it goes back in the queue.

## If the computer is off

Work waits in core's queue and nothing is lost. After 30 minutes with work waiting and no add-on checking in, core
raises an alert (Telegram/email, and the bell) and the work starts when the computer is back.
