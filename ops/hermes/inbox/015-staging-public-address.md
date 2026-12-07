# 015: Give staging a public address (urpost-core-staging.nsystems.live)

Goal: Google and Facebook sign-in, and Instagram media links, need an https address that the internet can reach.
Task 012 found that the tunnel serving `urpost-core.nsystems.live` is configured locally in
`/etc/cloudflared/srv1388017-files.yml`, so staging needs one more ingress line and a proxied CNAME. Staging still asks
for a password; nothing about production changes.

Touch only that config file (one line), its DNS route, staging's `private.env` (one line) and the cloudflared
service restart. Leave every other hostname in the file exactly as it is.

## Before you start
- Nothing on air, no service within 3 hours, no streambox feed coming in on production
  (`docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 180`). Restarting cloudflared
  drops the tunnel for a few seconds for **every** hostname on it, production included, so this must be a quiet time.
  Otherwise `blocked`.
- `curl -s http://127.0.0.1:8292/api/health` says `"environment": "staging"`.

## Steps
1. `cp /etc/cloudflared/srv1388017-files.yml /etc/cloudflared/srv1388017-files.yml.before-015`. Show the ingress list
   (hostnames and services only; no credentials file contents).
2. Add, directly after the `urpost-core.nsystems.live` rule and before the catch-all `http_status:404`:
   ```
     - hostname: urpost-core-staging.nsystems.live
       service: http://127.0.0.1:8292
   ```
   (copy any `originRequest` options the production rule has, so uploads behave the same). Then
   `cloudflared tunnel ingress validate --config /etc/cloudflared/srv1388017-files.yml` and
   `cloudflared tunnel ingress rule --config /etc/cloudflared/srv1388017-files.yml https://urpost-core-staging.nsystems.live`
   (must name 127.0.0.1:8292) and the same for `https://urpost-core.nsystems.live` (must still name 127.0.0.1:8291).
3. DNS: `cloudflared tunnel route dns <that tunnel's name or id> urpost-core-staging.nsystems.live` (the same way the
   production hostname was routed; if it was made in the dashboard instead, `blocked` and say so: Stephen adds the
   proxied CNAME there).
4. Restart the tunnel the way it is run on this host (systemd unit name from `systemctl list-units | grep cloudflared`)
   and record the time. Within a minute both answer from outside the VPS (from golden-eye):
   `curl -s https://urpost-core.nsystems.live/api/health` (production, `"environment": "production"`) and
   `curl -s https://urpost-core-staging.nsystems.live/api/health` (`"environment": "staging"`).
5. Staging's `/opt/urpost-core-staging/private.env`: set `URPOST_PUBLIC_URL=https://urpost-core-staging.nsystems.live`
   (uncomment the line), then recreate only staging's core:
   `docker compose -p urpost-core-staging --env-file /opt/urpost-core-staging/private.env -f /opt/urpost-core-staging/src/compose.yaml up -d core`
   and check health again.

If step 2 or 4 fails: put the `.before-015` file back, restart cloudflared, confirm production answers, `failed`.

## For Stephen afterwards (not Hermes)
Add these redirect addresses to the same Google and Facebook apps production uses (or make test apps):
`https://urpost-core-staging.nsystems.live/api/oauth/google/callback` and
`https://urpost-core-staging.nsystems.live/api/oauth/facebook/callback` (staging's
Channels › Add › YouTube / Facebook Page shows the same addresses). Then sign in to staging, create the organization, and
connect only Stephen Vidal YT and the RORE Test Page.

## Result
`ops/hermes/done/015-staging-public-address.result.md` on branch `hermes/015`, from the template: the ingress lines
before and after (hostnames only), both health answers from outside, the restart time and how long production was
unreachable, and what you did not verify.
