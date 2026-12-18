"""The FAQ review states the Portal shows + the FAQ display code (spec
kb-doc-faq-lifecycle R-2, R-21; requirement doc §6).

Governance component, pure functions — no SQL. The screen used to derive "Mở" vs
"Chờ duyệt" itself from ``approval_stage_id`` and a second read of the chain; it now
renders the server's verdict, computed here from the SAME chain the transition
endpoints resolve (``approval_chain.resolve_chain``) and the SAME "where does this row
wait" rule the engine uses (``faq_approval.pending_stage``: an archived step falls back
to the first active one, alias ids count as the step).

=================  =========================================================
``open``           Mở — waiting at the FIRST step of its chain, or in flight with
                   no chain configured (nobody has passed it on yet)
``pending``        Chờ duyệt — waiting at a later step (level 1 passed it on)
``approved``       Đã duyệt — ``published``
``cancelled``      Huỷ — ``rejected`` by a PERSON (a cancel code is recorded, R-7)
``blocked``        Cổng chặn — ``rejected`` with no human cancel code: the publish gate
                   quarantined it (no chain, ``section_missing``, rows before #2769).
                   Never shown as "Huỷ": nobody cancelled it (``faq_gate_proposal``)
``removed``        Đã gỡ — ``retracted`` / ``archived`` / ``deleted``
=================  =========================================================

``None`` is returned only when an in-flight row's chain could not be resolved (an
ambiguous step, ``STAGE_AMBIGUOUS``): the state is then unknown and the screen shows
the raw status — never a guess (degrade-to-resolvable).
"""
from __future__ import annotations

from typing import Any, Sequence

REVIEW_OPEN = "open"
REVIEW_PENDING = "pending"
REVIEW_APPROVED = "approved"
REVIEW_CANCELLED = "cancelled"
REVIEW_REMOVED = "removed"
REVIEW_BLOCKED = "blocked"
REVIEW_STATES: tuple[str, ...] = (
    REVIEW_OPEN, REVIEW_PENDING, REVIEW_APPROVED, REVIEW_CANCELLED, REVIEW_REMOVED,
    REVIEW_BLOCKED)

#: ``kb_faq.status`` → state, for every status that does not depend on the chain.
_BY_STATUS: dict[str, str] = {
    "published": REVIEW_APPROVED,
    "rejected": REVIEW_CANCELLED,
    "retracted": REVIEW_REMOVED,
    "archived": REVIEW_REMOVED,
    "deleted": REVIEW_REMOVED,
}
#: In flight — Mở or Chờ duyệt depending on the step it waits at.
_IN_FLIGHT = ("candidate", "changes_requested")


def review_state(row: dict[str, Any], chain: Sequence[Any] | None) -> str | None:
    """The R-2 state of ``row``. ``chain`` = the stages of the row's category chain
    (``()`` when none is configured, ``None`` when it could not be resolved). A
    ``rejected`` row is "Huỷ" only if a person cancelled it: the gate's verdict is read
    from :func:`faq_gate_proposal.proposal_of`, the one derivation of it."""
    from .faq_approval import pending_stage
    from .faq_gate_proposal import KIND_BLOCKED, proposal_of

    status = str(row.get("status") or "")
    found = proposal_of(row) if status == "rejected" else None
    if found is not None and found["kind"] == KIND_BLOCKED:
        return REVIEW_BLOCKED
    if status in _BY_STATUS:
        return _BY_STATUS[status]
    if status not in _IN_FLIGHT:
        return None
    if row.get("approval_stage_id") is None or chain == ():
        return REVIEW_OPEN
    if not chain:
        return None
    waiting = pending_stage(chain, row)
    return REVIEW_OPEN if waiting is not None and waiting.id == chain[0].id else REVIEW_PENDING


def statuses_for(states: Sequence[str]) -> tuple[str, ...]:
    """Every ``kb_faq.status`` a row in one of ``states`` can have — the SQL pre-filter of
    the list's ``review_state`` filter (#3102). A superset: Mở / Chờ duyệt share the
    in-flight statuses and Huỷ / Cổng chặn share ``rejected``, so the caller still keeps
    only the rows :func:`in_states` accepts."""
    wanted = set(states)
    out = [s for s, state in _BY_STATUS.items()
           if state in wanted or (state == REVIEW_CANCELLED and REVIEW_BLOCKED in wanted)]
    if wanted & {REVIEW_OPEN, REVIEW_PENDING}:
        out.extend(_IN_FLIGHT)
    return tuple(out)


def in_states(state: str | None, states: Sequence[str]) -> bool:
    """Whether a row whose computed state is ``state`` passes a ``states`` filter. An
    unknown state (``None``: the chain could not be resolved) is kept under Chờ duyệt —
    the row still waits on somebody, and a filter must not make it disappear."""
    return (state or REVIEW_PENDING) in states


def faq_display_code(document_code: Any, display_seq: Any) -> str | None:
    """``VB-YYYY-NNNNN-Fnnn`` (R-21) — ``None`` until both halves exist."""
    if not document_code or display_seq is None:
        return None
    return f"{document_code}-F{int(display_seq):03d}"


__all__ = [
    "REVIEW_APPROVED", "REVIEW_BLOCKED", "REVIEW_CANCELLED", "REVIEW_OPEN", "REVIEW_PENDING", "REVIEW_REMOVED",
    "REVIEW_STATES", "faq_display_code", "in_states", "review_state", "statuses_for",
]
