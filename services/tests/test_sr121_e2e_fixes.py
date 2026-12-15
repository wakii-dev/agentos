"""Regression tests for SR-12.1 E2E fixes (15/12):
  - P1: Id POMRP extraction in s00b_ticket_facts and s02c_file_text returns only the numeric ID
        (not the whole matched prefix like 'IDPOMRP12').
  - P2: W1-04 Jira comment formatting:
        * no empty 'PO trên MRP ()' or blank status cell;
        * Jira table uses '||' only on header row and '|' on all data rows (D.0.6);
        * 'Kết luận:' never leaks internal workflow routing or rule labels ('WF-W1-04', '(C9)', etc.).
"""
from __future__ import annotations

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
