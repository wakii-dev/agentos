#!/usr/bin/env bash
set -euo pipefail
CLUSTER_NAME="ho-agentops"

echo "==> Deleting kind cluster $CLUSTER_NAME"
kind delete cluster --name "$CLUSTER_NAME" || true

echo "==> Removing agentops.test / keycloak.test from /etc/hosts"
if grep -qE "(agentops|keycloak)\.local" /etc/hosts; then
  sudo sed -i.bak -E '/(agentops|keycloak)\.local/d' /etc/hosts
fi

echo "Done."
