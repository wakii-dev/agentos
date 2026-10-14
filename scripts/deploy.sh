#!/usr/bin/env bash
# Quick redeploy script for AgentOps on kind cluster.
# Usage: ./scripts/deploy.sh [api|ui|worker|all]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLUSTER_NAME="ho-agentops"
APP_NS="ho-agentops"

say() { echo -e "\033[1;36m==>\033[0m $*"; }

deploy_api() {
  say "Build agentops-api:dev"
  docker build -t agentops-api:dev -f "$REPO_ROOT/infra/docker/api.Dockerfile" "$REPO_ROOT" -q
  say "Load into kind"
  docker exec ${CLUSTER_NAME}-control-plane crictl rmi docker.io/library/agentops-api:dev 2>/dev/null || true
  kind load docker-image agentops-api:dev --name "$CLUSTER_NAME"
  say "Helm upgrade"
  EXTRA_ARGS=(--set externalSecrets.useExternalSecrets=false)
  local SECRET_FILE="$REPO_ROOT/infra/helm/agentops-api/secret.yaml"
  if [ -f "$SECRET_FILE" ]; then
    say "Loading real secrets from secret.yaml (gitignored)"
    EXTRA_ARGS+=(-f "$SECRET_FILE")
  else
    # No secret.yaml → fall back to preserving the vault key from the live secret
    # so a re-deploy doesn't rotate it (existing sessions would become unreadable).
    # Manage secrets durably with: cp infra/helm/agentops-api/secret.yaml.example \
    #   infra/helm/agentops-api/secret.yaml  (then fill in real values).
    say "No secret.yaml — using values.yaml defaults; preserving live AGENTOPS_VAULT_KEY"
    local VAULT_KEY
    VAULT_KEY=$(kubectl get secret agentops-api-secret -n "$APP_NS" -o jsonpath='{.data.AGENTOPS_VAULT_KEY}' 2>/dev/null | base64 -d || echo "")
    [ -n "$VAULT_KEY" ] && EXTRA_ARGS+=(--set "secrets.AGENTOPS_VAULT_KEY=$VAULT_KEY")
    # Same reasoning for the DSN, which since 2026-07-27 (TD-0133) FAILS the render while
    # it is still the placeholder: re-deploying without secret.yaml must not replace the
    # working DSN this cluster already runs on. No live secret (never bootstrapped) → the
    # chart's guard fires with its actionable message.
    local LIVE_DB_URL
    LIVE_DB_URL=$(kubectl get secret agentops-api-secret -n "$APP_NS" -o jsonpath='{.data.AGENTOPS_DB_URL}' 2>/dev/null | base64 -d || echo "")
    [ -n "$LIVE_DB_URL" ] && EXTRA_ARGS+=(--set-string "secrets.AGENTOPS_DB_URL=$LIVE_DB_URL")
  fi
  # LOCAL overlay (values-local.yaml): kind-only overrides that the committed prod
  # defaults keep OFF (e.g. recording.isolationEnabled, R-1). Passed last so it
  # wins; prod helm releases never pass this file.
  local LOCAL_FILE="$REPO_ROOT/infra/helm/agentops-api/values-local.yaml"
  if [ -f "$LOCAL_FILE" ]; then
    say "Applying local overlay values-local.yaml (kind-only overrides)"
    EXTRA_ARGS+=(-f "$LOCAL_FILE")
  fi
  helm upgrade --install agentops-api "$REPO_ROOT/infra/helm/agentops-api" \
    -n "$APP_NS" "${EXTRA_ARGS[@]}" --wait --timeout 3m
  say "API deployed ✅"
}

deploy_ui() {
  say "Build agentops-ui:dev"
  docker build -t agentops-ui:dev -f "$REPO_ROOT/infra/docker/ui.Dockerfile" "$REPO_ROOT" -q
  say "Load into kind"
  docker exec ${CLUSTER_NAME}-control-plane crictl rmi docker.io/library/agentops-ui:dev 2>/dev/null || true
  kind load docker-image agentops-ui:dev --name "$CLUSTER_NAME"
  say "Helm upgrade"
  helm upgrade --install agentops-ui "$REPO_ROOT/infra/helm/agentops-ui" \
    -n "$APP_NS" --wait --timeout 2m
  say "UI deployed ✅"
}

deploy_ui_v2() {
  say "Build agentops-ui-v2:dev"
  docker build -t agentops-ui-v2:dev -f "$REPO_ROOT/infra/docker/ui-v2.Dockerfile" "$REPO_ROOT" -q
  say "Load into kind"
  docker exec ${CLUSTER_NAME}-control-plane crictl rmi docker.io/library/agentops-ui-v2:dev 2>/dev/null || true
  kind load docker-image agentops-ui-v2:dev --name "$CLUSTER_NAME"
  say "Helm upgrade"
  helm upgrade --install agentops-ui-v2 "$REPO_ROOT/infra/helm/agentops-ui-v2" \
    -n "$APP_NS" --wait --timeout 2m
  say "UI v2 deployed ✅"
}

deploy_worker() {
  say "Build agentops-worker:dev"
  docker build -t agentops-worker:dev -f "$REPO_ROOT/infra/docker/worker.Dockerfile" "$REPO_ROOT" -q
  say "Load into kind"
  docker exec ${CLUSTER_NAME}-control-plane crictl rmi docker.io/library/agentops-worker:dev 2>/dev/null || true
  kind load docker-image agentops-worker:dev --name "$CLUSTER_NAME"
  say "Helm upgrade"
  local WEXTRA=()
  local WSECRET="$REPO_ROOT/infra/helm/agentops-worker/secret.yaml"
  if [ -f "$WSECRET" ]; then
    say "Loading real secrets from secret.yaml (gitignored)"
    WEXTRA+=(-f "$WSECRET")
  else
    say "No secret.yaml for worker — using values.yaml defaults (cp secret.yaml.example secret.yaml)"
    # Preserve the DSN the cluster already runs on: since 2026-07-27 (TD-0133) the chart
    # REFUSES to render while AGENTOPS_DB_URL is the placeholder, so a re-deploy without
    # secret.yaml must carry the live value forward rather than overwrite it.
    local WLIVE_DB_URL
    WLIVE_DB_URL=$(kubectl get secret agentops-worker-secret -n "$APP_NS" -o jsonpath='{.data.AGENTOPS_DB_URL}' 2>/dev/null | base64 -d || echo "")
    [ -n "$WLIVE_DB_URL" ] && WEXTRA+=(--set-string "secrets.AGENTOPS_DB_URL=$WLIVE_DB_URL")
  fi
  helm upgrade --install agentops-worker "$REPO_ROOT/infra/helm/agentops-worker" \
    -n "$APP_NS" "${WEXTRA[@]}" --wait --timeout 3m
  say "Worker deployed ✅"
}

TARGET="${1:-all}"
case "$TARGET" in
  api)    deploy_api ;;
  ui)     deploy_ui ;;
  ui-v2)  deploy_ui_v2 ;;
  worker) deploy_worker ;;
  all)    deploy_api; deploy_ui; deploy_ui_v2; deploy_worker ;;
  *)      echo "Usage: $0 [api|ui|ui-v2|worker|all]"; exit 1 ;;
esac

say "Done! Pods:"
kubectl get pods -n "$APP_NS" --no-headers
