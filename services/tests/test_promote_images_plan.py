"""scripts/deploy/promote-images.sh — plan output + digest-verify path (spec prod-readiness R-6 / T-8a).

Pure tests: no network, no AWS, no registry. `--plan` must not touch any tool; the apply path runs
against shell stubs for `aws` and `crane` placed first on PATH.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "deploy" / "promote-images.sh"

SRC = "111111111111.dkr.ecr.ap-southeast-1.amazonaws.com"
DST = "222222222222.dkr.ecr.ap-southeast-1.amazonaws.com"
TAG = "dev-abcdef123456"
DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64
NGINX_PIN = "sha256:0c79d56aee561a1d81c63f00eee5fb5fe29279560cdc55e91425133104c7fbe6"

APP_IMAGES = [
    "agentos-api",
    "agentos-worker",
    "agentos-bff",
    "agentos-edge-gateway",
    "agentos-ui-v2",
    "agentos-mcp-vendor-rest",
]


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "SOURCE_REGISTRY": SRC,
        "TARGET_REGISTRY": DST,
        "IMAGE_TAG": TAG,
    }
    env.update(extra)
    return env


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60
    )


def _empty_path(tmp_path: Path) -> str:
    """PATH with only the shell basics: proves --plan needs no aws/crane."""
    bindir = tmp_path / "plainbin"
    bindir.mkdir()
    return f"{bindir}:/usr/bin:/bin"


def test_plan_lists_every_default_image_with_refs(tmp_path: Path) -> None:
    res = _run(_env(tmp_path, PATH=_empty_path(tmp_path)), "--plan")
    assert res.returncode == 0, res.stderr
    out = res.stdout
    for name in APP_IMAGES:
        assert f"source: {SRC}/frt/agentos/{name}:{TAG}\n" in out
        assert f"target: {DST}/frt/agentos/{name}:{TAG}\n" in out
        assert f"crane copy {SRC}/frt/agentos/{name}@<source-digest> {DST}/frt/agentos/{name}:{TAG}" in out
    # own infra image: dev ECR, fixed tag (not IMAGE_TAG)
    assert f"source: {SRC}/frt/agentos/postgresql-pgvector:17.6-pgvector0.8.7\n" in out
    assert f"target: {DST}/frt/agentos/postgresql-pgvector:17.6-pgvector0.8.7\n" in out
    # upstream mirrors land under the target prefix with their own tag
    assert "source: cr.agentgateway.dev/agentgateway:v1.6.0\n" in out
    assert f"target: {DST}/frt/agentos/agentgateway:v1.6.0\n" in out
    assert f"source: docker.io/nginxinc/nginx-unprivileged:1.29-alpine@{NGINX_PIN}\n" in out
    assert f"target: {DST}/frt/agentos/nginx-unprivileged:1.29-alpine\n" in out
    assert f"must equal pin {NGINX_PIN}" in out
    assert f"target: {DST}/frt/agentos/redis:7-alpine\n" in out
    assert out.count("IMAGE ") == len(APP_IMAGES) + 4
    # both logins, profiles default, token only via stdin
    assert f"--profile agentos-dev --region ap-southeast-1 | crane auth login -u AWS --password-stdin {SRC}" in out
    assert f"--profile agentos-prod --region ap-southeast-1 | crane auth login -u AWS --password-stdin {DST}" in out
    # every target is under TARGET_PREFIX
    targets = [ln.split("target: ", 1)[1] for ln in out.splitlines() if "target: " in ln]
    assert targets and all(t.startswith(f"{DST}/frt/agentos/") for t in targets)


def test_plan_honours_prefix_and_profile_overrides(tmp_path: Path) -> None:
    env = _env(
        tmp_path,
        TARGET_PREFIX="prod/agentos",
        TARGET_PROFILE="jump-prod",
        IMAGES="agentos-api",
    )
    res = _run(env, "--plan")
    assert res.returncode == 0, res.stderr
    assert f"target: {DST}/prod/agentos/agentos-api:{TAG}\n" in res.stdout
    assert "--profile jump-prod " in res.stdout


def test_refuses_without_image_tag(tmp_path: Path) -> None:
    env = _env(tmp_path)
    del env["IMAGE_TAG"]
    res = _run(env, "--plan")
    assert res.returncode != 0
    assert "IMAGE_TAG is required" in res.stderr


def test_refuses_target_outside_prefix(tmp_path: Path) -> None:
    res = _run(_env(tmp_path, IMAGES="agentos-api ../../other/agentos-api"), "--plan")
    assert res.returncode != 0
    assert "not be under frt/agentos" in res.stderr
    assert "source:" not in res.stdout  # validated before anything is printed


def test_refuses_same_registry_and_missing_mode(tmp_path: Path) -> None:
    res = _run(_env(tmp_path, TARGET_REGISTRY=SRC), "--plan")
    assert res.returncode != 0 and "cross-account" in res.stderr
    res = _run(_env(tmp_path))
    assert res.returncode != 0 and "exactly one of" in res.stderr


def _stub_tools(tmp_path: Path, target_after_copy: str, target_before: str = "") -> Path:
    """aws + crane stubs. crane digest: source → DIGEST_A; target → before/after copy values."""
    bindir = tmp_path / "stubbin"
    bindir.mkdir()
    state = tmp_path / "copied"
    log = tmp_path / "crane.log"
    (bindir / "aws").write_text("#!/bin/sh\necho fake-token\n")
    (bindir / "crane").write_text(
        f"""#!/bin/sh
echo "$*" >> "{log}"
case "$1" in
  version) echo v0.0.0-stub ;;
  auth) cat >/dev/null ;;
  copy) touch "{state}" ;;
  digest)
    case "$2" in
      {SRC}/*) echo "{DIGEST_A}" ;;
      {DST}/*)
        if [ -f "{state}" ]; then echo "{target_after_copy}";
        elif [ -n "{target_before}" ]; then echo "{target_before}";
        else echo "MANIFEST_UNKNOWN" >&2; exit 1; fi ;;
    esac ;;
esac
"""
    )
    for f in ("aws", "crane"):
        (bindir / f).chmod((bindir / f).stat().st_mode | stat.S_IXUSR)
    return bindir


def test_apply_fails_loud_on_digest_mismatch(tmp_path: Path) -> None:
    bindir = _stub_tools(tmp_path, target_after_copy=DIGEST_B)
    env = _env(tmp_path, IMAGES="agentos-api", PATH=f"{bindir}:/usr/bin:/bin")
    res = _run(env, "--apply")
    assert res.returncode != 0
    assert "FAIL digest mismatch after copy" in res.stdout
    log = (tmp_path / "crane.log").read_text()
    assert f"copy {SRC}/frt/agentos/agentos-api@{DIGEST_A} {DST}/frt/agentos/agentos-api:{TAG}" in log
    assert "fake-token" not in res.stdout + res.stderr + log  # token never on argv/output


def test_apply_copies_and_verifies_then_skips_on_rerun(tmp_path: Path) -> None:
    bindir = _stub_tools(tmp_path, target_after_copy=DIGEST_A)
    env = _env(tmp_path, IMAGES="agentos-api", PATH=f"{bindir}:/usr/bin:/bin")
    first = _run(env, "--apply")
    assert first.returncode == 0, first.stdout + first.stderr
    assert "COPIED verified" in first.stdout
    second = _run(env, "--apply")
    assert second.returncode == 0
    assert "SKIP already promoted" in second.stdout
    assert (tmp_path / "crane.log").read_text().count("copy ") == 1
    # throwaway auth dir removed on exit
    assert not list(tmp_path.glob("promote-images.*"))


def test_apply_refuses_overwriting_immutable_tag(tmp_path: Path) -> None:
    bindir = _stub_tools(tmp_path, target_after_copy=DIGEST_A, target_before=DIGEST_B)
    env = _env(tmp_path, IMAGES="agentos-api", PATH=f"{bindir}:/usr/bin:/bin")
    res = _run(env, "--apply")
    assert res.returncode != 0
    assert "IMMUTABLE" in res.stdout
    assert "copy " not in (tmp_path / "crane.log").read_text()


def test_missing_crane_fails_clearly(tmp_path: Path) -> None:
    env = _env(tmp_path, IMAGES="agentos-api", PATH=_empty_path(tmp_path))
    res = _run(env, "--resolve")
    assert res.returncode != 0
    assert "crane not found" in res.stderr
