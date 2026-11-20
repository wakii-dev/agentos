"""`deploy-fast.sh --helm` contracts, run against stub docker/kubectl/helm on PATH.

The script has ONE target since GitLab #1579 (dev EKS; the kind path is gone), so the stubs
play the EKS side: registry auth handed in as a file (the CI shape, no AWS CLI), the context
resolving to the dev cluster, `--no-build` against a tag the registry "has".

TD-0454: `--helm --no-build` must roll the pods after `helm upgrade` (an unchanged tag rolls
nothing by itself, and a changed Secret has no checksum annotation).

TD-1630: `--helm` must REFUSE a chart that renders its Secret from values.yaml placeholders
when its real-values file (tmp/dev-eks/secrets/agentos-<svc>.secret.yaml) is missing: the
upgrade would overwrite the live Secret with `REPLACE-ME…` values.

#1579: any `--target` other than eks is refused before anything runs.

The script + its libs are copied into a throwaway git repo (the image tag is the commit) so
the test controls which files exist; no cluster, registry or daemon is touched.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/deploy-fast.sh"
CHARTS = ("api", "worker", "bff")
APPS = ("api", "ui-v2", "worker", "bff", "edge-gateway")   # the images `all` rolls out
VENDOR_REST_DF = "connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile"
REGISTRY = "registry.example.test"

STUB = """#!/usr/bin/env bash
echo "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0") $*" in
  kubectl*"config view"*) echo "arn:aws:eks:region:000000000000:cluster/han1a-nonprod-agentos-eks" ;;
esac
exit 0
"""


def _fake_repo(tmp_path: Path, with_secret: tuple[str, ...]) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(ROOT / "scripts/lib", repo / "scripts/lib")
    shutil.copy2(SCRIPT, repo / "scripts/deploy-fast.sh")
    (repo / ".dockerignore").write_text("", encoding="utf-8")
    # Build sources: the script only checks the Dockerfile exists; the stub docker builds nothing.
    (repo / "infra/docker").mkdir(parents=True)
    for svc in APPS:
        (repo / f"infra/docker/{svc}.Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    (repo / VENDOR_REST_DF).parent.mkdir(parents=True)
    shutil.copy2(ROOT / VENDOR_REST_DF, repo / VENDOR_REST_DF)
    secrets = repo / "tmp/dev-eks/secrets"
    secrets.mkdir(parents=True)
    for svc in CHARTS:
        chart = repo / f"infra/helm/agentos-{svc}"
        chart.mkdir(parents=True)
        shutil.copy2(ROOT / f"infra/helm/agentos-{svc}/values.yaml", chart / "values.yaml")
        if svc in with_secret:
            # Existence is all the script checks; never real values in a test.
            (secrets / f"agentos-{svc}.secret.yaml").write_text("secrets: {}\n", encoding="utf-8")
    client = secrets / "oidc-bff-client.json"   # stub client of the env's realm (not a credential)
    client.write_text(json.dumps({"client_id": "stub-client", "client_secret": "stub"}))
    client.chmod(0o600)
    (tmp_path / "auth.json").write_text(json.dumps({"auths": {REGISTRY: {"auth": "c3R1Yg=="}}}))
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.test"]
    subprocess.run([*git, "init", "-q"], check=True)
    (repo / ".gitignore").write_text("tmp/\n", encoding="utf-8")
    subprocess.run([*git, "add", "-A"], check=True)
    # plumbing, not `git commit`: a throwaway fixture needs a HEAD (the image tag), no hooks
    tree = subprocess.run([*git, "write-tree"], check=True, capture_output=True, text=True).stdout.strip()
    sha = subprocess.run([*git, "commit-tree", tree, "-m", "fixture"], check=True,
                         capture_output=True, text=True).stdout.strip()
    subprocess.run([*git, "update-ref", "HEAD", sha], check=True)
    return repo


def _stub_bin(tmp_path: Path) -> Path:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("docker", "kubectl", "helm"):
        exe = bindir / name
        exe.write_text(STUB, encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    plug = tmp_path / "plugins"
    plug.mkdir()
    (plug / "docker-buildx").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (plug / "docker-buildx").chmod(0o755)
    return bindir


def _run(
    tmp_path: Path, *args: str, with_secret: tuple[str, ...] = CHARTS,
    extra_env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    repo = _fake_repo(tmp_path, with_secret)
    log = tmp_path / "calls.log"
    log.touch()
    env = {
        **os.environ,
        "PATH": f"{_stub_bin(tmp_path)}:{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "HEARTBEAT_INTERVAL": "60",
        "TMPDIR": str(tmp_path),
        "DOCKER_CLI_PLUGIN_DIR": str(tmp_path / "plugins"),
        "DEV_EKS_KUBECONFIG": str(tmp_path / "kubeconfig"),
        "DEV_EKS_REGISTRY": REGISTRY,
        "DEV_EKS_REGISTRY_AUTH_FILE": str(tmp_path / "auth.json"),
        **(extra_env or {}),
    }
    for key in ("KUBE_CONTEXT", "KIND_CLUSTER_NAME", "APP_NAMESPACE", "DEV_EKS_OIDC_CLIENT_FILE",
                "DEV_EKS_HOST", "DEV_EKS_OIDC_ISSUER"):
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
        if c.startswith("kubectl --context eks-agentos-dev rollout restart deployment/agentos-api")
    ]
    assert upgrade, calls
    assert restart, calls
    assert restart[0] > upgrade[0]
    helm = next(c for c in calls if c.startswith("helm ") and " upgrade " in c)
    assert "--kube-context eks-agentos-dev" in helm
    assert "/tmp/dev-eks/secrets/agentos-api.secret.yaml" in helm
    assert "/infra/helm/agentos-api/values-dev-eks.yaml" in helm
    assert f"image.repository={REGISTRY}/frt/agentos/agentos-api" in helm


def test_helm_path_rolls_both_worker_deployments(tmp_path: Path) -> None:
    out, calls = _run(tmp_path, "--helm", "--no-build", "worker")
    assert out.returncode == 0, out.stdout + out.stderr
    assert any(
        "rollout restart deployment/agentos-worker deployment/agentos-worker-browser" in c
        for c in calls
    ), calls


@pytest.mark.parametrize("svc", ["api", "worker"])
def test_helm_refuses_a_placeholder_chart_without_its_secret_file(tmp_path: Path, svc: str) -> None:
    out, calls = _run(tmp_path, "--helm", "--no-build", svc, with_secret=())
    assert out.returncode != 0, out.stdout + out.stderr
    assert f"[{svc}] refusing --helm: missing" in out.stderr
    assert f"tmp/dev-eks/secrets/agentos-{svc}.secret.yaml" in out.stderr
    # Refused before ANY cluster write: no helm call, no rollout.
    assert not [c for c in calls if c.startswith("helm ")], calls
    assert not [c for c in calls if " rollout " in c or " set image " in c], calls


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


def test_plain_rollout_never_needs_a_secret_file(tmp_path: Path) -> None:
    out, calls = _run(tmp_path, "--no-build", "api", with_secret=())
    assert out.returncode == 0, out.stdout + out.stderr
    assert not [c for c in calls if c.startswith("helm ")], calls
    assert any("set image deployment/agentos-api" in c for c in calls), calls


@pytest.mark.parametrize("args", [("--target", "kind"), ("--target=kind",)])
def test_any_target_but_eks_is_refused(tmp_path: Path, args: tuple[str, ...]) -> None:
    out, calls = _run(tmp_path, *args, "--no-build", "api")
    assert out.returncode != 0
    assert "the only target is eks" in out.stderr
    assert not calls, calls


def test_explicit_target_eks_still_works(tmp_path: Path) -> None:
    # scripts/ci/deploy-eks.sh calls `deploy-fast.sh --target eks …`.
    out, calls = _run(tmp_path, "--target", "eks", "--no-build", "api", with_secret=())
    assert out.returncode == 0, out.stdout + out.stderr
    assert any("set image deployment/agentos-api" in c for c in calls), calls


def _builds(calls: list[str]) -> dict[str, str]:
    """image ref → the `docker buildx build` call that pushed it."""
    out = {}
    for c in calls:
        if c.startswith("docker buildx build "):
            argv = c.split()
            out[argv[argv.index("-t") + 1]] = c
    return out


def test_all_builds_vendor_rest_with_the_apps_tag_and_never_rolls_it(tmp_path: Path) -> None:
    # spec prod-devops-alignment R-6: the CI deploy (`deploy-eks.sh` → `deploy-fast.sh --target
    # eks all`) leaves ECR dev with every image prod deploys under ONE tag, vendor-rest included.
    out, calls = _run(tmp_path, "--target", "eks", "all", with_secret=(),
                      extra_env={"EKS_BUILDER_USE_EXISTING": "1"})
    assert out.returncode == 0, out.stdout + out.stderr
    builds = _builds(calls)
    repos = {ref.rsplit(":", 1)[0]: ref.rsplit(":", 1)[1] for ref in builds}
    names = {f"agentos-{s}" for s in (*APPS, "mcp-vendor-rest")}
    assert set(repos) == {f"{REGISTRY}/frt/agentos/{n}" for n in names}, sorted(repos)
    assert len(set(repos.values())) == 1, repos            # one tag for all six
    tag = repos[f"{REGISTRY}/frt/agentos/agentos-api"]
    vr = builds[f"{REGISTRY}/frt/agentos/agentos-mcp-vendor-rest:{tag}"]
    argv = vr.split()
    assert argv[argv.index("-f") + 1].endswith(f"/{VENDOR_REST_DF}"), vr
    # Context = the MCP repo template (the Dockerfile's COPY paths are relative to it).
    assert argv[argv.index("--progress=plain") - 1].endswith("/connectors/agentos-mcps-template"), vr
    assert "BASE_REGISTRY=docker.io/library" in vr
    # Build + push only: no dev chart runs it, so nothing is rolled or upgraded for it.
    assert not [c for c in calls if "vendor-rest" in c and not c.startswith("docker buildx build ")]
    assert any("set image deployment/agentos-api" in c for c in calls), calls


def test_app_builds_keep_the_repo_root_context(tmp_path: Path) -> None:
    out, calls = _run(tmp_path, "api", with_secret=(), extra_env={"EKS_BUILDER_USE_EXISTING": "1"})
    assert out.returncode == 0, out.stdout + out.stderr
    (api,) = _builds(calls).values()
    argv = api.split()
    assert argv[argv.index("-f") + 1].endswith("/repo/infra/docker/api.Dockerfile"), api
    assert argv[argv.index("--progress=plain") - 1].endswith("/repo"), api


def test_no_build_all_skips_the_build_only_image(tmp_path: Path) -> None:
    out, calls = _run(tmp_path, "--no-build", "all", with_secret=())
    assert out.returncode == 0, out.stdout + out.stderr
    assert "[mcp-vendor-rest] build-only image: nothing to roll out" in out.stdout
    assert not [c for c in calls if "vendor-rest" in c], calls


def test_vendor_rest_dockerfile_takes_the_builders_base_registry() -> None:
    # The in-cluster builder cannot reach harbor; it passes BASE_REGISTRY (eks-builder.sh).
    text = (ROOT / VENDOR_REST_DF).read_text(encoding="utf-8")
    assert "ARG BASE_REGISTRY=" in text
    assert "FROM ${BASE_REGISTRY}/python:3.12-slim" in text
