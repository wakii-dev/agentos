"""The ``/chat`` ``attachment`` turn — a file the person attached + an optional
sentence (spec cowork-sheet-row-enrich H8, R-1).

Harness mapping (rules §0): **Security** (ownership is resolved BEFORE the stream
opens; the filename and the sentence go through the SAME Cowork input guard every
free-text value takes) + **Orchestration** (the turn renders through the ONE frame
sequencer ``chat_stream.UiMessageStream``).

Two seams, called by ``services/api/routes_chat_gateway.py``:

* :func:`open_turn` — resolves the attachment for (tenant, caller, conversation) and
  raises ``404 ATTACHMENT_NOT_FOUND`` (problem+json, before any frame) when it is not
  the caller's in THIS conversation; otherwise returns :func:`handle`'s stream.
* :func:`handle` — the turn (Stage 2, H2). Contract unchanged from Stage 1:

      handle(principal, tenant_id, body, attachment_row, *, connection)
          -> AsyncIterator[str]          # SSE frames (``UiMessageStream``)

  ``attachment_row`` is the ``chat_attachments`` row; ``connection`` is the route's
  connection factory. Stream: ``start`` → (``held`` on a guard refusal) | ``thinking``
  → text → cards → ``finish`` + ``[DONE]``; a failure after ``start`` is an ``error``
  part, never a torn stream.

Guard: ``_guard`` (the surface's fail-closed door) judges ``filename\nsentence``
first; the gateway's S0 then judges the IDENTICAL string (same surface + turn), so
with the guard verdict cache on it is a cache hit, not a second model call.

Routing (ADR-0064 — no separate attachment branch): after the input guard, the turn
goes through the Intent Gateway via ``surface_cowork.run_turn`` with a
``gateway.TurnContext`` whose proposer is ``intent/sheet_page_read.Proposer``:

* applicable (H1 ``page_read_plan.propose`` returned a proposal and the sentence does
  not ask something else) ⇒ plan ``sheet_page_read`` ⇒ ``sheet_preview`` →
  ``work_plan`` → ``confirm`` (+ ``permission_request`` without a read grant);
* a sentence the context does not answer ⇒ the gateway's normal routing, with a
  ``sheet_preview`` of the file first when it is readable;
* no sentence and nothing proposed (``clarify/context_empty``) ⇒ a short reply +
  ``sheet_preview`` + a ``next_steps`` chip; an unreadable file ⇒ plain Vietnamese.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import replace
from typing import Any, AsyncIterator, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from services.api.routes_intent import MAX_TEXT_CHARS
from services.runtime.chat_attachments_store import ATTACHMENT_ID_PATTERN

logger = logging.getLogger("agentos.runtime.ai.chat_attachment_turn")

#: In-stream failure copy (same words as the gateway's other turns).
_ERROR_COPY = "Em gặp lỗi khi xử lý lượt này. Anh chị thử lại giúp em nhé."


class AttachmentMessage(BaseModel):
    """``{kind: "attachment", attachment_id, text?}`` — one member of the ``/chat``
    message union (``routes_chat_gateway.ChatMessage``)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["attachment"]
    attachment_id: str = Field(pattern=ATTACHMENT_ID_PATTERN)
    text: str | None = Field(default=None, max_length=MAX_TEXT_CHARS)


def _not_found() -> Exception:
    from services.api.errors import workflow_problem

    detail = "Không tìm thấy tệp đính kèm này trong cuộc trò chuyện."
    return workflow_problem(
        "ATTACHMENT_NOT_FOUND", detail=detail, detail_en="Attachment not found.",
        resolution="Anh chị đính kèm lại tệp rồi gửi lại giúp em.",
        resolution_en="Attach the file again and resend.",
        scope="chat_gateway", phase="chat",
        extensions={"reason": "attachment_not_found"})


def resolve(connection: Callable[[], Any], *, principal: Any, tenant_id: str,
            body: Any) -> dict[str, Any] | None:
    """The caller's ``active`` attachment in ``body.conversation_id``, else ``None``."""
    from services.runtime import chat_attachments_store

    with connection() as conn:
        return chat_attachments_store.get_owned(
            conn, tenant_id=tenant_id, user_sub=principal.username,
            conversation_id=body.conversation_id,
            attachment_id=body.message.attachment_id)


async def open_turn(principal: Any, tenant_id: str, body: Any, *,
                    connection: Callable[[], Any]) -> AsyncIterator[str]:
    """Ownership first (HTTP 404 before the stream), then the turn's frames."""
    row = await asyncio.to_thread(resolve, connection, principal=principal,
                                  tenant_id=tenant_id, body=body)
    if row is None:
        raise _not_found()
    return handle(principal, tenant_id, body, row, connection=connection)


def _guard(connection: Callable[[], Any], *, tenant_id: str, turn_id: str,
           filename: str, text: str) -> str | None:
    """The Cowork input guard on the filename + sentence (``None`` ⇒ allow).

    ``surface_cowork.guard_form_values`` is the surface's ONE door for free text that
    does not pass through the intent gateway's S0: fail-closed, metered, Tím's
    refusal copy. With no field types every value is judged as free text."""
    from .surface_cowork import guard_form_values

    with connection() as conn:
        return guard_form_values(conn, values={"filename": filename, "text": text},
                                 fields=(), tenant_id=tenant_id, turn_id=turn_id)


def _today(tenant_id: str) -> Any:
    """The tenant's calendar day (same rule as ``routes_chat_gateway._today``)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from services.api.config import tenant_timezone

    return datetime.now(ZoneInfo(tenant_timezone(tenant_id))).date()


def _read_object(object_key: str) -> bytes:
    """The attachment's bytes from object storage (the store ``/uploads`` wrote to)."""
    from services.api.config_infra import get_s3_bucket_if_set
    from services.infra.s3_client import get_s3_client

    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise RuntimeError("object storage is not configured")
    return get_s3_client().get_object(Bucket=bucket, Key=object_key)["Body"].read()


def _preview(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """``(sheet_preview card, None)`` or ``(None, plain reason)`` for an unreadable file."""
    from services.runtime import sheet_profile

    from . import chat_cards as cards

    filename = str(row.get("filename") or "")
    try:
        profile = sheet_profile.profile_sheet(_read_object(str(row["object_key"])), filename)
    except ValueError as exc:  # WorkbookUnsupportedError is one (carries ``reason``)
        return None, _unreadable_copy(filename, exc)
    links = profile.get("link_columns") or []
    return cards.sheet_preview(
        attachment_id=str(row["attachment_id"]), filename=filename, profile=profile,
        link_column=str(links[0]["name"]) if links else None), None


def _unreadable_copy(filename: str, exc: ValueError) -> str:
    reason = getattr(exc, "reason", "")
    if reason:
        return f"Em chưa đọc được file {filename}: {reason}."
    return (f"Em chưa đọc được file {filename} — file có thể trống hoặc bị hỏng. "
            "Anh chị kiểm tra lại rồi gửi lại giúp em nhé.")


def _render_context(conn: Any, outcome: Any, *, proposer: Any, principal: Any,
                    tenant_id: str, row: dict[str, Any]) -> Any:
    """``run_turn``'s ``on_context``: the sheet plan, or "nothing to do yet"."""
    from services.runtime.intent import sheet_page_read

    from . import chat_cards as cards
    from .surface_cowork import TurnResult

    filename = str(row.get("filename") or "")
    if outcome.plan is not None and proposer.proposal is not None:
        reply = sheet_page_read.reply_for_plan(
            conn, plan=outcome.plan, proposal=proposer.proposal, principal=principal,
            tenant_id=tenant_id, filename=filename)
        return TurnResult(outcome.turn_id, text=reply.text, cards=reply.cards)
    if proposer.unreadable is not None:
        return TurnResult(outcome.turn_id, text=_unreadable_copy(filename, proposer.unreadable))
    preview, problem = _preview(row)
    if preview is None:
        return TurnResult(outcome.turn_id, text=str(problem))
    chips = cards.next_steps([{"id": "teach", "kind": "chip",
                               "label": "Dạy em việc với file này"}], outcome.turn_id)
    text = (f"Dạ, em đã xem file {filename}: {preview['row_count']} dòng, "
            f"{len(preview['columns'])} cột. Anh chị muốn em làm gì với file này? Ví dụ: "
            "«cập nhật số liệu cho các link trong file».")
    return TurnResult(outcome.turn_id, text=text,
                      cards=tuple(c for c in (preview, chips) if c))


def _route(principal: Any, tenant_id: str, *, turn_id: str, row: dict[str, Any],
           sentence: str, judged: str, connection: Callable[[], Any]) -> Any:
    """One gateway turn with the attachment as context → ``TurnResult``."""
    from services.api._intent_chat import teach_opener
    from services.runtime.intent.gateway import TurnContext
    from services.runtime.intent.sheet_page_read import Proposer

    from .surface_cowork import run_turn

    rendered: list[bool] = []

    def on_context(outcome: Any) -> Any:
        rendered.append(True)
        return _render_context(conn, outcome, proposer=proposer, principal=principal,
                               tenant_id=tenant_id, row=row)

    with connection() as conn:
        proposer = Proposer(conn, tenant_id=tenant_id, user_sub=principal.username,
                            attachment=row, text=sentence or None)
        result = run_turn(
            conn, principal=principal, tenant_id=tenant_id, kind="attachment",
            text=judged, today=_today(tenant_id), turn_id=turn_id,
            open_teach=teach_opener(principal, tenant_id),
            turn_context=TurnContext(propose=proposer, request=sentence),
            on_context=on_context, conversation_id=str(row.get("conversation_id") or ""))
    if rendered or any(c.get("card") == "held" for c in result.cards):
        return result
    # The gateway routed the sentence elsewhere: show what the file holds first.
    preview, _problem = _preview(row)
    if preview is None:
        return result
    return replace(result, cards=(preview, *result.cards))


async def handle(principal: Any, tenant_id: str, body: Any,
                 attachment_row: dict[str, Any], *,
                 connection: Callable[[], Any]) -> AsyncIterator[str]:
    """The attachment turn — see the module docstring."""
    from services.runtime.intent.gateway import new_turn_id

    from . import chat_cards as cards
    from .chat_stream import UiMessageStream

    out = UiMessageStream("msg_" + secrets.token_hex(6))
    yield out.start()
    filename = str(attachment_row.get("filename") or "")
    sentence = str(body.message.text or "").strip()
    try:
        turn_id = body.turn_id or new_turn_id()
        refusal = await asyncio.to_thread(
            _guard, connection, tenant_id=tenant_id, turn_id=turn_id,
            filename=filename, text=sentence)
        if refusal:
            yield out.card(cards.held("guard_blocked", refusal))
        else:
            yield out.card(cards.thinking(f"Em đang xem file {filename}…"))
            judged = "\n".join(p for p in (filename, sentence) if p)
            result = await asyncio.to_thread(
                _route, principal, tenant_id, turn_id=turn_id, row=attachment_row,
                sentence=sentence, judged=judged, connection=connection)
            for frame in out.text(result.text):
                yield frame
            for card in result.cards:
                yield out.card(card)
    except Exception:  # noqa: BLE001 — terminal: never a torn stream
        logger.exception("chat attachment turn failed (attachment=%s)",
                         attachment_row.get("attachment_id"))
        yield out.error(_ERROR_COPY)
    for frame in out.finish():
        yield frame


__all__ = ["AttachmentMessage", "handle", "open_turn", "resolve"]
