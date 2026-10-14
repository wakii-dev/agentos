#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/render-helm.sh [--output DIR]

Renders HO AgentOps Helm manifests with production env-driven overrides.
Secret values are replaced with placeholders so rendered manifests can be
reviewed without exposing production credentials.

Required env: APP_NAMESPACE, PROD_HOST, API_IMAGE, UI_IMAGE, WORKER_IMAGE,
  BROWSER_WORKER_IMAGE, AGENTOPS_DB_URL, AGENTOPS_TEMPORAL_HOST,
  AGENTOPS_KEYCLOAK_ISSUER, AGENTOPS_KEYCLOAK_JWKS_URL,
  AGENTOPS_S3_ENDPOINT, AGENTOPS_S3_BUCKET.
Optional env: OUTPUT_DIR, INGRESS_CLASS, API_REPLICAS, UI_REPLICAS,
  WORKER_REPLICAS, BROWSER_WORKER_REPLICAS, BROWSER_WORKER_MODE.
USAGE
}

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_NAMESPACE="${APP_NAMESPACE:-ho-agentops}"
OUTPUT_DIR="${OUTPUT_DIR:-${TMPDIR:-/tmp}/agentops-rendered}"
INGRESS_CLASS="${INGRESS_CLASS:-nginx}"
API_REPLICAS="${API_REPLICAS:-2}"
UI_REPLICAS="${UI_REPLICAS:-2}"
WORKER_REPLICAS="${WORKER_REPLICAS:-2}"
BROWSER_WORKER_REPLICAS="${BROWSER_WORKER_REPLICAS:-1}"
BROWSER_WORKER_MODE="${BROWSER_WORKER_MODE:-real}"
AGENTOPS_DEV_AUTH="${AGENTOPS_DEV_AUTH:-0}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --output) OUTPUT_DIR="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

need_env() { [ -n "${!1:-}" ] || { echo "Missing required env: $1" >&2; exit 1; }; }
split_image_repo() { printf '%s' "${1%:*}"; }
split_image_tag() { printf '%s' "${1##*:}"; }
render_chart() {
  local release="$1" chart="$2" output="$3"; shift 3
  helm template "$release" "$chart" -n "$APP_NAMESPACE" "$@" > "$output"
  echo "Rendered $output"
}

for var in PROD_HOST API_IMAGE UI_IMAGE WORKER_IMAGE BROWSER_WORKER_IMAGE \
  AGENTOPS_DB_URL AGENTOPS_TEMPORAL_HOST AGENTOPS_KEYCLOAK_ISSUER \
  AGENTOPS_KEYCLOAK_JWKS_URL AGENTOPS_S3_ENDPOINT AGENTOPS_S3_BUCKET \
  AGENTOPS_ENVIRONMENT; do
  need_env "$var"
done
[ "$AGENTOPS_DEV_AUTH" = "0" ] || { echo "AGENTOPS_DEV_AUTH must be 0" >&2; exit 1; }
command -v helm >/dev/null || { echo "Missing helm" >&2; exit 1; }

mkdir -p "$OUTPUT_DIR"

render_chart agentops-api "$ROOT/infra/helm/agentops-api" "$OUTPUT_DIR/agentops-api.yaml" \
  --set replicaCount="$API_REPLICAS" \
  --set image.repository="$(split_image_repo "$API_IMAGE")" \
  --set image.tag="$(split_image_tag "$API_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set ingress.host="$PROD_HOST" \
  --set ingress.className="$INGRESS_CLASS" \
  --set-string env.AGENTOPS_CORS_ALLOWED_ORIGINS="https://$PROD_HOST" \
  --set env.AGENTOPS_DEV_AUTH="$AGENTOPS_DEV_AUTH" \
  --set-string env.AGENTOPS_ENVIRONMENT="$AGENTOPS_ENVIRONMENT" \
  --set-string env.AGENTOPS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set env.AGENTOPS_TEMPORAL_HOST="$AGENTOPS_TEMPORAL_HOST" \
  --set env.AGENTOPS_KEYCLOAK_ISSUER="$AGENTOPS_KEYCLOAK_ISSUER" \
  --set env.AGENTOPS_KEYCLOAK_JWKS_URL="$AGENTOPS_KEYCLOAK_JWKS_URL" \
  --set env.AGENTOPS_S3_ENDPOINT="$AGENTOPS_S3_ENDPOINT" \
  --set env.AGENTOPS_S3_BUCKET="$AGENTOPS_S3_BUCKET" \
  --set-string secrets.AGENTOPS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOPS_S3_ACCESS_KEY='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOPS_S3_SECRET_KEY='__SET_BY_SECRET_MANAGER__'

render_chart agentops-worker "$ROOT/infra/helm/agentops-worker" "$OUTPUT_DIR/agentops-worker.yaml" \
  --set replicaCount="$WORKER_REPLICAS" \
  --set image.repository="$(split_image_repo "$WORKER_IMAGE")" \
  --set image.tag="$(split_image_tag "$WORKER_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set browserWorker.replicaCount="$BROWSER_WORKER_REPLICAS" \
  --set browserWorker.mode="$BROWSER_WORKER_MODE" \
  --set browserWorker.image.repository="$(split_image_repo "$BROWSER_WORKER_IMAGE")" \
  --set browserWorker.image.tag="$(split_image_tag "$BROWSER_WORKER_IMAGE")" \
  --set browserWorker.image.pullPolicy=IfNotPresent \
  --set env.AGENTOPS_DEV_AUTH="$AGENTOPS_DEV_AUTH" \
  --set-string env.AGENTOPS_ENVIRONMENT="$AGENTOPS_ENVIRONMENT" \
  --set-string env.AGENTOPS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set env.AGENTOPS_TEMPORAL_HOST="$AGENTOPS_TEMPORAL_HOST" \
  --set env.AGENTOPS_KEYCLOAK_ISSUER="$AGENTOPS_KEYCLOAK_ISSUER" \
  --set env.AGENTOPS_KEYCLOAK_JWKS_URL="$AGENTOPS_KEYCLOAK_JWKS_URL" \
  --set env.AGENTOPS_S3_ENDPOINT="$AGENTOPS_S3_ENDPOINT" \
  --set env.AGENTOPS_S3_BUCKET="$AGENTOPS_S3_BUCKET" \
  --set-string secrets.AGENTOPS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOPS_S3_ACCESS_KEY='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOPS_S3_SECRET_KEY='__SET_BY_SECRET_MANAGER__'

render_chart agentops-ui "$ROOT/infra/helm/agentops-ui" "$OUTPUT_DIR/agentops-ui.yaml" \
  --set replicaCount="$UI_REPLICAS" \
  --set image.repository="$(split_image_repo "$UI_IMAGE")" \
  --set image.tag="$(split_image_tag "$UI_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set ingress.host="$PROD_HOST" \
  --set ingress.className="$INGRESS_CLASS"

if grep -R "pullPolicy: Never\|:dev\|:latest\|agentops.test\|agentops:agentops\|minioadmin12345" "$OUTPUT_DIR" >/dev/null; then
  echo "Rendered manifests contain unsafe development defaults" >&2
  exit 1
fi

# Phase 4A gate: reject SQLite paths in AGENTOPS_DB_URL for production manifests
if grep -R "sqlite:\|sqlite3:" "$OUTPUT_DIR" | grep -i "AGENTOPS_DB_URL" >/dev/null 2>&1; then
  echo "FAIL: Rendered prod manifests contain sqlite in AGENTOPS_DB_URL — production must use postgresql://" >&2
  exit 1
fi

echo "G4 render gate PASS: manifests are in $OUTPUT_DIR"
