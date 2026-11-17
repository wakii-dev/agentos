#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/render-helm.sh [--output DIR]

Renders the AgentOS v3 Helm charts (api, worker, ui-v2, bff, edge-gateway,
public-route)
with production env-driven overrides, then runs the G4 unsafe-default scan.
Secret values are replaced with placeholders so rendered manifests can be
reviewed without exposing production credentials.

Required env: PROD_HOST, API_IMAGE, UI_IMAGE, WORKER_IMAGE,
  BROWSER_WORKER_IMAGE, BFF_IMAGE, EDGE_GATEWAY_IMAGE, AGENTOS_DB_URL,
  AGENTOS_TEMPORAL_HOST, AGENTOS_KEYCLOAK_ISSUER, AGENTOS_KEYCLOAK_JWKS_URL,
  AGENTOS_S3_ENDPOINT, AGENTOS_S3_EXTERNAL_URL, AGENTOS_S3_BUCKET,
  AGENTOS_ENVIRONMENT.
  AGENTOS_S3_EXTERNAL_URL is the browser-reachable object-store URL; its host
  also becomes the presigned-download ingress host (one value, one name).
Optional env: APP_NAMESPACE, OUTPUT_DIR, INGRESS_CLASS, API_REPLICAS,
  UI_REPLICAS, WORKER_REPLICAS, BROWSER_WORKER_REPLICAS, BROWSER_WORKER_MODE,
  BFF_REPLICAS, EDGE_GATEWAY_REPLICAS, PUBLIC_ROUTE_GATEWAY_REF, TRUST_PROXY_HOPS.
  PUBLIC_ROUTE_GATEWAY_REF (<namespace>/<name>): bind the public VirtualService to a
  Gateway DevOps owns instead of rendering one (spec prod-istio-routing OQ-3).
  TRUST_PROXY_HOPS (0..99): trusted proxies in front of api + BFF (Cloudflare → ALB →
  Envoy, measured per env; spec prod-istio-routing T-3 / OQ-5). Unset ⇒ not rendered.

G4 fails (exit 1) when any rendered, non-comment line still carries a
local/dev default: an image with pullPolicy Never or a :dev/:latest tag, a
*.test / *.localhost / localhost / loopback / host.docker.internal host, or a
known demo credential. Chart defaults are kind-shaped on purpose, so every
host-bearing key must be overridden here.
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
BFF_REPLICAS="${BFF_REPLICAS:-2}"
EDGE_GATEWAY_REPLICAS="${EDGE_GATEWAY_REPLICAS:-2}"
AGENTOS_DEV_AUTH="${AGENTOS_DEV_AUTH:-0}"
PUBLIC_ROUTE_GATEWAY_REF="${PUBLIC_ROUTE_GATEWAY_REF:-}"
TRUST_PROXY_HOPS="${TRUST_PROXY_HOPS:-}"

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

# Lines that are YAML comments are ignored (chart templates document the kind
# setup in comments); every other line is scanned.
UNSAFE_DEFAULT_RE='pullPolicy: Never|:dev([^A-Za-z0-9_-]|$)|:latest([^A-Za-z0-9_-]|$)'
UNSAFE_DEFAULT_RE+='|[A-Za-z0-9-]\.(test|localhost)([^A-Za-z0-9_-]|$)'
UNSAFE_DEFAULT_RE+='|(^|[^A-Za-z0-9_.-])localhost([^A-Za-z0-9_-]|$)'
UNSAFE_DEFAULT_RE+='|127\.0\.0\.1|\[::1\]|host\.docker\.internal'
UNSAFE_DEFAULT_RE+='|agentos:agentos|minioadmin'
scan_unsafe_defaults() {
  local dir="$1" hits
  hits="$(grep -RnE "$UNSAFE_DEFAULT_RE" "$dir" | grep -vE '^[^:]+:[0-9]+:[[:space:]]*#' || true)"
  if [ -n "$hits" ]; then
    echo "Rendered manifests contain unsafe development defaults:" >&2
    printf '%s\n' "$hits" >&2
    return 1
  fi
}
url_host() { local h="${1#*://}"; h="${h%%/*}"; printf '%s' "${h%%:*}"; }

for var in PROD_HOST API_IMAGE UI_IMAGE WORKER_IMAGE BROWSER_WORKER_IMAGE \
  BFF_IMAGE EDGE_GATEWAY_IMAGE \
  AGENTOS_DB_URL AGENTOS_TEMPORAL_HOST AGENTOS_KEYCLOAK_ISSUER \
  AGENTOS_KEYCLOAK_JWKS_URL AGENTOS_S3_ENDPOINT AGENTOS_S3_EXTERNAL_URL \
  AGENTOS_S3_BUCKET AGENTOS_ENVIRONMENT; do
  need_env "$var"
done
S3_PUBLIC_HOST="$(url_host "$AGENTOS_S3_EXTERNAL_URL")"
[ -n "$S3_PUBLIC_HOST" ] || { echo "AGENTOS_S3_EXTERNAL_URL has no host" >&2; exit 1; }
# In-cluster address of the core API in the namespace this render targets.
CORE_API_URL="http://agentos-api.$APP_NAMESPACE.svc.cluster.local:8000"
[ "$AGENTOS_DEV_AUTH" = "0" ] || { echo "AGENTOS_DEV_AUTH must be 0" >&2; exit 1; }
command -v helm >/dev/null || { echo "Missing helm" >&2; exit 1; }

# Public entry = the Istio external gateway, no ingress-nginx (spec prod-istio-routing R-6):
# api / bff / edge-gateway accept ingress only from those gateway pods (label verified on
# prod 2026-11-17). Empty arrays expand via ${a[@]+"${a[@]}"} (set -u safe on bash 3.2).
EDGE_NETPOL_ARGS=(--set-string networkPolicy.ingressControllerNamespace=istio-system
  --set-string networkPolicy.ingressControllerPodLabels.istio=external-gateway)
API_HOPS_ARGS=()
BFF_HOPS_ARGS=()
if [ -n "$TRUST_PROXY_HOPS" ]; then
  printf '%s' "$TRUST_PROXY_HOPS" | grep -Eq '^[0-9]{1,2}$' \
    || { echo "TRUST_PROXY_HOPS must be an integer 0..99" >&2; exit 1; }
  API_HOPS_ARGS=(--set-string env.AGENTOS_TRUST_PROXY_HOPS="$TRUST_PROXY_HOPS")
  BFF_HOPS_ARGS=(--set-string env.AGENTOS_BFF_TRUST_PROXY_HOPS="$TRUST_PROXY_HOPS")
fi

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
  --set-string env.AGENTOS_S3_EXTERNAL_URL="$AGENTOS_S3_EXTERNAL_URL" \
  --set-string env.AGENTOS_EDGE_GATEWAY_URL="wss://$PROD_HOST/edge/connect" \
  --set-string minio.ingress.host="$S3_PUBLIC_HOST" \
  --set-string minio.ingress.corsAllowOrigin="https://$PROD_HOST" \
  --set-string secrets.AGENTOS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_ACCESS_KEY='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_SECRET_KEY='__SET_BY_SECRET_MANAGER__' \
  "${EDGE_NETPOL_ARGS[@]}" ${API_HOPS_ARGS[@]+"${API_HOPS_ARGS[@]}"}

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
  --set-string env.AGENTOS_S3_EXTERNAL_URL="$AGENTOS_S3_EXTERNAL_URL" \
  --set-string env.AGENTOS_EDGE_GATEWAY_URL="wss://$PROD_HOST/edge/connect" \
  --set-string env.AGENTOS_API_BASE="$CORE_API_URL" \
  --set-string env.AGENTOS_API_INTERNAL_URL="$CORE_API_URL" \
  --set-string secrets.AGENTOS_DB_URL='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_ACCESS_KEY='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_S3_SECRET_KEY='__SET_BY_SECRET_MANAGER__'

render_chart agentos-ui-v2 "$ROOT/infra/helm/agentos-ui-v2" "$OUTPUT_DIR/agentos-ui-v2.yaml" \
  --set replicaCount="$UI_REPLICAS" \
  --set image.repository="$(split_image_repo "$UI_IMAGE")" \
  --set image.tag="$(split_image_tag "$UI_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set ingress.host="$PROD_HOST" \
  --set ingress.className="$INGRESS_CLASS"

render_chart agentos-bff "$ROOT/infra/helm/agentos-bff" "$OUTPUT_DIR/agentos-bff.yaml" \
  --set replicaCount="$BFF_REPLICAS" \
  --set image.repository="$(split_image_repo "$BFF_IMAGE")" \
  --set image.tag="$(split_image_tag "$BFF_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set ingress.host="$PROD_HOST" \
  --set ingress.className="$INGRESS_CLASS" \
  --set-string env.AGENTOS_BFF_CORE_BASE_URL="$CORE_API_URL" \
  --set-string env.AGENTOS_BFF_COOKIE_SECURE=true \
  --set-string env.AGENTOS_BFF_ALLOWED_ORIGINS="https://$PROD_HOST" \
  "${EDGE_NETPOL_ARGS[@]}" ${BFF_HOPS_ARGS[@]+"${BFF_HOPS_ARGS[@]}"}

render_chart agentos-edge-gateway "$ROOT/infra/helm/agentos-edge-gateway" \
  "$OUTPUT_DIR/agentos-edge-gateway.yaml" \
  --set replicaCount="$EDGE_GATEWAY_REPLICAS" \
  --set image.repository="$(split_image_repo "$EDGE_GATEWAY_IMAGE")" \
  --set image.tag="$(split_image_tag "$EDGE_GATEWAY_IMAGE")" \
  --set image.pullPolicy=IfNotPresent \
  --set ingress.host="$PROD_HOST" \
  --set ingress.className="$INGRESS_CLASS" \
  --set-string env.AGENTOS_EDGE_CORE_API_URL="$CORE_API_URL" \
  --set-string secrets.AGENTOS_EDGE_INTERNAL_TOKEN='__SET_BY_SECRET_MANAGER__' \
  --set-string secrets.AGENTOS_EDGE_SIGNING_PUBKEY='__SET_BY_SECRET_MANAGER__' \
  "${EDGE_NETPOL_ARGS[@]}"

# Public entry (spec prod-istio-routing): Istio Gateway (unless DevOps owns one) + ONE
# VirtualService straight to the services above.
PUBLIC_ROUTE_ARGS=(--set-string host="$PROD_HOST")
if [ -n "$PUBLIC_ROUTE_GATEWAY_REF" ]; then
  PUBLIC_ROUTE_ARGS+=(--set gateway.create=false --set-string gateway.ref="$PUBLIC_ROUTE_GATEWAY_REF")
fi
render_chart agentos-public-route "$ROOT/infra/helm/agentos-public-route" \
  "$OUTPUT_DIR/agentos-public-route.yaml" "${PUBLIC_ROUTE_ARGS[@]}"

scan_unsafe_defaults "$OUTPUT_DIR" || exit 1

# Phase 4A gate: reject SQLite paths in AGENTOS_DB_URL for production manifests
if grep -R "sqlite:\|sqlite3:" "$OUTPUT_DIR" | grep -i "AGENTOS_DB_URL" >/dev/null 2>&1; then
  echo "FAIL: Rendered prod manifests contain sqlite in AGENTOS_DB_URL — production must use postgresql://" >&2
  exit 1
fi

echo "G4 render gate PASS: manifests are in $OUTPUT_DIR"
