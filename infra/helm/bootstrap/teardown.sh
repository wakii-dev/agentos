#!/usr/bin/env bash
# Delete the AgentOS v3 local kind cluster.
#
# AgentOps v2 lives on a DIFFERENT cluster (`ho-agentops`) and is NOT touched:
# the cluster name is hardcoded and a guard refuses any name containing
# "agentops". /etc/hosts is left alone (the bootstrap never edited it — the
# documented access path is `curl --resolve agentos.test:8443:127.0.0.1`).
set -euo pipefail
CLUSTER_NAME="agentos"

case "$CLUSTER_NAME" in
  *agentops*)
    echo " ✗ refusing: '$CLUSTER_NAME' looks like the AgentOps v2 cluster." >&2
    exit 1 ;;
esac

echo "==> Deleting kind cluster $CLUSTER_NAME (this destroys its Postgres/MinIO data)"
kind delete cluster --name "$CLUSTER_NAME"

echo "==> Remaining clusters (v2 must still be listed):"
kind get clusters
echo "Done."
