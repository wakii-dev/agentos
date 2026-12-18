"""SR-22.1 multi-order support (1..10 orders, dedup, >10 cap + skip note, mixed Step 8, comment/edit sync)."""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1_PACK = PACKS / "ams-w1-ticket-coordination.json"
W2_PACK = PACKS / "ams-w2-order-payment-investigation.json"
SR221_FRAG = PACKS / "authoring/fragments/wf_ams_sr_22_1.json"

CODE_A = "80006342071796895587485"
CODE_B = "80006342071796895587486"
CODE_C = "80006342071796895587487"
CODE_X = "80006342071796895587499"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sr221_step(step_id: str) -> dict:
    wf = _load(SR221_FRAG)["workflow"]
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


def _w101_step(step_id: str) -> dict:
    pack = _load(W1_PACK)
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


def _run_derivs(step: dict, row: dict) -> dict:
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _s00b(summary: str, description: str, comments: list[dict] | None = None,
          excluded_indexes: str = "", order_code: str = "") -> dict:
    text = f"{summary}\n{description}"
    row = {
        "monitor_email": "ngannn@frt.vn",
        "order_code": order_code,
        "text": text,
        "key": text.lower(),
        "summary": summary,
        "description": description,
        "comments": comments or [],
        "excluded_indexes": excluded_indexes,
        "ticket_error": "",
        "req_rules": [],
        "req_present": [],
        "goal": "",
    }
    return _run_derivs(_sr221_step("s00b_ticket_facts"), row)


def _s01b(codes: list[str], hist: list[dict | None], report: list[dict]) -> dict:
    first_h = (hist[0] if hist else None) or {}
    first_r = (report[0] if report else None) or {}
    row = {
        "commit": first_h.get("commitTime"),
        "created": first_h.get("createdDate"),
        "created_by": first_h.get("createdBy"),
        "employees": first_h.get("employees"),
        "found_code": first_h.get("orderCode"),
        "item_code": first_r.get("code"),
        "item_reason": first_r.get("reason"),
        "item_status": first_r.get("status"),
        "lookup": [{"order_code": c, "monitor_email": "ngannn@frt.vn"} for c in codes],
        "monitor_email": "ngannn@frt.vn",
        "order_code": codes[0] if codes else "",
        "source": "mock",
        "status": first_h.get("orderStatus"),
        "status_name": first_h.get("orderStatusName"),
        "status_vi": {"Completed": "Hoàn tất", "Cancelled": "Đơn hủy"},
        "steps": [{"step": 1, "label": "tạo đơn"}, {"step": 2, "label": "xác nhận thu tiền"}],
        "timeline": first_h.get("timeline"),
        "modified": first_h.get("modifiedDate"),
        "modified_by": first_h.get("modifiedBy"),
        "payment": first_h.get("payment"),
        "delivery_target": None,
        "codes": codes,
        "hist": hist,
        "report": report,
    }
    return _run_derivs(_sr221_step("s01b_order_facts"), row)


def _s03d(check_id: str, order_codes: list[str], not_found_text: str = "", n_skipped: int = 0) -> dict:
    row = {
        "issue_key": "TADS-69001",
        "issue_type": "Support Request",
        "order_code": order_codes[0] if order_codes else "",
        "order_codes_text": ", ".join(order_codes),
        "n_skipped": n_skipped,
        "not_found_text": not_found_text,
        "code_valid": 1 if order_codes else 0,
        "ticket_unread": 0,
        "ticket_unread_text": "",
        "missing": [],
        "order_found": 1 if check_id == "order_read" else 0,
        "order_sentence": "",
        "people_text": "",
        "asked_text": "",
        "modified_sentence": "",
        "log_note": "",
        "pl_row": "PL1.1" if check_id == "order_read" else "",
        "assignee_row": "",
        "assignee_username": "TrungTM7" if check_id == "order_read" else "",
        "team_row": "rsa_offline" if check_id == "order_read" else "",
        "monitor": "90005",
        "reason": "ok",
        "check_id": check_id,
        "asked_raw": "baobtg",
        "time_text": "",
        "goal_text": "kiểm tra log user",
        "reporter_name": "baobtg",
        "order_mismatch": 0,
        "summary_order_codes": [],
        "desc_order_codes": order_codes,
    }
    return _run_derivs(_sr221_step("s03d_ticket_text"), row)


def test_duplicate_order_codes_on_description_are_deduped():
    got = _s00b(
        summary="[AI TEST] SR-22.1 Check log thao tác của user trên đơn Long Châu user 66096",
        description=f"Mã đơn {CODE_A}, {CODE_A}\nNhờ anh/ chị kiểm tra log user nào đã thu tiền",
    )
    assert got["order_mismatch"] == 0
    assert got["order_codes"] == [CODE_A]
    assert got["n_orders"] == 1
    assert got["n_skipped"] == 0


def test_summary_subset_of_multi_order_description_has_no_mismatch_and_foreign_code_mismatches():
    ok = _s00b(summary=f"Check đơn {CODE_A}", description=f"Mã đơn: {CODE_A}, {CODE_B}")
    assert ok["order_mismatch"] == 0
    assert ok["order_codes"] == [CODE_A, CODE_B]
    assert len(ok["lookup"]) == 2

    bad = _s00b(summary=f"Check đơn {CODE_X}", description=f"Mã đơn: {CODE_A}, {CODE_B}")
    assert bad["order_mismatch"] == 1
    assert bad["order_codes"] == []
    assert bad["lookup"] == []


def test_comment_replacement_after_bot_not_found_drops_old_bad_code_without_loop():
    comments = [
        {"body": f"Dear [~baobtg] check thấy đơn hàng {CODE_B} không tồn tại, nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em"},
        {"body": f"Mình gửi lại mã đúng: {CODE_C}"},
    ]
    got = _s00b(
        summary="SR-22.1 check log nhiều đơn",
        description=f"Mã đơn: {CODE_A}, {CODE_B}",
        comments=comments,
        excluded_indexes="0",
    )
    assert got["order_codes"] == [CODE_A, CODE_C]
    assert CODE_B not in got["order_codes"]


def test_edit_description_without_new_comment_uses_updated_description():
    comments = [
        {"body": f"Dear [~baobtg] check thấy đơn hàng {CODE_B} không tồn tại, nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em"},
    ]
    got = _s00b(
        summary="SR-22.1 check log nhiều đơn",
        description=f"Mã đơn: {CODE_A}, {CODE_C}",
        comments=comments,
        excluded_indexes="0",
    )
    assert got["order_codes"] == [CODE_A, CODE_C]


def test_over_10_orders_processes_first_10_and_notes_skipped_count():
    codes = [f"800063420717968955874{i:02d}" for i in range(12)]
    got = _s00b(summary="SR-22.1", description="Danh sách đơn: " + ", ".join(codes))
    assert got["order_codes"] == codes[:10]
    assert got["n_orders"] == 10
    assert got["n_skipped"] == 2
    assert len(got["lookup"]) == 10

    step5 = _s03d("order_read", got["order_codes"], n_skipped=got["n_skipped"])
    assert "chỉ xử lý 10 đơn đầu, bỏ qua 2 đơn vượt giới hạn" in step5["step5_note"]

    step8 = _s03d("order_not_found", got["order_codes"], not_found_text=codes[1], n_skipped=got["n_skipped"])
    assert f"check thấy đơn hàng {codes[1]} không tồn tại" in step8["handoff_reply_text"]
    assert "chỉ xử lý 10 đơn đầu, bỏ qua 2 đơn vượt giới hạn" in step8["handoff_reply_text"]


def test_mixed_found_and_not_found_stops_at_step8_listing_only_missing_orders():
    hist = [
        {"orderCode": CODE_A, "orderStatusName": "Completed", "employees": []},
        {},
    ]
    report = [
        {"status": "succeeded"},
        {"status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"},
    ]
    facts = _s01b([CODE_A, CODE_B], hist, report)
    assert facts["lookup_failed"] == 0
    assert facts["order_found"] == 0
    assert facts["not_found_codes"] == [CODE_B]
    assert facts["not_found_text"] == CODE_B

    text = _s03d("order_not_found", [CODE_A, CODE_B], not_found_text=facts["not_found_text"])
    assert text["handoff_reply_only"] is True
    assert text["handoff_reply_text"] == f"Dear [~baobtg] check thấy đơn hàng {CODE_B} không tồn tại, nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em"


def test_all_multi_orders_found_builds_prefixed_people_rows_and_step5_note():
    hist = [
        {"orderCode": CODE_A, "orderStatusName": "Completed",
         "employees": [{"step": 1, "employeeCode": "NV01", "createdDate": "2026-12-10T08:00:00"}]},
        {"orderCode": CODE_B, "orderStatusName": "Completed",
         "employees": [{"step": 2, "employeeCode": "NV02", "createdDate": "2026-12-10T09:00:00"}]},
    ]
    report = [{"status": "succeeded"}, {"status": "succeeded"}]
    facts = _s01b([CODE_A, CODE_B], hist, report)
    assert facts["lookup_failed"] == 0
    assert facts["order_found"] == 1
    assert facts["not_found_codes"] == []
    assert [r["step_label"] for r in facts["people_rows"]] == [
        f"{CODE_A} · tạo đơn",
        f"{CODE_B} · xác nhận thu tiền",
    ]

    text = _s03d("order_read", [CODE_A, CODE_B])
    assert f"Mã đơn hàng: {CODE_A}, {CODE_B}" in text["step5_note"]
    assert text["issue_type_to"] == "Support Request"


def test_multi_order_timeout_degrades_instead_of_reporting_not_found():
    hist = [{"orderCode": CODE_A, "orderStatusName": "Completed", "employees": []}, None]
    report = [{"status": "succeeded"}, {"status": "failed", "reason": "timeout", "code": "upstream_timeout"}]
    facts = _s01b([CODE_A, CODE_B], hist, report)
    assert facts["lookup_failed"] == 1
    assert facts["order_found"] == 0
    assert facts["failure_text"] == "hết thời gian chờ"


def test_w1_01_accepts_multi_order_sr221_and_checks_subset_mismatch():
    s03r = _w101_step("s03r_required_values")
    tbl = next(t for t in _load(W1_PACK)["tables"] if t["name"] == "ams_required_fields")
    rules = [r for r in tbl["rows"] if r.get("use_case") == "SR-22.1"]

    def _eval(summary: str, desc: str) -> dict:
        raw = f"{summary}\n{desc}"
        row = {
            "use_case": "SR-22.1",
            "rules": rules,
            "ticket_raw": raw,
            "text": raw,
            "summary": summary,
            "description": desc,
            "comments": [],
            "excluded_indexes": "",
            "provided": {},
            "initial_present": [1, 1, 0, 1],
            "present": [1, 1, 0, 1],
            "template_words": [],
        }
        # Evaluate only up to sr221_order_code and order_mismatch
        col = dict(row)
        for d in s03r["params"]["derivations"]:
            if d["as"] in ("parse_description",):
                break
            col[d["as"]] = evaluate(d["expr"], {"col": col})
        return col

    ok = _eval(f"Check đơn {CODE_A}", f"Mã đơn {CODE_A}, {CODE_B}\nNhờ kiểm tra log")
    assert ok["order_mismatch"] == 0
    assert ok["sr221_order_code"] == CODE_A
    assert ok["values"]["order_code"] == CODE_A

    bad = _eval(f"Check đơn {CODE_X}", f"Mã đơn {CODE_A}, {CODE_B}\nNhờ kiểm tra log")
    assert bad["order_mismatch"] == 1
    assert bad["sr221_order_code"] == ""


def test_multi_order_evidence_header_lists_every_order_separately():
    hist = [
        {
            "orderCode": CODE_A,
            "orderStatusName": "Cancelled",
            "createdDate": "2026-12-10T16:39:00",
            "createdBy": "05895",
            "modifiedDate": "2026-12-10T16:41:00",
            "modifiedBy": "05895",
            "employees": [{"step": 1, "employeeCode": "05895", "createdDate": "2026-12-10T16:40:00"}],
            "timeline": [],
            "payment": None,
            "shipment": None,
        },
        {
            "orderCode": CODE_B,
            "orderStatusName": "Completed",
            "createdDate": "2026-12-01T22:20:00",
            "createdBy": "00017",
            "modifiedDate": "2026-12-01T22:21:00",
            "modifiedBy": "00017",
            "employees": [{"step": 2, "employeeCode": "00017", "createdDate": "2026-12-01T22:21:00"}],
            "timeline": [{"status": 4, "originTime": "2026-12-01T22:22:00"}],
            "payment": {"methods": [{"details": [{"paymentDate": "2026-12-01T22:21:00"}]}]},
            "shipment": {"deliveryTargetAt": "2026-12-02T17:00:00"},
        },
    ]
    report = [{"status": "succeeded"}, {"status": "succeeded"}]
    facts = _s01b([CODE_A, CODE_B], hist, report)
    assert facts["status_text"] == f"{CODE_A}: Đơn hủy | {CODE_B}: Hoàn tất"
    assert facts["created_text"] == f"{CODE_A}: 10/12/2026 16:39 | {CODE_B}: 01/12/2026 22:20"
    assert facts["created_by_text"] == f"{CODE_A}: 05895 | {CODE_B}: 00017"
    assert facts["pay_details_text"] == f"{CODE_A}: chưa có | {CODE_B}: 01/12/2026 22:21"
    assert facts["completed_text"] == f"{CODE_A}: hệ thống không trả giờ hoàn tất | {CODE_B}: 01/12/2026 22:22"
    assert facts["modified_image_multi"] == (
        f"{CODE_A}: 05895 lúc 10/12/2026 16:41 | {CODE_B}: 00017 lúc 01/12/2026 22:21 (không rõ trường được sửa)"
    )
    assert facts["delivery_target_text"] == f"{CODE_A}: chưa có | {CODE_B}: 02/12/2026 17:00"


def test_sr221_user_field_is_optional_not_required():
    from services.tests._ams_required_check import required_check

    tbl = next(t for t in _load(W1_PACK)["tables"] if t["name"] == "ams_required_fields")
    sr221_fields = [r["field"] for r in tbl["rows"] if r.get("use_case") == "SR-22.1"]
    assert sr221_fields == ["order_code", "action", "goal"]

    got = required_check([{
        "use_case": "SR-22.1",
        "required": tbl["rows"],
        "summary": f"Check log thao tác đơn {CODE_A}",
        "description": f"Mã đơn {CODE_A}. Nhờ kiểm tra log đã thu tiền và hoàn tất đơn.",
        "comments": [],
        "attachments": [],
        "provided": {},
        "agent_comment_times": [],
    }])[0]
    assert got["missing_list"] == []

