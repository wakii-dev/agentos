"""Spec ams-sr-24-01 R-1 / R-2 / R-3, T-1 — the stock and the open booking transactions of a
Long Châu sku served by aegis (``library-lc`` 1.7.0, servers ``lc-inventory-read`` and
``lc-booking-read``, upstream be-rsa-v2-service ``ims-inventory`` / ``ims-booking``).

Pinned (red when the property is broken):
  * one definition = one tool = one job: ``mcp_<server>_<tool>`` in snake case, ``library_key``
    ``mcp:<server>.<tool>``, read L0, credential required, snake_case inputs → camelCase
    arguments; both definitions pass the contract trial on the mock; they are appended last and
    every earlier entry stays;
  * the boundary contract: the item keys of each fixture ``output_schema`` == the aegis
    ``response.select`` (aegis MR !320, merged) restated below (upstream order as answered by CI on 2026-11-17), same
    non-null type; ``whsCode`` / ``whsCodes`` are not exposed (absent ⇒ every warehouse);
  * no person name reaches AgentOS (``createdByName`` is cut at aegis);
  * R-3 in the wording the model reads: a missing line is stock 0, never an error;
  * the synthetic records the SR-24.01 workflow will be built on: the orphan book (book on the
    stock line, no open transaction), an empty stock after a clear, a negative available, open
    transactions of both types (sale with a 23-digit order code, LCNB), an upstream 504.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.tools.mcp_aegis_result import upstream_status
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-lc"
PREVIOUS_LAST = ("mcp_lc_refund_read_get_refund_by_order_code", "1.0.0")  # ci #2219 appended lc-refund-read before SR-24.01

INV_SERVER, INV_TOOL = "lc-inventory-read", "getInventoryItemsShops"
INV_SID = "mcp_lc_inventory_read_get_inventory_items_shops"
BK_SERVER, BK_TOOL = "lc-booking-read", "getBookingTransactionBySkuWhsCode"
BK_SID = "mcp_lc_booking_read_get_booking_transaction_by_sku_whs_code"

#: The aegis ``response.select`` (MR !320) (data → items), restated on purpose: item keys in order,
#: with the non-null type; then the keys of ``quantityUnits[]``.
INV_ITEM = [("sku", "string"), ("skuName", "string"), ("shopCode", "string"),
            ("whsCode", "string"), ("whsName", "string"), ("quantity", "number"),
            ("quantityOrder", "number"), ("quantityAvailable", "number"),
            ("quantityUnits", "array")]
INV_UNIT = ["unitCode", "unitName", "unitLevel", "quanitityExchange", "quantity",
            "quantityOrder", "quantityAvailable", "slHangDiDuong"]
BK_ITEM = [("id", "string"), ("transNum", "string"), ("transName", "string"),
           ("transType", "integer"), ("createdDate", "string"), ("sku", "string"),
           ("whsCode", "string"), ("whsName", "string"), ("quantity", "number"),
           ("quantityTrans", "number"), ("unitCode", "integer"), ("unitName", "string"),
           ("unitCodeMinLevel", "integer"), ("unitNameMinLevel", "string"),
           ("createdBy", "string"), ("quantityUnits", "array")]
BK_UNIT = ["unitCode", "unitName", "unitLevel", "quantityExchange", "quantity"]
#: A person's name: never in a schema nor in a canned answer.
NAME_FIELDS = {"createdbyname", "employeename", "fullname"}

ORPHAN, EMPTY, NEGATIVE, ERROR, OTHER = "99241", "99242", "99243", "99249", "99240"

CASES = [
    (INV_SID, INV_SERVER, INV_TOOL,
     [("shop_code", "string", True), ("sku", "string", True)],
     {"shopCode": "${shop_code}", "sku": "${sku}"},
     ["shopCode", "sku"]),
    (BK_SID, BK_SERVER, BK_TOOL,
     [("sku", "string", True), ("shop_code", "string", True), ("from_date", "string", True),
      ("to_date", "string", True), ("page_number", "integer", True),
      ("page_size", "integer", True)],
     {"sku": "${sku}", "shopCode": "${shop_code}", "fromDate": "${from_date}",
      "toDate": "${to_date}", "pageNumber": "${page_number}", "pageSize": "${page_size}"},
     ["sku", "shopCode", "fromDate", "toDate", "pageNumber", "pageSize"]),
]


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry(skill_id: str) -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == skill_id]
    return entry


def _doc(server: str) -> dict:
    return json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))


def _tool(server: str, tool: str) -> dict:
    (found,) = [t for t in _doc(server)["tools"] if t["name"] == tool]
    return found


def _non_null(prop: dict) -> str:
    return next(x for x in prop["type"] if x != "null")


def _canned(tool: dict) -> list:
    return [*tool["fixtures"].values(), *tool["fixture_overrides"].values()]


def _is_error(answer) -> bool:
    # a canned error: the text, optionally with its contract code (#2352: ``$tool_error_code``, e.g. the 403 of shop 99248, #2377)
    return isinstance(answer, dict) and "$tool_error" in answer and set(answer) <= {"$tool_error", "$tool_error_code"}


def _item_props(tool: dict) -> dict:
    return tool["output_schema"]["properties"]["items"]["items"]["properties"]


def _field_names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _field_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _field_names(value)


def test_the_pack_appends_the_two_reads_last_and_keeps_every_earlier_entry():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.13.0"  # 1.12.0 = INC-24.1 assignment tickets read (#2536); 1.11.0 = INC-24.1 order-history ecom keys (#2536); 1.10.0 = INC-06.1 carrier read (#2499); 1.9.0 = SR-04.2 family reads + write (#2465); 1.8.0 = INC-06.1 shipment booking read (#2025)
    keys = [(e["skill_id"], e["version"]) for e in pack["skills"]]
    i = keys.index(PREVIOUS_LAST)  # #2025 (INC-06.1) appends its shipment read after these two
    assert keys[i:i + 3] == [PREVIOUS_LAST, (INV_SID, "1.0.0"), (BK_SID, "1.0.0")]
    assert all(k[0].startswith("mcp_lc_") for k in keys[i + 3:])
    assert len(set(keys)) == len(keys)


@pytest.mark.parametrize("sid,server,tool,inputs,arguments,required", CASES,
                         ids=[c[0] for c in CASES])
def test_each_definition_is_one_aegis_read_with_the_platform_labels(
        sid, server, tool, inputs, arguments, required):
    e, t = _entry(sid), _tool(server, tool)
    assert sid == f"mcp_{server.replace('-', '_')}_" + "".join(
        f"_{c.lower()}" if c.isupper() else c for c in tool)
    assert (e["mcp_server"], e["tools"]) == (server, [tool])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["verified_against"] == "2026-11-20"  # #2369: first real call on CI (TADS-67323)
    spec = e["spec"]
    assert spec["skill_id"] == sid and spec["skill_type"] == "fetch"
    assert spec["provenance"] == {"library_key": f"mcp:{server}.{tool}"}
    assert "chỉ đọc" in spec["mission"] and "vắng" in spec["mission"]
    assert "không kết luận" in spec["mission"]  # R-4: a failed call never concludes
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == inputs
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [
        (n, r) for n, _, r in inputs]
    assert spec["outputs"] == [{"name": "items", "type": "array"}]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", server, tool, "none")
    assert op["params"]["arguments"] == arguments
    assert t["input_schema"]["required"] == required
    assert list(t["input_schema"]["properties"]) == required
    assert t["input_schema"]["additionalProperties"] is False


def test_no_warehouse_filter_is_exposed():
    """whsCode / whsCodes absent ⇒ every warehouse of the shop (CI 2026-11-17), which is what
    SR-24.01 needs: the booked warehouse is not known up front."""
    for server, tool in ((INV_SERVER, INV_TOOL), (BK_SERVER, BK_TOOL)):
        props = _tool(server, tool)["input_schema"]["properties"]
        assert not {"whsCode", "whsCodes"} & set(props)


def test_the_stock_mission_says_a_missing_line_is_zero_not_an_error():
    mission = _entry(INV_SID)["spec"]["mission"]
    assert "tồn và book bằng 0" in mission and "không phải lỗi" in mission
    assert "quantityOrder" in mission and "quantityAvailable" in mission


def test_the_booking_mission_says_no_status_and_how_to_page():
    mission = _entry(BK_SID)["spec"]["mission"]
    assert "không có trạng thái" in mission
    assert "ngắn hơn page_size" in mission
    assert "book mồ côi" in mission


def test_fixture_item_keys_equal_the_proposed_aegis_select():
    inv = _item_props(_tool(INV_SERVER, INV_TOOL))
    assert [(k, _non_null(v)) for k, v in inv.items()] == INV_ITEM
    assert list(inv["quantityUnits"]["items"]["properties"]) == INV_UNIT
    bk = _item_props(_tool(BK_SERVER, BK_TOOL))
    assert [(k, _non_null(v)) for k, v in bk.items()] == BK_ITEM
    assert list(bk["quantityUnits"]["items"]["properties"]) == BK_UNIT


@pytest.mark.parametrize("server,tool", [(INV_SERVER, INV_TOOL), (BK_SERVER, BK_TOOL)])
def test_every_field_is_optional_and_nullable(server, tool):
    schema = _tool(server, tool)["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert list(schema["properties"]) == ["items"]

    def walk(props: dict) -> None:
        for name, prop in props.items():
            assert "null" in prop["type"], name
            inner = prop.get("items", prop)
            if isinstance(inner, dict) and "properties" in inner:
                assert inner["additionalProperties"] is False, name
                walk(inner["properties"])

    walk(schema["properties"])


def test_no_person_name_reaches_agentos():
    for server, tool in ((INV_SERVER, INV_TOOL), (BK_SERVER, BK_TOOL)):
        t = _tool(server, tool)
        names = {n.casefold() for n in (*_field_names(t["output_schema"]["properties"]),
                                        *_field_names(_canned(t)))}
        assert names & NAME_FIELDS == set(), server


@pytest.mark.parametrize("server", [INV_SERVER, BK_SERVER])
def test_the_fixture_passes_the_mock_contract(mock, server):
    from tools.mcp_mock.contract import validate_fixture

    validate_fixture(_doc(server), expected_key=server)
    assert server in mock.server_keys()
    assert server not in mock.contract_server_keys()  # aegis wire: no annotations


@pytest.mark.parametrize("server,tool", [(INV_SERVER, INV_TOOL), (BK_SERVER, BK_TOOL)])
def test_every_canned_answer_satisfies_the_contract_and_default_has_every_field(server, tool):
    t = _tool(server, tool)
    schema = t["output_schema"]
    for answer in _canned(t):
        if not _is_error(answer):
            jsonschema.validate(contract_view(hub_view(answer), schema), schema)
    default = contract_view(hub_view(t["fixtures"]["default"]), schema)
    (line,) = default["items"]
    props = _item_props(t)
    assert set(line) == set(props)
    unit_props = props["quantityUnits"]["items"]["properties"]
    assert all(set(u) == set(unit_props) for u in line["quantityUnits"])


@pytest.mark.parametrize("sid", [INV_SID, BK_SID])
def test_definition_contract_on_the_mock(mock, sid):
    assert trial(mock, _entry(sid))


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry(BK_SID))
    broken["spec"]["outputs"].append({"name": "createdByName", "type": "string"})
    with pytest.raises(ContractTrialError, match="createdByName"):
        trial(mock, broken)


def _call(mock, server: str, tool: str, arguments: dict):
    t = _tool(server, tool)
    out = mock.resolve_output(server, tool, arguments)
    if _is_error(out):
        return out
    view = contract_view(hub_view(out), t["output_schema"])
    jsonschema.validate(view, t["output_schema"])
    return view


def _stock(mock, shop: str):
    return _call(mock, INV_SERVER, INV_TOOL, {"shopCode": shop, "sku": "MOCK-SKU"})


def _booking(mock, shop: str):
    return _call(mock, BK_SERVER, BK_TOOL, {
        "sku": "MOCK-SKU", "shopCode": shop, "fromDate": "2025-01-01T00:00:00.000Z",
        "toDate": "2026-11-17T23:59:59.999Z", "pageNumber": 1, "pageSize": 100})


def test_available_is_stock_minus_book_on_every_stock_line():
    """quantityAvailable = quantity − quantityOrder at line level (CI 2026-11-17)."""
    t = _tool(INV_SERVER, INV_TOOL)
    for answer in _canned(t):
        if _is_error(answer):
            continue
        for line in answer["items"]:
            assert line["quantityAvailable"] == line["quantity"] - line["quantityOrder"]


def test_the_golden_stock_and_booking_cases(mock):
    # the orphan book: a book on the stock line, no open booking transaction
    orphan = _stock(mock, ORPHAN)
    booked = [line for line in orphan["items"] if line["quantityOrder"] > 0]
    assert [(b["whsCode"], b["quantityOrder"], b["quantityAvailable"]) for b in booked] == [
        ("99241010", 40, 0)]
    assert len(orphan["items"]) == 2  # the other warehouse has stock and no book
    assert _booking(mock, ORPHAN)["items"] == []
    # after a clear: the line with every number 0 is dropped ⇒ no line = stock and book 0
    assert _stock(mock, EMPTY)["items"] == []
    assert _booking(mock, EMPTY)["items"] == []
    # book above stock ⇒ a negative available, with two open transactions of both types
    (negative,) = _stock(mock, NEGATIVE)["items"]
    assert negative["quantityAvailable"] < 0
    open_tx = _booking(mock, NEGATIVE)["items"]
    assert [tx["transType"] for tx in open_tx] == [1, 5]
    assert open_tx[0]["createdDate"] > open_tx[1]["createdDate"]  # newest first
    sale = open_tx[0]
    assert len(sale["transNum"]) == 23 and sale["transNum"].isdigit()
    # an upstream failure is a tool error (504), never an empty answer
    for answer in (_stock(mock, ERROR), _booking(mock, ERROR)):
        assert _is_error(answer)
        assert upstream_status({"isError": True, "content": [
            {"type": "text", "text": answer["$tool_error"]}]}) == 504
    # any other shop answers the default (every key present)
    assert _stock(mock, OTHER)["items"][0]["shopCode"] == OTHER
    assert _booking(mock, "99248")["items"][0]["transNum"].startswith(OTHER)
