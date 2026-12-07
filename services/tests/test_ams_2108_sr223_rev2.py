"""#2108 (spec ams-sr-22-3-aegis bản sửa 2) — wf_ams_sr_22_3 1.2.0, offline (fake engine, no DB).

* R-10 / AD-12 — the e-invoice buyer is read (lc-rsa-order-invoice-buyer-read, the Monitor's SSO
  like the two other reads); its failure degrades the run (AD-11), never a conclusion; the
  invoice state is never inferred from the buyer answer.
* R-11 — the evidence image is a 2-column form "Trường | Giá trị" in the RSA popup order, then
  the invoice rows and the order rows; an empty cell is "—"; unmasked (B).
* R-12 — order_not_completed / einvoice_not_read are Bước 8 (no PL row, like missing_info).
* R-13 — step labels from ``ams_order_employee_steps``; NV hoàn tất = the step-2 employee (the
  latest step-2 row); completion time = timeline status 4, else the step-2 time labelled
  "xác nhận thu tiền lúc …"; a missing step 2 never makes the order incomplete.
* R-14 — no buyer value ever reaches ``ticket_note`` (W1-02 hands it to a model).
* #2116 (1.2.2, B: "Sử dụng giờ VN") — RSA times carry no offset and are already Vietnam time
  (Log Center CI 2026-11-15) ⇒ shown as is, labelled "giờ VN", never shifted, never " UTC"; an
  offset-0 or other-offset time is shown raw with its offset (no expression primitive converts
  a nested ISO text — ``coerce_scalar`` refuses text, ``dt_of`` takes literals).

Every rule is pack data (P1.2). Red when reverted: each test below.
"""
from __future__ import annotations

import asyncio
import json
import tempfile
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
W2 = ROOT / "services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_sr_22_3.jsonl"
BUYER_FIXTURE = ROOT / "tools/mcp_mock/fixtures/lc-rsa-order-invoice-buyer-read.json"
WF, BUYER = "wf_ams_sr_22_3", "lc-rsa-order-invoice-buyer-read"
NOTE = "outputs.s03d_ticket_text.rows_derived.0.ticket_note"
POPUP = ["Mã nhận hóa đơn", "Mã KH xuất HĐ", "Mã số thuế", "Số hóa đơn đỏ", "Kí hiệu hóa đơn",
         "Mẫu hóa đơn", "Tên người mua hàng", "Tên đơn vị mua hàng", "Số điện thoại", "Email",
         "Hình thức thanh toán", "Số PO/Hợp đồng", "Mã đơn vị quan hệ ngân sách",
         "Căn cước công dân", "Số hộ chiếu", "Địa chỉ"]
INVOICE_ROWS = ["Ngày hóa đơn", "Loại hóa đơn", "Hình thức hóa đơn", "Trạng thái hóa đơn",
                "Trạng thái CQT", "Tính chất hóa đơn", "Ghi chú hóa đơn"]
ORDER_ROWS = ["Số đơn", "Trạng thái đơn", "Giờ tạo đơn (giờ VN)", "NV tạo đơn",
              "Giờ hoàn tất (giờ VN)", "NV hoàn tất (xác nhận thu tiền)",
              "Người theo bước (giờ VN)"]  # "(giờ VN)": #2116


def _pack() -> dict:
    return json.loads(W2.read_text("utf-8"))


def _steps() -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _table(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


@lru_cache(maxsize=1)
def _views() -> dict[str, dict]:
    from services.runtime.ai.eval.workflow_golden_data import build_view
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    out = Path(tempfile.mkdtemp())
    run_golden(GOLDEN, out, compile_workflows(  # the R-8 gate itself: test_s3_w2_golden
        load_pack_file(W2.name), "long_chau"), tenant="long_chau")
    return {(r.get("case_id") or r.get("id")): build_view(r) for r in map(
        json.loads, (out / "results.jsonl").read_text("utf-8").splitlines())}


def _value(case: str, path: str):
    from services.runtime.ai.eval.workflow_golden_data import resolve_view

    found, value = resolve_view(_views()[case], path)
    return value if found else None


def _form(case: str) -> dict[str, str]:
    return {r["Trường"]: r["Giá trị"] for r in _value(case, "outputs.s03c_evidence.report.frame")}


# ── R-12 ─────────────────────────────────────────────────────────────────────────────────

def test_r12_only_a_complete_order_with_an_official_invoice_goes_to_a_pl():
    table = _table("ams_w2_conclusions")
    assert table["version"] == "1.50.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.17.0: + SR-22.1 order_read (#2132); 1.16.0: + SR-22.2 (#2090); 1.15.0: + SR-23.1 order_read (#2126); 1.10.0 = INC-15.2 (#2055); 1.11.0 SR-22.3 R-12; 1.12.0 + SR-23.3 (#2085); 1.13.0: + einvoice_not_compared, einvoice_issued_unchecked (review F-3 / F-4); 1.14.0: INC-21.1 not_in_boom_data / price_not_positive → PL Data, no team (#2120)
    assert {r["conclusion"]: r["pl"] for r in table["rows"] if r["use_case"] == "SR-22.3"} == {
        "einvoice_issued": "PL1.1", "mismatch_found": "PL1.1"}
    rules = {r["id"]: r["reason"] for r in _steps()["s03a_detect"]["params"]["rules"]}
    bước8 = {k for k, v in rules.items() if v.startswith("Bước 8:")}
    assert bước8 == {"missing_info", "order_not_found", "order_not_completed", "einvoice_not_read"}
    # the rule reads no invoice fact, so its words claim none (AD-11; review pass 4)
    assert "hoá đơn" not in rules["order_not_completed"]
    for case, check in (("c_order_not_completed", "order_not_completed"),
                        ("e_einvoice_not_read_reduced", "einvoice_not_read"),
                        ("f_einvoice_not_read_preview", "einvoice_not_read")):
        assert _value(case, "outputs.s03a_detect.decisions.0.check_id") == check
        assert _value(case, "outputs.s03d_ticket_text.rows_derived.0.handoff_pl") is None
        assert _value(case, "outputs.s03e_handoff.target_workflow") == "wf_ams_w1_02"
        # #2451: #2434 (67c0d141) — the note carries no «Kết luận …» line any more
        assert "Kết luận" not in _value(case, NOTE)
    for case in ("d_einvoice_issued", "g_mismatch_found", "q_no_step2_still_bước5"):
        assert _value(case, "outputs.s03d_ticket_text.rows_derived.0.handoff_pl") == "PL1.1"


# ── R-13 ─────────────────────────────────────────────────────────────────────────────────

def _order_facts(employees: list, done_at: str | None, created: str = "2026-11-02T02:05:00",
                 commit: str = "2026-11-02T09:59:00") -> dict:
    """s01b's derivations through the real derive_column op on one synthetic order."""
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    row = {"order_code": "9" * 23, "lookup": [{"order_code": "9" * 23}], "monitor_email": "m",
           "found_code": "9" * 23, "status": 4, "status_name": "Completed",
           "created": created, "commit": commit,
           "timeline": [{"status": 4, "originTime": done_at}], "created_by": "NV-A",
           "employees": employees, "steps": _table("ams_order_employee_steps")["rows"],
           "item_status": "succeeded", "item_reason": None, "item_code": None, "source": "s"}
    out = asyncio.run(derive_column.execute(_steps()["s01b_order_facts"]["params"],
                                            pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def _emp(code: str, step: int, at: str) -> dict:
    return {"employeeCode": code, "step": step, "createdDate": at}


def test_r13_step_labels_are_table_data_and_an_unknown_step_says_its_number():
    table = _table("ams_order_employee_steps")
    assert {r["step"]: r["label"] for r in table["rows"]} == {
        1: "tạo đơn", 2: "xác nhận thu tiền", 3: "đảm trách", 4: "huỷ đơn",
        5: "thanh toán online thành công", 6: "soạn hàng", 7: "người hưởng doanh thu",
        8: "xem chi tiết đơn", 11: "cập nhật ngày dự sinh"}
    assert _value("o_step_labels_latest_step2_completer",
                  "outputs.s01b_order_facts.rows_derived.0.people_text") == (
        "tạo đơn: NV-MOCK-2201 lúc 02/11/2026 02:05; xác nhận thu tiền: NV-MOCK-2210 lúc "
        "02/11/2026 02:20; soạn hàng: NV-MOCK-2213 lúc 02/11/2026 02:30; xác nhận thu "
        "tiền: NV-MOCK-2211 lúc 02/11/2026 02:40; bước 99: NV-MOCK-2214 lúc 02/11/2026 02:50")


def test_r13_completer_is_the_latest_step_2_and_the_time_falls_back_to_it_labelled():
    two = [_emp("NV-1", 1, "2026-11-02T02:05:00"), _emp("NV-LATE", 2, "2026-11-02T02:40:00"),
           _emp("NV-EARLY", 2, "2026-11-02T02:20:00")]
    facts = _order_facts(two, "2026-11-02T03:00:00")
    assert (facts["completer_code"], facts["completed_text"]) == ("NV-LATE", "02/11/2026 03:00")
    facts = _order_facts(two, None)  # no status-4 time ⇒ the step-2 time, labelled
    assert facts["completed_text"] == "xác nhận thu tiền lúc 02/11/2026 02:40"
    facts = _order_facts([_emp("NV-1", 1, "2026-11-02T02:05:00")], None)
    assert (facts["completer_code"], facts["completed"]) == ("", 1)  # no step 2: still complete
    assert facts["completed_text"] == "hệ thống không trả giờ hoàn tất"  # never commitTime (09:59)
    assert _value("p_completion_time_from_step2",
                  "outputs.s01b_order_facts.rows_derived.0.completed_text") == \
        "xác nhận thu tiền lúc 2026-11-02T02:45:00Z"  # …2211 keeps Z: raw (#2116)
    assert _value("q_no_step2_still_bước5", "outputs.s03a_detect.decisions.0.check_id") == \
        "einvoice_issued"


# ── R-14 ─────────────────────────────────────────────────────────────────────────────────

def _buyer_values() -> set[str]:
    tool = json.loads(BUYER_FIXTURE.read_text("utf-8"))["tools"][0]
    answers = [*tool["fixture_overrides"].values(), tool["fixtures"]["default"]]
    return {str(v) for a in answers for k, v in a.items()
            if k not in ("orderCode", "$tool_error") and v not in (None, "")}


def test_r14_no_buyer_value_of_the_fixture_reaches_any_ticket_note():
    values = _buyer_values()
    assert len(values) > 40 and "MST-MOCK-2201" in values and "090****201" in values
    notes = {c: _value(c, NOTE) for c in _views()}
    assert sum(1 for n in notes.values() if n) >= 15
    for case, note in notes.items():
        leaked = sorted(v for v in values if v in (note or ""))
        assert not leaked, (case, leaked)
    assert "Thông tin người mua: xem ảnh bằng chứng." in notes["d_einvoice_issued"]
    # …and the form of that very case does carry them (R-11): the values are real, not absent
    assert {"MST-MOCK-2201", "Công ty Mẫu Hai Hai Không Một"} <= set(_form("d_einvoice_issued").values())


# ── R-11 ─────────────────────────────────────────────────────────────────────────────────

def test_r11_the_form_follows_the_rsa_popup_order_then_invoice_then_order_rows():
    expr = next(d["expr"] for d in _steps()["s02e_buyer_facts"]["params"]["derivations"]
                if d["as"] == "form")
    labels = POPUP + INVOICE_ROWS + ORDER_ROWS
    positions = [expr.index(f"['{label}', ") for label in labels]
    assert positions == sorted(positions)
    assert _steps()["s03c_evidence"]["params"] == {"columns": ["Trường", "Giá trị"]}
    frame = _value("d_einvoice_issued", "outputs.s03c_evidence.report.frame")
    assert [r["Trường"] for r in frame] == labels
    company = _form("d_einvoice_issued")
    assert (company["Tên người mua hàng"], company["Tên đơn vị mua hàng"]) == (
        "Khách Mẫu Hai Hai Không Một", "Công ty Mẫu Hai Hai Không Một")
    assert company["Mã nhận hóa đơn"] == "MOCK2201ABC" and company["Số đơn"].endswith("2201")
    # "", null and absent are all "—" (…2202 "", …2203 null, …2204 absent)
    for case, field in (("e_einvoice_not_read_reduced", "Số PO/Hợp đồng"),
                        ("f_einvoice_not_read_preview", "Số hộ chiếu"),
                        ("j_buyer_and_who_asked", "Số điện thoại")):
        assert _form(case)[field] == "—", (case, field)
    person = _form("e_einvoice_not_read_reduced")
    assert person["Tên người mua hàng"] == person["Tên đơn vị mua hàng"]


# ── R-10 ─────────────────────────────────────────────────────────────────────────────────

def test_r10_the_buyer_is_read_as_the_monitor_and_its_failure_concludes_nothing():
    pack, steps = _pack(), _steps()
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == BUYER)
    assert (server["transport"], server["token_strategy"], server["allow_tools"]) == (
        "aegis", "user", ["getOrderInvoiceBuyer"])
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    assert wf["definition"]["mcp_server_strategies"][BUYER] == "item_actor_sso"
    read = steps["s02d_get_order_invoice_buyer"]
    assert read["skill_ref"] == {"skill_id": "mcp_lc_rsa_order_invoice_buyer_read_get_order_"
                                             "invoice_buyer", "version": "1.0.0"}
    assert (read["for_each"]["actor_from"], read["for_each"]["on_item_error"]) == (
        "${buyer.monitor_email}", "continue")
    view = _views()["n_buyer_read_403_degrades"]
    assert _value("n_buyer_read_403_degrades", "run.status") == "degraded"
    assert _value("n_buyer_read_403_degrades", "run.error").startswith(
        "Chưa đọc được thông tin người mua trên hoá đơn điện tử của đơn 99001")
    for path in ("outputs.s03a_detect.decisions.0.check_id", "outputs.s03e_handoff",
                 "outputs.s03c_evidence.report"):
        assert _value("n_buyer_read_403_degrades", path) is None, path
    assert (view.get("calls") or {}).get(f"{BUYER}.getOrderInvoiceBuyer") == 1
    for case in ("b_order_not_found", "k_order_read_504", "i_no_monitor", "a_missing_info"):
        assert not (_views()[case].get("calls") or {}).get(f"{BUYER}.getOrderInvoiceBuyer"), case


def test_r10_the_invoice_state_is_never_inferred_from_the_buyer_answer():
    users = [sid for sid, s in _steps().items()
             if "s02d_get_order_invoice_buyer" in json.dumps({**s, "id": ""})]
    assert users == ["s02e_buyer_facts"]
    for sid in ("s02b_invoice_facts", "s02c_check_table", "s03a_detect"):
        assert "s02e_buyer_facts.rows_derived.0.form" not in json.dumps(_steps()[sid]), sid


# ── #2116 giờ VN ─────────────────────────────────────────────────────────────────────────

def _texts(facts: dict) -> tuple:
    return (facts["created_text"], facts["commit_text"], facts["completed_text"],
            facts["people_text"])


def test_2116_no_expression_or_output_of_sr223_says_utc():
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    assert "UTC" not in json.dumps(wf, ensure_ascii=False)
    for case in _views():
        for path in (NOTE, "outputs.s03c_evidence.report.frame",
                     "outputs.s01b_order_facts.rows_derived.0"):
            assert "UTC" not in json.dumps(_value(case, path), ensure_ascii=False), (case, path)


def test_2116_an_offset_less_rsa_time_is_vietnam_time_shown_unchanged():
    """The real RSA shapes (fractions of 2, 3 and 7 digits, no offset): never +7 h."""
    emps = [_emp("NV-1", 1, "2026-11-13T23:58:10.12"), _emp("NV-2", 2, "2026-11-13T10:05:23")]
    facts = _order_facts(emps, "2026-11-14T00:30:00.1234567", created="2026-11-13T23:58:10.123",
                         commit="2026-11-13T23:59:00+07:00")
    assert _texts(facts) == (
        "13/11/2026 23:58", "13/11/2026 23:59", "14/11/2026 00:30",
        "tạo đơn: NV-1 lúc 13/11/2026 23:58; xác nhận thu tiền: NV-2 lúc 13/11/2026 10:05")
    assert _order_facts(emps, None)["completed_text"] == "xác nhận thu tiền lúc 13/11/2026 10:05"
    assert _value("d_einvoice_issued", NOTE).count("trên RSA (giờ VN): ") == 1
    assert "tạo lúc 02/11/2026 02:05 (mã NV tạo" in _value("d_einvoice_issued", NOTE)
    form = _form("d_einvoice_issued")
    assert (form["Giờ tạo đơn (giờ VN)"], form["Giờ hoàn tất (giờ VN)"]) == (
        "02/11/2026 02:05", "02/11/2026 03:00")


def test_2116_an_offset_0_or_other_offset_time_is_shown_raw_never_shifted_silently():
    emps = [_emp("NV-1", 1, "2026-11-13T16:58:10.123+00:00")]
    facts = _order_facts(emps, "2026-11-13T17:30:00+08:00", created="2026-11-13T16:58:10Z",
                         commit="hôm qua")
    assert _texts(facts) == ("2026-11-13T16:58:10Z", "hôm qua", "2026-11-13T17:30:00+08:00",
                             "tạo đơn: NV-1 lúc 2026-11-13T16:58:10.123+00:00")
    # …2211 is the mock's one 'Z' order: raw on the image and in the note
    form = _form("p_completion_time_from_step2")
    assert form["Giờ tạo đơn (giờ VN)"] == "2026-11-02T02:05:00Z"
    assert "giờ chốt đơn 2026-11-02T02:10:00Z" in _value("p_completion_time_from_step2", NOTE)
