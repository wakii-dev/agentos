"""#2823 T-13 — W2 INC-03.1 2.19.0 / INC-03.2 2.18.0 declare the field contracts of
ocr-core-quality R-11 / R-5b / R-6b on ``s02d_image_fields``:

* ``order_code`` — ``code`` + ``pattern`` ``\\d{23}`` (the pack's own SO regex length);
* ``transaction_ref`` — ``code`` + ``pattern`` ``\\d{8,20}|(?=[0-9]*[A-Za-z])[0-9A-Za-z]{8,32}``
  (the reviewed golden references: 10–18 digits, or 16–32 letters and digits). Two references
  read as one (19 + 19 digits) is not one reference, and a 23-digit ORDER code is not a
  transaction reference — the ticket's codes (source (c)) are not scoped to a field, so a
  pattern accepting them would let an empty reference be re-read and promoted to one;
* ``paid_at`` — ``datetime`` (ISO date and time, or the time of day alone).

The finished pack and the authoring overlay declare the same step. ``s02e_image_rows``
reads an ISO ``paid_at`` with its existing ``pat_c``. All values are synthetic.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

from services.runtime.ai.eval.extraction_validation import SHAPE, validate_extraction_result
from services.runtime.ai.eval.grounding import datetime_iso
from services.runtime.ai.extraction_contract import matches_pattern, validate_field_config
from services.tests.test_ams_2158_inc03_unviewable_order_code import W2, W2_OVERLAY, WORKFLOWS
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

STEP = "s02d_image_fields"
ORDER_PATTERN, REF_PATTERN = r"\d{23}", r"\d{8,20}|(?=[0-9]*[A-Za-z])[0-9A-Za-z]{8,32}"
_LIMITS = SimpleNamespace(extract_max_fields=50, extract_max_field_name_chars=128,
                          extract_max_instruction_chars=500)  # ExtractionSettings defaults


def _fields(path, wf: str) -> dict[str, dict]:
    return {f["name"]: f for f in _wf_steps(path, wf)[STEP]["params"]["fields"]}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_s02d_declares_the_t13_field_contracts_in_the_finished_pack_and_the_overlay(wf):
    finished = _fields(W2, wf)
    assert (finished["order_code"]["type"], finished["order_code"]["pattern"]) == (
        "code", ORDER_PATTERN)
    assert (finished["transaction_ref"]["type"], finished["transaction_ref"]["pattern"]) == (
        "code", REF_PATTERN)
    assert finished["paid_at"]["type"] == "datetime" and "pattern" not in finished["paid_at"]
    assert json.dumps(_wf_steps(W2, wf)[STEP]["params"], sort_keys=True) == json.dumps(
        _wf_steps(W2_OVERLAY, wf)[STEP]["params"], sort_keys=True)
    # the platform accepts the declaration (a bad pattern / type fails at load)
    validate_field_config(list(finished.values()), limits=_LIMITS)


def test_the_order_code_pattern_is_the_packs_own_so_length():
    text = W2.read_text(encoding="utf-8")
    assert "(?<![0-9])[0-9]{23}(?![0-9])" in text  # the SO regex the pack already scans with
    so = {"pattern": ORDER_PATTERN}
    assert matches_pattern(so, "99001000000000000000330")
    assert matches_pattern(so, "99001 0000000000 0000-0330")  # separators are not the code
    assert not matches_pattern(so, "9900100000000000000033")  # 22 digits
    assert not matches_pattern(so, "990010000000000000003301")  # 24 digits


@pytest.mark.parametrize("ref, ok", [
    ("1234567890", True), ("FT26123456789012", True), ("123456789012345678", True),
    ("ab12cd34ef56gh78ij90kl12mn34op56", True), ("TF-MOCK-0301-2", True),
    ("1234567890123456789", True),  # one 19-digit reference
    ("1234567890123456789" "9876543210987654321", False),  # two references read as one
    ("99001000000000000000330", False),  # a 23-digit order code, the ticket's candidate (c)
    ("1234567", False), ("FT/2612", False), ("FT" + "1" * 31, False),
])
def test_the_transaction_ref_pattern(ref, ok):
    assert matches_pattern({"pattern": REF_PATTERN}, ref) is ok


def test_a_wrong_shape_is_held_with_reason_shape():
    fields = validate_field_config([dict(f) for f in _fields(W2, WORKFLOWS[0]).values()
                                    if f["name"] in ("order_code", "transaction_ref")],
                                   limits=_LIMITS)
    concat = "1234567890123456789" "9876543210987654321"
    source = f"Mã GD {concat}\nMã đơn 9900100000000000000033"
    out = validate_extraction_result(source, {
        "data": {"order_code": "9900100000000000000033", "transaction_ref": concat},
        "evidence": {"order_code": {"source_span": {"quote": "9900100000000000000033"}},
                     "transaction_ref": {"source_span": {"quote": concat}}}}, fields)
    assert out["data"] == {"order_code": None, "transaction_ref": None}
    assert {e["reason"] for e in out["evidence"].values()} == {SHAPE}


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("written, iso", [
    ("10:04 04/11/2026", "2026-11-04T10:04:00"), ("04/11/2026 10:04:31", "2026-11-04T10:04:31"),
])
def test_s02e_reads_the_iso_paid_at_with_its_existing_pattern(wf, written, iso):
    """The value s02d now stores (``datetime_iso``) is the ``pat_c`` shape s02e already
    turns into ``YYYY-MM-DDTHH:MM:SS`` (seconds ``00`` when absent)."""
    exprs = {d["as"]: d["expr"] for d in _wf_steps(W2, wf)["s02e_image_rows"]["params"][
        "derivations"]}
    pat_c, pat_ok = (exprs[k].strip("'").replace("\\\\", "\\") for k in ("pat_c", "pat_ok"))
    m = re.search(pat_c, datetime_iso(written))
    assert m is not None
    built = f"{m.group(1)}-{m.group(2)}-{m.group(3)}T{m.group(4)}:{m.group(5)}:{m.group(7) or '00'}"
    assert built == iso and re.match(pat_ok, built)
