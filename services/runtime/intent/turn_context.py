"""The turn's own context for the intent gateway's S2 (split from ``gateway`` for size).

An attached file can OFFER one label decided by code (spec cowork-sheet-row-enrich);
the gateway re-exports every name, so callers keep importing them from there.
Harness component: **Context**.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from . import router


@dataclass(frozen=True)
class ContextCandidate:
    """ONE label the turn's own context offers, decided by CODE (no model).

    E.g. an attached sheet whose link column matches a page-reader profile offers
    ``sheet_read:<proposal>`` (``intent/sheet_page_read.py``). ``inputs`` are the
    plan params (validated against the label's ``target_schema`` like any input).
    """

    label: str
    title: str
    inputs: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TurnContext:
    """What a turn carries besides text (an attachment), handed to S2.

    ``propose`` is called AFTER S0 passed — a refused turn never reaches the
    context's own work — and only when ``request`` (the person's own words, without
    the context's subject such as a filename) does not ask something else: a
    question about the file ("file này có bao nhiêu dòng?") keeps normal routing.
    An empty ``request`` with nothing proposed has nothing to route ⇒ the gateway
    answers ``clarify`` / ``context_empty`` instead of matching a filename.
    """

    propose: Callable[[], ContextCandidate | None]
    request: str = ""


def _asks_something_else(request: str) -> bool:
    """The person's own words ask HOW / a question rather than for the work the
    context offers (deterministic markers; a polite command that leads with a work
    verb — "cập nhật giúp em được không?" — still counts as the request).

    "không"/"chưa" mid-turn are negations, not a question (:func:`.grounding.asks_question`):
    a ticket key + its complaint ("TADS-1 KH nhận OTP dù không thao tác, nhờ kiểm tra giúp")
    is the request, so the intake the ticket offers is kept (#2698)."""
    from .grounding import asks_question, leads_with_work_verb

    text = (request or "").strip()
    if not text:
        return False
    # Negation-aware question check / Nhận câu hỏi, không coi phủ định giữa câu là hỏi
    return router.asks_how(text) or (asks_question(text) and not leads_with_work_verb(text))


__all__ = ["ContextCandidate", "TurnContext"]
