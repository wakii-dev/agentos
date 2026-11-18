#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/render-helm.sh [--output DIR]

G4 of the prod deploy: renders every AgentOS v3 prod chart (api, worker, bff, edge-gateway,
ui-v2, mcp-gateway, mcp-external-gateway, public-route) with `helm template` and the SAME
arguments the deploy passes to `helm upgrade` — both come from scripts/deploy/lib/helm-args.sh
(values.yaml → values-prod-eks.yaml → environment env). Then it runs the unsafe-default scan.
No cluster is contacted. Secrets are not rendered: every chart runs with ExternalSecrets on.

Env: the contract is documented at the top of scripts/deploy/lib/helm-args.sh (PROD_HOST,
  PROD_ECR_PREFIX, IMAGE_TAG, AGENTOS_KEYCLOAK_*, AGENTOS_TEMPORAL_HOST, AGENTOS_S3_*,
  PROD_DB_*, PROD_LLM_BASE_URL, PROD_OTEL_ENDPOINT, PROD_EGRESS_*, PROD_MCP_*_VALUES,
  PROD_OIDC_JWKS_FILE, …). A missing or malformed value fails before anything renders,
  naming the env var. Optional: OUTPUT_DIR, TRUST_PROXY_HOPS, PUBLIC_ROUTE_GATEWAY_REF.

G4 fails (exit 1) when any rendered, non-comment line still carries a local/dev default: an
image with pullPolicy Never or a :dev/:latest tag, a REPLACE-ME placeholder, a *.test /
*.localhost / localhost / loopback / host.docker.internal host, or a known demo credential.
USAGE
}

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
OUTPUT_DIR="${OUTPUT_DIR:-${TMPDIR:-/tmp}/agentos-rendered}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --output) OUTPUT_DIR="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

# Lines that are YAML comments are ignored (chart templates document the kind
# setup in comments); every other line is scanned.
UNSAFE_DEFAULT_RE='pullPolicy: Never|:dev([^A-Za-z0-9_-]|$)|:latest([^A-Za-z0-9_-]|$)'
UNSAFE_DEFAULT_RE+='|REPLACE-ME'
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

command -v helm >/dev/null || { echo "Missing helm" >&2; exit 1; }
# shellcheck disable=SC2086  # the chart list is a word list by design
helm_args_check $HELM_ARGS_CHARTS || exit 1

mkdir -p "$OUTPUT_DIR"
for chart in $HELM_ARGS_CHARTS; do
  helm_command template "$chart" || exit 1
  helm "${HELM_CMD[@]}" > "$OUTPUT_DIR/$chart.yaml"
  echo "Rendered $OUTPUT_DIR/$chart.yaml"
done

scan_unsafe_defaults "$OUTPUT_DIR" || exit 1

# Phase 4A gate: reject SQLite paths in AGENTOS_DB_URL for production manifests
if grep -R "sqlite:\|sqlite3:" "$OUTPUT_DIR" | grep -i "AGENTOS_DB_URL" >/dev/null 2>&1; then
  echo "FAIL: Rendered prod manifests contain sqlite in AGENTOS_DB_URL — production must use postgresql://" >&2
  exit 1
fi

echo "G4 render gate PASS: manifests are in $OUTPUT_DIR"
