"""Regression tests for SR-12.1 E2E fixes (15/12):
  - P1: Id POMRP extraction in s00b_ticket_facts and s02c_file_text returns only the numeric ID
        (not the whole matched prefix like 'IDPOMRP12').
  - P2: W1-04 Jira comment formatting:
        * no empty 'PO trên MRP ()' or blank status cell;
        * Jira table uses '||' only on header row and '|' on all data rows (D.0.6);
        * 'Kết luận:' never leaks internal workflow routing or rule labels ('WF-W1-04', '(C9)', etc.).
"""
from __future__ import annotations

from datetime import datetime
import json
import re
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "ams-w6-access-config-admin.json"


def _sr121_steps() -> dict[str, dict]:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_12_1")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _run_derivations(step: dict, row: dict) -> dict:
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


# ── P1: Id POMRP extraction ────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("text", "expected"), [
    ("Id POMRP 12", ["12"]),
    ("Mã POMRP: 12", ["12"]),
    ("IDPOMRP12", ["12"]),
    ("POMRP 41", ["41"]),
    ("Id POMRP 12\nMã POMRP: 12", ["12", "12"]),
    ("Mã POMRP: PO26111915_0283", []),
])
def test_s00b_extracts_numeric_pomrp_id_from_ticket_text(text: str, expected: list[str]):
    step = _sr121_steps()["s00b_ticket_facts"]
    out = _run_derivations(step, {
        "attachments": [],
        "comments": None,
        "excluded_indexes": None,
        "description": text,
        "error": "",
        "monitor_email": "monitor@example.com",
        "monitor_reassign": False,
        "rerouted_from": "",
        "summary": "",
        "typed_code": "",
        "typed_supplier": "",
        "typed_sku": "",
    })
    assert out["text_pomrps"] == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("Id POMRP 12", ["12"]),
    ("Mã POMRP: 12", ["12"]),
    ("IDPOMRP12", ["12"]),
    ("POMRP 41", ["41"]),
])
def test_s02c_extracts_numeric_pomrp_id_from_file_or_ocr(text: str, expected: list[str]):
    steps = _sr121_steps()
    s00b = _run_derivations(steps["s00b_ticket_facts"], {
        "attachments": [],
        "comments": None,
        "excluded_indexes": None,
        "description": "",
        "error": "",
        "monitor_email": "monitor@example.com",
        "monitor_reassign": False,
        "rerouted_from": "",
        "summary": "",
        "typed_code": "",
        "typed_supplier": "",
        "typed_sku": "",
    })
    out = _run_derivations(steps["s02c_file_text"], {
        "fetch": [{"status": "succeeded"}],
        "fetch_items": [{"text": text}],
        "file_items": [{"id": "1", "filename": "po.txt", "mime": "text/plain", "size": 100}],
        "ocr_items": [None],
        "ocr_report": [],
        "po_pattern": s00b["po_pattern"],
        "pomrp_pattern": s00b["pomrp_pattern"],
    })
    assert out["file_codes"] == expected


# ── P2: W1-04 Jira comment formatting ──────────────────────────────────────────────────

W104_CHECK_IDS = [
    "need_code", "brand_missing", "missing_permission", "account_locked",
    "account_only", "po_not_found", "ncc_not_found", "po_type_no_outside",
    "po_transferred", "supplier_submitted", "push_pending", "po_visible", "not_matched",
]

INTERNAL_LEAK_RE = re.compile(
    r"WF-W1-0[24]|\(C[1-9][^)]*\)|PO_NOT_FOUND|NCC_NOT_FOUND|SYSTEM_ERROR|SR-12\.1"
)


@pytest.mark.parametrize("cid", W104_CHECK_IDS)
@pytest.mark.parametrize("has_po", [False, True])
def test_s06e_w104_reply_body_format_and_no_internal_leaks(cid: str, has_po: bool):
    steps = _sr121_steps()
    # Evaluate checked_text from s04c_facts first
    checked_expr = next(
        d["expr"] for d in steps["s04c_facts"]["params"]["derivations"] if d["as"] == "checked_text"
    )
    checked_text = evaluate(checked_expr, {
        "col": {"po_tongs": ["PO20261201_0001"] if has_po else []}
    })
    assert "()" not in checked_text

    out = _run_derivations(steps["s06e_ticket_text"], {
        "bad_text": "",
        "cap_note": "",
        "check_id": cid,
        "checked_text": checked_text,
        "code": "PO20261201_0001" if has_po else "",
        "codes_text": "PO20261201_0001" if has_po else "",
        "detail": "Thiếu quyền: 99001001@NCC 00520001 thiếu (06/253/140)" if has_po else "",
        "accounts_text": "1 tài khoản active / 2 tài khoản của NCC" if has_po else "0 tài khoản active / 0 tài khoản của NCC",
        "deadline_text": "PO20261201_0001: 2026-12-21" if has_po else "",
        "epic_row": "",
        "fetch_failed_text": "",
        "group_hints": "",
        "labels_row": [],
        "lookup_err": 0,
        "missing_text": "mã PO",
        "pl_row": "",
        "po_lines": ["PO PO20261201_0001 / POMRP PO20261201_0001 — NCC 00520001 — Chờ NCC (2)"] if has_po else [],
        "pos_text": "",
        "pushed_text": "PO20261201_0001: đã đẩy" if has_po else "",
        "reason": f"Internal reason with WF-W1-04 and (C9) and {cid}",
        "reporter": "nv.mau01",
        "reporter_name": "nv.mau01",
        "sku_lines": ["99001001 Ổ cứng — PK (06) – Ổ cứng (253) – Seagate (140)"] if has_po else [],
        "sku_more": 0,
        "pim_items": [],
        "supplier_text": "00520001" if has_po else "",
        "typed_note": "",
    })

    body = out["reply_body"]
    assert body != ""
    assert "PO trên MRP ()" not in body
    assert "|Trạng thái PO / POMRP||" not in body
    assert not INTERNAL_LEAK_RE.search(body), f"Internal leak in reply_body for {cid}: {body}"

    table_lines = [ln for ln in body.splitlines() if ln.startswith("|")]
    assert table_lines[0] == "||Mục||Kết quả||"
    for row_ln in table_lines[1:]:
        assert not row_ln.startswith("||"), f"Data row must use single '|': {row_ln}"
        assert row_ln.startswith("|") and row_ln.endswith("|")
        assert "||" not in row_ln, f"Data row has empty cell or double pipe: {row_ln}"


# ── E2E round 2: skipped-step outputs & null safety (s04c_facts / s04b / s06e) ─────────

PO_TYPES = [
    {"code": "1", "name": "ASAP_Order", "goes_outside": True},
    {"code": "4", "name": "PO không qua Outside", "goes_outside": False},
]


def _mrp_row(
    po_code: str = "PO20261215_0041",
    *,
    po_type_code: str = "4",
    required: bool = False,
    approved_at: str = "2026-11-19T15:07:07.41",
    confirm_deadline: str = "",
    pos_code: str = "",
) -> dict:
    return {
        "po_query": po_code,
        "po_tong": po_code,
        "po_mrp": po_code,
        "supplier_code": "00525569",
        "po_type_code": po_type_code,
        "status_code": "2",
        "status_name": "Chờ NCC",
        "approved_at": approved_at,
        "required": required,
        "confirm_deadline": confirm_deadline,
        "pos_code": pos_code,
        "items": [
            {
                "sku": "99004041",
                "name": "Sản phẩm mẫu 041",
                "industry_code": "06",
                "industry_name": "PK",
                "category_code": "253",
                "category_name": "Ổ cứng",
                "brand_code": "57",
                "brand_name": "Khác",
                "brand_missing": 0,
            }
        ],
    }


def _s04c_base_row(**overrides) -> dict:
    base = {
        "account_flag": 0,
        "as_of": datetime(2026, 12, 15),
        "codes": ["PO20261215_0041"],
        "count": 1,
        "fetch_failed_count": None,
        "has_monitor": 1,
        "lookup": 1,
        "missing_text": "",
        "monitor": "monitor.mau11@mock.example",
        "mrp_err": 0,
        "mrp_not_found": 0,
        "mrp_rows": [_mrp_row()],
        "ncc_not_found": None,
        "out_err": None,
        "out_rows": None,
        "out_rows_flags": [{"po_mrp": "PO20261215_0041", "supplier_code": "00525569", "needs_outside": 0}],
        "po_tongs": ["PO20261215_0041"],
        "po_types": PO_TYPES,
        "project": "FADS",
        "supplier_found": None,
        "ticket_read": 1,
    }
    base.update(overrides)
    return base


def test_s04c_po_type_no_outside_when_s04b_skipped():
    """BUG #3 regression: poType=4 / outside_count=0 skips s04b_outside_facts so out_rows is None."""
    step = _sr121_steps()["s04c_facts"]
    out = _run_derivations(step, _s04c_base_row())
    assert out["state"] == "po_type_no_outside"
    assert out["n_accounts"] == 0
    assert out["n_active"] == 0
    assert out["visible_accounts"] == []
    assert out["cover_visible"] == 0
    assert out["accounts_text"] == "0 tài khoản active / 0 tài khoản của NCC"


@pytest.mark.parametrize("outside_data", [None, {}])
@pytest.mark.parametrize(("approved_at", "expected_state"), [
    ("2026-12-15T08:30:00.00", "push_pending"),
    ("2026-12-13T08:30:00.00", "push_missing"),
])
def test_s04b_and_s04c_outside_po_not_found(outside_data, approved_at: str, expected_state: str):
    """Outside returns PO_NOT_FOUND with null or empty data: no TypeError, routes to push_pending/push_missing."""
    steps = _sr121_steps()
    po_code = "PO20261215_0042"
    s04b = _run_derivations(steps["s04b_outside_facts"], {
        "items": [{"code": "PO_NOT_FOUND", "message": "Không tìm thấy PO", "data": outside_data}],
        "outside_items": [{"po_code": po_code, "supplier_code": "00525569", "monitor_email": "monitor.mau11@mock.example"}],
        "report": [{"status": "succeeded"}],
    })
    assert s04b["out_err"] == 0
    assert s04b["out_not_found"] == 1
    assert s04b["ncc_not_found"] == 0
    assert s04b["n_accounts"] == 0
    assert s04b["n_active"] == 0

    s04c = _run_derivations(steps["s04c_facts"], _s04c_base_row(
        codes=[po_code],
        mrp_rows=[_mrp_row(po_code, po_type_code="1", required=True, approved_at=approved_at, confirm_deadline="2026-12-22T08:30:00.00")],
        out_rows_flags=[{"po_mrp": po_code, "supplier_code": "00525569", "needs_outside": 1}],
        po_tongs=[po_code],
        out_rows=s04b["out_rows"],
        out_err=s04b["out_err"],
        ncc_not_found=s04b["ncc_not_found"],
        supplier_found=s04b["supplier_found"],
    ))
    assert s04c["state"] == expected_state
    assert s04c["n_accounts"] == 0
    assert s04c["n_active"] == 0
    assert s04c["visible_accounts"] == []
    assert s04c["cover_visible"] == 0


def test_s04b_and_s04c_ncc_no_accounts():
    """Supplier exists on Outside with accounts=[] (0 accounts): no TypeError, routes cleanly to not_matched."""
    steps = _sr121_steps()
    po_code = "PO20261215_0043"
    s04b = _run_derivations(steps["s04b_outside_facts"], {
        "items": [{
            "code": "SUCCESS",
            "message": "Thành công",
            "data": {
                "supplierFound": True,
                "supplierCode": "00525569",
                "poMrps": [{
                    "poMrp": po_code,
                    "status": {"code": "2", "name": "Chờ NCC"},
                    "approvedAt": "2026-12-13T09:30:00.00",
                    "confirmDeadline": "2026-12-22T09:30:00.00",
                    "supplierSubmitted": False,
                    "skus": ["99004041"],
                }],
                "accounts": [],
            },
        }],
        "outside_items": [{"po_code": po_code, "supplier_code": "00525569", "monitor_email": "monitor.mau11@mock.example"}],
        "report": [{"status": "succeeded"}],
    })
    assert s04b["n_accounts"] == 0
    assert s04b["n_active"] == 0
    assert s04b["supplier_found"] == 1

    s04c = _run_derivations(steps["s04c_facts"], _s04c_base_row(
        codes=[po_code],
        mrp_rows=[_mrp_row(po_code, po_type_code="1", required=True, approved_at="2026-12-13T09:30:00.00", confirm_deadline="2026-12-22T09:30:00.00")],
        out_rows_flags=[{"po_mrp": po_code, "supplier_code": "00525569", "needs_outside": 1}],
        po_tongs=[po_code],
        out_rows=s04b["out_rows"],
        out_err=s04b["out_err"],
        ncc_not_found=s04b["ncc_not_found"],
        supplier_found=s04b["supplier_found"],
    ))
    assert s04c["state"] == "not_matched"
    assert s04c["n_accounts"] == 0
    assert s04c["n_active"] == 0
    assert s04c["visible_accounts"] == []
    assert s04c["cover_visible"] == 0


def test_s04c_and_s06e_when_all_optional_steps_skipped():
    """All guarded upstream steps skipped (s02c, s03b, s04b, s05a, s06b): no TypeError in s04c or s06e."""
    steps = _sr121_steps()
    s04c = _run_derivations(steps["s04c_facts"], _s04c_base_row(
        codes=[],
        count=0,
        lookup=0,
        missing_text="mã PO",
        mrp_err=None,
        mrp_not_found=None,
        mrp_rows=None,
        ncc_not_found=None,
        out_err=None,
        out_rows=None,
        out_rows_flags=None,
        po_tongs=None,
        supplier_found=None,
    ))
    assert s04c["state"] == "need_code"
    assert s04c["n_accounts"] == 0
    assert s04c["n_active"] == 0
    assert s04c["visible_accounts"] == []
    assert s04c["cover_visible"] == 0

    s06e = _run_derivations(steps["s06e_ticket_text"], {
        "bad_text": "",
        "cap_note": "",
        "check_id": "need_code",
        "checked_text": s04c["checked_text"],
        "code": "",
        "codes_text": "",
        "detail": s04c["detail"],
        "accounts_text": s04c["accounts_text"],
        "deadline_text": s04c["deadline_text"],
        "epic_row": None,
        "fetch_failed_text": None,
        "group_hints": s04c["group_hints"],
        "labels_row": None,
        "lookup_err": s04c["lookup_err"],
        "missing_text": "mã PO",
        "pl_row": None,
        "po_lines": s04c["po_lines"],
        "pos_text": s04c["pos_text"],
        "pushed_text": s04c["pushed_text"],
        "reason": "Thiếu mã PO",
        "reporter": "nv.mau01",
        "reporter_name": "nv.mau01",
        "sku_lines": s04c["sku_lines"],
        "sku_more": s04c["sku_more"],
        "pim_items": None,
        "supplier_text": s04c["supplier_text"],
        "typed_note": "",
    })
    assert s06e["to_w104"] == 1
    assert s06e["labels"] == []
    assert "||Mục||Kết quả||" in s06e["reply_body"]


def test_s06e_ncc_not_found_asks_new_ticket_create_supplier_account():
    """SR-12.1 v2.1.3: ncc_not_found tells requester NCC has no Outside account and asks to log a new ticket for Tạo account nhà cung cấp."""
    steps = _sr121_steps()
    s06e = _run_derivations(steps["s06e_ticket_text"], {
        "bad_text": "",
        "cap_note": "",
        "check_id": "ncc_not_found",
        "checked_text": "PO trên MRP (PO20261207_0007), trạng thái đẩy Outside, hạn xác nhận, chuyển POS, tài khoản NCC active và nhóm quyền trên Outside",
        "code": "PO20261207_0007",
        "codes_text": "PO20261207_0007",
        "detail": "",
        "accounts_text": "0 tài khoản active / 0 tài khoản của NCC",
        "deadline_text": "PO20261207_0007: 2026-12-21",
        "epic_row": "",
        "fetch_failed_text": "",
        "group_hints": "",
        "labels_row": [],
        "lookup_err": 0,
        "missing_text": "",
        "pl_row": "",
        "po_lines": ["PO PO20261207_0007 / POMRP PO20261207_0007 — NCC 00520007 — Chờ NCC (2)"],
        "pos_text": "Chưa chuyển POS",
        "pushed_text": "PO20261207_0007: chưa thấy trên Outside",
        "reason": "NCC chưa khai trên Outside (C5) -> WF-W1-04",
        "reporter": "nv.mau01",
        "reporter_name": "nv.mau01",
        "sku_lines": [],
        "sku_more": 0,
        "pim_items": [],
        "supplier_text": "00520007",
        "typed_note": "",
    })
    assert s06e["to_w104"] == 1
    assert s06e["to_w102"] == 0
    assert s06e["reply_conclusion"] == "Nhà cung cấp trên PO chưa có tài khoản trên cổng Outside."
    assert s06e["reply_action"] == (
        "Nhà cung cấp chưa có tài khoản trên cổng Outside — "
        "nhờ anh/chị log ticket mới theo luồng Tạo account nhà cung cấp."
    )
    body = s06e["reply_body"]
    assert "Kết luận: Nhà cung cấp trên PO chưa có tài khoản trên cổng Outside." in body
    assert (
        "Việc cần làm: Nhà cung cấp chưa có tài khoản trên cổng Outside — "
        "nhờ anh/chị log ticket mới theo luồng Tạo account nhà cung cấp."
    ) in body
    assert not INTERNAL_LEAK_RE.search(body)
    assert "@" not in body
    assert "||Mục||Kết quả||" in body
