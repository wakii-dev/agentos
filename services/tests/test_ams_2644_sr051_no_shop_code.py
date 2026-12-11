"""#2644 — SR-05.1 1.7.1: a ticket with several shop codes reaches SR-05.1 without ``shop_code``.

Live 02/12 (dev EKS, TADS-68012, KSNH table of 3 rows): W1-01 hands ONE shop code, finds none on a ticket
with several (``shop_code: null``), and the hand-over to SR-05.1 1.7.0 was refused
(``HandoffInputInvalid: thiếu đầu vào bắt buộc 'shop_code'``). 1.7.1: the input is optional and the lookup
derives ``code0`` = the handed code, else the code of the table's first row. Offline: the shipped pack and
the real ``column_derive`` op; the end-to-end runs are the golden cases ``sr05_n_*without_shop_code*`` and
``sr05_n_no_table_no_shop_code_writes_nothing``.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2504_sr051_ksnh import _row, _ticket
from services.tests.test_dsms_aegis_w6_guards import _lookup, _workflow

CODE0 = "${s01c_lookup.rows_derived.0.code0}"


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}


def test_shop_code_is_optional_so_the_hand_over_is_not_refused():
    from services.runtime.triggers.targets import SpawnRefused  # noqa: F401  (the refusal this avoids)

    spec = next(i for i in _workflow("wf_ams_sr_05_1")["definition"]["inputs"] if i["name"] == "shop_code")
    assert spec["required"] is False
    assert spec["pattern"] == "^(8[0-9]{4}|58[0-9]{3})$"  # a handed code is still checked
    assert _steps()["s01c_lookup"]["inputs"]["rows"][0]["shop_code"] == "${shop_code?}"


@pytest.mark.parametrize("handed", [None, ""])
def test_without_a_handed_code_every_row_of_the_table_is_a_shop(handed):
    got = _lookup(shop_code=handed, description=_ticket(_row("89997"), _row("89998"), _row("58998")))
    assert got["code0"] == "89997"
    assert got["codes"] == ["89997", "89998", "58998"]
    assert [s["code"] for s in got["shops"]] == ["89997", "89998", "58998"]
    assert [s["connector"] for s in got["shops"]] == ["L9997", "L9998", "VX998"]
    assert got["connector"] == "L9997"  # the first shop's suggestion on the card


def test_without_a_handed_code_one_row_is_that_shop():
    got = _lookup(shop_code=None, description=_ticket(_row("58998")))
    assert (got["code0"], got["codes"], got["connector"]) == ("58998", ["58998"], "VX998")
    assert got["shop_lookup"] == [{"code": "58998", "monitorEmail": "m@example.com"}]


def test_without_a_handed_code_and_without_a_table_nothing_is_a_shop():
    got = _lookup(shop_code=None, description="Nhờ team tạo shop mới giúp em.")
    assert (got["code0"], got["codes"], got["shops"], got["connector"]) == ("", [], [], "")


def test_a_handed_code_behaves_as_in_1_7_0():
    two = _ticket(_row("89913"), _row("89914"))
    assert _lookup(shop_code="89913", description=two)["codes"] == ["89913", "89914"]
    assert _lookup(shop_code="89999", description=two)["codes"] == []  # not the table's first row
    one = _lookup(shop_code="89903", description="Nhờ team tạo shop 89903.")
    assert (one["code0"], one["codes"]) == ("89903", ["89903"])


def test_every_reader_of_the_first_shop_code_reads_code0():
    steps = _steps()
    # 1.9.1 (#2672): the summary lists every shop of s01c's shop list (shop 1 = code0) via s01h / s01j
    assert steps["s02_approval"]["payload"]["summary"] == "${s01j_card_text.rows_derived.0.shops_text}"
    assert steps["s01h_cur_plan"]["inputs"]["rows"][0]["shops"] == "${s01c_lookup.rows_derived.0.shops}"
    assert steps["s06d_rows_in"]["inputs"]["rows"][0]["shop_code"] == CODE0
    # no step reads the raw input any more except the lookup itself
    for sid, step in steps.items():
        if sid != "s01c_lookup":
            assert "${shop_code}" not in json.dumps(step, ensure_ascii=False), sid


def test_no_code_at_all_is_a_said_reason_never_a_silent_skip():
    steps = _steps()
    rows_in = next(d["expr"] for d in steps["s06d_rows_in"]["params"]["derivations"] if d["as"] == "list")
    assert "'no_shop_code' if cell_text(col['shop_code']) == ''" in rows_in
    reason = next(d["expr"] for d in steps["s06e_result"]["params"]["derivations"] if d["as"] == "shop_reason")
    assert "shop_state == 'no_shop_code'" in reason and "chưa đọc được mã shop trên ticket" in reason


def test_sr_05_1_is_bumped():
    assert _workflow("wf_ams_sr_05_1")["version"] == "1.11.1"  # 1.10.0: #2924 issue_type_to; 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
