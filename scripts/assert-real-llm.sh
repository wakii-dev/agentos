#!/usr/bin/env bash
# scripts/assert-real-llm.sh — fail loud when the in-cluster AI path is NOT a real model.
#
# TD-0457 / rules §7.1: golden and real-model E2E lanes are a quality gate only when
# the pods behind the ingress call a real model. `llm-sim` (infra/kind/llm-sim.yaml)
# exists for PLATFORM perf testing; a pod left pointing at it makes every golden run
# green-by-construction. This reads the LIVE pod env (not the chart values — a live
# `kubectl set env` or the perf overlay wins over the file) and exits non-zero if any
# LLM_BASE_URL_* of the api or worker points at the simulator, or if none is set.
#
# Usage:  bash scripts/assert-real-llm.sh            # api + worker on dev EKS
#         ASSERT_LLM_DEPLOYS="agentos-api" bash scripts/assert-real-llm.sh
# Exit:   0 real model · 1 simulator / no LLM env · 2 cannot read the pod env
# Read-only: only `kubectl exec … env`. Context is pinned to eks-agentos-dev (the one dev env,
# G13; kind removed — GitLab #1579), checked against scripts/lib/sandbox-targets.sh, and the
# script refuses any v2 (`*agentops*`) coordinate.
set -uo pipefail

KCTX="eks-agentos-dev"
KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
export KUBECONFIG
APP_NS="${APP_NAMESPACE:-agentos}"
DEPLOYS="${ASSERT_LLM_DEPLOYS:-agentos-api agentos-worker}"
SIM_PATTERN="${ASSERT_LLM_SIM_PATTERN:-llm-sim}"

case "${KCTX}|${APP_NS}|${DEPLOYS}" in
  *agentops*) echo "[assert-real-llm] refusing: v2 (agentops) coordinate in ${KCTX}|${APP_NS}|${DEPLOYS}" >&2; exit 2 ;;
esac
# shellcheck source=lib/sandbox-targets.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/sandbox-targets.sh"
( assert_sandbox_context "$KCTX" "$APP_NS" ) || exit 2

bad=0
for dep in $DEPLOYS; do
  env_out="$(kubectl --context "$KCTX" -n "$APP_NS" exec "deploy/$dep" -- env 2>/dev/null)" || {
    echo "[assert-real-llm] cannot read env of deploy/$dep in $KCTX/$APP_NS" >&2
    exit 2
  }
  urls="$(printf '%s\n' "$env_out" | grep -E '^LLM_BASE_URL_[A-Z_]+=' || true)"
  if [ -z "$urls" ]; then
    echo "[assert-real-llm] FAIL deploy/$dep has no LLM_BASE_URL_* — cannot prove a real model"
    bad=1
    continue
  fi
  while IFS= read -r kv; do
    [ -z "$kv" ] && continue
    key="${kv%%=*}"
    host="$(printf '%s' "${kv#*=}" | sed -E 's#^[a-z]+://##; s#[/:].*$##')"
    case "$host" in
      *"$SIM_PATTERN"*) echo "[assert-real-llm] FAIL deploy/$dep $key -> $host (simulator)"; bad=1 ;;
      *) echo "[assert-real-llm] ok   deploy/$dep $key -> $host" ;;
    esac
  done <<EOF
$urls
EOF
done

if [ "$bad" -ne 0 ]; then
  echo "[assert-real-llm] the cluster is NOT on a real model — golden/E2E results would be false-green." >&2
  echo "  Fix: redeploy without values-perf.yaml (./scripts/deploy-fast.sh --helm api worker)." >&2
  exit 1
fi
echo "[assert-real-llm] OK — every LLM_BASE_URL_* of [$DEPLOYS] is a real endpoint."
