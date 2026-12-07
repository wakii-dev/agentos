"""Prod Cowork update feed: chart agentos-cowork-updates and its route switch (#1960).

Renders with ``helm template`` through scripts/deploy/render-helm.sh (no cluster contacted).
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
import yaml

from services.tests.test_deploy_render_helm import ECR, PROD_ENV, ROOT, _digests, _docs, _run, _DIGEST

CHART = ROOT / "infra/helm/agentos-cowork-updates"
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
def test_pod_runs_the_pinned_portal_image_and_may_only_reach_dns_and_the_store(tmp_path: Path) -> None:
    # The feed reuses the Portal image (nginx, uid 101, CA bundle): no image of its own in the prod ECR.
    assert _run(tmp_path, PROD_IMAGE_DIGESTS=_digests()).returncode == 0
    docs = _docs(tmp_path, "agentos-cowork-updates")
    spec = _kind(docs, "Deployment")["spec"]["template"]["spec"]
    tag = PROD_ENV["IMAGE_TAG"]
    assert spec["containers"][0]["image"] == f"{ECR}/agentos-ui-v2:{tag}@{_DIGEST}"
    assert spec["containers"][0]["command"] == ["nginx", "-g", "daemon off;"]
    assert spec["automountServiceAccountToken"] is False and spec["securityContext"]["runAsNonRoot"]
    assert {d["metadata"]["name"] for d in docs if d["kind"] != "ConfigMap"} == {"cowork-updates"}
    egress = _kind(docs, "NetworkPolicy")["spec"]["egress"]
    assert [r["to"][0]["ipBlock"]["cidr"] for r in egress if "ipBlock" in r["to"][0]] == ["198.51.100.0/28"]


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
def test_the_feed_reaches_the_store_like_the_api_when_s3_has_no_cidr(tmp_path: Path) -> None:
    # PROD_EGRESS_S3=none on prod (FCI S3 through the mesh egress DevOps owns): no CIDR rule, DNS only.
    assert _run(tmp_path, PROD_EGRESS_S3="none").returncode == 0
    egress = _kind(_docs(tmp_path, "agentos-cowork-updates"), "NetworkPolicy")["spec"]["egress"]
    assert not any("ipBlock" in r["to"][0] for r in egress)


def test_the_prod_wave_deploys_the_feed_before_the_route() -> None:
    wave = re.search(r'PROD_CD_CHARTS: "([^"]+)"', (ROOT / ".gitlab/ci/prod-cd.yml").read_text()).group(1).split()
    assert wave.index("agentos-cowork-updates") < wave.index("agentos-public-route")
