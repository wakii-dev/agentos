"""The ``POST /chat`` write path of Cowork conversations (spec cowork-chat-sessions H1 §2).

ONE wrapper around whatever stream the route chose (text / chip / form / confirm /
attachment / sheet run): every frame passes through UNCHANGED, and the frames the
client received are what gets stored — the final text (``text-delta`` parts) and the
cards (``data-chat_card`` parts, re-validated, ``thinking`` dropped). Observing the
wire instead of each stream's internals is deliberate: there is no second description
of a turn that could drift from what the person saw.

Best effort, AFTER the reply: storage runs once the stream ended (or the client went
away), on its own pooled connection, shielded from cancellation. A storage failure is
logged and counted (``agentos_cowork_transcript_write_total{outcome="failed"}``) and
never reaches the chat turn — the frames were already delivered.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator, Callable

import anyio

logger = logging.getLogger("agentos.api.cowork_transcript")

#: What a non-text message stores as the user's side (never an id or a label).
_USER_TEXT = {
    "chip": "Chọn một gợi ý",
    "form": "Gửi biểu mẫu",
    "attachment": "Gửi tệp đính kèm",
}


def user_text(message: Any) -> str:
    """The user's side of the turn: the typed text, else a short templated line."""
    text = str(getattr(message, "text", "") or "").strip()
    if text:
        return text
    kind = str(getattr(message, "kind", "") or "")
    if kind == "confirm":
        return "Đồng ý" if getattr(message, "decision", "") == "approve" else "Thôi"
    return _USER_TEXT.get(kind, "")


#: Messages that answer a card of an earlier turn (their ``of_turn`` = that card's key).
_ANSWER_KINDS = ("confirm", "form")


def answers_turn_id(message: Any) -> str | None:
    """The card a ``confirm`` / ``form`` message answers (its ``of_turn``), else ``None``.
    Stored on the user turn so a reopened thread re-links the answer to its task block."""
    if str(getattr(message, "kind", "") or "") not in _ANSWER_KINDS:
        return None
    return str(getattr(message, "of_turn", "") or "").strip() or None


class _Turn:
    """Accumulates the text, cards and error of one streamed turn."""

    def __init__(self) -> None:
        self.text: list[str] = []
        self.cards: list[dict[str, Any]] = []
        self.error = ""

    def observe(self, frame: Any) -> None:
        for line in str(frame).splitlines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            try:
                part = json.loads(line[len("data: "):])
            except ValueError:
                continue
            kind = part.get("type") if isinstance(part, dict) else None
            if kind == "text-delta":
                self.text.append(str(part.get("delta") or ""))
            elif kind == "data-chat_card" and isinstance(part.get("data"), dict):
                self.cards.append(part["data"])
            elif kind == "error":
                self.error = str(part.get("errorText") or "")


def _persist(connection: Callable[[], Any], *, tenant_id: str, owner_id: str,
             body: Any, turn: _Turn) -> None:
    from services.runtime import cowork_conversation_store as store

    try:
        with connection() as conn:
            store.record_exchange(
                conn, tenant_id=tenant_id, owner_id=owner_id,
                conversation_id=str(body.conversation_id), user_text=user_text(body.message),
                assistant_text="".join(turn.text), cards=turn.cards, notice=turn.error,
                answers_turn_id=answers_turn_id(body.message))
    except Exception:  # noqa: BLE001 — best effort by contract (H1 §2): count, never raise
        store.TRANSCRIPT_WRITES.labels(outcome="failed").inc()
        logger.exception("cowork transcript write failed (conversation=%s)",
                         getattr(body, "conversation_id", ""))


async def record_turn(stream: AsyncIterator[str], principal: Any, tenant_id: str,
                      body: Any, *, connection: Callable[[], Any]) -> AsyncIterator[str]:
    """Relay ``stream`` frame by frame, then store the exchange (best effort)."""
    turn = _Turn()
    try:
        async for frame in stream:
            turn.observe(frame)
            yield frame
    finally:
        with anyio.CancelScope(shield=True):
            await asyncio.to_thread(
                _persist, connection, tenant_id=tenant_id,
                owner_id=str(getattr(principal, "username", "") or ""), body=body, turn=turn)


__all__ = ["answers_turn_id", "record_turn", "user_text"]
