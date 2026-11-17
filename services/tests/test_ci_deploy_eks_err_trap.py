"""#2210 — ``scripts/ci/deploy-eks.sh`` names the failing line instead of dying silently.

Pipeline 59195 exited 2 s after the ECR step with no message: under ``set -e`` a failing
``X="$(cmd | cmd)"`` assignment exits without a word. A fake ``kubectl`` that serves the
dockerconfig but fails on the ``registry`` key reproduces exactly that path. No cluster.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci" / "deploy-eks.sh"
TOKEN = "fake-deploy-token-must-not-leak"

FAKE_KUBECTL = """#!/usr/bin/env bash
case "$*" in
  *registry*) exit 1 ;;                       # the silent failure: no stderr at all
  *dockerconfigjson*) printf 'e30=' ;;        # base64 of "{}"
  *) exit 0 ;;
esac
"""

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")


def _run(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    kubectl = bin_dir / "kubectl"
    kubectl.write_text(FAKE_KUBECTL)
    kubectl.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "EKS_API_SERVER": "https://example.invalid",
        "EKS_CA_B64": "Y2E=",
        "EKS_DEPLOY_TOKEN": TOKEN,
    }
    return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True,
                           timeout=60, check=False)


def test_failing_assignment_names_line_and_command(tmp_path: Path) -> None:
    proc = _run(tmp_path)
    assert proc.returncode != 0
    assert "deploy-eks.sh:" in proc.stderr
    assert "DEV_EKS_REGISTRY=" in proc.stderr


def test_error_report_never_prints_the_token(tmp_path: Path) -> None:
    proc = _run(tmp_path)
    assert TOKEN not in proc.stdout + proc.stderr
