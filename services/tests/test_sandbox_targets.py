"""Spec dev-env-eks R-2: ONE allowlist of writable kube contexts, two twins kept equal.

``infra/keycloak/_sandbox_targets.py`` (realm provisioners) and
``scripts/lib/sandbox-targets.sh`` (install-all / deploy-fast / local-ca) must accept
exactly the same contexts and resolve them to the same clusters; anything else — and any
name carrying the v2 token (``BANNED_TOKEN``) — is refused before a single write.
"""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
KC_DIR = ROOT / "infra" / "keycloak"
BASH_LIB = ROOT / "scripts" / "lib" / "sandbox-targets.sh"
EKS_ARN = "arn:aws:eks:ap-southeast-1:000000000000:cluster/han1a-nonprod-agentos-eks"


def _load(monkeypatch, filename: str, name: str):
    monkeypatch.syspath_prepend(str(KC_DIR))
    spec = importlib.util.spec_from_file_location(name, KC_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _bash(*cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", '. "$0"; "$@"', str(BASH_LIB), *cmd],
                          capture_output=True, text=True)


def test_python_allowlist_semantics(monkeypatch):
    t = _load(monkeypatch, "_sandbox_targets.py", "_sandbox_targets")
    # GitLab #1588: the dev EKS cluster is the only sandbox — the removed kind one is refused
    assert sorted(t.SANDBOX_CONTEXTS) == ["eks-agentos-dev"]
    assert not t.is_sandbox_context("kind-agentos")
    assert not t.cluster_matches("kind-agentos", "kind-agentos")
    assert t.cluster_matches("eks-agentos-dev", EKS_ARN)
    assert not t.cluster_matches("eks-agentos-dev", EKS_ARN.replace("agentos-eks", "other-eks"))
    assert not t.cluster_matches("eks-agentos-dev", "")
    assert not t.cluster_matches("kind-ho-agentops", "kind-ho-agentops")  # naming-ignore: v2 name is the refused input under test


def test_bash_twin_lists_the_same_contexts(monkeypatch):
    t = _load(monkeypatch, "_sandbox_targets.py", "_sandbox_targets")
    out = subprocess.run(["bash", "-c", '. "$0"; echo "$SANDBOX_CONTEXTS"', str(BASH_LIB)],
                         capture_output=True, text=True).stdout.split()
    assert sorted(out) == sorted(t.SANDBOX_CONTEXTS)
    for ctx in out:
        glob = _bash("sandbox_expected_cluster", ctx).stdout.strip()
        assert glob == t.expected_cluster(ctx)
    assert _bash("sandbox_expected_cluster", "docker-desktop").returncode != 0
    assert _bash("sandbox_expected_cluster", "kind-agentos").returncode != 0


@pytest.mark.parametrize("script", ["seed-local-users.py", "provision-realm-settings.py",
                                    "provision-rai-cowork.py"])
@pytest.mark.parametrize("context,cluster,ok", [
    ("kind-agentos", "kind-agentos", False),                             # removed (#1588)
    ("eks-agentos-dev", EKS_ARN, True),
    ("eks-agentos-dev", "arn:aws:eks:x:1:cluster/some-prod-eks", False),  # hijacked entry
    ("kind-ho-agentops", "kind-ho-agentops", False),                     # v2  # naming-ignore: v2 name is the refused input under test
    ("docker-desktop", "docker-desktop", False),                         # not allowlisted
])
def test_realm_provisioner_guards_use_the_allowlist(monkeypatch, script, context, cluster, ok):
    mod = _load(monkeypatch, script, script.replace("-", "_")[:-3])
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0, stdout=cluster, stderr=""))
    if ok:
        mod.assert_target_sandbox(context, "agentos-infra", "agentos")
    else:
        with pytest.raises(SystemExit):
            mod.assert_target_sandbox(context, "agentos-infra", "agentos")
