# Staging: prove a change before the church gets it

Staging is a second copy of urPost Core on the same VPS, made from the same `compose.yaml`, with its own Compose
project (`urpost-core-staging`), data volume, port (127.0.0.1:8292) and RTMP address (127.0.0.1:1936). It runs only Test
channels. Every page shows an amber **Staging · test channels only** tab and the browser tab starts with "Staging".

## How a change reaches the church now
1. A PR merges to `main`; CI tests it, pushes the image and moves the `deploy` branch (unchanged).
2. The **staging** timer deploys `deploy` to staging: backup, pull, switch, health check, then the **smoke check**
   (the app answers `/api/health` with exactly that commit, the page loads, `healthcheck smoke` finds every table and
   column the code expects, core hasn't restarted). Anything failing rolls staging back by itself.
3. When staging has run that commit for `AUTODEPLOY_PROVE_MIN` minutes (30) and the smoke check still passes, it writes
   `/opt/urpost-core-staging/autodeploy/proven`.
4. The **production** timer deploys only a proven commit, at a quiet time (nothing on air, nothing within 120 minutes,
   no streambox feed coming in), with the same backup, smoke check and rollback. It never steps back to an older
   commit by itself.

So the fastest a merge reaches the church is about 40 minutes (10 to reach staging, 30 to prove, up to 10 more).

## By hand
```
/opt/urpost-core/bin/autodeploy status            # what each stack runs, what is proven, promoted, paused
/opt/urpost-core/bin/autodeploy promote <commit>  # production takes this commit at its next quiet tick (also a
                                                  # deliberate step back); it still waits for a quiet time
touch /opt/urpost-core/autodeploy/paused          # stop production deploys; rm to resume
touch /opt/urpost-core-staging/autodeploy/paused  # stop staging deploys
```
`AUTODEPLOY_PROMOTE=manual` in the production unit (systemctl edit urpost-core-autodeploy) makes production take only
`promote`; `AUTODEPLOY_REQUIRE_STAGING=false` goes back to following `deploy` directly (an emergency fix that can't wait
40 minutes: prefer `promote`).

## On one CPU (Stephen's choice, Dec 7, 2026: stay on KVM 1 for now)
- Staging core runs at a quarter of production's CPU share and its add-ons are off (`*_REPLICAS=0`). To turn one on for
  a test, set it to 1 in staging's `private.env` and run
  `docker compose -p urpost-core-staging --env-file /opt/urpost-core-staging/private.env -f /opt/urpost-core-staging/src/compose.yaml up -d`
  (the timer only switches on a new commit); set it back to 0 the same way afterwards.
- **Staging steps aside**: whenever production is busy (on air, a service within 120 minutes, a streambox feed coming
  in) the staging timer stops staging's containers, and starts them again once production is quiet. That time doesn't
  count towards proving. `AUTODEPLOY_STAGING_YIELD=false` keeps it running (for a bigger VPS).
- Only one stack switches at a time (a host-wide lock), and staging also waits for production's quiet time before it
  pulls or switches.
- Images are shared: both stacks run `ghcr.io/stephenvidal/urpost-core:<commit>`, so staging adds no image disk, and
  neither stack's clean-up removes the image the other runs.

## Rules for staging
- **Test channels only**: the Test provider, Stephen's personal YouTube channel (Unlisted), the RORE Test Facebook Page,
  the Telegram test chat. Never connect the church YouTube channel, the church Page or Instagram here.
- **R2**: leave it unset, or use the **Folder** `staging` (Settings › Streambox › R2). Same bucket and folder as
  production would mix backups and copies. Since Dec 7, 2026 each stack's tidy only removes copies inside its own
  folder (`R2.relative`), so a staging folder is safe.
- **NAS**: leave the NAS add-on off on staging.
- **AI keys**: a separate key or the same one with a low monthly cap (Settings › Ask urPost / AI drafts).
- Staging's data is disposable. Its backups stay on its own volume.

## One-time setup (Hermes task 012)
```
mkdir -p /opt/urpost-core-staging && cd /opt/urpost-core-staging
git clone https://github.com/stephenvidal/urpost-core src
umask 077 && cp src/deploy/staging/private.env.example private.env     # then edit URPOST_PUBLIC_URL when known
install -m 755 /opt/urpost-core/src/deploy/vps/autodeploy.sh /opt/urpost-core/bin/autodeploy   # the new script, both stacks
install -m 644 src/deploy/staging/urpost-core-staging-autodeploy.{service,timer} /etc/systemd/system/
AUTODEPLOY_STACK=staging /opt/urpost-core/bin/autodeploy            # first deploy, in the foreground
systemctl daemon-reload && systemctl enable --now urpost-core-staging-autodeploy.timer
```
Then open it (Tailscale `serve` on another port, or a tunnel hostname such as `urpost-core-staging.nsystems.live`),
create the organization and connect the Test channels.
