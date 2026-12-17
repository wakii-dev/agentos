"""#2231 — the payment-history read of INC-03.1 2.3.1 / INC-03.2 2.2.1 (specs ams-inc-03-1-aegis
R-22 / AD-19 / T-25, ams-inc-03-2-aegis R-18 / AD-13 / T-18; owner 2026-11-17; CI case TADS-67150,
run_8f4c7097716f4da6).

Two faults in a row on one order paid by bank transfer:

1. **Contract type.** The real ``lc-payment-read.getPaymentHistory`` answers
   ``transfers[].isConfirm`` as the NUMBER 0/1; the contract said ``boolean | null``, so the hub's
   output gate refused the WHOLE read ("transfers/0/isConfirm: 0 is not of type 'boolean',
   'null'") and the transfer codes the picture shows were never read. Every confirmed / collected
   flag of the tool (``transfers[].isConfirm``, ``qr[].isPayed``, ``payoo.isPayed``) is now
   ``boolean | integer | null``; the library definition ``@1.1.1`` (a patch: I/O unchanged) is the
   one the workflows pin.
2. **Swallowed failure (G0 inv. 4).** The order whose payment-history read failed was still
   compared with the codes left on the order ⇒ ``txn_missing`` ⇒ ``needs_requester`` ⇒ the
   requester was asked for nothing they did wrong. Now a failed read of an order (the for_each
   ``report[j].status`` failed / degraded, or ``items[j]`` None while the order has a payment
   code) makes that order ``lookup_error`` ⇒ ``order_lookup_error`` ⇒ the ticket's
   ``lookup_error`` stop. Since #2352 (R-3) that stop is a system fault of the run: its note to
   the Monitor (W1-04) is held and the run fails (a "Chạy lỗi" row instead of a comment). Generic
   over the report: no per-order, per-tool or per-error branch.

Offline, no DB: the pack's own expressions run through ``specs.expr_engine`` (as the
``column_derive`` op runs them) and the goldens on the shared fake engine.

Red when reverted: the schema tests (contract types back to ``boolean | null``), the rule tests
(the ``h_failed`` clause of s04i removed), and the two golden tests, each of which expects
exactly ITS new case to fail.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack, pack_v2
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests._w2_inc031_doubles import detail_screen, transfer_screen
from services.tests._w2_inc032_doubles import doubles as _doubles
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _load,
    _steps,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w2-order-payment-investigation.json"
SERVER, TOOL = "lc-payment-read", "getPaymentHistory"
HISTORY_ID = "mcp_lc_payment_read_get_payment_history"
FLAG_TYPE = ["boolean", "integer", "null"]
#: every confirmed / collected flag of getPaymentHistory (path in the output schema)
FLAGS = {"transfers[].isConfirm", "qr[].isPayed", "payoo.isPayed"}
#: the s04i clause that turns a failed history read into lookup_error
H_FAILED = " or map_value('h_failed', x, 0) == 1"
#: the new golden cases, by workflow: (isConfirm 0 ⇒ concluded, history read failed)
CASES = {
    "wf_ams_inc_03_1": ("paid_transfer_is_confirm_number_0",
                        "payment_history_read_failed_is_not_looked_up"),
    "wf_ams_inc_03_2": ("paid_transfer_is_confirm_number_0_voucher_used",
                        "payment_history_read_failed_is_not_looked_up_no_voucher_read"),
}
LC1, PC1 = "99001000000000000000337", "PC-1"   # #2266: 23 digits, the detail image's last 7
HUB_504 = ("McpCallError: lc-payment-read.getPaymentHistory báo lỗi: call failed, status: 504, "
           "response: The upstream server is timing out")


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _contract() -> dict:
    doc = json.loads((ROOT / "tools" / "mcp_mock" / "fixtures" / f"{SERVER}.json")
                     .read_text(encoding="utf-8"))
    (tool,) = [t for t in doc["tools"] if t["name"] == TOOL]
    return tool


def _flags(props: dict, prefix: str = "") -> dict[str, list]:
    """Every isConfirm / isPayed property at any depth → its declared type."""
    out: dict[str, list] = {}
    for name, prop in props.items():
        if name in ("isConfirm", "isPayed"):
            out[prefix + name] = prop["type"]
        if prop.get("properties"):
            out.update(_flags(prop["properties"], f"{prefix}{name}."))
        if (prop.get("items") or {}).get("properties"):
            out.update(_flags(prop["items"]["properties"], f"{prefix}{name}[]."))
    return out


# ── 1. the contract: every flag takes boolean | 0/1 | null ────────────────────

def test_every_confirm_flag_of_the_contract_takes_boolean_integer_or_null():
    flags = _flags(_contract()["output_schema"]["properties"])
    assert set(flags) == FLAGS
    assert all(t == FLAG_TYPE for t in flags.values()), flags


def test_the_real_number_0_answer_passes_the_hub_gate_the_old_type_refused_it(mock):
    from services.runtime.tools.mcp_arg_validate import validate_schema
    from services.runtime.tools.mcp_client_hub import McpCallError

    schema = _contract()["output_schema"]
    answer = mock.resolve_output(SERVER, TOOL, {"paymentCode": "PC-MOCK-0306"})
    (transfer,) = answer["transfers"]
    (qr,) = answer["qr"]
    assert type(transfer["isConfirm"]) is int and transfer["isConfirm"] == 0
    assert type(qr["isPayed"]) is int and qr["isPayed"] == 1
    validate_schema(answer, schema, what="Kết quả trả về")   # the hub's own gate: passes
    old = copy.deepcopy(schema)
    old["properties"]["transfers"]["items"]["properties"]["isConfirm"]["type"] = [
        "boolean", "null"]
    with pytest.raises(McpCallError, match="transfers/0/isConfirm"):   # TADS-67150
        validate_schema(answer, old, what="Kết quả trả về")
    # a boolean flag stays valid (the type is widened, never narrowed)
    validate_schema({**answer, "transfers": [{**transfer, "isConfirm": True}]}, schema,
                    what="Kết quả trả về")


def test_the_mock_holds_the_two_new_records_of_each_workflow(mock):
    for code in ("PC-MOCK-0306", "PC-MOCK-0328"):
        out = mock.resolve_output(SERVER, TOOL, {"paymentCode": code})
        assert [t["isConfirm"] for t in out["transfers"]] == [0], code
        assert out["isPayment"] is True and out["remainingAmount"] == 0, code
        assert sum(t["amount"] for t in out["transfers"]) + sum(
            q["realAmount"] for q in out["qr"]) == out["total"], code
    answers = _contract()["fixture_overrides"]
    for code in ("PC-MOCK-0307", "PC-MOCK-0329"):
        assert "504" in answers[code]["$tool_error"], code


# ── 2. the library: 1.1.1 appended as a patch, the workflows pin it ───────────

def _entry(version: str) -> dict:
    (entry,) = [e for e in load_pack("library-lc")["skills"]
                if (e["skill_id"], e["version"]) == (HISTORY_ID, version)]
    return entry


def test_the_library_appends_1_1_1_as_a_patch_beside_1_1_0():
    from services.runtime.skills.versioning import infer_bump

    old, new = _entry("1.1.0")["spec"], _entry("1.1.1")["spec"]
    assert infer_bump(old, new) == "patch"
    assert new["outputs"] == old["outputs"] and new["inputs"] == old["inputs"]
    assert new["operations"][0]["params"] == old["operations"][0]["params"]
    assert "0/1" in new["mission"] and "0/1" not in old["mission"]
    assert new["operations"][0]["description"] == new["mission"]
    assert {k: v for k, v in _entry("1.1.1").items() if k not in ("version", "spec")} == {
        k: v for k, v in _entry("1.1.0").items() if k not in ("version", "spec")}


def test_every_workflow_reading_the_history_pins_1_1_1_in_the_overlay_and_the_pack():
    pins = {(w["id"], s["id"]): s["skill_ref"]["version"]
            for w in _load(W2)["workflows"] for s in w["definition"]["steps"]
            if (s.get("skill_ref") or {}).get("skill_id") == HISTORY_ID}
    assert pins == {("wf_ams_inc_03_1", "s04a_get_payment_history"): "1.1.1",
                    ("wf_ams_inc_03_2", "s04a_get_payment_history"): "1.1.1",
                    ("wf_ams_inc_11_1", "s02a_get_payment_history"): "1.1.1",
                    ("wf_ams_inc_14_1", "s02a_get_payment_history"): "1.1.1"}
    overlay = _load(W2_OVERLAY)["workflows"]
    for wf, sid in pins:
        assert overlay[wf]["steps"][sid]["skill_ref"] == {
            "skill_id": HISTORY_ID, "version": "1.1.1"}, (wf, sid)


def test_the_versions_and_the_changelog_follow_the_change():
    w2 = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    overlay = _load(W2_OVERLAY)
    want = {"wf_ams_inc_03_1": "2.22.0", "wf_ams_inc_03_2": "2.21.0",  # #3089 B1; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2426 (detail re-read, partial); #2420; #2415; #2367 (code in name); #2383; #2368; #2360; #2354; #2323; #2305; #2304; #2266; #2259
            "wf_ams_inc_11_1": "2.7.0", "wf_ams_inc_14_1": "2.5.0"}  # 14.1 2.5.0: Epic + missing-picture reply (#2171); 14.1 2.4.4: monitor_seen (#3246); 14.1 2.4.0: transfer pictures (#2171); 14.1 2.3.2/2.3.1/2.3.0: Monitor card (#3028); 14.1 2.2.0: ghi chú cho team (#2496); 14.1 2.1.0: one W1-02 hand-off + W1 data gate (#2171 Pha 3); #2367 (code in name); 14.1 2.0.5: voucher_code (#2414); #2259; 14.1: #2239
    assert {wf: w2[wf] for wf in want} == want
    assert {wf: overlay["workflows"][wf]["version"] for wf in want} == want
    assert overlay["pack"]["pack_version"] == _load(W2)["pack_version"] == "0.7.53"  # 0.7.53: SR-23.2 promo log (#2912); 0.7.5: SR-23.2 Monitor SSO (#2523); 0.7.4: INC-06.1 carrier (#2499); 0.7.2: #2489; 0.7.0: + INC-06.1 (#2025); 0.4.1: #2253; 0.5.0: #2219; 0.6.0: #2293
    for path in (W2, W2_OVERLAY):
        assert "#2231 (specs ams-inc-03-1-aegis R-22 + ams-inc-03-2-aegis R-18" in path.read_text(
            encoding="utf-8"), path.name


# ── 3. a failed history read is lookup_error, never a mismatch ────────────────

def _picture(ref: str = "FT-1") -> dict:
    """The transfer picture (it prints the order's own code, #2266 R-25)."""
    return {"order_code": LC1, "amount": "410.000 đ",
            "paid_at": "11:03 07/11/2026", "transaction_ref": ref, "wallet": None}


#: #2266 (R-24 / R-26): the order's detail image — its last 7 digits, the same amount
DETAIL = {"order_number": LC1[-7:], "amount": "410.000 đ"}


def _order(**kw) -> dict:
    """The s03b row of one found, paid order whose own detail keeps no transaction code."""
    return {"orderCode": LC1, "found": 1, "not_found": 0, "error_text": "", "order_status": "x",
            "total_bill": 410000, "created_at": "2026-11-07T11:00:00", "payment_code": PC1,
            "order_is_payment": True, "order_txns": [], "serials": [], "total_voucher": 0, **kw}


def _transfer(**kw) -> dict:
    return {"amount": 410000, "realAmount": 410000, "transferNum": "FT-1",
            "referenceBanking": "DBF-1", "isConfirm": 0, "dateTranfer": "2026-11-07T11:03:00",
            **kw}


def _chain(wf: str, hist, report, *, order: dict | None = None, pay: bool = True,
           steps: dict | None = None) -> dict:
    """s02e → s04b → s04i on ONE ticket order with the pack's own expressions; ``hist`` /
    ``report`` = what s04a's for_each answers (``items`` / ``report``). #2304 (R-30): each
    picture carries its screen text, the kind is read from it. #2305: the kind is the read
    ``doc_type`` (document-image-read R-5)."""
    steps = steps or _steps(W2, wf)
    s02e = _derive(steps["s02e_image_rows"], {
        "read": [{"file": "p0.png", "text": transfer_screen(_picture())},
                 {"file": "d0.png", "text": detail_screen(DETAIL)}],
        "ex": [{"extraction": {"data": {"doc_type": "transfer", **_picture()}}},
               {"extraction": {"data": {"doc_type": "order_detail", **DETAIL}}}],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    pay_items = [{"code": PC1, "orderCode": LC1, "monitor_email": "m@mock.example"}] if pay else []
    s04b = _derive(steps["s04b_match_sides"], {
        "orders": [order or _order()], "hist": hist, "hist_report": report,
        "usable": s02e["usable"], "n_codes": 1, "pay_items": pay_items})
    s04i = _derive(steps["s04i_order_facts"], {
        "orders": s04b["orders_full"], "usable": s02e["usable"], "details": s02e["details"],
        "confirmed_codes": [], "unusable": s02e["unusable"],
        "unusable_count": s02e["unusable_count"], "fetch_failed_count": 0,
        "multi": s04b["multi"], "tolerance": s04b["tolerance"], "monitor": "m@mock.example",
        "use_case": "x", "project": "TADS"})
    return {"s04b": s04b, "fact": s04i["facts"][0]}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_transfer_with_is_confirm_0_is_read_and_matched_by_its_code(wf):
    got = _chain(wf, [{"transfers": [_transfer()]}], [{"index": 0, "status": "succeeded"}])
    assert got["s04b"]["orders_full"][0]["h_failed"] == 0
    fact = got["fact"]
    assert (fact["state"], fact["match_rule"], fact["matched_ref"]) == ("ok", "code", "FT-1")
    assert fact["error_text"] is None


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("hist", "report"), [
    ([None], [{"index": 0, "status": "failed", "error": HUB_504}]),        # TADS-67150 shape
    ([None], None),                                         # items[j] None, no report at all
    (None, None),                                           # the step gave no items list
    ([{"degraded": True, "tool_error": "http"}],                           # a soft read
     [{"index": 0, "status": "degraded", "tool_error": "http"}]),
])
def test_a_failed_history_read_is_lookup_error_never_a_mismatch(wf, hist, report):
    got = _chain(wf, hist, report)
    assert got["s04b"]["orders_full"][0]["h_failed"] == 1
    fact = got["fact"]
    assert (fact["state"], fact["mismatch_field"], fact["match_rule"]) == (
        "lookup_error", None, None)
    assert fact["error_text"].startswith(
        "Chưa tra được lịch sử thanh toán (lc-payment-read.getPaymentHistory) của mã thanh "
        f"toán {PC1}: ")
    assert len(fact["error_text"]) <= 300
    if report and report[0].get("error"):
        assert "504" in fact["error_text"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_order_read_error_wins_over_the_history_one(wf):
    """An order that was itself not read keeps its own error (s03b), unchanged."""
    order = _order(found=0, error_text="order read failed", payment_code="")
    fact = _chain(wf, None, None, order=order, pay=False)["fact"]
    assert (fact["state"], fact["error_text"]) == ("lookup_error", "order read failed")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_order_without_a_payment_code_is_not_a_failed_read(wf):
    """No payment code ⇒ s04a never reads that order: nothing failed, the order's own codes
    decide as before (no false lookup_error)."""
    order = _order(payment_code="", order_txns=[{"code": "FT-1", "amounts": [410000]}])
    got = _chain(wf, [], [], order=order, pay=False)
    assert got["s04b"]["orders_full"][0]["h_failed"] == 0
    assert (got["fact"]["state"], got["fact"]["matched_ref"]) == ("ok", "FT-1")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_lookup_error_is_red_when_the_rule_is_removed(wf):
    steps = copy.deepcopy(_steps(W2, wf))
    facts = next(d for d in steps["s04i_order_facts"]["params"]["derivations"]
                 if d["as"] == "facts")
    assert H_FAILED in facts["expr"]
    facts["expr"] = facts["expr"].replace(H_FAILED, "")
    failed = [{"index": 0, "status": "failed", "error": HUB_504}]
    # #2252 (amount rule): with the clause gone the failed read is swallowed even worse — the
    # picture's 410.000 đ equals the order's total, so the order silently reads as matched
    assert _chain(wf, [None], failed, steps=steps)["fact"]["state"] == "ok"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_rule_is_wired_the_same_in_the_overlay_and_the_finished_pack(wf):
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, wf)
        (row,) = steps["s04b_match_sides"]["inputs"]["rows"]
        assert row["hist_report"] == "${s04a_get_payment_history.report?}", path.name
        sides = {d["as"]: d["expr"] for d in steps["s04b_match_sides"]["params"]["derivations"]}
        assert "'h_failed': hf" in sides["orders_full"], path.name
        assert "['failed', 'degraded']" in sides["orders_full"], path.name
        facts = next(d["expr"] for d in steps["s04i_order_facts"]["params"]["derivations"]
                     if d["as"] == "facts")
        assert "'lookup_error' if x['found'] == 0" + H_FAILED + " else" in facts, path.name
    overlay = _load(W2_OVERLAY)["workflows"][wf]["steps"]
    finished = _steps(W2, wf)
    for sid in ("s04a_get_payment_history", "s04b_match_sides", "s04i_order_facts"):
        for part in ("params", "inputs"):
            for key, value in (overlay[sid].get(part) or {}).items():
                assert finished[sid][part][key] == value, (wf, sid, part, key)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_order_lookup_error_rule_concludes_the_ticket_for_the_monitor(wf):
    """lookup_error is an existing order state: order_lookup_error ⇒ ticket lookup_error ⇒ a
    stop for the Monitor (s06f stop_ids), never needs_requester."""
    steps = _steps(W2, wf)
    rules = {r["id"]: r for r in steps["s06a_detect"]["params"]["rules"]}
    assert [(c["column"], c["value"]) for c in rules["order_lookup_error"]["conditions"]] == [
        ("state", "lookup_error")]
    lookup = next(d["expr"] for d in steps["s06b_ticket_facts"]["params"]["derivations"]
                  if d["as"] == "n_lookup")
    assert "'order_lookup_error'" in lookup
    stops = next(d["expr"] for d in steps["s06f_ticket_text"]["params"]["derivations"]
                 if d["as"] == "stop_ids")
    assert "'lookup_error'" in stops


# ── 4. the goldens ────────────────────────────────────────────────────────────

def _cases(wf: str) -> dict[str, dict]:
    rows = (GOLDEN / f"{wf}.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_has_the_two_new_cases(wf):
    paid_id, failed_id = CASES[wf]
    cases = _cases(wf)
    paid = cases[paid_id]["expect"]["decisions"]
    assert paid["outputs.s06a_detect.decisions.0.state"] == "ok"
    assert paid["outputs.s04a_get_payment_history.failed"] == 0
    assert paid["outputs.s06i_handoff.target_workflow"] == "wf_ams_w1_02"
    failed = cases[failed_id]["expect"]["decisions"]
    assert failed["outputs.s06a_detect.decisions.0.state"] == "lookup_error"
    assert failed["outputs.s06a_detect.decisions.0.check_id"] == "order_lookup_error"
    assert failed["outputs.s06c_ticket_decision.decisions.0.check_id"] == "lookup_error"
    assert failed["outputs.s06f_ticket_text.rows_derived.0.stop_to_monitor"] == 1
    # #2352 (approvals-rejected-block-failed-runs R-3): the history read failed on a system fault
    # (504) ⇒ the hand-off of the Monitor's note to W1-04 is held, the run fails (no comment)
    assert failed["outputs.s06j_handoff.target_workflow"] == {"$present": False}
    # #2489: no W1-04 hand-off for a stop any more ⇒ nothing to hold; the run degrades and its
    # system fault still opens a «Lỗi hệ thống» row (auto_run_failure: faults win over review)
    assert failed["steps.s06j_handoff.status"] == "skipped"
    assert failed["run.status"] == "degraded"


def _run(tmp_path, monkeypatch, wf: str, pack: dict) -> set[str]:
    tenant = pack_v2.workflow_scope(pack, wf)[0]
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path,
                                 compile_workflows(pack, tenant), tenant=tenant,
                                 **_doubles(monkeypatch, wf))
    failed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert (code == 0) == (not failed)
    return failed


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_is_red_when_the_failure_is_swallowed_again(tmp_path, monkeypatch, wf):
    pack = load_pack_file(PACK_FILE)
    step = next(s for w in pack["workflows"] if w["id"] == wf
                for s in w["definition"]["steps"] if s["id"] == "s04i_order_facts")
    facts = next(d for d in step["params"]["derivations"] if d["as"] == "facts")
    facts["expr"] = facts["expr"].replace(H_FAILED, "")
    assert _run(tmp_path, monkeypatch, wf, pack) == {CASES[wf][1]}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_is_red_when_is_confirm_is_boolean_only_again(tmp_path, monkeypatch, mock, wf):
    original = mock.load_fixture

    def boolean_only(server_key: str) -> dict:
        doc = original(server_key)
        if server_key == SERVER:
            (tool,) = [t for t in doc["tools"] if t["name"] == TOOL]
            item = tool["output_schema"]["properties"]["transfers"]["items"]
            item["properties"]["isConfirm"]["type"] = ["boolean", "null"]
        return doc

    monkeypatch.setattr(mock, "load_fixture", boolean_only)
    assert _run(tmp_path, monkeypatch, wf, load_pack_file(PACK_FILE)) == {CASES[wf][0]}
