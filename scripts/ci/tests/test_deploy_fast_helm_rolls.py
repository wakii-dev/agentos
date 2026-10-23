"""`deploy-fast.sh --helm` contracts, run against stub docker/kind/kubectl/helm on PATH.

TD-0454: `--helm` must roll the pods after `helm upgrade` (a fixed `:dev` tag with
pullPolicy Never leaves the Deployment spec unchanged, so helm "succeeds" without
restarting a pod).

TD-1630: `--helm` must REFUSE a chart that renders its Secret from values.yaml
placeholders when the gitignored secret.yaml is missing (a git worktree): the
upgrade would overwrite the live Secret with `REPLACE-ME…` values.

The script is copied into a throwaway repo layout (script + the real charts'
values.yaml) so the test controls which secret.yaml exists; no cluster is touched.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/deploy-fast.sh"
CHARTS = ("api", "worker", "bff")

STUB = """#!/usr/bin/env bash
echo "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0") $*" in
  "kind get clusters"*) echo agentos ;;
  kubectl*"config view"*) echo kind-agentos ;;
esac
exit 0
"""


def _fake_repo(tmp_path: Path, with_secret: tuple[str, ...]) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, repo / "scripts/deploy-fast.sh")
    (repo / ".dockerignore").write_text("", encoding="utf-8")
    for svc in CHARTS:
        chart = repo / f"infra/helm/agentos-{svc}"
        chart.mkdir(parents=True)
        shutil.copy2(ROOT / f"infra/helm/agentos-{svc}/values.yaml", chart / "values.yaml")
        if svc in with_secret:
            # Existence is all the script checks; never real values in a test.
            (chart / "secret.yaml").write_text("secrets: {}\n", encoding="utf-8")
    return repo


def _stub_bin(tmp_path: Path) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("docker", "kind", "kubectl", "helm"):
        exe = bindir / name
        exe.write_text(STUB, encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return bindir


def _run(
    tmp_path: Path, *args: str, with_secret: tuple[str, ...] = CHARTS
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    repo = _fake_repo(tmp_path, with_secret)
    log = tmp_path / "calls.log"
    log.touch()
    env = {
        **os.environ,
        "PATH": f"{_stub_bin(tmp_path)}:{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "HEARTBEAT_INTERVAL": "60",
    }
    for key in ("KUBE_CONTEXT", "KIND_CLUSTER_NAME", "APP_NAMESPACE"):
        env.pop(key, None)
    out = subprocess.run(
        ["bash", str(repo / "scripts/deploy-fast.sh"), *args], cwd=repo, env=env,
        capture_output=True, text=True, timeout=120, check=False,
    )
    return out, log.read_text(encoding="utf-8").splitlines()


def test_helm_path_upgrades_then_rolls_the_deployment(tmp_path: Path) -> None:
    out, calls = _run(tmp_path, "--helm", "--no-build", "api")
    assert out.returncode == 0, out.stdout + out.stderr
    upgrade = [i for i, c in enumerate(calls) if c.startswith("helm ") and " upgrade " in c]
    restart = [
        i for i, c in enumerate(calls)
        if c.startswith("kubectl --context kind-agentos rollout restart deployment/agentos-api")
    ]
    assert upgrade, calls
    assert restart, calls
    assert restart[0] > upgrade[0]
    assert any("/infra/helm/agentos-api/secret.yaml" in c for c in calls if c.startswith("helm ")), calls


def test_helm_path_rolls_both_worker_deployments(tmp_path: Path) -> None:
    out, calls = _run(tmp_path, "--helm", "--no-build", "worker")
    assert out.returncode == 0, out.stdout + out.stderr
    assert any(
        "rollout restart deployment/agentos-worker deployment/agentos-worker-browser" in c
        for c in calls
    ), calls


@pytest.mark.parametrize("svc", ["api", "worker"])
def test_helm_refuses_a_placeholder_chart_without_secret_yaml(tmp_path: Path, svc: str) -> None:
    out, calls = _run(tmp_path, "--helm", "--no-build", svc, with_secret=())
    assert out.returncode != 0, out.stdout + out.stderr
    assert f"[{svc}] refusing --helm: missing" in out.stderr
    assert f"infra/helm/agentos-{svc}/secret.yaml" in out.stderr
    # Refused before ANY cluster write: no helm call, no rollout.
    assert not [c for c in calls if c.startswith("helm ")], calls
    assert not [c for c in calls if " rollout " in c], calls


def test_helm_names_every_missing_service(tmp_path: Path) -> None:
    out, _ = _run(tmp_path, "--helm", "--no-build", "api", "worker", with_secret=("worker",))
    assert out.returncode != 0
    assert "[api] refusing --helm" in out.stderr
    assert "[worker] refusing --helm" not in out.stderr


def test_helm_allows_a_chart_that_keeps_live_keys_itself(tmp_path: Path) -> None:
    # bff: `secrets: {}` + lookup in templates/secret.yaml → no placeholder to render.
    out, calls = _run(tmp_path, "--helm", "--no-build", "bff", with_secret=())
    assert out.returncode == 0, out.stdout + out.stderr
    assert any(c.startswith("helm ") and " upgrade " in c for c in calls), calls


def test_plain_restart_never_needs_secret_yaml(tmp_path: Path) -> None:
    out, calls = _run(tmp_path, "--no-build", "api", with_secret=())
    assert out.returncode == 0, out.stdout + out.stderr
    assert not [c for c in calls if c.startswith("helm ")], calls
