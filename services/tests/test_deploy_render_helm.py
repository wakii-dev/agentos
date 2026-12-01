"""G4 of the prod deploy: ``render-helm.sh`` + the shared builder ``lib/helm-args.sh``.

Spec docs/specs/prod-readiness.html R-4 (overlay ``values-prod-eks.yaml`` per chart, every
environment value from validated env) and R-5 (ONE builder of helm arguments, used by both
``helm template`` here and ``helm upgrade`` in the deploy). Pinned regressions:

* TD-0142: the script rendered the deleted ``agentos-ui`` chart and the unsafe-default scan
  only knew the v2 host, so dev defaults passed silently — the scan is generic;
* a prod render must not carry an Ingress, a MinIO object, a plain Secret competing with an
  ExternalSecret, an image outside the prod ECR prefix, a pod off the AgentOS NodePool, or a
  PDB on a single replica; a missing environment value fails naming the env var.

Runs ``helm template`` only — no cluster or registry is contacted.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "deploy" / "render-helm.sh"
LIB = ROOT / "scripts" / "deploy" / "lib" / "helm-args.sh"
HELM = ROOT / "infra" / "helm"
CHARTS = (
    "agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway", "agentos-ui-v2",
    "agentos-mcp-gateway", "agentos-mcp-external-gateway", "agentos-cowork-updates", "agentos-public-route",
)
ECR = "123456789012.dkr.ecr.ap-southeast-1.amazonaws.com/frt/agentos"

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)

PROD_ENV = {
    "PROD_ECR_PREFIX": ECR,
    "IMAGE_TAG": "dev-0123456789ab",
    "PROD_HOST": "agentos.example.com",
    "PUBLIC_ROUTE_GATEWAY_REF": "istio-system/istio-external-gateway",
    "AGENTOS_KEYCLOAK_ISSUER": "https://sso.example.com/realms/agentos",
    "AGENTOS_KEYCLOAK_JWKS_URL":
        "https://sso.example.com/realms/agentos/protocol/openid-connect/certs",
    "PROD_KEYCLOAK_ROPC_CLIENT_ID": "agentos-bff",
    "AGENTOS_TEMPORAL_HOST": "temporal-frontend.agentos-infra.svc.cluster.local:7233",
    "AGENTOS_S3_ENDPOINT": "https://s3-internal.example.com",
    "AGENTOS_S3_EXTERNAL_URL": "https://s3.example.com",
    "AGENTOS_S3_BUCKET": "agentos-artifacts",
    "AGENTOS_S3_REGION": "hn-1",
    "AGENTOS_S3_ADDRESSING_STYLE": "path",
    "PROD_DB_HOST": "pg-rw.agentos-infra.svc.cluster.local",
    "PROD_DB_NAME": "agentos",
    "PROD_DB_DIRECT_HOST": "pg-rw.agentos-infra.svc.cluster.local",
    "PROD_LLM_BASE_URL": "http://192.0.2.95:8090",
    "PROD_OTEL_ENDPOINT": "http://otel-collector.agentos-infra.svc.cluster.local:4317",
    "PROD_FPTCHAT_ESCALATION_GROUP": "ops-group-id",
    "PROD_FPTCHAT_ESCALATION_EMAIL": "ops@example.com",
    "PROD_LOG_CENTER_INDEX_PREFIX": "logs-prod-agentos",
    "PROD_EGRESS_LLM": "192.0.2.95/32:8090",
    "PROD_EGRESS_OIDC": "203.0.113.10/32:443",
    "PROD_EGRESS_S3": "198.51.100.0/28:443",
    "PROD_EGRESS_HTTPS": "192.0.2.0/24:443,203.0.113.20/32:443",
    "PROD_EGRESS_MCP": "198.51.100.128/25:443",
    "PROD_EGRESS_COWORK_FEED": "203.0.113.64/27:443",
}
_EXT_SERVERS = ("acme-social", "meta-instagram", "meta-pages", "meta-whatsapp", "tiktok-ads",
                "tiktok-shop", "zalo-oa")
_ADAPTER = "http://agentos-mcp-ext-adapter.agentos-external.svc.cluster.local:8000"
_KEY = {"key": {"value": {"file": "/var/run/ext-gateway/adapter-key/key"}}}


def _fixtures(tmp_path: Path) -> dict[str, str]:
    """The three environment data files (fake prod registry render + realm JWKS)."""
    gw = tmp_path / "mcp-gateway.yaml"
    gw.write_text(yaml.safe_dump({"agentgateway-standalone": {"config": {"mcp": {
        "policies": {"mcpAuthorization": {"rules": [
            'mcp.tool.target == "inside" && jwt.azp in ["agentos-runtime-fptshop"]']}},
        "targets": [{"name": "inside", "mcp": {"host": "https://mcp-inside.example.com/mcp"},
                     "policies": {"backendAuth": {"passthrough": {}}}}],
    }}}}))
    ext = tmp_path / "mcp-external.yaml"
    ext.write_text(yaml.safe_dump({
        "environment": "prod",
        "egressProxy": {"allowList": [f"api.{s}.example.com" for s in _EXT_SERVERS]},
        "adapter": {"servers": list(_EXT_SERVERS),
                    "baseUrls": {s: f"https://api.{s}.example.com" for s in _EXT_SERVERS},
                    "appCredentials": {"servers": ["tiktok-shop", "zalo-oa"]}},
        "agentgateway-standalone": {"config": {"mcp": {"targets": [
            {"name": s, "mcp": {"host": f"{_ADAPTER}/{s}/mcp"}, "policies": {"backendAuth": _KEY}}
            for s in (*_EXT_SERVERS, "vendor-oauth")]}}},
    }))
    jwks = tmp_path / "jwks.json"
    jwks.write_text('{"keys":[{"kty":"RSA","kid":"t","n":"x","e":"AQAB"}]}')
    return {"PROD_MCP_GATEWAY_VALUES": str(gw), "PROD_MCP_EXTERNAL_GATEWAY_VALUES": str(ext),
            "PROD_OIDC_JWKS_FILE": str(jwks)}


def _env(tmp_path: Path, path: str | None = None, **overrides: str) -> dict[str, str]:
    env = {"PATH": path or os.environ["PATH"], "HOME": os.environ.get("HOME", str(tmp_path))}
    env.update(PROD_ENV)
    env.update(_fixtures(tmp_path))
    env.update(overrides)
    return env


def _run(tmp_path: Path, **overrides: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(SCRIPT), "--output", str(tmp_path / "out")],
                          capture_output=True, text=True, env=_env(tmp_path, **overrides))


def _docs(tmp_path: Path, chart: str) -> list[dict]:
    text = (tmp_path / "out" / f"{chart}.yaml").read_text()
    return [d for d in yaml.safe_load_all(text) if isinstance(d, dict)]


@pytest.fixture(scope="module")
def rendered(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[dict]]:
    tmp = tmp_path_factory.mktemp("prod-render")
    result = _run(tmp)
    assert result.returncode == 0, result.stderr
    assert "G4 render gate PASS" in result.stdout
    return {c: _docs(tmp, c) for c in CHARTS}


def _pod_specs(docs: list[dict]) -> list[tuple[str, dict, dict]]:
    return [(f"{d['kind']}/{d['metadata']['name']}", d, d["spec"]["template"]["spec"])
            for d in docs if d["kind"] in ("Deployment", "StatefulSet", "DaemonSet", "Job")]


def test_prod_env_renders_every_chart_and_passes(tmp_path: Path) -> None:
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert sorted(p.stem for p in (tmp_path / "out").glob("*.yaml")) == sorted(CHARTS)
    bff = (tmp_path / "out" / "agentos-bff.yaml").read_text()
    # Behind the Istio gateway the BFF sees http (TLS ends at the ALB): Secure + origin are
    # stated, never inferred (spec prod-istio-routing Design "Scheme/origin").
    assert '- name: AGENTOS_BFF_COOKIE_SECURE\n              value: "true"' in bff
    assert ('- name: AGENTOS_BFF_ALLOWED_ORIGINS\n              value: "https://agentos.example.com"'
            in bff)
    assert "agentos-api.agentos.svc.cluster.local" in bff
    for chart in ("agentos-api", "agentos-bff", "agentos-edge-gateway"):
        text = (tmp_path / "out" / f"{chart}.yaml").read_text()
        assert "kubernetes.io/metadata.name: istio-system" in text, chart
        assert "istio: external-gateway" in text, chart
        assert "kubernetes.io/metadata.name: ingress-nginx" not in text, chart
    api = (tmp_path / "out" / "agentos-api.yaml").read_text()
    assert "TRUST_PROXY_HOPS" not in api + bff
    assert 'AGENTOS_S3_REGION: "hn-1"' in api and 'AGENTOS_ENVIRONMENT: "production"' in api
    assert 'LLM_BASE_URL_GUARD: "http://192.0.2.95:8090/v1"' in api


def test_prod_runs_only_the_faq_tier_on_anthropic(rendered: dict[str, list[dict]]) -> None:
    # B 2026-11-19 (#2306, ADR-0084): FAQ tier = Anthropic claude-opus-5-5 (the key from the
    # release's Secrets Manager bundle); every other tier stays on the H100.
    for chart in ("agentos-api", "agentos-worker"):
        (cm,) = [d for d in rendered[chart]
                 if d["kind"] == "ConfigMap" and d["metadata"]["name"] == f"{chart}-config"]
        env = cm["data"]
        providers = {k.removeprefix("LLM_PROVIDER_"): v for k, v in env.items()
                     if k.startswith("LLM_PROVIDER_")}
        assert providers.pop("FAQ", None) == "anthropic", chart
        assert env.get("LLM_MODEL_FAQ") == "claude-opus-5-5", chart
        assert "LLM_EXTRA_BODY_FAQ" not in env, chart  # refused for anthropic (config_llm)
        assert env.get("LLM_TOOL_CHOICE_FAQ") == "auto", chart  # no forced tool on Opus 5.5
        assert [k for k in env if k.startswith("LLM_TOOL_CHOICE_")] == ["LLM_TOOL_CHOICE_FAQ"]
        assert providers and set(providers.values()) == {"openai_compat"}, (chart, providers)
        for tier in providers:
            assert env.get(f"LLM_BASE_URL_{tier}") == "http://192.0.2.95:8090/v1", (chart, tier)
        # #2522: without the aegis base the pack seed wrote the pack's mock URL on prod.
        assert env.get("AGENTOS_MCP_AEGIS_BASE_URL", "").startswith("http://"), chart
        assert "mcp-mock" not in env["AGENTOS_MCP_AEGIS_BASE_URL"], chart
        (es,) = [d for d in rendered[chart] if d["kind"] == "ExternalSecret"
                 and d["metadata"]["name"] == f"{chart}-secret"]
        refs = {x["secretKey"]: x["remoteRef"] for x in es["spec"]["data"]}
        assert refs.get("anthropic_api_key") == {
            "key": f"/agentos/prod/{chart}", "property": "llm.anthropic_api_key"}, chart
        tmpl = es["spec"]["target"]["template"]["data"]
        assert tmpl.get("ANTHROPIC_API_KEY") == "{{ .anthropic_api_key }}", chart


def test_prod_log_center_ships_to_the_production_ingest(
        rendered: dict[str, list[dict]]) -> None:
    # #2316 (DevOps 2026-11-19): prod ships to the production ingest with the prod
    # log-center.auth of its own bundle; the non-prod ingest refuses the prod user (403).
    for chart in ("agentos-api", "agentos-worker"):
        (cm,) = [d for d in rendered[chart]
                 if d["kind"] == "ConfigMap" and d["metadata"]["name"] == f"{chart}-config"]
        assert cm["data"].get("AGENTOS_LOG_CENTER_ENABLED") == "true", chart
        assert cm["data"].get("AGENTOS_LOG_CENTER_URL") == "https://han-log-ingest.ict.frt.vn", chart
        (es,) = [d for d in rendered[chart] if d["kind"] == "ExternalSecret"
                 and d["metadata"]["name"] == f"{chart}-secret"]
        refs = [x["remoteRef"] for x in es["spec"]["data"]
                if x["remoteRef"].get("property") == "log-center.auth"]
        assert refs == [{"key": f"/agentos/prod/{chart}", "property": "log-center.auth"}], chart


def test_prod_sizing_follows_the_measured_use(rendered: dict[str, list[dict]]) -> None:
    # #2322 (prod measurement 2026-11-19, tmp report infra-optimise-2026-11-19): api request =
    # warm size so the memory HPA stops pinning max; worker CPU request covers its periodic
    # bursts and a 120 s scaleUp window ignores them; scaleDown shaping stays from values.yaml.
    want = {
        "agentos-api": ({"cpu": "500m", "memory": "1280Mi"}, {"cpu": "1500m", "memory": "3Gi"},
                        (2, 4, 70, 90)),
        "agentos-worker": ({"cpu": "500m", "memory": "2Gi"}, {"cpu": "2", "memory": "8Gi"},
                           (2, 5, 70, 80)),
    }
    for chart, (requests, limits, (lo, hi, cpu, mem)) in want.items():
        (deploy,) = [d for d in rendered[chart]
                     if d["kind"] == "Deployment" and d["metadata"]["name"] == chart]
        (main,) = [c for c in deploy["spec"]["template"]["spec"]["containers"]
                   if c["name"] == chart.removeprefix("agentos-")]
        res = {k: dict(v) for k, v in main["resources"].items()}
        if chart == "agentos-worker":  # #2327 H-17: the /tmp emptyDir is bounded
            assert res["requests"].pop("ephemeral-storage") == "512Mi"
            assert res["limits"].pop("ephemeral-storage") == "6Gi"
        assert res == {"requests": requests, "limits": limits}, chart
        (hpa,) = [d for d in rendered[chart] if d["kind"] == "HorizontalPodAutoscaler"]
        spec = hpa["spec"]
        assert (spec["minReplicas"], spec["maxReplicas"]) == (lo, hi), chart
        targets = {m["resource"]["name"]: m["resource"]["target"]["averageUtilization"]
                   for m in spec["metrics"]}
        assert targets == {"cpu": cpu, "memory": mem}, chart
    (worker_hpa,) = [d for d in rendered["agentos-worker"]
                     if d["kind"] == "HorizontalPodAutoscaler"]
    assert worker_hpa["spec"]["behavior"] == {
        "scaleUp": {"stabilizationWindowSeconds": 120},
        "scaleDown": {"stabilizationWindowSeconds": 600,
                      "policies": [{"type": "Pods", "value": 1, "periodSeconds": 300}]},
    }
    (api_hpa,) = [d for d in rendered["agentos-api"] if d["kind"] == "HorizontalPodAutoscaler"]
    assert "behavior" not in api_hpa["spec"]


def test_no_ingress_minio_or_competing_secret(rendered: dict[str, list[dict]]) -> None:
    for chart, docs in rendered.items():
        kinds = {(d["kind"], d["metadata"]["name"]) for d in docs}
        assert not [k for k in kinds if k[0] == "Ingress"], chart
        assert not [k for k in kinds if "minio" in k[1]], chart
        targets = {d["spec"]["target"]["name"] for d in docs if d["kind"] == "ExternalSecret"}
        secrets = {d["metadata"]["name"] for d in docs if d["kind"] == "Secret"}
        assert not targets & secrets, f"{chart}: plain Secret competes with ESO: {targets & secrets}"
    for chart in ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
                  "agentos-mcp-external-gateway"):
        assert any(d["kind"] == "ExternalSecret" for d in rendered[chart]), chart


def test_prod_secrets_come_from_the_aws_secretsmanager_store(
        rendered: dict[str, list[dict]]) -> None:
    # B 2026-11-18 (#2251): the namespaced SecretStore DevOps created. #2261: DevOps' IAM lets a
    # namespace read only its own SM names, so each release reads ONE bundle
    # /agentos/prod/<release> (+ the flat DevOps S3 secret for api/worker) and nothing else.
    for chart, docs in rendered.items():
        for es in (d for d in docs if d["kind"] == "ExternalSecret"):
            ref = es["spec"]["secretStoreRef"]
            assert (ref["kind"], ref["name"]) == ("SecretStore", "aws-secretsmanager"), chart
            keys = [x["remoteRef"]["key"] for x in es["spec"].get("data", [])]
            allowed = {f"/agentos/prod/{chart}"}
            if chart in ("agentos-api", "agentos-worker"):
                allowed.add("/agentos/prod/s3/agentos-prod")
            assert keys and set(keys) <= allowed, (chart, keys)


def test_every_image_is_under_the_prod_ecr_prefix(rendered: dict[str, list[dict]]) -> None:
    seen = 0
    for chart, docs in rendered.items():
        for name, _, spec in _pod_specs(docs):
            for c in spec.get("containers", []) + spec.get("initContainers", []):
                assert c["image"].startswith(ECR + "/"), f"{chart} {name}: {c['image']}"
                seen += 1
    assert seen >= 10  # api, migrate, worker, browser, bff, edge, ui, 2× agentgateway, adapter…


def test_every_pod_runs_on_the_agentos_nodepool(rendered: dict[str, list[dict]]) -> None:
    toleration = {"key": "dedicated", "operator": "Equal", "value": "agentos",
                  "effect": "NoSchedule"}
    for chart, docs in rendered.items():
        for name, _, spec in _pod_specs(docs):
            assert spec.get("nodeSelector") == {"karpenter.sh/nodepool": "eks-agentos"}, (
                f"{chart} {name}")
            assert toleration in spec.get("tolerations", []), f"{chart} {name}"


def _effective_replicas(docs: list[dict], deploy: dict) -> int:
    for d in docs:
        if d["kind"] == "HorizontalPodAutoscaler" and \
                d["spec"]["scaleTargetRef"]["name"] == deploy["metadata"]["name"]:
            return int(d["spec"]["minReplicas"])
    return int(deploy["spec"].get("replicas", 1))


def test_pdb_exactly_where_replicas_are_at_least_two(rendered: dict[str, list[dict]]) -> None:
    for chart, docs in rendered.items():
        deploys = [d for d in docs if d["kind"] == "Deployment"]
        pdbs = [d for d in docs if d["kind"] == "PodDisruptionBudget"]
        for pdb in pdbs:
            sel = pdb["spec"]["selector"]["matchLabels"]
            matched = [d for d in deploys
                       if sel.items() <= d["spec"]["template"]["metadata"]["labels"].items()]
            assert matched, f"{chart}: PDB {pdb['metadata']['name']} selects nothing"
            for d in matched:
                assert _effective_replicas(docs, d) >= 2, f"{chart}: PDB on a single replica"
        for d in deploys:
            if _effective_replicas(docs, d) >= 2:
                labels = d["spec"]["template"]["metadata"]["labels"].items()
                assert any(p["spec"]["selector"]["matchLabels"].items() <= labels for p in pdbs), (
                    f"{chart}: {d['metadata']['name']} has ≥ 2 replicas but no PDB")


def test_app_egress_is_an_allow_list(rendered: dict[str, list[dict]]) -> None:
    """N7: api/bff egress = exact CIDRs from PROD_EGRESS_*, never 0.0.0.0/0."""
    def cidrs(chart: str) -> set[str]:
        out = set()
        for d in rendered[chart]:
            if d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == chart:
                for rule in d["spec"].get("egress", []):
                    out |= {t["ipBlock"]["cidr"] for t in rule.get("to", []) if "ipBlock" in t}
        return out
    assert cidrs("agentos-api") == {"192.0.2.95/32", "203.0.113.10/32", "198.51.100.0/28",
                                    "192.0.2.0/24", "203.0.113.20/32"}
    assert cidrs("agentos-bff") == {"203.0.113.10/32"}
    assert {"192.0.2.95/32", "198.51.100.128/25"} <= cidrs("agentos-worker")
    # #2235: the internal MCP gateway reaches only the JWKS (OIDC) and the MCP backends.
    assert cidrs("agentos-mcp-gateway") == {"203.0.113.10/32", "198.51.100.128/25"}


def test_mcp_gateway_policy_matches_its_pods_and_callers(
        rendered: dict[str, list[dict]]) -> None:
    """#2235 boundary, both sides: the gateway policy selects the gateway pods, admits the
    api/worker pods by their real labels, and the api's own egress rule selects the gateway."""
    def pod_labels(chart: str) -> list[dict]:
        return [d["spec"]["template"]["metadata"]["labels"]
                for d in rendered[chart] if d["kind"] == "Deployment"]
    (pol,) = [d for d in rendered["agentos-mcp-gateway"] if d["kind"] == "NetworkPolicy"]
    sel = pol["spec"]["podSelector"]["matchLabels"]
    (gw_pod,) = pod_labels("agentos-mcp-gateway")
    assert sel.items() <= gw_pod.items()
    callers = [f["podSelector"]["matchLabels"] for f in pol["spec"]["ingress"][0]["from"]]
    for chart in ("agentos-api", "agentos-worker"):
        assert any(c.items() <= p.items() for c in callers for p in pod_labels(chart)), chart
    (api_pol,) = [d for d in rendered["agentos-api"]
                  if d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == "agentos-api"]
    to_gw = [r for r in api_pol["spec"]["egress"] for t in r.get("to", [])
             if "podSelector" in t and t["podSelector"]["matchLabels"].items() <= gw_pod.items()
             and t["podSelector"]["matchLabels"]]
    assert to_gw and to_gw[0]["ports"] == pol["spec"]["ingress"][0]["ports"]


@pytest.mark.parametrize("key", ["PROD_ECR_PREFIX", "IMAGE_TAG", "AGENTOS_S3_EXTERNAL_URL",
                                 "AGENTOS_S3_REGION", "PROD_DB_DIRECT_HOST", "PROD_LLM_BASE_URL",
                                 "PROD_EGRESS_OIDC", "PROD_EGRESS_MCP", "PROD_EGRESS_S3",
                                 "PROD_MCP_EXTERNAL_GATEWAY_VALUES", "PROD_OIDC_JWKS_FILE",
                                 "PUBLIC_ROUTE_GATEWAY_REF"])
def test_a_missing_required_env_fails_naming_it(tmp_path: Path, key: str) -> None:
    result = _run(tmp_path, **{key: ""})
    assert result.returncode == 1
    assert f"Missing required env: {key}" in result.stderr
    assert not list((tmp_path / "out").glob("*.yaml")), "nothing may render on a missing value"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("PROD_EGRESS_HTTPS", "0.0.0.0/0:443"),
        ("PROD_EGRESS_LLM", "192.0.2.95:8090"),
        ("PROD_ECR_PREFIX", "registry.example.com/agentos"),
        ("AGENTOS_S3_ADDRESSING_STYLE", "host"),
        ("PROD_MCP_GATEWAY_VALUES", "/nonexistent/values.yaml"),
        ("PROD_OTEL_ENDPOINT", "otel-collector:4317"),
        # `none` is only for the groups the mesh egress gateway can carry (S3 / HTTPS / MCP).
        ("PROD_EGRESS_LLM", "none"),
        ("PROD_EGRESS_OIDC", "none"),
        ("PROD_EGRESS_S3", "none,10.0.0.1/32:443"),
        ("PROD_CHARTS", "agentos-api agentos-nope"),
        ("PROD_CHARTS", " , "),
        # A list with no entry is not "nothing to open": that is spelled `none` (S3/HTTPS/MCP).
        ("PROD_EGRESS_LLM", ","),
        ("PROD_EGRESS_S3", ","),
    ],
)
def test_a_malformed_env_fails_naming_it(tmp_path: Path, key: str, value: str) -> None:
    result = _run(tmp_path, **{key: value})
    assert result.returncode == 1
    assert key in result.stderr


def _egress_cidrs(docs: list[dict], chart: str) -> set[str]:
    return {t["ipBlock"]["cidr"] for d in docs
            if d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == chart
            for rule in d["spec"].get("egress", []) for t in rule.get("to", []) if "ipBlock" in t}


def test_without_a_collector_tracing_is_off_and_said_so(tmp_path: Path) -> None:
    """Prod has no OTel collector yet: an unset PROD_OTEL_ENDPOINT renders, with tracing off."""
    result = _run(tmp_path, PROD_OTEL_ENDPOINT="")
    assert result.returncode == 0, result.stderr
    assert "NOTE PROD_OTEL_ENDPOINT unset — tracing off" in result.stdout
    for chart in ("agentos-api", "agentos-worker"):
        assert "OTEL_EXPORTER_OTLP_ENDPOINT" not in (tmp_path / "out" / f"{chart}.yaml").read_text()
    gateway = (tmp_path / "out" / "agentos-mcp-gateway.yaml").read_text()
    assert "tracing" not in gateway and "4317" not in gateway


def test_with_a_collector_apps_and_gateway_export_to_it(tmp_path: Path) -> None:
    result = _run(tmp_path, PROD_IMAGE_DIGESTS=_digests())  # pinned: nothing left to note
    assert result.returncode == 0, result.stderr
    assert "NOTE" not in result.stdout
    api = (tmp_path / "out" / "agentos-api.yaml").read_text()
    assert f'OTEL_EXPORTER_OTLP_ENDPOINT: "{PROD_ENV["PROD_OTEL_ENDPOINT"]}"' in api
    config = next(yaml.safe_load(d["data"]["config.yaml"])
                  for d in _docs(tmp_path, "agentos-mcp-gateway")
                  if d["kind"] == "ConfigMap" and "config.yaml" in d.get("data", {}))
    assert config["frontendPolicies"]["tracing"] == {
        "host": "otel-collector.agentos-infra.svc.cluster.local:4317", "protocol": "grpc",
        "randomSampling": True}


def test_none_egress_groups_add_no_cidr_rule(tmp_path: Path) -> None:
    """FCI S3 / public HTTPS go through the mesh egress gateway and no MCP backend exists yet."""
    # HTTPS stays a CIDR: Log Center is on in prod and `none` would drop it (#2320, test below).
    result = _run(tmp_path, PROD_EGRESS_S3="none", PROD_EGRESS_MCP="none")
    assert result.returncode == 0, result.stderr
    for group in ("S3", "MCP"):
        assert f"NOTE PROD_EGRESS_{group}=none" in result.stdout
    assert _egress_cidrs(_docs(tmp_path, "agentos-api"), "agentos-api") == {
        "192.0.2.95/32", "203.0.113.10/32", "192.0.2.0/24", "203.0.113.20/32"}
    # The worker's policy also carries the browser pool's public-web rule; only the groups count.
    worker = _egress_cidrs(_docs(tmp_path, "agentos-worker"), "agentos-worker")
    assert {"192.0.2.95/32", "203.0.113.10/32"} <= worker
    assert not worker & {"198.51.100.0/28", "198.51.100.128/25"}
    assert _egress_cidrs(_docs(tmp_path, "agentos-mcp-gateway"),
                         "agentos-mcp-gateway") == {"203.0.113.10/32"}


WAVE_1 = ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
          "agentos-ui-v2", "agentos-public-route")


def test_prod_charts_renders_only_that_wave_and_needs_only_its_env(tmp_path: Path) -> None:
    """Wave 1 leaves the MCP gateways out, so their inputs must not be demanded either."""
    result = _run(tmp_path, PROD_CHARTS=",".join(reversed(WAVE_1)), PROD_MCP_GATEWAY_VALUES="",
                  PROD_MCP_EXTERNAL_GATEWAY_VALUES="", PROD_OIDC_JWKS_FILE="")
    assert result.returncode == 0, result.stderr
    assert sorted(p.stem for p in (tmp_path / "out").glob("*.yaml")) == sorted(WAVE_1)
    rendered_order = [line.split("/")[-1].removesuffix(".yaml")
                      for line in result.stdout.splitlines() if line.startswith("Rendered ")]
    assert rendered_order == list(WAVE_1), "deploy order is the full list's, not PROD_CHARTS'"
    for chart in ("agentos-mcp-gateway", "agentos-mcp-external-gateway"):
        assert f"NOTE chart {chart} is not in this run (PROD_CHARTS)" in result.stdout


def test_prod_bff_idle_window_does_not_outlive_the_realm_sso_idle(
        rendered: dict[str, list[dict]]) -> None:
    env = {e["name"]: e.get("value") for kind, _, spec in _pod_specs(rendered["agentos-bff"])
           if kind.startswith("Deployment/") for c in spec["containers"] for e in c.get("env", [])}
    assert env["AGENTOS_BFF_SESSION_IDLE_TTL_SECONDS"] == "1800"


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
        ("IMAGE_TAG", "dev"),
        ("IMAGE_TAG", "latest"),
    ],
)
def test_a_leftover_dev_default_fails_the_gate(tmp_path: Path, key: str, value: str) -> None:
    result = _run(tmp_path, **{key: value})
    assert result.returncode == 1, result.stdout
    assert "unsafe development defaults" in result.stderr


def _helm_command(tmp_path: Path, verb: str, **over: str) -> dict[str, list[str]]:
    """argv after `helm` that helm_command builds for every chart (one arg per line)."""
    script = (f'. "{LIB}"; for c in $HELM_ARGS_CHARTS; do helm_command {verb} "$c" || exit 1; '
              'printf "@@%s\\n" "$c"; printf "%s\\n" "${HELM_CMD[@]}"; done')
    res = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                         env=_env(tmp_path, **over))
    assert res.returncode == 0, res.stderr
    out: dict[str, list[str]] = {}
    for block in res.stdout.split("@@")[1:]:
        chart, *args = block.rstrip("\n").split("\n")
        out[chart] = args
    return out


def test_template_and_upgrade_get_identical_args(tmp_path: Path) -> None:
    """R-5: the reviewed manifest is the applied one — only the verb tokens differ, and
    render-helm.sh hands helm exactly the helm_command argv (fake helm records it)."""
    template = _helm_command(tmp_path, "template")
    upgrade = _helm_command(tmp_path, "upgrade")
    assert sorted(template) == sorted(CHARTS)
    for chart in CHARTS:
        assert template[chart][0] == "template"
        assert upgrade[chart][:2] == ["upgrade", "--install"]
        assert template[chart][1:] == upgrade[chart][2:], chart
        assert template[chart][1] == chart  # release = chart name
        assert any(a.endswith("/values-prod-eks.yaml") for a in template[chart]), chart

    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "helm.log"
    fake = bindir / "helm"
    fake.write_text(f'#!/bin/sh\nprintf "@@\\n" >> "{log}"\n'
                    f'for a in "$@"; do printf "%s\\n" "$a" >> "{log}"; done\n')
    fake.chmod(0o755)
    res = subprocess.run(["bash", str(SCRIPT), "--output", str(tmp_path / "out")],
                         capture_output=True, text=True,
                         env=_env(tmp_path, path=f"{bindir}:{os.environ['PATH']}"))
    assert res.returncode == 0, res.stderr
    calls = [b.rstrip("\n").split("\n") for b in log.read_text().split("@@\n")[1:]]
    assert {c[1]: c for c in calls} == template


def test_egress_template_refuses_everything() -> None:
    rule = json.dumps([{"cidr": "0.0.0.0/0", "port": 443}])
    res = subprocess.run(["helm", "template", "agentos-bff", str(HELM / "agentos-bff"),
                          "--set-json", f"networkPolicy.egressCidrs={rule}"],
                         capture_output=True, text=True)
    assert res.returncode != 0
    assert "opens egress to everything" in res.stderr


def test_external_gateway_rbac_rules_equal_local() -> None:
    """One set of external-zone rules for every environment (prod overlay = values-local)."""
    def rules(name: str) -> list[str]:
        doc = yaml.safe_load((HELM / "agentos-mcp-external-gateway" / name).read_text())
        return doc["agentgateway-standalone"]["config"]["mcp"]["policies"][
            "mcpAuthorization"]["rules"]
    assert rules("values-prod-eks.yaml") == rules("values-local.yaml")


# ---- #2327 prod hardening (audit #2325) ------------------------------------------------------

APP_CHARTS = ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
              "agentos-ui-v2")
_RESTRICTED_CONTAINER = {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}}


def _app_pods(rendered: dict[str, list[dict]]):
    for chart in APP_CHARTS:
        for name, doc, spec in _pod_specs(rendered[chart]):
            yield chart, name, doc, spec


def test_every_app_container_is_restricted(rendered: dict[str, list[dict]]) -> None:
    """H-1/H-2/H-21: non-root + seccomp on every pod; no escalation, no capability on every
    container and init container; read-only root everywhere except the browser pool
    (Chromium needs a writable rootfs, values.yaml browserWorker)."""
    for chart, name, _, spec in _app_pods(rendered):
        pod = spec.get("securityContext") or {}
        assert pod.get("runAsNonRoot") is True, (chart, name)
        assert pod.get("seccompProfile") == {"type": "RuntimeDefault"}, (chart, name)
        for c in spec["containers"] + spec.get("initContainers", []):
            sc = c.get("securityContext") or {}
            assert {k: sc.get(k) for k in _RESTRICTED_CONTAINER} == _RESTRICTED_CONTAINER, (
                chart, name, c["name"])
            if name != "Deployment/agentos-worker-browser":
                assert sc.get("readOnlyRootFilesystem") is True, (chart, name, c["name"])
                if chart != "agentos-edge-gateway":  # the Rust binary writes no file at all
                    mounts = {m["mountPath"] for m in c.get("volumeMounts", [])}
                    assert "/tmp" in mounts, (chart, name, c["name"])


def test_ui_v2_runs_as_the_nginx_user_on_8080(rendered: dict[str, list[dict]]) -> None:
    (dep,) = [d for d in rendered["agentos-ui-v2"] if d["kind"] == "Deployment"]
    spec = dep["spec"]["template"]["spec"]
    assert spec["securityContext"]["runAsUser"] == 101
    (c,) = spec["containers"]
    assert c["ports"] == [{"name": "http", "containerPort": 8080}]
    assert c["readinessProbe"]["httpGet"]["port"] == 8080
    (svc,) = [d for d in rendered["agentos-ui-v2"] if d["kind"] == "Service"]
    assert svc["spec"]["ports"][0]["port"] == 80
    assert svc["spec"]["ports"][0]["targetPort"] == "http"
    nginx = (ROOT / "infra" / "docker" / "ui-v2-nginx.conf").read_text()
    assert "listen 8080;" in nginx and "client_max_body_size 1m;" in nginx  # H-23
    docker = (ROOT / "infra" / "docker" / "ui-v2.Dockerfile").read_text()
    assert "\nUSER 101\n" in docker


def test_worker_writes_only_to_tmp(rendered: dict[str, list[dict]]) -> None:
    (dep,) = [d for d in rendered["agentos-worker"]
              if d["kind"] == "Deployment" and d["metadata"]["name"] == "agentos-worker"]
    spec = dep["spec"]["template"]["spec"]
    (c,) = spec["containers"]
    # One path for the worker's env, like the api: values.env → ConfigMap (no literal env:
    # in the template that would shadow an overlay / env.ci key of the same name).
    (cm,) = [d for d in rendered["agentos-worker"]
             if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "agentos-worker-config"]
    assert cm["data"]["HOME"] == "/tmp" and cm["data"]["AGENTOS_DATA_DIR"] == "/tmp/agentos"
    literal = {e["name"] for e in c.get("env") or []}
    assert not literal & {"HOME", "AGENTOS_DATA_DIR"}
    assert {"configMapRef": {"name": "agentos-worker-config"}} in c["envFrom"]
    (vol,) = [v for v in spec["volumes"] if v["name"] == "tmp"]
    assert vol["emptyDir"] == {"sizeLimit": "4Gi"}


def test_every_app_pod_has_its_own_sa_without_token(rendered: dict[str, list[dict]]) -> None:
    """H-19: no API token mounted anywhere; each Deployment names a ServiceAccount of its own
    chart (the migrate hook keeps `default`: it runs before the release's SA exists)."""
    for chart, name, doc, spec in _app_pods(rendered):
        assert spec.get("automountServiceAccountToken") is False, (chart, name)
        if doc["kind"] == "Deployment":
            sas = {d["metadata"]["name"]: d for d in rendered[chart]
                   if d["kind"] == "ServiceAccount"}
            sa = spec.get("serviceAccountName")
            assert sa == doc["metadata"]["name"] and sa in sas, (chart, name, sa)
            assert sas[sa]["automountServiceAccountToken"] is False


def test_prestop_and_spread_on_the_serving_pods(rendered: dict[str, list[dict]]) -> None:
    """H-16 (spread ui-v2/bff/edge like api) + H-17 (preStop sleep before SIGTERM)."""
    for chart in ("agentos-api", "agentos-bff", "agentos-edge-gateway", "agentos-ui-v2"):
        (dep,) = [d for d in rendered[chart]
                  if d["kind"] == "Deployment" and d["metadata"]["name"] == chart]
        spec = dep["spec"]["template"]["spec"]
        main = spec["containers"][0]
        assert main["lifecycle"] == {"preStop": {"sleep": {"seconds": 5}}}, chart
        keys = {t["topologyKey"] for t in spec["topologySpreadConstraints"]}
        assert keys == {"kubernetes.io/hostname", "topology.kubernetes.io/zone"}, chart
        assert int(spec.get("terminationGracePeriodSeconds", 30)) > 5, chart


_DIGEST = "sha256:" + "ab" * 32


def _digests(**over: str) -> str:
    names = ("agentos-api", "agentos-worker", "agentos-bff", "agentos-edge-gateway",
             "agentos-ui-v2", "agentos-mcp-vendor-rest")
    return ",".join(f"{n}={over.get(n, _DIGEST)}" for n in names)


def test_pinned_images_render_by_digest(tmp_path: Path) -> None:
    """H-12a: with PROD_IMAGE_DIGESTS every app image is <repo>:<tag>@<digest>."""
    result = _run(tmp_path, PROD_IMAGE_DIGESTS=_digests())
    assert result.returncode == 0, result.stderr
    assert "PROD_IMAGE_DIGESTS unset" not in result.stdout
    seen = 0
    for chart in CHARTS:
        for name, _, spec in _pod_specs(_docs(tmp_path, chart)):
            for c in spec.get("containers", []) + spec.get("initContainers", []):
                img = c["image"]
                if "/agentgateway" in img or "/nginx-unprivileged" in img:
                    continue  # mirrored registry, not an app image
                assert img.endswith(f":{PROD_ENV['IMAGE_TAG']}@{_DIGEST}"), (chart, name, img)
                seen += 1
    assert seen >= 9


def test_unpinned_render_says_so(rendered: dict[str, list[dict]], tmp_path: Path) -> None:
    result = _run(tmp_path)
    assert "NOTE PROD_IMAGE_DIGESTS unset" in result.stdout
    for chart in APP_CHARTS:
        for _, _, spec in _pod_specs(rendered[chart]):
            assert all("@sha256:" not in c["image"] for c in spec["containers"])


@pytest.mark.parametrize("value", [
    _digests(**{"agentos-bff": "sha256:short"}),
    _digests().replace(",agentos-ui-v2=" + _DIGEST, ""),   # one app image left on a tag
    _digests() + ",agentos-nope=" + _DIGEST,
])
def test_a_bad_or_partial_pin_fails(tmp_path: Path, value: str) -> None:
    result = _run(tmp_path, PROD_IMAGE_DIGESTS=value)
    assert result.returncode == 1
    assert "PROD_IMAGE_DIGESTS" in result.stderr


def test_resolve_digests_reads_every_app_image_once(tmp_path: Path) -> None:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "crane.log"
    crane = bindir / "crane"
    crane.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\necho {_DIGEST}\n')
    crane.chmod(0o755)
    script = (f'. "{LIB}" && helm_args_resolve_digests && printf "%s" "$PROD_IMAGE_DIGESTS"')
    res = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                         env=_env(tmp_path, path=f"{bindir}:{os.environ['PATH']}",
                                  PROD_CHARTS=",".join(WAVE_1)))
    assert res.returncode == 0, res.stderr
    assert res.stdout == ",".join(f"{c}={_DIGEST}" for c in APP_CHARTS)
    refs = [line.split()[1] for line in log.read_text().splitlines()]
    assert refs == [f"{ECR}/{c}:{PROD_ENV['IMAGE_TAG']}" for c in APP_CHARTS]


def test_https_none_with_log_center_on_fails(tmp_path: Path) -> None:
    """#2320: `none` puts no CIDR rule for the Log Center ingest — the logs would vanish."""
    result = _run(tmp_path, PROD_EGRESS_HTTPS="none")
    assert result.returncode == 1
    assert "PROD_EGRESS_HTTPS=none but Log Center is on for: agentos-api agentos-worker" in (
        result.stderr)
    assert not list((tmp_path / "out").glob("*.yaml"))


def test_fixture_carries_no_internal_address() -> None:
    """#2318 (P7): the fake prod env uses documentation ranges, never a real internal IP."""
    import ipaddress
    doc = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24",
                                             "203.0.113.0/24")]
    text = json.dumps(PROD_ENV)
    import re
    for ip in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
        assert any(ipaddress.ip_address(ip) in n for n in doc), ip
