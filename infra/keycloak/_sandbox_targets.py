"""The ONE allowlist of kube contexts the realm provisioners may write to (spec dev-env-eks).

Bash twin: ``scripts/lib/sandbox-targets.sh`` — same pairs, kept equal by
``services/tests/test_sandbox_targets.py``. A context is accepted only when its NAME is
listed AND the cluster it resolves to matches, so a renamed or hijacked context entry
cannot redirect a provisioner. Every name containing ``agentops`` (AgentOps v2, live on
the developer machine) is refused by the callers before this is consulted.

* ``kind-agentos``    — local kind sandbox; cluster entry exactly ``kind-agentos``.
* ``eks-agentos-dev`` — AWS EKS dev cluster (own kubeconfig ``~/.kube/agentos-eks-dev.yaml``);
  the kubeconfig names the cluster by ARN, so the entry must END with
  ``:cluster/han1a-nonprod-agentos-eks`` (the account id is not repeated here).
"""
from __future__ import annotations

import subprocess

#: context name → (match kind, expected cluster entry)
SANDBOX_CONTEXTS = {
    "kind-agentos": ("exact", "kind-agentos"),
    "eks-agentos-dev": ("suffix", ":cluster/han1a-nonprod-agentos-eks"),
}


def is_sandbox_context(context: str) -> bool:
    return context in SANDBOX_CONTEXTS


def cluster_matches(context: str, cluster: str) -> bool:
    """True when ``cluster`` (the context's kubeconfig cluster entry) is the expected one."""
    rule = SANDBOX_CONTEXTS.get(context)
    if rule is None or not cluster:
        return False
    how, expected = rule
    return cluster == expected if how == "exact" else cluster.endswith(expected)


def expected_cluster(context: str) -> str:
    how, expected = SANDBOX_CONTEXTS[context]
    return expected if how == "exact" else "*" + expected


def context_error(context: str) -> str | None:
    """Why ``context`` may not be written to, or None when it is a sandbox.

    ONE ``kubectl`` probe covers both failure modes: an unknown context yields an empty
    cluster entry, a hijacked one the wrong cluster."""
    if not is_sandbox_context(context):
        return "kube context must be one of %r, got %r" % (sorted(SANDBOX_CONTEXTS), context)
    probe = subprocess.run(
        ["kubectl", "config", "view", "-o",
         'jsonpath={.contexts[?(@.name=="%s")].context.cluster}' % context],
        capture_output=True, text=True)
    if probe.returncode != 0:
        return "kubectl config view failed: " + probe.stderr.strip()
    cluster = probe.stdout.strip()
    if not cluster:
        return "kube context %r does not exist on this machine" % context
    if not cluster_matches(context, cluster):
        return "context %s points at cluster %r, expected %r" % (
            context, cluster, expected_cluster(context))
    return None
