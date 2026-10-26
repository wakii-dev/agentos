"""mcp-external-gateway T-3 — the agentos-mcp-external-gateway chart (R-1..R-4, R-11).

Pins, by rendering the real chart with ``helm template``:
* the zone's shape — every object in ns ``agentos-external``; no ServiceAccount token
  mounted anywhere (T-2 AD-T2-2), no RBAC object, hardened containers;
* the NetworkPolicies of spec §Design ("Ba lớp chặn egress"): default-deny, worker → gateway
  → adapter → proxy → public :443 only;
* the proxy allow-list = the registry's ``egress_allow_list``; values.yaml has no defaults;
* the guard refusals (passthrough, platform audience, IdP egress, wildcard/IP hosts, a
  target outside the zone, mock/sample credentials outside ci, private JWKS material);

and, against PostgreSQL, that ``values-local.yaml``'s data half IS the render of
``registry-local.json`` through ``render_gateway_values`` (one source), plus the in-zone
vendor mock serving the adapter tests' FakeVendor data.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "infra" / "helm" / "agentos-mcp-external-gateway"
VALUES, LOCAL = CHART / "values.yaml", CHART / "values-local.yaml"
REGISTRY_LOCAL = CHART / "registry-local.json"
NS = "agentos-external"
SAMPLE_JWKS = {"keys": [{"kty": "RSA", "kid": "SAMPLE-KID", "use": "sig", "alg": "RS256",
                         "n": "sXchDaQebHnPiGvyDOAT4saGEUetSyo9MKLOoWFsueri23bOdgWp4Dy1Wl"
                              "UzewbgBHod5pcM9H95GQRV3JDXboIRROSBigeC5yjU1hGzHHyXss8UDpre",
                         "e": "AQAB"}]}
ADAPTER = "http://agentos-mcp-ext-adapter.agentos-external.svc.cluster.local:8000"
MOCK_HOST = "vendor-mock.agentos-external.svc.cluster.local"
needs_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")


def _local() -> dict:
    return yaml.safe_load(LOCAL.read_text(encoding="utf-8"))


def _helm(tmp_path: Path, overlay: dict | None = None, *, jwks: dict | None = SAMPLE_JWKS,
          namespace: str = NS, local: bool = True) -> subprocess.CompletedProcess[str]:
    args = ["helm", "template", "agentos-mcp-external-gateway", str(CHART), "-n", namespace,
            "-f", str(VALUES)]
    if local:
        args += ["-f", str(LOCAL)]
    if overlay is not None:
        extra = tmp_path / "overlay.yaml"
        extra.write_text(yaml.safe_dump(overlay), encoding="utf-8")
        args += ["-f", str(extra)]
    if jwks is not None:
        jf = tmp_path / "jwks.json"
        jf.write_text(json.dumps(jwks), encoding="utf-8")
        args += ["--set-file", f"gatewayJwks={jf}"]
    return subprocess.run(args, capture_output=True, text=True)


def _docs(tmp_path: Path, overlay: dict | None = None) -> list[dict]:
    res = _helm(tmp_path, overlay)
    assert res.returncode == 0, res.stderr
    return [d for d in yaml.safe_load_all(res.stdout) if d]


def _by(docs: list[dict], kind: str) -> dict[str, dict]:
    return {d["metadata"]["name"]: d for d in docs if d["kind"] == kind}


def _gw(overlay_mcp: dict) -> dict:
    """A partial overlay of the gateway subchart's ``config.mcp``."""
    return {"agentgateway-standalone": {"config": {"mcp": overlay_mcp}}}


def _local_mcp() -> dict:
    return copy.deepcopy(_local()["agentgateway-standalone"]["config"]["mcp"])


# ── zone shape (R-1, AD-T2-2) ──────────────────────────────────────────────────────────

@needs_helm
def test_every_object_lives_in_the_external_namespace_with_no_token_and_no_rbac(tmp_path):
    docs = _docs(tmp_path)
    assert {d["metadata"].get("namespace") for d in docs} == {NS}
    kinds = {d["kind"] for d in docs}
    assert not kinds & {"Role", "RoleBinding", "ClusterRole", "ClusterRoleBinding", "Ingress"}
    sas = _by(docs, "ServiceAccount")
    assert sas and all(sa["automountServiceAccountToken"] is False for sa in sas.values())
    deploys = _by(docs, "Deployment")
    assert set(deploys) == {"agentos-mcp-external-gateway", "agentos-mcp-ext-adapter",
                            "agentos-mcp-ext-proxy", "vendor-mock"}
    for name, d in deploys.items():
        spec = d["spec"]["template"]["spec"]
        sa = spec.get("serviceAccountName")
        assert sa in sas, f"{name} runs as {sa!r}, not a chart ServiceAccount"
        assert spec.get("automountServiceAccountToken", False) is False
        assert spec["securityContext"]["runAsNonRoot"] is True
        for c in spec["containers"]:
            assert c["securityContext"]["readOnlyRootFilesystem"] is True, name
            assert c["securityContext"]["allowPrivilegeEscalation"] is False, name
    assert all(s["spec"]["type"] == "ClusterIP" for s in _by(docs, "Service").values())


@needs_helm
def test_base_values_alone_refuse_to_render(tmp_path):
    res = _helm(tmp_path, local=False, jwks=None)
    assert res.returncode != 0 and "environment must be ci, uat or prod" in res.stderr


def test_values_yaml_ships_no_vendor_url_host_or_credential():
    base = yaml.safe_load(VALUES.read_text(encoding="utf-8"))
    assert base["environment"] == "" and base["egressProxy"]["allowList"] == []
    assert base["adapter"]["servers"] == [] and base["adapter"]["baseUrls"] == {}
    assert base["adapter"]["appCredentials"] == {"existingSecret": "", "servers": [],
                                                 "clientIdServers": [], "sampleValues": {}}
    assert base["gatewayJwks"] == "" and base["vendorMock"]["enabled"] is False
    mcp = base["agentgateway-standalone"]["config"]["mcp"]
    assert mcp["targets"] == [] and "issuer" not in mcp["policies"]["jwtAuth"]
    text = VALUES.read_text(encoding="utf-8")
    for vendor in ("facebook", "tiktok", "zalo", "svc.cluster.local:8000/"):
        assert vendor not in text


# ── NetworkPolicies (layer 2) ───────────────────────────────────────────────────────────

@needs_helm
def test_network_policies_are_exactly_the_spec_chain(tmp_path):
    pol = _by(_docs(tmp_path), "NetworkPolicy")
    deny = pol["default-deny-all"]["spec"]
    assert deny == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}
    dns = pol["allow-dns-kube-dns-only"]["spec"]["egress"]
    assert dns[0]["to"][0]["podSelector"] == {"matchLabels": {"k8s-app": "kube-dns"}}

    gw = pol["gateway"]["spec"]
    peer = gw["ingress"][0]["from"][0]
    assert peer["namespaceSelector"] == {"matchLabels": {"kubernetes.io/metadata.name": "agentos"}}
    assert peer["podSelector"] == {"matchLabels": {"app": "agentos-worker"}}
    assert gw["ingress"][0]["ports"] == [{"protocol": "TCP", "port": 4000}]
    assert [e["to"][0]["podSelector"]["matchLabels"] for e in gw["egress"]] == \
        [{"agentos.io/ext-role": "adapter"}]

    ad = pol["adapter"]["spec"]
    assert ad["ingress"][0]["from"] == [
        {"podSelector": {"matchLabels": {"agentos.io/ext-role": "gateway"}}}]
    assert [(e["to"][0]["podSelector"]["matchLabels"]["agentos.io/ext-role"],
             e["ports"][0]["port"]) for e in ad["egress"]] == [("egress-proxy", 3128),
                                                               ("vendor-mock", 8000)]
    px = pol["egress-proxy"]["spec"]
    assert px["ingress"][0]["from"] == [
        {"podSelector": {"matchLabels": {"agentos.io/ext-role": "adapter"}}}]
    assert px["egress"][0]["ports"] == [{"protocol": "TCP", "port": 443}]
    v4, v6 = (b["ipBlock"] for b in px["egress"][0]["to"])
    assert v4["cidr"] == "0.0.0.0/0" and set(v4["except"]) == {
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8",
        "100.64.0.0/10", "0.0.0.0/8", "198.18.0.0/15", "240.0.0.0/4"}       # T-13 C7
    assert v6["cidr"] == "::/0" and set(v6["except"]) == {
        "::1/128", "fc00::/7", "fe80::/10", "64:ff9b::/96"}
    # the API server rejects an except entry that is not a strict subset of its cidr in
    # the SAME family; Kubernetes parses IPv4-mapped (::ffff:0:0/96) as IPv4 (kind, T-13)
    import ipaddress
    for block in (v4, v6):
        cidr = ipaddress.ip_network(block["cidr"])
        for entry in block["except"]:
            net = ipaddress.ip_network(entry)
            assert net.version == cidr.version and net != cidr and net.subnet_of(cidr), entry
            if net.version == 6:
                assert net.network_address.ipv4_mapped is None, entry
    assert "egress" not in pol["vendor-mock"]["spec"]          # the mock dials nothing


@needs_helm
def test_without_the_mock_the_adapter_reaches_only_the_proxy(tmp_path):
    over = {"vendorMock": {"enabled": False}, "adapter": {"baseUrls": None}}
    docs = _docs(tmp_path, over)
    ad = _by(docs, "NetworkPolicy")["adapter"]["spec"]
    assert len(ad["egress"]) == 1 and "vendor-mock" not in _by(docs, "Deployment")
    args = _by(docs, "Deployment")["agentos-mcp-ext-adapter"]["spec"]["template"]["spec"][
        "containers"][0]["args"]
    assert MOCK_HOST not in " ".join(args)


# ── allow-list + adapter args (layer 3, R-2/R-11) ──────────────────────────────────────

@needs_helm
def test_proxy_routes_and_adapter_hosts_come_from_the_one_allow_list(tmp_path):
    docs = _docs(tmp_path)
    allow = _local()["egressProxy"]["allowList"]
    proxy = yaml.safe_load(_by(docs, "ConfigMap")["agentos-mcp-ext-proxy-config"]["data"][
        "config.yaml"])
    assert proxy["frontendPolicies"] == {"connect": {"mode": "route"}}
    route = proxy["binds"][0]["listeners"][0]["routes"][0]
    assert route["hostnames"] == allow and route["backends"] == [{"dynamic": {}}]
    args = _by(docs, "Deployment")["agentos-mcp-ext-adapter"]["spec"]["template"]["spec"][
        "containers"][0]["args"]
    hosts = next(a for a in args if a.startswith("--allowed-hosts=")).split("=", 1)[1]
    assert hosts.split(",") == [*allow, MOCK_HOST]
    assert "--egress-proxy=http://agentos-mcp-ext-proxy.agentos-external.svc.cluster.local:3128" \
        in args
    profiles = _by(docs, "ConfigMap")["agentos-mcp-ext-adapter-profiles"]["data"]
    assert sorted(k.removesuffix(".json") for k in profiles) == _local()["adapter"]["servers"]


# ── guard refusals ──────────────────────────────────────────────────────────────────────

def _target_with(**policies) -> dict:
    mcp = _local_mcp()
    mcp["targets"][0]["policies"] = {"backendAuth": policies}
    return _gw({"targets": mcp["targets"]})


def _jwt(**over) -> dict:
    jwt = {**_local_mcp()["policies"]["jwtAuth"], **over}
    return _gw({"policies": {"jwtAuth": jwt}})


def _moved_target() -> dict:
    mcp = _local_mcp()
    mcp["targets"][0]["mcp"]["host"] = "http://agentos-mcp-gateway.agentos.svc.cluster.local/x/mcp"
    return _gw({"targets": mcp["targets"]})


def _extra_target() -> dict:
    mcp = _local_mcp()
    mcp["targets"].append({"name": "ghost", "mcp": {"host": f"{ADAPTER}/ghost/mcp"},
                           "policies": mcp["targets"][0]["policies"]})
    return _gw({"targets": mcp["targets"]})


REFUSALS = {
    "passthrough": (_target_with(passthrough={}), "backendAuth.passthrough"),
    "no_backend_key": (_target_with(), "needs backendAuth.key"),
    "platform_audience": (_jwt(audiences=["agentos-api"]), "must not include agentos-api"),
    "no_audience": (_jwt(audiences=[]), "audiences is required"),
    "optional_jwt": (_jwt(mode="optional"), "must be 'strict'"),
    "idp_egress": (_jwt(jwks={"url": "http://keycloak.agentos-infra.svc.cluster.local/x"}),
                   "no egress to the IdP"),
    "target_outside_zone": (_moved_target(), "must point at the in-zone adapter"),
    "target_without_server": (_extra_target(), "is not in adapter.servers"),
    "server_without_target": (_gw({"targets": _local_mcp()["targets"][1:]}),
                              "has no gateway target"),
    "empty_allow_list": ({"egressProxy": {"allowList": []}}, "allowList is empty"),
    "wildcard_host": ({"egressProxy": {"allowList": ["*.facebook.com"]}}, "exact lowercase FQDN"),
    "ip_host": ({"egressProxy": {"allowList": ["10.0.0.1"]}}, "IP or an internal name"),
    "internal_host": ({"egressProxy": {"allowList": ["keycloak.agentos-infra.svc.cluster.local"]}},
                      "IP or an internal name"),
    "mock_outside_ci": ({"environment": "prod", "adapter": {"appCredentials": {
        "sampleValues": None}}}, "vendorMock is for environment=ci only"),
    "sample_creds_outside_ci": ({"environment": "uat", "vendorMock": {"enabled": False}},
                                "sampleValues is for environment=ci only"),
    "real_looking_app_secret": ({"adapter": {"appCredentials": {"sampleValues": {
        "tiktok-shop.app_secret": "abc"}}}}, "must be a SAMPLE- placeholder"),
    "rbac_deny_list": (_gw({"policies": {"mcpAuthorization": {
        "rules": ['mcp.tool.name != "publish_post"']}}}), "never deny-list"),
    "runtime_without_target": (_gw({"policies": {"mcpAuthorization": {
        "rules": ['jwt.azp in ["agentos-runtime-fptshop"]']}}}), "must constrain the target"),
    # T-13 C6: a caller-only rule (any admin token) would open every write + oauth_* tool
    "caller_only_rule": (_gw({"policies": {"mcpAuthorization": {
        "rules": ['"platform.admin" in jwt.realm_access.roles']}}}),
        "must constrain the target"),
    "target_without_tools": (_gw({"policies": {"mcpAuthorization": {
        "rules": ['mcp.tool.target == "zalo-oa" && jwt.azp in ["agentos-runtime-fptshop"]']}}}),
        "must constrain the target"),
    "or_escape": (_gw({"policies": {"mcpAuthorization": {"rules": [
        'mcp.tool.target == "zalo-oa" && mcp.tool.name in ["list_followers"] || true']}}}),
        "uses '||'"),
    "client_id_outside_servers": ({"adapter": {"appCredentials": {
        "clientIdServers": ["meta-pages"]}}}, "clientIdServers has"),
    "no_image": ({"adapter": {"image": {"repository": ""}}}, "adapter.image.repository"),
}


@needs_helm
@pytest.mark.parametrize("case", sorted(REFUSALS))
def test_guard_refuses(tmp_path, case):
    overlay, message = REFUSALS[case]
    res = _helm(tmp_path, overlay)
    assert res.returncode != 0, f"{case} rendered"
    assert message in res.stderr, res.stderr


@needs_helm
def test_guard_refuses_another_namespace(tmp_path):
    res = _helm(tmp_path, namespace="agentos")
    assert res.returncode != 0 and "install into namespace agentos-external only" in res.stderr


@needs_helm
@pytest.mark.parametrize("jwks", [None, {"keys": []},
                                  {"keys": [{**SAMPLE_JWKS["keys"][0], "d": "SAMPLE-PRIVATE"}]}])
def test_guard_refuses_a_missing_or_private_jwks(tmp_path, jwks):
    res = _helm(tmp_path, jwks=jwks)
    assert res.returncode != 0
    assert "gatewayJwks" in res.stderr


# ── values-local data half == render of the kind registry rows (PG) ─────────────────────

def _render_module():
    spec = importlib.util.spec_from_file_location(
        "render_external_gateway_values", ROOT / "scripts" / "render_external_gateway_values.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed_registry_local(conn) -> None:
    from services.runtime.tools.mcp_endpoints import upsert_endpoint

    doc = json.loads(REGISTRY_LOCAL.read_text(encoding="utf-8"))
    for key, row in doc["rows"].items():
        upsert_endpoint(conn, server_key=key, environment=doc["environment"],
                        fields={**doc["common"], **row}, actor="test.t3")


def test_values_local_data_half_is_the_registry_render(pg_conn):
    from services.runtime.tools import vendor_profiles as vp

    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)                 # gaps + surplus vs real data
    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR / "synthetic")
    _seed_registry_local(pg_conn)
    rendered = _render_module().render_overlay(pg_conn, "ci")
    local = _local()
    assert rendered["environment"] == local["environment"]
    assert rendered["egressProxy"] == local["egressProxy"]
    assert rendered["adapter"]["servers"] == local["adapter"]["servers"]
    assert rendered["adapter"]["baseUrls"] == local["adapter"]["baseUrls"]
    assert rendered["agentgateway-standalone"]["config"]["mcp"]["targets"] == \
        local["agentgateway-standalone"]["config"]["mcp"]["targets"]
    rules = local["agentgateway-standalone"]["config"]["mcp"]["policies"]["mcpAuthorization"][
        "rules"]
    for key in local["adapter"]["servers"]:   # one runtime rule per target = its catalog tools
        names = [t["name"] for t in json.loads(
            (ROOT / "tools" / "mcp_mock" / "fixtures" / f"{key}.json").read_text("utf-8"))["tools"]]
        listed = ", ".join(f'"{n}"' for n in names)
        mine = [r for r in rules if f'mcp.tool.target == "{key}"' in r]
        assert mine == [f'mcp.tool.target == "{key}" && mcp.tool.name in [{listed}] && jwt.azp '
                        'in ["agentos-runtime-fptshop", "agentos-runtime-long_chau"]'], key
    # the hidden OAuth tools (T-8) are admitted by ONE rule: the vendor-oauth target, runtime
    # clients only (T-10, AD-ORCH-1); no vendor target ever lists one
    oauth_names = [t["name"] for t in json.loads((ROOT / "connectors" / "agentos-mcps-template"
                   / "servers" / "vendor-rest" / "oauth_catalog.json").read_text("utf-8"))["tools"]]
    listed = ", ".join(f'"{n}"' for n in oauth_names)
    assert [r for r in rules if "oauth_" in r] == [
        f'mcp.tool.target == "vendor-oauth" && mcp.tool.name in [{listed}] && jwt.azp in '
        '["agentos-runtime-fptshop", "agentos-runtime-long_chau"]']


def test_render_refuses_an_unsafe_registry(pg_conn, monkeypatch):
    mod = _render_module()
    with pytest.raises(mod.RenderRefused, match="no resolved external target"):
        mod.render_overlay(pg_conn, "ci")
    _seed_registry_local(pg_conn)
    import services.runtime.tools.vendor_profiles as vp

    monkeypatch.setattr(vp, "profile_host_gaps", lambda conn, env: [
        {"server_key": "meta-pages", "path": "auth.oauth.token_url_by_env.ci",
         "host": "graph.facebook.com"}])
    with pytest.raises(mod.RenderRefused, match="profile hosts missing"):
        mod.render_overlay(pg_conn, "ci")


def test_render_refuses_a_gateway_target_alias(pg_conn):
    from services.runtime.tools.mcp_endpoints import upsert_endpoint

    _seed_registry_local(pg_conn)
    upsert_endpoint(pg_conn, server_key="zalo-oa", environment="ci",
                    fields={"gateway_target": "zalo"}, actor="test.t3")
    mod = _render_module()
    with pytest.raises(mod.RenderRefused, match="must equal the server_key"):
        mod.render_overlay(pg_conn, "ci")


# ── in-zone vendor mock (T-5 integration request 4) ─────────────────────────────────────

def _mock_client():
    from starlette.testclient import TestClient

    tests_dir = ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest" / "tests"
    sys.path.insert(0, str(tests_dir))
    spec = importlib.util.spec_from_file_location("vendor_mock", CHART / "files" / "vendor_mock.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    vendors = module.load_vendors(ROOT / "services" / "runtime" / "workforce_seed" /
                                  "vendor_profiles", ROOT / "tools" / "mcp_mock" / "fixtures")
    return TestClient(module.create_app(vendors)), vendors


def test_vendor_mock_serves_the_fake_vendor_data_per_server_prefix():
    client, vendors = _mock_client()
    fixture = json.loads((ROOT / "tools/mcp_mock/fixtures/meta-pages.json").read_text("utf-8"))
    canned = next(t for t in fixture["tools"] if t["name"] == "list_comments")["vendor_http"]
    res = client.get("/meta-pages/v26.0/SAMPLE-POST-1/comments", params={"fields": "id"})
    assert res.status_code == canned["default"]["status"]
    assert res.json() == canned["default"]["json"]
    assert client.get("/meta-pages/v26.0/nope/a/b").status_code == 404     # no route
    assert client.get("/no-such-vendor/x").status_code == 404
    assert client.get("/__stats").json()["meta-pages"] == 2
    assert set(vendors) >= {"meta-pages", "tiktok-shop", "zalo-oa"}


def test_vendor_mock_modes_switch_the_canned_answer():
    client, _ = _mock_client()
    res = client.put("/__modes", json={"meta-pages": {"list_comments": "__injection__"}})
    assert res.json()["meta-pages"] == {"list_comments": "__injection__"}
    fixture = json.loads((ROOT / "tools/mcp_mock/fixtures/meta-pages.json").read_text("utf-8"))
    canned = next(t for t in fixture["tools"] if t["name"] == "list_comments")["vendor_http"]
    assert client.get("/meta-pages/v26.0/P/comments").json() == canned["__injection__"]["json"]
    assert client.put("/__modes", json={"ghost": {}}).status_code == 400


def test_vendor_mock_counts_requests_per_operation():
    """T-12: "exactly one WRITE reached the vendor" needs the operation, not a total."""
    client, _ = _mock_client()
    client.get("/zalo-oa/v3.0/oa/user/getlist")
    client.post("/zalo-oa/v3.0/oa/message/cs", json={"message": {"text": "x"}})
    client.post("/zalo-oa/oauth/access_token", data={"code": "SAMPLE-CODE"})
    client.get("/zalo-oa/v3.0/nope")
    by_op = client.get("/__requests").json()["zalo-oa"]
    assert by_op == {"list_followers": 1, "send_cs_message": 1, "oauth_token": 1, "unrouted": 1}
    assert client.get("/__stats").json()["zalo-oa"] == 4


# ── T-13 C5/C6/C7 ───────────────────────────────────────────────────────────────────────

@needs_helm
def test_the_adapter_admits_only_the_gateway_key(tmp_path):
    """C5: the adapter mounts the SAME Secret the gateway sends as its bearer and is told
    to compare against it (Prometheus reaches :8000 too)."""
    spec = _by(_docs(tmp_path), "Deployment")["agentos-mcp-ext-adapter"]["spec"]["template"][
        "spec"]
    args = spec["containers"][0]["args"]
    assert "--gateway-key-file=/var/run/vendor-rest/gateway-key/key" in args
    mount = next(m for m in spec["containers"][0]["volumeMounts"] if m["name"] == "gateway-key")
    assert mount["mountPath"] == "/var/run/vendor-rest/gateway-key" and mount["readOnly"]
    vol = next(v for v in spec["volumes"] if v["name"] == "gateway-key")
    assert vol["secret"] == {"secretName": "agentos-mcp-ext-adapter-key",
                             "items": [{"key": "key", "path": "key"}]}


def test_values_local_rbac_has_no_caller_only_rule():
    """C6: every rule names one target and its tools (catalog refresh = runtime identity)."""
    rules = _local_mcp()["policies"]["mcpAuthorization"]["rules"]
    assert rules and all(r.startswith("mcp.tool.target == ") and "mcp.tool.name in [" in r
                         for r in rules)
    assert not [r for r in rules if "platform.admin" in r]


@needs_helm
def test_client_id_files_are_mounted_for_the_listed_servers(tmp_path):
    """C7: the optional per-vendor OAuth client id (vr_auth ``client_id``) reaches the pod."""
    over = {"adapter": {"appCredentials": {"clientIdServers": ["tiktok-shop"], "sampleValues": {
        **_local()["adapter"]["appCredentials"]["sampleValues"],
        "tiktok-shop.client_id": "SAMPLE-SERVICE-ID"}}}}
    spec = _by(_docs(tmp_path, over), "Deployment")["agentos-mcp-ext-adapter"]["spec"][
        "template"]["spec"]
    items = next(v for v in spec["volumes"] if v["name"] == "apps")["secret"]["items"]
    assert {"key": "tiktok-shop.client_id", "path": "tiktok-shop/client_id"} in items
    plain = _by(_docs(tmp_path), "Deployment")["agentos-mcp-ext-adapter"]["spec"]["template"][
        "spec"]
    plain_items = next(v for v in plain["volumes"] if v["name"] == "apps")["secret"]["items"]
    assert not [i for i in plain_items if i["path"].endswith("client_id")]


# ── Prometheus scrape of the adapter (T-11 IR-2, T-10) ─────────────────────────────────

def _docs_with_podmonitor(tmp_path: Path) -> list[dict]:
    jf = tmp_path / "jwks.json"
    jf.write_text(json.dumps(SAMPLE_JWKS), encoding="utf-8")
    res = subprocess.run(
        ["helm", "template", "agentos-mcp-external-gateway", str(CHART), "-n", NS,
         "-f", str(VALUES), "-f", str(LOCAL), "--set-file", f"gatewayJwks={jf}",
         "--api-versions", "monitoring.coreos.com/v1/PodMonitor"],
        capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return [d for d in yaml.safe_load_all(res.stdout) if d]


@needs_helm
def test_prometheus_scrapes_the_adapter_and_nothing_else_opens(tmp_path):
    docs = _docs_with_podmonitor(tmp_path)
    pol = _by(docs, "NetworkPolicy")
    assert set(pol) == set(_by(_docs(tmp_path), "NetworkPolicy")) | {"adapter-metrics-scrape"}
    scrape = pol["adapter-metrics-scrape"]["spec"]
    assert scrape == {
        "podSelector": {"matchLabels": {"agentos.io/ext-role": "adapter"}},
        "policyTypes": ["Ingress"],
        "ingress": [{"from": [{
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "agentos-obs"}},
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": "prometheus"}}}],
            "ports": [{"protocol": "TCP", "port": 8000}]}]}
    # the only cross-namespace ingress peers of the zone: the worker → gateway, Prometheus → adapter
    foreign = sorted((name, p["namespaceSelector"]["matchLabels"]["kubernetes.io/metadata.name"])
                     for name, d in pol.items() for rule in d["spec"].get("ingress") or []
                     for p in rule.get("from") or [] if "namespaceSelector" in p)
    assert foreign == [("adapter-metrics-scrape", "agentos-obs"), ("gateway", "agentos")]
    (mon,) = [d for d in docs if d["kind"] == "PodMonitor"]
    assert mon["metadata"]["namespace"] == NS
    assert mon["spec"]["namespaceSelector"] == {"matchNames": [NS]}
    assert mon["spec"]["selector"] == {"matchLabels": {"app": "agentos-mcp-ext-adapter"}}
    # one endpoint: every /<key>/metrics serves the same process-global registry
    assert [(e["port"], e["path"]) for e in mon["spec"]["podMetricsEndpoints"]] == [
        ("mcp", "/vendor-oauth/metrics")]


@needs_helm
def test_no_scrape_ingress_where_the_podmonitor_crd_is_not_served(tmp_path):
    docs = _docs(tmp_path)
    assert "adapter-metrics-scrape" not in _by(docs, "NetworkPolicy")
    assert not [d for d in docs if d["kind"] == "PodMonitor"]
