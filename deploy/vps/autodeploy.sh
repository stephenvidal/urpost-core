#!/usr/bin/env bash
# Deploys the newest commit CI marked good (branch `deploy`, moved only after every CI job passes on main and
# the image for that commit is pushed to GHCR) to the VPS stack for urPost Core (docs/DEPLOY.md). Nothing is
# built here: it pulls the image CI built and tested. Run by the urpost-core-autodeploy systemd timer every
# 10 minutes; safe to run by hand.
#
#   /opt/urpost-core/bin/autodeploy           # deploy if there's something new and it's quiet
#   touch /opt/urpost-core/autodeploy/paused  # stop deploying (e.g. before a rehearsal);  rm to resume
#
# Never deploys while a broadcast is on air or starts within AUTODEPLOY_QUIET_MIN minutes, on this app or (when
# it is installed on the same host) the production hub, whose live pushes a build on one CPU could starve.
# Backs up the database first, pulls the image, switches, and rolls back on its own if the app isn't healthy.
# A commit that failed is never retried; the next one is. It only ever touches the `urpost-core` Compose
# project and the ghcr.io/stephenvidal/urpost-core:<commit> images (and <commit>-<add-on> for the included add-ons).
set -euo pipefail

ROOT=${URPOST_CORE_ROOT:-/opt/urpost-core}
SRC=$ROOT/src
ENVF=$ROOT/private.env
STATE=$ROOT/autodeploy
PROJECT=urpost-core
HUB_VIEWER=${AUTODEPLOY_HUB_VIEWER:-/opt/urpost-hub/bin/viewer-api}   # read-only; optional
HUB_PROJECT=${AUTODEPLOY_HUB_PROJECT:-urpost-hub-staging}   # the hub's Compose project on this host
QUIET_MIN=${AUTODEPLOY_QUIET_MIN:-120}
IMAGE_REPO=${URPOST_CORE_IMAGE_REPO:-ghcr.io/stephenvidal/urpost-core}
KEEP_IMAGES=${AUTODEPLOY_KEEP_IMAGES:-3}   # each commit is ~1 GB of images
ADDONS=(transcripts drafts clips cinematic)   # included add-ons; CI pushes each as <commit>-<name>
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
current=$(sed -n "s|^URPOST_IMAGE=$IMAGE_REPO:||p" "$ENVF" | tail -n1)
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
  # Only a hub that runs on this host can go live from it. Dec 7, 2026: the hub was retired but its viewer-api
  # wrapper stayed, its public address answered Cloudflare 530, and every deploy waited forever.
  if [ -z "$(docker ps -q --filter "label=com.docker.compose.project=$HUB_PROJECT" 2>/dev/null)" ]; then return 0; fi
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
status "$target" pulling

# Compose and this script come from the checkout; the app comes from the registry. The tag is the commit.
git -C "$SRC" checkout -q --detach "$target"
for tag in "$target" "${ADDONS[@]/#/$target-}"; do
  if ! docker pull -q "$IMAGE_REPO:$tag" >/dev/null; then
    status "$target" pull-failed; log "couldn't pull $IMAGE_REPO:$tag (is the GHCR login still valid? does the image exist?); will retry"; exit 1
  fi
done
# The front proxy (compose.yaml) is pulled now too, so the switch itself never waits on Docker Hub.
if compose config --services | grep -qx front && ! compose pull -q front; then
  status "$target" pull-failed; log "couldn't pull the front proxy's image; will retry"; exit 1
fi

# The pull can take a while: check again right before the switch.
if ! quiet; then status "$target" waiting; log "a broadcast came up; $target waits"; exit 0; fi

# Application-consistent backup (SQLite's backup API), made with the image that's running, if there is one.
if [ -n "$current" ] && docker volume inspect "${PROJECT}_urpost-data" >/dev/null 2>&1; then
  docker run --rm --network none -v "${PROJECT}_urpost-data:/data" "$IMAGE_REPO:$current" python -m urpostcore.backup
fi

install -m 600 "$ENVF" "$STATE/private.env.before-$target"
set_image "$IMAGE_REPO:$target"
compose up -d --remove-orphans

if healthy; then
  status "$target" deployed
  log "deployed $target"
else
  log "the app isn't healthy on $target; rolling back to ${current:-nothing}"
  touch "$STATE/failed-$target"
  install -m 600 "$STATE/private.env.before-$target" "$ENVF"
  # The previous commit's compose.yaml too: it names the services (and add-on images) that image came with.
  if [ -n "$current" ]; then git -C "$SRC" checkout -q --detach "$current" 2>/dev/null || true; compose up -d --remove-orphans; if healthy; then status "$target" rolled-back; else status "$target" rollback-unhealthy; fi
  else compose down; status "$target" failed-first-deploy; fi
  exit 1
fi

# Keep the newest few <registry>/urpost-core:<commit> images and their add-ons (the running one and its predecessor
# are always among them); remove only those exact tags, never a prune.
docker images "$IMAGE_REPO" --format '{{.Tag}}' | { grep -E '^[0-9a-f]{40}$' || true; } | tail -n "+$((KEEP_IMAGES + 1))" \
  | while read -r tag; do
      if [ "$tag" = "$target" ] || [ "$tag" = "$current" ]; then continue; fi
      for t in "$tag" "${ADDONS[@]/#/$tag-}"; do docker image rm "$IMAGE_REPO:$t" >/dev/null 2>&1 || true; done
    done
