# shellcheck shell=bash
# scripts/lib/sandbox-targets.sh — the ONE allowlist of kube contexts AgentOS v3 tooling
# may write to (spec dev-env-eks R-2), and the cluster each one must resolve to.
#
# Python twin: infra/keycloak/_sandbox_targets.py (same pairs; kept equal by
# services/tests/test_sandbox_targets.py). Sourced by infra/helm/bootstrap/install-all.sh,
# scripts/deploy-fast.sh and scripts/local-ca.sh. bash 3.2-safe (macOS /bin/bash).
#
#   kind-agentos     the former local kind sandbox     → cluster exactly `kind-agentos`
#                    (removed 2026-10-30, GitLab #1579: install-all / deploy-fast /
#                    e2e-local / test-eks no longer target it; legacy one-off scripts and the
#                    Python twin's realm provisioners still name it — GitLab #1588)
#   eks-agentos-dev  the AWS EKS dev cluster (own      → cluster entry ending in
#                    kubeconfig ~/.kube/agentos-eks-dev.yaml)  `cluster/han1a-nonprod-agentos-eks`
#                    (the kubeconfig names it by ARN; the account id is not repeated here)
#
# Anything else — and every name containing `agentops` (AgentOps v2 is LIVE on this
# machine) — is refused. A context is checked by name AND by the cluster it resolves to,
# so `kubectl config use-context` or a hijacked context entry cannot redirect a script.

SANDBOX_CONTEXTS="kind-agentos eks-agentos-dev"

# kubectl for these targets: read-only verbs retry transient transport errors (kube_run).
# shellcheck source=./kube-retry.sh
. "$(dirname "${BASH_SOURCE[0]}")/kube-retry.sh"

# sandbox_expected_cluster <context> → shell glob the context's cluster must match.
sandbox_expected_cluster() {
  case "$1" in
    kind-agentos)    echo "kind-agentos" ;;
    eks-agentos-dev) echo "*:cluster/han1a-nonprod-agentos-eks" ;;
    *) return 1 ;;
  esac
}

# assert_sandbox_context <context> [<name>...] — exit 1 unless <context> is allowlisted,
# exists, and resolves to its expected cluster; every extra <name> (namespaces, release
# names, image prefixes) is checked for the v2 token too.
assert_sandbox_context() {
  local ctx="$1" name expected actual
  for name in "$@"; do
    case "$name" in
      *agentops*)
        printf '\033[1;31m ✗\033[0m refusing: %s contains "agentops" (AgentOps v2)\n' "$name" >&2
        exit 1 ;;
    esac
  done
  expected="$(sandbox_expected_cluster "$ctx")" || {
    printf '\033[1;31m ✗\033[0m refusing: kube context %s is not a v3 sandbox (allowed: %s)\n' \
      "$ctx" "$SANDBOX_CONTEXTS" >&2
    exit 1
  }
  actual="$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$ctx\")].context.cluster}" 2>/dev/null || true)"
  if [ -z "$actual" ]; then
    printf '\033[1;31m ✗\033[0m kube context %s not found (KUBECONFIG=%s)\n' "$ctx" "${KUBECONFIG:-~/.kube/config}" >&2
    exit 1
  fi
  # shellcheck disable=SC2254  # $expected is a glob on purpose
  case "$actual" in
    $expected) ;;
    *)
      printf '\033[1;31m ✗\033[0m context %s resolves to cluster %s, expected %s\n' "$ctx" "$actual" "$expected" >&2
      exit 1 ;;
  esac
}
