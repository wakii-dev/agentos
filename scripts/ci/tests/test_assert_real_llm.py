"""TD-0457: scripts/assert-real-llm.sh fails loud when a pod points at llm-sim (dev EKS, #1579).

Drives the real script against a stub `kubectl` on PATH (no cluster touched).
"""
from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/assert-real-llm.sh"


def _run(tmp_path: Path, env_lines: str, **extra: str) -> subprocess.CompletedProcess[str]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    kubectl = bindir / "kubectl"
    # `kubectl config view …` is the sandbox-context guard (scripts/lib/sandbox-targets.sh):
    # answer with the dev EKS cluster; every other call is the pod's env dump.
    kubectl.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = config ]; then echo "arn:aws:eks:region:000000000000:cluster/han1a-nonprod-agentos-eks"; exit 0; fi\n'
        f"cat <<'EOF'\n{env_lines}\nEOF\n",
        encoding="utf-8",
    )
    kubectl.chmod(kubectl.stat().st_mode | stat.S_IEXEC)
    env = {k: v for k, v in os.environ.items() if k != "KUBE_CONTEXT"}
    env.update({"PATH": f"{bindir}:{os.environ['PATH']}", **extra})
    return subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, check=False
    )


def test_real_endpoint_passes(tmp_path: Path) -> None:
    out = _run(tmp_path, "LLM_BASE_URL_STANDARD=https://mkp-api.fptcloud.com/v1\nHOME=/x")
    assert out.returncode == 0, out.stdout + out.stderr


def test_simulator_endpoint_fails(tmp_path: Path) -> None:
    out = _run(
        tmp_path,
        "LLM_BASE_URL_STANDARD=https://mkp-api.fptcloud.com/v1\n"
        "LLM_BASE_URL_GUARD=http://llm-sim.agentos.svc.cluster.local:8000/v1",
    )
    assert out.returncode == 1
    assert "LLM_BASE_URL_GUARD -> llm-sim.agentos.svc.cluster.local (simulator)" in out.stdout


def test_no_llm_env_fails(tmp_path: Path) -> None:
    out = _run(tmp_path, "HOME=/x")
    assert out.returncode == 1
    assert "has no LLM_BASE_URL_*" in out.stdout


def test_refuses_a_v2_coordinate(tmp_path: Path) -> None:
    # The context is pinned to eks-agentos-dev (#1579); the v2 guard still covers the
    # namespace / deployment names the caller can pass.
    out = _run(tmp_path, "LLM_BASE_URL_X=https://a", ASSERT_LLM_DEPLOYS="agentops-api")
    assert out.returncode == 2
