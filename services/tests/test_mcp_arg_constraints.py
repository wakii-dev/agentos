"""T-2c (spec ams-log-trace-worker R-5): the argument constraints AgentOS DECLARED for a
tool survive an upstream ``tools/list`` refresh and are enforced BEFORE dialling.

Failure: aegis checks only name/type/required; its ``tools/list`` schema replaced the
seeded one on refresh keeping only ``x-agentos-*`` keys, so pattern / maxLength / bounds /
additionalProperties were lost. Root: ``mcp_contract_keys`` (Tool). ``format`` stays an
annotation (orchestrator decision): a datetime shape is enforced with ``pattern``.

The pure tests run without PG; the last test needs the PG harness (``pg_conn``).
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from services.runtime.tools.mcp_arg_validate import validate_schema
from services.runtime.tools.mcp_contract_keys import (
    merge_declared_constraints,
    refreshed_contract_schema,
)

_FIXTURE = Path(__file__).resolve().parents[2] / "tools/mcp_mock/fixtures/ict-log-read.json"
# What aegis' tools/list answers for the same tool: name / type / required only.
UPSTREAM = {"type": "object", "required": ["phrase", "from", "to"], "properties": {
    "phrase": {"type": "string"}, "from": {"type": "string"},
    "to": {"type": "string"}, "size": {"type": "integer"}}}
GOOD = {"phrase": "00000TEST00000001", "from": "2026-11-01T00:00:00Z",
        "to": "2026-11-02T00:00:00+07:00", "size": 10}


def _declared() -> dict:
    """The AgentOS contract (the fixture the pack seeds the row from)."""
    tools = json.loads(_FIXTURE.read_text(encoding="utf-8"))["tools"]
    return deepcopy(tools[0]["input_schema"])


def _refreshed(source: str = "seed") -> dict:
    row = {"server_key": "ict-log-read", "tool_name": "searchRsaOrderLogs",
           "input_schema": deepcopy(UPSTREAM)}
    return refreshed_contract_schema({"input_schema": _declared(), "source": source}, row)


def _refused(args: dict, schema: dict) -> str:
    from services.runtime.tools.mcp_client_hub import McpCallError

    with pytest.raises(McpCallError) as err:
        validate_schema(args, schema, what="Tham số đầu vào của s.t")
    assert err.value.reason == "schema"
    return str(err.value)


# ── the refresh keeps what AgentOS declared ─────────────────────────────────


def test_seeded_constraints_survive_an_upstream_refresh():
    merged = _refreshed()
    props = merged["properties"]
    assert props["phrase"]["pattern"] == "^[A-Za-z0-9_-]{4,40}$"
    assert props["phrase"]["maxLength"] == 40
    assert props["from"]["format"] == props["to"]["format"] == "date-time"
    assert props["from"]["pattern"] == _declared()["properties"]["from"]["pattern"]
    assert (props["size"]["minimum"], props["size"]["maximum"]) == (1, 100)
    assert merged["additionalProperties"] is False
    # Stable: refreshing again from the merged row changes nothing.
    again = refreshed_contract_schema(
        {"input_schema": merged, "source": "seed"},
        {"server_key": "s", "tool_name": "t", "input_schema": deepcopy(UPSTREAM)})
    assert again == merged


def test_explicit_upstream_format_is_not_overridden():
    """Review Pass 1: ``format`` is an annotation the upstream owns when it states one
    (same rule as ``merge_contract_keys``); only a missing one is restored."""
    upstream = deepcopy(UPSTREAM)
    upstream["properties"]["from"]["format"] = "date"
    merged = refreshed_contract_schema(
        {"input_schema": _declared(), "source": "seed"},
        {"server_key": "s", "tool_name": "t", "input_schema": upstream})
    assert merged["properties"]["from"]["format"] == "date"
    assert merged["properties"]["to"]["format"] == "date-time"


def test_gateway_discovered_row_stays_owned_by_upstream():
    """No AgentOS declaration (source='gateway') ⇒ upstream may loosen its own schema."""
    merged = _refreshed(source="gateway")
    assert "pattern" not in merged["properties"]["phrase"]
    assert "additionalProperties" not in merged


def test_bounds_keep_the_stricter_side_and_ours_win_on_pattern_enum():
    declared = {"additionalProperties": False, "properties": {
        "n": {"type": "integer", "minimum": 1, "maximum": 100},
        "s": {"type": "string", "maxLength": 40, "minLength": 4, "pattern": "^a+$",
              "enum": ["aaaa"]},
        "o": {"type": "object", "additionalProperties": False,
              "properties": {"k": {"type": "string", "maxLength": 3}}}}}
    upstream = {"additionalProperties": True, "properties": {
        "n": {"type": "integer", "minimum": 5, "maximum": 1000},
        "s": {"type": "string", "maxLength": 10, "pattern": "^.*$", "enum": ["aaaa", "b"]},
        "o": {"type": "object", "properties": {"k": {"type": "string"}}}}}
    assert merge_declared_constraints(declared, upstream) == []
    assert upstream["additionalProperties"] is False
    assert upstream["properties"]["n"] == {"type": "integer", "minimum": 5, "maximum": 100}
    s = upstream["properties"]["s"]
    assert (s["maxLength"], s["minLength"], s["pattern"], s["enum"]) == (
        10, 4, "^a+$", ["aaaa"])
    o = upstream["properties"]["o"]
    assert o["additionalProperties"] is False and o["properties"]["k"]["maxLength"] == 3


def test_retyped_or_removed_property_is_reported_not_forced():
    declared = {"properties": {"a": {"type": "string", "pattern": "^x$"},
                               "gone": {"type": "integer", "maximum": 3}}}
    upstream = {"properties": {"a": {"type": "integer"}}}
    dropped = merge_declared_constraints(declared, upstream)
    assert upstream == {"properties": {"a": {"type": "integer"}}}
    assert sorted(dropped) == ["properties.a.pattern", "properties.gone.maximum"]


# ── the gate refuses before dialling ───────────────────────────────────────


def test_good_arguments_pass_the_refreshed_schema():
    validate_schema(GOOD, _refreshed(), what="Tham số đầu vào")


@pytest.mark.parametrize(("change", "where"), [
    ({"phrase": "ab"}, "phrase"),                       # pattern (too short)
    ({"phrase": "x" * 41}, "phrase"),                   # maxLength
    ({"phrase": "a b c d"}, "phrase"),                  # pattern (free text)
    ({"size": 0}, "size"),                              # minimum
    ({"size": 101}, "size"),                            # maximum
    ({"from": "2026-11-01"}, "from"),                   # datetime shape via pattern
    ({"query": "*"}, "(gốc)"),                          # additionalProperties: false
])
def test_each_declared_constraint_is_refused_naming_tool_and_argument(change, where):
    message = _refused({**GOOD, **change}, _refreshed())
    assert message.startswith(f"Tham số đầu vào của s.t không đạt lược đồ tại {where}:")


def test_format_is_not_enforced_by_the_gate():
    """Pinned decision (T-2c): no FormatChecker — ``format`` (date-time, date …) is an
    annotation; a value shape that must hold is declared with ``pattern``."""
    schema = {"properties": {"t": {"type": "string", "format": "date-time"}}}
    for value in ("2026-11-01", "2026-11-01T00:00:00", "yesterday"):
        validate_schema({"t": value}, schema, what="Tham số đầu vào")
    validate_schema({"d": "03/11/2026"}, {"properties": {"d": {"format": "date"}}},
                    what="Tham số đầu vào")


# ── end to end through the catalog refresh + hub (PG harness) ───────────────


@pytest.mark.asyncio
async def test_aegis_refresh_then_call_refuses_before_dialling(pg_conn, monkeypatch):
    from services.runtime.tools import http_gateway, mcp_catalog_sync, mcp_client_hub, mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to

    apply_to(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, token_strategy, "
            " delegation_level, timeout_s) VALUES ('mcps_l', 't1', 'ict-log-read', "
            " 'http://aegis.svc.cluster.local:8000', 'user', 'L0', 30)")
        cur.execute(
            "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, input_schema,"
            " output_schema, effects, delegation_level, idempotency, source) VALUES "
            " ('mcpt_l', 't1', 'ict-log-read', 'searchRsaOrderLogs', %s::jsonb, '{}'::jsonb,"
            " 'read', 'L0', 'none', 'seed')", (json.dumps(_declared()),))
    pg_conn.commit()
    mcp_catalog_sync.apply_refresh(
        pg_conn, tenant_id="t1", endpoint="http://aegis.svc.cluster.local:8000",
        actor="test", server_key="ict-log-read",
        tools=[{"name": "searchRsaOrderLogs", "inputSchema": deepcopy(UPSTREAM)}])
    mcp_policy.invalidate_policy_cache()
    dialled: list = []

    async def _fetch(*args, **kwargs):
        dialled.append(args)
        raise AssertionError("must not dial")

    monkeypatch.setattr(http_gateway, "fetch", _fetch)
    with pytest.raises(mcp_client_hub.McpCallError) as err:
        await mcp_client_hub.call_tool(
            pg_conn, tenant_id="t1", server_key="ict-log-read",
            tool_name="searchRsaOrderLogs", principal_token="usertok",
            arguments={**GOOD, "phrase": "a b c d"})
    assert err.value.reason == "schema" and dialled == []
    assert "ict-log-read.searchRsaOrderLogs" in str(err.value) and "phrase" in str(err.value)
