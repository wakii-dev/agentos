#!/usr/bin/env bash
# Fast redeploy for AgentOS v3 on the dev EKS cluster — the ONE dev/E2E environment (rule G13;
# spec dev-env-eks R-2/T-10). The local kind path was removed 2026-10-30 (GitLab #1579).
#
# Usage:
#   ./scripts/deploy-fast.sh                      # all services in parallel
#   ./scripts/deploy-fast.sh api                  # API only
#   ./scripts/deploy-fast.sh api ui-v2            # API + Portal
#   ./scripts/deploy-fast.sh bff edge-gateway     # the two new tiers
#   ./scripts/deploy-fast.sh --helm api           # helm upgrade (values/template/secret changed)
#   FAST_NO_BUILD=1 ./scripts/deploy-fast.sh      # skip the build: point at this commit's pushed
#                                                 # tag (must exist) + rollout restart
#   ./scripts/deploy-fast.sh mcp-vendor-rest      # the external-zone MCP adapter: build + push
#       only (also part of `all`); no dev chart runs it yet, prod pulls the same tag.
#   ./scripts/deploy-fast.sh e2e                  # the in-cluster E2E RUNNER image only (build +
#       push, no rollout; ref → tmp/dev-eks/e2e-image.ref; repo DEV_EKS_E2E_IMAGE_REPO —
#       scripts/lib/e2e-incluster.sh). Used by `e2e-local.sh --in-cluster`.
#   `--target eks` is still accepted (the only target; scripts/ci/deploy-eks.sh passes it).
#
# Every image is built by the IN-CLUSTER BuildKit (scripts/lib/eks-builder.sh — no local
# daemon), pushed to ECR <DEV_EKS_ECR_PREFIX>/agentos-<svc>:dev-<sha12>, then `kubectl set
# image` (+ --helm: values.yaml + values-local.yaml + values-dev-eks.yaml + host values from
# DEV_EKS_HOST). Context eks-agentos-dev from its own kubeconfig (DEV_EKS_KUBECONFIG, default
# ~/.kube/agentos-eks-dev.yaml); AWS profile DEV_EKS_AWS_PROFILE (default agentos-dev), or
# DEV_EKS_REGISTRY + DEV_EKS_REGISTRY_AUTH_FILE (CI, no AWS CLI) and EKS_BUILDER_USE_EXISTING=1.
#
# ⚠ AgentOps v2 (a different product) is LIVE on the developer machine (cluster
#   `ho-agentops`). This script refuses any target that names it — see assert_v3_target.
#
# Pre-requisites: install-all.sh --target eks ran once (namespaces, infra, releases
# agentos-{api,ui-v2,worker,bff,edge-gateway}, the builder); the docker CLI + buildx plugin
# (clients only); a .dockerignore at repo root (keeps images slim).

set -euo pipefail
# The CI deploy died here twice with no message, 2 s in, before any output (pipelines 59195,
# 59333, #2228). -E lets the ERR trap fire inside functions and sourced libs too; the trap
# names file:line and the unexpanded command (BASH_COMMAND), so no secret value is printed.
set -E
trap 'printf "\033[1;31m ✗\033[0m %s:%s exited %s: %s\n" "${BASH_SOURCE[0]##*/}" "$LINENO" "$?" "$BASH_COMMAND" >&2' ERR

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=lib/sandbox-targets.sh
. "$REPO_ROOT/scripts/lib/sandbox-targets.sh"

# --target: only `eks` exists (kept so existing callers keep working); anything else is refused.
_prev=""
for _a in "$@"; do
  _t=""
  case "$_a" in --target=*) _t="${_a#--target=}" ;; esac
  [ "$_prev" = "--target" ] && _t="$_a"
  if [ -n "$_t" ] && [ "$_t" != eks ]; then
    printf '\033[1;31m ✗\033[0m --target %s: the only target is eks (the kind path was removed, GitLab #1579)\n' "$_t" >&2
    exit 1
  fi
  _prev="$_a"
done
APP_NS="agentos"
KCTX="eks-agentos-dev"
KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
export KUBECONFIG
# shellcheck source=lib/dev-eks.sh
. "$REPO_ROOT/scripts/lib/dev-eks.sh"
dev_eks_check_host
IMAGE_PREFIX="agentos"
NO_BUILD="${FAST_NO_BUILD:-0}"
USE_HELM=0
SCRIPT_TIMEOUT="${DEPLOY_SCRIPT_TIMEOUT:-1800}"  # total script timeout

# ─── pretty print helpers ─────────────────────────────────────────────────────
say()   { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
ok()    { printf "\033[1;32m ✓\033[0m %s\n" "$*"; }
warn()  { printf "\033[1;33m !\033[0m %s\n" "$*" >&2; }
err()   { printf "\033[1;31m ✗\033[0m %s\n" "$*" >&2; }

# ─── HARD GUARD: never touch AgentOps v2 ─────────────────────────────────────
# Every v2 coordinate contains the token "agentops". A single `rollout restart` in that
# namespace would bounce a running system, so this is a refusal, not a warning. The context is
# pinned by name AND by the cluster it resolves to (scripts/lib/sandbox-targets.sh), so
# `kubectl config use-context` elsewhere cannot redirect this script.
assert_v3_target() {
  local blob="${APP_NS}|${KCTX}|${IMAGE_PREFIX}"
  case "$blob" in
    *agentops*)
      err "refusing to run: a target contains 'agentops' (AgentOps v2) → $blob"
      err "  This script only deploys AgentOS v3 (ns 'agentos')."
      exit 1 ;;
  esac
  [ "$KCTX" = "eks-agentos-dev" ] || { err "refusing to run: context must be 'eks-agentos-dev', got '$KCTX'."; exit 1; }
  [ "$APP_NS" = "agentos" ] || { err "refusing to run: namespace must be 'agentos', got '$APP_NS'."; exit 1; }
  # Strict: the context must exist and resolve to the dev cluster.
  assert_sandbox_context "$KCTX" "$APP_NS"
}
assert_v3_target

# Every cluster call goes through these two, so the context can never be implicit.
kc()  { kube_run "$KCTX" "$@"; }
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
trap 'kill $TIMEOUT_WATCHDOG_PID 2>/dev/null || true; wait $TIMEOUT_WATCHDOG_PID 2>/dev/null || true
      eks_docker_config_cleanup; true' EXIT

# ─── parse args ───────────────────────────────────────────────────────────────
ALL_TARGETS=(api ui-v2 worker bff edge-gateway mcp-vendor-rest)
# In `all` but build + push only (same tag as the apps, never rolled out here): the external MCP
# zone is not on dev EKS yet (TD-2310); prod pulls this tag (scripts/deploy/lib/helm-args.sh).
BUILD_ONLY_TARGETS=(mcp-vendor-rest)
# Not in `all`: the in-cluster E2E runner image (built on purpose, never rolled out).
EXTRA_TARGETS=(e2e)
TARGETS=()
_skip_next=0
for arg in "$@"; do
  if [ "$_skip_next" -eq 1 ]; then _skip_next=0; continue; fi
  case "$arg" in
    --target)    _skip_next=1 ;;   # value already read above
    --target=*)  ;;
    --helm)      USE_HELM=1 ;;
    --no-build)  NO_BUILD=1 ;;
    api|ui-v2|worker|bff|edge-gateway|mcp-vendor-rest|e2e|all) TARGETS+=("$arg") ;;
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
# The chart's real-values file on dev EKS: a file of ITS OWN under tmp/dev-eks/secrets/
# (gitignored, written by install-all.sh --target eks from the env's bootstrap Secret).
secret_file_for() {   # $1 = service
  echo "$REPO_ROOT/tmp/dev-eks/secrets/${IMAGE_PREFIX}-$1.secret.yaml"
}
assert_helm_secrets() {
  [ "$USE_HELM" -eq 1 ] || return 0
  local svc chart missing=0
  for svc in "${TARGETS[@]}"; do
    chart="$REPO_ROOT/infra/helm/${IMAGE_PREFIX}-${svc}"
    if chart_needs_secret_file "$chart" && [ ! -f "$(secret_file_for "$svc")" ]; then
      err "[$svc] refusing --helm: missing $(secret_file_for "$svc")"
      missing=1
    fi
  done
  if [ "$missing" -ne 0 ]; then
    err "  helm upgrade would overwrite the live Secret with values.yaml placeholders."
    err "  Run install-all.sh --target eks once from this checkout (it writes these files from the"
    err "  env's bootstrap Secret), or drop --helm: a plain rollout never touches the Secret."
    exit 1
  fi
}
assert_helm_secrets
# dev EKS authenticates against the CI realm (spec dev-env-eks R-9): a --helm run renders the
# BFF client from tmp/dev-eks/secrets/oidc-bff-client.json — check it before any build/push.
if [ "$USE_HELM" -eq 1 ]; then dev_eks_oidc_client; fi

# ─── pre-flight ──────────────────────────────────────────────────────────────
preflight() {
  # docker = the CLI + buildx plugin only (clients of the in-cluster builder, T-10).
  command -v docker  >/dev/null || { err "docker CLI not in PATH"; exit 1; }
  [ -n "${DEV_EKS_REGISTRY_AUTH_FILE:-}" ] || command -v aws >/dev/null \
    || { err "aws CLI not in PATH (spec dev-env-eks T-1)"; exit 1; }
  command -v git     >/dev/null || { err "git not in PATH (image tag = commit)"; exit 1; }
  command -v kubectl >/dev/null || { err "kubectl not in PATH"; exit 1; }
  kc get ns "$APP_NS" >/dev/null 2>&1 || {
    err "namespace '$APP_NS' not found on $KCTX — run: bash infra/helm/bootstrap/install-all.sh --target eks"; exit 1; }
  [ -f "$REPO_ROOT/.dockerignore" ] || warn ".dockerignore missing — images will include node_modules, target/ and caches."
}

# ─── dev EKS: registry, build+push, image ref (spec dev-env-eks T-3) ─────────
# Registry host from the AWS API (scripts/lib/dev-eks.sh — never in the repo: it
# carries the account id); repositories <prefix>/agentos-<svc> (DevOps prefix frt/agentos).
EKS_TAG=""
eks_image() { echo "$(ecr_repo "${IMAGE_PREFIX}-$1"):$EKS_TAG"; }

is_build_only() { [[ " ${BUILD_ONLY_TARGETS[*]} " == *" $1 "* ]]; }

# Dockerfile + build context: infra/docker/<svc>.Dockerfile on the repo root, except the
# vendor-rest adapter, whose COPY paths are relative to its own MCP repo (the template).
MCPS_TEMPLATE="connectors/agentos-mcps-template"
build_source() {   # build_source <svc> → "<dockerfile> <context>", repo-relative
  case "$1" in
    mcp-vendor-rest) echo "$MCPS_TEMPLATE/servers/vendor-rest/Dockerfile $MCPS_TEMPLATE" ;;
    *)               echo "infra/docker/$1.Dockerfile ." ;;
  esac
}

build_push_eks() {   # build_push_eks <svc> [<image ref>] — via eks_build_push (in-cluster)
  local svc=$1 img="${2:-}" src
  src="$(build_source "$svc")"
  local dockerfile="$REPO_ROOT/${src% *}" context="$REPO_ROOT/${src#* }"
  [ -f "$dockerfile" ] || { err "missing Dockerfile: $dockerfile"; return 1; }
  [ -n "$img" ] || img="$(eks_image "$svc")"
  say "[$svc] in-cluster build linux/amd64 --push → ${img#"$ECR_REGISTRY"/}"
  local t0; t0=$(date +%s)
  eks_build_push "$dockerfile" "${context%/.}" "$img" "/tmp/agentos-build-$svc.log" || {
    err "[$svc] build/push failed; tail of log:"
    tail -20 "/tmp/agentos-build-$svc.log" >&2
    if grep -qiE 'denied|not authorized|repository .* does not exist|name unknown' "/tmp/agentos-build-$svc.log"; then
      err "[$svc] the registry refused the push to ${img%:*} — the repository must exist and allow"
      err "       ecr:PutImage for this role (we cannot create repos). For e2e set DEV_EKS_E2E_IMAGE_REPO"
      err "       to an existing repo, e.g. DEV_EKS_E2E_IMAGE_REPO=frt/agentos/agentos-worker."
    fi
    return 1
  }
  ok "[$svc] built + pushed in $(( $(date +%s) - t0 ))s"
}

# The in-cluster E2E runner (scripts/lib/e2e-incluster.sh): build + push only, tag e2e-<tag>
# (so it can share an existing repo), ref recorded for the launcher. Never rolled out.
build_push_e2e() {
  # shellcheck source=lib/e2e-incluster.sh
  . "$REPO_ROOT/scripts/lib/e2e-incluster.sh"
  local img="$ECR_REGISTRY/$DEV_EKS_E2E_IMAGE_REPO:e2e-$EKS_TAG"
  build_push_eks e2e "$img" || return 1
  mkdir -p "$(dirname "$E2E_IMAGE_REF_FILE")"
  echo "$img" >"$E2E_IMAGE_REF_FILE"
  ok "[e2e] runner image ref → ${E2E_IMAGE_REF_FILE#"$REPO_ROOT"/}"
}

# ─── heartbeat: print pod status every N seconds while waiting ────────────────
# Pods carry `app: <helm release>` (the charts' deployment selector), NOT
# app.kubernetes.io/name (only bff/edge-gateway also set it): selecting by the latter printed
# "No resources found" and hid the cause of every failed rollout (#2625). The worker release
# owns a second deployment, <release>-browser, with its own `app` value.
pod_selector() {
  case "$1" in
    worker) echo "app in (${IMAGE_PREFIX}-worker,${IMAGE_PREFIX}-worker-browser)" ;;
    *)      echo "app=${IMAGE_PREFIX}-$1" ;;
  esac
}
# Failure evidence: pods, events, init-container statuses, and the last 30 log lines of each
# not-ready init container (a pod stuck in `migrate-db` shows only Init:* in `get pods`).
diagnose_pods() {
  local sel pod ic restarts
  sel="$(pod_selector "$1")"
  kc get pods -n "$APP_NS" -l "$sel" >&2 || true
  kc describe pods -n "$APP_NS" -l "$sel" | grep -A5 "Events:" >&2 || true
  for pod in $(kc get pods -n "$APP_NS" -l "$sel" -o name 2>/dev/null || true); do
    kc get "$pod" -n "$APP_NS" -o jsonpath='{range .status.initContainerStatuses[*]}{.name}{" ready="}{.ready}{" restarts="}{.restartCount}{" state="}{.state}{"\n"}{end}' >&2 || true
    ic="$(kc get "$pod" -n "$APP_NS" -o jsonpath='{.status.initContainerStatuses[?(@.ready==false)].name}' 2>/dev/null || true)"
    ic="${ic%% *}"
    [ -n "$ic" ] || continue
    restarts="$(kc get "$pod" -n "$APP_NS" -o jsonpath="{.status.initContainerStatuses[?(@.name==\"$ic\")].restartCount}" 2>/dev/null || true)"
    err "[$1] $pod init container $ic not ready: last 30 log lines"
    kc logs "$pod" -n "$APP_NS" -c "$ic" --tail=30 >&2 || true
    if [ "${restarts:-0}" -gt 0 ]; then
      err "[$1] $pod init container $ic: previous run, last 30 log lines"
      kc logs "$pod" -n "$APP_NS" -c "$ic" --previous --tail=30 >&2 || true
    fi
  done
}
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
        -l "$(pod_selector "$svc")" --no-headers 2>/dev/null \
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
    # The chart's gitignored real-values file. assert_helm_secrets has already refused the
    # run if a chart that needs it lacks it (TD-1630).
    local SECRET_ARGS=() secret_file host_values="$REPO_ROOT/tmp/dev-eks/host-values/${IMAGE_PREFIX}-$svc.yaml"
    # First: for bff this also (re)writes its secret values file (the OIDC client secret).
    mkdir -p "$(dirname "$host_values")"
    dev_eks_host_values "$svc" "$host_values"
    secret_file="$(secret_file_for "$svc")"
    if [ -f "$secret_file" ]; then
      SECRET_ARGS=(-f "$secret_file")
      say "[$svc] loading secrets from $(basename "$secret_file") (gitignored)"
    fi
    # Overlays AFTER values.yaml so they win — the same layering as install-all.sh --target eks:
    # values-local (shared sandbox wiring) → values-dev-eks → host values, + the image ref.
    # --force-conflicts: helm reclaims .image from an earlier `kubectl set image` (SSA).
    local LOCAL_ARGS=(--force-conflicts -f "$chart/values-local.yaml" -f "$chart/values-dev-eks.yaml" -f "$host_values"
                      --set "image.repository=$(ecr_repo "${IMAGE_PREFIX}-$svc")" --set-string "image.tag=$EKS_TAG")
    [ "$svc" = "worker" ] && LOCAL_ARGS+=(--set "browserWorker.image.repository=$(ecr_repo "${IMAGE_PREFIX}-worker")"
                                          --set-string "browserWorker.image.tag=$EKS_TAG")
    say "[$svc] applying values-local + values-dev-eks + host $DEV_EKS_HOST"
    hlm upgrade --install "${IMAGE_PREFIX}-${svc}" "$chart" \
      -n "$APP_NS" ${SECRET_ARGS[@]:+"${SECRET_ARGS[@]}"} ${LOCAL_ARGS[@]:+"${LOCAL_ARGS[@]}"} \
      --wait --timeout "${DEPLOY_TIMEOUT}s" >"/tmp/agentos-helm-$svc.log" 2>&1 || {
      heartbeat_stop
      err "[$svc] helm upgrade failed after ${DEPLOY_TIMEOUT}s; tail of log:"
      tail -20 "/tmp/agentos-helm-$svc.log" >&2
      err "[$svc] Pod state:"
      diagnose_pods "$svc"
      return 1
    }
    heartbeat_stop
    ok "[$svc] helm upgrade in $(( $(date +%s) - ROLLOUT_T0 ))s"
    # Fall through to `set image` + status: the tag is set already, so this only waits —
    # and with --no-build it also restarts (a changed Secret has no checksum annotation).
  fi

  # Fast path: set image + status (skips re-templating).
  ROLLOUT_T0=$(date +%s)
  # A new tag per commit: point every container (incl. init containers, which run the
  # same image) at it — that change itself rolls the pods; no restart needed.
  say "[$svc] kubectl set image → ${IMAGE_PREFIX}-$svc:$EKS_TAG (timeout ${DEPLOY_TIMEOUT}s)"
  heartbeat_start "$svc"
  local d
  for d in "${deps[@]}"; do
    kc set image "$d" -n "$APP_NS" "*=$(eks_image "$svc")" >/dev/null
  done
  # --no-build = "just restart" (header): an unchanged tag rolls nothing by itself.
  [ "$NO_BUILD" -eq 1 ] && kc rollout restart "${deps[@]}" -n "$APP_NS" >/dev/null
  for d in "${deps[@]}"; do
    if ! kc rollout status "$d" -n "$APP_NS" --timeout="${DEPLOY_TIMEOUT}s" >/dev/null; then
      heartbeat_stop
      err "[$svc] rollout timed out after ${DEPLOY_TIMEOUT}s"
      diagnose_pods "$svc"
      return 1
    fi
  done
  heartbeat_stop
  ok "[$svc] rolled out in $(( $(date +%s) - ROLLOUT_T0 ))s"
}

# ─── full deploy of one service ──────────────────────────────────────────────
deploy_one() {
  local svc=$1
  if [ "$svc" = "e2e" ]; then build_push_e2e; return; fi
  if is_build_only "$svc"; then
    if [ "$NO_BUILD" -eq 1 ]; then ok "[$svc] build-only image: nothing to roll out"; return 0; fi
    build_push_eks "$svc"; return
  fi
  if [ "$NO_BUILD" -ne 1 ]; then
    build_push_eks "$svc" || return 1
  elif ! ecr_tag_exists "${IMAGE_PREFIX}-$svc" "$EKS_TAG"; then
    # --no-build points the pods at THIS checkout's tag: unpushed ⇒ ImagePullBackOff
    # until the rollout timeout. A dirty tree's tag is new on every run (never pushed).
    err "[$svc] --no-build: ${IMAGE_PREFIX}-$svc:$EKS_TAG is not in the registry — build it (drop --no-build) or deploy a pushed commit"
    return 1
  fi
  rollout "$svc" || return 1
}

# ─── main ────────────────────────────────────────────────────────────────────
preflight
ecr_login
[ "$NO_BUILD" -eq 1 ] || eks_builder_ensure "$KCTX"   # in-cluster BuildKit, fail loud (T-10)
EKS_TAG="$(ecr_git_tag "$REPO_ROOT")"
ok "registry resolved; tag $EKS_TAG"
say "target: dev EKS ns=$APP_NS context=$KCTX images=$DEV_EKS_ECR_PREFIX/${IMAGE_PREFIX}-<svc>:$EKS_TAG"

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
say "Verify through the ingress (no /etc/hosts edit needed):"
echo "  kubectl --context $KCTX port-forward -n ingress-nginx svc/ingress-nginx-controller 18443:443 &"
echo "  curl -sk --connect-to $DEV_EKS_HOST:443:127.0.0.1:18443 https://$DEV_EKS_HOST/api/healthz"
