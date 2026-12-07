"""Unattended owner calls on the gateway path (mcp-enabler OQ-A, R-8, R-12).

A schedule / ticket / handoff run has no caller JWT. A ``skill_owner_secret`` call on
the gateway path presents the tenant's platform service JWT + the per-usage PAT header +
``X-AgentOS-Acting-As: <owner>``; the gateway policy admits that identity on owner-secret
targets only. Real PG + real hub; only the wire POST and the Keycloak mint are doubled.

Red when reverted:
  * hub back to ``resolve_owner_identity`` → ``test_unattended_gateway_call_uses_the_service_identity``
  * binding check after the mint → ``test_missing_binding_mints_nothing``
  * gateway rule / guard removed → ``test_gateway_policy_admits_the_service_identity_on_owner_targets_only``,
    ``test_guard_refuses_a_service_identity_rule_without_a_target``
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from services.runtime.tools import http_gateway, mcp_client_hub, mcp_gateway_identity, mcp_wire
from services.runtime.tools.mcp_client_hub import McpCallError

from ._dwf_gate_support import bind_all
from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    HEADER,
    OWNER,
    PAT,
    RUN,
    SERVER,
    TENANT,
    cred_db,
    vault,
)

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "infra" / "helm" / "agentos-mcp-gateway"


@pytest.fixture
def wire(monkeypatch):
    seen: list[dict] = []

    async def _post_once(endpoint, body, headers, *, timeout_s):
        seen.append(dict(headers))
        return http_gateway.HttpFetchResult(
            status_code=200, content_type="application/json",
            body=json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "structuredContent": {"items": []}, "content": []}}).encode())

    monkeypatch.setenv("AGENTOS_MCP_TRANSPORT", "gateway")
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    monkeypatch.setattr(mcp_wire, "_post_once", _post_once)
    return seen


@pytest.fixture
def mint(monkeypatch):
    calls: list[str] = []

    def _bearer(tenant):
        calls.append(tenant)
        return "svc-jwt-" + tenant

    monkeypatch.setattr(mcp_gateway_identity, "service_bearer", _bearer)
    return calls


async def _call(conn, vault, **kw):
    args = dict(tenant_id=TENANT, server_key=SERVER, tool_name="search",
                arguments={"q": "x"}, vault=vault, run_id=RUN, usage_id="s_search_a")
    args.update(kw)
    return await mcp_client_hub.call_tool(conn, **args)


@pytest.mark.asyncio
async def test_unattended_gateway_call_uses_the_service_identity(cred_db, vault, wire, mint):
    bind_all(cred_db, vault)
    outcome = await _call(cred_db, vault, principal_token=None)          # schedule/ticket
    sent = wire[0]
    assert sent["Authorization"] == f"Bearer svc-jwt-{TENANT}"
    assert sent[HEADER] == PAT
    assert sent[mcp_gateway_identity.ACTING_AS_HEADER] == OWNER
    assert outcome.identity.kind == "owner" and outcome.identity.sub == OWNER
    assert mint == [TENANT]
    assert "svc-jwt" not in repr(outcome) and PAT not in repr(outcome)


@pytest.mark.asyncio
async def test_a_chat_run_never_forwards_the_requester_jwt_for_an_owner_call(
        cred_db, vault, wire, mint):
    bind_all(cred_db, vault)
    await _call(cred_db, vault, principal_token="requester-jwt")
    assert wire[0]["Authorization"] == f"Bearer svc-jwt-{TENANT}"
    assert "requester-jwt" not in json.dumps(wire)


@pytest.mark.asyncio
async def test_missing_binding_mints_nothing(cred_db, vault, wire, mint):
    with pytest.raises(McpCallError) as exc:
        await _call(cred_db, vault, principal_token=None)
    assert exc.value.reason == "auth" and "Tracker" in str(exc.value)
    assert mint == [] and wire == []


@pytest.mark.asyncio
async def test_a_failed_mint_fails_closed_without_dialling(cred_db, vault, wire, monkeypatch):
    from services.runtime import keycloak_client

    class _Broken:
        def get_token(self):
            raise RuntimeError("no secret for runtime client agentos-runtime-fptshop")

    monkeypatch.setattr(keycloak_client, "get_runtime_keycloak_client", lambda c: _Broken())
    bind_all(cred_db, vault)
    with pytest.raises(McpCallError) as exc:
        await _call(cred_db, vault, principal_token=None)
    assert exc.value.reason == "auth" and wire == []


def test_acting_as_header_is_reserved_for_credential_headers():
    from services.runtime.tools.mcp_credentials_resolve import RESERVED_HEADERS

    assert mcp_gateway_identity.ACTING_AS_HEADER.lower() in RESERVED_HEADERS


def _rules() -> list[str]:
    values = yaml.safe_load((CHART / "values-local.yaml").read_text(encoding="utf-8"))
    return values["agentgateway-standalone"]["config"]["mcp"]["policies"][
        "mcpAuthorization"]["rules"]


def _owner_secret_tools() -> dict[str, set[str]]:
    """``{server: tools the hub may call}`` of every server a SHIPPED pack declares
    ``skill_owner_secret`` — the EFFECTIVE set the seed allows (``pack_tools.tool_index``:
    ``allow_tools`` + the download tools their file-ref outputs name, AD-S5-2), not the
    declared ``allow_tools`` alone. E2E-4b: the gateway rule listed only the declared tools,
    so the hub's ``download_file`` read ``Unknown tool: ssc_download_file`` (HR-08/13/14)."""
    import json

    from services.runtime.workforce_seed.pack_tools import tool_index

    packs = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
    out: dict[str, set[str]] = {}
    for f in packs.glob("*.json"):
        pack = json.loads(f.read_text(encoding="utf-8"))
        # transport='aegis' servers never go through agentgateway (spec mcp-aegis-inside
        # R-1, ADR-0095), so their owner reads (ADR-0099) need no gateway rule here.
        owner = {s["server_key"] for s in pack.get("mcp_servers") or []
                 if s.get("token_strategy") == "skill_owner_secret"
                 and s.get("transport") != "aegis"}
        if not owner:
            continue
        for server, tool in tool_index(pack):
            if server in owner:
                out.setdefault(server, set()).add(tool)
    return out


def _owner_secret_targets() -> set[str]:
    """…minus the EXTERNAL-zone servers (S3i-gen, spec mcp-external-gateway): they are
    served by the separate external gateway, so this one must never admit them."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "dwf_catalog", ROOT / "docs" / "specs" / "_tools" / "dwf_catalog.py")
    cat = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cat)
    return {s for s in _owner_secret_tools() if cat.ZONE.get(s) != "external"}


#: Targets that ALSO serve user-token (BYOT) calls: the service identity may reach only the
#: tools an owner pack declares there, never the whole target.
USER_TOKEN_TARGETS = ("inside", "ssc")


def test_gateway_policy_admits_the_service_identity_on_owner_targets_only():
    """E2E-3 on kind: the AMS pilot packs declare bravo/iam/… as skill_owner_secret, but the
    gateway admitted the runtime identity on jira-confluence only ⇒ ``Unknown tool:
    iam_get_user_permissions`` (400) on every W3/W6/W7 run. One rule per owner target;
    on a user-token target the rule names exactly the owner packs' tools (HR H4/H6)."""
    import re

    service_rules = [r for r in _rules() if "agentos-runtime-" in r]
    assert service_rules, "the unattended owner path has no gateway rule"
    owner_tools = _owner_secret_tools()
    admitted = set()
    for rule in service_rules:
        targets = re.findall(r'mcp\.tool\.target == "([a-z0-9-]+)"', rule)
        assert len(targets) == 1, rule
        target = targets[0]
        if target in USER_TOKEN_TARGETS:
            named = re.search(r'mcp\.tool\.name in \[([^\]]*)\]', rule)
            assert named, f"service identity on user-token target {target} must name its tools"
            tools = set(re.findall(r'"([a-z0-9_]+)"', named.group(1)))
            assert tools == owner_tools.get(target, set()), (target, sorted(tools))
        admitted.add(target)
    owner_targets = _owner_secret_targets()
    # doc-library remains admitted by the gateway for legacy routes after its pack server removal.
    owner_targets.add("doc-library")
    assert owner_targets <= admitted, sorted(owner_targets - admitted)
    assert admitted <= owner_targets, sorted(admitted - owner_targets)


@pytest.mark.skipif(shutil.which("helm") is None, reason="helm not installed")
def test_guard_refuses_a_service_identity_rule_without_a_target(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump({"agentgateway-standalone": {"config": {"mcp": {
        "policies": {"mcpAuthorization": {"rules": _rules() + [
            'jwt.azp in ["agentos-runtime-fptshop"]']}}}}}}), encoding="utf-8")
    base = ["helm", "template", "t", str(CHART), "-f", str(CHART / "values.yaml"),
            "-f", str(CHART / "values-local.yaml")]
    ok = subprocess.run(base, capture_output=True, text=True, timeout=120)
    assert ok.returncode == 0, ok.stderr
    refused = subprocess.run(base + ["-f", str(bad)], capture_output=True, text=True,
                             timeout=120)
    assert refused.returncode != 0 and "without naming a target" in refused.stderr
