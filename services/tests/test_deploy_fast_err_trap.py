"""#2228 — ``scripts/deploy-fast.sh`` names the failing file:line instead of dying silently.

The CI deploy exited 2 s into deploy-fast with no message (pipelines 59195, 59333). Its explicit
checks all print; a command inside ``X="$(…)"`` in a sourced lib does not. A fake ``git`` that
fails without a word makes ``ecr_git_tag`` (dev-eks.sh) take exactly that path, after a CI-shaped
preflight passes. The ERR trap (``set -E`` → also inside sourced libs) must name it. No cluster.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "deploy-fast.sh"
REGISTRY = "000000000000.dkr.ecr.ap-southeast-1.amazonaws.com"

FAKE_KUBECTL = """#!/usr/bin/env bash
case "$*" in
  *"config view"*) printf 'arn:aws:eks:ap-southeast-1:000000000000:cluster/han1a-nonprod-agentos-eks' ;;
  *) exit 0 ;;
esac
"""
SILENT_FAIL = "#!/usr/bin/env bash\nexit 128\n"   # fails with no output, like the CI run
OK = "#!/usr/bin/env bash\nexit 0\n"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash not installed")


def _tool(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(body)
    path.chmod(0o755)


def _run(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _tool(bin_dir, "kubectl", FAKE_KUBECTL)
    _tool(bin_dir, "docker", OK)                # the CI job only needs the CLI to exist
    _tool(bin_dir, "git", SILENT_FAIL)
    plugins = tmp_path / "cli-plugins"         # the CI job ships the buildx plugin; a runner
    plugins.mkdir()                            # without it must not decide this test
    _tool(plugins, "docker-buildx", OK)
    auth = tmp_path / "registry-auth.json"     # CI reads ECR auth from a file, not the AWS CLI
    auth.write_text('{"auths": {"%s": {"auth": "eDp4"}}}' % REGISTRY)
    kubeconfig = tmp_path / "kubeconfig"
    kubeconfig.write_text("apiVersion: v1\nkind: Config\n")
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "DEV_EKS_KUBECONFIG": str(kubeconfig),
        "DEV_EKS_REGISTRY_AUTH_FILE": str(auth),
        "DEV_EKS_REGISTRY": REGISTRY,
        "DOCKER_CLI_PLUGIN_DIR": str(plugins),
        "FAST_NO_BUILD": "1",                  # skip the in-cluster builder; reach the tag step
    }
    return subprocess.run(["bash", str(SCRIPT), "--target", "eks", "api"], env=env,
                          capture_output=True, text=True, timeout=120, check=False)


def test_silent_failure_in_a_sourced_lib_names_file_and_line(tmp_path: Path) -> None:
    proc = _run(tmp_path)
    # ecr_git_tag (dev-eks.sh) now says why itself; the trap still names file:line of the
    # failing command, at whichever frame bash reports it (dev-eks.sh or its caller).
    assert re.search(r"✗\x1b\[0m (dev-eks|deploy-fast)\.sh:\d+ exited \d+: .*git",
                     proc.stderr), proc.stderr[-2000:]


def test_a_failing_git_stops_the_deploy_instead_of_tagging_dev_dash(tmp_path: Path) -> None:
    proc = _run(tmp_path)
    assert proc.returncode != 0
    assert "no image tag" in proc.stderr
    assert "dev-\n" not in proc.stdout and ":dev- " not in proc.stdout
