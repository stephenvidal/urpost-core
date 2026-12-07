#!/usr/bin/env bash
# Deploys urPost Core on the VPS (docs/DEPLOY.md). Nothing is built here: it pulls the image CI built and tested.
# One script, two stacks (AUTODEPLOY_STACK):
#
#   staging     /opt/urpost-core-staging, Compose project urpost-core-staging, Test channels only. Deploys the newest
#               commit CI marked good (branch `deploy`). Once it has run that commit healthy for AUTODEPLOY_PROVE_MIN
#               minutes (30) with no restarts and the smoke check passes, it writes autodeploy/proven.
#   production  /opt/urpost-core, Compose project urpost-core. When staging is installed on this host it deploys only
#               what staging proved (or what a person promoted by hand); without staging it follows `deploy` as before.
#
#   /opt/urpost-core/bin/autodeploy                  # production: deploy if there's something new and it's quiet
#   AUTODEPLOY_STACK=staging /opt/urpost-core/bin/autodeploy
#   /opt/urpost-core/bin/autodeploy promote <commit> # production: deploy this commit next, proven or not
#   /opt/urpost-core/bin/autodeploy status           # what each stack runs and what waits
#   touch <root>/autodeploy/paused                   # stop deploying that stack (e.g. before a rehearsal); rm to resume
#
# Never deploys while a broadcast is on air or starts within AUTODEPLOY_QUIET_MIN minutes on production core or (when
# it runs on this host) the old hub; staging also waits for its own broadcasts. Backs up the database first, pulls,
# switches, checks health and the smoke check (the app answers with the commit it was switched to), and rolls back on
# its own if either fails. A commit that failed is never retried; the next one is. It only ever touches its own
# Compose project and the ghcr.io/stephenvidal/urpost-core:<commit> images (and <commit>-<add-on> for the add-ons).
set -euo pipefail

STACK=${AUTODEPLOY_STACK:-production}
PROD_ROOT=${URPOST_CORE_ROOT:-/opt/urpost-core}
STAGING_ROOT=${URPOST_CORE_STAGING_ROOT:-/opt/urpost-core-staging}
PROD_PROJECT=urpost-core
STAGING_PROJECT=urpost-core-staging
case "$STACK" in
  production) ROOT=$PROD_ROOT; PROJECT=$PROD_PROJECT; OTHER_ROOT=$STAGING_ROOT; DEFAULT_PORT=8291 ;;
  staging)    ROOT=$STAGING_ROOT; PROJECT=$STAGING_PROJECT; OTHER_ROOT=$PROD_ROOT; DEFAULT_PORT=8292 ;;
  *) echo "AUTODEPLOY_STACK must be production or staging" >&2; exit 2 ;;
esac
SRC=$ROOT/src
ENVF=$ROOT/private.env
STATE=$ROOT/autodeploy
HUB_VIEWER=${AUTODEPLOY_HUB_VIEWER:-/opt/urpost-hub/bin/viewer-api}   # read-only; optional
HUB_PROJECT=${AUTODEPLOY_HUB_PROJECT:-urpost-hub-staging}   # the hub's Compose project on this host
QUIET_MIN=${AUTODEPLOY_QUIET_MIN:-120}
PROVE_MIN=${AUTODEPLOY_PROVE_MIN:-30}      # staging: healthy this long before production may take the commit
PROMOTE=${AUTODEPLOY_PROMOTE:-auto}        # production: auto (take what staging proved) or manual (only `promote`)
REQUIRE_STAGING=${AUTODEPLOY_REQUIRE_STAGING:-auto}   # production: auto = when staging is installed here; false = never
IMAGE_REPO=${URPOST_CORE_IMAGE_REPO:-ghcr.io/stephenvidal/urpost-core}
KEEP_IMAGES=${AUTODEPLOY_KEEP_IMAGES:-3}   # each commit is ~1 GB of images (shared by both stacks)
ADDONS=(transcripts drafts clips cinematic)   # included add-ons; CI pushes each as <commit>-<name>
HOST_LOCK=${AUTODEPLOY_HOST_LOCK:-/run/lock/urpost-core-autodeploy.lock}   # one stack switches at a time
WAIT_HEALTHY=${AUTODEPLOY_WAIT_HEALTHY:-36}   # tries, 5 s apart
envval() { sed -n "s|^$1=||p" "$2" 2>/dev/null | tail -n1; }
PORT=$(envval URPOST_CORE_PORT "$ENVF"); PORT=${PORT:-$DEFAULT_PORT}

log() { echo "$(date -u +%FT%TZ) [$STACK] $*"; }
status() { printf '{"at":"%s","commit":"%s","result":"%s"}\n' "$(date -u +%FT%TZ)" "$1" "$2" > "$STATE/last.json"; }
compose() { docker compose -p "$PROJECT" --env-file "$ENVF" -f "$SRC/compose.yaml" "$@"; }
running_of() { envval URPOST_IMAGE "$1/private.env" | sed -n "s|^$IMAGE_REPO:||p"; }
staging_here() { [ -f "$STAGING_ROOT/private.env" ]; }

if [ "${1:-}" = status ]; then
  for r in "$PROD_ROOT" "$STAGING_ROOT"; do
    [ -f "$r/private.env" ] || continue
    echo "$r: running $(running_of "$r")"
    for f in last.json proven promote paused yielded; do [ -e "$r/autodeploy/$f" ] && echo "  $f: $(cat "$r/autodeploy/$f" 2>/dev/null)"; done
  done
  exit 0
fi
if [ "${1:-}" = promote ]; then
  [ "$STACK" = production ] || { echo "promote is for production" >&2; exit 2; }
  c=${2:?usage: autodeploy promote <commit>}
  git -C "$SRC" fetch -q origin main
  c=$(git -C "$SRC" rev-parse --verify -q "$c^{commit}") || { echo "unknown commit" >&2; exit 2; }
  git -C "$SRC" merge-base --is-ancestor "$c" origin/main || { echo "$c isn't on main" >&2; exit 2; }
  mkdir -p "$STATE"; chmod 700 "$STATE"; echo "$c" > "$STATE/promote"; rm -f "$STATE/failed-$c"
  echo "production takes $c at its next quiet tick"; exit 0
fi

mkdir -p "$STATE"
chmod 700 "$STATE"
mkdir -p "$(dirname "$HOST_LOCK")"
exec 9>"$HOST_LOCK"
flock -n 9 || exit 0
if [ -e "$STATE/paused" ]; then log "paused ($STATE/paused exists)"; exit 0; fi
[ -f "$ENVF" ] || { log "missing $ENVF; see docs/DEPLOY.md"; exit 1; }

git -C "$SRC" fetch -q origin main
if ! git -C "$SRC" fetch -q origin deploy 2>/dev/null; then log "no deploy branch yet (CI makes it)"; exit 0; fi
current=$(running_of "$ROOT")

# Quiet means nothing on air and nothing starting within QUIET_MIN minutes. Fails closed: if it can't be
# asked, it isn't quiet. (An app that isn't running yet has nothing on air.)
core_of() { docker ps -q --filter "label=com.docker.compose.project=$1" --filter "label=com.docker.compose.service=core" | head -n1; }
core_quiet() {   # $1: Compose project
  local c why
  c=$(core_of "$1")
  [ -z "$c" ] && return 0
  if why=$(docker exec "$c" python -m urpostcore.healthcheck quiet --minutes "$QUIET_MIN" 2>&1); then return 0; fi
  log "$1: ${why:-could not be asked}"; return 1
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
# Production waits for itself and the hub. Staging also waits for production: its pulls and restarts must never
# compete with a church service for the CPU. A staging rehearsal never holds production back.
quiet() {
  core_quiet "$PROD_PROJECT" && hub_quiet || return 1
  [ "$STACK" = staging ] && { core_quiet "$STAGING_PROJECT" || return 1; }
  return 0
}

healthy() {
  local i h
  for i in $(seq 1 "$WAIT_HEALTHY"); do
    h=$(docker inspect -f '{{.State.Health.Status}}' "$PROJECT-core-1" 2>/dev/null || true)
    if [ "$h" = healthy ] && curl -fsS --max-time 5 "http://127.0.0.1:$PORT/api/setup/status" >/dev/null; then return 0; fi
    sleep 5
  done
  return 1
}

# The smoke check: the app answers with the commit it was switched to, the page loads, the database opens with every
# table the code expects, and core hasn't restarted since it started. $1: the commit.
smoke() {
  local h c
  h=$(curl -fsS --max-time 5 "http://127.0.0.1:$PORT/api/health") || { log "smoke: /api/health didn't answer"; return 1; }
  printf '%s' "$h" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get("ok") and d.get("build")==sys.argv[1] else "smoke: the app reports build " + str(d.get("build")))' "$1" || return 1
  curl -fsS --max-time 5 -o /dev/null "http://127.0.0.1:$PORT/" || { log "smoke: the page didn't load"; return 1; }
  c=$(core_of "$PROJECT"); [ -n "$c" ] || { log "smoke: no core container"; return 1; }
  docker exec "$c" python -m urpostcore.healthcheck smoke >/dev/null || { log "smoke: the database check failed"; return 1; }
  [ "$(docker inspect -f '{{.RestartCount}}' "$c" 2>/dev/null || echo x)" = 0 ] || { log "smoke: core has restarted"; return 1; }
}

# Staging only: the commit it runs becomes `proven` once it has been healthy for PROVE_MIN minutes.
prove() {
  [ "$STACK" = staging ] && [ -n "$current" ] || return 0
  [ "$(cat "$STATE/proven" 2>/dev/null)" = "$current" ] && return 0
  local since; since=$(cat "$STATE/since-$current" 2>/dev/null) || return 0
  [ $(( $(date +%s) - since )) -ge $(( PROVE_MIN * 60 )) ] || return 0
  if smoke "$current"; then
    echo "$current" > "$STATE/proven.tmp" && mv "$STATE/proven.tmp" "$STATE/proven"
    log "proven $current (healthy on staging for ${PROVE_MIN}+ min); production may take it"
  else
    log "$current is not proven yet"
  fi
}

set_image() {
  if grep -q '^URPOST_IMAGE=' "$ENVF"; then sed -i "s|^URPOST_IMAGE=.*|URPOST_IMAGE=$1|" "$ENVF"; else echo "URPOST_IMAGE=$1" >> "$ENVF"; fi
  compose config >/dev/null
}

# On a one-CPU host staging steps aside while production is busy (on air, starting within QUIET_MIN minutes, or a
# streambox feed coming in): its containers are stopped and started again once production is quiet. The time it was
# stopped doesn't count towards proving a commit. AUTODEPLOY_STAGING_YIELD=false keeps it running (a bigger host).
if [ "$STACK" = staging ] && [ "${AUTODEPLOY_STAGING_YIELD:-true}" = true ]; then
  if ! { core_quiet "$PROD_PROJECT" && hub_quiet; }; then
    if [ -n "$(docker ps -q --filter "label=com.docker.compose.project=$STAGING_PROJECT")" ]; then
      compose stop; touch "$STATE/yielded"; log "production is busy; staging stopped until it is quiet"
    fi
    exit 0
  elif [ -e "$STATE/yielded" ]; then
    compose start; rm -f "$STATE/yielded"
    [ -n "$current" ] && [ -e "$STATE/since-$current" ] && date +%s > "$STATE/since-$current"
    log "production is quiet; staging started again"
  fi
fi

prove

# What to deploy. Staging follows `deploy`. Production takes a hand promotion first, else what staging proved, else
# (no staging on this host) `deploy` as before.
manual=
if [ "$STACK" = staging ]; then
  target=$(git -C "$SRC" rev-parse origin/deploy)
elif [ -s "$STATE/promote" ]; then
  target=$(cat "$STATE/promote"); manual=1
elif [ "$REQUIRE_STAGING" != false ] && staging_here; then
  [ "$PROMOTE" = manual ] && exit 0
  target=$(cat "$STAGING_ROOT/autodeploy/proven" 2>/dev/null) || exit 0
  [ -n "$target" ] || exit 0
else
  target=$(git -C "$SRC" rev-parse origin/deploy)
fi
if [ "$target" = "$current" ]; then [ -n "$manual" ] && rm -f "$STATE/promote"; exit 0; fi
if [ -e "$STATE/failed-$target" ]; then exit 0; fi
if ! git -C "$SRC" merge-base --is-ancestor "$target" origin/main; then
  log "refusing: $target isn't on main"; exit 1
fi
# Production never steps back by itself (an older proven commit); a hand promotion may.
if [ "$STACK" = production ] && [ -z "$manual" ] && [ -n "$current" ] && git -C "$SRC" cat-file -e "$current^{commit}" 2>/dev/null \
   && ! git -C "$SRC" merge-base --is-ancestor "$current" "$target"; then
  log "staging proved $target, which is older than $current; staying"; exit 0
fi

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

if healthy && smoke "$target"; then
  status "$target" deployed
  date +%s > "$STATE/since-$target"
  [ -n "$manual" ] && rm -f "$STATE/promote"
  log "deployed $target"
else
  log "the app isn't healthy on $target; rolling back to ${current:-nothing}"
  touch "$STATE/failed-$target"
  [ -n "$manual" ] && rm -f "$STATE/promote"
  install -m 600 "$STATE/private.env.before-$target" "$ENVF"
  # The previous commit's compose.yaml too: it names the services (and add-on images) that image came with.
  if [ -n "$current" ]; then git -C "$SRC" checkout -q --detach "$current" 2>/dev/null || true; compose up -d --remove-orphans; if healthy; then status "$target" rolled-back; else status "$target" rollback-unhealthy; fi
  else compose down; status "$target" failed-first-deploy; fi
  exit 1
fi

# Keep the newest few <registry>/urpost-core:<commit> images and their add-ons (the running one and its predecessor
# are always among them); remove only those exact tags, never a prune.
# The other stack's image is shared, so it is never removed either.
other=$(running_of "$OTHER_ROOT" 2>/dev/null || true)
docker images "$IMAGE_REPO" --format '{{.Tag}}' | { grep -E '^[0-9a-f]{40}$' || true; } | tail -n "+$((KEEP_IMAGES + 1))" \
  | while read -r tag; do
      if [ "$tag" = "$target" ] || [ "$tag" = "$current" ] || [ "$tag" = "$other" ]; then continue; fi
      for t in "$tag" "${ADDONS[@]/#/$tag-}"; do docker image rm "$IMAGE_REPO:$t" >/dev/null 2>&1 || true; done
    done
