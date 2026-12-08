"""#2307 — the conclusion rules of wf_ams_inc_18_1 1.4.1 (spec ams-inc-18-1-aegis nháp 14, R-6, R-11,
AD-19, AD-26, AD-36, AD-41, AD-43, OQ-35/36/41; docs/ams-e2e-flow-standard.md §3 quy ước 2, §7.1).

Offline, no DB: the pack's OWN ``s02b_facts`` params run through the REAL ``column_derive`` op
(``operations.derive_column.execute``: column formats, run-scoped ``run_zone``) on the pack's OWN tables (``ams_w4_status_map``,
``ams_w4_pos_status``); the resulting ``state`` goes through the pack's ``s03a_detect`` rule table
(the detect op's conditions mask). One test per conclusion; every rule fires on exactly one state.

Red when reverted: each test names the clause / table row it pins — dropping the RSA 4 ↔ POS F row
of ``ams_w4_status_map`` turns ``matched`` into ``status_unmapped``; dropping the ``has_sync_4``
clause turns ``pos_not_completed`` into ``matched``; … (list in the stage-3 handoff).
"""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests.test_s3_w2_pack import _fires

PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_18_1"
CODE = "ICTMOCKPOSORDER180001"


def _wf_steps() -> dict[str, dict]:
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _table(name: str) -> list[dict]:
    return next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == name)["rows"]


def _derive(step: dict, row: dict) -> dict:
    """The step's own derivations on ONE input row (the real column_derive op)."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _facts(*, rsa=None, pos=None, rsa_error="", pos_error="", ticket_read=1, ready=1, monitor=1,
           lookup=None, code_pos_valid=1, rsa_fields=None, pos_fields=None):
    """One s02b row: ``rsa`` = orderStatus (None = not read), ``pos`` = answer of getPosOrderStatus.
    ``rsa_fields`` / ``pos_fields`` = the hub's bounded fields of a failed item
    (``report[].reason`` / ``.code`` / ``.upstream_code``, step_for_each) next to the error text."""
    lookup = (ticket_read and ready and monitor) if lookup is None else lookup
    rsa_item = None if rsa is None else {"orderCode": CODE, "orderStatus": rsa, "orderStatusName": "x",
                                         "createdDate": "2026-11-18T03:00:00.000Z",
                                         "modifiedDate": "2026-11-18T03:05:00.000Z"}
    row = {"lookup": lookup, "ticket_read": ticket_read, "ready": ready, "has_monitor": monitor,
           "code": CODE, "shop": "11201", "has_media": 1, "typed_note": "", "missing_text": "",
           "ticket_error": "", "use_case": "INC-18.1", "project": "FADS",
           "code_pos_valid": code_pos_valid,
           "rsa_items": [rsa_item] if lookup else [],
           "rsa_report": [{"error": rsa_error, "status": "failed", **(rsa_fields or {})}] if rsa_error
           else [{"status": "succeeded"}],
           "pos_items": [pos] if (lookup and pos is not None) else ([None] if lookup else []),
           "pos_report": [{"error": pos_error, "status": "failed", **(pos_fields or {})}] if pos_error
           else [{"status": "succeeded"}],
           "status_map": _table("ams_w4_status_map"), "pos_labels": _table("ams_w4_pos_status"),
           "rsa_created_at": rsa_item["createdDate"] if rsa_item else None,
           "rsa_modified_at": rsa_item["modifiedDate"] if rsa_item else None,
           "pos_completed_at": (pos or {}).get("sync_completed_at")}
    return _derive(_wf_steps()["s02b_facts"], row)


def _pos(doc_status=None, sync=(4,), found=True, source="ordr", docs=0, docs_total=None,
         conflict=False):
    if not found:
        return {"found": False, "target": None, "sync_rows": [], "sync_completed_at": None,
                "pos": None, "pos_docs": [], "pos_docs_total": 0, "pos_status_conflict": False,
                "doc_entry_present": False}
    rows = [{"order_status": s, "order_status_name": str(s), "created_at": f"2026-11-18T10:0{i}:00+07:00"}
            for i, s in enumerate(sync)]
    done = next((r["created_at"] for r in rows if r["order_status"] == 4), None)
    pos = {"doc_status": doc_status, "status_label": str(doc_status), "source": source} \
        if doc_status else {"source": "none"}
    pos_docs = [dict(pos) for _ in range(docs)]
    return {"found": True, "target": "hni", "sync_rows": rows, "sync_completed_at": done,
            "pos": pos, "pos_docs": pos_docs,
            "pos_docs_total": docs_total if docs_total is not None else docs,
            "pos_status_conflict": conflict, "doc_entry_present": True}


def _conclude(**kw) -> tuple[str, dict]:
    facts = _facts(**kw)
    fired = _fires(_wf_steps()["s03a_detect"]["params"]["rules"], facts)
    assert len(fired) == 1, fired  # exactly one rule per run (detect joins several with "; ")
    return fired[0], facts


@pytest.mark.parametrize("rsa,pos", [(4, "F")])
def test_matched_when_both_sides_completed(rsa, pos):
    got, facts = _conclude(rsa=rsa, pos=_pos(pos))
    assert got == "matched"
    assert facts["rsa_canonical"] == facts["pos_canonical"] == "hoan_tat"


def test_pos_not_received_when_rsa_completed_and_no_sync_row():
    got, facts = _conclude(rsa=4, pos=_pos(found=False))
    assert got == "pos_not_received" and facts["pos_found"] == 0


def test_pos_not_completed_when_only_the_deposit_row_was_synced():
    got, facts = _conclude(rsa=4, pos=_pos("D", sync=(6,)))
    assert got == "pos_not_completed" and facts["has_sync_4"] == 0


def test_deposit_then_completed_is_matched():
    got, facts = _conclude(rsa=4, pos=_pos("F", sync=(4, 6)))
    assert got == "matched" and facts["sync_completed"]


@pytest.mark.parametrize("pos", ["W", "T", "C", "D"])
def test_status_mismatch_when_the_canonical_differs(pos):
    assert _conclude(rsa=4, pos=_pos(pos))[0] == "status_mismatch"


@pytest.mark.parametrize("rsa,pos", [(1, "N"), (1, "O"), (1, "S"), (1, "A"), (1, None)])
def test_rsa_not_completed_goes_back_with_the_result(rsa, pos):
    """AD-43/OQ-41 (nháp 14): ``rsa_not_completed`` chỉ còn ``orderStatus = 1`` (đơn mới, chưa xử
    lý) — các trạng thái RSA 2/3/5/6 đi so bảng ánh xạ như trạng thái thường."""
    got, facts = _conclude(rsa=rsa, pos=_pos(pos) if pos else _pos(found=False))
    assert got == "rsa_not_completed"


@pytest.mark.parametrize("rsa,pos", [(2, "C"), (3, "T"), (5, "W"), (6, "D")])
def test_non_final_rsa_statuses_matching_the_map_are_matched(rsa, pos):
    """AD-43: the canonical pairs beyond 4↔F are live now — RSA ∈ {2,3,5,6} khớp ⇒ ``matched``
    (chuỗi không lỗi W1-02 → W1-04 → 3. Testing như mọi ca khớp)."""
    got, facts = _conclude(rsa=rsa, pos=_pos(pos, sync=(rsa,)))
    assert got == "matched"
    assert facts["rsa_canonical"] == facts["pos_canonical"]
    if pos == "W":
        assert "cần xác nhận nghiệp vụ" in facts["notes"]  # AD-19 / AD-43: 5↔W khớp kèm ghi chú
    # AD-43 (review !1135): a non-final match has no «completed» sync row by design — the text
    # names the latest sync, never «chưa có lần đồng bộ hoàn tất», and the time is not blank
    assert facts["sync_completed"] == "" and facts["pos_latest_sync"] == "18/11/2026 10:00"
    assert "chưa có lần đồng bộ hoàn tất" not in facts["compare_text"]
    assert facts["compare_text"].endswith(", đồng bộ lúc 18/11/2026 10:00.")


def test_only_a_completed_order_is_told_it_has_no_completed_sync():
    """AD-43: «chưa có lần đồng bộ hoàn tất» is a statement about RSA 4 only (pos_not_completed)."""
    got, facts = _conclude(rsa=4, pos=_pos("D", sync=(6,)))
    assert got == "pos_not_completed"
    assert "chưa có lần đồng bộ hoàn tất" in facts["compare_text"]


@pytest.mark.parametrize("created_at", [None, "", "2026", "garbage"])
def test_an_unreadable_latest_sync_time_is_left_out_not_guessed(created_at):
    pos = _pos("T", sync=(3,))
    pos["sync_rows"][0]["created_at"] = created_at
    got, facts = _conclude(rsa=3, pos=pos)
    assert got == "matched" and facts["pos_latest_sync"] == ""
    assert facts["compare_text"] == "mRSA Trả hàng toàn phần (3); POS Đã trả hàng (T)."


@pytest.mark.parametrize("rsa,pos", [(3, "F"), (2, "F"), (5, "F"), (6, "T")])
def test_non_final_rsa_statuses_off_the_map_are_a_real_mismatch(rsa, pos):
    """AD-43/T-25: RSA ≠ 4 mà canonical lệch ⇒ ``status_mismatch`` thật (W1-02 PL ICT1) — ca CI
    3↔F trước đây bị nuốt bởi rsa_not_completed."""
    got, facts = _conclude(rsa=rsa, pos=_pos(pos))
    assert got == "status_mismatch"
    assert facts["rsa_canonical"] != facts["pos_canonical"]


@pytest.mark.parametrize("rsa", [2, 3, 5, 6])
def test_non_final_rsa_statuses_with_pos_found_false_are_pos_not_received(rsa):
    """AD-43/T-25: RSA ≠ 4 (đã map) + POS chưa nhận đơn ⇒ ``pos_not_received`` — đơn chưa đồng bộ
    sang POS là lệch, không còn bị kết luận «RSA chưa hoàn tất»."""
    got, facts = _conclude(rsa=rsa, pos=_pos(found=False))
    assert got == "pos_not_received" and facts["pos_found"] == 0


@pytest.mark.parametrize("rsa,pos", [(9, "F"), (202, "F"), (602, "F"), (4, "X")])
def test_status_unmapped_outside_the_tables(rsa, pos):
    got, facts = _conclude(rsa=rsa, pos=_pos(pos))
    assert got == "status_unmapped"
    assert facts["unmapped_text"]


def test_order_code_rejected_on_a_422():
    got, facts = _conclude(rsa=4, pos=None, pos_error=(
        "McpCallError: … call failed, status: 422, response: {\"code\":\"invalid_arguments\"}"))
    assert got == "order_code_rejected" and "HTTP 422" in facts["detail"]


def test_order_code_rejected_before_the_call_on_a_malformed_code():
    """nháp 13 (a): a code outside ``^[A-Za-z0-9]{20,32}$`` is rejected BEFORE the tool runs —
    s02a's guard requires ``code_pos_valid == 1`` so no getPosOrderStatus call leaves."""
    got, facts = _conclude(rsa=4, pos=None, code_pos_valid=0)
    assert got == "order_code_rejected" and "không đúng dạng" in facts["detail"]
    assert "code_pos_valid == 1" in _wf_steps()["s02a_get_pos_order_status"]["guard"]


def test_pos_status_conflict_is_a_monitor_case_after_unmapped():
    """OQ-35: ``pos_status_conflict`` is the 12th rule — after the POS status_unmapped branch,
    before matched / status_mismatch; W1-04 for the Monitor, degraded."""
    got, facts = _conclude(rsa=4, pos=_pos("F", conflict=True))
    assert got == "pos_status_conflict" and facts["pos_conflict"] == 1
    assert "lệch trạng thái" in facts["detail"]
    # POS-unmapped still wins over the conflict flag (thứ tự AD-26)
    assert _conclude(rsa=4, pos=_pos("X", conflict=True))[0] == "status_unmapped"


def test_pos_docs_display_is_truncated_at_five():
    """OQ-36: pos_docs[] unlimited in the tool — the workflow shows 5 + «còn N chứng từ khác»
    by pos_docs_total; the conclusion does not change."""
    got, facts = _conclude(rsa=4, pos=_pos("F", docs=7, docs_total=9))
    assert got == "matched"
    assert facts["pos_docs_more"] == 4 and "còn 4 chứng từ khác" in facts["pos_docs_text"]
    row = [v for k, v in [(r["item"], r["value"]) for r in facts["evidence_rows"]]
           if k == "POS — chứng từ của đơn"]
    assert row and "còn 4 chứng từ khác" in row[0]


def test_sync_rows_display_is_truncated_at_five():
    """sync_rows không giới hạn trong tool; hiển thị cắt 5 dòng đầu + «còn N lần đồng bộ khác»."""
    got, facts = _conclude(rsa=4, pos=_pos("F", sync=(4, 6, 6, 6, 6, 6, 6)))
    assert got == "matched" and facts["sync_rows_more"] == 2
    assert "còn 2 lần đồng bộ khác" in facts["sync_text"]


@pytest.mark.parametrize("rsa_error,pos_error,text", [
    ("", "McpCallError: … call failed, status: 504, response: {}", "Tra trạng thái đơn trên POS lỗi (HTTP 504)"),
    ("McpCallError: … call failed, status: 403, response: {}", "", "Monitor chưa có quyền đọc đơn trên mRSA"),
    ("", "McpCallError: … call failed, status: 403, response: {}", "Monitor chưa có quyền đọc trạng thái đơn trên POS"),
])
def test_lookup_error_names_the_failure_for_the_monitor(rsa_error, pos_error, text):
    got, facts = _conclude(rsa=None if rsa_error else 4, pos=None if pos_error else _pos("F"),
                           rsa_error=rsa_error, pos_error=pos_error)
    assert got == "lookup_error" and text in facts["detail"]


@pytest.mark.parametrize("side", ["rsa", "pos"])
def test_a_system_403_is_named_by_fields_not_text(side):
    """AD-41 (nháp 14): a 403 returned BY the system itself (code upstream_forbidden /
    reason not_permitted + upstream_code) is detected on the error FIELDS, not the text
    regex — it is still lookup_error for the Monitor but names «mã 403 của chính hệ thống»."""
    err = ('call failed, status: 403, response: {"code": "upstream_forbidden", '
           '"reason": "not_permitted", "upstream_code": "ORDER_HIDDEN"}')
    got, facts = _conclude(rsa=None if side == "rsa" else 4,
                           pos=None if side == "pos" else _pos("F"),
                           rsa_error=err if side == "rsa" else "",
                           pos_error=err if side == "pos" else "")
    assert got == "lookup_error"
    assert facts[f"{side}_upstream_forbidden"] == 1 and facts[f"{side}_forbidden"] == 0
    assert "mã 403 của chính hệ thống" in facts["error_text"]


SYSTEM_403_TAIL = ("(mã 403 của chính hệ thống — đơn không tồn tại hoặc đã bị ẩn); "
                   "Monitor kiểm tra lại mã đơn / quyền xem rồi chạy lại")


@pytest.mark.parametrize("side", ["rsa", "pos"])
@pytest.mark.parametrize("fields", [
    {"code": "upstream_forbidden", "reason": "not_permitted"},
    {"reason": "not_permitted", "upstream_code": "OMSAPI:00602"},
])
def test_a_system_403_is_read_from_the_report_fields(side, fields):
    """AD-41 / R-11 / OQ-40 (E2E 07/12 ca B): the real error text is Vietnamese and matches NO
    regex — the item's ``report[0].code`` / ``.reason`` / ``.upstream_code`` decide. Red when the
    field path (``rsa_err_code`` … ← ``map_value('code', report[0])``) is dropped: the sentence
    falls back to «Tra … lỗi (lỗi hệ thống)»."""
    err = "Hệ thống từ chối trả dữ liệu cho yêu cầu này."
    got, facts = _conclude(rsa=None if side == "rsa" else 4,
                           pos=None if side == "pos" else _pos("F"),
                           rsa_error=err if side == "rsa" else "", pos_error=err if side == "pos" else "",
                           rsa_fields=fields if side == "rsa" else None,
                           pos_fields=fields if side == "pos" else None)
    assert got == "lookup_error"
    assert facts[f"{side}_upstream_forbidden"] == 1 and facts[f"{side}_forbidden"] == 0
    name = "mRSA" if side == "rsa" else "POS"
    assert facts["error_text"] == f"{name} từ chối trả dữ liệu cho yêu cầu này {SYSTEM_403_TAIL}"


@pytest.mark.parametrize("side,sentence", [("rsa", "Monitor chưa có quyền đọc đơn trên mRSA"),
                                           ("pos", "Monitor chưa có quyền đọc trạng thái đơn trên POS")])
def test_a_gate_403_is_read_from_the_report_fields(side, sentence):
    """Verification case 18: the aegis gate's own 403 (``code = forbidden``, no upstream code) on
    a text no regex matches ⇒ «Monitor chưa có quyền đọc …», never the system-403 sentence."""
    err = "UC-INC-18-1 not allowed on tools ict-order-read"
    fields = {"code": "forbidden"}
    got, facts = _conclude(rsa=None if side == "rsa" else 4,
                           pos=None if side == "pos" else _pos("F"),
                           rsa_error=err if side == "rsa" else "", pos_error=err if side == "pos" else "",
                           rsa_fields=fields if side == "rsa" else None,
                           pos_fields=fields if side == "pos" else None)
    assert got == "lookup_error"
    assert facts[f"{side}_upstream_forbidden"] == 0 and facts[f"{side}_forbidden"] == 1
    assert facts["error_text"] == sentence


@pytest.mark.parametrize("side", ["rsa", "pos"])
def test_a_monitor_403_by_fields_keeps_the_monitor_sentence(side):
    """AD-41: the Monitor's own 403 (code forbidden / reason not_permitted without upstream)
    stays «Monitor chưa có quyền …» — only the sentence source changed, not the wording."""
    err = 'call failed, status: 403, response: {"code": "forbidden", "reason": "not_permitted"}'
    got, facts = _conclude(rsa=None if side == "rsa" else 4,
                           pos=None if side == "pos" else _pos("F"),
                           rsa_error=err if side == "rsa" else "",
                           pos_error=err if side == "pos" else "")
    assert got == "lookup_error"
    assert facts[f"{side}_upstream_forbidden"] == 0 and facts[f"{side}_forbidden"] == 1
    assert "Monitor chưa có quyền" in facts["error_text"]


def test_ticket_unreadable_comes_first():
    assert _conclude(ticket_read=0, ready=1)[0] == "ticket_unreadable"
    assert _conclude(ticket_read=0, ready=0)[0] == "ticket_unreadable"


def test_need_code_and_no_monitor():
    assert _conclude(ready=0)[0] == "need_code"
    assert _conclude(monitor=0)[0] == "no_monitor"


def test_every_state_has_exactly_one_rule_and_the_tables_drive_the_mapping():
    rules = _wf_steps()["s03a_detect"]["params"]["rules"]
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids)) == 12
    assert ids.index("status_unmapped") < ids.index("pos_status_conflict") < ids.index("matched")
    status_map = {(r["side"], r["raw"]): r["canonical"] for r in _table("ams_w4_status_map")}
    assert status_map[("order", "4")] == status_map[("pos", "F")] == "hoan_tat"
    assert {status_map[("pos", c)] for c in "NOSA"} == {"chua_hoan_tat"}


def test_rsa_answering_no_order_is_a_named_lookup_error():
    """G8 P2-1: mRSA answers {} (no order, no error) ⇒ lookup_error with a sentence for the
    Monitor, never an empty cause."""
    got, facts = _conclude(rsa=None, pos=_pos("F"))
    assert got == "lookup_error"
    assert facts["detail"].startswith("mRSA không trả đơn ") and facts["rsa_failed"] == 0


def test_times_are_shown_in_the_run_zone():
    """G8 P2-3: mRSA (UTC) and POS (+07:00) times are shown in the same zone, dd/MM/yyyy HH:mm."""
    _, facts = _conclude(rsa=4, pos=_pos("F"))
    assert facts["rsa_completed"] == "18/11/2026 10:05"
    assert facts["sync_completed"] == "18/11/2026 10:00"


@pytest.mark.parametrize("created_at", [None, "", "2026", "garbage"])
def test_a_sync_row_without_a_readable_time_says_so(created_at):
    """G8 pass 2 P2: the sync history on the evidence image never shows a sliced fragment."""
    pos = _pos("F", sync=(4,))
    pos["sync_rows"][0]["created_at"] = created_at
    _, facts = _conclude(rsa=4, pos=pos)
    assert facts["sync_text"] == "không rõ thời điểm · 4"
