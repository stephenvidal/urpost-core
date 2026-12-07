# 011: Install the autodeploy fix for the retired hub

Goal: task 010 found that `bin/autodeploy` refused every deploy since Dec 7 06:03 UTC, because it asks the retired hub
for its schedule whenever `/opt/urpost-hub/bin/viewer-api` exists, and that hub's address now answers Cloudflare 530.
The script in this commit asks the hub only when a container of its Compose project (`urpost-hub-staging`) is running
on this host. The installed copy is not updated by a deploy, so it needs installing by hand (docs/DEPLOY.md).

Leave the hub's leftover files, the old pipeline, Cloudflare and Tailscale as they are.

## Before you start
- If a broadcast is on air or a streambox feed is coming in, stop and write `status: blocked`.

## Steps
1. `cd /opt/urpost-core && git -C src fetch -q origin main && git -C src checkout -q --detach origin/main` (or however
   `src` is normally brought to main; say which), then confirm `grep -n HUB_PROJECT src/deploy/vps/autodeploy.sh` shows it.
2. Keep the old one: `cp bin/autodeploy autodeploy/autodeploy.before-011`, then
   `install -m 755 src/deploy/vps/autodeploy.sh bin/autodeploy`.
3. `docker ps -q --filter label=com.docker.compose.project=urpost-hub-staging` (should print nothing).
4. Run `/opt/urpost-core/bin/autodeploy` once and paste its output: it should no longer say "couldn't read the hub's
   schedule", and deploy whatever `deploy` points at (or say "already on …"). Health must be `{"ok":true}`.
5. After the next timer tick, `journalctl -u urpost-core-autodeploy --since "-15 min" --no-pager` (trimmed).

If step 4 fails, put the old script back (`install -m 755 autodeploy/autodeploy.before-011 bin/autodeploy`) and write
`status: failed` with the output.

## Result
Write `ops/hermes/done/011-install-the-autodeploy-fix.result.md` from the template and push it to branch `hermes/011`.
