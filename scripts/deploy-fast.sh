#!/usr/bin/env bash
# Fast redeploy script for AgentOps on the local kind cluster.
#
# Usage:
#   ./scripts/deploy-fast.sh                 # all services in parallel
#   ./scripts/deploy-fast.sh api             # API only
#   ./scripts/deploy-fast.sh api ui          # API + UI
#   ./scripts/deploy-fast.sh ui-v2           # UI v2 only
#   ./scripts/deploy-fast.sh --helm api      # force helm upgrade (instead of rollout restart)
#   FAST_NO_BUILD=1 ./scripts/deploy-fast.sh # skip docker build (just restart pods)
#
# What this script does differently from scripts/deploy.sh:
#   1. Enables BuildKit (cache reuse across rebuilds, parallel layer fetching).
#   2. Builds + kind-load + rollout in parallel across services.
#   3. Defaults to `kubectl rollout restart` (faster than `helm upgrade --wait`)
#      unless --helm is passed (use --helm only when values.yaml or chart changed).
#   4. Surfaces progress instead of `-q` so the operator sees what's happening.
#   5. Times each phase so regressions are obvious next time.
#
# Pre-requisites:
#   - kind cluster `ho-agentops` running (see infra/kind/cluster.yaml)
#   - helm releases `agentops-{api,ui,ui-v2,worker}` already installed at least once
#   - a `.dockerignore` at repo root (this is what keeps images slim)

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLUSTER_NAME="${KIND_CLUSTER_NAME:-ho-agentops}"
APP_NS="${APP_NAMESPACE:-ho-agentops}"
NO_BUILD="${FAST_NO_BUILD:-0}"
USE_HELM=0
SCRIPT_TIMEOUT="${DEPLOY_SCRIPT_TIMEOUT:-600}"  # total script timeout (default 10min)

export DOCKER_BUILDKIT=1
export COMPOSE_DOCKER_CLI_BUILD=1

# ─── pretty print helpers ─────────────────────────────────────────────────────
say()   { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()    { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
warn()  { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
err()   { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }

# ─── global script timeout ────────────────────────────────────────────────────
# Fixes for pipe deadlock when caller does `deploy-fast.sh 2>&1 | tail`:
# 1. >&- 2>&- closes inherited pipe FDs so sleep can't hold them open.
# 2. `exec sleep` replaces the subshell with sleep, so killing
#    $TIMEOUT_WATCHDOG_PID kills sleep directly (no orphan child).
(
  exec sleep "$SCRIPT_TIMEOUT"
  # If timeout fires, the subshell is already replaced by sleep — the kill
  # below never runs. That's fine: the 10-min timeout is a safety net only.
) >&- 2>&- &
TIMEOUT_WATCHDOG_PID=$!
trap 'kill $TIMEOUT_WATCHDOG_PID 2>/dev/null; wait $TIMEOUT_WATCHDOG_PID 2>/dev/null; true' EXIT

# ─── parse args ───────────────────────────────────────────────────────────────
TARGETS=()
for arg in "$@"; do
  case "$arg" in
    --helm)              USE_HELM=1 ;;
    --no-build)          NO_BUILD=1 ;;
    api|ui|ui-v2|worker|all)   TARGETS+=("$arg") ;;
    *) err "unknown arg: $arg"; exit 1 ;;
  esac
done
if [ ${#TARGETS[@]} -eq 0 ] || [[ " ${TARGETS[*]} " == *" all "* ]]; then
  TARGETS=(api ui ui-v2 worker)
fi

# ─── pre-flight ──────────────────────────────────────────────────────────────
preflight() {
  command -v docker >/dev/null || { err "docker not in PATH"; exit 1; }
  command -v kind   >/dev/null || { err "kind not in PATH"; exit 1; }
  command -v kubectl >/dev/null || { err "kubectl not in PATH"; exit 1; }
  if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
    err "kind cluster '$CLUSTER_NAME' is not running."
    err "  Bring it up: kind create cluster --config infra/kind/cluster.yaml"
    exit 1
  fi
  if ! kubectl get ns "$APP_NS" >/dev/null 2>&1; then
    err "namespace '$APP_NS' not found in cluster"
    exit 1
  fi
  if [ ! -f "$REPO_ROOT/.dockerignore" ]; then
    warn ".dockerignore missing — image will include node_modules and caches (~3× larger)."
  fi
}

# ─── build a single service ──────────────────────────────────────────────────
build_image() {
  local svc=$1
  local dockerfile="$REPO_ROOT/infra/docker/${svc}.Dockerfile"
  local tag="agentops-${svc}:dev"
  if [ ! -f "$dockerfile" ]; then
    err "missing Dockerfile: $dockerfile"; return 1
  fi
  say "[$svc] docker build → $tag"
  local t0=$(date +%s)
  docker build -t "$tag" -f "$dockerfile" "$REPO_ROOT" --progress=plain >/tmp/agentops-build-$svc.log 2>&1 || {
    err "[$svc] build failed; tail of log:"
    tail -20 /tmp/agentops-build-$svc.log >&2
    return 1
  }
  local dt=$(( $(date +%s) - t0 ))
  ok "[$svc] built in ${dt}s"
}

# ─── load image into kind ────────────────────────────────────────────────────
kind_load() {
  local svc=$1
  local tag="agentops-${svc}:dev"
  say "[$svc] kind load → $CLUSTER_NAME"
  local t0=$(date +%s)
  kind load docker-image "$tag" --name "$CLUSTER_NAME" >/dev/null 2>&1
  local dt=$(( $(date +%s) - t0 ))
  ok "[$svc] loaded in ${dt}s"
}

# ─── heartbeat: print pod status every N seconds while waiting ────────────────
# Usage: heartbeat_start <svc>  →  sets HEARTBEAT_PID
#        heartbeat_stop
HEARTBEAT_PID=0
heartbeat_start() {
  local svc=$1
  local interval="${HEARTBEAT_INTERVAL:-10}"
  (
    # Reopen stdout/stderr to /dev/tty (bypasses pipe) or /dev/null (CI).
    if ! exec > /dev/tty 2>&1; then exec > /dev/null 2>&1; fi
    while true; do
      sleep "$interval"
      local status
      status=$(kubectl get pods -n "$APP_NS" -l "app.kubernetes.io/name=agentops-${svc}" \
        --no-headers 2>/dev/null | awk '{printf "%s:%s ", $1, $3}')
      printf "\033[0;90m  ♥ [%s] %s (%ss elapsed)\033[0m\n" "$svc" "${status:-no pods}" \
        "$(( $(date +%s) - ROLLOUT_T0 ))"
    done
  ) >&- 2>&- &
  HEARTBEAT_PID=$!
}
heartbeat_stop() {
  if [ "$HEARTBEAT_PID" -ne 0 ]; then
    kill "$HEARTBEAT_PID" 2>/dev/null || true
    wait "$HEARTBEAT_PID" 2>/dev/null || true
    HEARTBEAT_PID=0
  fi
}

# ─── rollout (restart pods to pick up new image) ─────────────────────────────
DEPLOY_TIMEOUT="${DEPLOY_TIMEOUT:-180}"  # seconds, override with env var

rollout() {
  local svc=$1
  local deps=()
  case "$svc" in
    api)    deps=(deployment/agentops-api) ;;
    ui)     deps=(deployment/agentops-ui) ;;
    ui-v2)  deps=(deployment/agentops-ui-v2) ;;
    worker) deps=(deployment/agentops-worker deployment/agentops-worker-browser) ;;
  esac
  if [ "$USE_HELM" -eq 1 ]; then
    say "[$svc] helm upgrade --install (timeout ${DEPLOY_TIMEOUT}s)"
    ROLLOUT_T0=$(date +%s)
    heartbeat_start "$svc"
    # Auto-load the chart's gitignored secret.yaml (real secret values) if present,
    # so a helm upgrade never overwrites the live Secret with values.yaml
    # placeholders. cp infra/helm/agentops-${svc}/secret.yaml.example secret.yaml.
    local SECRET_ARGS=()
    if [ -f "$REPO_ROOT/infra/helm/agentops-${svc}/secret.yaml" ]; then
      SECRET_ARGS=(-f "$REPO_ROOT/infra/helm/agentops-${svc}/secret.yaml")
      say "[$svc] loading secrets from secret.yaml (gitignored)"
    elif [ -f "$REPO_ROOT/infra/helm/agentops-${svc}/secret.yaml.example" ]; then
      warn "[$svc] no secret.yaml — using values.yaml defaults (cp secret.yaml.example secret.yaml to override durably)"
      # The chart REFUSES to render while secrets.AGENTOPS_DB_URL is still the placeholder
      # (2026-07-27, TD-0133), so carry the DSN this cluster already runs on forward instead
      # of overwriting it. Never bootstrapped → the guard fires with its own message.
      local LIVE_DB_URL
      LIVE_DB_URL=$(kubectl get secret "agentops-${svc}-secret" -n "$APP_NS" -o jsonpath='{.data.AGENTOPS_DB_URL}' 2>/dev/null | base64 -d || echo "")
      if [ -n "$LIVE_DB_URL" ]; then
        SECRET_ARGS=(--set-string "secrets.AGENTOPS_DB_URL=$LIVE_DB_URL")
      fi
    fi
    # LOCAL overlay (values-local.yaml): deliberately enables local-only flags that
    # the committed prod defaults keep OFF (e.g. recording.isolationEnabled, R-1).
    # Passed AFTER values.yaml so it overrides; prod helm never passes this file.
    local LOCAL_ARGS=()
    if [ -f "$REPO_ROOT/infra/helm/agentops-${svc}/values-local.yaml" ]; then
      LOCAL_ARGS=(-f "$REPO_ROOT/infra/helm/agentops-${svc}/values-local.yaml")
      say "[$svc] applying local overlay values-local.yaml (kind-only overrides)"
    fi
    helm upgrade --install "agentops-${svc}" "$REPO_ROOT/infra/helm/agentops-${svc}" \
      -n "$APP_NS" ${SECRET_ARGS[@]:+"${SECRET_ARGS[@]}"} ${LOCAL_ARGS[@]:+"${LOCAL_ARGS[@]}"} --wait --timeout "${DEPLOY_TIMEOUT}s" >/tmp/agentops-helm-$svc.log 2>&1 || {
      heartbeat_stop
      err "[$svc] helm upgrade failed after ${DEPLOY_TIMEOUT}s; tail of log:"
      tail -20 /tmp/agentops-helm-$svc.log >&2
      err "[$svc] Pod events:"
      kubectl describe pods -n "$APP_NS" -l "app.kubernetes.io/name=agentops-${svc}" | tail -30 >&2
      return 1
    }
    heartbeat_stop
    local dt=$(( $(date +%s) - ROLLOUT_T0 ))
    ok "[$svc] helm upgrade in ${dt}s"
    return
  fi
  # Fast path: rollout restart + status (skips re-templating)
  say "[$svc] kubectl rollout restart (timeout ${DEPLOY_TIMEOUT}s)"
  ROLLOUT_T0=$(date +%s)
  heartbeat_start "$svc"
  kubectl rollout restart "${deps[@]}" -n "$APP_NS" >/dev/null
  for d in "${deps[@]}"; do
    if ! kubectl rollout status "$d" -n "$APP_NS" --timeout="${DEPLOY_TIMEOUT}s" >/dev/null; then
      heartbeat_stop
      err "[$svc] rollout timed out after ${DEPLOY_TIMEOUT}s"
      err "[$svc] Pod status:"
      kubectl get pods -n "$APP_NS" -l "app.kubernetes.io/name=agentops-${svc}" >&2
      err "[$svc] Recent events:"
      kubectl describe pods -n "$APP_NS" -l "app.kubernetes.io/name=agentops-${svc}" | grep -A5 "Events:" >&2
      return 1
    fi
  done
  heartbeat_stop
  local dt=$(( $(date +%s) - ROLLOUT_T0 ))
  ok "[$svc] rolled out in ${dt}s"
}

# ─── full deploy of one service (build + load + rollout) ─────────────────────
deploy_one() {
  local svc=$1
  if [ "$NO_BUILD" -ne 1 ]; then
    build_image "$svc" || return 1
    kind_load "$svc"   || return 1
  fi
  rollout "$svc" || return 1
}

# ─── main ────────────────────────────────────────────────────────────────────
preflight

T_TOTAL_START=$(date +%s)

# Build + kind-load all targets in parallel (each phase per-service is sequential
# because rollout depends on load, but services are independent of each other).
PIDS=()
for svc in "${TARGETS[@]}"; do
  ( deploy_one "$svc" ) &
  PIDS+=($!)
done

FAIL=0
for pid in "${PIDS[@]}"; do
  wait "$pid" || FAIL=1
done

T_TOTAL=$(( $(date +%s) - T_TOTAL_START ))

if [ "$FAIL" -ne 0 ]; then
  err "one or more services failed; see /tmp/agentops-build-*.log and /tmp/agentops-helm-*.log"
  exit 1
fi

ok "all done in ${T_TOTAL}s"

# Final state
say "Pod status:"
kubectl get pods -n "$APP_NS" --no-headers | grep -v Terminating
