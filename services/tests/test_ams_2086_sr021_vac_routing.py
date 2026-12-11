"""#2086 SR-02.1 VAC (VADS): the keyword rows send a «check thao tác / ai thao tác» ticket of project VADS to ``SR-02.1-VAC`` and
keep promotion, e-invoice, Pay_Core and error tickets out of it, in every diacritic spelling.

Measured 2026-11-29 on the real titles of the VADS tickets (handoff report-ams-answers.md) and on the 722 summary+description texts
of services/tests/fixtures/workflow_golden/*.jsonl × VADS / TADS / FADS: TADS and FADS: 0 changes; VADS: 21 changes, all of them
a «check / kiểm tra … thao tác» text that was unrouted, ambiguous or in SR-17.1 and now is SR-02.1-VAC (11 real-shaped titles, 7
sample titles «Check log thao tác của user trên đơn hàng (mẫu)», 2 FADS texts put in VADS, 1 now ambiguous and asked to AMS).

Red when reverted: with the ``none_of`` entries removed (or a bare «thao tác» as keyword) the promotion / e-invoice / Pay_Core tickets
below route to SR-02.1-VAC.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests import test_ams_2077_sr223_routing as routing

VAC = "SR-02.1-VAC"
A = "58032873381795656441390"
ROUTE_TO_VAC = [
    f"Check thao tác trên đơn {A}", "Kiểm tra thao tác xử lý đơn hàng", "Hỗ trợ kiểm tra thao tác xử lý đơn ghi nhận user shop khác hoàn tất",
    "[80743] Kiểm tra đơn nào thao tác trước giữa A và B", "[80237] Check thao tác trên đơn A B", "Check thao tác user", "[] Kiểm tra đơn do user nào hoàn tất",
    "Kiem tra thao tac trong don vaccine", "check thao tác trên đơn tiêm chủng",
]
#: promotion / e-invoice / Pay_Core / error tickets in every spelling the real tickets use: never SR-02.1-VAC
STAY_OUT = [
    "Check thao tác chọn KM trên đơn A", "Kiểm tra thao tác chọn KM/khuyến mãi", "Kiểm tra thao tác chọn khuyến mại",
    "Kiểm tra thao tác chọn khuyên mãi", "Kiem tra thao tac chon khuyen mai", "Kiem tra thao tac chon khuyen mại", "Check thao tác CTKM trên đơn A",
    "[58220] Kiểm tra đơn hàng user có chọn khuyến mãi KM-0926-0064 hay không",
    "Check thao tác xuất HĐĐT trên đơn A", "Check thao tác xuất hoá đơn điện tử trên đơn A", "Check thao tác xuất hóa đơn điện tử trên đơn A",
    "check thao tac xuat hoa don dien tu tren don A", "Check thao tác hóa đơn VAT trên đơn A", "Check thao tác hoá đơn trên đơn A", "Check thao tác hoa don trên đơn A",
    "Check thao tác mã giảm giá trên đơn A", "Check thao tác ma giam gia trên đơn A", "Check thao tác voucher trên đơn A",
    "Check thao tác Pay_Core.00908 trên đơn A", "Kiểm tra thao tác đơn hàng mã phiếu khám TK58105007441794017173936",
    "Lỗi khi thao tác hủy đơn lỗi 500", "Không thao tác được màn hình treo", "Thao tác sửa đơn hàng không lưu được", "Báo cáo quỹ lệch, thao tác chốt quỹ",
]


def _rules(rows=None):
    return routing._table("ams_use_case_keywords")["rows"] if rows is None else rows


def _use_case(project, text, rules=None):
    return routing._derived(f"{project}-1", text, _rules(rules))["use_case"]


@pytest.mark.parametrize("text", ROUTE_TO_VAC)
def test_a_vaccine_check_ticket_of_vads_routes_to_the_vaccine_workflow(text):
    assert _use_case("VADS", text) == VAC


@pytest.mark.parametrize("text", STAY_OUT)
def test_promotion_einvoice_pay_core_and_error_tickets_never_route_to_the_vaccine_workflow(text):
    assert _use_case("VADS", text) != VAC


def test_the_old_ticket_form_label_mo_ta_loi_does_not_exclude_a_check_ticket():
    assert _use_case("VADS", "Check thao tác trên đơn\n||Mô tả lỗi (Actual)|không xem được ai hoàn tất|") == VAC
    assert _use_case("VADS", "Check thao tác trên đơn\n||Mô tả|lỗi không xem được|") != VAC


def test_other_projects_are_not_touched_the_rows_belong_to_vads():
    rows = [r for r in _rules() if r["use_case"] == VAC]
    assert len(rows) == 2 and {r["project"] for r in rows} == {"VADS"} and {r["weight"] for r in rows} == {2}
    for project in ("FADS", "TADS"):
        for text in ROUTE_TO_VAC:
            assert _use_case(project, text) != VAC, (project, text)


def test_removing_the_exclusions_or_a_bare_thao_tac_keyword_would_route_the_other_use_cases_here():
    # Drop the SR-02.3-VAC row too so only SR-02.1's own exclusions are measured (#2088) / Bỏ cả dòng SR-02.3-VAC để chỉ đo none_of của SR-02.1
    stripped = [dict(r, none_of=[]) if r["use_case"] == VAC else r for r in _rules() if r["use_case"] != "SR-02.3-VAC"]
    leaked = [t for t in STAY_OUT if _use_case("VADS", t, stripped) == VAC]
    assert len(leaked) >= 8, leaked
    bare = [dict(r, all_of=[r"(?i)\bthao t[aá]c\b"]) if r["use_case"] == VAC else r for r in _rules()]
    assert len([t for t in STAY_OUT if _use_case("VADS", t, bare) == VAC]) >= 1


def test_every_exclusion_pattern_fits_the_expression_limit_and_both_rows_share_them():
    rows = [r for r in _rules() if r["use_case"] == VAC]
    assert rows[0]["none_of"] == rows[1]["none_of"] and len(rows[0]["none_of"]) == 3
    assert all(len(p) <= 200 for r in rows for p in r["all_of"] + r["none_of"])


def test_use_case_row_route_and_fields_are_data():
    route = [r for r in routing._table("ams_use_case_routes")["rows"] if r["use_case"] == VAC]
    assert route == [{"use_case": VAC, "workflow_id": "wf_ams_sr_02_1_vac", "needs_confirmation": 0, "concludes": True}]
    fields = [r for r in routing._table("ams_use_case_fields")["rows"] if r["use_case"] == VAC]
    assert fields == [{"project": "VADS", "use_case": VAC, "pl": "", "epic": "", "assignee": "", "monitor_only": True, "monitor_ams_required": False,
                       "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}]  # + ack_comment (#2841), required_in_use_case (#2798)
    ict = [r for r in routing._table("ams_use_case_routes")["rows"] if r["use_case"] == "SR-02.1"]
    assert ict == [{"use_case": "SR-02.1", "needs_confirmation": 0, "workflow_id": "wf_ams_sr_02_1", "concludes": False}]  # the ICT row is untouched


def test_the_fpt_shop_use_case_and_the_vaccine_one_are_two_workflows_with_separate_tenants():
    pack = json.loads((Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json").read_text("utf-8"))
    tenants = pack["deployment"]["workflow_tenants"]
    assert tenants["wf_ams_sr_02_1"] == ["fptshop"] and tenants["wf_ams_sr_02_1_vac"] == ["long_chau"]
    assert {w["id"]: w["version"] for w in pack["workflows"] if w["id"].startswith("wf_ams_sr_02_1")} == {"wf_ams_sr_02_1": "2.1.5", "wf_ams_sr_02_1_vac": "1.2.0"}
