"""#2088 SR-02.3 VAC (VADS): the keyword row sends a «check the e-invoice of the vaccine order» ticket of project VADS to
``SR-02.3-VAC`` and keeps Pay_Core / pharmacy / report / examination-ticket tickets out of it, in every diacritic spelling.

The pharmacy invoice use case SR-22.3 (TADS) and the promotion / operation-log use cases SR-02.2-VAC / SR-02.1-VAC keep their
tickets. A VADS ticket that checks the promotion AND the e-invoice («Check KM và xuất HĐĐT») now reaches SR-02.3-VAC: SR-02.2-VAC
excludes invoice words, so before #2088 it reached no vaccine use case.

Red when reverted: with the ``none_of`` entry removed the Pay_Core / pharmacy / report / examination-ticket texts below route here;
with the row removed the vaccine invoice titles reach no use case.
"""
from __future__ import annotations

import pytest

from services.tests import test_ams_2077_sr223_routing as routing

VAC = "SR-02.3-VAC"
A = "58032873381795656441390"
ROUTE_HERE = [  # the CI ticket wording first, then the spellings and verbs of the other VADS tickets
    f"Kiểm tra xuất hóa đơn điện tử đơn {A}", f"Kiểm tra xuất hoá đơn điện tử đơn {A}", f"Check HĐĐT đơn {A}", f"check hddt don {A}",
    f"kiem tra hoa don dien tu don {A}", f"Xuất VAT đơn tiêm {A}", f"Kiểm tra hoá đơn điện tử đơn tiêm {A}", f"Check xuất HĐ đơn {A}",
    f"Đơn {A} đã xuất hóa đơn chưa", f"Check KM và xuất HĐĐT đơn {A}", f"Hỗ trợ lấy hóa đơn điện tử đơn {A}",
]
STAY_OUT = [  # never SR-02.3-VAC (the route each reaches is not asserted here, only that it is not this one)
    f"Check HĐĐT đơn Pay_Core.00908 {A}", "Kiểm tra hóa đơn điện tử đơn thuốc", "Kiem tra hoa don dien tu don thuoc",
    "Xuất hóa đơn đơn hàng nhà thuốc Long Châu", "Xem báo cáo hóa đơn điện tử tháng 11", "Xem bao cao xuat hoa don thang 11",
    "Kiểm tra hóa đơn phiếu khám TK58105007441794017173936",
]
OTHERS = [  # the other vaccine use cases keep their tickets / use case vaccine khác giữ phiếu của mình
    (f"Check KM đơn {A}", "SR-02.2-VAC"), (f"Kiểm tra khuyến mãi đơn {A}", "SR-02.2-VAC"),
    (f"Check thao tác trên đơn {A}", "SR-02.1-VAC"), ("Kiem tra thao tac trong don vaccine", "SR-02.1-VAC"),
]


def _rules(rows=None):
    return routing._table("ams_use_case_keywords")["rows"] if rows is None else rows


def _use_case(project, text, rules=None):
    return routing._derived(f"{project}-1", text, _rules(rules))["use_case"]


@pytest.mark.parametrize("text", ROUTE_HERE)
def test_an_e_invoice_check_ticket_of_vads_routes_to_the_invoice_workflow(text):
    assert _use_case("VADS", text) == VAC


@pytest.mark.parametrize("text", STAY_OUT)
def test_pay_core_pharmacy_report_and_examination_tickets_never_route_here(text):
    assert _use_case("VADS", text) != VAC


def test_the_pay_core_invoice_ticket_still_goes_to_the_payment_error_use_case():
    assert _use_case("VADS", f"Check HĐĐT đơn Pay_Core.00908 {A}") == "INC-11.1"


@pytest.mark.parametrize(("text", "use_case"), OTHERS)
def test_the_promotion_and_operation_log_tickets_stay_where_they_were(text, use_case):
    assert _use_case("VADS", text) == use_case


def test_the_cho_don_of_a_title_is_not_read_as_hoa_don():
    assert _use_case("VADS", f"Kiểm tra chương trình khuyến mãi áp cho đơn {A}") == "SR-02.2-VAC"  # «cho đơn» contains «ho đơn»


@pytest.mark.parametrize("project", ["TADS", "FADS"])
@pytest.mark.parametrize("text", ROUTE_HERE)
def test_other_projects_are_not_touched_the_row_belongs_to_vads(project, text):
    assert _use_case(project, text) != VAC


def test_the_pharmacy_invoice_ticket_of_tads_stays_with_sr223():
    assert _use_case("TADS", f"Kiểm tra hóa đơn điện tử đơn {A}") == "SR-22.3"


def test_the_row_is_one_vads_row_of_weight_two_with_one_exclusion_set():
    rows = [r for r in _rules() if r["use_case"] == VAC]
    assert len(rows) == 1 and rows[0]["project"] == "VADS" and rows[0]["weight"] == 2
    assert len(rows[0]["all_of"]) == 1 and len(rows[0]["none_of"]) == 1
    assert all(len(p) <= 200 for p in rows[0]["all_of"] + rows[0]["none_of"])


def test_removing_the_exclusions_routes_the_other_tickets_here():
    stripped = [dict(r, none_of=[]) if r["use_case"] == VAC else r for r in _rules()]
    leaked = [t for t in STAY_OUT if _use_case("VADS", t, stripped) == VAC]
    assert len(leaked) >= 5, leaked


def test_removing_the_row_leaves_the_vaccine_invoice_titles_without_this_use_case():
    without = [r for r in _rules() if r["use_case"] != VAC]
    assert not any(_use_case("VADS", t, without) == VAC for t in ROUTE_HERE)
    assert _use_case("VADS", ROUTE_HERE[0], without) != VAC


def test_use_case_row_route_and_fields_are_data():
    route = [r for r in routing._table("ams_use_case_routes")["rows"] if r["use_case"] == VAC]
    assert route == [{"use_case": VAC, "workflow_id": "wf_ams_sr_02_3_vac", "needs_confirmation": 0, "concludes": True}]
    fields = [r for r in routing._table("ams_use_case_fields")["rows"] if r["use_case"] == VAC]
    sr022 = [dict(r, use_case=VAC) for r in routing._table("ams_use_case_fields")["rows"] if r["use_case"] == "SR-02.2-VAC"]
    assert fields == sr022 and len(fields) == 1
    pharmacy = [r for r in routing._table("ams_use_case_routes")["rows"] if r["use_case"] == "SR-22.3"]
    assert pharmacy and pharmacy[0]["workflow_id"] == "wf_ams_sr_22_3"  # the pharmacy row is untouched
