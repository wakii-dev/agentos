"""#3180 — W7 PII column aliases mean the CUSTOMER's personal data only (spec ams-sr-data-export
R-40, AD-60; owner: «PII = của khách hàng»).

TADS-68934 (run_19840bc59d9c4ad9): columns Vùng, Shop, Tên Shop, ASM, Tên Nhân Viên, SL Đánh Giá,
SL Hài Lòng were read as PII («Tên Nhân Viên» matched «họ tên») ⇒ a BOD confirm was asked for a
staff report. Fix in DATA (table ``ams_pii_column_aliases``): «họ tên» lists customer forms only,
and every class skips a column about shop / cửa hàng / nhân viên / NV / ASM / nhà cung cấp.

Offline: the finished pack's table through ``regex_match`` on the folded column (the block's own
``ib_template.pii_hits`` rule) and one scripted run (test_ams_2613_w7_flow.run). Red when reverted.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN, _fold_text, _regex_match
from services.tests.test_ams_2613_w7_flow import _table, run

TADS_68934 = ["Vùng", "Shop", "Tên Shop", "ASM", "Tên Nhân Viên", "SL Đánh Giá", "SL Hài Lòng"]
STAFF = "NV-MOCK-2603"  # needs a confirm; not BOD


def _classes(column: str) -> list[str]:
    """Every PII class whose alias matches ``column`` — the same test ib_template applies."""
    return [r["pii_class"] for r in _table("ams_pii_column_aliases")
            if _regex_match(_fold_text(column), r["pattern"])]


def test_every_pattern_fits_regex_match():
    for row in _table("ams_pii_column_aliases"):
        assert 0 < len(row["pattern"]) <= _MAX_REGEX_PATTERN, row["pii_class"]


@pytest.mark.parametrize(("column", "pii"), [
    ("Tên khách hàng", "họ tên"), ("Họ và tên", "họ tên"), ("Họ tên", "họ tên"),
    ("SĐT KH", "số điện thoại"), ("Số điện thoại khách hàng", "số điện thoại"),
    ("CCCD", "giấy tờ tùy thân"), ("Địa chỉ khách hàng", "địa chỉ cư trú"),
    ("Email", "email cá nhân"),
])
def test_customer_columns_are_pii(column, pii):
    assert _classes(column) == [pii]


@pytest.mark.parametrize("column", TADS_68934 + [
    "Tên NV", "SĐT shop", "Điện thoại cửa hàng", "Địa chỉ shop", "Email nhân viên",
    "Nhân viên SĐT", "Địa chỉ nhà cung cấp", "SĐT ASM",
])
def test_shop_and_staff_columns_are_not_pii(column):
    assert _classes(column) == []


def test_tads_68934_template_has_no_pii():
    v = run(reporter=STAFF, sheets={"bao-cao.xlsx": TADS_68934})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["sheet_columns"] == TADS_68934
    assert tpl["pii_found"] == [] and tpl["has_pii"] == 0


def test_a_customer_column_still_makes_the_template_pii():
    v = run(reporter=STAFF, sheets={"bao-cao.xlsx": TADS_68934 + ["SĐT KH"]})
    tpl = v["ib_template"]["rows_derived"][0]
    assert tpl["has_pii"] == 1
    assert [h["pii"] for h in tpl["pii_found"]] == ["số điện thoại"]
