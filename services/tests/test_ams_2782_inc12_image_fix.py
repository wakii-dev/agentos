"""#2782 (spec ams-inc-12-image-check-fix): the INC-12 image-check fixes, exercised through
the REAL ``column_derive`` engine (each derivation of ``s02e_image_rows`` / ``s00b_ticket_facts``
evaluated in order, exactly like the step does).

INC-12.1/12.3 (wf 2.1.8): the extractor may return only the 5-digit shop prefix while the
OCR text still carries the order code verbatim (ticket codes are whitelisted out of the
s02c mask) — the new ``code_in_text`` derivation gives the deterministic fallback; the
extracted value still wins when it IS a ticket code; two ticket codes in the text stay
ambiguous (no match).
INC-12.2/12.4 (wf 1.3.5): the PIM web screen shows the 8 last characters of the transaction
code — the suffix rule accepts 7 OR 8 characters (still exactly one ticket code + a pending
label), ``code_match`` reads 'short7'/'short8'; a verbatim code in the OCR text counts as
'ocr_text'; the fetch px floor is 2400 for this workflow only.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.runtime.workforce_seed import load_pack

PACK_ID = "ams-w3-finance-reconciliation"
FULL121 = "30298-MOCK-ORDER-1230001"
OTHER121 = "11201-MOCK-ORDER-1210001"
FULL122 = "11201MOCKTXN1220001ABCDEFGH"


def _pack() -> dict:
    return load_pack(PACK_ID)


def _step(pack: dict, wf: str, sid: str) -> dict:
    w = next(w for w in pack["workflows"] if w["id"] == wf)
    return next(s for s in w["definition"]["steps"] if s["id"] == sid)


def _derive(step: dict, row: dict) -> dict:
    """``column_derive``'s per-row evaluation (one row, derivations in order)."""
    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


# ── INC-12.1/12.3: code_in_text fallback (FADS-53235) ───────────────────────────────

def _s02e_121(order_code, text: str, codes=(FULL121,), suffix=None, kind="pending_status",
              pack=None) -> dict:
    step = _step(pack or _pack(), "wf_ams_inc_12_1", "s02e_image_rows")
    ex = {"extraction": {"data": {"image_kind": kind, "order_code": order_code,
                                  "order_suffix": suffix, "pending_txn_code": None,
                                  "is_partner": None, "partner_handler": None,
                                  "partner_result": None}}}
    row = {"codes": list(codes), "read": [{"file": "a.png", "text": text}],
           "ex": [ex], "not_read": [], "ocr_unread": [], "fetch_failed": []}
    return _derive(step, row)["images"][0]


def test_121_extractor_code_still_wins_and_marks_extract():
    got = _s02e_121(FULL121, f"Mã đơn hàng: {FULL121}")
    assert got["code_ok"] is True and got["code_source"] == "extract" and got["has_code"]


def test_121_the_shop_prefix_answer_falls_back_to_the_verbatim_code_in_the_text():
    """FADS-53235: model answered «30298», the screen text carries the whole code."""
    got = _s02e_121("30298", f"Đơn hàng trên RSA Ecom\nMã đơn hàng: {FULL121}\nĐang xử lý")
    assert got["code_ok"] is True and got["code_source"] == "ocr_text", got


def test_121_two_ticket_codes_in_the_text_stay_ambiguous():
    got = _s02e_121("30298", f"Mã: {FULL121} và {OTHER121}", (FULL121, OTHER121))
    assert got["code_ok"] is False


def test_121_a_foreign_code_in_the_text_does_not_count():
    """R-4: a pending screen of ANOTHER order is still a code mismatch (need_info)."""
    got = _s02e_121("3143810-MOCK-ORDER-555999", "Mã đơn hàng: 3143810-MOCK-ORDER-555999")
    assert got["code_ok"] is False and got["has_code"] is True and got["code_source"] == ""


def test_121_no_code_in_text_and_no_extract_means_no_match():
    got = _s02e_121(None, "Ảnh chụp màn hình khác", kind="other")
    assert got["code_ok"] is False and got["code_source"] == ""


def test_121_the_fallback_is_load_bearing(tmp_path):
    """Drop the ``else t`` arm: the FADS-53235 image goes back to code_ok false."""
    pack = _pack()
    step = _step(pack, "wf_ams_inc_12_1", "s02e_image_rows")
    d = next(x for x in step["params"]["derivations"] if x["as"] == "images")
    old = "for cf in [cn_e if cn_e in col['keys'] else t]"
    assert d["expr"].count(old) == 1
    d["expr"] = d["expr"].replace(old, "for cf in [cn_e if cn_e in col['keys'] else '']")
    got = _s02e_121("30298", f"Mã đơn hàng: {FULL121}", pack=pack)
    assert got["code_ok"] is False


# ── INC-12.2/12.4: 7|8-char suffix + ocr_text fallback (FADS-53236) ─────────────────

def _s02e_122(txn, label, text: str, codes=(FULL122,), pack=None) -> dict:
    step = _step(pack or _pack(), "wf_ams_inc_12_2", "s02e_image_rows")
    ex = {"extraction": {"data": {"image_kind": "pending_status", "txn_code": txn,
                                  "ui_status_label": label, "is_partner": None,
                                  "partner_result": None}}}
    row = {"codes": list(codes), "read": [{"file": "a.png", "text": text}],
           "ex": [ex], "not_read": [], "ocr_unread": [], "fetch_failed": []}
    return _derive(step, row)["images"][0]


def test_122_the_8_char_tail_of_the_ticket_code_counts():
    """FADS-53236: the PIM web screen shows the 8 last characters of the code."""
    got = _s02e_122(FULL122[-8:], "Chưa hoàn tất", f"Chi tiết | Chưa hoàn tất | {FULL122[-8:]}")
    assert got["code_ok"] is True and got["code_match"] == "short8" and got["code"] == FULL122


@pytest.mark.parametrize("tail", [7, 8])
def test_122_a_suffix_needs_the_pending_label(tail):
    assert _s02e_122(FULL122[-tail:], None, f"Chi tiết | {FULL122[-tail:]}")["code_ok"] is False


def test_122_eight_characters_that_are_not_the_tail_do_not_count():
    assert _s02e_122("XBCDEFGH", "Đang xử lý", "Đang xử lý XBCDEFGH")["code_ok"] is False


def test_122_the_verbatim_code_in_the_text_counts_as_ocr_text():
    """Extractor returned nothing but the screen text carries the whole code."""
    got = _s02e_122(None, "Đang xử lý", f"Chi tiết GD\nMã GD: {FULL122}\nĐang xử lý")
    assert got["code_ok"] is True and got["code_match"] == "ocr_text" and got["code"] == FULL122


def test_122_the_8_char_rule_is_load_bearing():
    pack = _pack()
    step = _step(pack, "wf_ams_inc_12_2", "s02e_image_rows")
    d = next(x for x in step["params"]["derivations"] if x["as"] == "images")
    old = " or (len(cn) == 8 and k[-8:] == cn)"
    assert d["expr"].count(old) == 1
    d["expr"] = d["expr"].replace(old, "")
    assert _s02e_122(FULL122[-8:], "Đang xử lý", f"Đang xử lý {FULL122[-8:]}", pack=pack)["code_ok"] is False


# ── INC-12.2/12.4: the workflow-scoped OCR px floor ─────────────────────────────────

def test_122_the_ocr_fetch_px_has_a_2400_floor():
    step = _step(_pack(), "wf_ams_inc_12_2", "s00b_ticket_facts")
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "image_max_px_ocr")
    assert evaluate(expr, {"col": {"image_max_px": 1600}}) == 2400
    assert evaluate(expr, {"col": {"image_max_px": None}}) == 2400
    assert evaluate(expr, {"col": {"image_max_px": 3000}}) == 3000


def test_122_the_attachment_read_uses_the_raised_floor():
    p = _step(_pack(), "wf_ams_inc_12_2", "s02a_jira_get_attachment")["params"]
    assert p["max_px"] == "${s00b_ticket_facts.rows_derived.0.image_max_px_ocr}"
    # INC-12.1 keeps the tenant value untouched
    p1 = _step(_pack(), "wf_ams_inc_12_1", "s02a_jira_get_attachment")["params"]
    assert p1["max_px"] == "${s00b_ticket_facts.rows_derived.0.image_max_px}"
