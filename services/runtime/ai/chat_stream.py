"""The SSE wire for a Cowork turn: AI SDK **UI message stream** (G-18).

Harness component: **Orchestration** (the transport) + **Validation** (nothing
reaches the wire unvalidated).

Wire format verified with Context7 on 2026-10-16 against ``/websites/ai-sdk_dev``
(ai-sdk.dev/docs/ai-sdk-core/testing · ai-sdk.dev/docs/reference/ai-sdk-ui/
create-ui-message-stream-response):

* each frame is ``data: <json>\\n\\n``; the stream ends with ``data: [DONE]``;
* part types used here: ``start`` · ``text-start`` · ``text-delta{delta}`` ·
  ``text-end`` · ``data-<name>{data}`` · ``error{errorText}`` ·
  ``finish{finishReason}``;
* response headers: ``Content-Type: text/event-stream`` **and**
  ``x-vercel-ai-ui-message-stream: v1``.

The plan (§2.2) additionally prefixes every frame with an SSE ``id:`` line. That
is a standard SSE field the AI SDK parser ignores (it reads ``data:``), and it is
what makes a tcpdump/curl transcript diffable per turn — so it stays.

**The invariant this module exists for** (rules.md §4.6, plan §2.2 invariant 1):
there is NO api to stream raw model output. :meth:`UiMessageStream.text` takes a
COMPLETE, already-verified string — so "no ``text-delta`` before the verifier and
the output guard have passed" is structural here, not a rule someone has to
remember. Everything that is not prose goes out as a ``data-chat_card`` frame,
and each card is schema-checked on the way (plan §2.2 invariant 2).

:func:`relay_run_status` is the other half of the turn: it watches a started run
and yields ``run_status`` cards. Its I/O is INJECTED (a subscribe callable and a
read callable), so it is testable without Temporal, without the SSE bus and
without an app singleton — and so this runtime module never imports the API
layer.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator, Awaitable, Callable, Iterable, Mapping

from . import chat_cards as cards
from .chat_card_schema import PARKED_RUN_PHASES, TERMINAL_RUN_PHASES, validate_card

logger = logging.getLogger("agentos.runtime.ai.chat_stream")

#: Response headers of a UI message stream (Context7-verified, see docstring).
#: ``no-store`` + ``X-Accel-Buffering: no`` mirror every other SSE route in this
#: repo (``routes_kb_chat``, ``routes_streams``): nginx must not buffer a stream.
SSE_HEADERS: dict[str, str] = {
    "x-vercel-ai-ui-message-stream": "v1",
    "Cache-Control": "no-store",
    "X-Accel-Buffering": "no",
}
SSE_MEDIA_TYPE = "text/event-stream"
DONE_TERMINATOR = "data: [DONE]\n\n"

#: Name of the custom data part carrying a card: ``data-chat_card`` on the wire.
CARD_PART = "data-chat_card"

#: Chunk size for splitting a verified answer into ``text-delta`` parts. Purely
#: cosmetic (the text is already final) — it keeps a long answer from arriving as
#: one giant frame, which some proxies buffer.
TEXT_CHUNK_CHARS = 180

#: Hard ceiling on how long ONE chat turn may hold the HTTP response open while
#: watching a run. An approval barrier can take hours, so the turn ENDS at the
#: barrier (plan §2.6) and the client reconnects to ``/runs/{id}/events``; this
#: ceiling only bounds a run that is neither terminal nor waiting.
RELAY_MAX_SECONDS = 150.0
#: How often the relay re-reads the run row when the bus is quiet.
RELAY_POLL_SECONDS = 1.0


def frame(part_type: str, seq: int, **fields: Any) -> str:
    """One SSE frame: ``id: <seq>`` + ``data: {"type": …, …}``."""
    payload = {"type": part_type, **fields}
    body = json.dumps(payload, ensure_ascii=False, default=str)
    return f"id: {seq}\ndata: {body}\n\n"


class UiMessageStream:
    """Sequencer for one turn's frames. Not thread-safe (one turn, one task)."""

    def __init__(self, message_id: str) -> None:
        self._seq = 0
        self._message_id = str(message_id)
        self._text_blocks = 0
        self._finished = False

    def _next(self) -> int:
        self._seq += 1
        return self._seq

    @property
    def seq(self) -> int:
        return self._seq

    def start(self) -> str:
        return frame("start", self._next(), messageId=self._message_id)

    def card(self, card: Mapping[str, Any]) -> str:
        """A ``data-chat_card`` frame. Validates — an invalid card raises."""
        validated = validate_card(card)
        self._text_blocks += 1
        return frame(CARD_PART, self._next(), id=f"c{self._text_blocks}",
                     data=validated)

    def cards(self, items: Iterable[Mapping[str, Any] | None]) -> list[str]:
        return [self.card(item) for item in items if item]

    def text(self, text: str) -> list[str]:
        """``text-start`` → ``text-delta``\\* → ``text-end`` for FINAL text.

        There is deliberately no incremental API: the only text this surface may
        emit is text a deterministic verifier and the output guard already
        cleared (rules.md §4.6). Empty/blank text emits nothing — an empty text
        block would render as a blank bubble.
        """
        body = str(text or "")
        if not body.strip():
            return []
        self._text_blocks += 1
        block = f"t{self._text_blocks}"
        frames = [frame("text-start", self._next(), id=block)]
        for index in range(0, len(body), TEXT_CHUNK_CHARS):
            frames.append(frame("text-delta", self._next(), id=block,
                                delta=body[index:index + TEXT_CHUNK_CHARS]))
        frames.append(frame("text-end", self._next(), id=block))
        return frames

    def error(self, error_text: str) -> str:
        """An ``error`` part — used ONLY after the stream is already open.

        A failure before the first frame is an HTTP problem+json response; once
        the client is streaming, the turn must end with a frame that says so
        instead of a torn connection (plan §2.1).
        """
        return frame("error", self._next(), errorText=str(error_text))

    def finish(self, reason: str = "stop") -> list[str]:
        """``finish`` + the ``[DONE]`` terminator. Idempotent."""
        if self._finished:
            return []
        self._finished = True
        return [frame("finish", self._next(), finishReason=str(reason)),
                DONE_TERMINATOR]


def _step_progress(steps: Iterable[Mapping[str, Any]]) -> tuple[int, str | None]:
    """``(done_count, current_step_id)`` from ``run_steps`` rows.

    ``current`` is the FIRST unfinished step — what the person is waiting on. A
    run whose rows are all finished has no current step, so the last step id is
    reported instead of ``None``: "it ended on this step" is information, where
    an empty id is not.
    """
    done = 0
    current: str | None = None
    last: str | None = None
    for row in steps or ():
        status = str(row.get("status") or "")
        step_id = str(row.get("step_id") or "") or None
        if step_id:
            last = step_id
        if status in ("succeeded", "success", "skipped"):
            done += 1
        elif current is None and status in ("running", "pending", "queued",
                                            "awaiting_approval"):
            current = step_id
    return done, current or last


def _wait_kind_reader(run_id: str) -> Callable[[], tuple[str | None, str | None]]:
    """Default ``read_wait_kind``: the runtime store's own answer (one rule,
    ``session_resume.login_wait``) — ``(kind, person who must sign in again)``. A failed read is
    "unknown" (``(None, None)`` ⇒ the card keeps the generic connection guide) — logged, never
    raised into the stream."""
    def read() -> tuple[str | None, str | None]:
        try:
            from ..session_resume import login_wait
            from ..store import Store

            return login_wait(Store(), run_id)
        except Exception:  # noqa: BLE001
            logger.warning("chat relay: wait kind of %s not read", run_id, exc_info=True)
            return None, None
    return read


def _step_text_reader(run_id: str) -> Callable[[str | None], str]:
    """Default ``read_step_text``: what the run is doing and on which machine (#3326).
    A failed read keeps the plain phase text."""
    def read(step_id: str | None) -> str:
        try:
            from ..devices.step_words import run_step_text
            from ..store import Store

            return run_step_text(Store(), run_id, step_id)
        except Exception:  # noqa: BLE001 — words on a card never end the stream
            logger.warning("chat relay: step of %s not read", run_id, exc_info=True)
            return ""
    return read


def _failure_text(run: Mapping[str, Any], run_id: str) -> str:
    """The failed card's line: the phase sentence, then where and why it stopped (#3345).
    A failed read keeps the plain phase text."""
    try:
        from ..store import Store
        from .run_failure import read_failure_sentence

        sentence = read_failure_sentence(Store(), {**run, "run_id": run_id})
    except Exception:  # noqa: BLE001 — words on a card never end the stream
        logger.warning("chat relay: failure of %s not read", run_id, exc_info=True)
        return ""
    return f"{cards._PHASE_TEXT['failed']} {sentence}" if sentence else ""


def _kind_and_person(answer: Any) -> tuple[str | None, str | None]:
    """A ``read_wait_kind`` answer as ``(kind, person)`` — a bare kind (older readers) has no person."""
    if isinstance(answer, tuple):
        return (answer[0] if answer else None), (answer[1] if len(answer) > 1 else None)
    return answer, None


async def relay_run_status(
    *, run_id: str, workflow_id: str, steps_total: int,
    read_run: Callable[[], Mapping[str, Any] | None],
    read_steps: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
    read_approval: Callable[[], Mapping[str, Any] | None] | None = None,
    wait_for_event: Callable[[float], Awaitable[bool]] | None = None,
    max_seconds: float = RELAY_MAX_SECONDS,
    poll_seconds: float = RELAY_POLL_SECONDS,
    read_wait_kind: Callable[[], Any] | None = None,
    read_recheck: Callable[[Mapping[str, Any]], bool] | None = None,
    read_step_text: Callable[[str | None], str] | None = None,
    read_failure: Callable[[Mapping[str, Any], str], str] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Yield ``run_status`` (and a final ``approval``) card for a started run.

    The DB row is the source of truth for ``phase`` — the bus only says "look
    again". That is deliberate: an event vocabulary can grow (``run.created``,
    ``step.started``, ``approval.created`` …) without this relay having to agree
    with it, and a missed event degrades to a one-second poll instead of a stuck
    card. Cards are only yielded when something CHANGED, so a quiet run does not
    spam the client.

    Ends when the run reaches a terminal phase, when it PARKS on a person
    (``awaiting_approval`` — plan §2.6, a manager may sleep for hours; or
    ``awaiting_login`` — v3-teach-byot O-5, the person the run acts for must sign
    in first), or at ``max_seconds``. In the park cases the client reconnects to
    the run stream instead of holding HTTP open. The last case yields nothing
    extra: the client already has the latest card and can reconnect with
    ``Last-Event-ID``.

    ``read_recheck(run)`` (``chat_run_followup.recheck_of_run`` bound to the store) is read
    only when the run is ``degraded``: ``False`` ⇒ every cause is a business stop and the
    card says so (#2953) instead of «Đã dừng giữa chừng».
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(1.0, float(max_seconds))
    last: tuple | None = None
    while True:
        run = await asyncio.to_thread(read_run)
        if run is None:
            logger.warning("chat relay: run %s disappeared", run_id)
            return
        phase = str(run.get("status") or "pending")
        done, current = 0, None
        if read_steps is not None:
            rows = await asyncio.to_thread(read_steps)
            done, current = _step_progress(rows)
        wait_kind = wait_for = None
        if phase == "awaiting_login":  # why it waits (#2374) and who must act (#2418)
            wait_kind, wait_for = _kind_and_person(
                await asyncio.to_thread(read_wait_kind or _wait_kind_reader(run_id)))
        recheck = None
        if phase == "degraded" and read_recheck is not None:
            try:
                recheck = await asyncio.to_thread(read_recheck, run)
            except Exception:  # noqa: BLE001 — unknown ⇒ the plain text; a read error never ends the stream
                logger.warning("run %s: recheck not read", run_id, exc_info=True)
        doing = ""
        if phase == "running" and read_steps is not None:
            doing = await asyncio.to_thread(read_step_text or _step_text_reader(run_id), current)
        elif phase == "failed":
            doing = await asyncio.to_thread(read_failure or _failure_text, run, run_id)
        signature = (phase, done, current, wait_kind, wait_for, recheck, doing)
        if signature != last:
            last = signature
            yield cards.run_status(
                run_id=run_id, workflow_id=workflow_id, phase=phase,
                step_index=done, steps_total=max(steps_total, done),
                step_id=current, wait_kind=wait_kind, wait_for=wait_for, recheck=recheck,
                status_text=doing, degraded_reason=(str(run.get("error") or "") or None)
                if phase == "degraded" else None)
        if phase in TERMINAL_RUN_PHASES:
            return
        if phase in PARKED_RUN_PHASES:
            # Parked on a person. ``awaiting_approval`` has an approval row to
            # show; ``awaiting_login`` (v3-teach-byot O-5) has none — the card's
            # own status_text already names what the person must do. Either way
            # the turn ENDS: holding HTTP open would poll for hours.
            if phase == "awaiting_approval" and read_approval is not None:
                row = await asyncio.to_thread(read_approval)
                if row:
                    yield cards.approval_from_row(row)
            return
        if loop.time() >= deadline:
            logger.info("chat relay: run %s still %s after %ss — handing the "
                        "watch back to the client", run_id, phase, max_seconds)
            return
        if wait_for_event is not None:
            await wait_for_event(poll_seconds)
        else:
            await asyncio.sleep(poll_seconds)


__all__ = [
    "CARD_PART", "DONE_TERMINATOR", "RELAY_MAX_SECONDS", "RELAY_POLL_SECONDS",
    "SSE_HEADERS", "SSE_MEDIA_TYPE", "TEXT_CHUNK_CHARS", "UiMessageStream",
    "frame", "relay_run_status",
]
