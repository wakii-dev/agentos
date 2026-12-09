"""#2945 (spec ams-inc-12-ams-feedback; E2E 09/12 FADS-53371 / 53375) — wf_ams_inc_12_2 1.7.1.

The extractor sometimes returns the transaction code with the masked time glued behind it
(«6098224 16:***»). ``s02e_image_rows`` used to drop the spaces, read «609822416:***», match
neither the whole code nor its 7 / 8 last digits, and a ticket that had everything asked the
requester again (``need_info``). The shipped expression now falls back to the FIRST token when
it is 7 or 8 digits (same rules after that: pending label on the image, exactly one ticket code).
Offline: the shipped pack's own ``s02e_image_rows`` expression.
Red when reverted: every positive case below (1.7.0 gave ``code_ok = False``).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs"
W3 = "ams-w3-finance-reconciliation"
INC122 = "wf_ams_inc_12_2"
FULL = "31438" + "0" * 12 + "6098224"          # 24 digits, 7 last = 6098224
LABEL = "Chưa hoàn tất"


def _step(rel: str = f"{W3}.json") -> dict:
    wf = next(w for w in json.loads((PACKS / rel).read_text(encoding="utf-8"))["workflows"]
              if w["id"] == INC122)
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s02e_image_rows")


def _image(txn: str, text: str | None = None, label: str = LABEL,
           codes: list[str] | None = None, rel: str = f"{W3}.json") -> dict:
    ex = {"extraction": {"data": {"image_kind": "pending_status", "txn_code": txn,
                                  "ui_status_label": label}}}
    text = f"Chi tiết giao dịch\nMã giao dịch: {txn}\nTổng thanh toán 1\n{label}" if text is None else text
    col = {"read": [{"file": "a.png", "text": text}], "ex": [ex], "not_read": [],
           "ocr_unread": [], "fetch_failed": [], "codes": codes or [FULL]}
    for d in _step(rel)["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col["images"][0]


@pytest.mark.parametrize("txn, match", [
    ("6098224 16:***", "short7"),            # FADS-53371 / 53375: the time glued behind the code
    ("6098224", "short7"),                   # the clean code: unchanged
    ("6098224\n16:***", "short7"),
    (" 6098224 16:*** ", "short7"),
    ("06098224 16:***", "short8"),           # 8 last digits (PIM web screen)
    (FULL, "full"),
])
def test_a_masked_time_behind_the_code_still_matches(txn, match):
    got = _image(txn)
    assert got["code_ok"] is True and got["code"] == FULL and got["code_match"] == match, got


def test_the_shipped_pack_and_the_overlay_carry_the_same_expression():
    ship = {d["as"]: d["expr"] for d in _step()["params"]["derivations"]}
    over = json.loads((PACKS / f"authoring/{W3}.json").read_text(encoding="utf-8"))
    assert "for cn0 in [" in ship["images"]
    assert json.dumps(ship["images"], ensure_ascii=False)[1:-1] in json.dumps(over, ensure_ascii=False)


@pytest.mark.parametrize("txn, label, codes", [
    ("6098224 16:***", "Hoàn tất", [FULL]),                  # no pending label ⇒ still no match
    ("6098224 16:***", "", [FULL]),
    # «1234567 6098224» (first cluster is another 7-digit number) moved to test_ams_2950: since 1.7.2 the
    # OCR text itself carries the ticket tail 6098224, so the code is matched from the screen (ocr_digits)
    ("1111224 16:***", LABEL, [FULL]),                       # a 7-digit number that is not the tail
    ("609822 16:***", LABEL, [FULL]),                        # 6 digits
    ("123456789 16:***", LABEL, [FULL]),                     # 9 digits
    ("ABCDEFG 16:***", LABEL, [FULL]),                       # not digits
])
def test_nothing_else_is_loosened(txn, label, codes):
    text = f"Mã giao dịch: {txn}\n{label}"
    assert _image(txn, text, label, codes)["code_ok"] is False


def test_a_tail_shared_by_two_ticket_codes_matches_none():
    other = "31438" + "0" * 12 + "0098224"              # a second ticket code with another tail
    assert _image("6098224 16:***", codes=[FULL, other])["code_ok"] is True
    clash = "31439" + "0" * 12 + "6098224"               # same last 7 as FULL ⇒ ambiguous
    assert _image("6098224 16:***", codes=[FULL, clash])["code_ok"] is False


def test_the_previous_shipped_rule_is_unchanged_for_other_texts():
    # the whole code found in the OCR text, extractor returned junk: still the OCR-text fallback
    got = _image("???", f"Mã {FULL}\n{LABEL}")
    assert got["code_ok"] is True and got["code_match"] == "ocr_text"
