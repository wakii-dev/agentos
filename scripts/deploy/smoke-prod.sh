#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy/smoke-prod.sh [--external-only]

Runs production smoke gates for API, UI, Temporal worker, browser worker,
Keycloak, ingress, and optional business workflow checks.

Required env: PROD_HOST
Optional env: APP_NAMESPACE, INFRA_NAMESPACE, SMOKE_USERNAME, SMOKE_PASSWORD,
  SMOKE_WORKFLOW_ID, SMOKE_UPLOAD_FILE, RUN_BUSINESS_SMOKE=1.
USAGE
}

APP_NAMESPACE="${APP_NAMESPACE:-ho-agentos}"
INFRA_NAMESPACE="${INFRA_NAMESPACE:-ho-agentos-infra}"
RUN_BUSINESS_SMOKE="${RUN_BUSINESS_SMOKE:-0}"
EXTERNAL_ONLY=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --external-only) EXTERNAL_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

need_env() { [ -n "${!1:-}" ] || { echo "Missing required env: $1" >&2; exit 1; }; }
say() { printf '\n==> %s\n' "$*"; }
pass() { printf 'PASS: %s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

need_env PROD_HOST
command -v curl >/dev/null || fail "Missing curl"

BASE_URL="${BASE_URL:-https://$PROD_HOST}"

say "G6 - API and ingress health"
curl -fsS "$BASE_URL/healthz" | grep >/dev/null '"status"' || fail "API /healthz failed"
pass "API /healthz returned status"
curl -fsSI "$BASE_URL/" >/dev/null || fail "UI root did not respond"
pass "UI root responded through ingress"

if [ "$EXTERNAL_ONLY" != "1" ]; then
  command -v kubectl >/dev/null || fail "Missing kubectl"
  say "G6 - pod rollouts"
  kubectl -n "$APP_NAMESPACE" rollout status deployment/agentos-api --timeout=2m
  kubectl -n "$APP_NAMESPACE" rollout status deployment/agentos-ui --timeout=2m
  kubectl -n "$APP_NAMESPACE" rollout status deployment/agentos-worker --timeout=2m
  kubectl -n "$APP_NAMESPACE" rollout status deployment/agentos-worker-browser --timeout=2m
  pass "Application deployments are rolled out"

  say "G6 - worker log heartbeat"
  kubectl -n "$APP_NAMESPACE" logs deployment/agentos-worker --tail=80 | grep -Ei 'worker|temporal|task' >/dev/null \
    || fail "Temporal worker logs do not show startup/polling signal"
  kubectl -n "$APP_NAMESPACE" logs deployment/agentos-worker-browser --tail=80 | grep -Ei 'browser|worker|mode' >/dev/null \
    || fail "Browser worker logs do not show startup signal"
  pass "Worker logs show expected startup signals"
fi

say "G7 - authentication smoke"
if [ -n "${SMOKE_USERNAME:-}" ] && [ -n "${SMOKE_PASSWORD:-}" ]; then
  token="$(
    curl -fsS -X POST "$BASE_URL/api/auth/login" \
      -H 'content-type: application/json' \
      -d "{\"username\":\"$SMOKE_USERNAME\",\"password\":\"$SMOKE_PASSWORD\"}" |
      sed -n 's/.*"access_token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p'
  )"
  [ -n "$token" ] || fail "Login did not return access_token"
  curl -fsS "$BASE_URL/api/auth/me" -H "authorization: Bearer $token" | grep >/dev/null "$SMOKE_USERNAME" \
    || fail "/auth/me did not return smoke user"
  pass "Keycloak login and API JWT validation passed"
else
  pass "Skipped login smoke; set SMOKE_USERNAME and SMOKE_PASSWORD to enable"
fi

say "G7 - business workflow smoke"
if [ "$RUN_BUSINESS_SMOKE" = "1" ]; then
  [ -n "${token:-}" ] || fail "Business smoke requires login token"
  curl -fsS "$BASE_URL/api/workflows" -H "authorization: Bearer $token" | grep >/dev/null "${SMOKE_WORKFLOW_ID:-finance.tax_reconciliation.v1}" \
    || fail "Workflow catalog missing expected workflow"
  pass "Workflow catalog is accessible"
  if [ -n "${SMOKE_UPLOAD_FILE:-}" ] && [ -f "$SMOKE_UPLOAD_FILE" ]; then
    curl -fsS -X POST "$BASE_URL/api/uploads" -H "authorization: Bearer $token" \
      -F "file=@$SMOKE_UPLOAD_FILE" | grep >/dev/null 'upload_id' || fail "Upload smoke failed"
    pass "Upload smoke passed"
  else
    pass "Skipped upload/run smoke; set SMOKE_UPLOAD_FILE for full business path"
  fi
else
  pass "Skipped business smoke; set RUN_BUSINESS_SMOKE=1 to enable"
fi

say "G8 - smoke complete"
