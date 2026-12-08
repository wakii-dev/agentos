#!/usr/bin/env python3
"""prod-images-ready.sh reads the ECR scan status of every app image of the prod run (#2844).

A terminal status that never becomes a result (UNSUPPORTED_IMAGE …) must fail at once with its
cause, not after the whole wait: the 2026-12-07 release spent 15 minutes on agentos-bff before
failing with a hint about permissions. `crane` and `aws` are stubs on PATH; nothing leaves the box.

Run: python3 -m pytest scripts/ci/tests/test_prod_images_ready.py -o addopts='' -q
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "ci" / "prod-images-ready.sh"
DIGEST = "sha256:" + "a" * 64


def _run(tmp_path: Path, status: str, critical: str = "None") -> tuple[subprocess.CompletedProcess, float]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "crane").write_text(f"#!/usr/bin/env bash\necho {DIGEST}\n")
    (bin_dir / "aws").write_text(f"#!/usr/bin/env bash\nprintf '%s\\t%s\\n' {status} {critical}\n")
    for tool in ("crane", "aws"):
        (bin_dir / tool).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "TMPDIR": str(tmp_path),
        "PROD_CHARTS": "agentos-bff",
        "IMAGE_TAG": "prod-test",
        "PROD_IMAGE_DIGESTS": f"agentos-bff={DIGEST}",
        "PROD_ECR_PREFIX": "000000000000.dkr.ecr.ap-southeast-1.amazonaws.com/frt/agentos",
        "PROD_SCAN_WAIT_MINUTES": "1",
    }
    env.pop("PROD_AWS_PROFILE", None)
    start = time.monotonic()
    done = subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120
    )
    return done, time.monotonic() - start


@pytest.mark.parametrize(
    "status", ["UNSUPPORTED_IMAGE", "SCAN_ELIGIBILITY_EXPIRED", "FINDINGS_UNAVAILABLE", "FAILED"]
)
def test_terminal_scan_status_fails_at_once_naming_it(tmp_path: Path, status: str) -> None:
    done, seconds = _run(tmp_path, status)
    assert done.returncode != 0
    assert f"ECR scan status {status}" in done.stderr
    assert seconds < 20, f"waited {seconds:.0f}s on a status that never becomes a result"


def test_complete_scan_without_critical_passes(tmp_path: Path) -> None:
    done, _ = _run(tmp_path, "COMPLETE")
    assert done.returncode == 0, done.stderr
    assert "scan COMPLETE, 0 CRITICAL" in done.stdout


def test_critical_findings_still_fail(tmp_path: Path) -> None:
    done, _ = _run(tmp_path, "ACTIVE", "2")
    assert done.returncode != 0
    assert "2 CRITICAL" in done.stderr
