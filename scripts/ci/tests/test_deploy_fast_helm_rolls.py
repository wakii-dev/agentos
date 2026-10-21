"""TD-0454: `deploy-fast.sh --helm` must roll the pods after `helm upgrade`.

The images use a fixed `:dev` tag with pullPolicy Never, so a values-only upgrade
leaves the Deployment spec unchanged and helm "succeeds" without restarting a pod.
Runs the real script against stub docker/kind/kubectl/helm binaries on PATH, so
no cluster is touched.
"""
from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/deploy-fast.sh"

STUB = """#!/usr/bin/env bash
echo "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0") $*" in
  "kind get clusters"*) echo agentos ;;
  kubectl*"config view"*) echo kind-agentos ;;
esac
exit 0
"""


def _stub_bin(tmp_path: Path) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("docker", "kind", "kubectl", "helm"):
        exe = bindir / name
        exe.write_text(STUB, encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return bindir


def _run(tmp_path: Path, *args: str) -> list[str]:
    log = tmp_path / "calls.log"
    env = {
        **os.environ,
        "PATH": f"{_stub_bin(tmp_path)}:{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "HEARTBEAT_INTERVAL": "60",
    }
    for key in ("KUBE_CONTEXT", "KIND_CLUSTER_NAME", "APP_NAMESPACE"):
        env.pop(key, None)
    out = subprocess.run(
        ["bash", str(SCRIPT), *args], cwd=ROOT, env=env,
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    return log.read_text(encoding="utf-8").splitlines()


def test_helm_path_upgrades_then_rolls_the_deployment(tmp_path: Path) -> None:
    calls = _run(tmp_path, "--helm", "--no-build", "api")
    upgrade = [i for i, c in enumerate(calls) if c.startswith("helm ") and " upgrade " in c]
    restart = [
        i for i, c in enumerate(calls)
        if c.startswith("kubectl --context kind-agentos rollout restart deployment/agentos-api")
    ]
    assert upgrade, calls
    assert restart, calls
    assert restart[0] > upgrade[0]


def test_helm_path_rolls_both_worker_deployments(tmp_path: Path) -> None:
    calls = _run(tmp_path, "--helm", "--no-build", "worker")
    assert any(
        "rollout restart deployment/agentos-worker deployment/agentos-worker-browser" in c
        for c in calls
    ), calls
