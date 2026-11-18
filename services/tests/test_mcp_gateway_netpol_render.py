"""Issue #2235 (TD-2338, spec docs/specs/mcp-gateway-netpol.html): the internal MCP gateway
chart renders a default-deny NetworkPolicy with an explicit allowlist.

Pinned here (``helm template`` only — no cluster):

* the policy selects exactly the pods of the agentgateway subchart's Deployment (a selector
  that matches nothing would leave the gateway unrestricted while looking enforced);
* it is default-deny for both directions — ingress only from the AgentOS callers on the MCP
  port the pod listens on, no egress rule without a destination, no 0.0.0.0/0 in the base;
* the dev overlay covers every in-cluster target of values-local.yaml (each target host is a
  Service in infra/eks/mcp-mocks.yaml whose pods the policy's egress selects, on that port);
* ``networkPolicy.egressCidrs`` refuses a /0 and an empty caller list refuses to render.

The prod render (helm-args.sh → PROD_EGRESS_OIDC + PROD_EGRESS_MCP) is pinned in
test_deploy_render_helm.py.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "infra" / "helm" / "agentos-mcp-gateway"
MOCKS = ROOT / "infra" / "eks" / "mcp-mocks.yaml"
RELEASE = "agentos-mcp-gateway"

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)

# What dev_eks_host_values writes for this chart (issuer + JWKS of the CI realm).
_HOST_VALUES = {"agentgateway-standalone": {"config": {"mcp": {"policies": {"jwtAuth": {
    "issuer": "https://sso.example.com/realms/ci",
    "jwks": {"url": "https://sso.example.com/realms/ci/protocol/openid-connect/certs"}}}}}}}


def _helm(tmp_path: Path, *extra: str, dev: bool = True) -> subprocess.CompletedProcess[str]:
    host = tmp_path / "host-values.yaml"
    host.write_text(yaml.safe_dump(_HOST_VALUES), encoding="utf-8")
    args = ["helm", "template", RELEASE, str(CHART), "-n", "agentos",
            "-f", str(CHART / "values.yaml"), "-f", str(CHART / "values-local.yaml")]
    if dev:
        args += ["-f", str(CHART / "values-dev-eks.yaml"), "-f", str(host)]
    return subprocess.run(args + list(extra), capture_output=True, text=True, timeout=120)


def _render(tmp_path: Path, *extra: str, dev: bool = True) -> list[dict]:
    res = _helm(tmp_path, *extra, dev=dev)
    assert res.returncode == 0, res.stderr
    return [d for d in yaml.safe_load_all(res.stdout) if isinstance(d, dict)]


def _one(docs: list[dict], kind: str) -> dict:
    found = [d for d in docs if d["kind"] == kind]
    assert len(found) == 1, f"expected one {kind}, got {[d['metadata']['name'] for d in found]}"
    return found[0]


def _selects(selector: dict, labels: dict) -> bool:
    return bool(selector) and selector.items() <= labels.items()


@pytest.mark.parametrize("dev", [True, False], ids=["dev-eks", "local"])
def test_policy_selects_exactly_the_subchart_gateway_pods(tmp_path: Path, dev: bool) -> None:
    docs = _render(tmp_path, dev=dev)
    pol = _one(docs, "NetworkPolicy")
    deploy = _one(docs, "Deployment")
    sel = pol["spec"]["podSelector"]["matchLabels"]
    # The Deployment's own selector = the subchart's selectorLabels helper: same labels.
    assert sel == deploy["spec"]["selector"]["matchLabels"]
    assert _selects(sel, deploy["spec"]["template"]["metadata"]["labels"])
    assert sel["app.kubernetes.io/instance"] == RELEASE


def test_policy_is_default_deny_with_callers_on_the_mcp_port(tmp_path: Path) -> None:
    docs = _render(tmp_path)
    spec = _one(docs, "NetworkPolicy")["spec"]
    assert spec["policyTypes"] == ["Ingress", "Egress"]
    # Ingress: one rule, only the AgentOS callers, only the port the container serves MCP on
    # (= the Service targetPort the callers dial).
    svc = _one(docs, "Service")
    target_ports = {p["targetPort"] for p in svc["spec"]["ports"]}
    (rule,) = spec["ingress"]
    assert [f["podSelector"]["matchLabels"] for f in rule["from"]] == [
        {"app": "agentos-worker"}, {"app": "agentos-api"}]
    assert all(set(f) == {"podSelector"} for f in rule["from"])  # same namespace only
    assert {p["port"] for p in rule["ports"]} == target_ports == {4000}
    # Egress: every rule names a destination (a rule without `to` allows everywhere).
    assert all(r.get("to") for r in spec["egress"])
    dns = spec["egress"][0]
    assert dns["to"][0]["podSelector"]["matchLabels"] == {"k8s-app": "kube-dns"}
    assert {(p["protocol"], p["port"]) for p in dns["ports"]} == {("UDP", 53), ("TCP", 53)}


def test_base_values_open_no_public_or_private_range(tmp_path: Path) -> None:
    """values.yaml + values-local.yaml (no env overlay): DNS + OTel only, no ipBlock."""
    spec = _one(_render(tmp_path, dev=False), "NetworkPolicy")["spec"]
    blocks = [t for r in spec["egress"] for t in r["to"] if "ipBlock" in t]
    assert blocks == []
    otel = [r for r in spec["egress"] if {"protocol": "TCP", "port": 4317} in r.get("ports", [])]
    assert otel and otel[0]["to"] == [
        {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "agentos-infra"}}}]


def _mock_services() -> dict[str, dict]:
    """Service name → {"selector", "ports", "pod_labels"} from infra/eks/mcp-mocks.yaml."""
    docs = [d for d in yaml.safe_load_all(MOCKS.read_text()) if isinstance(d, dict)]
    pods = [d["spec"]["template"]["metadata"]["labels"] for d in docs if d["kind"] == "Deployment"]
    out = {}
    for d in docs:
        if d["kind"] == "Service":
            sel = d["spec"]["selector"]
            matched = [p for p in pods if _selects(sel, p)]
            assert matched, f"mock Service {d['metadata']['name']} selects no pod"
            out[d["metadata"]["name"]] = {"ports": {p["targetPort"] for p in d["spec"]["ports"]},
                                          "pod_labels": matched}
    return out


def test_dev_egress_covers_every_in_cluster_target(tmp_path: Path) -> None:
    docs = _render(tmp_path)
    egress = _one(docs, "NetworkPolicy")["spec"]["egress"]
    cfg = yaml.safe_load(_one(docs, "ConfigMap")["data"]["config.yaml"])
    mocks = _mock_services()
    targets = cfg["mcp"]["targets"]
    assert len(targets) >= 3
    for t in targets:
        url = urlparse(t["mcp"]["host"])
        svc = url.hostname.split(".")[0]
        assert url.hostname.endswith(".agentos.svc.cluster.local"), t["name"]
        assert svc in mocks, f"target {t['name']} → {svc} is not a mock Service"
        port = mocks[svc]["ports"]
        assert url.port in port, t["name"]
        allowed = [
            r for r in egress
            if {"protocol": "TCP", "port": url.port} in r.get("ports", [])
            and any(set(to) == {"podSelector"} and all(
                _selects(to["podSelector"]["matchLabels"], pl) for pl in mocks[svc]["pod_labels"])
                for to in r["to"])
        ]
        assert allowed, f"no egress rule reaches target {t['name']} ({svc}:{url.port})"


def test_dev_jwks_is_public_https_only(tmp_path: Path) -> None:
    egress = _one(_render(tmp_path), "NetworkPolicy")["spec"]["egress"]
    public = [t["ipBlock"] for r in egress for t in r["to"] if "ipBlock" in t]
    assert public == [{"cidr": "0.0.0.0/0", "except": [
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10"]}]
    rule = next(r for r in egress if any("ipBlock" in t for t in r["to"]))
    assert rule["ports"] == [{"protocol": "TCP", "port": 443}]


def test_egress_cidrs_render_and_refuse_everything(tmp_path: Path) -> None:
    ok = json.dumps([{"cidr": "10.20.0.0/16", "port": 443}])
    spec = _one(_render(tmp_path, "--set-json", f"networkPolicy.egressCidrs={ok}",
                        dev=False), "NetworkPolicy")["spec"]
    assert {"to": [{"ipBlock": {"cidr": "10.20.0.0/16"}}],
            "ports": [{"protocol": "TCP", "port": 443}]} in spec["egress"]
    bad = json.dumps([{"cidr": "0.0.0.0/0", "port": 443}])
    res = _helm(tmp_path, "--set-json", f"networkPolicy.egressCidrs={bad}")
    assert res.returncode != 0
    assert "opens egress to everything" in res.stderr


def test_no_caller_refuses_to_render(tmp_path: Path) -> None:
    res = _helm(tmp_path, "--set-json", "networkPolicy.callerPodLabels=[]")
    assert res.returncode != 0
    assert "callerPodLabels is empty" in res.stderr


def test_tracing_host_without_port_refuses_to_render(tmp_path: Path) -> None:
    res = _helm(tmp_path, "--set-string",
                "agentgateway-standalone.config.frontendPolicies.tracing.host=otel.example.com")
    assert res.returncode != 0
    assert "has no :port" in res.stderr


def test_disabled_renders_no_policy(tmp_path: Path) -> None:
    docs = _render(tmp_path, "--set", "networkPolicy.enabled=false")
    assert not [d for d in docs if d["kind"] == "NetworkPolicy"]
