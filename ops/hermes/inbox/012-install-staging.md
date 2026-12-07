# 012: Install the staging stack, and make production wait for what staging proved

Goal: a second copy of urPost Core on the VPS (`/opt/urpost-core-staging`, Compose project `urpost-core-staging`,
127.0.0.1:8292, RTMP 127.0.0.1:1936) that gets every new commit first. Production then takes only a commit staging ran
healthy for 30 minutes (deploy/staging/README.md). Stephen chose to stay on KVM 1 (Dec 7, 2026), so staging runs with its
add-ons off, a quarter of production's CPU share, and stops itself while production is busy.

Touch only `/opt/urpost-core/bin/autodeploy`, `/opt/urpost-core-staging`, the two systemd units named below and (step 8)
one new `tailscale serve` port. Leave production's data, the hub's leftovers, the old pipeline and Cloudflare as they are.
Never connect a church channel to staging.

## Before you start
- Nothing on air, no service within 3 hours, no streambox feed coming in on production:
  `docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 180`. Otherwise `blocked`.
- Production runs this task's commit or later (`/opt/urpost-core/autodeploy/last.json`, and
  `curl -s http://127.0.0.1:8291/api/health` now includes `"build"`). If not, wait for autodeploy; if paused, `blocked`.
- Free disk at least 6 GB (`df -h /`). Free memory: record `free -m`.

## Steps
1. **Script.** `cp /opt/urpost-core/bin/autodeploy /opt/urpost-core/autodeploy/autodeploy.before-012`, then
   `install -m 755 /opt/urpost-core/src/deploy/vps/autodeploy.sh /opt/urpost-core/bin/autodeploy` (src is at the
   running commit after a deploy; say which commit). Run `/opt/urpost-core/bin/autodeploy` and
   `/opt/urpost-core/bin/autodeploy status`: production must say nothing new (no staging yet, so it still follows
   `deploy`) and status must list `/opt/urpost-core: running <commit>`.
2. **Checkout.** `mkdir -p /opt/urpost-core-staging && cd /opt/urpost-core-staging && git clone https://github.com/stephenvidal/urpost-core src`
   (the same read access production's `src` uses).
3. **Settings.** `umask 077 && cp src/deploy/staging/private.env.example private.env`. Change nothing yet. Show the file
   with values of any line containing KEY, TOKEN, SECRET or PASSWORD replaced by `set` (there should be none).
4. **First deploy, in the foreground.** `AUTODEPLOY_STACK=staging /opt/urpost-core/bin/autodeploy`. Paste the output.
   Then `docker compose -p urpost-core-staging ls`, `docker ps --filter label=com.docker.compose.project=urpost-core-staging --format '{{.Names}} {{.Status}}'`
   (expect front, core and mediamtx only: the add-ons have 0 replicas), and `curl -s http://127.0.0.1:8292/api/health`
   (expect `"environment": "staging"` and the commit). `ss -ltnp | grep -E ':(8292|1936) '` must show 127.0.0.1 only.
5. **Timer.** `install -m 644 /opt/urpost-core-staging/src/deploy/staging/urpost-core-staging-autodeploy.{service,timer} /etc/systemd/system/`,
   `systemctl daemon-reload && systemctl enable --now urpost-core-staging-autodeploy.timer`, `systemctl list-timers | grep urpost`.
6. **Production now waits for staging.** Run `/opt/urpost-core/bin/autodeploy` once more and `/opt/urpost-core/bin/autodeploy status`.
   Production must not change. After 30 minutes and the next staging tick, `status` shows `proven: <commit>` for staging
   (if staging runs the same commit as production, production stays where it is: that is right).
7. **Load.** With staging running and idle for 10 minutes: `free -m`, `uptime`, `docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}'`
   for both projects. If free memory (the `available` column) is under 500 MB, stop staging
   (`touch /opt/urpost-core-staging/autodeploy/paused` and `docker compose -p urpost-core-staging --env-file /opt/urpost-core-staging/private.env -f /opt/urpost-core-staging/src/compose.yaml stop`)
   and write `partial` with the numbers.
8. **Reach it privately.** `tailscale serve status` first; pick a free HTTPS port (not one already listed; 8446 if
   free) and `tailscale serve --bg --https=<port> http://127.0.0.1:8292`. Record the address. Do not add a Cloudflare
   hostname; Stephen decides whether staging gets a public address (needed for Google/Facebook sign-in and Instagram).
   If he wants one, the hostname would be `urpost-core-staging.nsystems.live` on the tunnel that serves
   `urpost-core.nsystems.live`: report whether that tunnel's ingress is configured locally (a config file Hermes can
   read) or in the Cloudflare dashboard, without changing it.
9. **Step-aside check, without a real service.** Not now: it is proven by the unit tests and will show in the journal
   the first time production is busy. Just record `journalctl -u urpost-core-staging-autodeploy --since "-30 min" --no-pager` (trimmed).

If step 1 or 4 fails: `install -m 755 /opt/urpost-core/autodeploy/autodeploy.before-012 /opt/urpost-core/bin/autodeploy`,
`mv /opt/urpost-core-staging/private.env /opt/urpost-core-staging/private.env.off` (production then follows `deploy`
again), stop the staging project, and write `failed` with the output.

## Result
`ops/hermes/done/012-install-staging.result.md` on branch `hermes/012`, from the template, with: the commit on each
stack, the staging address, memory and CPU numbers from step 7, whether the Cloudflare ingress is local or in the
dashboard, and what you did not verify.
