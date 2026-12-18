"""Who may follow a run, and what is said of a failed one (#3345).

| Test | Red when… |
|---|---|
| `test_who_reads_the_run_may_follow_it` | the stream asks for a department permission again |
| `test_a_run_of_someone_else_is_still_refused` | the owner / tenant gate goes |
| `test_the_stream_of_every_run_keeps_its_permission` | `/runs/stream` opens with it |
| `test_the_reason_is_the_one_under_the_envelopes` | the for_each or gateway envelope hides it |
| `test_the_step_named_is_the_one_that_ended_the_run` | a tolerated failed step is named |
| `test_the_activity_and_the_chat_card_say_where_and_why` | one of the two goes back to "Lỗi" |
| `test_the_message_kept_in_the_chat_says_it_too` | `compose` loses it for a run with no hand-off |
| `test_the_portal_gets_the_reason_only_after_the_guard` | the live card shows it first |
| `test_a_labour_contract_is_not_an_invoice_number` | "HĐLĐ" is masked again |
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services.api import _kb_chat_follow, routes_runs, routes_streams
from services.api.auth import Principal
from services.runtime.ai import chat_run_followup, chat_stream, run_failure
from services.runtime.ai.chat_run_chain import (
    GENERIC_FAILURE, public_reason, safe_failure_reason,
)
from services.runtime.ai.redactor import RedactionPolicy, Redactor
from services.runtime.step_for_each import ForEachError, collect

HR, TENANT, RUN, STEP = "hr.person", "long_chau", "run_hr_1", "s05_inside"
ANSWER = ('McpCallActivityError: getEmployeeProfilesByCodes báo lỗi: call failed, status: 404, '
          'response: {"error":"EMPLOYEE_NOT_FOUND","message":"Không tìm thấy nhân viên."}')
SIGN_IN = ("McpCallActivityError: Inside chưa nhận được phiên đăng nhập công ty hiện tại của "
           "anh chị. Anh chị đăng xuất rồi đăng nhập lại bằng «Long Châu».")
DEFINITION = {"steps": [{"id": "s05_inside", "title": "Đọc hồ sơ nhân viên trên Inside"},
                        {"id": "s02_mail", "title": "Gửi thư"}]}


def _wrapped(error: str) -> str:
    """``runs.error`` of a for_each step, built the way the engine builds it."""
    bad = collect([("succeeded", {}, None), ("failed", None, error)], None, True, {})["report"]
    bad = [row for row in bad if row["status"] == "failed"]
    return f"FOR_EACH: {ForEachError(f'step {STEP!r}: 1/2 item(s) failed: {bad}')}"


def _person(name=HR, tenant=TENANT, roles=("hr.operator",)) -> Principal:
    return Principal(username=name, email="", name=name, roles=list(roles), groups=[],
                     tenant_id=tenant)


@pytest.fixture()
def store(pg_store, monkeypatch):
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, status, definition_json) "
               "VALUES (?, ?, 'published', ?)", ("wf_f", "n", pg_store._json(DEFINITION)))
        pg_store._exec(
            c, "INSERT INTO runs (run_id, workflow_id, workflow_version, status, started_at, "
               "inputs_json, workspace, initiator, tenant_id) "
               "VALUES (?, 'wf_f', '1', 'running', NOW(), ?, '/tmp/ws', ?, ?)",
            (RUN, pg_store._json({"chain": TENANT}), HR, TENANT))
    return pg_store


def _fail(store, error: str) -> None:
    with store._conn() as c:
        for step, status, text in (("s02_mail", "failed", "Thư bị trả lại."),
                                   ("s05_inside[1]", "failed", ANSWER),
                                   ("s05_inside", "failed", error.partition(": ")[2])):
            store._exec(c, "INSERT INTO run_steps (tenant_id, run_id, step_id, step_type, status, "
                           "error, started_at) VALUES (?, ?, ?, 'activity', ?, ?, NOW())",
                        (TENANT, RUN, step, status, text))
        store._exec(c, "UPDATE runs SET status = 'failed', error = ? WHERE run_id = ?",
                    (error, RUN))


def _follow(person: Principal):
    request = SimpleNamespace(headers={}, query_params={})
    return asyncio.run(routes_streams.sse_run_events(RUN, request, person))


def test_who_reads_the_run_may_follow_it(store):
    assert _follow(_person()).status_code == 200


@pytest.mark.parametrize("person", [
    _person("other.hr"), _person(tenant="fptshop"),
    _person("fin", roles=("finance.lead",)),  # holds ``sse.run``: no way in either
])
def test_a_run_of_someone_else_is_still_refused(store, person):
    with pytest.raises(HTTPException) as refused:
        _follow(person)
    assert refused.value.status_code == 403


def test_the_stream_of_every_run_keeps_its_permission(store):
    with pytest.raises(Exception) as refused:
        asyncio.run(routes_streams.sse_runs_stream(SimpleNamespace(headers={}), _person()))
    assert "sse.run" in str(vars(refused.value))


@pytest.mark.parametrize("error,expected", [
    (_wrapped(ANSWER), "Không tìm thấy nhân viên."),
    (ANSWER, "Không tìm thấy nhân viên."),
    (_wrapped(SIGN_IN), SIGN_IN.partition(": ")[2]),
    # The gateway's text is cut at 300: the body may end anywhere.
    ('McpCallError: x báo lỗi: call failed, status: 403, response: {"message":"User không có '
     'quyền xem.","trace":"abc', "User không có quyền xem."),
    ('McpCallError: x báo lỗi: call failed, status: 403, response: {"message":"User không c',
     GENERIC_FAILURE),
    ('McpCallError: x báo lỗi: call failed, status: 403, response: {"message":"Hồ sơ của nhân '
     'viên (mã 5) đang được phòng khác xử lý nên hệ th', GENERIC_FAILURE),
    ('McpCallError: x báo lỗi: call failed, status: 500, response: {"trace":"Kết nối (a) bị '
     'ngắt","x":"y', GENERIC_FAILURE),
    ('McpCallError: x báo lỗi: call failed, status: 500, response: {"error":{"message":'
     '"Hệ thống bận."}}', "Hệ thống bận."),
    ('McpCallError: x báo lỗi: call failed, status: 500, response: {"message":"nope"}',
     GENERIC_FAILURE),
    ("Không tìm thấy nhân viên «EMP_1».", "Không tìm thấy nhân viên (đã ẩn)."),
    (_wrapped(ANSWER)[:130], GENERIC_FAILURE),
])
def test_the_reason_is_the_one_under_the_envelopes(error, expected):
    assert safe_failure_reason({"error": error}) == expected


def test_the_step_named_is_the_one_that_ended_the_run():
    run = {"status": "failed", "error": _wrapped(ANSWER)}
    rows = [{"step_id": "s05_inside", "status": "failed", "error": run["error"].partition(": ")[2]},
            {"step_id": "s02_mail", "status": "failed", "error": "Thư bị trả lại."}]
    assert run_failure.failed_step(run, rows) == "s05_inside"
    assert run_failure.failed_step(run, rows[1:]) is None
    names = {"s02_mail": "Gửi thư"}
    assert run_failure.failure_sentence(run, rows, names) == "Lý do: Không tìm thấy nhân viên."
    assert run_failure.failure_sentence({**run, "status": "succeeded"}, rows, names) == ""


@pytest.mark.parametrize("rows", [
    # Same tool, same start, another body; and a short text that stands inside the run's error.
    [{"step_id": "a", "status": "failed", "error": ANSWER.replace("nhân viên", "cửa hàng")}],
    [{"step_id": "a", "status": "failed", "error": "call failed"}],
    [{"step_id": "a", "status": "failed", "error": ANSWER},
     {"step_id": "b", "status": "failed", "error": ANSWER}],
])
def test_a_step_is_not_named_on_a_likeness(rows):
    assert run_failure.failed_step({"status": "failed", "error": ANSWER}, rows) is None


@pytest.mark.parametrize("body,shown", [
    ('{"message":"abc","trace":"zz', "Chưa đọc được trang"),
    ('{"message":"Không có quyền (xem).","trace":"zz',
     "Chưa đọc được trang (Không có quyền (xem)."),
])
def test_a_declared_reason_keeps_the_sentence_around_an_answer(body, shown):
    reason = (f"Chưa đọc được trang (McpCallActivityError: x báo lỗi: call failed, status: 500, "
              f"response: {body}) · Phần còn lại đã gửi.")
    assert public_reason(reason).startswith(shown)
    assert public_reason(reason).endswith("· Phần còn lại đã gửi.")
    loop = "Đã bỏ qua 2 dòng: item(s) failed: [{'error': 'x'}] · Phần còn lại đã gửi."
    assert public_reason(loop).endswith("Phần còn lại đã gửi.")


SAID = "Dừng ở bước «Đọc hồ sơ nhân viên trên Inside». Lý do: Không tìm thấy nhân viên."


def test_the_activity_and_the_chat_card_say_where_and_why(store, monkeypatch):
    from services.api.routes_run_summary import get_run_activity

    _fail(store, _wrapped(ANSWER))
    answer = asyncio.run(get_run_activity(RUN, _person()))
    assert answer == {"run_id": RUN, "status": "failed", "text": SAID}

    monkeypatch.setattr("services.runtime.store.Store", lambda: store)

    async def last() -> dict:
        card = {}
        async for card in chat_stream.relay_run_status(
                run_id=RUN, workflow_id="wf_f", steps_total=2,
                read_run=lambda: store.get_run(RUN), read_steps=lambda: store.list_steps(RUN)):
            pass
        return card
    assert asyncio.run(last())["status_text"] == f"Việc chạy không thành công. {SAID}"


def test_the_message_kept_in_the_chat_says_it_too(store):
    _fail(store, _wrapped(ANSWER))
    parts = {"run": store.get_run(RUN), "steps": store.list_steps(RUN),
             "definition": DEFINITION, "name": "HR-17"}
    message = chat_run_followup.compose(**parts, guard=lambda text: None)
    assert message.text == f"«HR-17»: Việc chạy không thành công. {SAID}"
    assert message.cards[0]["status_text"].endswith(SAID)
    held = chat_run_followup.compose(**parts, guard=lambda text: "Em xin phép không nói.")
    assert "nhân viên" not in str(held.cards) + held.text


def test_the_portal_gets_the_reason_only_after_the_guard():
    live = {"card": "run_status", "phase": "failed", "degraded_reason": None,
            "status_text": f"Việc chạy không thành công. {SAID}"}
    assert _kb_chat_follow._without_reason(live)["status_text"] == "Việc chạy không thành công."


def test_a_labour_contract_is_not_an_invoice_number():
    def hidden(text: str) -> str:
        return Redactor().redact({"t": text}, RedactionPolicy(domain="hr", feature="t"))[0]["t"]
    for text in ("hồ sơ nhân viên soạn HĐLĐ", "ký HĐLĐ-2026/001"):
        assert hidden(text) == text
    for number in ("AB/2026A1", "0001234", "A1"):
        assert number not in hidden(f"thanh toán HĐ: {number}")
