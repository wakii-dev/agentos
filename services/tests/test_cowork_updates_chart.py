"""Prod Cowork update feed: chart agentos-cowork-updates, its route switch and the image mirror (#1960).

Renders with ``helm template`` through scripts/deploy/render-helm.sh (no cluster contacted); the mirror
script runs against a stub ``crane``.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from test_deploy_render_helm import ECR, ROOT, _docs, _run

CHART = ROOT / "infra/helm/agentos-cowork-updates"
VALUES = yaml.safe_load((CHART / "values.yaml").read_text())
PIN = VALUES["image"]["digest"]
MIRROR = ROOT / "scripts/ci/prod-mirror-image.sh"
needs_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")


def _kind(docs: list[dict], kind: str) -> dict:
    return next(d for d in docs if d["kind"] == kind)


def _directives(conf: str) -> list[str]:
    return [ln.strip() for ln in conf.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def _jenkins(name: str) -> str:
    text = (ROOT / "infra/jenkins/cowork-release-prod.Jenkinsfile").read_text()
    return re.search(rf"def {name} = '([^']+)'", text).group(1)


@needs_helm
def test_feed_reads_the_bucket_the_prod_job_writes_and_matches_the_dev_manifest(tmp_path: Path) -> None:
    assert _run(tmp_path).returncode == 0
    conf = _kind(_docs(tmp_path, "agentos-cowork-updates"), "ConfigMap")["data"]["nginx.conf"]
    host = _jenkins("PROD_FEED_S3_ENDPOINT").removeprefix("https://")
    manifest = yaml.safe_load_all((ROOT / "infra/k8s/local/cowork-updates.yaml").read_text())
    dev = _kind(list(manifest), "ConfigMap")["data"]["nginx.conf"]
    minio = "minio.agentos-infra.svc.cluster.local:9000"
    expected = dev.replace(f"http://{minio}/cowork-releases/", f"https://{host}/{_jenkins('PROD_FEED_BUCKET')}/")
    assert _directives(conf) == _directives(expected.replace(minio, host))


@needs_helm
def test_pod_runs_the_pinned_mirror_and_may_only_reach_dns_and_the_store(tmp_path: Path) -> None:
    assert _run(tmp_path).returncode == 0
    docs = _docs(tmp_path, "agentos-cowork-updates")
    spec = _kind(docs, "Deployment")["spec"]["template"]["spec"]
    assert spec["containers"][0]["image"] == f"{ECR}/nginx-unprivileged:{VALUES['image']['tag']}@{PIN}"
    assert spec["automountServiceAccountToken"] is False and spec["securityContext"]["runAsNonRoot"]
    assert {d["metadata"]["name"] for d in docs if d["kind"] != "ConfigMap"} == {"cowork-updates"}
    egress = _kind(docs, "NetworkPolicy")["spec"]["egress"]
    assert [r["to"][0]["ipBlock"]["cidr"] for r in egress if "ipBlock" in r["to"][0]] == ["203.0.113.64/27"]


@needs_helm
@pytest.mark.parametrize("charts, routed", [("agentos-cowork-updates agentos-public-route", True),
                                            ("agentos-public-route", False)])
def test_the_route_exists_only_in_a_run_that_deploys_the_feed(tmp_path: Path, charts: str, routed: bool) -> None:
    assert _run(tmp_path, PROD_CHARTS=charts).returncode == 0
    vs = _kind(_docs(tmp_path, "agentos-public-route"), "VirtualService")
    rules = {r.get("name"): r for r in vs["spec"]["http"]}
    assert ("cowork-updates" in rules) is routed
    if routed:
        dest = rules["cowork-updates"]["route"][0]["destination"]
        assert dest["host"].startswith("cowork-updates") and dest["port"]["number"] == 80
        assert list(rules).index("cowork-updates") < list(rules).index("ui-v2")


@needs_helm
@pytest.mark.parametrize("value", ["", "none", "0.0.0.0/0:443"])
def test_the_feed_needs_an_exact_egress_list(tmp_path: Path, value: str) -> None:
    result = _run(tmp_path, PROD_EGRESS_COWORK_FEED=value)
    assert result.returncode != 0 and "PROD_EGRESS_COWORK_FEED" in result.stderr


def test_the_current_prod_wave_does_not_include_the_feed_yet() -> None:
    # Turning it on needs the ECR repository and the egress list on the runner: a deliberate one-line change.
    wave = re.search(r'PROD_CD_CHARTS: "([^"]+)"', (ROOT / ".gitlab/ci/prod-cd.yml").read_text()).group(1)
    assert "agentos-cowork-updates" not in wave.split()


CRANE = """#!/usr/bin/env bash
echo "$*" >> "$STUB/crane.log"
case "$1" in
  digest) [ -f "$STUB/have" ] || exit 1; cat "$STUB/have" ;;
  copy) [ -z "${COPY_FAILS:-}" ] || exit 1; printf '%s' "${COPIED:-${2##*@}}" > "$STUB/have" ;;
esac
"""


def _mirror(tmp_path: Path, have: str = "", **env: str) -> tuple[subprocess.CompletedProcess[str], str]:
    stub = tmp_path / "crane"
    stub.write_text(CRANE)
    stub.chmod(0o755)
    if have:
        (tmp_path / "have").write_text(have)
    result = subprocess.run(
        ["bash", str(MIRROR), str(CHART / "values.yaml")], capture_output=True, text=True,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "STUB": str(tmp_path), "PROD_ECR_PREFIX": ECR, **env})
    log = tmp_path / "crane.log"
    return result, log.read_text() if log.exists() else ""


def test_mirror_copies_by_digest_into_the_prod_repository(tmp_path: Path) -> None:
    result, log = _mirror(tmp_path)
    assert result.returncode == 0, result.stderr
    assert f"copy docker.io/nginxinc/nginx-unprivileged@{PIN} {ECR}/nginx-unprivileged:1.29-alpine" in log


def test_mirror_skips_an_image_already_there(tmp_path: Path) -> None:
    result, log = _mirror(tmp_path, have=PIN)
    assert result.returncode == 0 and "copy" not in log


@pytest.mark.parametrize("have, env, message", [
    ("sha256:" + "1" * 64, {}, "tags are immutable"),
    ("", {"COPY_FAILS": "1"}, "does the ECR repository"),
    ("", {"COPIED": "sha256:" + "2" * 64}, "differs from the pin"),
])
def test_mirror_fails_loud(tmp_path: Path, have: str, env: dict[str, str], message: str) -> None:
    result, _ = _mirror(tmp_path, have=have, **env)
    assert result.returncode != 0 and message in result.stderr
