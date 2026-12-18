"""#2087 SR-02.2 VAC (VADS): the keyword rows send a «check the promotion on the order» ticket of project VADS to ``SR-02.2-VAC`` and
keep invoice / VAT / Pay_Core / error / configuration / report / examination-ticket tickets out of it, in every diacritic spelling.
A bare KM code (``KM-dddd-dddd`` alone) is NOT a keyword (review decision: it stole configuration, report and stock tickets).

Measured 2026-11-29 on the real titles of the VADS promotion tickets (handoff report-ams-answers.md: 34239 / 34567 / 34231), on the
texts of the reviewer's routing script (design022 review, rt.py) and on the summary+description texts of
services/tests/fixtures/workflow_golden/*.jsonl × VADS / TADS / FADS: TADS and FADS: 0 changes; VADS: only texts that check a promotion.

Red when reverted: with the ``none_of`` entries removed the invoice / Pay_Core / report texts below route here; with the bare-code row
(the dropped K4) put back a ticket that only names a KM code is stolen.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests import test_ams_2077_sr223_routing as routing

VAC, VAC21 = "SR-02.2-VAC", "SR-02.1-VAC"
A = "58032873381795656441390"
ROUTE_HERE = [  # the real titles first (34239, 34567, 34231), then the spellings and verbs the reviewer measured
    f"Check thao tác chọn KM trên đơn {A}", "Kiểm tra thao tác chọn KM/khuyến mãi", "[58220] Kiểm tra đơn hàng user có chọn khuyến mãi KM-0926-0064 hay không",
    f"Kiểm tra khuyến mãi đơn {A}", f"Kiểm tra khuyến mại đơn {A}", f"kiem tra khuyen mai don {A}", f"Check KM đơn {A}", f"check km don {A}",
    f"Xem CTKM đơn {A}", f"Check CT KM đơn {A}", f"Kiểm tra chương trình khuyến mãi áp cho đơn {A}", f"Đơn {A} sao không áp KM-1126-0029",
    f"Check log user chọn KM trên đơn {A}", "Check KM-1126-9999 có tồn tại không", "Check thông tin khuyến mãi", f"Check thao tác user chọn khuyến mãi đơn {A}",
]
STAY_OUT = [  # never SR-02.2-VAC (the route each reaches is not asserted here, only that it is not this one)
    f"Check voucher đơn {A}", f"Kiểm tra mã giảm giá đơn {A}", f"Check mã ưu đãi đơn {A}", f"Đơn {A} KM-1126-0029", "Hỗ trợ tạo KM mới KM-1126-0030",
    "Gia hạn khuyến mãi KM-1126-0029 đến 31/12", "Xem lại cấu hình KM-1126-0029 trên hệ thống", f"Xuất HĐ cho đơn có áp KM {A}",
    f"Kiểm tra xuất hóa đơn đơn có khuyến mãi {A}", f"Check HĐ đơn có KM {A}", f"Kiểm tra VAT đơn có KM {A}", f"Không tạo được đơn do KM {A}",
    "Xem báo cáo doanh thu theo khuyến mãi tháng 11", "Kiểm tra tồn kho KM quà tặng", "Kiểm tra khuyến mãi phiếu khám TK58105007441794017173936",
    f"Hỗ trợ lấy hóa đơn điện tử đơn {A}", f"Check KM và xuất hoá đơn đơn {A}", f"Check KM và xuất hoa don don {A}", f"Check KM và xuất HĐĐT đơn {A}",
    "Lỗi không chọn được khuyến mãi khi tạo đơn", f"Check KM đơn Pay_Core.00908 {A}",
    "Kiểm tra khuyến mãi đơn thuốc", "Xem khuyến mãi đơn hàng nhà thuốc", "Kiem tra khuyen mai don thuoc", "Check KM đơn nhà thuốc Long Châu",  # pharmacy texts (SR-22.2 lives there)
]
SR021 = [f"Check thao tác trên đơn {A}", "[] Kiểm tra đơn do user nào hoàn tất", "Kiem tra thao tac trong don vaccine"]  # the operation-log use case keeps its tickets


def _rules(rows=None):
    return routing._table("ams_use_case_keywords")["rows"] if rows is None else rows


def _use_case(project, text, rules=None):
    return routing._derived(f"{project}-1", text, _rules(rules))["use_case"]


@pytest.mark.parametrize("text", ROUTE_HERE)
def test_a_promotion_check_ticket_of_vads_routes_to_the_promotion_workflow(text):
    assert _use_case("VADS", text) == VAC


@pytest.mark.parametrize("text", STAY_OUT)
def test_invoice_vat_pay_core_configuration_report_and_bare_code_tickets_never_route_here(text):
    assert _use_case("VADS", text) != VAC


def test_the_pay_core_promotion_ticket_still_goes_to_the_payment_error_use_case():
    assert _use_case("VADS", f"Check KM đơn Pay_Core.00908 {A}") == "INC-11.1"


@pytest.mark.parametrize("text", SR021)
def test_the_operation_log_tickets_stay_with_sr021(text):
    assert _use_case("VADS", text) == VAC21


def test_the_cho_don_of_a_title_is_not_read_as_hoa_don():
    assert _use_case("VADS", f"Kiểm tra chương trình khuyến mãi áp cho đơn {A}") == VAC  # «cho đơn» contains «ho đơn»


@pytest.mark.parametrize("project", ["TADS", "FADS"])
@pytest.mark.parametrize("text", ROUTE_HERE)
def test_other_projects_are_not_touched_the_rows_belong_to_vads(project, text):
    assert _use_case(project, text) != VAC


def test_the_rows_are_three_vads_rows_of_weight_two_with_one_shared_exclusion_set_and_no_bare_code_row():
    rows = [r for r in _rules() if r["use_case"] == VAC]
    assert len(rows) == 3 and {r["project"] for r in rows} == {"VADS"} and {r["weight"] for r in rows} == {2}
    assert rows[0]["none_of"] == rows[1]["none_of"] == rows[2]["none_of"] and len(rows[0]["none_of"]) == 2
    assert all(len(p) <= 200 for r in rows for p in r["all_of"] + r["none_of"])
    assert not any("km-" in p.lower() and "\\d{4}-\\d{4}" in p for r in rows for p in r["all_of"])  # K4 is gone


def test_removing_the_exclusions_routes_the_other_tickets_here():
    stripped = [dict(r, none_of=[]) if r["use_case"] == VAC else r for r in _rules()]
    leaked = [t for t in STAY_OUT if _use_case("VADS", t, stripped) == VAC]
    assert len(leaked) >= 6, leaked


def test_putting_the_bare_code_row_back_steals_a_ticket_that_only_names_a_code():
    k4 = {"use_case": VAC, "all_of": [r"\bKM-\d{4}-\d{4}\b"], "none_of": [], "weight": 2, "project": "VADS"}
    stolen = [t for t in STAY_OUT if _use_case("VADS", t, _rules() + [k4]) == VAC]
    assert f"Đơn {A} KM-1126-0029" in stolen and "Hỗ trợ tạo KM mới KM-1126-0030" in stolen, stolen


def test_use_case_row_route_and_fields_are_data():
    route = [r for r in routing._table("ams_use_case_routes")["rows"] if r["use_case"] == VAC]
    assert route == [{"use_case": VAC, "workflow_id": "wf_ams_sr_02_2_vac", "needs_confirmation": 0, "concludes": True}]
    fields = [r for r in routing._table("ams_use_case_fields")["rows"] if r["use_case"] == VAC]
    assert fields == [{"project": "VADS", "use_case": VAC, "pl": "", "epic": "", "assignee": "", "monitor_only": True, "monitor_ams_required": False,
                       "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}]  # + ack_comment (#2841), required_in_use_case (#2798)
    pharmacy = [r for r in routing._table("ams_use_case_routes")["rows"] if r["use_case"] == "SR-22.2"]
    assert pharmacy and pharmacy[0]["workflow_id"] == "wf_ams_sr_22_2"  # the pharmacy / ICT rows are untouched


def test_the_new_workflow_has_its_own_tenant_and_no_other_workflow_took_its_tenant():
    pack = json.loads((Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json").read_text("utf-8"))
    tenants = pack["deployment"]["workflow_tenants"]
    assert tenants["wf_ams_sr_02_2_vac"] == ["long_chau"] and tenants["wf_ams_sr_22_2"] == ["long_chau"] and tenants["wf_ams_sr_02_1_vac"] == ["long_chau"]
