#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/render-helm.sh [--output DIR]

Renders HO AgentOS Helm manifests with production env-driven overrides.
Secret values are replaced with placeholders so rendered manifests can be
reviewed without exposing production credentials.

Required env: APP_NAMESPACE, PROD_HOST, API_IMAGE, UI_IMAGE, WORKER_IMAGE,
  BROWSER_WORKER_IMAGE, AGENTOS_DB_URL, AGENTOS_TEMPORAL_HOST,
  AGENTOS_KEYCLOAK_ISSUER, AGENTOS_KEYCLOAK_JWKS_URL,
  AGENTOS_S3_ENDPOINT, AGENTOS_S3_BUCKET.
Optional env: OUTPUT_DIR, INGRESS_CLASS, API_REPLICAS, UI_REPLICAS,
  WORKER_REPLICAS, BROWSER_WORKER_REPLICAS, BROWSER_WORKER_MODE.
USAGE
}

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_NAMESPACE="${APP_NAMESPACE:-ho-agentos}"
OUTPUT_DIR="${OUTPUT_DIR:-${TMPDIR:-/tmp}/agentos-rendered}"
INGRESS_CLASS="${INGRESS_CLASS:-nginx}"
API_REPLICAS="${API_REPLICAS:-2}"
UI_REPLICAS="${UI_REPLICAS:-2}"
WORKER_REPLICAS="${WORKER_REPLICAS:-2}"
BROWSER_WORKER_REPLICAS="${BROWSER_WORKER_REPLICAS:-1}"
BROWSER_WORKER_MODE="${BROWSER_WORKER_MODE:-real}"
AGENTOS_DEV_AUTH="${AGENTOS_DEV_AUTH:-0}"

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
  AGENTOS_DB_URL AGENTOS_TEMPORAL_HOST AGENTOS_KEYCLOAK_ISSUER \
  AGENTOS_KEYCLOAK_JWKS_URL AGENTOS_S3_ENDPOINT AGENTOS_S3_BUCKET \
  AGENTOS_ENVIRONMENT; do
  need_env "$var"
done
[ "$AGENTOS_DEV_AUTH" = "0" ] || { echo "AGENTOS_DEV_AUTH must be 0" >&2; exit 1; }
command -v helm >/dev/null || { echo "Missing helm" >&2; exit 1; }

mkdir -p "$OUTPUT_DIR"

render_chart agentos-api "$ROOT/infra/helm/agentos-api" "$OUTPUT_DIR/agentos-api.yaml" \
  --set replicaCount="$API_REPLICAS" \
  --set image.repository="$(split_image_repo "$API_IMAGE")" \
  --set image.tag="$(split_image_tag "$API_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set ingress.host="$PROD_HOST" \
  --set ingress.className="$INGRESS_CLASS" \
  --set-string env.AGENTOS_CORS_ALLOWED_ORIGINS="https://$PROD_HOST" \
  --set env.AGENTOS_DEV_AUTH="$AGENTOS_DEV_AUTH" \
  --set-string env.AGENTOS_ENVIRONMENT="$AGENTOS_ENVIRONMENT" \
  --set-string env.AGENTOS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set env.AGENTOS_TEMPORAL_HOST="$AGENTOS_TEMPORAL_HOST" \
  --set env.AGENTOS_KEYCLOAK_ISSUER="$AGENTOS_KEYCLOAK_ISSUER" \
  --set env.AGENTOS_KEYCLOAK_JWKS_URL="$AGENTOS_KEYCLOAK_JWKS_URL" \
  --set env.AGENTOS_S3_ENDPOINT="$AGENTOS_S3_ENDPOINT" \
  --set env.AGENTOS_S3_BUCKET="$AGENTOS_S3_BUCKET" \
  --set-string secrets.AGENTOS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_ACCESS_KEY='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_SECRET_KEY='__SET_BY_SECRET_MANAGER__'

render_chart agentos-worker "$ROOT/infra/helm/agentos-worker" "$OUTPUT_DIR/agentos-worker.yaml" \
  --set replicaCount="$WORKER_REPLICAS" \
  --set image.repository="$(split_image_repo "$WORKER_IMAGE")" \
  --set image.tag="$(split_image_tag "$WORKER_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set browserWorker.replicaCount="$BROWSER_WORKER_REPLICAS" \
  --set browserWorker.mode="$BROWSER_WORKER_MODE" \
  --set browserWorker.image.repository="$(split_image_repo "$BROWSER_WORKER_IMAGE")" \
  --set browserWorker.image.tag="$(split_image_tag "$BROWSER_WORKER_IMAGE")" \
  --set browserWorker.image.pullPolicy=IfNotPresent \
  --set env.AGENTOS_DEV_AUTH="$AGENTOS_DEV_AUTH" \
  --set-string env.AGENTOS_ENVIRONMENT="$AGENTOS_ENVIRONMENT" \
  --set-string env.AGENTOS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set env.AGENTOS_TEMPORAL_HOST="$AGENTOS_TEMPORAL_HOST" \
  --set env.AGENTOS_KEYCLOAK_ISSUER="$AGENTOS_KEYCLOAK_ISSUER" \
  --set env.AGENTOS_KEYCLOAK_JWKS_URL="$AGENTOS_KEYCLOAK_JWKS_URL" \
  --set env.AGENTOS_S3_ENDPOINT="$AGENTOS_S3_ENDPOINT" \
  --set env.AGENTOS_S3_BUCKET="$AGENTOS_S3_BUCKET" \
  --set-string secrets.AGENTOS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_ACCESS_KEY='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_SECRET_KEY='__SET_BY_SECRET_MANAGER__'

render_chart agentos-ui "$ROOT/infra/helm/agentos-ui" "$OUTPUT_DIR/agentos-ui.yaml" \
  --set replicaCount="$UI_REPLICAS" \
  --set image.repository="$(split_image_repo "$UI_IMAGE")" \
  --set image.tag="$(split_image_tag "$UI_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set ingress.host="$PROD_HOST" \
  --set ingress.className="$INGRESS_CLASS"

if grep -R "pullPolicy: Never\|:dev\|:latest\|agentops.test\|agentos:agentos\|minioadmin12345" "$OUTPUT_DIR" >/dev/null; then
  echo "Rendered manifests contain unsafe development defaults" >&2
  exit 1
fi

# Phase 4A gate: reject SQLite paths in AGENTOS_DB_URL for production manifests
if grep -R "sqlite:\|sqlite3:" "$OUTPUT_DIR" | grep -i "AGENTOS_DB_URL" >/dev/null 2>&1; then
  echo "FAIL: Rendered prod manifests contain sqlite in AGENTOS_DB_URL — production must use postgresql://" >&2
  exit 1
fi

echo "G4 render gate PASS: manifests are in $OUTPUT_DIR"
