"""#3217 (AMS VADS-35640 / VADS-35641): a vaccine order code is EXACTLY 23 digits, not «23 digits starting with 58».

The 58 prefix was a guess (#2086), never confirmed; a real ticket with ``57005377001797256625229`` was asked for an order
code again and again. The format gate blocks only what is certainly wrong (not 23 digits); whether the order exists is
decided by the lookup step, whose «not found» path already exists. Pure-pack test (no DB).

Red when reverted: any ``ams_required_fields`` / ``ams_line_evidence`` order-code pattern or W2 input pattern / derivation
that wants a 58 prefix; a 22- or 24-digit number accepted; the old «bắt đầu bằng 58» wording back in an ask / note / reply.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
W2 = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))

REAL = "57005377001797256625229"  # VADS-35640 / VADS-35641
OLD = "58002486461795769764914"
USE_CASES = {"SR-02.1-VAC": "wf_ams_sr_02_1_vac", "SR-02.2-VAC": "wf_ams_sr_02_2_vac",
             "SR-02.3-VAC": "wf_ams_sr_02_3_vac", "SR-03.1": "wf_ams_sr_03_1"}
OLD_WORDING = "bắt đầu bằng 58"


def _table(pack, name):
    return next(t for t in pack["tables"] if t["name"] == name)


def _rows(use_case):
    return [r for r in _table(W1, "ams_required_fields")["rows"]
            if r["use_case"] == use_case and r["field"] == "order_code"]


def _wf(wid):
    return next(w for w in W2["workflows"] if w["id"] == wid)


def _read(pattern, text):
    """The code a row reads: its ``line_value`` group, else the whole match (a bare pattern)."""
    got = re.search(pattern, text)
    return None if got is None else got.groupdict().get("line_value", got.group(0))


def _text(code):
    """The ticket text as the W1 gate reads it: lower-cased, accent-stripped."""
    return f"so/chung tu: {code}"


@pytest.mark.parametrize("use_case", USE_CASES)
@pytest.mark.parametrize("code", [REAL, OLD])
def test_every_order_code_row_reads_a_23_digit_code_whatever_it_starts_with(use_case, code):
    rows = _rows(use_case)
    assert rows
    for row in rows:
        assert _read(row["pattern"], _text(code)) == code, (use_case, row["tier"], row["pattern"])


@pytest.mark.parametrize("use_case", USE_CASES)
@pytest.mark.parametrize("code", [REAL[:-1], REAL + "1", OLD[:-1], OLD + "1"])
def test_no_order_code_row_reads_a_22_or_24_digit_number(use_case, code):
    for row in _rows(use_case):
        assert not re.search(row["pattern"], _text(code)), (use_case, code, row["pattern"])


def test_the_labelled_row_still_stops_at_a_second_code_on_the_same_line():
    labelled = next(r for r in _rows("SR-02.2-VAC") if not r["tier"])
    assert re.search(labelled["pattern"], _text(REAL))
    assert not re.search(labelled["pattern"], f"so/chung tu: {REAL}, {OLD}")  # two codes on one line stay ambiguous


def test_the_correction_lines_of_the_ticket_read_a_23_digit_code_too():
    rows = [r for r in _table(W1, "ams_line_evidence")["rows"] if r["use_case"] == "SR-02.1-VAC" and r["field"] == "order_code"]
    assert {r["role"] for r in rows} == {"deny", "also"}
    deny = next(r for r in rows if r["role"] == "deny")
    also = next(r for r in rows if r["role"] == "also")
    assert re.search(deny["pattern"], f"{REAL} ghi nham").group("line_value") == REAL
    assert re.search(also["pattern"], f"ma don dung la: {REAL}").group("line_value") == REAL
    assert not re.search(deny["pattern"], f"{REAL[:-1]} ghi nham")


@pytest.mark.parametrize("use_case,wid", USE_CASES.items())
def test_the_w2_input_pattern_is_exactly_23_digits(use_case, wid):
    inp = next(i for i in _wf(wid)["definition"]["inputs"] if i["name"] == "order_code")
    assert inp["pattern"] == "^[0-9]{23}$"
    assert re.fullmatch(inp["pattern"], REAL) and re.fullmatch(inp["pattern"], OLD)
    assert not re.fullmatch(inp["pattern"], REAL[:-1]) and not re.fullmatch(inp["pattern"], REAL + "1")


def test_the_sr031_derivation_reads_the_57_code_from_a_cell_and_from_free_text():
    expr = next(e for e in re.findall(r'"expr": "((?:[^"\\]|\\.)*)"', json.dumps(_wf("wf_ams_sr_03_1")))
                if "regex_findall" in e and "order_code_in" in e)
    expr = json.loads(f'"{expr}"')
    match, findall = re.findall(r"'((?:\^|\(\?<!\[0-9\]\))[^']*\{23\}[^']*)'", expr)[:2]
    assert re.search(match, REAL) and re.search(findall, f"don {REAL}.") and re.search(findall, f"don {OLD}.")
    assert not re.search(findall, f"don {REAL[:-1]}.") and not re.search(findall, f"don {REAL}1.")


def test_no_vaccine_order_rule_still_asks_for_a_58_prefix():
    for use_case in USE_CASES:
        for row in _rows(use_case):
            assert OLD_WORDING not in json.dumps(row, ensure_ascii=False)
            assert "58" not in row["pattern"] and "58" not in row["label"] and "58" not in row["ask"]
    for wid in USE_CASES.values():
        assert OLD_WORDING not in json.dumps(_wf(wid), ensure_ascii=False)
    assert OLD_WORDING not in json.dumps(_table(W2, "ams_w2_conclusions"), ensure_ascii=False)


def test_the_shop_code_patterns_keep_their_58_prefix_it_is_another_fact():
    rows = [r for r in _table(W1, "ams_required_fields")["rows"] if r["field"] == "shop_code"]
    assert rows and any("58[0-9]{3}" in r["pattern"] or "58\\d{3}" in r["pattern"] for r in rows)
