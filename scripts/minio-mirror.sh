#!/usr/bin/env bash
# MinIO Multi-Region Replication Setup Script
# [DEFERRED-INFRA] Actual execution requires provisioned MinIO clusters.
set -euo pipefail

DRY_RUN=true
ACTION="setup"

usage() {
  cat <<EOF
Usage: $0 [OPTIONS]

Options:
  --dry-run       Show what would be done (default)
  --execute       Actually run mc commands
  --status        Show replication status
  -h, --help      Show this help

Examples:
  $0 --dry-run
  $0 --status --dry-run
EOF
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=true; shift ;;
    --execute) DRY_RUN=false; shift ;;
    --status) ACTION="status"; shift ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1"; usage ;;
  esac
done

REGIONS=("vn" "jp" "eu" "us")
ENDPOINTS=(
  "https://minio-vn.agentops.internal:9000"
  "https://minio-jp.agentops.internal:9000"
  "https://minio-eu.agentops.internal:9000"
  "https://minio-us.agentops.internal:9000"
)
BUCKETS=(
  "agentops-artifacts-vn"
  "agentops-artifacts-jp"
  "agentops-artifacts-eu"
  "agentops-artifacts-us"
)

echo "=== AgentOps MinIO Multi-Region Replication ==="
echo "Mode: $([ "$DRY_RUN" = true ] && echo 'DRY-RUN' || echo 'EXECUTE')"
echo "Action: ${ACTION}"
echo ""

case "$ACTION" in
  setup)
    echo "--- Step 1: Configure mc aliases ---"
    for i in "${!REGIONS[@]}"; do
      echo "  mc alias set agentops-${REGIONS[$i]} ${ENDPOINTS[$i]} ACCESS_KEY SECRET_KEY"
    done
    echo ""

    echo "--- Step 2: Create buckets ---"
    for i in "${!REGIONS[@]}"; do
      echo "  mc mb agentops-${REGIONS[$i]}/${BUCKETS[$i]} --ignore-existing"
    done
    echo ""

    echo "--- Step 3: Enable versioning (required for replication) ---"
    for i in "${!REGIONS[@]}"; do
      echo "  mc version enable agentops-${REGIONS[$i]}/${BUCKETS[$i]}"
    done
    echo ""

    echo "--- Step 4: Configure replication (primary VN → standbys) ---"
    for i in 1 2 3; do
      echo "  mc replicate add agentops-vn/${BUCKETS[0]} \\"
      echo "    --remote-bucket ${ENDPOINTS[$i]}/${BUCKETS[$i]} \\"
      echo "    --replicate delete-marker,delete,existing-objects \\"
      echo "    --priority $i"
    done
    echo ""

    echo "--- Step 5: Enable server-side encryption per bucket ---"
    for i in "${!REGIONS[@]}"; do
      echo "  mc encrypt set sse-kms alias/agentops-${REGIONS[$i]}-minio agentops-${REGIONS[$i]}/${BUCKETS[$i]}"
    done
    ;;

  status)
    echo "--- Replication Status Commands ---"
    echo "  mc replicate status agentops-vn/${BUCKETS[0]}"
    echo "  mc replicate resync status agentops-vn/${BUCKETS[0]}"
    for i in "${!REGIONS[@]}"; do
      echo "  mc stat agentops-${REGIONS[$i]}/${BUCKETS[$i]} --versions"
    done
    ;;
esac

echo ""
if [ "$DRY_RUN" = true ]; then
  echo "[DRY-RUN] No changes made. Use --execute to apply (requires mc + cluster access)."
else
  echo "[DEFERRED-INFRA] Execute mode requires provisioned MinIO clusters."
  exit 1
fi
