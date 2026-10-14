#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/rollback-prod.sh [--dry-run] [--revision-api N] [--revision-worker N] [--revision-ui N]

Rolls back HO AgentOps Helm releases. Without explicit revisions, Helm rolls
back each release to the previous revision. Run smoke-prod.sh after rollback.
USAGE
}

APP_NAMESPACE="${APP_NAMESPACE:-ho-agentops}"
DRY_RUN="${DRY_RUN:-0}"
REVISION_API=""
REVISION_WORKER=""
REVISION_UI=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --revision-api) REVISION_API="$2"; shift 2 ;;
    --revision-worker) REVISION_WORKER="$2"; shift 2 ;;
    --revision-ui) REVISION_UI="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

command -v helm >/dev/null || { echo "Missing helm" >&2; exit 1; }
command -v kubectl >/dev/null || { echo "Missing kubectl" >&2; exit 1; }

rollback_one() {
  local release="$1" revision="$2"
  echo "==> Rollback $release ${revision:+to revision $revision}"
  helm history "$release" -n "$APP_NAMESPACE" --max 5
  if [ "$DRY_RUN" = "1" ]; then
    echo "DRY_RUN=1: would run helm rollback $release ${revision:-<previous>}"
    return
  fi
  if [ -n "$revision" ]; then
    helm rollback "$release" "$revision" -n "$APP_NAMESPACE" --wait --timeout "${HELM_TIMEOUT:-10m}"
  else
    helm rollback "$release" -n "$APP_NAMESPACE" --wait --timeout "${HELM_TIMEOUT:-10m}"
  fi
}

echo "G9 rollback gate: confirm database/object-store rollback plan before running this script."
rollback_one agentops-ui "$REVISION_UI"
rollback_one agentops-worker "$REVISION_WORKER"
rollback_one agentops-api "$REVISION_API"

if [ "$DRY_RUN" != "1" ]; then
  kubectl -n "$APP_NAMESPACE" rollout status deployment/agentops-api --timeout=5m
  kubectl -n "$APP_NAMESPACE" rollout status deployment/agentops-worker --timeout=5m
  kubectl -n "$APP_NAMESPACE" rollout status deployment/agentops-ui --timeout=5m
  echo "Rollback complete. Run scripts/deploy/smoke-prod.sh before handoff."
fi
