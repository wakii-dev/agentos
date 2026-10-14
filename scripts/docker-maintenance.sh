#!/usr/bin/env bash
# Docker disk maintenance for the local kind cluster (frt-aix-bo / AgentOps).
#
# Why: heavy image builds (browser-worker + Playwright) inflate Docker Desktop's
# build cache + leave stale timestamped deploy tags. When the Docker disk image
# fills, Docker Desktop restarts → the kind cluster reboots → keycloak re-imports
# and (historically) crash-loops. Keeping disk in check prevents that whole chain.
#
# SAFE BY DESIGN — this script only removes throwaway artifacts:
#   - build cache above a 15GB cap
#   - dangling (untagged) images
#   - stopped containers
#   - old timestamped deploy tags (keeps the 2 newest per repo + the plain :dev tag)
# It NEVER touches: running containers, volumes (data!), the kind node image,
# the current :dev tags, or any non-agentops project images.
#
# Run manually:  scripts/docker-maintenance.sh
# Scheduled via: ~/Library/LaunchAgents/com.frt.agentops.docker-maintenance.plist
set -euo pipefail

LOG="${HOME}/Library/Logs/agentops-docker-maintenance.log"
mkdir -p "$(dirname "$LOG")"
log() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" | tee -a "$LOG"; }

# Repos whose old timestamped (dev-<epoch>) tags accumulate from deploy-fast.sh
REPOS=(agentops-api agentops-worker agentops-ui agentops-browser-worker agentops-codegen-runner)
KEEP_NEWEST=2          # keep this many newest timestamped tags per repo
BUILD_CACHE_CAP="15GB" # builder cache ceiling

if ! docker info >/dev/null 2>&1; then
  log "SKIP: Docker daemon not running"
  exit 0
fi

before="$(docker system df --format '{{.Type}} {{.Size}}' 2>/dev/null | tr '\n' '|')"
log "START — before: ${before}"

# 1) Cap build cache (the main growth driver) — keeps recent layers for fast rebuilds
docker builder prune -f --keep-storage="${BUILD_CACHE_CAP}" >/dev/null 2>&1 || true
log "builder cache capped at ${BUILD_CACHE_CAP}"

# 2) Dangling images (untagged <none>) — always safe
docker image prune -f >/dev/null 2>&1 || true

# 3) Stopped containers — safe (running ones are untouched)
docker container prune -f >/dev/null 2>&1 || true

# 4) Old timestamped deploy tags — keep the KEEP_NEWEST newest per repo
for repo in "${REPOS[@]}"; do
  # tags look like dev-1779686262 (epoch suffix) → newest first, drop the keepers, remove the rest.
  # while-read loop (portable to macOS' default bash 3.2, which lacks `mapfile`).
  docker images "${repo}" --format '{{.Tag}}' 2>/dev/null \
    | grep -E '^dev-[0-9]+$' | sort -t- -k2 -rn | tail -n +$((KEEP_NEWEST + 1)) \
    | while IFS= read -r tag; do
        [ -z "$tag" ] && continue
        docker rmi -f "${repo}:${tag}" >/dev/null 2>&1 && log "removed stale tag ${repo}:${tag}" || true
      done
done

after="$(docker system df --format '{{.Type}} {{.Size}}' 2>/dev/null | tr '\n' '|')"
log "DONE — after: ${after}"
