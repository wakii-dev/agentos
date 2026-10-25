#!/usr/bin/env bash
# Fast redeploy for AgentOS v3 on the local kind cluster `agentos`.
#
# Usage:
#   ./scripts/deploy-fast.sh                      # all services in parallel
#   ./scripts/deploy-fast.sh api                  # API only
#   ./scripts/deploy-fast.sh api ui-v2            # API + Portal
#   ./scripts/deploy-fast.sh bff edge-gateway     # the two new tiers
#   ./scripts/deploy-fast.sh --helm api           # force helm upgrade (values/template changed)
#   ./scripts/deploy-fast.sh mcp-external-gateway # external MCP zone (ns agentos-external; always
#                                                 # a helm upgrade: its values are rendered data)
#   FAST_NO_BUILD=1 ./scripts/deploy-fast.sh      # skip docker build (just restart pods)
#
# What it does differently from a plain helm upgrade:
#   1. BuildKit on (cache reuse across rebuilds, parallel layer fetching).
#   2. build + kind-load + rollout in parallel across services.
#   3. Defaults to `kubectl rollout restart` (faster than `helm upgrade --wait`);
#      --helm is only needed when values.yaml / a template / a secret changed,
#      and it ALSO rolls the pods afterwards (a `:dev` tag never changes the spec).
#   4. Times each phase so a regression is obvious next time.
#
# ⚠ AgentOps v2 is LIVE on this machine (cluster `ho-agentops`, namespace
#   `ho-agentops`, host ports 80/443). This script targets ONLY the AgentOS v3
#   cluster and refuses to run against anything else — see assert_v3_target.
#
# Pre-requisites:
#   - kind cluster `agentos` running (infra/kind/cluster.yaml)
#   - helm releases agentos-{api,ui-v2,worker,bff,edge-gateway} installed once
#     (infra/helm/bootstrap/install-all.sh)
#   - a .dockerignore at repo root (this is what keeps images slim)

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLUSTER_NAME="${KIND_CLUSTER_NAME:-agentos}"
APP_NS="${APP_NAMESPACE:-agentos}"
EXT_NS="agentos-external"   # spec mcp-external-gateway: the external MCP zone's own namespace
KCTX="${KUBE_CONTEXT:-kind-agentos}"
IMAGE_PREFIX="agentos"
NO_BUILD="${FAST_NO_BUILD:-0}"
USE_HELM=0
SCRIPT_TIMEOUT="${DEPLOY_SCRIPT_TIMEOUT:-1800}"  # total script timeout

export DOCKER_BUILDKIT=1
export COMPOSE_DOCKER_CLI_BUILD=1

# ─── pretty print helpers ─────────────────────────────────────────────────────
say()   { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()    { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
warn()  { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
err()   { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }

# ─── HARD GUARD: never touch AgentOps v2 ─────────────────────────────────────
# Every v2 coordinate contains the token "agentops" (cluster ho-agentops,
# namespace ho-agentops, images agentops-*). A single `rollout restart` in that
# namespace would bounce a running production-like system, so this is a refusal,
# not a warning. It also pins the kube context by name AND by the cluster that
# context resolves to, because `kubectl config use-context` elsewhere must not be
# able to redirect this script.
assert_v3_target() {
  local blob="${CLUSTER_NAME}|${APP_NS}|${EXT_NS}|${KCTX}|${IMAGE_PREFIX}"
  case "$blob" in
    *agentops*)
      err "refusing to run: a target contains 'agentops' (AgentOps v2) → $blob"
      err "  This script only deploys AgentOS v3 (cluster/ns 'agentos')."
      exit 1 ;;
  esac
  if [ "$KCTX" != "kind-agentos" ]; then
    err "refusing to run: kube context must be 'kind-agentos', got '$KCTX'."; exit 1
  fi
  if [ "$CLUSTER_NAME" != "agentos" ]; then
    err "refusing to run: kind cluster must be 'agentos', got '$CLUSTER_NAME'."; exit 1
  fi
  if [ "$APP_NS" != "agentos" ]; then
    err "refusing to run: namespace must be 'agentos', got '$APP_NS'."; exit 1
  fi
  if [ "$EXT_NS" != "agentos-external" ]; then
    err "refusing to run: external zone namespace must be 'agentos-external', got '$EXT_NS'."; exit 1
  fi
  local ctx_cluster
  ctx_cluster="$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$KCTX\")].context.cluster}" 2>/dev/null || true)"
  if [ -n "$ctx_cluster" ] && [ "$ctx_cluster" != "kind-agentos" ]; then
    err "refusing to run: context '$KCTX' resolves to cluster '$ctx_cluster', expected kind-agentos."
    exit 1
  fi
}
assert_v3_target

# Every cluster call goes through these two, so the context can never be implicit.
kc()  { kubectl --context "$KCTX" "$@"; }
hlm() { helm --kube-context "$KCTX" "$@"; }

# ─── global script timeout ────────────────────────────────────────────────────
# >&- 2>&- closes inherited pipe FDs so `sleep` cannot hold open a pipe when the
# caller does `deploy-fast.sh 2>&1 | tail`; `exec sleep` replaces the subshell so
# killing the pid kills sleep directly (no orphan child).
(
  exec sleep "$SCRIPT_TIMEOUT"
) >&- 2>&- &
TIMEOUT_WATCHDOG_PID=$!
# `|| true`: under set -e a failing `wait` (143, the watchdog we just killed)
# would otherwise become the script's exit status — every successful deploy
# exited 143.
trap 'kill $TIMEOUT_WATCHDOG_PID 2>/dev/null || true; wait $TIMEOUT_WATCHDOG_PID 2>/dev/null || true' EXIT

# ─── parse args ───────────────────────────────────────────────────────────────
ALL_TARGETS=(api ui-v2 worker bff edge-gateway)
# Not in `all`: the external MCP zone is its own release/namespace and is redeployed on purpose.
EXTRA_TARGETS=(mcp-external-gateway)
TARGETS=()
for arg in "$@"; do
  case "$arg" in
    --helm)      USE_HELM=1 ;;
    --no-build)  NO_BUILD=1 ;;
    api|ui-v2|worker|bff|edge-gateway|mcp-external-gateway|all) TARGETS+=("$arg") ;;
    *) err "unknown arg: $arg (targets: ${ALL_TARGETS[*]} ${EXTRA_TARGETS[*]} all)"; exit 1 ;;
  esac
done
if [ ${#TARGETS[@]} -eq 0 ] || [[ " ${TARGETS[*]} " == *" all "* ]]; then
  TARGETS=("${ALL_TARGETS[@]}")
fi

# ─── HARD GUARD: --helm never renders placeholder secrets (TD-1630) ─────────
# A chart whose values.yaml carries `REPLACE-ME…` secret placeholders renders
# {release}-secret straight from values; its real values live ONLY in the
# gitignored infra/helm/<chart>/secret.yaml. A git worktree does not have that
# file, so `helm upgrade` without it OVERWRITES the live Secret with placeholders
# (2026-10-22/23: worker CrashLoop, api lost AGENTOPS_VAULT_KEY). The old
# "carry the live AGENTOS_DB_URL forward" fallback saved one key and silently
# clobbered the rest. No partial rescue: refuse, name every service + path.
# Charts that keep live keys themselves (bff: `secrets: {}` + lookup) pass.
chart_needs_secret_file() {
  grep -Eq '^[[:space:]]*[A-Za-z0-9_]+:[[:space:]]*"?REPLACE-ME' "$1/values.yaml" 2>/dev/null
}
assert_helm_secrets() {
  [ "$USE_HELM" -eq 1 ] || return 0
  local svc chart missing=0
  for svc in "${TARGETS[@]}"; do
    chart="$REPO_ROOT/infra/helm/${IMAGE_PREFIX}-${svc}"
    if chart_needs_secret_file "$chart" && [ ! -f "$chart/secret.yaml" ]; then
      err "[$svc] refusing --helm: missing $chart/secret.yaml"
      missing=1
    fi
  done
  if [ "$missing" -ne 0 ]; then
    err "  helm upgrade would overwrite the live Secret with values.yaml placeholders."
    err "  Copy secret.yaml from the main checkout (or secret.yaml.example + real values),"
    err "  or drop --helm: a plain rollout restart never touches the Secret."
    exit 1
  fi
}
assert_helm_secrets

# ─── pre-flight ──────────────────────────────────────────────────────────────
preflight() {
  command -v docker  >/dev/null || { err "docker not in PATH"; exit 1; }
  command -v kind    >/dev/null || { err "kind not in PATH"; exit 1; }
  command -v kubectl >/dev/null || { err "kubectl not in PATH"; exit 1; }
  if ! kind get clusters 2>/dev/null | grep >/dev/null -x "$CLUSTER_NAME"; then
    err "kind cluster '$CLUSTER_NAME' is not running."
    err "  Bring it up: bash infra/helm/bootstrap/install-all.sh"
    exit 1
  fi
  if ! kc get ns "$APP_NS" >/dev/null 2>&1; then
    err "namespace '$APP_NS' not found in cluster '$CLUSTER_NAME'"
    exit 1
  fi
  if [ ! -f "$REPO_ROOT/.dockerignore" ]; then
    warn ".dockerignore missing — images will include node_modules, target/ and caches."
  fi
}

# ─── external MCP zone (spec mcp-external-gateway T-3) ─────────────────────────
# One image (the generic vendor-rest adapter; its Dockerfile builds from the agentos-mcps
# template root), then ALWAYS a helm upgrade: the chart's values ARE data (allow-list,
# servers, profiles/catalogs via data/ symlinks) and its gateway needs the realm's PUBLIC
# JWKS as a file (the zone has no egress to Keycloak, R-3). Then roll every pod (`:dev`).
EXT_RELEASE="agentos-mcp-external-gateway"
EXT_IMAGE="agentos-mcp-vendor-rest:dev"
EXT_DEPLOYS=(deployment/agentos-mcp-external-gateway deployment/agentos-mcp-ext-adapter
             deployment/agentos-mcp-ext-proxy deployment/vendor-mock)
build_external() {
  local ctx="$REPO_ROOT/connectors/agentos-mcps-template"
  say "[mcp-external-gateway] docker build → $EXT_IMAGE"
  local t0; t0=$(date +%s)
  docker build -t "$EXT_IMAGE" -f "$ctx/servers/vendor-rest/Dockerfile" "$ctx" --progress=plain \
    >"/tmp/agentos-build-mcp-external-gateway.log" 2>&1 || {
    err "[mcp-external-gateway] build failed; tail of log:"
    tail -20 "/tmp/agentos-build-mcp-external-gateway.log" >&2
    return 1
  }
  ok "[mcp-external-gateway] built in $(( $(date +%s) - t0 ))s"
  kind load docker-image "$EXT_IMAGE" --name "$CLUSTER_NAME" >/dev/null 2>&1
  ok "[mcp-external-gateway] loaded into $CLUSTER_NAME"
}
rollout_external() {
  local chart="$REPO_ROOT/infra/helm/$EXT_RELEASE"
  local jwks; jwks="$(mktemp)"
  # Public signing keys of realm agentos through the ingress (no secret involved).
  curl -sfk --max-time 15 --resolve agentos.test:8443:127.0.0.1 \
    https://agentos.test:8443/auth/realms/agentos/protocol/openid-connect/certs >"$jwks" || {
    err "[mcp-external-gateway] cannot fetch the realm JWKS through the ingress"; rm -f "$jwks"; return 1
  }
  say "[mcp-external-gateway] helm upgrade --install (ns $EXT_NS, timeout ${DEPLOY_TIMEOUT}s)"
  hlm upgrade --install "$EXT_RELEASE" "$chart" -n "$EXT_NS" --create-namespace \
    -f "$chart/values.yaml" -f "$chart/values-local.yaml" --set-file "gatewayJwks=$jwks" \
    --wait --timeout "${DEPLOY_TIMEOUT}s" >"/tmp/agentos-helm-mcp-external-gateway.log" 2>&1 || {
    err "[mcp-external-gateway] helm upgrade failed; tail of log:"
    grep -v 'symbolic link' "/tmp/agentos-helm-mcp-external-gateway.log" | tail -20 >&2
    kc get pods -n "$EXT_NS" >&2
    rm -f "$jwks"; return 1
  }
  rm -f "$jwks"
  kc rollout restart "${EXT_DEPLOYS[@]}" -n "$EXT_NS" >/dev/null
  local d
  for d in "${EXT_DEPLOYS[@]}"; do
    kc rollout status "$d" -n "$EXT_NS" --timeout="${DEPLOY_TIMEOUT}s" >/dev/null || {
      err "[mcp-external-gateway] $d did not roll out"; kc get pods -n "$EXT_NS" >&2; return 1; }
  done
  ok "[mcp-external-gateway] rolled out in ns $EXT_NS"
}

# ─── build a single service ──────────────────────────────────────────────────
build_image() {
  local svc=$1
  local dockerfile="$REPO_ROOT/infra/docker/${svc}.Dockerfile"
  local tag="${IMAGE_PREFIX}-${svc}:dev"
  if [ ! -f "$dockerfile" ]; then
    err "missing Dockerfile: $dockerfile"; return 1
  fi
  say "[$svc] docker build → $tag"
  local t0; t0=$(date +%s)
  docker build -t "$tag" -f "$dockerfile" "$REPO_ROOT" --progress=plain \
    >"/tmp/agentos-build-$svc.log" 2>&1 || {
    err "[$svc] build failed; tail of log:"
    tail -20 "/tmp/agentos-build-$svc.log" >&2
    return 1
  }
  ok "[$svc] built in $(( $(date +%s) - t0 ))s"
}

# ─── load image into kind ────────────────────────────────────────────────────
kind_load() {
  local svc=$1
  local tag="${IMAGE_PREFIX}-${svc}:dev"
  say "[$svc] kind load → $CLUSTER_NAME"
  local t0; t0=$(date +%s)
  kind load docker-image "$tag" --name "$CLUSTER_NAME" >/dev/null 2>&1
  ok "[$svc] loaded in $(( $(date +%s) - t0 ))s"
}

# ─── heartbeat: print pod status every N seconds while waiting ────────────────
HEARTBEAT_PID=0
heartbeat_start() {
  local svc=$1
  local interval="${HEARTBEAT_INTERVAL:-10}"
  (
    # Reopen stdout/stderr on the tty (bypasses the caller's pipe) or /dev/null.
    if ! exec > /dev/tty 2>&1; then exec > /dev/null 2>&1; fi
    while true; do
      sleep "$interval"
      local status
      status=$(kubectl --context "$KCTX" get pods -n "$APP_NS" \
        -l "app.kubernetes.io/name=${IMAGE_PREFIX}-${svc}" --no-headers 2>/dev/null \
        | awk '{printf "%s:%s ", $1, $3}')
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

# ─── rollout ─────────────────────────────────────────────────────────────────
DEPLOY_TIMEOUT="${DEPLOY_TIMEOUT:-300}"

rollout() {
  local svc=$1
  local deps=()
  case "$svc" in
    api)          deps=(deployment/agentos-api) ;;
    ui-v2)        deps=(deployment/agentos-ui-v2) ;;
    # The worker release owns TWO deployments: the Temporal worker and the
    # browser pool (agentos-worker-browser). Restarting only the first leaves the
    # pool on the old image — a silent version skew across the record/replay
    # boundary, so both always roll together.
    worker)       deps=(deployment/agentos-worker deployment/agentos-worker-browser) ;;
    bff)          deps=(deployment/agentos-bff) ;;
    edge-gateway) deps=(deployment/agentos-edge-gateway) ;;
  esac

  if [ "$USE_HELM" -eq 1 ]; then
    say "[$svc] helm upgrade --install (timeout ${DEPLOY_TIMEOUT}s)"
    ROLLOUT_T0=$(date +%s)
    heartbeat_start "$svc"
    local chart="$REPO_ROOT/infra/helm/${IMAGE_PREFIX}-${svc}"
    # The chart's gitignored secret.yaml (real values). assert_helm_secrets has
    # already refused the run if a chart that needs it lacks it (TD-1630).
    local SECRET_ARGS=()
    if [ -f "$chart/secret.yaml" ]; then
      SECRET_ARGS=(-f "$chart/secret.yaml")
      say "[$svc] loading secrets from secret.yaml (gitignored)"
    fi
    # LOCAL overlay: kind-only sizing/flags. Passed AFTER values.yaml so it wins;
    # a prod release never passes this file.
    local LOCAL_ARGS=()
    if [ -f "$chart/values-local.yaml" ]; then
      LOCAL_ARGS=(-f "$chart/values-local.yaml")
      say "[$svc] applying values-local.yaml (kind-only overrides)"
    fi
    hlm upgrade --install "${IMAGE_PREFIX}-${svc}" "$chart" \
      -n "$APP_NS" ${SECRET_ARGS[@]:+"${SECRET_ARGS[@]}"} ${LOCAL_ARGS[@]:+"${LOCAL_ARGS[@]}"} \
      --wait --timeout "${DEPLOY_TIMEOUT}s" >"/tmp/agentos-helm-$svc.log" 2>&1 || {
      heartbeat_stop
      err "[$svc] helm upgrade failed after ${DEPLOY_TIMEOUT}s; tail of log:"
      tail -20 "/tmp/agentos-helm-$svc.log" >&2
      err "[$svc] Pod events:"
      kc describe pods -n "$APP_NS" -l "app.kubernetes.io/name=${IMAGE_PREFIX}-${svc}" | tail -30 >&2
      return 1
    }
    heartbeat_stop
    ok "[$svc] helm upgrade in $(( $(date +%s) - ROLLOUT_T0 ))s"
    # Fall through to the restart (TD-0454): the image tag is a fixed `:dev` with
    # pullPolicy Never, so a values-only upgrade often leaves the Deployment spec
    # unchanged and helm reports success without rolling a single pod — the new
    # image (or a changed Secret without a checksum annotation) never goes live.
  fi

  # Fast path: rollout restart + status (skips re-templating).
  say "[$svc] kubectl rollout restart (timeout ${DEPLOY_TIMEOUT}s)"
  ROLLOUT_T0=$(date +%s)
  heartbeat_start "$svc"
  kc rollout restart "${deps[@]}" -n "$APP_NS" >/dev/null
  for d in "${deps[@]}"; do
    if ! kc rollout status "$d" -n "$APP_NS" --timeout="${DEPLOY_TIMEOUT}s" >/dev/null; then
      heartbeat_stop
      err "[$svc] rollout timed out after ${DEPLOY_TIMEOUT}s"
      kc get pods -n "$APP_NS" -l "app.kubernetes.io/name=${IMAGE_PREFIX}-${svc}" >&2
      kc describe pods -n "$APP_NS" -l "app.kubernetes.io/name=${IMAGE_PREFIX}-${svc}" | grep -A5 "Events:" >&2
      return 1
    fi
  done
  heartbeat_stop
  ok "[$svc] rolled out in $(( $(date +%s) - ROLLOUT_T0 ))s"
}

# ─── full deploy of one service ──────────────────────────────────────────────
deploy_one() {
  local svc=$1
  if [ "$svc" = "mcp-external-gateway" ]; then
    if [ "$NO_BUILD" -ne 1 ]; then build_external || return 1; fi
    rollout_external || return 1
    return 0
  fi
  if [ "$NO_BUILD" -ne 1 ]; then
    build_image "$svc" || return 1
    kind_load "$svc"   || return 1
  fi
  rollout "$svc" || return 1
}

# ─── main ────────────────────────────────────────────────────────────────────
preflight
say "target: cluster=$CLUSTER_NAME ns=$APP_NS context=$KCTX images=${IMAGE_PREFIX}-*:dev"

T_TOTAL_START=$(date +%s)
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
  err "one or more services failed; see /tmp/agentos-build-*.log and /tmp/agentos-helm-*.log"
  exit 1
fi
ok "all done in ${T_TOTAL}s"

say "Pod status:"
kc get pods -n "$APP_NS" --no-headers | grep -v Terminating || true
if [[ " ${TARGETS[*]} " == *" mcp-external-gateway "* ]]; then
  kc get pods -n "$EXT_NS" --no-headers | grep -v Terminating || true
fi
say "Verify through the ingress (no /etc/hosts edit needed):"
echo "  curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz"
