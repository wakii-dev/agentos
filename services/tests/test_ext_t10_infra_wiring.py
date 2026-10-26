"""mcp-external-gateway T-10 — infra wiring of the hub (R-4, AD-ORCH-1, T-3 IR-1/2/3).

Red when reverted:
  * worker → external gateway egress rule      → ``test_worker_reaches_only_the_gateway_pod``
  * worker external gateway URL                → ``test_worker_has_the_external_url``
  * render adds the hidden vendor-oauth target → ``test_render_adds_the_hidden_oauth_target``
  * guard: oauth tools only under vendor-oauth → ``test_guard_refuses_oauth_tools_on_a_vendor``
  * guard: a stray target name still refused   → ``test_guard_refuses_an_unknown_target``
  * FakeVendor OAuth routes (in-zone mock)     → ``test_vendor_mock_answers_oauth_from_data``
  * keycloak scope is OPTIONAL, never default  → ``test_scope_script_keeps_the_audience_opt_in``
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from services.runtime.tools.mcp_external_identity import EXTERNAL_AUDIENCE, EXTERNAL_SCOPE

from .test_mcp_external_chart import (  # noqa: F401 - shared chart helpers
    CHART, _gw, _helm, _local_mcp, _render_module, _seed_registry_local)

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "infra" / "helm" / "agentos-worker"
EXT_URL = "http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp"
needs_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")


def _worker_docs() -> list[dict]:
    res = subprocess.run(
        ["helm", "template", "agentos-worker", str(WORKER), "-n", "agentos",
         "-f", str(WORKER / "values.yaml"), "-f", str(WORKER / "values-local.yaml"),
         "--set-string", "secrets.AGENTOS_DB_URL=postgresql://SAMPLE-HOST/db"],
        capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return [d for d in yaml.safe_load_all(res.stdout) if d]


@needs_helm
def test_worker_reaches_only_the_gateway_pod():
    pol = next(d for d in _worker_docs() if d["kind"] == "NetworkPolicy"
               and d["spec"].get("egress"))
    rules = [r for r in pol["spec"]["egress"]
             if any(p.get("namespaceSelector", {}).get("matchLabels", {}).get(
                 "kubernetes.io/metadata.name") == "agentos-external" for p in r.get("to", []))]
    assert rules == [{"to": [{"namespaceSelector": {"matchLabels": {
        "kubernetes.io/metadata.name": "agentos-external"}},
        "podSelector": {"matchLabels": {"agentos.io/ext-role": "gateway"}}}],
        "ports": [{"protocol": "TCP", "port": 4000}]}]


def test_worker_has_the_external_url():
    env = yaml.safe_load((WORKER / "values-local.yaml").read_text("utf-8"))["env"]
    assert env["AGENTOS_MCP_EXTERNAL_GATEWAY_URL"] == EXT_URL
    api_values = yaml.safe_load((ROOT / "infra/helm/agentos-api/values-local.yaml")
                                .read_text("utf-8"))
    api_env = api_values["env"]
    # T-12 (merge-ci IR): the api's pack seed writes this URL as the base_url of a
    # zone=external server row (and refuses the seed without it) — same value as the worker.
    assert api_env["AGENTOS_MCP_EXTERNAL_GATEWAY_URL"] == EXT_URL
    # R-4 / AD-ORCH-1: the api still never dials the external zone — it has no route there
    # (the kind lane N-4 measures it: api → external gateway times out).
    assert "agentos-external" not in json.dumps(api_values.get("networkPolicy") or {})
    assert api_env["AGENTOS_PORTAL_PUBLIC_URL"] == "https://agentos.test:8443"


def test_render_adds_the_hidden_oauth_target(pg_conn):
    _seed_registry_local(pg_conn)
    mod = _render_module()
    targets = mod.render_overlay(pg_conn, "ci")["agentgateway-standalone"]["config"]["mcp"][
        "targets"]
    assert targets[-1] == mod.gateway_target("vendor-oauth")
    assert [t["name"] for t in targets].count("vendor-oauth") == 1


@needs_helm
def test_guard_refuses_oauth_tools_on_a_vendor(tmp_path):
    mcp = _local_mcp()
    mcp["policies"]["mcpAuthorization"]["rules"].append(
        'mcp.tool.target == "meta-pages" && mcp.tool.name in ["oauth_refresh"] && '
        'jwt.azp in ["agentos-runtime-fptshop"]')
    res = _helm(tmp_path, _gw(mcp))
    assert res.returncode != 0 and "hidden oauth_* tool" in res.stderr


@needs_helm
def test_guard_refuses_an_unknown_target(tmp_path):
    mcp = _local_mcp()
    mcp["targets"].append({"name": "stray", "mcp": {
        "host": "http://agentos-mcp-ext-adapter.agentos-external.svc.cluster.local:8000/stray/mcp"},
        "policies": {"backendAuth": {"key": {"value": {"file": "/x"}}}}})
    res = _helm(tmp_path, _gw(mcp))
    assert res.returncode != 0 and "not in adapter.servers" in res.stderr
    assert _helm(tmp_path).returncode == 0   # the overlay as shipped (with vendor-oauth) renders


def test_vendor_mock_answers_oauth_from_data():
    from starlette.testclient import TestClient

    sys.path.insert(0, str(ROOT / "connectors/agentos-mcps-template/servers/vendor-rest/tests"))
    spec = importlib.util.spec_from_file_location("vendor_mock_t10",
                                                  CHART / "files" / "vendor_mock.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    profiles = ROOT / "services/runtime/workforce_seed/vendor_profiles/synthetic"
    vendors = module.load_vendors(profiles, ROOT / "tools/mcp_mock/fixtures")
    client = TestClient(module.create_app(vendors))
    canned = json.loads((ROOT / "tools/mcp_mock/fixtures/acme-social.json")
                        .read_text("utf-8"))["vendor_oauth_http"]
    res = client.post("/acme-social/oauth/token", data={"grant_type": "authorization_code"})
    assert res.status_code == 200 and res.json() == canned["token"]["default"]["json"]
    assert client.post("/acme-social/oauth/revoke").status_code == 200
    client.put("/__modes", json={"acme-social": {"oauth_token": "__denied__"}})
    assert client.post("/acme-social/oauth/token").status_code == 400
    assert client.get("/acme-social/oauth/token").status_code == 404   # POST only
    profile = json.loads((profiles / "acme-social.json").read_text("utf-8"))
    oauth_hosts = {u.split("/")[2] for k in ("authorize_url_by_env", "token_url_by_env")
                   for u in profile["auth"]["oauth"][k].values()}
    assert oauth_hosts == {"vendor-mock.agentos-external.svc.cluster.local:8000"}


def test_scope_script_keeps_the_audience_opt_in():
    sys.path.insert(0, str(ROOT / "infra" / "keycloak"))  # the helper's sibling imports
    spec = importlib.util.spec_from_file_location(
        "kc_ext_scope", ROOT / "infra/keycloak/provision-mcp-external-scope.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SCOPE == EXTERNAL_SCOPE and module.AUDIENCE == EXTERNAL_AUDIENCE
    mapper = module.desired_mapper()
    assert mapper["protocolMapper"] == "oidc-audience-mapper"
    assert mapper["config"]["included.client.audience"] == EXTERNAL_AUDIENCE
    assert mapper["config"]["access.token.claim"] == "true"
    assert mapper["config"]["id.token.claim"] == "false"

    class FakeKC:
        """Admin REST double: the scope is already a DEFAULT scope of one client."""

        def __init__(self):
            self.calls: list[tuple[str, str]] = []

        def get(self, path):
            if "clients?clientId=" in path:
                return [{"id": "uuid-" + path.rsplit("=", 1)[1]}]
            if path.endswith("/default-client-scopes"):
                return [{"name": EXTERNAL_SCOPE}] if "fptshop" in path else []
            return []

        def req(self, method, path, body=None):
            self.calls.append((method, path))

    kc = FakeKC()
    module.attach_optional(kc, "agentos", "sid-1", apply=True)
    assert ("DELETE", "/admin/realms/agentos/clients/uuid-agentos-runtime-fptshop/"
            "default-client-scopes/sid-1") in kc.calls
    assert {p for m, p in kc.calls if m == "PUT"} == {
        f"/admin/realms/agentos/clients/uuid-{c}/optional-client-scopes/sid-1"
        for c in module.RUNTIME_CLIENTS}
    realm = json.loads((ROOT / "infra/keycloak/agentos-realm.template.json").read_text("utf-8"))
    # a realm import that lists clientScopes would drop Keycloak's built-in scopes (roles!)
    assert "clientScopes" not in realm
