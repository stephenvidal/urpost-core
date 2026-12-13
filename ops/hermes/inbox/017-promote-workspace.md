# 017 · Promote the workspace release once

Stephen requested an immediate production rollout of urPost Core PR #125 on Dec 13, 2026, skipping the 30-minute staging dwell for this release only. Use the installed one-time promotion command. Keep staging, the quiet check, backup, health checks and automatic rollback enabled.

## Before you start

On the production VPS, use a Bash session. Operate only on the two urPost Core stacks. Never print environment files, customer data or credentials. Never start a broadcast or post. If a gate fails, stop and report its name. Leave any existing manual promotion or pause untouched.

1. Resolve the exact squash commit that introduced this task on main. Compare with the current public health endpoints. If production is already healthy on that commit, report done without changes. If the target is behind production or main has moved on, report superseded and do nothing. The request expires Dec 14, 2026 at 22:00 UTC.

```bash
set -euo pipefail
root=/opt/urpost-core
state=$root/autodeploy
tool=$root/bin/autodeploy
src=$root/src
git -C "$src" fetch -q origin main deploy
target=$(git -C "$src" log -1 --diff-filter=A --format=%H origin/main -- ops/hermes/inbox/017-promote-workspace.md)
test "${#target}" = 40
echo "Workspace release $target"
"$tool" status
health() {
  curl -fsS --max-time 12 "http://127.0.0.1:$1/api/health" |
    python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("ok") and d["environment"]==sys.argv[1]; print(d["build"])' "$2"
}
current=$(health 8291 production)
echo "Production $current"
```

2. Only proceed once the release job has marked the exact target deployable. If CI is still running, wait for the release job, fetch again and repeat the checks. If CI fails or the deadline passes, stop. Do not override a failed deployment.

```bash
test "$current" != "$target"
test "$(date -u +%s)" -lt "$(date -u -d '2026-12-14 22:00:00' +%s)"
test "$target" = "$(git -C "$src" rev-parse origin/main)"
test "$target" = "$(git -C "$src" rev-parse origin/deploy)"
git -C "$src" merge-base --is-ancestor "$current" "$target"
test ! -e "$state/paused" && test ! -e "$state/promote" || exit 1
test ! -e "$state/failed-$target"
test ! -e /opt/urpost-core-staging/autodeploy/paused
test ! -e "/opt/urpost-core-staging/autodeploy/failed-$target"
docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 120
```

## Steps

1. Run the normal staging unit now. Confirm the exact healthy image and database. A busy or yielded stack means stop. Never write a proven marker.

```bash
systemctl start urpost-core-staging-autodeploy.service
test "$(health 8292 staging)" = "$target"
docker exec urpost-core-staging-core-1 python -m urpostcore.healthcheck smoke
test "$(docker inspect -f '{{.RestartCount}}' urpost-core-staging-core-1)" = 0
curl -fsS --max-time 12 -o /dev/null http://127.0.0.1:8292/
```

2. Recheck the target and guards. Promote it once. Let the regular production unit do the backup, pull, quiet checks, switch and rollback. Do not retry a failed switch.

```bash
git -C "$src" fetch -q origin main deploy
test "$target" = "$(git -C "$src" rev-parse origin/main)"
test "$target" = "$(git -C "$src" rev-parse origin/deploy)"
test "$(health 8291 production)" = "$current"
test ! -e "$state/paused"
test ! -e "$state/promote"
test ! -e "$state/failed-$target"
test "$(date -u +%s)" -lt "$(date -u -d '2026-12-14 22:00:00' +%s)"
docker exec urpost-core-core-1 python -m urpostcore.healthcheck quiet --minutes 120
"$tool" promote "$target"
systemctl start urpost-core-autodeploy.service
"$tool" status
test "$(health 8291 production)" = "$target"
docker exec urpost-core-core-1 python -m urpostcore.healthcheck smoke
curl -fsS --max-time 12 https://urpost-core.nsystems.live/api/health |
  python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("ok") and d["environment"]=="production" and d["build"]==sys.argv[1]; print("Healthy",d["build"])' "$target"
```

3. Return the old and new hashes, UTC times, smoke results and backup confirmation without filenames or environment contents. If the unit deferred, report waiting and the reason. Leave the existing timers alone. Record the result on branch `hermes/017` as described in the queue README.
