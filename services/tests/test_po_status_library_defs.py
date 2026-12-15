"""Spec ams-sr-12-1-aegis D.0.3 / D.0.4 + smoke-ci-14-12 — the aegis ``ict-po-status-read``
fixture IS the real contract (aegis !541 đã merge, smoke CI 14/12).

Pinned (red when the property is broken):
  * ``input_schema`` khai đúng như aegis: ``poCode`` required, KHÔNG pattern/maxLength —
    lọc khuôn ``^[A-Z0-9_]{1,32}$`` là việc của workflow, không phải của contract;
    ``getOutsidePoStatus`` required thêm ``supplierCode`` (lấy từ kết quả MRP);
  * ``output_schema`` = allowlist ``select`` của aegis, field cho field, mọi field nullable:
    MRP ``data.id`` nhận cả SỐ lẫn CHUỖI (smoke 14/12: 41; E2E CI 15/12: '12', '5', '41'),
    ``poType.name``/``category.name`` được phép null, ``data`` nhận ``{}`` khi lỗi (upstream trả
    object rỗng, không phải null); Outside KHÔNG có ``poMrps[].id`` và ``accounts[].email``
    (cắt ở select);
  * Outside ``permissions[].category.code ""`` (chuỗi rỗng) hợp lệ — nghĩa "mọi Loại";
  * mỗi mẫu khuôn thật (SUCCESS / lỗi / data {}) đi qua pipeline của hub:
    ``contract_view`` → ``drop_undeclared`` → ``validate_schema`` — và field thừa
    upstream (id, email) bị ``drop_undeclared`` cắt trước khi validate;
  * ``library-ict-sales`` có một skill mcp_ cho mỗi tool, input snake_case → aegis camelCase.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.tools.mcp_arg_validate import drop_undeclared, validate_schema
from services.runtime.tools.mcp_policy import McpToolPolicy
from services.runtime.tools.mcp_wire import contract_view

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
SERVER = "ict-po-status-read"
MRP, OUTSIDE = "getMrpPoStatus", "getOutsidePoStatus"


def _fixture_doc() -> dict:
    return json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))


def _tool(name: str) -> dict:
    return next(t for t in _fixture_doc()["tools"] if t["name"] == name)


def _policy(tool: dict) -> McpToolPolicy:
    """The READ decision the hub would resolve for this tool (effects read ⇒
    ``drop_undeclared`` prunes undeclared fields before ``validate_schema``)."""
    return McpToolPolicy(
        tenant_id="fptshop", server_key=SERVER, tool_name=tool["name"],
        base_url="http://mock", token_strategy="sso", timeout_s=10,
        input_schema=tool["input_schema"], output_schema=tool["output_schema"],
        effects=tool["effects"], delegation_level=tool["delegation_level"],
        tool_delegation_level=tool["delegation_level"], idempotency=tool["idempotency"],
        policy_revision="test")


def _gate(tool: dict, payload: dict) -> dict:
    """``contract_view`` → ``drop_undeclared`` → ``validate_schema`` — the hub's own order."""
    policy = _policy(tool)
    out = contract_view(copy.deepcopy(payload), policy.output_schema)
    out = drop_undeclared(out, policy)
    validate_schema(out, policy.output_schema, what="Kết quả trả về")
    return out


# ── input_schema = khuôn aegis thật (smoke 14/12: KHÔNG pattern/maxLength) ─────────────

def test_input_schema_declares_what_aegis_declares():
    for name, required in ((MRP, {"poCode"}), (OUTSIDE, {"poCode", "supplierCode"})):
        schema = _tool(name)["input_schema"]
        assert set(schema.get("required") or []) == required
        for arg in required:
            prop = schema["properties"][arg]
            assert "pattern" not in prop and "maxLength" not in prop, (
                f"{name}.{arg}: aegis không lọc khuôn — workflow tự chuẩn hoá + hỏi lại")


# ── output_schema = select allowlist, field cho field, kiểu thật ────────────────────────

def _prop_names(schema: dict, *path: str) -> set[str]:
    node = schema
    for p in path:
        node = node["properties"][p]
        if "items" in node:
            node = node["items"]
    return set(node["properties"])


def test_mrp_output_schema_is_the_aegis_select_field_for_field():
    schema = _tool(MRP)["output_schema"]
    assert _prop_names(schema) == {"code", "message", "data"}
    data = schema["properties"]["data"]
    assert _prop_names(data) == {"poTong", "id", "poMrps"}
    assert data["properties"]["id"]["type"] == ["integer", "string", "null"], (
        "smoke 14/12 trả số (41), E2E CI 15/12 trả chuỗi ('12','5','41') — nhận cả hai + null")
    pm = data["properties"]["poMrps"]["items"]
    assert _prop_names(pm) == {"poMrp", "supplierCode", "poType", "status", "approvedAt",
                               "outside", "posPomsTransfer", "items"}
    assert _prop_names(pm, "poType") == {"code", "name"}
    assert _prop_names(pm, "status") == {"code", "name"}
    assert _prop_names(pm, "outside") == {"required", "confirmDeadline"}
    assert _prop_names(pm, "posPomsTransfer") == {"code", "name"}
    item = pm["properties"]["items"]["items"]
    assert _prop_names(item) == {"sku", "name", "industry", "category", "brand"}
    for grp in ("industry", "category", "brand"):
        assert _prop_names(item, grp) == {"code", "name"}
        assert item["properties"][grp]["properties"]["name"]["type"] == ["string", "null"], (
            f"items[].{grp}.name null được — smoke thấy name null")


def test_outside_output_schema_is_the_aegis_select_field_for_field():
    schema = _tool(OUTSIDE)["output_schema"]
    data = schema["properties"]["data"]
    assert _prop_names(data) == {"supplierFound", "supplierCode", "poMrps", "accounts"}
    pm = data["properties"]["poMrps"]["items"]
    assert _prop_names(pm) == {"poMrp", "status", "approvedAt", "confirmDeadline",
                               "supplierSubmitted", "skus"}
    assert "id" not in _prop_names(pm), "smoke 14/12: Outside KHÔNG trả poMrps[].id"
    acc = data["properties"]["accounts"]["items"]
    assert _prop_names(acc) == {"active", "poVisibility", "permissions"}
    assert _prop_names(acc, "poVisibility") == {"poMrp", "visible", "visibleSkus"}
    perm = acc["properties"]["permissions"]["items"]
    assert _prop_names(perm) == {"groupCode", "groupName", "supplierCode",
                                 "industry", "category", "brand"}
    names = json.dumps(schema)
    assert "email" not in names, "smoke 14/12: Outside KHÔNG trả accounts[].email (cắt ở select)"


def test_data_accepts_empty_object_and_null():
    for name in (MRP, OUTSIDE):
        data = _tool(name)["output_schema"]["properties"]["data"]
        assert set(data["type"]) >= {"object", "null"}
        jsonschema.validate({}, data)
        jsonschema.validate({"code": "PO_NOT_FOUND", "message": "x", "data": {}},
                            _tool(name)["output_schema"])


# ── mỗi mẫu khuôn thật qua contract_view → drop_undeclared → validate_schema ───────────

def _mrp_success() -> dict:
    """Khuôn smoke 14/12: id số, poType.name null, category.name null."""
    return {"code": "SUCCESS", "message": "Thành công", "data": {
        "poTong": "PO26111915_0283", "id": 41,
        "poMrps": [{"poMrp": "PO26111915_0283", "supplierCode": "00525569",
                    "poType": {"code": "4", "name": None},
                    "status": {"code": "5", "name": "Hoàn Tất"},
                    "approvedAt": "2026-11-19T15:07:07.41",
                    "outside": {"required": False,
                                "confirmDeadline": "2026-12-19T15:07:07.41"},
                    "posPomsTransfer": {"code": "FULL", "name": "Chuyển toàn phần"},
                    "items": [{"sku": "00269304", "name": "Combo Laptop 14''",
                               "industry": {"code": "06", "name": "PK"},
                               "category": {"code": "253", "name": None},
                               "brand": {"code": "57", "name": "Khác"}}]}]}}


def _outside_success() -> dict:
    """Khuôn smoke 14/12: không id/email; permissions category.code "" = mọi Loại."""
    return {"code": "SUCCESS", "message": "Thành công", "data": {
        "supplierFound": True, "supplierCode": "00525569",
        "poMrps": [{"poMrp": "PO26111915_0283",
                    "status": {"code": "5", "name": "Hoàn Tất"},
                    "approvedAt": "2026-11-19T15:07:07.41",
                    "confirmDeadline": "2026-12-19T15:07:07.41",
                    "supplierSubmitted": False,
                    "skus": ["00269304"]}],
        "accounts": [{"active": True,
                      "poVisibility": [{"poMrp": "PO26111915_0283", "visible": False,
                                        "visibleSkus": []}],
                      "permissions": [{"groupCode": "11", "groupName": "Nhà cung cấp",
                                       "supplierCode": "00525569",
                                       "industry": {"code": "06", "name": "PK"},
                                       "category": {"code": "", "name": ""},
                                       "brand": {"code": "140", "name": "Seagate"}}]}]}}


def test_smoke_shaped_envelopes_pass_the_hub_output_gate():
    _gate(_tool(MRP), _mrp_success())
    _gate(_tool(OUTSIDE), _outside_success())


def test_error_envelopes_with_empty_data_pass():
    for name in (MRP, OUTSIDE):
        _gate(_tool(name), {"code": "PO_NOT_FOUND", "message": "Không tìm thấy", "data": {}})
        _gate(_tool(name), {"code": "SYSTEM_ERROR", "message": "Lỗi", "data": {}})


def test_undeclared_upstream_fields_are_dropped_then_valid():
    """Upstream còn trả id/email nhưng select không khai — pipeline cắt chúng trước khi
    validate (bài học: contract không được quá chặt so với upstream)."""
    out = copy.deepcopy(_outside_success())
    out["data"]["poMrps"][0]["id"] = 41
    out["data"]["accounts"][0]["email"] = "ncc@example.com"
    gated = _gate(_tool(OUTSIDE), out)
    assert "id" not in gated["data"]["poMrps"][0]
    assert "email" not in gated["data"]["accounts"][0]
    assert gated["data"]["accounts"][0]["permissions"][0]["category"]["code"] == ""


def test_mrp_id_accepts_both_string_and_number_and_null():
    """E2E CI 15/12: CI trả data.id dạng chuỗi ('12', '5', '41'); smoke 14/12 trả số (41)."""
    for ok_id in (41, "41", "12", None):
        env = _mrp_success()
        env["data"]["id"] = ok_id
        _gate(_tool(MRP), env)
    bad = _mrp_success()
    bad["data"]["id"] = {"unexpected": True}
    with pytest.raises(Exception):
        _gate(_tool(MRP), bad)


# ── fixtures vận chuyển khuôn hợp lệ ──────────────────────────────────────────────────

def test_every_fixture_body_validates_against_its_output_schema():
    for t in _fixture_doc()["tools"]:
        schema = t["output_schema"]
        for label, body in t["fixtures"].items():
            if label.startswith("__"):
                continue
            jsonschema.validate(body, schema)
        for key, body in (t.get("fixture_overrides") or {}).items():
            jsonschema.validate(body, schema), f"{t['name']} override {key}"


def test_error_fixtures_return_empty_object_not_null():
    for t in _fixture_doc()["tools"]:
        for key, body in (t.get("fixture_overrides") or {}).items():
            if body.get("code") != "SUCCESS":
                assert body["data"] == {}, (
                    f"{t['name']} {key}: aegis trả data {{}} khi lỗi, không phải null")
