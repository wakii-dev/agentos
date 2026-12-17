"""Phiếu duyệt gửi thư (spec approval-mail-card R-1, approval-mail-row-reject-note R-1): bước
``approve_send`` của ``wf_mail_send`` khai ``title`` ngắn, ``summary`` MỘT câu và ``mail_view``
có cấu trúc (người nhận, CC, tiêu đề, tệp, mã ticket ``ticket_key`` lấy từ ``mail.correlation_id``).
Nội dung phiếu được dựng bằng ``card_text`` — chính hàm engine dùng cho thẻ duyệt — với
resolver thật, ở cả chế độ ``fail_loud`` (ref vắng không có ``?`` sẽ ném lỗi).

Đỏ khi hoàn lại: ``summary`` lại thành chuỗi dài; ``mail_view`` mất; ``to`` bị ghép thành chuỗi
(mất kiểu mảng); ``${mail.cc?}`` / ``${mail.correlation_id?}`` đổi thành ref bắt buộc (ném lỗi
khi thư không có CC / mã ticket); ``ticket_key`` mất hoặc ``note`` quay lại.
"""
from __future__ import annotations

import json
from functools import partial
from pathlib import Path

import pytest

from services.runtime.tools.option_exclusions import card_text
from services.runtime.workflow_resolve import _resolve

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/mail-worker.json"


def _workflow() -> dict:
    return next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == "wf_mail_send")


def _step() -> dict:
    return next(s for s in _workflow()["definition"]["steps"] if s["id"] == "approve_send")


def _card(mail: dict, *, fail_loud: bool) -> dict:
    return card_text(_step(), {"mail": mail}, _workflow()["definition"], partial(_resolve, fail_loud=fail_loud))


FULL_MAIL = {
    "to": ["dieppnn@fpt.com", "b@fpt.com"],
    "cc": ["thuyptt45@fpt.com"],
    "subject": "[Request - Data - THUỐC] Hỗ trợ xuất data",
    "attachments": ["minio://agentos-ci/tenants/long_chau/mcp/jira-files/ingest/run_x/Test.xlsx"],
    "approval_summary": "Không cần confirm: Reporter được miễn.\nLink ticket: https://reqs.frt.vn/browse/TADS-1",
    "correlation_id": "TADS-1",
}


def test_the_step_declares_a_short_title_a_one_line_summary_and_a_mail_view():
    payload = _step()["payload"]
    assert set(payload) == {"title", "summary", "mail_view"}
    assert payload["title"] == "Duyệt gửi thư"
    assert set(payload["mail_view"]) == {"to", "cc", "subject", "attachments", "ticket_key"}


@pytest.mark.parametrize("fail_loud", [False, True])
def test_the_card_keeps_lists_as_lists_and_the_summary_one_sentence(fail_loud):
    card = _card(FULL_MAIL, fail_loud=fail_loud)
    assert card["title"] == "Duyệt gửi thư"
    assert card["summary"] == "Gửi thư tới dieppnn@fpt.com, b@fpt.com: [Request - Data - THUỐC] Hỗ trợ xuất data"
    assert "\n" not in card["summary"]  # Cowork shows `summary` as the card's main line
    assert card["mail_view"] == {
        "to": FULL_MAIL["to"],  # a list stays a list — the UI draws one chip per address
        "cc": FULL_MAIL["cc"],
        "subject": FULL_MAIL["subject"],
        "attachments": FULL_MAIL["attachments"],
        "ticket_key": "TADS-1",  # the mail's correlation_id: the UI shows it before the title
    }
    assert "note" not in card["mail_view"]  # the «Ghi chú từ quy trình» block is gone


@pytest.mark.parametrize("fail_loud", [False, True])
def test_a_mail_without_cc_attachments_or_ticket_still_builds_the_card(fail_loud):
    """The golden ``wf_mail_send.jsonl`` mail (to + subject only): optional refs are None, never an error."""
    card = _card({"to": ["to@example.invalid"], "subject": "Thông báo thử"}, fail_loud=fail_loud)
    assert card["summary"] == "Gửi thư tới to@example.invalid: Thông báo thử"
    assert card["mail_view"] == {
        "to": ["to@example.invalid"], "cc": None, "subject": "Thông báo thử", "attachments": None,
        "ticket_key": None,
    }


@pytest.mark.parametrize("fail_loud", [False, True])
def test_the_ticket_key_is_the_correlation_id_and_approval_summary_is_still_accepted(fail_loud):
    """A mail that still sends ``approval_summary`` (the AMS flows) builds the card; the key is
    ``correlation_id`` only — the text of the summary is not mined for a ticket."""
    mail = {"to": ["to@example.invalid"], "subject": "Thông báo thử",
            "approval_summary": "Link ticket: https://reqs.frt.vn/browse/TADS-9"}
    assert _card(mail, fail_loud=fail_loud)["mail_view"]["ticket_key"] is None
    with_id = _card({**mail, "correlation_id": "TADS-7"}, fail_loud=fail_loud)
    assert with_id["mail_view"]["ticket_key"] == "TADS-7"
