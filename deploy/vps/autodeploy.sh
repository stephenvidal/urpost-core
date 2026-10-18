#!/usr/bin/env bash
# Deploys the newest commit CI marked good (branch `deploy`, moved only after both CI jobs pass on main)
# to the VPS stack for urPost Core (docs/DEPLOY.md). Run by the urpost-core-autodeploy systemd timer every
# 10 minutes; safe to run by hand.
#
#   /opt/urpost-core/bin/autodeploy           # deploy if there's something new and it's quiet
#   touch /opt/urpost-core/autodeploy/paused  # stop deploying (e.g. before a rehearsal);  rm to resume
#
# Never deploys while a broadcast is on air or starts within AUTODEPLOY_QUIET_MIN minutes, on this app or (when
# it is installed on the same host) the production hub, whose live pushes a build on one CPU could starve.
# Backs up the database first, builds and tests the image, switches, and rolls back on its own if the app isn't
# healthy. A commit that failed is never retried; the next one is. It only ever touches the `urpost-core`
# Compose project and `urpost-core:<commit>` images.
set -euo pipefail

ROOT=${URPOST_CORE_ROOT:-/opt/urpost-core}
SRC=$ROOT/src
ENVF=$ROOT/private.env
STATE=$ROOT/autodeploy
PROJECT=urpost-core
HUB_VIEWER=${AUTODEPLOY_HUB_VIEWER:-/opt/urpost-hub/bin/viewer-api}   # read-only; optional
QUIET_MIN=${AUTODEPLOY_QUIET_MIN:-120}
RUN_TESTS=${AUTODEPLOY_TESTS:-1}
KEEP_IMAGES=${AUTODEPLOY_KEEP_IMAGES:-5}
PORT=${URPOST_CORE_PORT:-8291}

mkdir -p "$STATE"
chmod 700 "$STATE"
exec 9>"$STATE/lock"
flock -n 9 || exit 0
log() { echo "$(date -u +%FT%TZ) $*"; }
status() { printf '{"at":"%s","commit":"%s","result":"%s"}\n' "$(date -u +%FT%TZ)" "$1" "$2" > "$STATE/last.json"; }
compose() { docker compose -p "$PROJECT" --env-file "$ENVF" -f "$SRC/compose.yaml" "$@"; }

if [ -e "$STATE/paused" ]; then log "paused ($STATE/paused exists)"; exit 0; fi
[ -f "$ENVF" ] || { log "missing $ENVF; see docs/DEPLOY.md"; exit 1; }

git -C "$SRC" fetch -q origin main
if ! git -C "$SRC" fetch -q origin deploy 2>/dev/null; then log "no deploy branch yet (CI makes it)"; exit 0; fi
target=$(git -C "$SRC" rev-parse origin/deploy)
current=$(sed -n 's/^URPOST_IMAGE=urpost-core://p' "$ENVF" | tail -n1)
[ "$target" = "$current" ] && exit 0
if [ -e "$STATE/failed-$target" ]; then exit 0; fi
if ! git -C "$SRC" merge-base --is-ancestor "$target" origin/main; then
  log "refusing: deploy points at $target, which isn't on main"; exit 1
fi

# Quiet means nothing on air and nothing starting within QUIET_MIN minutes. Fails closed: if it can't be
# asked, it isn't quiet. (An app that isn't running yet has nothing on air.)
core_quiet() {
  local c why
  c=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=core" | head -n1)
  [ -z "$c" ] && return 0
  if why=$(docker exec "$c" python -m urpostcore.healthcheck quiet --minutes "$QUIET_MIN" 2>&1); then return 0; fi
  log "core: ${why:-could not be asked}"; return 1
}
hub_quiet() {
  [ -x "$HUB_VIEWER" ] || return 0
  local slots
  slots=$("$HUB_VIEWER" GET "/api/slots?days=2&past=1") || { log "couldn't read the hub's schedule"; return 1; }
  printf '%s' "$slots" | python3 -c '
import json, sys
from datetime import datetime, timedelta
quiet_min = int(sys.argv[1])
d = json.load(sys.stdin)
now = datetime.fromisoformat(d["now"].replace("Z", "+00:00"))
for s in d["items"]:
    at = datetime.fromisoformat(s["publish_at"].replace("Z", "+00:00"))
    if s["status"] in ("starting", "live", "finalizing"):
        sys.exit("hub on air: " + str(s.get("title")))
    if s["status"] in ("scheduled", "priming", "primed") and at - now <= timedelta(minutes=quiet_min):
        sys.exit("hub starts at " + s["publish_at"] + ": " + str(s.get("title")))
' "$QUIET_MIN" || return 1
}
quiet() { core_quiet && hub_quiet; }

healthy() {
  local i h
  for i in $(seq 1 36); do
    h=$(docker inspect -f '{{.State.Health.Status}}' "$PROJECT-core-1" 2>/dev/null || true)
    if [ "$h" = healthy ] && curl -fsS --max-time 5 "http://127.0.0.1:$PORT/api/setup/status" >/dev/null; then return 0; fi
    sleep 5
  done
  return 1
}

set_image() {
  if grep -q '^URPOST_IMAGE=' "$ENVF"; then sed -i "s|^URPOST_IMAGE=.*|URPOST_IMAGE=$1|" "$ENVF"; else echo "URPOST_IMAGE=$1" >> "$ENVF"; fi
  compose config >/dev/null
}

if ! quiet; then log "not now; $target waits for a quiet time"; exit 0; fi
log "deploying $target (running ${current:-nothing})"
status "$target" building

git -C "$SRC" checkout -q --detach "$target"
if ! nice -n 10 docker build -q -t "urpost-core:$target" "$SRC" >/dev/null; then
  touch "$STATE/failed-$target"; status "$target" build-failed; log "build failed; staying on ${current:-nothing}"; exit 1
fi
if [ "$RUN_TESTS" = 1 ]; then
  # The suite runs in the image's test target (dev dependencies live only there), with no network.
  if ! nice -n 10 docker build -q --target test -t "urpost-core-test:$target" "$SRC" >/dev/null \
     || ! nice -n 10 docker run --rm --network none "urpost-core-test:$target" >"$STATE/tests-$target.log" 2>&1; then
    docker image rm "urpost-core-test:$target" >/dev/null 2>&1 || true
    touch "$STATE/failed-$target"; status "$target" tests-failed; log "tests failed (see $STATE/tests-$target.log); staying on ${current:-nothing}"; exit 1
  fi
  docker image rm "urpost-core-test:$target" >/dev/null 2>&1 || true
fi

# The build and tests take a while: check again right before the switch.
if ! quiet; then status "$target" waiting; log "a broadcast came up; $target waits"; exit 0; fi

# Application-consistent backup (SQLite's backup API), made with the image that's running, if there is one.
if [ -n "$current" ] && docker volume inspect "${PROJECT}_urpost-data" >/dev/null 2>&1; then
  docker run --rm --network none -v "${PROJECT}_urpost-data:/data" "urpost-core:$current" python -m urpostcore.backup
fi

install -m 600 "$ENVF" "$STATE/private.env.before-$target"
set_image "urpost-core:$target"
compose up -d --remove-orphans

if healthy; then
  status "$target" deployed
  log "deployed $target"
else
  log "the app isn't healthy on $target; rolling back to ${current:-nothing}"
  touch "$STATE/failed-$target"
  install -m 600 "$STATE/private.env.before-$target" "$ENVF"
  if [ -n "$current" ]; then compose up -d --remove-orphans; if healthy; then status "$target" rolled-back; else status "$target" rollback-unhealthy; fi
  else compose down; status "$target" failed-first-deploy; fi
  exit 1
fi

# Keep the newest few urpost-core:<commit> images (the running one and its predecessor are always among
# them); remove only those exact tags, never a prune.
docker images urpost-core --format '{{.Tag}}' | { grep -E '^[0-9a-f]{40}$' || true; } | tail -n "+$((KEEP_IMAGES + 1))" \
  | while read -r tag; do
      [ "$tag" = "$target" ] || [ "$tag" = "$current" ] || docker image rm "urpost-core:$tag" >/dev/null 2>&1 || true
    done
