"""#2348 — the MCP hub drops the fields a READ tool's answer carries but its contract does not
declare, before the schema check (spec mcp-output-unknown-fields R-1…R-3, AD-1, AD-2).

The real case (E2E TADS-67312): aegis ``getOrderHistory`` answered ``shipment`` with
``carrierCode``, ``deliveryId``, ``planningId``, ``statusCodeCurrent`` while the stored contract
closed ``shipment`` (``additionalProperties: false``) without them ⇒ ``reason=schema`` and the run
stopped. The contract here is the mock fixture's (``tools/mcp_mock/fixtures/lc-rsa-order-read.json``)
with those 4 properties removed — the contract as stored before aegis !347.

Pinned (each red when its rule is removed): a read loses exactly the undeclared fields and passes;
a missing required field / a wrong type still fails; a WRITE with an extra field still fails; the
drop is metered and logged by path, never by value; nothing to drop ⇒ the answer unchanged and no
metric; array items are walked; an ambiguous ``anyOf`` is not pruned; local ``$ref`` only.
No database: the hub's doors are replaced, its ``_dial`` answers the fixture.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from prometheus_client import REGISTRY

from services.runtime.tools.mcp_arg_validate import prune_undeclared, validate_schema
from services.runtime.tools.mcp_client_hub import McpCallError

FIXTURE = (Path(__file__).resolve().parents[2]
           / "tools" / "mcp_mock" / "fixtures" / "lc-rsa-order-read.json")
NEW_SHIPMENT_FIELDS = ("carrierCode", "deliveryId", "planningId", "statusCodeCurrent")
SERVER, TOOL = "lc-rsa-order-read", "getOrderHistory"
LOGGER = "agentos.runtime.tools.mcp_arg_validate"


def _tool() -> dict:
    (tool,) = json.loads(FIXTURE.read_text(encoding="utf-8"))["tools"]
    return tool


def _stored_contract() -> dict:
    """The fixture's output contract WITHOUT the 4 shipment fields (the pre-!347 contract)."""
    schema = copy.deepcopy(_tool()["output_schema"])
    shipment = schema["properties"]["shipment"]
    assert shipment["additionalProperties"] is False
    for name in NEW_SHIPMENT_FIELDS:
        del shipment["properties"][name]
    return schema


def _answer() -> dict:
    """The INC-06.1 order whose shipment carries the 4 new fields (aegis !347 shape)."""
    answer = copy.deepcopy(_tool()["fixture_overrides"]["99001000000000000000601"])
    assert set(NEW_SHIPMENT_FIELDS) <= set(answer["shipment"])
    return answer


def _dropped_metric() -> float:
    return REGISTRY.get_sample_value("agentos_mcp_output_dropped_fields_total",
                                     {"server": SERVER, "tool": TOOL}) or 0.0


def _hub(monkeypatch, answer: dict, schema: dict, *, effects: str = "read"):
    """The REAL ``call_tool``, its doors replaced (template: test_mcp_soft_read)."""
    from services.runtime.tools import mcp_client_hub as hub

    policy = SimpleNamespace(server_key=SERVER, tool_name=TOOL, is_write=effects == "write",
                             tenant_id="t1", input_schema={"type": "object"},
                             output_schema=schema, zone="internal", token_strategy="x",
                             delegation_level="L0", policy_revision=1, effects=effects)

    async def token(*_a, **_k):
        return SimpleNamespace(token="k", headers={}, kind="service", sub="x", credential_id=None,
                               skill_id=None, grant_id=None)

    async def dial(*_a, **_k):
        return copy.deepcopy(answer), 200

    async def no_files(_c, _p, output, **_k):
        return output

    monkeypatch.setattr(hub, "resolve_tool_policy", lambda *_a, **_k: policy)
    monkeypatch.setattr(hub, "with_usage_strategy", lambda _c, p, **_k: p)
    monkeypatch.setattr(hub, "_resolve_token", token)
    monkeypatch.setattr(hub, "resolve_file_inputs", lambda _c, _p, args, **_k: args)
    monkeypatch.setattr(hub, "_dial", dial)
    monkeypatch.setattr(hub, "ingest_file_refs", no_files)
    monkeypatch.setattr(hub, "hub_fetch", lambda *_a, **_k: None)

    def call():
        return asyncio.run(hub.call_tool(conn=None, tenant_id="t1", server_key=SERVER,
                                         tool_name=TOOL, arguments={},
                                         idempotency_key="k" if effects == "write" else None))
    return call


# ── R-1: the real case ───────────────────────────────────────────────────────────────────


def test_the_stored_contract_refuses_the_new_answer_without_pruning():
    """The failure of TADS-67312, reproduced: the plain check stops at ``shipment``."""
    with pytest.raises(McpCallError, match="tại shipment") as err:
        validate_schema(_answer(), _stored_contract(), what="Kết quả trả về")
    assert err.value.reason == "schema"


def test_prune_drops_exactly_the_four_shipment_fields_and_the_answer_passes():
    answer, schema = _answer(), _stored_contract()
    before = copy.deepcopy(answer)
    pruned, dropped = prune_undeclared(answer, schema)
    assert sorted(dropped) == sorted(f"shipment/{name}" for name in NEW_SHIPMENT_FIELDS)
    assert not set(NEW_SHIPMENT_FIELDS) & set(pruned["shipment"])
    assert pruned["shipment"]["deliveryOrderCode"] == "VD-MOCK-0601"  # declared ones stay
    assert {k: v for k, v in pruned.items() if k != "shipment"} == \
        {k: v for k, v in before.items() if k != "shipment"}
    validate_schema(pruned, schema, what="Kết quả trả về")
    assert answer == before  # never mutates its input


def test_a_read_through_the_hub_passes_without_the_fields(monkeypatch):
    out = _hub(monkeypatch, _answer(), _stored_contract())().output
    assert not set(NEW_SHIPMENT_FIELDS) & set(out["shipment"])
    assert out["shipment"]["carrierName"] == "Long Châu Delivery"


# ── R-1: everything else is still checked ───────────────────────────────────────────────


def test_a_missing_required_field_still_fails(monkeypatch):
    schema = _stored_contract()
    schema["properties"]["shipment"]["required"] = ["carrierName"]
    answer = _answer()
    del answer["shipment"]["carrierName"]
    with pytest.raises(McpCallError, match="shipment") as err:
        _hub(monkeypatch, answer, schema)()
    assert err.value.reason == "schema"


def test_a_wrong_type_still_fails(monkeypatch):
    answer = _answer()
    answer["shipment"]["deliveryOrderCode"] = 12345  # declared string|null
    with pytest.raises(McpCallError, match="shipment/deliveryOrderCode") as err:
        _hub(monkeypatch, answer, _stored_contract())()
    assert err.value.reason == "schema"


# ── R-2: a write is not pruned ───────────────────────────────────────────────────────────


def test_a_write_with_an_undeclared_field_still_fails(monkeypatch):
    before = _dropped_metric()
    with pytest.raises(McpCallError, match="tại shipment") as err:
        _hub(monkeypatch, _answer(), _stored_contract(), effects="write")()
    assert err.value.reason == "schema" and _dropped_metric() == before


# ── R-3: metered and logged by path, never by value ──────────────────────────────────────


def test_the_drop_is_metered_and_logged_by_path_only(monkeypatch, caplog):
    before = _dropped_metric()
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        _hub(monkeypatch, _answer(), _stored_contract())()
    assert _dropped_metric() == before + 4
    text = "\n".join(r.getMessage() for r in caplog.records if r.name == LOGGER)
    for name in NEW_SHIPMENT_FIELDS:
        assert f"shipment/{name}" in text
    assert SERVER in text and TOOL in text
    for value in ("DLV-MOCK-0601", "PLAN-MOCK-0601", "delivered", "Long Châu Delivery"):
        assert value not in text


def test_nothing_undeclared_leaves_the_answer_as_is_and_unmetered(monkeypatch, caplog):
    answer, schema = _answer(), _tool()["output_schema"]  # the contract that declares them
    pruned, dropped = prune_undeclared(answer, schema)
    assert pruned is answer and dropped == []
    before = _dropped_metric()
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        out = _hub(monkeypatch, answer, schema)().output
    assert out == answer and _dropped_metric() == before
    assert not [r for r in caplog.records if r.name == LOGGER]


def test_an_open_object_is_never_pruned():
    """AD-1: only an object the contract CLOSES loses keys."""
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    payload = {"a": "x", "extra": 1}
    assert prune_undeclared(payload, schema) == (payload, [])


# ── the walk: arrays, anyOf/oneOf, $ref ──────────────────────────────────────────────────


def test_array_items_are_walked_at_every_depth():
    answer, schema = _answer(), _stored_contract()
    answer["timeline"][0]["note"] = "x"
    answer["timeline"][1]["note"] = "y"
    answer["payment"]["methods"][0]["details"][0]["bankRef"] = "z"
    pruned, dropped = prune_undeclared(answer, schema)
    assert {"timeline/0/note", "timeline/1/note",
            "payment/methods/0/details/0/bankRef"} <= set(dropped)
    assert "note" not in pruned["timeline"][0] and "note" not in pruned["timeline"][1]
    assert "bankRef" not in pruned["payment"]["methods"][0]["details"][0]
    validate_schema(pruned, schema, what="Kết quả trả về")


def _closed(**props) -> dict:
    return {"type": "object", "additionalProperties": False,
            "properties": {name: {"type": kind} for name, kind in props.items()}}


def test_an_ambiguous_any_of_is_not_pruned_and_still_fails():
    """AD-2: the value fits BOTH branches after pruning ⇒ no guess, the check decides."""
    schema = {"type": "object", "properties": {"v": {"anyOf": [_closed(a="integer"),
                                                                _closed(b="integer")]}}}
    payload = {"v": {"a": 1, "c": 2}}
    pruned, dropped = prune_undeclared(payload, schema)
    assert pruned is payload and dropped == []
    with pytest.raises(McpCallError) as err:
        validate_schema(pruned, schema, what="Kết quả trả về")
    assert err.value.reason == "schema"


def test_a_single_fitting_branch_is_pruned():
    branch_a = {**_closed(a="integer"), "required": ["a"]}
    branch_b = {**_closed(b="integer"), "required": ["b"]}
    schema = {"type": "object", "properties": {"v": {"oneOf": [branch_a, branch_b]}}}
    pruned, dropped = prune_undeclared({"v": {"a": 1, "c": 2}}, schema)
    assert pruned == {"v": {"a": 1}} and dropped == ["v/c"]
    validate_schema(pruned, schema, what="x")


def test_a_local_ref_is_followed_and_a_remote_one_is_not():
    local = {"type": "object", "$defs": {"ship": _closed(code="string")},
             "properties": {"shipment": {"$ref": "#/$defs/ship"}}}
    pruned, dropped = prune_undeclared({"shipment": {"code": "c", "extra": 1}}, local)
    assert pruned == {"shipment": {"code": "c"}} and dropped == ["shipment/extra"]
    remote = {"type": "object",
              "properties": {"shipment": {"$ref": "https://example.com/ship.json"}}}
    payload = {"shipment": {"code": "c", "extra": 1}}
    assert prune_undeclared(payload, remote) == (payload, [])


def test_a_nullable_object_type_is_walked_and_null_kept():
    schema = {"type": "object", "properties": {"s": {**_closed(a="string"),
                                                     "type": ["object", "null"]}}}
    assert prune_undeclared({"s": {"a": "x", "b": 1}}, schema) == ({"s": {"a": "x"}}, ["s/b"])
    payload = {"s": None}
    assert prune_undeclared(payload, schema) == (payload, [])
