"""#2113 — a run's technical error never reaches the chat as is.

Real case on CI (``run_df3d8999c2384cad``, degraded): the declared reason interpolates the
steps' errors, so ``runs.error`` quoted ``McpCallActivityError: … "request_id":"…"`` and
the chat showed it verbatim (message text AND the ``run_status`` card). The chat now
quotes it through ONE rule (``chat_run_chain.public_reason``): only the technical
fragment goes, the declared Vietnamese sentence stays; the run row keeps the raw text
for the run page. Pure: no database."""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import chat_cards, kb_tone
from services.runtime.ai.chat_run_chain import GENERIC_FAILURE, public_reason
from services.runtime.ai.chat_run_followup import compose, skip_notice
from services.runtime.ai.kb_persona import RUN_ERROR_PUBLIC

#: ``runs.error`` of run_df3d8999c2384cad (CI, 2026-11-14), the request ids shortened.
CI_REASON = (
    "Chưa tra được SKU nào của ticket trên RSA ICT / PIM: 00923433 (PIM: "
    "McpCallActivityError: getProductCategories báo lỗi: call failed, status: 503, response: {\n"
    '  "message":"failure to get a peer from the ring-balancer",\n'
    '  "request_id":"5d01323265bae72e) · 00928647 (PIM: McpCallActivityError: '
    'getProductCategories báo lỗi: call failed, status: 503, response: {\n'
    '  "message":"failure to get a peer from the ring-balancer",\n'
    '  "request_id":"7a184c44517e904a) — chưa kết luận, chưa chuyển WF-W1-02; AMS kiểm tra '
    "lại mã shop / mã sản phẩm rồi chạy lại.")
CI_KEPT = "AMS kiểm tra lại mã shop / mã sản phẩm rồi chạy lại."
#: The same shape with a sentence written for a person behind the class name (CI, FADS-51725).
CI_REASON_PERSON = (
    "Chưa tra được đơn 314382 trên RSA ICT (McpCallActivityError: FPTShop — đọc đơn hàng chưa "
    "nhận được phiên đăng nhập công ty của anh chị. Anh chị đăng nhập lại bằng «FPTShop») — "
    "chưa kết luận; AMS tra lại đơn này.")
LEAKS = ("McpCallActivityError", "request_id", "request id", "ring-balancer", "status: 503",
         "5d01323265bae72e", "()")


def _no_leak(text: str) -> None:
    for leak in LEAKS:
        assert leak not in text, leak


def test_the_ci_reason_keeps_its_sentence_and_loses_the_technical_part():
    shown = public_reason(CI_REASON)
    _no_leak(shown)
    assert shown.startswith("Chưa tra được SKU nào của ticket trên RSA ICT / PIM: 00923433 (PIM)")
    assert shown.endswith(CI_KEPT)


def test_a_sentence_for_a_person_keeps_its_words_without_the_class_name():
    shown = public_reason(CI_REASON_PERSON)
    _no_leak(shown)
    assert "đăng nhập lại bằng «FPTShop»" in shown and shown.endswith("AMS tra lại đơn này.")


@pytest.mark.parametrize("reason", [
    "Shop đóng cửa lúc 10:30 nên chưa kiểm được.",
    "Đơn SO_123 chưa có hoá đơn.",
    "Chưa tra được SKU [00923433] trên PIM.",
    "bước 'check_shop' không chạy vì điều kiện lỗi (x)",
])
def test_a_vietnamese_reason_with_a_time_a_code_or_brackets_is_kept_whole(reason):
    """Review P2-2: these were swallowed by the persona line."""
    assert public_reason(reason) == reason


def test_a_request_id_without_underscore_goes_and_leaves_no_empty_brackets():
    assert public_reason("Không gọi được PIM (request id 5d01323265bae72eac60b60f1dfd276f).") \
        == "Không gọi được PIM."


@pytest.mark.parametrize("raw", [
    "boom 503", "Activity task failed", "ValueError: session sess_x has no bound worker",
    'Traceback (most recent call last): File "workflow.py" lỗi',
    "McpCallActivityError: call failed, status: 503, response: {\"request_id\":\"ab12cd34ef\"}",
])
def test_nothing_for_a_person_left_gives_the_persona_line(raw):
    assert public_reason(raw) == GENERIC_FAILURE == RUN_ERROR_PUBLIC


def test_the_persona_line_is_in_voice():
    assert kb_tone.lint(RUN_ERROR_PUBLIC) == []


@pytest.mark.parametrize("empty", [None, "", "  "])
def test_no_error_says_nothing(empty):
    assert public_reason(empty) == ""


def test_a_declared_reason_keeps_its_leading_system_label():
    reason = "Confluence: chưa đăng nhập lần đầu — anh chị đăng nhập một lần rồi báo em."
    assert public_reason(reason) == reason


def test_the_run_status_card_never_carries_the_raw_error():
    card = chat_cards.run_status(run_id="r1", workflow_id="wf", phase="degraded",
                                 degraded_reason=CI_REASON)
    assert card["degraded_reason"].endswith(CI_KEPT)
    _no_leak(json.dumps(card, ensure_ascii=False))


@pytest.mark.parametrize("reason", [CI_REASON, CI_REASON_PERSON])
def test_the_degraded_run_message_never_quotes_the_technical_error(reason):
    run = {"run_id": "run_df3d", "workflow_id": "wf", "status": "degraded", "error": reason,
           "inputs_json": {"issue_key": "FADS-51027"}}
    message = compose(run=run, steps=[], definition={"steps": [{"id": "s1"}]},
                      name="Không in được boom", guard=lambda text: None)
    _no_leak(message.text)
    _no_leak(json.dumps(message.cards, ensure_ascii=False))
    assert "run_df3d" not in message.text and "/runs/" not in message.text  # #2953


def test_the_skip_notice_of_a_running_run_is_quoted_the_same_way():
    """Review P2-3: «Phần chưa làm được: …» quotes the declared reason before the end."""
    definition = {"steps": [
        {"id": "s01_read", "type": "transform", "inputs": {}},
        {"id": "s02_check", "type": "transform", "inputs": {}, "depends_on": ["s01_read"],
         "guard": "s01_read.ok",
         "degrade_when_skipped": {"reason": "Chưa tra được PIM.", "cases": [
             {"when": "not s01_read.ok",
              "reason": "Chưa tra được PIM (${s01_read.error}) — AMS kiểm tra lại rồi chạy lại."}]}},
    ]}
    rows = [{"step_id": "s01_read", "status": "succeeded", "outputs_json": {
        "ok": False, "error": "McpCallActivityError: status: 503, request_id=5d01323265bae72e"}}]
    notice = skip_notice(definition, {"inputs_json": {}, "status": "running"}, rows)
    assert notice == "Chưa tra được PIM — AMS kiểm tra lại rồi chạy lại."
