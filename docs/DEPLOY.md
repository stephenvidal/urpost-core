# Deploying urPost Core to the VPS

Core runs on the same VPS as the production hub, as its own Docker Compose project (`urpost-core`) with its own
data volume, port (127.0.0.1:8291) and images (`ghcr.io/stephenvidal/urpost-core:<commit>`). It never touches the hub's stack.

## How a change reaches the VPS
1. A PR merges to `main`.
2. CI runs the Python and web checks and builds the production image, starts it and waits for it to be healthy.
   On `main` it then pushes that image to GitHub's registry (GHCR) tagged with the commit. If all of that
   passes, the `release` job moves the `deploy` branch to that commit.
3. The `urpost-core-autodeploy` timer on the VPS (every 10 minutes) sees a new `deploy` commit and, **only when no
   broadcast is on air or starts within 120 minutes** (on core, and on the production hub when it is installed on
   the same host), it pulls that exact image (nothing is built on the VPS), makes a database backup, switches,
   and checks the app is healthy. If it isn't, it puts the previous image back by itself.
4. A commit that failed is never retried; the next one is. A failed pull is retried on the next tick.

**With staging installed (Dec 7, 2026; deploy/staging/README.md)** step 3 happens on staging first. Staging deploys
`deploy`; once it has run that commit healthy for 30 minutes with the smoke check passing (the app answers
`/api/health` with that exact commit, the page loads, every table and column is there, no restart), it marks it
proven, and production deploys only a proven commit (or one promoted by hand: `bin/autodeploy promote <commit>`).
Both stacks run the smoke check after every switch and roll back if it fails. `bin/autodeploy status` shows both.

Pause it: `touch /opt/urpost-core/autodeploy/paused` (remove the file to resume).
Logs: `journalctl -u urpost-core-autodeploy`. Last result: `/opt/urpost-core/autodeploy/last.json`. Backups:
see "Backups and restore" below. Images: the newest 3 commits' are kept
(about 1 GB each); set `AUTODEPLOY_KEEP_IMAGES` in the timer's service to change that.

During a switch core is replaced for a few seconds. A small proxy in front of it (`front`, Caddy,
`deploy/front/Caddyfile`) owns port 8291 and holds page loads and other reads until core answers again, so
visitors wait a moment instead of seeing a 502 or a blank page. Writes (anything with a body) aren't held: in
that window they get a 502 and the app says so. The page itself is never cached, so a browser always gets the
current build's asset names.

## One-time setup on the VPS (as root)
```
mkdir -p /opt/urpost-core/bin && cd /opt/urpost-core
git clone https://github.com/stephenvidal/urpost-core src      # use the same read access the hub's checkout uses
install -m 755 src/deploy/vps/autodeploy.sh bin/autodeploy
install -m 644 src/deploy/vps/urpost-core-autodeploy.service src/deploy/vps/urpost-core-autodeploy.timer /etc/systemd/system/
umask 077
cat > private.env <<'ENV'
URPOST_IMAGE=ghcr.io/stephenvidal/urpost-core:none
URPOST_ENV_FILE=/opt/urpost-core/private.env
URPOST_SECURE_COOKIES=true
URPOST_PUBLIC_URL=https://YOUR-CORE-ADDRESS
ENV
```
`private.env` holds only those settings. Channel logins are added in the app, never in this file.
`URPOST_PUBLIC_URL` is the address you will open core at (see "Reaching it" below); leave it out until you have one.

The image is private (it contains the app's source). Give the VPS read access to it once: create a GitHub personal
access token (classic) with only the `read:packages` scope, then, as root:
```
echo 'THE_TOKEN' | docker login ghcr.io -u stephenvidal --password-stdin
```
(Docker keeps it in root's `~/.docker/config.json`; it is never put in `private.env`.)

Then deploy the first build in the foreground (a pull and a start, a few minutes), and turn the timer on:
```
git -C src checkout -q main && git -C src fetch origin deploy    # the `deploy` branch exists once CI has run on main
/opt/urpost-core/bin/autodeploy
systemctl daemon-reload && systemctl enable --now urpost-core-autodeploy.timer
```
Update the script itself when it changes in the repo: `install -m 755 src/deploy/vps/autodeploy.sh bin/autodeploy`.

## Reaching it
Core listens only on `127.0.0.1:8291`. Pick one:
- **Tailnet (private, quickest):** `tailscale serve --bg --https=8444 http://127.0.0.1:8291`, then open
  `https://srv1388017-1.tail209ed.ts.net:8444`. Set `URPOST_PUBLIC_URL` to that address.
- **Public address (needed for Instagram media links and Google/Facebook sign-in redirects):** add a hostname to
  a Cloudflare tunnel that points at `http://127.0.0.1:8291` (a separate tunnel from the hub's), set
  `URPOST_PUBLIC_URL` to it, and register it as the redirect address in your Google and Facebook apps.

Check which ports your tailnet already serves (`tailscale serve status`) before picking one; the hub uses another.

## Included add-ons
Transcripts, AI drafts and Clips come with every deploy (services `transcripts`, `drafts` and `clips` in `compose.yaml`,
images `<commit>-transcripts`, `<commit>-drafts` and `<commit>-clips` beside core's). Nothing to do on the VPS: turn them on in the app under
Add-ons › Included, and give AI drafts its AI key there. The first transcript downloads the speech model (about
500 MB, kept in the `whisper-models` volume). On the one CPU a 50-minute recording takes a while to transcribe; it runs
at low priority and gets no new work while a broadcast is near. Clips render with ffmpeg the same way (low priority, no
new work near a broadcast); a one-minute vertical clip takes about a minute on one CPU (estimate, not yet measured there).

## Streambox ingest (MediaMTX)
Service `mediamtx` in `compose.yaml` receives the church box's RTMP push on port 1935 and records it without
re-encoding into the `streambox-rec` volume; core (which mounts the same volume at `/recordings`) files each finished
push in the library. One-time steps on the VPS:
1. Nothing is required in `private.env`. (Optional hardening: `URPOST_STREAMBOX_TOKEN=<random>` makes MediaMTX show core
   a shared secret; without it core refuses any gate request that came through a proxy.)
2. Open TCP 1935 in the VPS firewall. It cannot go through the Cloudflare tunnel (no RTMP there), so the box pushes to the
   VPS directly, using a DNS name that points at the VPS and is not the proxied tunnel name. Enter that name in the app
   (Settings › Streambox › Server name); `URPOST_STREAMBOX_HOST` is only a fallback.
3. In the app: Settings › Streambox › Make a new key (shown once), then turn on "Recorded by the streambox" per schedule.
   In the OSEE GoStream (or any box) use its custom RTMP destination: the app's "Server address" goes in the URL field and
   "Stream key" in the key field, exactly like a YouTube key. It is a plain key, `k<id>-<secret>`.
Rehearse before the box is turned on: `deploy/mediamtx/test-push.sh <server address> <stream key> [seconds]` pushes a test pattern with a tone (H.264/AAC, like the box) from any computer with ffmpeg.
Not run on the VPS yet.

## Things to know
- Fresh data: core starts empty (`/api/setup` creates the organization). Nothing is copied from the hub.
- Never connect the church's real YouTube or Facebook Page here until a clean rehearsal, and never let both the hub
  and core go live on the same channel: only one system may.
- One CPU: nothing is built on the VPS, so a deploy is only a pull and a restart, and it waits for quiet times.
- Unverified until the first deploy: the timer, the GHCR login and the first pull have not been run on the VPS yet.

## Sign-in protection behind the tunnel
Ten wrong passwords from one address in five minutes lock that address out for a few minutes. Behind the Cloudflare
tunnel and `front`, every visitor arrives from a container, so set `URPOST_TRUSTED_PROXIES=172.16.0.0/12` in the
VPS `private.env` (it covers Docker's private networks). Core then reads the real visitor from `CF-Connecting-IP`,
and only when the direct peer is inside that range. Without it everyone shares one address and one person's typos
can lock out everybody. After deploying, check it: fail the password 10 times from one phone, then sign in from a
different network.

## Backups and restore
The app makes a backup when the newest is older than `URPOST_BACKUP_EVERY_H` (24; 0 turns it off) and keeps the
newest `URPOST_BACKUP_KEEP` (14); the deploy timer also makes one before every switch. Each is
`/data/backups/core-<UTC time>.zip` holding the database, `secret.key` (without it the stored logins can't be
opened) and `manifest.json` (every library file with its size and checksum). Library files are not inside; copy the
media folder separately. The zip contains the key, so keep it on the VPS until it goes somewhere private.

Restore on a new machine (into an empty data folder; it refuses otherwise):
```
docker run --rm -v urpost-core_urpost-data:/data ghcr.io/stephenvidal/urpost-core:<commit> \
  python -m urpostcore.backup restore /data/backups/core-<time>.zip /restore
```
then start core with that folder as `/data` and copy the media folder in beside it.

## Verifying that a commit actually reached production
The `deploy` branch moving proves CI passed; it does not prove the VPS switched. Check the switch itself:
```
cat /opt/urpost-core/autodeploy/last.json                       # {"commit": "<sha>", "result": "deployed"}
docker inspect -f '{{.Config.Image}}' urpost-core-core-1       # ghcr.io/stephenvidal/urpost-core:<sha>
curl -s https://<address>/api/health   # {"ok": true, "build": "<sha>", "environment": "production"}
```
A `result` of `rolled-back` means the new image failed its health check and the previous one is running again;
`failed-<sha>` in `/opt/urpost-core/autodeploy/` marks a commit that will never be retried.

## Read-only access for a monitor (optional)
Set `URPOST_BASIC_VIEWER=true` in the VPS `private.env` and a Viewer-role account can read (GET only) with HTTP Basic, so
a monitor that can't keep a cookie (Claude's cloud sessions, with the account stored as a Network secret) can look at the
live site. It writes nothing, starts no session, and wrong logins are limited like the sign-in form. Make the account in
People with the Viewer role; no other role works this way. Turn it off by removing the line.
