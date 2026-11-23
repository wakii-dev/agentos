"""#2327 H-12b / H-31: the ECR scan gate of preflight + the tool check of every prod script.

Split from ``test_deploy_prod_plan.py`` (size budget); same stubbed-tool harness, imported from
there so both files drive one fake kubectl/helm/crane/aws.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from services.tests.test_deploy_prod_plan import DEPLOY, _env, _run, _stubs


def _scan_rows(out: str) -> list[list[str]]:
    return [line.split(None, 2) for line in out.splitlines() if line.split()[1:2] == ["scan"]]


def test_preflight_passes_an_image_with_no_critical(tmp_path: Path) -> None:
    res, calls = _run(tmp_path, "preflight.sh", STUB_SCAN="COMPLETE\t0")
    assert res.returncode == 0, res.stdout + res.stderr
    rows = _scan_rows(res.stdout)
    assert len(rows) == 6 and all(r[0] == "PASS" for r in rows), rows
    scans = [c for c in calls if c[0] == "aws"]
    assert all("describe-image-scan-findings" in c and "ap-southeast-1" in c for c in scans)
    assert [c[c.index("--repository-name") + 1] for c in scans][0] == "frt/agentos/agentos-api"
    # By the resolved DIGEST, never the mutable tag (#2327 H-12).
    assert all(c[c.index("--image-id") + 1] == "imageDigest=sha256:" + "0" * 64 for c in scans)


def test_preflight_scans_the_pinned_digest_and_reads_enhanced_scanning(tmp_path: Path) -> None:
    """PROD_IMAGE_DIGESTS (what deploy-prod renders) is what gets scanned; enhanced scanning
    reports ACTIVE, which carries findings too — a CRITICAL there must still block."""
    pinned = "sha256:" + "a" * 64
    images = ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
              "agentos-ui-v2", "agentos-mcp-vendor-rest")
    digests = ",".join(f"{i}={pinned}" for i in images)
    res, calls = _run(tmp_path, "preflight.sh", STUB_SCAN="ACTIVE\t0", PROD_IMAGE_DIGESTS=digests)
    rows = _scan_rows(res.stdout)
    assert rows and all(r[0] == "PASS" for r in rows), rows
    scans = [c for c in calls if c[0] == "aws"]
    assert scans and all(c[c.index("--image-id") + 1] == f"imageDigest={pinned}" for c in scans)
    res, _ = _run(tmp_path, "preflight.sh", STUB_SCAN="ACTIVE\t1", PROD_IMAGE_DIGESTS=digests)
    assert res.returncode == 1
    assert any(r[0] == "FAIL" and "1 CRITICAL" in r[2] for r in _scan_rows(res.stdout))


def test_apply_pins_the_digests_before_preflight(tmp_path: Path) -> None:
    text = (DEPLOY / "deploy-prod.sh").read_text()
    apply = text[text.index("# ---- --apply"):]
    assert apply.index("helm_args_resolve_digests") < apply.index("scripts/deploy/preflight.sh")


def test_preflight_fails_an_image_with_a_critical(tmp_path: Path) -> None:
    res, _ = _run(tmp_path, "preflight.sh", STUB_SCAN="COMPLETE\t2")
    assert res.returncode == 1
    assert any(r[0] == "FAIL" and "2 CRITICAL" in r[2] for r in _scan_rows(res.stdout))


@pytest.mark.parametrize("over", [
    {"STUB_SCAN_ERR": "An error occurred (AccessDeniedException)"},
    {"STUB_SCAN": "IN_PROGRESS\tNone"},
    {"STUB_SCAN": ""},
])
def test_preflight_only_warns_when_the_scan_is_unreadable(tmp_path: Path, over: dict) -> None:
    """Root card §5: a gate blocks only on a result it actually read."""
    res, _ = _run(tmp_path, "preflight.sh", **over)
    assert res.returncode == 0, res.stdout + res.stderr
    rows = _scan_rows(res.stdout)
    assert rows and all(r[0] == "WARN" and "not gated" in r[2] for r in rows), rows


def test_tools_check_names_the_login_shell_on_old_helm(tmp_path: Path) -> None:
    bindir = _stubs(tmp_path)
    (bindir / "helm").write_text("#!/bin/sh\nprintf 'v3.22.1'\n")
    script = f'. "{DEPLOY}/lib/helm-args.sh"; . "{DEPLOY}/lib/prod-common.sh"; prod_tools_check --crane'
    env = _env(tmp_path, path=f"{bindir}:/usr/bin:/bin")
    (bindir / "crane").unlink()
    res = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)
    assert res.returncode == 1
    assert "helm >= 4 required (got 'v3.22.1'" in res.stdout
    assert "crane not on PATH" in res.stdout and "bash -lc" in res.stdout
