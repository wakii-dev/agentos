"""G4 of ``scripts/deploy/deploy-prod.sh``: ``render-helm.sh`` (TD-0142).

The gate renders every v3 chart with production-shaped env and then refuses any
manifest that still carries a local/dev default. Two regressions are pinned here:

* the script rendered the deleted ``infra/helm/agentos-ui`` chart, so G4 always failed
  (and never rendered ``agentos-ui-v2`` / ``-bff`` / ``-edge-gateway``);
* the unsafe-default scan only matched the v2 host ``agentops.test``, so the v3 default
  ``AGENTOS_S3_EXTERNAL_URL: http://s3.agentos.test`` passed silently. The scan is now
  generic: any ``*.test`` / ``*.localhost`` / ``localhost`` / loopback host fails.

Runs ``helm template`` only — no cluster is contacted.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "deploy" / "render-helm.sh"
CHARTS = (
    "agentos-api", "agentos-worker", "agentos-ui-v2", "agentos-bff", "agentos-edge-gateway",
    "agentos-public-route",
)

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)

PROD_ENV = {
    "APP_NAMESPACE": "agentos-prod",
    "PROD_HOST": "agentos.example.com",
    "API_IMAGE": "registry.example.com/agentos-api:1.2.3",
    "UI_IMAGE": "registry.example.com/agentos-ui-v2:1.2.3",
    "WORKER_IMAGE": "registry.example.com/agentos-worker:1.2.3",
    "BROWSER_WORKER_IMAGE": "registry.example.com/agentos-worker:1.2.3",
    "BFF_IMAGE": "registry.example.com/agentos-bff:1.2.3",
    "EDGE_GATEWAY_IMAGE": "registry.example.com/agentos-edge-gateway:1.2.3",
    "AGENTOS_DB_URL": "postgresql://set-by-secret-manager",
    "AGENTOS_TEMPORAL_HOST": "temporal.example.com:7233",
    "AGENTOS_KEYCLOAK_ISSUER": "https://sso.example.com/realms/agentos",
    "AGENTOS_KEYCLOAK_JWKS_URL": "https://sso.example.com/realms/agentos/protocol/openid-connect/certs",
    "AGENTOS_S3_ENDPOINT": "https://s3-internal.example.com",
    "AGENTOS_S3_EXTERNAL_URL": "https://s3.example.com",
    "AGENTOS_S3_BUCKET": "agentos-artifacts",
    "AGENTOS_ENVIRONMENT": "production",
}


def _run(tmp_path: Path, **overrides: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", str(tmp_path))}
    env.update(PROD_ENV)
    env.update(overrides)
    return subprocess.run(
        ["bash", str(SCRIPT), "--output", str(tmp_path / "out")],
        capture_output=True,
        text=True,
        env=env,
    )


def test_prod_env_renders_every_v3_chart_and_passes(tmp_path: Path) -> None:
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "G4 render gate PASS" in result.stdout
    rendered = sorted(p.stem for p in (tmp_path / "out").glob("*.yaml"))
    assert rendered == sorted(CHARTS)
    api = (tmp_path / "out" / "agentos-api.yaml").read_text()
    # The S3 public host and its CORS origin come from env, not the kind default.
    assert 'AGENTOS_S3_EXTERNAL_URL: "https://s3.example.com"' in api
    assert "- host: s3.example.com" in api
    assert 'cors-allow-origin: "https://agentos.example.com"' in api
    bff = (tmp_path / "out" / "agentos-bff.yaml").read_text()
    assert "agentos-api.agentos-prod.svc.cluster.local" in bff
    # Behind the Istio gateway the BFF sees http (TLS ends at the ALB): Secure + origin are
    # stated, never inferred (spec prod-istio-routing Design "Scheme/origin").
    assert '- name: AGENTOS_BFF_COOKIE_SECURE\n              value: "true"' in bff
    assert ('- name: AGENTOS_BFF_ALLOWED_ORIGINS\n              value: "https://agentos.example.com"'
            in bff)
    # R-6: public ingress only from the Istio external gateway pods, never ingress-nginx.
    for chart in ("agentos-api", "agentos-bff", "agentos-edge-gateway"):
        text = (tmp_path / "out" / f"{chart}.yaml").read_text()
        assert "kubernetes.io/metadata.name: istio-system" in text, chart
        assert "istio: external-gateway" in text, chart
        assert "kubernetes.io/metadata.name: ingress-nginx" not in text, chart
    # Hop count is measured per env: unset ⇒ not rendered (apps keep the legacy rule).
    assert "TRUST_PROXY_HOPS" not in api + bff


def test_trust_proxy_hops_reaches_api_and_bff(tmp_path: Path) -> None:
    result = _run(tmp_path, TRUST_PROXY_HOPS="3")
    assert result.returncode == 0, result.stderr
    out = tmp_path / "out"
    assert 'AGENTOS_TRUST_PROXY_HOPS: "3"' in (out / "agentos-api.yaml").read_text()
    assert ('- name: AGENTOS_BFF_TRUST_PROXY_HOPS\n              value: "3"'
            in (out / "agentos-bff.yaml").read_text())


def test_malformed_trust_proxy_hops_fails(tmp_path: Path) -> None:
    result = _run(tmp_path, TRUST_PROXY_HOPS="two")
    assert result.returncode == 1
    assert "TRUST_PROXY_HOPS" in result.stderr


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("PROD_HOST", "portal.agentos.test"),
        ("AGENTOS_S3_EXTERNAL_URL", "http://s3.agentos.test"),
        ("AGENTOS_S3_EXTERNAL_URL", "http://localhost:9000"),
        ("AGENTOS_S3_EXTERNAL_URL", "http://127.0.0.1:9000"),
        ("AGENTOS_KEYCLOAK_ISSUER", "http://sso.portal.localhost/realms/agentos"),
        ("AGENTOS_TEMPORAL_HOST", "host.docker.internal:7233"),
        ("API_IMAGE", "registry.example.com/agentos-api:dev"),
        ("BFF_IMAGE", "registry.example.com/agentos-bff:latest"),
    ],
)
def test_a_leftover_dev_default_fails_the_gate(tmp_path: Path, key: str, value: str) -> None:
    result = _run(tmp_path, **{key: value})
    assert result.returncode == 1, result.stdout
    assert "unsafe development defaults" in result.stderr


def test_missing_s3_external_url_is_required(tmp_path: Path) -> None:
    result = _run(tmp_path, AGENTOS_S3_EXTERNAL_URL="")
    assert result.returncode == 1
    assert "Missing required env: AGENTOS_S3_EXTERNAL_URL" in result.stderr
