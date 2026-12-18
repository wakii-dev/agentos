"""What a refused file says (#3295, spec ``cowork-folder-transfer`` D-37…D-39): the receiving
system's own words, safe to show and never decided on; and a wrong ``confirm`` refused while
the process is being written.

| Test | Red when… |
|---|---|
| `test_a_refused_link_shows_the_words_of_the_system` | only a code is left of its answer |
| `test_a_system_that_refuses_a_second_confirmation_does_not_stop_the_folder` | a lost answer reads as a missing right |
| `test_files_nobody_can_vouch_for_end_the_sending` | every file is sent and none confirmed |
| `test_outside_words_become_one_short_plain_line` | a link or a hidden character is shown |
| `test_a_wrong_confirm_is_refused_when_the_process_is_written` | it shows only in a run |
"""
from __future__ import annotations

import time

import pytest

from services.runtime.activities import folder_transfer as activity
from services.runtime.activities import folder_transfer_plan as planning
from services.runtime.activities import folder_transfer_refusal as refusal
from services.runtime.activities import folder_transfer_tools as tools
from services.runtime.activities.mcp_call import McpCallActivityError
from services.runtime.tools import mcp_aegis_result, mcp_gate
from services.runtime.tools.mcp_client_hub import McpCallError

from . import _folder_transfer_support as support
from ._folder_transfer_support import Shelf
from .test_folder_transfer_confirm import _definition, _send, laptop  # noqa: F401  (fixture)
from .test_folder_transfer_run import A, B, D, _group


@pytest.mark.parametrize("bad", [
    {**Shelf.CONFIRM, "recieved_codes": []},  # a key nobody reads
    {k: v for k, v in Shelf.CONFIRM.items() if k != "receipt_fields"},
    {**Shelf.CONFIRM, "argument_fields": {"employee_code": 1}}])
def test_a_wrong_confirm_is_refused_when_the_process_is_written(bad):
    with pytest.raises(mcp_gate.McpGateError, match="confirm|argument_fields"):
        mcp_gate.mcp_step_levels(_definition(bad))


def test_a_confirm_filled_in_by_the_run_is_not_judged_before_it():
    later = {**Shelf.CONFIRM, "arguments": "${inputs.loai}",
             "not_received_codes": "${inputs.ma}"}
    assert mcp_gate.mcp_step_levels(_definition(later))


EXISTS = "Không có quyền upload file đã tồn tại"


@pytest.mark.parametrize("how", ["error", "answer", "answer without a code", "approver_sso"])
@pytest.mark.asyncio
async def test_a_refused_link_shows_the_words_of_the_system(
        pg_store, laptop, monkeypatch, how):
    """Its code is the same for "no right" and "already there": only its words tell."""
    link = laptop.destination.link

    def refuse(call):
        if call["arguments"]["employee_code"] != "001":
            return link(call)
        if how == "approver_sso":  # our sentence, and the system's words beside it
            cause = McpCallError("tài khoản chưa có quyền")
            cause.system_words = EXISTS
            raise McpCallActivityError("tài khoản chưa có quyền", reason="not_permitted",
                                       code="upstream_forbidden", non_retryable=True,
                                       upstream_code="403:FORBIDDEN") from cause
        if how == "answer without a code":
            return {"success": False, "message": EXISTS}
        if how == "answer":
            return {"success": False, "errorCode": "FORBIDDEN", "message": EXISTS}
        raise Shelf.error(403, "FORBIDDEN", EXISTS)

    support.install(monkeypatch, laptop, link=refuse)

    out = await _send(pg_store, laptop)

    code = "link_invalid" if how == "answer without a code" else "refused:FORBIDDEN"
    assert out["done"] == 3 and _group(out, A) == ("failed", code)
    assert out["rows"][0]["note"] == f"Hệ thống nhận báo: “{EXISTS}”"
    assert A not in laptop.destination.stored


@pytest.mark.asyncio
async def test_a_system_that_refuses_a_second_confirmation_does_not_stop_the_folder(
        pg_store, laptop, monkeypatch):
    """Seen on the first real one: the first confirmation is taken, its answer is lost, and
    the second gets 403. Two such files in a row are no sign of a missing right."""
    works = laptop.destination.confirm

    def once(call):
        held = call["arguments"]["file_id"]
        if held in laptop.destination.records:
            raise Shelf.error(403, "FORBIDDEN", EXISTS)
        works(call)
        if call["arguments"]["employee_code"] in ("001", "002", "003"):
            raise McpCallActivityError("x", reason="timeout")
        return {"success": True}

    monkeypatch.setattr(laptop.destination, "confirm", once)

    out = await _send(pg_store, laptop)

    assert out["done"] == 1 and _group(out, D) == ("done", None)
    assert _group(out, A) == ("failed", "not_confirmed")
    note = out["rows"][0]["note"]
    assert EXISTS in note and "kiểm trên hệ thống nhận" in note
    assert len(laptop.destination.stored) == 4


@pytest.mark.parametrize("plain", [False, True])
@pytest.mark.asyncio
async def test_files_nobody_can_vouch_for_end_the_sending(
        pg_store, laptop, monkeypatch, plain):
    """The same for every file: the person may well have no right at all."""
    def never(call):
        if plain:
            return {"success": False, "errorCode": "FORBIDDEN"}
        laptop.destination.answers = []
        held = call["arguments"]["file_id"]
        if held in seen:
            raise Shelf.error(403, "FORBIDDEN")
        seen.add(held)
        raise McpCallActivityError("x", reason="timeout")

    seen: set[str] = set()
    monkeypatch.setattr(laptop.destination, "confirm", never)
    monkeypatch.setattr(activity, "UNCERTAIN_LIMIT", 2)

    out = await _send(pg_store, laptop)

    assert out["done"] == 0 and len(laptop.destination.stored) == 2


@pytest.mark.parametrize(("body", "code", "kept"), [
    ({"errorCode": "FORBIDDEN"}, "refused:FORBIDDEN", True), ({}, "not_confirmed", True)])
@pytest.mark.asyncio
async def test_a_confirmation_refused_in_a_plain_answer_shows_its_words_too(
        pg_store, laptop, monkeypatch, body, code, kept):
    works = laptop.destination.confirm
    monkeypatch.setattr(laptop.destination, "confirm", lambda call: (
        {"success": False, "message": EXISTS, **body}
        if call["arguments"]["employee_code"] == "002" else works(call)))

    out = await _send(pg_store, laptop)

    note = out["rows"][1]["note"]
    assert _group(out, B) == ("failed", code)
    assert EXISTS in note and ("có thể đã tới nơi" in note) is kept


@pytest.mark.asyncio
async def test_a_final_no_does_not_say_the_file_may_be_there(pg_store, laptop, monkeypatch):
    works = laptop.destination.confirm

    def confirm(call):
        if call["arguments"]["employee_code"] == "002":
            raise Shelf.error(400, "INVALID_FILE", "File hỏng")
        return works(call)

    monkeypatch.setattr(laptop.destination, "confirm", confirm)

    out = await _send(pg_store, laptop)

    assert out["rows"][1]["note"] == "Hệ thống nhận báo: “File hỏng”"


@pytest.mark.asyncio
async def test_words_about_an_outage_are_not_shown_as_words_about_the_file(
        pg_store, laptop, monkeypatch):
    works = laptop.destination.confirm

    def confirm(call):
        if call["arguments"]["employee_code"] == "002":
            raise Shelf.error(500, "INTERNAL_ERROR", "NullPointer")
        return works(call)

    monkeypatch.setattr(laptop.destination, "confirm", confirm)

    out = await _send(pg_store, laptop)

    assert out["rows"][1]["note"] == planning.NOTES["not_confirmed"]


@pytest.mark.asyncio
async def test_a_file_refused_while_asking_again_is_settled_at_once(
        pg_store, laptop, monkeypatch):
    works, asked = laptop.destination.confirm, []

    def confirm(call):
        if call["arguments"]["employee_code"] != "002":
            return works(call)
        asked.append(call)
        raise Shelf.error(*((500, "DOWN") if len(asked) <= 3 else (403, "FORBIDDEN", EXISTS)))

    monkeypatch.setattr(laptop.destination, "confirm", confirm)

    out = await _send(pg_store, laptop)

    assert len(asked) == 4 and EXISTS in out["rows"][1]["note"]


@pytest.mark.parametrize(("said", "shown"), [
    ("  Không có quyền\n\tupload\u202e file\x00 ", "Không có quyền upload file"),
    ("Xem https://s3.example.test/k?X-Amz-Signature=abc nhé", "Xem … nhé"),
    ("Xem s3.example.test/k nhé", "Xem … nhé"), ("Xem https:\u200b//a nhé", "Xem … nhé"),
    ("Xem https:\\/\\/a.test nhé", "Xem … nhé"), ("Sai x?Signature=abc", "Sai …"),
    ("Xem 10.1.2.3/a?sig=b nhé", "Xem … nhé"), ("Xem kho:8080/a nhé", "Xem … nhé"),
    ("Xem https%3A%2F%2Fa nhé", "Xem … nhé"),
    ("Sai mã. Thử lại/gọi HR v1.2, a.pdf? 12/2026", "Sai mã. Thử lại/gọi HR v1.2, a.pdf? 12/2026"),
    ("https://a.test/b", ""), ("x" * 500, "x" * 199 + "…"), (None, ""), ({"a": 1}, "")])
def test_outside_words_become_one_short_plain_line(said, shown):
    assert refusal.clean_words(said, lambda text: text) == shown
    assert refusal.clean_words("a", lambda text: None) == ""  # the redaction failed


def test_a_huge_word_is_not_searched_to_the_end():
    started = time.monotonic()
    refusal.clean_words("a" * 4_000_000, lambda text: text)
    assert time.monotonic() - started < 1


def test_personal_data_in_the_words_is_masked():
    phone = "09" + "12345678"
    made = tools.DestinationTools({}, None, run_id="r", step_id="s", tenant=support.TENANT,
                                  hosts=[], late=lambda: False)
    shown = made._words(f"Gọi {phone} để hỏi")
    assert phone not in shown and shown.startswith("Gọi ")
    for hidden in ("\u200b", "\u00ad", "\x00"):  # it would keep the number readable
        assert phone[4:] not in made._words(f"Gọi {phone[:4]}{hidden}{phone[4:]}")
    assert made._words(EXISTS) == EXISTS
    assert made._words("Không có quyền upload file cho nhân viên này.").endswith("nhân viên này.")


@pytest.mark.parametrize(("text", "message"), [
    ('call failed, status: 403, response: {"errorCode":"NO","message":"a \\"b\\""}', 'a "b"'),
    ('call failed, status: 403, response: {"message":"a","detail":"cut he', "a"),
    ('call failed, status: 403, response: {"errorCode":"NO","message":"cut he', "cut…"),
    ('call failed, status: 403, response: {"message":"\\x","detail":"cut', ""),
    ('call failed, status: 403, response: {"message":7}', ""), ("timeout", "")])
def test_the_message_is_read_from_a_whole_or_a_cut_error_text(text, message):
    assert mcp_aegis_result.system_message(text) == message


def test_without_words_the_code_is_shown():
    assert "mã FORBIDDEN" in planning.note_for("refused:FORBIDDEN")


def test_words_that_would_not_fit_the_report_are_left_out(monkeypatch):
    plan = planning.build(
        {"server": "s", "tool": "t", "destination": "d", "files": [{"name": A}]},
        [{"name": A, "bytes": 1, "modified_at": 1}])
    results, words = {A: ("failed", "refused:NO")}, {A: ("x" * 200, False)}
    full = planning.report(plan, results, words)
    assert "xxx" in full["rows"][0]["note"]
    monkeypatch.setattr(planning, "MAX_REPORT_BYTES", 10)
    assert "mã NO" in planning.report(plan, results, words)["rows"][0]["note"]
