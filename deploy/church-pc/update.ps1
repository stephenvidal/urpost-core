# Brings the add-ons up to date: pulls the newest images and restarts only the ones that changed.
# Run by the "urPost add-ons update" scheduled task (see README.md) or by hand.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
docker compose pull --quiet
docker compose up -d --remove-orphans
docker image prune -f | Out-Null
docker compose ps
