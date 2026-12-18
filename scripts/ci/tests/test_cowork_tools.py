"""#3023: `cowork-tools.sh --install` must exit 0 after a good install and leave no download folder behind.

The EXIT trap that removes the download folder used to read a `local` variable: the trap runs after
`install_all` returns, and under `set -u` the unset local made a successful install exit 1.
Runs the real script on Linux with stubs that make it look like the macOS arm64 agent where every tool
is already present, so nothing is downloaded.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/ci/cowork-tools.sh"

STUBS = {
    "uname": 'case "$1" in -s) echo Darwin ;; -m) echo arm64 ;; *) echo Darwin ;; esac',
    "curl": "exit 0",
    "unzip": "exit 0",
    "pkgutil": "exit 0",
    "minisign": "exit 0",
    "xcodegen": "exit 0",
    "aws": 'echo "aws-cli/2.41.2 stub"',
}


def _run_install(tmp_path: Path) -> tuple[subprocess.CompletedProcess, Path]:
    stub_dir = tmp_path / "stubs"
    stub_dir.mkdir()
    for name, body in STUBS.items():
        p = stub_dir / name
        p.write_text(f"#!/bin/sh\n{body}\n")
        p.chmod(0o755)
    tools = tmp_path / "cowork-tools"
    env = {"PATH": f"{stub_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "COWORK_TOOLS_DIR": str(tools)}
    r = subprocess.run(["bash", str(SCRIPT), "--install"], env=env, capture_output=True, text=True)
    return r, tools


def test_install_with_everything_present_exits_zero(tmp_path: Path) -> None:
    # Red when the trap reads a `local` under `set -u`: "work: unbound variable", exit 1.
    r, _ = _run_install(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "unbound variable" not in r.stderr
    assert "done; now run" in r.stdout


def test_install_removes_its_download_folder(tmp_path: Path) -> None:
    r, tools = _run_install(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not [p for p in os.listdir(tools) if p.startswith(".dl.")], os.listdir(tools)
