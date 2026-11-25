#!/usr/bin/env bash
# CI helper: builds one image with the build cache kept in GHCR, so layers that did not change keep the same digest
# from commit to commit and the VPS only pulls what is new. Needs `docker login ghcr.io` and a buildx builder with the
# docker-container driver (see the image job in .github/workflows/ci.yml).
#
#   ci-build.sh load <name> <context> [dockerfile]        build into the local Docker as urpost-core:ci[-<name>]
#   ci-build.sh push <name> <context> [dockerfile] <tag>…  build again (every layer cached) and push those tags
#
# <name> is "core" for the production image, or the add-on's name. Pushing builds straight from the cache blobs, so the
# pushed layers are exactly the ones in the cache.
set -euo pipefail
mode=$1 name=$2 context=$3
shift 3
file=()
if [ "${1:-}" ] && [ -f "$1" ]; then file=(-f "$1"); shift; fi
repo="ghcr.io/${GITHUB_REPOSITORY_OWNER,,}/urpost-core"
cache="$repo:buildcache-$name"
common=(--build-arg "GIT_SHA=${GITHUB_SHA:-dev}" --provenance=false --sbom=false --cache-from "type=registry,ref=$cache" "${file[@]}")
case "$mode" in
  load)
    local_tag=urpost-core:ci; [ "$name" = core ] || local_tag=urpost-core:ci-$name
    docker buildx build "${common[@]}" \
      --cache-to "type=registry,ref=$cache,mode=max,image-manifest=true,oci-mediatypes=true" \
      --load -t "$local_tag" "$context"
    ;;
  push)
    tags=()
    for t in "$@"; do tags+=(-t "$repo:$t"); done
    docker buildx build "${common[@]}" --push "${tags[@]}" "$context"
    ;;
  *) echo "usage: $0 load|push <name> <context> [dockerfile] [tags…]" >&2; exit 2 ;;
esac
