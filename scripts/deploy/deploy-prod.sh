#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/deploy-prod.sh [--dry-run] [--skip-preflight] [--manifest-dir DIR]

Deploys HO AgentOps in production order: API, UI, worker/browser worker.
Runs rollout gates after each release. Requires render-helm.sh inputs.
USAGE
}

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_NAMESPACE="${APP_NAMESPACE:-ho-agentops}"
MANIFEST_DIR="${MANIFEST_DIR:-}"
DRY_RUN="${DRY_RUN:-0}"
SKIP_PREFLIGHT="${SKIP_PREFLIGHT:-0}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --skip-preflight) SKIP_PREFLIGHT=1; shift ;;
    --manifest-dir) MANIFEST_DIR="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

say() { printf '\n==> %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing $1" >&2; exit 1; }; }
rollout() {
  local name="$1"
  kubectl -n "$APP_NAMESPACE" rollout status "deployment/$name" --timeout="${ROLLOUT_TIMEOUT:-5m}"
}
yaml_quote() {
  printf "%s" "$1" | sed "s/'/''/g; 1s/^/'/; \$s/$/'/"
}
make_secret_values() {
  local file="$1"
  : "${AGENTOPS_DB_URL:?set by secret manager or env}"
  : "${AGENTOPS_S3_ACCESS_KEY:?set by secret manager or env}"
  : "${AGENTOPS_S3_SECRET_KEY:?set by secret manager or env}"
  umask 077
  {
    echo "secrets:"
    printf "  AGENTOPS_DB_URL: %s\n" "$(yaml_quote "$AGENTOPS_DB_URL")"
    printf "  AGENTOPS_S3_ACCESS_KEY: %s\n" "$(yaml_quote "$AGENTOPS_S3_ACCESS_KEY")"
    printf "  AGENTOPS_S3_SECRET_KEY: %s\n" "$(yaml_quote "$AGENTOPS_S3_SECRET_KEY")"
    if [ -n "${AGENTOPS_VAULT_KEY:-}" ]; then
      printf "  AGENTOPS_VAULT_KEY: %s\n" "$(yaml_quote "$AGENTOPS_VAULT_KEY")"
    fi
  } > "$file"
}

need kubectl
need helm
SECRET_TMP_DIR="$(mktemp -d)"
if [ -z "$MANIFEST_DIR" ]; then
  MANIFEST_DIR="$(mktemp -d)"
  CLEAN_MANIFEST_DIR=1
else
  CLEAN_MANIFEST_DIR=0
fi
trap 'rm -rf "$SECRET_TMP_DIR"; if [ "${CLEAN_MANIFEST_DIR:-0}" = "1" ]; then rm -rf "$MANIFEST_DIR"; fi' EXIT
API_SECRET_VALUES="$SECRET_TMP_DIR/api-secrets.yaml"
WORKER_SECRET_VALUES="$SECRET_TMP_DIR/worker-secrets.yaml"
make_secret_values "$API_SECRET_VALUES"
make_secret_values "$WORKER_SECRET_VALUES"

if [ "$SKIP_PREFLIGHT" != "1" ]; then
  say "G0-G3 preflight"
  "$ROOT/scripts/deploy/preflight.sh"
fi

say "G4 render manifests"
"$ROOT/scripts/deploy/render-helm.sh" --output "$MANIFEST_DIR"

if [ "$DRY_RUN" = "1" ]; then
  say "Server-side dry run"
  kubectl apply -n "$APP_NAMESPACE" --dry-run=server -f "$MANIFEST_DIR"
  echo "G5 dry-run gate PASS"
  exit 0
fi

say "G5 deploy API"
helm upgrade --install agentops-api "$ROOT/infra/helm/agentops-api" -n "$APP_NAMESPACE" \
  -f "$API_SECRET_VALUES" \
  --atomic --wait --timeout "${HELM_TIMEOUT:-10m}" \
  --set image.repository="${API_IMAGE%:*}" --set image.tag="${API_IMAGE##*:}" --set image.pullPolicy=IfNotPresent \
  --set replicaCount="${API_REPLICAS:-2}" \
  --set ingress.host="$PROD_HOST" --set ingress.className="${INGRESS_CLASS:-nginx}" \
  --set env.AGENTOPS_DEV_AUTH="${AGENTOPS_DEV_AUTH:-0}" \
  --set-string env.AGENTOPS_ENVIRONMENT="${AGENTOPS_ENVIRONMENT:?set to production — preflight G0 requires it}" \
  --set-string env.AGENTOPS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set env.AGENTOPS_TEMPORAL_HOST="$AGENTOPS_TEMPORAL_HOST" \
  --set env.AGENTOPS_KEYCLOAK_ISSUER="$AGENTOPS_KEYCLOAK_ISSUER" \
  --set env.AGENTOPS_KEYCLOAK_JWKS_URL="$AGENTOPS_KEYCLOAK_JWKS_URL" \
  --set env.AGENTOPS_S3_ENDPOINT="$AGENTOPS_S3_ENDPOINT" \
  --set env.AGENTOPS_S3_BUCKET="$AGENTOPS_S3_BUCKET"
rollout agentops-api

# The UI ships IMMEDIATELY after the API, before the workers — 2026-07-27 audit finding.
# API and UI are separate images/Deployments, and the session probe contract changed
# (``data.alive`` removed). An old bundle reads the missing field as falsy and reports a
# HEALTHY session as dead at the portal, so any gap between the two rollouts is a window of
# silent-wrong UI. The workers serve no browser contract, so moving them after the UI costs
# nothing. Open tabs still hold the old bundle (``index.html`` is no-store but a loaded page
# is not reloaded): announce a refresh, or use /_reset, for sessions open across the deploy.
say "G5 deploy UI"
helm upgrade --install agentops-ui "$ROOT/infra/helm/agentops-ui" -n "$APP_NAMESPACE" \
  --atomic --wait --timeout "${HELM_TIMEOUT:-10m}" \
  --set image.repository="${UI_IMAGE%:*}" --set image.tag="${UI_IMAGE##*:}" --set image.pullPolicy=IfNotPresent \
  --set replicaCount="${UI_REPLICAS:-2}" \
  --set ingress.host="$PROD_HOST" --set ingress.className="${INGRESS_CLASS:-nginx}"
rollout agentops-ui

say "G5 deploy worker and browser worker"
helm upgrade --install agentops-worker "$ROOT/infra/helm/agentops-worker" -n "$APP_NAMESPACE" \
  -f "$WORKER_SECRET_VALUES" \
  --atomic --wait --timeout "${HELM_TIMEOUT:-10m}" \
  --set image.repository="${WORKER_IMAGE%:*}" --set image.tag="${WORKER_IMAGE##*:}" --set image.pullPolicy=IfNotPresent \
  --set replicaCount="${WORKER_REPLICAS:-2}" \
  --set browserWorker.replicaCount="${BROWSER_WORKER_REPLICAS:-1}" \
  --set browserWorker.mode="${BROWSER_WORKER_MODE:-real}" \
  --set browserWorker.image.repository="${BROWSER_WORKER_IMAGE%:*}" \
  --set browserWorker.image.tag="${BROWSER_WORKER_IMAGE##*:}" \
  --set browserWorker.image.pullPolicy=IfNotPresent \
  --set env.AGENTOPS_DEV_AUTH="${AGENTOPS_DEV_AUTH:-0}" \
  --set-string env.AGENTOPS_ENVIRONMENT="${AGENTOPS_ENVIRONMENT:?set to production — preflight G0 requires it}" \
  --set-string env.AGENTOPS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set env.AGENTOPS_TEMPORAL_HOST="$AGENTOPS_TEMPORAL_HOST" \
  --set env.AGENTOPS_KEYCLOAK_ISSUER="$AGENTOPS_KEYCLOAK_ISSUER" \
  --set env.AGENTOPS_KEYCLOAK_JWKS_URL="$AGENTOPS_KEYCLOAK_JWKS_URL" \
  --set env.AGENTOPS_S3_ENDPOINT="$AGENTOPS_S3_ENDPOINT" \
  --set env.AGENTOPS_S3_BUCKET="$AGENTOPS_S3_BUCKET"
rollout agentops-worker
rollout agentops-worker-browser

say "G6 smoke"
"$ROOT/scripts/deploy/smoke-prod.sh"
