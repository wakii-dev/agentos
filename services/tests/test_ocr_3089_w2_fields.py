"""#3089 Lane B1 — spec document-image-read R-24 (INC-03.1 2.20.0, INC-03.2 2.19.0, pack
0.7.70): a transfer whose OCR text prints the AMS short code «5 digits + one space + 7 digits»
(no 23-digit code) is given the ticket's order code whose tail equals the 7 digits — the suffix
rule ``s02e`` already has (``suffix_min ≤ len(v) ≤ suffix_max``, ``t[-len(v):] == v``), exactly
ONE ticket code, every cluster of the text agreeing on it. Source ``ocr_short``; ``s04i``
passes it on as the confirmation. Fields and image-read steps are unchanged.

The pack's OWN expressions, on the overlay AND the finished pack, both workflows, on pictures
whose fields come from the REAL deterministic checks of the extract op. Synthetic values only.
Each rule is also reverted and the case must then fail.
"""
from __future__ import annotations

import copy

import pytest

from services.tests import test_ams_2368_ocr_extract_code as base
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps
from services.tests.test_ams_2360_system_confirm import CODE, TXN

SHORT = "12345 6875008"                       # 5 + 7, the 7 = the tail of CODE
CODE_B = "99001000000000001234567"            # a second ticket order (tail 1234567)
CODE_TWIN = "99002000000000006875008"         # another order with the SAME 7-digit tail
DETAIL = "chi-tiet-3089.png"
(CK_SHORT, CK_NO_TAIL, CK_AMOUNT, CK_BOTH, CK_TWO_SAME, CK_TWO_DIFF, CK_LONG, CK_STRAY,
 CK_READ) = ("ck-ma-ngan-3089.png", "ck-duoi-la-3089.png", "ck-so-tien-3089.png",
             "ck-23-va-ngan-3089.png", "ck-hai-cum-mot-ma-3089.png",
             "ck-hai-cum-hai-ma-3089.png", "ck-cum-dai-3089.png", "ck-cum-le-3089.png",
             "ck-da-doc-3089.png")
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]


def _ck(content: str | None, **extra) -> dict:
    """A transfer the image read answers with NO order code; ``content`` = «Nội dung»."""
    ocr = {"content": content} if content else {}
    return {"screen": "transfer", "amount": "184.000đ", "paid_at": "12:23 27/10/2026",
            "transaction_ref": TXN, "ocr": ocr, **extra}


IMAGES = {
    CK_SHORT: _ck(SHORT),                                    # spec case (e)
    CK_NO_TAIL: _ck("12345 7777777"),                        # tail of no ticket code
    CK_AMOUNT: _ck("12.345 1.250.000 đ ngày 27-10-2026 lúc 12345 68750"),   # no 5 + 7 cluster
    CK_BOTH: _ck(f"{CODE_B} / {SHORT}"),                     # a 23-digit code AND a short one
    CK_TWO_SAME: _ck(f"{SHORT} / 54321 6875008"),            # two clusters, one ticket code
    CK_TWO_DIFF: _ck(f"{SHORT} / 54321 1234567"),            # two clusters, two ticket codes
    CK_LONG: _ck("12345 68750081"),                          # 5 + 8: not the short shape
    CK_STRAY: _ck("9 12345 6875008"),                        # a digit group right before
    CK_READ: _ck(SHORT, order_code=CODE_B),                  # a code READ on the picture
    DETAIL: {"screen": "detail", "order_number": "6875008", "amount": "184,000 đ",
             "ocr": {"order_number": "12345 6875008"}},      # 5 + 7 on an order_detail
}


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


@pytest.fixture(autouse=True)
def _pictures(monkeypatch):
    monkeypatch.setattr(base, "IMAGES", IMAGES)


def _s02e(steps: dict, *files: str, codes=(CODE,), step: dict | None = None) -> dict:
    return base._s02e(steps, *files, codes=list(codes), step=step)


def _image(rows: dict) -> tuple:
    (img,) = rows["images"]
    return img["code"], img["code_state"], img["code_source"]


# ── R-24: the short code is data of s02e ─────────────────────────────────────

def test_the_short_rule_is_data_and_the_same_in_the_overlay_and_the_pack(pack):
    wf, steps = pack
    data = {d["as"]: d["expr"] for d in steps["s02e_image_rows"]["params"]["derivations"]}
    assert data["short_pattern"] == (
        "'(?<![0-9])(?<![0-9][ \\\\t.\\\\-])[0-9]{5}[ \\\\t][0-9]{7}(?![0-9])"
        "(?![ \\\\t.\\\\-][0-9])'")
    assert "'pattern': col['short_pattern'], 'tail': 1}" in data["ocr_extract"]
    assert "t[-len(v):] == v" in data["fields_raw"]          # the suffix rule, reused
    assert "col['suffix_min']" in data["fields_raw"] and "col['suffix_max']" in data["fields_raw"]
    names = {"short_pattern", "ocr_extract", "fields_raw", "images"}
    both = [{d["as"]: d["expr"] for d in _wf_steps(p, wf)["s02e_image_rows"]["params"]
             ["derivations"] if d["as"] in names} for p in (W2, W2_OVERLAY)]
    assert set(both[0]) == names and both[0] == both[1]


def test_e_the_short_code_whose_tail_is_a_ticket_code_is_that_code(pack):
    _wf, steps = pack
    rows = _s02e(steps, CK_SHORT, codes=[CODE_B, CODE])
    (f,) = rows["fields_raw"]
    assert f["extracted"] == ["order_code"] and f["d"]["order_code"] == CODE
    assert (f["ev"]["order_code"]["status"], f["ev"]["order_code"]["source"]) == (
        "verified", "ocr_short")
    assert _image(rows) == (CODE, "valid", "ocr_short")
    assert rows["unconfirmed"] == [] and [u["file"] for u in rows["usable"]] == [CK_SHORT]


def test_e_the_order_is_confirmed_by_the_short_code(pack):
    _wf, steps = pack
    got = base._s04i(steps, CK_SHORT, DETAIL)
    assert [i["confirm"] for i in got["s04i"]["usable_all"]] == ["ocr_short"]
    assert (got["fact"]["state"], got["fact"]["pay_flag"]) == ("ok", "yes")
    # red when reverted: s04i does not know the source ⇒ it calls it a plain OCR confirmation
    off = base._patched(steps["s04i_order_facts"], "usable_all",
                        "['ocr_extract', 'reread', 'ocr_short']", "['ocr_extract', 'reread']")
    rows = _s02e(steps, CK_SHORT)
    usable = _derive(_only(off, "usable_all"), {"usable": rows["usable"], "sys_confirmed": []})
    assert [i["confirm"] for i in usable["usable_all"]] == ["ocr"]


def _only(step: dict, name: str) -> dict:
    """A copy of ``step`` keeping the one derivation ``name`` (its own inputs are given)."""
    step = copy.deepcopy(step)
    step["params"]["derivations"] = [d for d in step["params"]["derivations"]
                                     if d["as"] == name]
    return step


def test_e_red_when_the_short_row_is_removed(pack):
    _wf, steps = pack
    off = base._patched(steps["s02e_image_rows"], "ocr_extract",
                        ", {'field': 'order_code', 'kinds': ['transfer'], "
                        "'pattern': col['short_pattern'], 'tail': 1}", "")
    assert _image(_s02e(steps, CK_SHORT, step=off)) == ("", "none", "")


@pytest.mark.parametrize("ck, codes", [
    (CK_NO_TAIL, [CODE]),                # the 7 digits are the tail of no ticket code
    (CK_SHORT, []),                      # no ticket code at all
    (CK_SHORT, [CODE, CODE_TWIN]),       # two ticket codes with the same tail
    (CK_AMOUNT, [CODE]),                 # an amount, a date, 5 + 5 digits: no 5 + 7 cluster
    (CK_TWO_DIFF, [CODE, CODE_B]),       # two clusters pointing at two ticket codes
    (CK_LONG, [CODE]),                   # 5 + 8 digits
    (CK_STRAY, [CODE]),                  # the cluster is the tail of a longer digit group
])
def test_a_short_code_that_does_not_name_one_ticket_order_is_not_taken(pack, ck, codes):
    _wf, steps = pack
    rows = _s02e(steps, ck, codes=codes)
    assert rows["fields_raw"][0]["extracted"] == []
    assert _image(rows) == ("", "none", "")


def test_a_ticket_code_listed_twice_is_one_code(pack):
    _wf, steps = pack
    assert _image(_s02e(steps, CK_SHORT, codes=[CODE, CODE]))[0] == CODE


def test_two_clusters_naming_the_same_ticket_code_are_one_value(pack):
    _wf, steps = pack
    assert _image(_s02e(steps, CK_TWO_SAME, codes=[CODE, CODE_B])) == (CODE, "valid",
                                                                       "ocr_short")


def test_red_when_the_tail_is_not_compared_with_the_ticket_codes(pack):
    _wf, steps = pack
    off = base._patched(steps["s02e_image_rows"], "fields_raw", "and t[-len(v):] == v]",
                        "]")
    assert _image(_s02e(steps, CK_NO_TAIL, step=off))[0] == CODE


def test_red_when_the_suffix_bounds_are_not_applied(pack):
    """The bounds are the step's own ``suffix_min`` / ``suffix_max``: a bound above 7 turns
    the rule off."""
    _wf, steps = pack
    off = base._with(steps["s02e_image_rows"], "suffix_min", "8")
    assert _image(_s02e(steps, CK_SHORT, step=off)) == ("", "none", "")


def test_red_when_two_ticket_codes_of_one_tail_are_accepted(pack):
    _wf, steps = pack
    off = base._patched(steps["s02e_image_rows"], "fields_raw",
                        "len([h for h in hs if len(h) != 1]) == 0",
                        "len([h for h in hs if len(h) == 0]) == 0")
    off = base._patched(off, "fields_raw", "if len(h) == 1 and h[0] not in",
                        "if len(h) >= 1 and h[0] not in")
    assert _image(_s02e(steps, CK_SHORT, codes=[CODE, CODE_TWIN], step=off))[0] == CODE


def test_the_23_digit_rule_wins_over_the_short_code(pack):
    _wf, steps = pack
    rows = _s02e(steps, CK_BOTH, codes=[CODE, CODE_B])
    assert _image(rows) == (CODE_B, "valid", "ocr_extract")
    # red when reverted: with the 23-digit row gone the short code names the OTHER order
    off = base._patched(steps["s02e_image_rows"], "ocr_extract",
                        "{'field': 'order_code', 'kinds': ['transfer'], "
                        "'pattern': col['code_pattern']}, ", "")
    assert _image(_s02e(steps, CK_BOTH, codes=[CODE, CODE_B], step=off)) == (
        CODE, "valid", "ocr_short")


def test_a_code_read_on_the_picture_is_never_replaced_by_the_short_code(pack):
    _wf, steps = pack
    rows = _s02e(steps, CK_READ, codes=[CODE, CODE_B])
    assert rows["fields_raw"][0]["extracted"] == []
    assert rows["images"][0]["code_source"] != "ocr_short"
    assert rows["images"][0]["code"] in ("", CODE_B)


def test_the_short_code_is_not_applied_to_an_order_detail_picture(pack):
    _wf, steps = pack
    rows = _s02e(steps, DETAIL)
    (f,) = rows["fields_raw"]
    assert f["extracted"] == [] and not f["d"].get("order_code")
    # red when reverted: a row that also lists the detail kind fills it
    off = base._patched(steps["s02e_image_rows"], "ocr_extract",
                        "'kinds': ['transfer'], 'pattern': col['short_pattern']",
                        "'kinds': ['transfer', 'order_detail'], 'pattern': col['short_pattern']")
    assert _s02e(steps, DETAIL, step=off)["fields_raw"][0]["extracted"] == ["order_code"]


def test_only_the_first_scan_chars_of_the_text_are_read(pack):
    _wf, steps = pack
    off = base._with(steps["s02e_image_rows"], "scan_chars", "40")
    assert _image(_s02e(steps, CK_SHORT, step=off)) == ("", "none", "")


def test_the_new_expressions_fit_the_engine_limits(pack):
    from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH

    _wf, steps = pack
    for sid in ("s02e_image_rows", "s04i_order_facts"):
        for d in steps[sid]["params"]["derivations"]:
            assert len(d["expr"]) < MAX_EXPRESSION_LENGTH, (sid, d["as"])
