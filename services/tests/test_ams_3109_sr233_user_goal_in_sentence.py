"""SR-23.3 accepts the employee code and request in FADS-53622's description."""
from __future__ import annotations

import pytest

from services.tests._ams_required_check import required_check
from services.tests.test_ams_2085_sr233_pack import TEMPLATE
from services.tests.test_ams_2333_required_data import _derive, _rows, _steps
from services.tests.test_ams_2938_reask_rule import _ask
from services.tests.test_ams_sr221_missing_fields_one_comment import _ask_styles

USE_CASE = "SR-23.3"
SUMMARY = "Check log đơn hàng"
# Jira s01a_jira_get_issue in run_8f403ef7c54141a1, including its NBSPs and CRLFs.
FADS_53622 = (
    "\u00a0\r\n\r\nSố đơn hàng: 314381061191793593393161\r\n\r\n"
    "Nhờ anh/ chị kiểm tra user 66096 có chỉnh sửa thông tin hóa đơn điện tử của đơn này không ?\u00a0"
)
NEGATIVES = [
    "user tạo đơn lúc 10h",
    "Mã đơn 314381061191793593393161 user",
    "Nhờ kiểm tra giúp",
    "Mong muốn:",
    "user 0912345678",
    "user 314381061191793593393161",
    "Liên hệ user 2024-11-02",
    "Liên hệ user 10h20",
    "Đề nghị anh/chị kiểm tra giúp cảm ơn",
    "Nhờ kiểm tra giúp, cảm ơn",
    "Nhờ kiểm tra giúp em với ạ",  # review: courtesy only
    "Nhờ kiểm tra lại giúp",
    "Mong muốn: Chào anh/chị",
    "Đề nghị: Thời gian tạo đơn: 10h",
]


def _required(description: str) -> dict:
    return required_check([{
        "use_case": USE_CASE, "required": _rows(), "summary": SUMMARY, "description": description,
        "attachments": [], "comments": [], "provided": {}, "agent_comment_times": [],
    }])[0]


def _w1_ask(description: str) -> tuple[list[int], dict]:
    steps = _steps()
    jira = {"summary": SUMMARY, "description": description, "reporter_name": "reporter"}
    route = {"rows_derived": [{"use_case": USE_CASE, "route_note": ""}]}
    variables = {
        "s03r_required": {"rows_derived": [_required(description)]},
        "s01a_jira_get_issue": jira,
        "s07a_project_key": route,
    }
    values = _derive(steps["s03r_required_values"], variables)
    missing = bool(values["missing_text"])
    ask = _derive(steps["s03b_ask_reasons"], variables | {
        "s03r_required_values": {"rows_derived": [values]},
        "s03_evaluator": {"verdict": {"reasons": ["ticket còn thiếu thông tin"] if missing else [],
                                      "by_check": {"missing_fields": int(missing)}}},
        "s08c_confirm_facts": {"rows_derived": [{"reporter_mention": "[~reporter]", "unlisted_note": ""}]},
        "ticket": {"key": "FADS-53622"},
        "table": {"ams_ask_styles": _ask_styles()},
    })
    return values["present"], ask


def test_fads_53622_asks_for_time_and_invoice_status():
    present, ask = _w1_ask(FADS_53622)
    assert present == [1, 0, 0, 1, 1]
    assert ask["unique_asks"] == [
        "thiếu thời gian tạo, hoàn tất đơn hàng",
        "thiếu tình trạng hóa đơn điện tử",
    ]


@pytest.mark.parametrize("description", NEGATIVES)
def test_a_bare_label_phone_date_clock_order_number_or_politeness_is_missing(description):
    assert _required(description)["present"][3:] == [0, 0]


@pytest.mark.parametrize("description", [
    "Cần anh/chị xác nhận NV 66096 đã sửa tên khách chưa",
    "Đề nghị anh/chị đối chiếu nhân viên VanLTB8 với lịch sử hóa đơn",
    "Nhờ anh chị làm rõ user 66096 đã chỉnh sửa gì",
])
def test_sentence_variants_supply_the_user_and_goal(description):
    assert _required(description)["present"][3:] == [1, 1]


def test_the_existing_complete_template_still_supplies_every_field():
    present, ask = _w1_ask(TEMPLATE)
    assert present == [1, 1, 1, 1, 1]
    assert ask["unique_asks"] == []


def test_every_sr233_row_has_its_own_ask():
    asks = [row["ask"] for row in _rows() if row["use_case"] == USE_CASE]
    assert len(asks) == len(set(asks)) == 5
    assert all(ask.startswith("thiếu ") for ask in asks)


def test_an_old_shared_ask_comment_does_not_block_the_narrower_question():
    """Like #3096: the old five-field comment is not one of the new asks, so W1-01 posts the narrower one."""
    _, ask = _w1_ask(FADS_53622)
    legacy_ask = (
        "bổ sung giờ bắt đầu và kết thúc, tình trạng chứng từ, mã người thực hiện và nội dung cần làm rõ. "
        "Vui lòng ghi một số đơn duy nhất, bỏ số ghi nhầm nếu có"
    )
    created = "2026-12-11T09:00:00+07:00"
    (result,) = _ask([{
        "key": "FADS-53622", "body": ask["ask_body"], "reporter_name": "reporter",
        "ticket_monitor_email": "monitor@mock.example",
        "comments": [{"id": "101", "body": legacy_ask, "created": created}],
        "agent_comment_times": [{"id": "101", "created": created}], "updated": created,
        "ask_universe": ask["ask_universe"], "asks_now": ask["unique_asks"],
    }])
    assert result["posted_before"] == 0
