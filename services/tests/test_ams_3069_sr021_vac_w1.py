"""SR-02.1 VAC routing and required values through the steps shipped in W1-01."""
from __future__ import annotations

import pytest

from services.tests import test_ams_2077_sr223_routing as routing
from services.tests.test_ams_2086_sr021_vac_required import _derive, _w1_steps, gate_facts

VAC = "SR-02.1-VAC"
ORDER_A = "58002486461795769764914"
ORDER_B = "58002734191795775040436"
SUMMARY_35393 = "CLONE - [AI TEST] Check log đơn hàng  "
# VADS-35393, with the customer phone redacted.
DESCRIPTION_35393 = (
    "|_+Nền tảng/thiết bị có lỗi:+_ |RSA eCom|\r\n"
    "|+_Ngày tạo YC_+|15/08/2026|\r\n"
    "|_+Các bước tái lập (Steps)+_|SĐT: [đã ẩn]\r\n"
    f"MĐH: {ORDER_A}\r\n"
    "Ecom đẩy đơn mũi Thủy đậu, có ZNS xác nhận đơn hàng. Nhưng giờ đơn lại thành mũi Não mô cầu. "
    "KH ko đồng ý và còn nhận được thông tin từ TT báo là do ecom đẩy đơn Não mô cầu nên TT mới hoàn tất.\r\n"
    "Nhờ anh chị check log lịch sử thao tác đơn hàng này ạ.|\r\n"
    "|_+Kết quả mong muốn (Expected)+_|Nhờ anh chị check log giúp em ạ|"
)
SUMMARY_35380 = " [AI TEST] Check log thao tác của user trên đơn hàng - TC3 (hai mã đơn trong mô tả)"
DESCRIPTION_35380 = (
    " \r\n||Shop|58002|\r\n||Mô tả|Nhờ AMS kiểm tra giúp user thao tác hủy trên hai đơn "
    f"{ORDER_A} và {ORDER_B}, phiếu khám TK580020011795775040829.|\r\n||Người báo|Shop 58002|"
)


def _route(key, summary, description):
    return routing._derived(key, f"{summary} {description} ", summary=summary,
                            description=description, attachment_text="")["use_case"]


def _required(summary, description):
    _, (facts,) = gate_facts([{"summary": summary, "description": description}])
    (ask,) = _derive(_w1_steps()["s03b_ask_reasons"], [{
        "rules": facts["rules"], "present": facts["present"], "over_cap": facts["over_cap"],
        "summary": summary, "description": description, "use_case": VAC, "styles": [],
        "reasons": [], "missing_hit": 0, "mention": "", "key": "VADS-35380",
        "route_note": "", "reporter_name": "", "unlisted_note": "",
    }])
    return facts, ask["ask_text"]


def test_vads_35393_incident_form_label_does_not_block_routing():
    assert _route("VADS-35393", SUMMARY_35393, DESCRIPTION_35393) == VAC


@pytest.mark.parametrize("description", [
    "|Nền tảng/thiết bị có lỗi:|RSA eCom|",
    "|_+Nền tảng/thiết bị có lỗi:+_||",
    "|*Nền tảng/thiết bị có lỗi:*|RSA eCom|",
])
def test_known_form_label_variants_are_ignored_by_the_log_route(description):
    assert _route("VADS-1", "Check thao tác hủy đơn", description) == VAC

@pytest.mark.parametrize("summary,description", [
    ("Lỗi khi thao tác hủy đơn lỗi 500", ""),
    ("Check thao tác hủy đơn", "||Mô tả lỗi (Actual)|lỗi 500 khi thực hiện|"),
    ("Check thao tác hủy đơn", "|_+lỗi 500+_|"),
    ("Check thao tác hủy đơn", "|*Lỗi 500*|RSA eCom|"),
    ("Check thao tác hủy đơn", "||Nền tảng có lỗi||Ngày tạo||\n|RSA eCom|15/08|\n| |Chưa rõ|\n|_+lỗi 500+_|16/08|"),
])
def test_reporter_error_text_still_blocks_the_log_route(summary, description):
    assert _route("VADS-1", summary, description) != VAC

@pytest.mark.parametrize("key", ["FADS-1", "TADS-1", "VADS-1"])
def test_unlisted_bold_cells_are_not_removed_from_the_text(key):
    got = _route(key, "Thanh toán online chưa đẩy đơn", "|*voucher*|đã sử dụng|")
    assert got == "INC-03.2"

def test_vads_35380_hands_over_both_order_codes_without_asking():
    assert _route("VADS-35380", SUMMARY_35380, DESCRIPTION_35380) == VAC
    facts, ask = _required(SUMMARY_35380, DESCRIPTION_35380)
    assert facts["present"] == [1, 1] and ask == ""
    assert facts["values"]["order_code"] == ORDER_A
    assert facts["order_codes"] == [ORDER_A, ORDER_B]


@pytest.mark.parametrize("quantity", [1, 10, 11])
def test_order_count_uses_required_table_limit_and_split_question(quantity):
    codes = [f"58002{i:018d}" for i in range(quantity)]
    facts, ask = _required("Check thao tác hủy đơn", "Mô tả: tra " + ", ".join(codes))
    order_rule = next(rule for rule in facts["rules"] if rule["field"] == "order_code")
    if quantity == 11:
        assert facts["present"] == [0, 1] and facts["over_cap"] == [1, 0]
        assert facts["values"]["order_code"] == "" and facts["order_codes"] is None
        assert ask == order_rule["ask_over"] and "tách ticket" in ask
    else:
        assert facts["present"] == [1, 1] and ask == ""
        assert facts["values"]["order_code"] == codes[0]
        assert facts["order_codes"] == (codes if quantity > 1 else None)


def test_correction_comment_keeps_the_old_meaning():
    from services.tests._vac_tickets import comment, wiki
    summary = "Check log thao tác đơn"
    _, (replace,) = gate_facts([{"summary": summary, "description": wiki(ORDER_A),
                                 "comments": [comment(f"Số đơn đúng: {ORDER_B}")]}])
    assert replace["present"][0] == 0                       # replace: the old code is dropped, AMS asks again
    _, (retract,) = gate_facts([{"summary": summary, "description": wiki(ORDER_A), "comments": [
        comment(f"Đính chính: mã đơn {ORDER_A} bị ghi nhầm. Chỉ kiểm tra đơn đúng {ORDER_B}")]}])
    assert retract["present"] == [1, 1] and retract["values"]["order_code"] == ORDER_B
