#!/usr/bin/env bash
# scripts/test-eks.sh — run the backend pytest suite INSIDE the dev EKS cluster (spec
# dev-env-eks T-10, GitLab #1568, rule G13: no test DB and no image build on this machine).
#
#   bash scripts/test-eks.sh                                   # pytest services -n 8 -ra
#   bash scripts/test-eks.sh services/tests -k "kb or auth" -n 4
#   bash scripts/test-eks.sh services/tests/test_x.py::test_y  # any pytest args pass through
#   make test-eks ARGS='-k kb'
#
# Steps: (1) stage the git-visible tree (tmp/test-eks/context); (2) build + push the pytest
# image (infra/docker/test.Dockerfile) on the in-cluster BuildKit (scripts/lib/eks-builder.sh);
# (3) one Job in ns agentos-test = PG sidecar (same pgvector image as the env, per-run random
# password in a Secret) + pytest (scripts/lib/test-eks.sh); (4) stream the log, copy
# junit.xml + pytest.log to tmp/test-eks/<run>/, delete Job + Secret.
# Exit = pytest's exit code (1 when the run could not be collected).
#
# Env: TEST_EKS_CPU (default 8 = CPU request = default -n), TEST_EKS_DEADLINE (s, 7200),
#      DEV_EKS_TEST_IMAGE_REPO (default frt/agentos/agentos-test; until DevOps creates it,
#      e.g. frt/agentos/agentos-worker — tags are test-dev-<sha>…, never a service tag),
#      TEST_EKS_IMAGE (skip the build, run this image ref), DEV_EKS_KUBECONFIG.
# bash 3.2-safe.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEST_EKS_KCTX="eks-agentos-dev"
KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
export KUBECONFIG

case "${1:-}" in -h|--help) sed -n '2,22p' "$0"; exit 0 ;; esac
# An explicit `-n <N>` sizes the pod (CPU request = N) unless TEST_EKS_CPU says otherwise.
_prev=""
for _a in "$@"; do
  case "$_prev:$_a" in -n:[0-9]*|--numprocesses:[0-9]*) : "${TEST_EKS_CPU:=$_a}" ;; esac
  case "$_a" in -n[0-9]*) : "${TEST_EKS_CPU:=${_a#-n}}" ;; esac
  _prev="$_a"
done

# shellcheck source=lib/sandbox-targets.sh
. "$REPO_ROOT/scripts/lib/sandbox-targets.sh"
# shellcheck source=lib/dev-eks.sh
. "$REPO_ROOT/scripts/lib/dev-eks.sh"
# shellcheck source=lib/test-eks.sh
. "$REPO_ROOT/scripts/lib/test-eks.sh"
set -e
assert_sandbox_context "$TEST_EKS_KCTX" "$TEST_EKS_NS" "$EKS_BUILDER_NS"
for c in docker aws git kubectl python3; do
  command -v "$c" >/dev/null || { _te_err "$c not in PATH"; exit 1; }
done

RUN="$(date +%Y%m%d-%H%M%S)-$$"
OUT="$REPO_ROOT/tmp/test-eks/$RUN"
JOB="agentos-test-$(date +%Y%m%d-%H%M%S)-$((RANDOM % 900 + 100))"
mkdir -p "$OUT"
t0=$(date +%s)

ecr_login
trap 'eks_docker_config_cleanup' EXIT
PG_IMAGE="$(ecr_repo postgresql-pgvector):$(test_eks_pg_tag "$REPO_ROOT")"
if [ -n "${TEST_EKS_IMAGE:-}" ]; then
  IMAGE="$TEST_EKS_IMAGE"
else
  eks_builder_ensure "$TEST_EKS_KCTX"
  IMAGE="$ECR_REGISTRY/$DEV_EKS_TEST_IMAGE_REPO:test-$(ecr_git_tag "$REPO_ROOT")"
  CTX_DIR="$REPO_ROOT/tmp/test-eks/context"
  n="$(test_eks_sync_context "$REPO_ROOT" "$CTX_DIR")"
  _te_say "context: $n git-visible files → ${CTX_DIR#"$REPO_ROOT"/}"
  _te_say "in-cluster build → ${IMAGE#"$ECR_REGISTRY"/} (log ${OUT#"$REPO_ROOT"/}/build.log)"
  tb=$(date +%s)
  if ! eks_build_push "$CTX_DIR/infra/docker/test.Dockerfile" "$CTX_DIR" "$IMAGE" "$OUT/build.log"; then
    tail -20 "$OUT/build.log" >&2
    if grep -qiE 'denied|not authorized|name unknown|does not exist' "$OUT/build.log"; then
      _te_err "the registry refused ${IMAGE%:*} — set DEV_EKS_TEST_IMAGE_REPO to an existing repo"
      _te_err "  (e.g. DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker) until DevOps creates it"
    fi
    exit 1
  fi
  _te_say "image built + pushed in $(( $(date +%s) - tb )) s"
fi

ARGS=()
while IFS= read -r a; do ARGS+=("$a"); done < <(test_eks_default_args "$TEST_EKS_CPU" "$@")
set +e
test_eks_launch "$JOB" "$IMAGE" "$PG_IMAGE" "$OUT" "${ARGS[@]}"
rc=$?
_te_say "pytest exit $rc · total $(( $(date +%s) - t0 )) s · results ${OUT#"$REPO_ROOT"/}/ (pytest.log, junit.xml)"
exit "$rc"
