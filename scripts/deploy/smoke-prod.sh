#!/usr/bin/env bash
# smoke-prod.sh — AgentOS v3 prod smoke (spec docs/specs/prod-readiness.html R-7 / R-8).
#
#   probes   every entry of infra/helm/agentos-public-route/probes.yaml (the ONE probe table the
#            render test also replays) with live_status != null: GET https://$PROD_HOST<path>
#            (--path-as-is, so //api and %2F reach the gateway as written) must return exactly
#            live_status.
#   headers  GET https://$PROD_HOST/, /api/healthz and one denied path (/api/metrics, a gateway
#            directResponse) carry every header of the public route's `securityHeaders`
#            (infra/helm/agentos-public-route/values.yaml, #2327 H-8).
#   rollout  `kubectl rollout status` of every Deployment in each release namespace.
#   restarts every pod in those namespaces has restartCount 0 on all containers.
# Prints a table and exits 1 on any mismatch. Read-only (GET + kubectl get/rollout status).
#
# Usage: scripts/deploy/smoke-prod.sh
# Env:   PROD_HOST, PROD_KUBE_CONTEXT (required); PROD_CLUSTER_NAME (default han1a-prod-agentos);
#        SMOKE_ROLLOUT_TIMEOUT (default 120s); SMOKE_CURL_TIMEOUT seconds (default 15).
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
# shellcheck source=scripts/deploy/lib/prod-common.sh
. "$ROOT/scripts/deploy/lib/prod-common.sh"
prod_err_trap smoke-prod.sh

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; }
for arg in "$@"; do
  case "$arg" in
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done

PROBES_FILE="$ROOT/infra/helm/agentos-public-route/probes.yaml"
ROUTE_VALUES="$ROOT/infra/helm/agentos-public-route/values.yaml"
HEADER_PATHS="/ /api/healthz /api/metrics"
ROLLOUT_TIMEOUT="${SMOKE_ROLLOUT_TIMEOUT:-120s}"
CURL_TIMEOUT="${SMOKE_CURL_TIMEOUT:-15}"
[ -n "${PROD_HOST:-}" ] || die "Missing required env: PROD_HOST"
[[ "$PROD_HOST" =~ $_HA_HOST_RE ]] || die "PROD_HOST is malformed: '$PROD_HOST'"
command -v curl >/dev/null 2>&1 || die "curl not on PATH"
command -v python3 >/dev/null 2>&1 || die "python3 not on PATH (parses probes.yaml, stdlib only)"
ctx="$(prod_context_guard)" || exit 1
say "$ctx"

probes="$(python3 -I "$ROOT/scripts/deploy/lib/probes.py" "$PROBES_FILE")"
headers="$(python3 -I "$ROOT/scripts/deploy/lib/probes.py" --headers "$ROUTE_VALUES")"

ROWS=""; FAILED=0; N=0
row() {  # <check> <target> <expected> <got>
  local res=OK
  [ "$3" = "$4" ] || { res=FAIL; FAILED=1; }
  N=$((N + 1))
  ROWS="$ROWS$(printf '%-8s %-44s %-9s %-9s %s' "$1" "$2" "$3" "$4" "$res")
"
}

while IFS="$(printf '\t')" read -r want path; do
  [ -n "$path" ] || continue
  got="$(curl -sS -o /dev/null --path-as-is --max-time "$CURL_TIMEOUT" \
    -w '%{http_code}' "https://$PROD_HOST$path" 2>/dev/null || true)"
  row probe "$path" "$want" "${got:-ERR}"
done <<EOF
$probes
EOF

for path in $HEADER_PATHS; do
  got_headers="$(curl -sS -o /dev/null -D - --max-time "$CURL_TIMEOUT" "https://$PROD_HOST$path" \
    2>/dev/null | tr -d '\r' | sed -nE 's/^([A-Za-z0-9-]+):.*$/\1/p' | tr 'A-Z' 'a-z' || true)"
  for h in $headers; do
    lower="$(printf '%s' "$h" | tr 'A-Z' 'a-z')"
    if printf '%s\n' "$got_headers" | grep -x -- "$lower" >/dev/null; then
      row header "$path $h" present present
    else
      row header "$path $h" present missing
    fi
  done
done

for ns in $(prod_namespaces); do
  for d in $(kube get deployments -n "$ns" -o name 2>/dev/null || echo "LIST-FAILED"); do
    if [ "$d" = LIST-FAILED ]; then row rollout "$ns/*" listed failed; continue; fi
    if kube rollout status "$d" -n "$ns" --timeout="$ROLLOUT_TIMEOUT" >/dev/null 2>&1; then
      row rollout "$ns/${d#*/}" "done" "done"
    else
      row rollout "$ns/${d#*/}" "done" "not-done"
    fi
  done
  restarts="$(kube get pods -n "$ns" -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{range .status.containerStatuses[*]}{.restartCount}{" "}{end}{"\n"}{end}' 2>/dev/null || echo "LIST-FAILED")"
  while IFS="$(printf '\t')" read -r pod counts; do
    [ -n "$pod" ] || continue
    if [ "$pod" = LIST-FAILED ]; then row restarts "$ns/*" listed failed; continue; fi
    total=0
    for c in $counts; do total=$((total + c)); done
    row restarts "$ns/$pod" 0 "$total"
  done <<EOF
$restarts
EOF
done

printf '%-8s %-44s %-9s %-9s %s\n' CHECK TARGET EXPECTED GOT RESULT
printf '%s' "$ROWS"
if [ "$FAILED" -ne 0 ]; then echo " ✗ smoke-prod FAILED" >&2; exit 1; fi
echo " ✓ smoke-prod PASS ($N checks)"
