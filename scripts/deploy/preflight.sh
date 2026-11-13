#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/preflight.sh [--strict]

Validates operator access, production configuration, middleware reachability,
and obvious unsafe defaults before rendering or deploying HO AgentOS.

Required env:
  KUBE_CONTEXT                 Target Kubernetes context.
  APP_NAMESPACE                Application namespace. Default: ho-agentos
  INFRA_NAMESPACE              Middleware namespace. Default: ho-agentos-infra
  PROD_HOST                    Public production host, for example agentos.example.com.
  API_IMAGE, UI_IMAGE, WORKER_IMAGE, BROWSER_WORKER_IMAGE,
  BFF_IMAGE, EDGE_GATEWAY_IMAGE
  AGENTOS_DB_URL
  AGENTOS_TEMPORAL_HOST
  AGENTOS_KEYCLOAK_ISSUER
  AGENTOS_KEYCLOAK_JWKS_URL
  AGENTOS_S3_ENDPOINT
  AGENTOS_S3_EXTERNAL_URL      Browser-reachable object-store URL (presigned downloads).
  AGENTOS_S3_BUCKET

Optional env:
  AGENTOS_DEV_AUTH            Must be 0 when set. Default: 0
  STRICT=1                     Same as --strict; also fails on missing optional tools.
  DRY_RUN=1                    Print gates without remote network probes that need secrets.
USAGE
}

APP_NAMESPACE="${APP_NAMESPACE:-ho-agentos}"
INFRA_NAMESPACE="${INFRA_NAMESPACE:-ho-agentos-infra}"
AGENTOS_DEV_AUTH="${AGENTOS_DEV_AUTH:-0}"
STRICT="${STRICT:-0}"
DRY_RUN="${DRY_RUN:-0}"

for arg in "$@"; do
  case "$arg" in
    --strict) STRICT=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $arg" >&2; usage; exit 2 ;;
  esac
done

say() { printf '\n==> %s\n' "$*"; }
pass() { printf 'PASS: %s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || fail "Missing required command: $1"; }
need_env() { [ -n "${!1:-}" ] || fail "Missing required env: $1"; }

say "G0 - operator tools and context"
for bin in kubectl helm curl awk sed; do need "$bin"; done
if [ "$STRICT" = "1" ]; then
  for bin in jq yq nc; do need "$bin"; done
fi
need_env KUBE_CONTEXT
kubectl config use-context "$KUBE_CONTEXT" >/dev/null
kubectl cluster-info >/dev/null
kubectl auth can-i get pods -n "$APP_NAMESPACE" >/dev/null || fail "No pod read access in $APP_NAMESPACE"
kubectl auth can-i create deployments -n "$APP_NAMESPACE" >/dev/null || fail "No deployment write access in $APP_NAMESPACE"
kubectl auth can-i get secrets -n "$APP_NAMESPACE" >/dev/null || fail "No secret read access in $APP_NAMESPACE"
pass "Kubernetes context and RBAC are usable"

say "G1 - required production values"
for var in PROD_HOST API_IMAGE UI_IMAGE WORKER_IMAGE BROWSER_WORKER_IMAGE \
  BFF_IMAGE EDGE_GATEWAY_IMAGE \
  AGENTOS_DB_URL AGENTOS_TEMPORAL_HOST AGENTOS_KEYCLOAK_ISSUER \
  AGENTOS_KEYCLOAK_JWKS_URL AGENTOS_S3_ENDPOINT AGENTOS_S3_EXTERNAL_URL \
  AGENTOS_S3_BUCKET; do
  need_env "$var"
done
need_env AGENTOS_ENVIRONMENT
if [ "$AGENTOS_ENVIRONMENT" != "production" ]; then
  fail "AGENTOS_ENVIRONMENT must be 'production', got '$AGENTOS_ENVIRONMENT'"
fi
[ "$AGENTOS_DEV_AUTH" = "0" ] || fail "AGENTOS_DEV_AUTH must be 0 in production"
# The accepted schemes must match ``services/api/_teams_session_backend.is_postgres_url``
# exactly. 2026-07-27 audit: this gate used to PASS ``postgresql+psycopg://``, which the
# team-session store refuses at construction (no in-memory fallback any more) and which
# psycopg itself cannot parse — so the gate blessed a DSN that makes every /teams/* request
# fail. A deploy gate must never accept configuration the application rejects.
case "$AGENTOS_DB_URL" in
  postgresql://*|postgres://*) pass "AGENTOS_DB_URL is PostgreSQL" ;;
  postgresql+*://*) fail "AGENTOS_DB_URL must be a libpq DSN (postgresql:// or postgres://), not a SQLAlchemy driver URL — psycopg cannot parse it and the team-session store refuses it" ;;
  *) fail "AGENTOS_DB_URL must point to PostgreSQL, not SQLite or a local file" ;;
esac
for image_var in API_IMAGE UI_IMAGE WORKER_IMAGE BROWSER_WORKER_IMAGE; do
  image="${!image_var}"
  case "$image" in
    *:dev|*:latest|agentos-*|*:main) fail "$image_var must be an immutable production tag or digest, got $image" ;;
    *@sha256:*|*:*[0-9A-Za-z._-]) pass "$image_var is set: $image" ;;
    *) fail "$image_var must include an immutable tag or digest" ;;
  esac
done

say "G2 - cluster namespaces and workload surface"
kubectl get namespace "$APP_NAMESPACE" >/dev/null || fail "Missing namespace $APP_NAMESPACE"
kubectl get namespace "$INFRA_NAMESPACE" >/dev/null || fail "Missing namespace $INFRA_NAMESPACE"
kubectl get ingressclass >/dev/null || fail "No ingress class visible to operator"
pass "Namespaces and ingress API are visible"

say "G3 - middleware probes"
if [ "$DRY_RUN" = "1" ]; then
  pass "DRY_RUN=1: skipped network probes"
else
  kubectl run agentos-preflight-curl-$$ --rm -i --restart=Never -n "$APP_NAMESPACE" \
    --image=curlimages/curl:8.8.0 --quiet -- \
    curl -fsS "$AGENTOS_KEYCLOAK_JWKS_URL" >/dev/null || fail "JWKS URL is not reachable from cluster"
  pass "Keycloak JWKS reachable from cluster"
fi

say "G4 - unsafe default scan"
unsafe_values="$(env | grep -E 'PASSWORD|SECRET|TOKEN|KEY' || true)"
if printf '%s\n' "$unsafe_values" | grep -E 'minioadmin|admin$|demo|dev-secret-do-not-use-in-prod' >/dev/null; then
  fail "Detected known dev/demo secret in environment"
fi
pass "No known demo secrets found in current environment"

say "Preflight complete"
