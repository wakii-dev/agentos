#!/usr/bin/env bash
# GitLab CI → dev EKS deploy (spec ci-deploy-eks, issue #1570). Runs in the `deploy-eks` job.
#
# The job holds ONE credential: the token of ServiceAccount agentos-build/gitlab-deployer
# (infra/eks/ci-deployer.yaml). Everything else comes from the cluster:
#   • ECR push auth   ← Secret agentos-build/ecr-push (External Secrets ECRAuthorizationToken,
#                       refreshed every 6h) — no AWS key in GitLab;
#   • image build     ← the in-cluster BuildKit builder (#1568, scripts/lib/eks-builder.sh) —
#                       the runner only uploads the build context, it never runs a daemon;
#   • rollout         ← the canonical path, scripts/deploy-fast.sh --target eks.
#   • builder use only  ← EKS_BUILDER_USE_EXISTING=1 (no ns/claim writes by the CI identity).
# Required CI variables (protected + masked where marked):
#   EKS_API_SERVER     https URL of the cluster API (public endpoint)
#   EKS_CA_B64         base64 of the cluster CA bundle
#   EKS_DEPLOY_TOKEN   SA token — masked, protected (only protected branches see it)
# Optional: EKS_DEPLOY_TARGETS (default: all = api ui-v2 worker bff edge-gateway, rolled out,
# + mcp-vendor-rest, build + push only — every image prod deploys carries this merge's tag).
set -euo pipefail
# A failing `X="$(cmd | cmd)"` under set -e exits with no message (pipeline 59195 died 2 s
# after the ECR step and said nothing, #2210). Name the line and the command — BASH_COMMAND is
# the unexpanded source text, so a variable holding a secret is never printed.
trap 'printf "\033[1;31m ✗\033[0m deploy-eks.sh:%s exited %s: %s\n" "$LINENO" "$?" "$BASH_COMMAND" >&2' ERR

die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\033[1;34m ▸\033[0m %s\n' "$*"; }

for v in EKS_API_SERVER EKS_CA_B64 EKS_DEPLOY_TOKEN; do
  [ -n "${!v:-}" ] || die "CI variable $v is not set (protected variables reach protected branches only)"
done
case "$EKS_API_SERVER" in https://*) ;; *) die "EKS_API_SERVER must be an https URL" ;; esac

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORK="$(mktemp -d)"; chmod 700 "$WORK"
trap 'rm -rf "$WORK"' EXIT

# Kubeconfig with exactly one context, named like the dev machine's; the cluster name ends in
# ":cluster/han1a-nonprod-agentos-eks" so deploy-fast's context guard (assert_sandbox_context)
# applies unchanged. The token goes file → file, never argv.
export DEV_EKS_KUBECONFIG="$WORK/kubeconfig"
printf '%s' "$EKS_CA_B64" | base64 -d >"$WORK/ca.crt"
umask 077
printf '%s' "$EKS_DEPLOY_TOKEN" >"$WORK/token"
cat >"$DEV_EKS_KUBECONFIG" <<EOF
apiVersion: v1
kind: Config
clusters: [{name: "ci:cluster/han1a-nonprod-agentos-eks", cluster: {server: "$EKS_API_SERVER", certificate-authority: "$WORK/ca.crt"}}]
users: [{name: gitlab-deployer, user: {tokenFile: "$WORK/token"}}]
contexts: [{name: eks-agentos-dev, context: {cluster: "ci:cluster/han1a-nonprod-agentos-eks", user: gitlab-deployer, namespace: agentos}}]
current-context: eks-agentos-dev
EOF
umask 022
K=(kubectl --kubeconfig "$DEV_EKS_KUBECONFIG" --context eks-agentos-dev)

# ECR push auth from the cluster Secret (External Secrets, refreshed every 6h) → a file the
# canonical build path reads instead of calling the AWS CLI (scripts/lib/dev-eks.sh).
say "ECR push credential ← agentos-build/ecr-push"
export DEV_EKS_REGISTRY_AUTH_FILE="$WORK/registry-auth.json"
( umask 077; "${K[@]}" -n agentos-build get secret ecr-push -o jsonpath='{.data.\.dockerconfigjson}' \
    | base64 -d >"$DEV_EKS_REGISTRY_AUTH_FILE" ) || die "cannot read Secret agentos-build/ecr-push"
DEV_EKS_REGISTRY="$("${K[@]}" -n agentos-build get secret ecr-push -o jsonpath='{.data.registry}' | base64 -d)"
[ -n "$DEV_EKS_REGISTRY" ] || die "Secret ecr-push has no registry key (ExternalSecret not synced?)"
export DEV_EKS_REGISTRY
# The CI identity may only USE the builder install-all created (infra/eks/ci-deployer.yaml).
export EKS_BUILDER_USE_EXISTING=1
export BUILDX_CONFIG="$WORK/buildx"            # buildx instance state: per job, gone on exit

# Build in the cluster + roll out, through the one canonical deploy path.
# shellcheck disable=SC2086
"$REPO_ROOT/scripts/deploy-fast.sh" --target eks ${EKS_DEPLOY_TARGETS:-all}

say "smoke: api /healthz through the API server's service proxy"
HEALTH="$("${K[@]}" get --raw '/api/v1/namespaces/agentos/services/agentos-api:http/proxy/healthz')" \
  || die "api /healthz did not answer after rollout"
case "$HEALTH" in *'"ok"'*) ;; *) die "api /healthz is not ok after rollout" ;; esac
say "deployed $(git -C "$REPO_ROOT" rev-parse --short=12 HEAD) to dev EKS"
