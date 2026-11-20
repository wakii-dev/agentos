"""The SSE wire: AI SDK UI message stream grammar + the run-status relay.

Boundary check (rules.md §8.5): every frame this server writes is parsed back
here the way the Cowork client parses it (strip ``id:``/``data:``, JSON-decode,
switch on ``type``), and every card inside a ``data-chat_card`` frame is
validated against the PUBLISHED union schema. So "the client can read what we
write" is a test, not a hope.

Wire facts verified with Context7 on 2026-10-16 (``/websites/ai-sdk_dev``):
part types ``start`` / ``text-start`` / ``text-delta`` / ``text-end`` /
``data-<name>`` / ``error`` / ``finish``, terminator ``data: [DONE]``, header
``x-vercel-ai-ui-message-stream: v1``.

No DB, no model, no Temporal: the relay's I/O is injected.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services.runtime.ai import chat_cards as cards
from services.runtime.ai import chat_stream as stream
from services.runtime.ai.chat_card_schema import chat_card_schema, validate_card


def parse(frames) -> list[dict]:
    """Parse frames the way the client does; ``[DONE]`` becomes a sentinel."""
    out: list[dict] = []
    for frame in frames:
        for line in frame.splitlines():
            if not line.startswith("data: "):
                continue
            body = line[len("data: "):]
            out.append({"type": "__done__"} if body == "[DONE]"
                       else json.loads(body))
    return out


class _FakeRun:
    """A run row that walks a scripted status sequence (``store.get_run``)."""

    def __init__(self, statuses, error=None):
        self._statuses = list(statuses)
        self._error = error
        self.reads = 0

    def __call__(self):
        self.reads += 1
        index = min(self.reads - 1, len(self._statuses) - 1)
        return {"run_id": "run_1", "status": self._statuses[index],
                "error": self._error}


async def _collect(agen) -> list[dict]:
    return [card async for card in agen]


# ── headers ──────────────────────────────────────────────────────────────────

def test_the_response_headers_are_the_ui_message_stream_contract():
    assert stream.SSE_MEDIA_TYPE == "text/event-stream"
    assert stream.SSE_HEADERS["x-vercel-ai-ui-message-stream"] == "v1"
    # No proxy buffering, no caching — same posture as every SSE route here.
    assert stream.SSE_HEADERS["X-Accel-Buffering"] == "no"
    assert stream.SSE_HEADERS["Cache-Control"] == "no-store"


# ── grammar ──────────────────────────────────────────────────────────────────

def test_a_full_turn_follows_the_documented_part_order():
    out = stream.UiMessageStream("msg_01J9ZR0C")
    frames = [out.start(),
              out.card(cards.thinking("Đang tra quy định…")),
              *out.text("Theo Quy chế nghỉ phép 2026, anh chị có 12 ngày phép năm."),
              out.card(cards.citation(doc_id="kb_7f1", title="Quy chế nghỉ phép 2026",
                                      section="Điều 4")),
              out.card(cards.next_steps([{"id": "workflow:wf_leave_request",
                                          "label": "Xin nghỉ phép",
                                          "kind": "chip"}])),
              *out.finish()]
    parts = parse(frames)
    assert [p["type"] for p in parts] == [
        "start", "data-chat_card", "text-start", "text-delta", "text-end",
        "data-chat_card", "data-chat_card", "finish", "__done__"]
    assert parts[0]["messageId"] == "msg_01J9ZR0C"
    assert parts[-2]["finishReason"] == "stop"


def test_every_frame_carries_a_monotonic_sse_id():
    out = stream.UiMessageStream("msg_1")
    frames = [out.start(), out.card(cards.thinking("x")), *out.finish()]
    ids = [int(line[len("id: "):])
           for frame in frames for line in frame.splitlines()
           if line.startswith("id: ")]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)


def test_the_text_block_id_is_shared_by_start_delta_and_end():
    """Context7-documented requirement: the three parts of one text block must
    carry the SAME id or the client cannot group them."""
    out = stream.UiMessageStream("msg_1")
    parts = parse(out.text("x" * (stream.TEXT_CHUNK_CHARS * 2 + 5)))
    block_ids = {p["id"] for p in parts}
    assert len(block_ids) == 1
    assert [p["type"] for p in parts] == [
        "text-start", "text-delta", "text-delta", "text-delta", "text-end"]


def test_a_long_answer_is_chunked_but_never_altered():
    body = "Quy chế nghỉ phép 2026. " * 40
    out = stream.UiMessageStream("msg_1")
    parts = parse(out.text(body))
    assert "".join(p["delta"] for p in parts if p["type"] == "text-delta") == body


def test_blank_text_emits_no_text_block_at_all():
    """An empty text block renders as an empty bubble — worse than nothing."""
    assert stream.UiMessageStream("m").text("   ") == []


def test_every_card_frame_is_a_data_chat_card_with_a_validated_payload():
    jsonschema = pytest.importorskip("jsonschema")
    out = stream.UiMessageStream("msg_1")
    frames = [out.card(cards.thinking("x")),
              out.card(cards.held("verify_failed", "Em giữ lại câu trả lời."))]
    for part in parse(frames):
        assert part["type"] == stream.CARD_PART == "data-chat_card"
        jsonschema.validate(instance=part["data"], schema=chat_card_schema())


def test_json_never_travels_inside_a_text_delta():
    """Plan §2.2 invariant 2: prose in text parts, structure in card parts."""
    out = stream.UiMessageStream("msg_1")
    frames = [out.start(), out.card(cards.thinking("x")),
              *out.text("12 ngày phép năm."), *out.finish()]
    for part in parse(frames):
        if part["type"] == "text-delta":
            assert not part["delta"].lstrip().startswith(("{", "["))


def test_an_invalid_card_cannot_reach_the_wire():
    from services.runtime.ai.chat_card_schema import CardSchemaError

    with pytest.raises(CardSchemaError):
        stream.UiMessageStream("m").card({"card": "thinking"})


def test_the_writer_has_no_api_for_unverified_text():
    """The hold-the-text invariant (rules.md §4.6) is STRUCTURAL: there is no
    way to push a model delta through this writer, so no caller can forget.
    RED if someone adds a streaming passthrough."""
    api = {name for name in dir(stream.UiMessageStream)
           if not name.startswith("_")}
    assert api == {"card", "cards", "error", "finish", "seq", "start", "text"}


def test_an_in_stream_failure_ends_with_error_then_finish():
    out = stream.UiMessageStream("msg_1")
    parts = parse([out.start(), out.error("Em gặp lỗi."), *out.finish("error")])
    assert [p["type"] for p in parts] == ["start", "error", "finish", "__done__"]
    assert parts[1]["errorText"] == "Em gặp lỗi."


def test_finish_is_idempotent_so_a_turn_cannot_double_terminate():
    out = stream.UiMessageStream("msg_1")
    assert len(out.finish()) == 2
    assert out.finish() == []


# ── the relay (plan §2.6) ────────────────────────────────────────────────────

def test_the_relay_emits_one_card_per_change_and_stops_at_terminal():
    run = _FakeRun(["pending", "running", "running", "succeeded"])
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf_leave_request", steps_total=4,
        read_run=run, poll_seconds=0.0)))
    assert [c["phase"] for c in emitted] == ["pending", "running", "succeeded"]
    for card in emitted:
        validate_card(card)


def test_the_relay_parks_at_the_approval_barrier_and_hands_over_the_watch():
    """Plan §2.6: the turn ENDS at the barrier (a manager may take hours) and
    the client reconnects to ``/runs/{id}/events``."""
    run = _FakeRun(["running", "awaiting_approval", "awaiting_approval"])
    approval_row = {
        "approval_id": "appr_1", "run_id": "run_1", "status": "pending",
        "approver_role": "finance.approver", "created_at": "2026-10-16T10:30:00Z",
        "payload_json": {"manager": {"username": "finance.approver",
                                     "source": "user_override"}}}
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf_leave_request", steps_total=4,
        read_run=run, read_approval=lambda: approval_row, poll_seconds=0.0)))
    assert [c["card"] for c in emitted][-1] == "approval"
    assert emitted[-1]["state"] == "pending"
    assert [c["phase"] for c in emitted if c["card"] == "run_status"] == [
        "running", "awaiting_approval"]


def test_the_relay_parks_when_the_run_waits_for_the_person_to_sign_in():
    """v3-teach-byot O-5: ``awaiting_login`` is a PARK, not a step in progress.

    The turn must end (the person may take minutes or hours to sign in) and the
    card must carry the Vietnamese "please sign in" copy rather than "đang
    chạy". RED when ``awaiting_login`` is dropped from ``PARKED_RUN_PHASES``:
    the relay then polls to ``max_seconds`` instead of handing the watch back.
    """
    run = _FakeRun(["running", "awaiting_login", "awaiting_login"])
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf_leave_request", steps_total=4,
        read_run=run, poll_seconds=0.0, max_seconds=1.0)))
    assert [c["phase"] for c in emitted] == ["running", "awaiting_login"]
    # No approval card: nobody is being asked to decide anything.
    assert all(c["card"] == "run_status" for c in emitted)
    assert "đăng nhập" in emitted[-1]["status_text"]
    for card in emitted:
        validate_card(card)


def test_a_degraded_run_carries_its_reason_to_the_user():
    reason = "Số ngày phép còn lại là 0, chưa đủ 1 ngày xin nghỉ."
    run = _FakeRun(["running", "degraded"], error=reason)
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf_leave_request", steps_total=4,
        read_run=run, poll_seconds=0.0)))
    assert emitted[-1]["phase"] == "degraded"
    assert emitted[-1]["degraded_reason"] == reason


def test_a_code_shaped_degraded_reason_never_reaches_the_user():
    """#2113: ``runs.error`` stays raw for the run page; the card quotes it publicly."""
    from services.runtime.ai.kb_persona import RUN_ERROR_PUBLIC

    run = _FakeRun(["running", "degraded"], error="balance_days=0 < days=1")
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf_leave_request", steps_total=4,
        read_run=run, poll_seconds=0.0)))
    assert emitted[-1]["degraded_reason"] == RUN_ERROR_PUBLIC


def test_step_progress_comes_from_the_run_steps_rows():
    run = _FakeRun(["running", "succeeded"])
    steps = [{"step_id": "check_balance", "status": "succeeded"},
             {"step_id": "decide", "status": "running"}]
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf", steps_total=4, read_run=run,
        read_steps=lambda: steps, poll_seconds=0.0)))
    assert emitted[0]["step_index"] == 1
    assert emitted[0]["step_id"] == "decide"
    assert emitted[0]["steps_total"] == 4


def test_the_relay_gives_up_the_http_response_instead_of_hanging_forever():
    """A run that is neither terminal nor waiting must not hold the response
    open: the client already has the latest card and can reconnect."""
    run = _FakeRun(["running"])
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf", steps_total=1, read_run=run,
        max_seconds=1.0, poll_seconds=0.0)))
    assert [c["phase"] for c in emitted] == ["running"]
    assert run.reads > 1  # it did keep watching until the ceiling


def test_a_vanished_run_ends_the_relay_without_inventing_a_phase():
    emitted = asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf", steps_total=1,
        read_run=lambda: None, poll_seconds=0.0)))
    assert emitted == []


def test_the_relay_waits_on_the_injected_event_hook_when_given_one():
    """The bus only says "look again" — the DB row is the source of truth. The
    hook exists so a caller can wake on an event instead of polling."""
    run = _FakeRun(["running", "succeeded"])
    waits: list[float] = []

    async def _wait(timeout: float) -> bool:
        waits.append(timeout)
        return True

    asyncio.run(_collect(stream.relay_run_status(
        run_id="run_1", workflow_id="wf", steps_total=1, read_run=run,
        wait_for_event=_wait, poll_seconds=0.25)))
    assert waits == [0.25]
