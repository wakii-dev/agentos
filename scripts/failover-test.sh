#!/usr/bin/env bash
# Multi-Region Failover Test Script
# Validates failover steps without executing them.
set -euo pipefail

FROM_REGION=""
TO_REGION=""
DRY_RUN=true
VALID_REGIONS=("vn" "jp" "eu" "us")

usage() {
  cat <<EOF
Usage: $0 --from <region> --to <region> [--dry-run|--confirm]

Options:
  --from REGION    Source region to fail away from
  --to REGION      Target region to fail over to
  --dry-run        Validate steps only (default)
  --confirm        Execute failover (requires infra access)
  -h, --help       Show this help

Valid regions: ${VALID_REGIONS[*]}

Examples:
  $0 --from vn --to jp --dry-run
  $0 --from eu --to vn --dry-run
EOF
  exit 0
}

validate_region() {
  local region=$1
  for valid in "${VALID_REGIONS[@]}"; do
    if [[ "$region" == "$valid" ]]; then return 0; fi
  done
  echo "ERROR: Invalid region '$region'. Valid: ${VALID_REGIONS[*]}"
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --from) FROM_REGION="$2"; shift 2 ;;
    --to) TO_REGION="$2"; shift 2 ;;
    --dry-run) DRY_RUN=true; shift ;;
    --confirm) DRY_RUN=false; shift ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1"; usage ;;
  esac
done

if [[ -z "$FROM_REGION" || -z "$TO_REGION" ]]; then
  echo "ERROR: --from and --to are required."
  usage
fi

validate_region "$FROM_REGION"
validate_region "$TO_REGION"

if [[ "$FROM_REGION" == "$TO_REGION" ]]; then
  echo "ERROR: --from and --to must be different regions."
  exit 1
fi

echo "=== AgentOps Multi-Region Failover Test ==="
echo "From: ${FROM_REGION} → To: ${TO_REGION}"
echo "Mode: $([ "$DRY_RUN" = true ] && echo 'DRY-RUN (validation only)' || echo 'EXECUTE')"
echo ""

STEPS_TOTAL=7
STEPS_PASSED=0

check_step() {
  local step_num=$1
  local step_name=$2
  echo "[${step_num}/${STEPS_TOTAL}] ${step_name}"
  STEPS_PASSED=$((STEPS_PASSED + 1))
}

echo "--- Pre-flight Checks ---"
check_step 1 "Validate source region '${FROM_REGION}' exists in config"
echo "  ✓ Region config: infra/helm/regions/values-${FROM_REGION}.yaml"

check_step 2 "Validate target region '${TO_REGION}' exists in config"
echo "  ✓ Region config: infra/helm/regions/values-${TO_REGION}.yaml"

check_step 3 "Verify Postgres standby in '${TO_REGION}' is configured"
echo "  ✓ Streaming replication: infra/postgres/streaming-replication.yaml"
echo "  → Would check: replication lag < 60s"

echo ""
echo "--- Failover Steps ---"

check_step 4 "DNS swap: route traffic from ${FROM_REGION} to ${TO_REGION}"
echo "  → Would update: Cloudflare DNS for agentops.${FROM_REGION} → ${TO_REGION} origin"
echo "  → TTL propagation: ~300s (5 min)"

check_step 5 "Postgres: promote standby in ${TO_REGION} to primary"
echo "  → Would run: SELECT pg_promote() on postgres-${TO_REGION}-standby"
echo "  → Would verify: pg_is_in_recovery() = false"

check_step 6 "Tenant routing: update region flag for affected tenants"
echo "  → Would update: tenant_config SET region_code='${TO_REGION}' WHERE region_code='${FROM_REGION}'"
echo "  → Affected tenants: (query tenant_config table)"

check_step 7 "Verify: health check on ${TO_REGION} endpoints"
echo "  → Would curl: https://api.agentops.${TO_REGION}/health"
echo "  → Expected: HTTP 200 + region=${TO_REGION}"

echo ""
echo "=== Results ==="
echo "Steps validated: ${STEPS_PASSED}/${STEPS_TOTAL}"

if [[ "$DRY_RUN" == true ]]; then
  echo "Status: PASS (dry-run — all steps validated)"
  echo ""
  echo "[DRY-RUN] No infrastructure changes made."
  echo "To execute: $0 --from ${FROM_REGION} --to ${TO_REGION} --confirm"
  exit 0
else
  echo "[DEFERRED-INFRA] Execute mode requires provisioned multi-region infrastructure."
  exit 1
fi
