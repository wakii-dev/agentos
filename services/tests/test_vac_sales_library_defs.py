"""Spec ams-inc-11-1-aegis T-1 / T-2 — the Long Châu vaccination (RSA VAC) order read served by
aegis (``library-vac-sales`` 1.0.0, server ``vac-order-read``, tool ``getVaccineOrderByTicket``).

Pinned (red when the property is broken):
  * one definition = one tool = one job: ``mcp_<server>_<tool>`` in snake case, ``library_key``
    ``mcp:<server>.<tool>``, read L0, credential required, ``order_code`` → ``orderCode`` and
    ``ticket_code`` → ``ticketCode``, both required; the definition passes the contract trial
    on the mock; the pack is in the sync manifest;
  * the three-way boundary contract: the outputs the skill declares == the keys of the
    fixture's ``output_schema`` == the keys of the aegis ``response.select`` (restated below
    from connectors/aegis kong-routes/apis/vac-rsa-be-v2/tools.yaml origin/main, 2026-11-14),
    same order, and every type — nested ones included — the type of the upstream DTO key by
    key (GitLab #1810; openapi snapshot ``GetOrderEsRes``, ``PaymentInfoForClient``,
    ``OrderPaymentCreate``, ``PaymentMethodDto``, ``DetailLib``);
  * no customer / employee / image / accounting / screening field anywhere (cut at aegis);
  * the synthetic records the INC-11.1 golden is built on (fixture ``_comment``), keyed on the
    pair ``orderCode|ticketCode``.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import (
    ContractTrialError, example_value, trial, trial_library_pack)
from services.runtime.tools.mcp_wire import contract_view, hub_view
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
MANIFEST = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "sync" / "manifest.json"
PACK_ID = "library-vac-sales"
SKILL_ID = "mcp_vac_order_read_get_vaccine_order_by_ticket"
SERVER, TOOL = "vac-order-read", "getVaccineOrderByTicket"
INPUTS = [("order_code", "orderCode"), ("ticket_code", "ticketCode")]

#: aegis ``response.select`` keys, in order, with the DTO type (the boundary contract, restated
#: on purpose). ``depositedAmount`` / ``remainingAmount`` / ``totalBillAfterVoucher`` come from
#: ``data.paymentInfo``; ``orderPayments`` = ``data.orderPaymentCreate``; ``lines`` = ``data.details``.
SELECT = [("orderCode", "string"), ("orderStatus", "number"), ("orderStatusName", "string"),
          ("orderType", "string"), ("isCompleted", "boolean"), ("totalBill", "number"),
          ("total", "number"), ("payment", "number"), ("totalDeposit", "number"),
          ("paymentRequestCode", "string"), ("depositedAmount", "number"),
          ("remainingAmount", "number"), ("totalBillAfterVoucher", "number"),
          ("orderPayments", "array"), ("paymentMethods", "array"), ("lines", "array")]
NESTED = {
    "orderPayments": [("paymentCode", "string"), ("paymentAmount", "number"),
                      ("paymentType", "number"), ("paymentStatus", "number"),
                      ("paymentDate", "string"), ("totalBillBase", "number")],
    # dateOfPayment: the DTO says ``object`` (a NestJS Date, no JSON type); a date string on
    # the wire — the one deliberate deviation, recorded in the fixture _comment.
    "paymentMethods": [("type", "number"), ("paymentMethod", "string"), ("amount", "number"),
                       ("dateOfPayment", "string")],
    "lines": [("itemCode", "string"), ("itemName", "string"), ("quantity", "number"),
              ("price", "number"), ("total", "number"), ("totalBill", "number"),
              ("vaccinatedNowTotal", "number"), ("preOrderTotal", "number"),
              ("preOrderQuantity", "number")],
}
#: Fields of the upstream answer cut at aegis (customer, employee, image, accounting, the
#: untyped screening arrays) — none may appear in the contract or a canned answer.
CUT_FIELDS = {"custcode", "custname", "phone", "email", "custaddress", "taxcode", "taxnumber",
              "lcvid", "createdby", "createdbyname", "modifiedby", "modifiedbyname",
              "employees", "employeename", "employeecode", "url", "accountingdetail",
              "immediatevaccines", "subsequentvaccines", "appointmentschedulesorder"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entry() -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == SKILL_ID]
    return entry


def _doc() -> dict:
    return json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))


def _tool() -> dict:
    (found,) = [t for t in _doc()["tools"] if t["name"] == TOOL]
    return found


def _non_null(prop: dict) -> str:
    return next(x for x in prop["type"] if x != "null")


def _canned(tool: dict) -> list:
    return [*tool["fixtures"].values(), *tool["fixture_overrides"].values()]


def _field_names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _field_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _field_names(value)


def test_the_pack_holds_the_published_definitions_and_is_synced_after_deploy():
    pack = load_pack(PACK_ID)
    assert (pack["pack_version"], pack["deployment"]["kind"]) == ("1.9.0", "ho_shared")  # #2724 (1.9.0): + vac-person-search; #2848 (1.8.0): + vac-order-read getVaccineOrderByCode (INC-11.1 without «mã phiếu khám»); SR-03.1 VAC (1.7.0): + vac-reward-rule-read, vac-reward-transaction-read; #2746 (1.6.0): + vac-person-lookup 1.1.0 (status V2); #2731 (1.5.0): + vac-injection-history-read (getInjectionSchedules, listInjectionHistory); #2652: + vac-person-lookup (getVaccinePersonByLcvId, #2652 bản 6); #2087: + vac-promotion-read; #2086: + vac-order-check-read
    assert [(e["skill_id"], e["version"]) for e in pack["skills"]] == [
        (SKILL_ID, "1.0.0"), ("mcp_vac_order_check_read_get_vaccine_order_check", "1.0.0"), ("mcp_vac_promotion_read_get_vaccine_promotion_by_code", "1.0.0"),
        ("mcp_vac_person_lookup_get_vaccine_person_by_lcv_id", "1.0.0"),
        ("mcp_vac_injection_history_read_get_injection_schedules", "1.0.0"),
        ("mcp_vac_injection_history_read_list_injection_history", "1.0.0"),
        ("mcp_vac_person_lookup_by_phone_get_vaccine_person_by_phone", "1.0.0"),
        ("mcp_vac_person_lookup_get_vaccine_person_by_lcv_id", "1.1.0"),
        ("mcp_vac_reward_rule_read_get_vaccine_reward_rules_by_sku", "1.0.0"),
        ("mcp_vac_reward_transaction_read_get_vaccine_reward_transactions_by_order_codes", "1.0.0"),
        ("mcp_vac_order_read_get_vaccine_order_by_code", "1.0.0"),
        ("mcp_vac_person_search_search_vaccine_person_by_code", "1.0.0")]
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert PACK_ID in manifest["libraries"]


def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e, t = _entry(), _tool()
    assert SKILL_ID == f"mcp_{SERVER.replace('-', '_')}_" + "".join(
        f"_{c.lower()}" if c.isupper() else c for c in TOOL)
    assert (e["mcp_server"], e["tools"]) == (SERVER, [TOOL])
    assert (e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["verified_against"] is None  # until the first real answer on CI (spec T-A)
    spec = e["spec"]
    assert spec["skill_id"] == SKILL_ID and spec["skill_type"] == "fetch"
    assert spec["provenance"] == {"library_key": f"mcp:{SERVER}.{TOOL}"}
    assert "chỉ đọc" in spec["mission"] and "vắng" in spec["mission"]
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [
        (snake, "string", True) for snake, _ in INPUTS]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [
        (snake, True) for snake, _ in INPUTS]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", SERVER, TOOL, "none")
    assert op["params"]["arguments"] == {camel: f"${{{snake}}}" for snake, camel in INPUTS}
    schema = t["input_schema"]
    camels = [camel for _, camel in INPUTS]
    assert (list(schema["properties"]), schema["required"]) == (camels, camels)
    assert schema["additionalProperties"] is False
    assert t["fixture_by_argument"] == camels


def test_skill_outputs_equal_fixture_keys_equal_the_aegis_select_with_dto_types():
    props = _tool()["output_schema"]["properties"]
    outputs = _entry()["spec"]["outputs"]
    assert [(o["name"], o["type"]) for o in outputs] == SELECT
    assert [(k, _non_null(v)) for k, v in props.items()] == SELECT
    for name, fields in NESTED.items():
        inner = props[name]["items"]["properties"]
        assert [(k, _non_null(v)) for k, v in inner.items()] == fields, name


def test_every_field_is_optional_and_nullable():
    """GJSON multipath omits a missing field; an unknown pair answers ``{}``."""
    schema = _tool()["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False

    def walk(props: dict) -> None:
        for name, prop in props.items():
            assert "null" in prop["type"], name
            inner = prop.get("items", prop)
            if isinstance(inner, dict) and "properties" in inner:
                assert inner["additionalProperties"] is False, name
                walk(inner["properties"])

    walk(schema["properties"])


def test_no_cut_field_reaches_agentos():
    t = _tool()
    names = {n.casefold() for n in (*_field_names(t["output_schema"]["properties"]),
                                    *_field_names(_canned(t)))}
    assert names & CUT_FIELDS == set()


def test_the_fixture_passes_the_mock_contract(mock):
    from tools.mcp_mock.contract import validate_fixture

    validate_fixture(_doc(), expected_key=SERVER)
    assert SERVER in mock.server_keys()
    assert SERVER not in mock.contract_server_keys()  # aegis wire: no annotations


def test_every_canned_answer_satisfies_the_contract_and_default_has_every_field():
    t = _tool()
    schema = t["output_schema"]
    for answer in _canned(t):
        jsonschema.validate(contract_view(hub_view(answer), schema), schema)
    default = contract_view(hub_view(t["fixtures"]["default"]), schema)
    assert set(default) == set(schema["properties"])
    for name in NESTED:
        assert set(default[name][0]) == set(schema["properties"][name]["items"]["properties"])


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_aegis_select_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "custName", "type": "string"})
    with pytest.raises(ContractTrialError, match="custName"):
        trial(mock, broken)


#: RSA VAC ``PaymentStatus`` (order.enum, read on the VAC source — spec ams-inc-11-1-aegis OQ-2,
#: #2097): the meaning of ``orderPayments[].paymentStatus``. 3 is not defined.
PENDING, CANCELED, PAID = 1, 2, 4


def _order(mock, order: str, ticket: str) -> dict:
    t = _tool()
    out = mock.resolve_output(SERVER, TOOL, {"orderCode": order, "ticketCode": ticket})
    view = contract_view(hub_view(out), t["output_schema"])
    jsonschema.validate(view, t["output_schema"])
    return view


def _codes(order: dict) -> list[tuple[str, float, int]]:
    return [(p["paymentCode"], p["paymentAmount"], p["paymentStatus"])
            for p in order.get("orderPayments") or []]


def test_the_golden_orders(mock):
    unpaid = _order(mock, "VAC-MOCK-1101", "TK-MOCK-1101")
    assert (unpaid["payment"], unpaid["remainingAmount"], unpaid["depositedAmount"]) == (
        500000, 500000, 0)
    assert _codes(unpaid) == [("PC-MOCK-1101", 500000, 1)]
    paid = _order(mock, "VAC-MOCK-1102", "TK-MOCK-1102")
    assert (paid["remainingAmount"], paid["isCompleted"]) == (0, True)
    assert _codes(paid) == [("PC-MOCK-1102", 500000, PAID)]
    two = _order(mock, "VAC-MOCK-1103", "TK-MOCK-1103")
    assert _codes(two) == [("PC-MOCK-1131", 500000, PAID), ("PC-MOCK-1132", 1000000, PENDING)]
    no_codes = _order(mock, "VAC-MOCK-1104", "TK-MOCK-1104")
    assert no_codes["orderCode"] == "VAC-MOCK-1104" and "orderPayments" not in no_codes
    assert _order(mock, "VAC-MOCK-1105", "TK-MOCK-1105") == {}
    no_remaining = _order(mock, "VAC-MOCK-1106", "TK-MOCK-1106")
    assert "remainingAmount" not in no_remaining
    assert _codes(no_remaining) == [("PC-MOCK-1106", 500000, 1)]
    # 1107-1111 (Stage 5): copies of 1101 whose ONE open code is their own, so a golden reaches
    # each conclusion with the order's own code (a typed payment_code must belong to the order)
    for n in (1107, 1108, 1109, 1111):
        own = _order(mock, f"VAC-MOCK-{n}", f"TK-MOCK-{n}")
        assert own["orderCode"] == f"VAC-MOCK-{n}"
        assert _codes(own) == [(f"PC-MOCK-{n}", 500000, 1)]
        assert (own["payment"], own["remainingAmount"], own["depositedAmount"]) == (500000, 500000, 0)
    no_amount = _order(mock, "VAC-MOCK-1110", "TK-MOCK-1110")
    assert "payment" not in no_amount and "depositedAmount" not in no_amount
    assert (no_amount["remainingAmount"], _codes(no_amount)) == (
        500000, [("PC-MOCK-1110", 500000, 1)])
    # 1112 (#2097): a CANCELED code (2) next to the open one (1) — a canceled code is never the round
    canceled = _order(mock, "VAC-MOCK-1112", "TK-MOCK-1112")
    assert _codes(canceled) == [("PC-MOCK-1121", 500000, CANCELED), ("PC-MOCK-1122", 500000, PENDING)]
    assert (canceled["payment"], canceled["remainingAmount"], canceled["depositedAmount"]) == (
        500000, 500000, 0)
    # 1113-1117 (#2097 round 2): the stops of the pick — only canceled · canceled + paid · a code whose
    # status is ABSENT (GJSON omits a missing key) · an open code beside a status outside the enum (3)
    # · canceled + paid + open. No payment record exists for any of these codes.
    for n, codes in {
            1113: [("PC-MOCK-1141", CANCELED), ("PC-MOCK-1142", CANCELED)],
            1114: [("PC-MOCK-1143", CANCELED), ("PC-MOCK-1144", PAID)],
            1116: [("PC-MOCK-1146", PENDING), ("PC-MOCK-1147", 3)],
            1117: [("PC-MOCK-1148", CANCELED), ("PC-MOCK-1149", PAID), ("PC-MOCK-1150", PENDING)]}.items():
        assert _codes(_order(mock, f"VAC-MOCK-{n}", f"TK-MOCK-{n}")) == [(c, 500000, st) for c, st in codes]
    no_status = _order(mock, "VAC-MOCK-1115", "TK-MOCK-1115")
    assert [(p["paymentCode"], "paymentStatus" in p) for p in no_status["orderPayments"]] == [
        ("PC-MOCK-1145", False)]
    # the key is the PAIR: a known order with another ticket answers the default
    other = _order(mock, "VAC-MOCK-1101", "TK-MOCK-9999")
    assert other["orderCode"] == "VAC-MOCK-1100" and _codes(other) == [
        ("PC-MOCK-1100", 1500000, PAID)]


# ── vac-order-read (ams-inc-11-1-aegis T-1) ─────────────────────────────────────────────
def test_vac_order_read_mock_publishes_the_aegis_wire():
    """Like ict-order-read: no annotations / outputSchema on the wire (Higress), outside the
    agentos-mcps contract, served at /mcp/<server>; the one tool takes exactly orderCode +
    ticketCode, both required, and a missing or misspelt argument fails on the mock."""
    import jsonschema

    from tools import mcp_mock

    server, tool = "vac-order-read", "getVaccineOrderByTicket"
    wire = mcp_mock.wire_config(server)
    assert (wire["annotations"], wire["output_schema"], wire["mcp_path"]) == (
        False, False, f"/mcp/{server}")
    assert server not in mcp_mock.contract_server_keys()
    served = {t["name"]: t for t in mcp_mock.wire_tools(server)}
    assert set(served) == {tool, "getVaccineOrderByCode"}  # #2848: the second tool, same server
    schema = served[tool]["inputSchema"]
    args = ["orderCode", "ticketCode"]
    assert (list(schema["properties"]), schema["required"]) == (args, args)
    assert "annotations" not in served[tool] and "outputSchema" not in served[tool]
    good = {"orderCode": "VAC-MOCK-1101", "ticketCode": "TK-MOCK-1101"}
    mcp_mock.validate_arguments(server, tool, good)
    for bad in ({}, {"orderCode": "VAC-MOCK-1101"}, {"ticketCode": "TK-MOCK-1101"},
                {"orderCode": "VAC-MOCK-1101", "ticketcode": "TK-MOCK-1101"}):
        with pytest.raises(jsonschema.ValidationError):
            mcp_mock.validate_arguments(server, tool, bad)


# ── #2858: the pack-sync contract trial of the WHOLE pack (the call CI makes) ─────────────────
def test_the_whole_pack_passes_the_contract_trial_pack_sync_runs(mock):
    """``pack_sync._contract_trial`` = ``trial_library_pack`` over every entry. #2858: the
    reward-transaction fixture declared ``pattern ^[0-9]{6,32}$`` the stock ``example_value``
    cannot synthesize ⇒ ``ContractTrialError`` ⇒ the pack stayed ``waiting_library`` on CI."""
    pack = load_pack(PACK_ID)
    done = trial_library_pack(None, pack, tenants=["fptshop"], maintainer_sub="m", mock=mock,
                              record=False)
    assert {r["skill_id"] for r in done} == {e["skill_id"] for e in pack["skills"]}


def test_every_fixture_input_is_synthesizable_by_the_stock_trial(mock):
    """The class behind #2858: a tool input whose ``pattern`` no ``PATTERN_CANDIDATES`` entry
    satisfies cannot be trialled, and the library pack that uses it never syncs. Declare such a
    constraint in the ``description`` instead (ict-warranty-read precedent, #2176)."""
    unsynthesizable = []
    for server in mock.server_keys():
        for tool in mock.load_fixture(server)["tools"]:
            try:
                example_value(tool["input_schema"])
            except ContractTrialError as exc:
                unsynthesizable.append(f"{server}.{tool['name']}: {exc}")
    assert not unsynthesizable


# ── getVaccineOrderByCode (#2848: INC-11.1 without «mã phiếu khám») ─────────────────────────────
BY_CODE_SKILL, BY_CODE_TOOL = "mcp_vac_order_read_get_vaccine_order_by_code", "getVaccineOrderByCode"
#: ticket-scoped (CI 2026-12-08, order …0222234: 3885000 by ticket, 0 on for-stc while totalDeposit was 3885000):
#: not part of the by-code answer, so no workflow can read them as the amount paid
TICKET_SCOPED = ("depositedAmount", "remainingAmount")
#: aegis tools.yaml getVaccineOrderByCode response.select (aegis MR !515, feat/vac-order-by-code), restated on purpose
BY_CODE_SELECT = [(k, ty) for k, ty in SELECT if k not in TICKET_SCOPED]


def _by_code_tool() -> dict:
    (found,) = [t for t in _doc()["tools"] if t["name"] == BY_CODE_TOOL]
    return found


def _by_code_entry() -> dict:
    (entry,) = [e for e in load_pack(PACK_ID)["skills"] if e["skill_id"] == BY_CODE_SKILL]
    return entry


def test_by_code_is_the_by_ticket_select_minus_the_two_ticket_scoped_fields():
    """The three-way contract of the second tool: skill outputs == fixture keys == the aegis select, in order, and
    the select is the getVaccineOrderByTicket select WITHOUT depositedAmount / remainingAmount."""
    entry, tool, ticket = _by_code_entry(), _by_code_tool(), _tool()
    outputs = [(o["name"], o["type"]) for o in entry["spec"]["outputs"]]
    props = tool["output_schema"]["properties"]
    assert outputs == BY_CODE_SELECT == [(k, _non_null(v)) for k, v in props.items()]
    assert [k for k in ticket["output_schema"]["properties"] if k not in props] == list(TICKET_SCOPED)
    assert not set(TICKET_SCOPED) & set(props)
    for name, fields in NESTED.items():
        assert [(k, _non_null(v)) for k, v in props[name]["items"]["properties"].items()] == fields, name
    assert tool["output_schema"]["required"] == [] and tool["output_schema"]["additionalProperties"] is False


def test_by_code_is_one_aegis_read_by_order_code_alone():
    e, t = _by_code_entry(), _by_code_tool()
    assert (e["mcp_server"], e["tools"], e["status"], e["version"], e["credential"], e["delegation_level"]) == (
        SERVER, [BY_CODE_TOOL], "published", "1.0.0", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"], t["verified_against"]) == ("read", "L0", "none", None)
    spec = e["spec"]
    assert spec["skill_id"] == BY_CODE_SKILL and spec["provenance"] == {"library_key": f"mcp:{SERVER}.{BY_CODE_TOOL}"}
    assert [(i["name"], i["type"], i["required"]) for i in spec["inputs"]] == [("order_code", "string", True)]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [("order_code", True)]
    (op,) = spec["operations"]
    assert (op["params"]["server"], op["params"]["tool"], op["params"]["arguments"]) == (
        SERVER, BY_CODE_TOOL, {"orderCode": "${order_code}"})
    schema = t["input_schema"]
    assert (list(schema["properties"]), schema["required"], schema["additionalProperties"]) == (
        ["orderCode"], ["orderCode"], False)
    assert t["fixture_by_argument"] == "orderCode"
    # the mission says why the two numbers are missing and where to get them
    assert "depositedAmount" in spec["mission"] and "mcp_vac_order_read_get_vaccine_order_by_ticket" in spec["mission"]
    # the ticket skill is untouched (1.0.0, two arguments, both numbers)
    assert [o["name"] for o in _entry()["spec"]["outputs"] if o["name"] in TICKET_SCOPED] == list(TICKET_SCOPED)


def test_by_code_fixture_has_no_ticket_scoped_field_no_cut_field_and_is_pii_free(mock):
    t = _by_code_tool()
    answers = [a for a in _canned(t) if "$tool_error" not in a]
    assert answers
    for answer in answers:
        assert not set(TICKET_SCOPED) & set(answer)
        jsonschema.validate(contract_view(hub_view(answer), t["output_schema"]), t["output_schema"])
    names = {n.casefold() for n in (*_field_names(t["output_schema"]["properties"]), *_field_names(answers))}
    assert names & CUT_FIELDS == set()
    assert trial(mock, _by_code_entry())


def test_by_code_orders_of_the_golden_and_the_real_shape_of_order_0222234(mock):
    """VAC-MOCK-1101 etc. are the by-ticket orders of the same code minus the two cut fields; VAC-MOCK-1120 has the
    shape of the real order …0222234 (totalDeposit 3885000, two PAID codes of type 1 and 2, no depositedAmount);
    an unknown code is a tool ERROR (403 + OMSAPI:00602), not {}."""
    def by_code(code: str) -> dict:
        out = mock.resolve_output(SERVER, BY_CODE_TOOL, {"orderCode": code})
        return contract_view(hub_view(out), _by_code_tool()["output_schema"])

    ticket_side = {code: _order(mock, code, f"TK-MOCK-{code[-4:]}") for code in
                   ("VAC-MOCK-1101", "VAC-MOCK-1102", "VAC-MOCK-1103", "VAC-MOCK-1104", "VAC-MOCK-1106", "VAC-MOCK-1112")}
    for code, want in ticket_side.items():
        assert by_code(code) == {k: v for k, v in want.items() if k not in TICKET_SCOPED}, code
    real = by_code("VAC-MOCK-1120")
    assert (real["totalDeposit"], real["isCompleted"]) == (3885000, True)
    assert not set(TICKET_SCOPED) & set(real)
    assert [(p["paymentAmount"], p["paymentType"], p["paymentStatus"]) for p in real["orderPayments"]] == [
        (3885000, 1, PAID), (2035000, 2, PAID)]
    assert by_code("VAC-MOCK-9999")["orderCode"] == "VAC-MOCK-1100"  # any other code: the default order
    gone = mock.resolve_output(SERVER, BY_CODE_TOOL, {"orderCode": "VAC-MOCK-1105"})
    assert set(gone) == {"$tool_error"} and "status: 403" in gone["$tool_error"] and "OMSAPI:00602" in gone["$tool_error"]
