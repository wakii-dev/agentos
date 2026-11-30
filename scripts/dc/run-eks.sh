#!/usr/bin/env bash
# scripts/dc/run-eks.sh — run the Digital Coder kit for ONE issue as a Job inside the dev EKS cluster
# (spec dc-on-eks, GitLab #1983; rule G13: nothing of this runs on the developer machine except the launcher).
#
# NO LONGER USED (#2568): dc runs on the cluster through the kit's own layer (`cluster/` of the kit, kit#434):
# the CronJob dc-flow-agentos-5b72ba in ns dc-kit (Jira flow) and `python3 -m cluster.launch|batch` for one
# issue. Kept for the record of T-1..T-3 (docs/_handoff/dc-on-eks-stage-1-done.md); not maintained.
#
#   bash scripts/dc/run-eks.sh <issue>            # build images (cached), run dc for the issue, collect
#   bash scripts/dc/run-eks.sh --doctor           # build images, run only `dc.doctor` in the pod
#   bash scripts/dc/run-eks.sh --probe            # doctor, then what the agent's Bash can reach (sandbox_probe.py)
#   bash scripts/dc/run-eks.sh --kit-tests        # doctor, then the kit's sandbox tests with real bubblewrap (no model)
#
# Steps: (1) the pytest image of this commit (same path as scripts/test-eks.sh); (2) the dc image FROM it
# (infra/docker/dc.Dockerfile); (3) one Job in ns dc-kit (scripts/lib/dc-eks.sh); (4) stream, copy
# report.json / status.json / logs to tmp/dc-eks/<run>/, delete the Job.
# The two token Secrets are created once by the operator (scripts/dc/README.md); this script only checks
# that they exist. The issue must already be claimed (scripts/gitlab/claim.sh <n> --no-worktree).
# Exit = the exit code of `dc run` (0 = impact), or 1 when the run could not be started or collected.
#
# Env: DC_EKS_* and DC_KIT_REF (scripts/lib/dc-eks.sh), DC_KIT_PATH (kit project path on the same forge as origin,
#      default frt-public-projects/toys/kiro-crew), DC_EKS_IMAGE (skip both builds, run this image),
#      DEV_EKS_TEST_IMAGE_REPO, DEV_EKS_KUBECONFIG.
# bash 3.2-safe.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DC_EKS_KCTX="eks-agentos-dev"
KUBECONFIG="${DEV_EKS_KUBECONFIG:-$HOME/.kube/agentos-eks-dev.yaml}"
export KUBECONFIG

DOCTOR=0; ISSUE=""
case "${1:-}" in
  -h|--help) sed -n '2,21p' "$0"; exit 0 ;;
  --doctor) DOCTOR=1; ISSUE=0 ;;
  --probe) DOCTOR=2; ISSUE=0 ;;
  --kit-tests) DOCTOR=3; ISSUE=0 ;;
  ''|*[!0-9]*) echo "usage: run-eks.sh <issue number> | --doctor | --probe | --kit-tests" >&2; exit 1 ;;
  *) ISSUE="$1" ;;
esac

. "$REPO_ROOT/scripts/lib/sandbox-targets.sh"
# shellcheck source=../lib/dev-eks.sh
. "$REPO_ROOT/scripts/lib/dev-eks.sh"
# shellcheck source=../lib/test-eks.sh
. "$REPO_ROOT/scripts/lib/test-eks.sh"
# shellcheck source=../lib/dc-eks.sh
. "$REPO_ROOT/scripts/lib/dc-eks.sh"
set -e
assert_sandbox_context "$DC_EKS_KCTX" "$DC_EKS_NS" "$EKS_BUILDER_NS"
for c in docker aws git kubectl python3; do
  command -v "$c" >/dev/null || { _dc_err "$c not in PATH"; exit 1; }
done

ORIGIN="$(git -C "$REPO_ROOT" remote get-url origin)"
case "$ORIGIN" in https://*) ;; *) _dc_err "origin must be an https URL (got a non-https remote)"; exit 1 ;; esac
# the URL goes into the Job spec and the pod environment: it may not carry a user or a token
REST="${ORIGIN#https://}"
case "${REST%%/*}" in *@*) _dc_err "origin URL carries userinfo — use a credential helper instead"; exit 1 ;; esac
FORGE="${ORIGIN%%/"${ORIGIN#https://*/}"}"                      # https://<host>
KIT_URL="$FORGE/${DC_KIT_PATH:-frt-public-projects/toys/kiro-crew}.git"
GIT_NAME="$(git -C "$REPO_ROOT" config user.name || true)"; GIT_EMAIL="$(git -C "$REPO_ROOT" config user.email || true)"
[ -n "$GIT_NAME" ] && [ -n "$GIT_EMAIL" ] || { _dc_err "git user.name / user.email not set"; exit 1; }

RUN="$(date +%Y%m%d-%H%M%S)-$$"
OUT="$REPO_ROOT/tmp/dc-eks/$RUN"
JOB="dc-run-${ISSUE}-$(date +%H%M%S)-$((RANDOM % 900 + 100))"
mkdir -p "$OUT"
t0=$(date +%s)

ecr_login
trap 'eks_docker_config_cleanup' EXIT
if [ -n "${DC_EKS_IMAGE:-}" ]; then
  IMAGE="$DC_EKS_IMAGE"
else
  eks_builder_ensure "$DC_EKS_KCTX"
  TAG="$(ecr_git_tag "$REPO_ROOT")"
  TEST_IMAGE="$ECR_REGISTRY/$DEV_EKS_TEST_IMAGE_REPO:test-$TAG"
  IMAGE="$ECR_REGISTRY/$DEV_EKS_TEST_IMAGE_REPO:dc-$TAG"
  CTX_DIR="$REPO_ROOT/tmp/test-eks/context"
  n="$(test_eks_sync_context "$REPO_ROOT" "$CTX_DIR")"
  _dc_say "context: $n git-visible files"
  tb=$(date +%s)
  eks_build_push "$CTX_DIR/infra/docker/test.Dockerfile" "$CTX_DIR" "$TEST_IMAGE" "$OUT/build-test.log" \
    || { tail -20 "$OUT/build-test.log" >&2; _dc_err "pytest image build failed"; exit 1; }
  eks_build_push "$CTX_DIR/infra/docker/dc.Dockerfile" "$CTX_DIR" "$IMAGE" "$OUT/build-dc.log" \
    --build-arg "TEST_IMAGE=$TEST_IMAGE" \
    || { tail -30 "$OUT/build-dc.log" >&2; _dc_err "dc image build failed"; exit 1; }
  _dc_say "images built + pushed in $(( $(date +%s) - tb )) s → ${IMAGE#"$ECR_REGISTRY"/}"
fi

# after the build, so a first run can warm the image cache before the operator has made the Secrets
dc_eks_secrets_ready "$DC_EKS_KCTX" || exit 1

set +e
dc_eks_launch "$DC_EKS_KCTX" "$JOB" "$IMAGE" "$OUT" "$ISSUE" "$ORIGIN" "$KIT_URL" "ci" "$GIT_NAME" "$GIT_EMAIL" "$DOCTOR"
rc=$?
_dc_say "dc exit $rc · total $(( $(date +%s) - t0 )) s · results ${OUT#"$REPO_ROOT"/}/"
exit "$rc"
