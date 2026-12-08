"""The conversation's STATE, one value per thread (spec ``kb-faq-generation-coverage``
D-8, #2817) — Harness · Context.

A follow-up ("còn nhân viên nữ thì sao?") is only answerable against what the thread
has already settled: which DOCUMENTS were cited, which QUESTION was answered, which
UNIT the conversation is pinned to, and which slot spans that answer was about.
Before this module each consumer re-derived its own slice of that from the transcript
(the R-4 anchor read citations, the rewrite read the raw history). Now ONE pure
function, :func:`state_from_rows`, builds an immutable :class:`ConversationState` from
the rows :func:`kb_answer_stages.history_rows` already read (memoised per turn — no
second query), and every consumer reads a projection of it:

====================  ============================================================
slot                  where it lives (one home each — nothing is stored twice)
====================  ============================================================
documents             ``kb_message.citations`` of the newest ANSWERED assistant row
                      (exactly the rows the R-4 anchor used — :mod:`kb_followup_topic`
                      now projects :class:`Anchor` from this state)
question              that row's ``standalone_question``, else the user row that
                      preceded it (the question the answer was given to)
unit                  ``kb_message.scope_id`` of that row (``kb_conversation.scope_id``
                      stays the ONE writer of the thread's standing unit, stage S)
turn slots            ``kb_message.turn_state`` (JSONB, NEW): how the turn's question
                      was resolved (rewrite outcome + source) and the slot spans the
                      D-10 check decided on. Written once, at ``emit_done``
====================  ============================================================

Rows without ``turn_state`` (every row written before this column existed) simply
have no slot spans: the state degrades to the documents/question/unit slots and the
cascade behaves exactly as before (degrade-to-resolvable, rules G0 inv. 4).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from typing import Any, Sequence

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: ``kb_message.verdict`` of a turn that actually established a subject. An ask-back
#: or a refusal settled nothing, so inheriting its documents would propagate a
#: mistake down the thread (unchanged rule of the R-4 anchor).
ANCHORING_VERDICT = "answered"

#: Version of the ``turn_state`` JSONB shape. A reader ignores a payload whose
#: version it does not know (fail toward "no slot spans", never a misread).
TURN_STATE_VERSION = 1

#: How the turn's question was resolved — the bounded ``turn_state.rewrite.source``
#: vocabulary (spec stage-0 handoff §6 point 7: the golden needs it per turn).
SOURCE_MODEL = "model"
SOURCE_SLOT = "slot"
SOURCE_UNIT_SWITCH = "unit_switch"
SOURCE_GATED = "gated"
SOURCE_NONE = "none"

#: Per-turn memo attribute, the same pattern as ``kb_answer_history._HISTORY_ATTR``
#: (``KbTurn`` is a plain dataclass; the lifetime is the turn's).
_STATE_ATTR = "_kb_conversation_state"


@dataclass(frozen=True)
class ConversationState:
    """What the thread has settled — immutable, one per turn."""

    document_ids: frozenset[int] = frozenset()
    standalone_question: str = ""
    asked_question: str = ""
    scope_id: int | None = None
    turn_state: dict[str, Any] = field(default_factory=dict)

    @property
    def question(self) -> str:
        """The question the last answer was given to (resolved form first)."""
        return self.standalone_question or self.asked_question

    @property
    def settled(self) -> bool:
        """``True`` once an answered, cited turn exists in the thread."""
        return bool(self.document_ids)


EMPTY = ConversationState()


def document_ids_of(citations: Any) -> frozenset[int]:
    """Document ids carried by a stored ``kb_message.citations`` JSONB value."""
    found: set[int] = set()
    for row in citations or ():
        if not isinstance(row, dict):
            continue
        try:
            found.add(int(row["document_id"]))
        except (KeyError, TypeError, ValueError):
            continue
    return frozenset(found)


def _turn_state(value: Any) -> dict[str, Any]:
    """A stored ``turn_state`` of a known version, else ``{}``."""
    if isinstance(value, dict) and value.get("v") == TURN_STATE_VERSION:
        return dict(value)
    return {}


def state_from_rows(rows: Sequence[dict[str, Any]]) -> ConversationState:
    """The thread's state — PURE, unit-testable on fake transcript rows.

    Walks NEWEST-first and stops at the most recent ANSWERED assistant row that
    cited something (the R-4 rule: the newest settled subject is the one a pronoun
    refers to; merging every document ever cited would forbid moving on). The
    current turn's own user row carries no citations, so it never matches.
    """
    rows = list(rows or ())
    for index in range(len(rows) - 1, -1, -1):
        row = rows[index]
        if row.get("role") != "assistant" or row.get("verdict") != ANCHORING_VERDICT:
            continue
        ids = document_ids_of(row.get("citations"))
        if not ids:
            continue
        asked = ""
        for earlier in reversed(rows[:index]):
            if earlier.get("role") == "user":
                asked = str(earlier.get("content") or "").strip()
                break
        scope = row.get("scope_id")
        return ConversationState(
            document_ids=ids,
            standalone_question=str(row.get("standalone_question") or "").strip(),
            asked_question=asked,
            scope_id=int(scope) if scope else None,
            turn_state=_turn_state(row.get("turn_state")),
        )
    return EMPTY


def _rows(turn: Any) -> list[dict[str, Any]]:
    """The turn's transcript through the ONE memoised reader — the same door the
    R-4 anchor reads (lazy import: the stages module imports this one)."""
    from .kb_answer_stages import history_rows

    try:
        return list(history_rows(turn) or ())
    except Exception:  # noqa: BLE001 — an unreadable thread is a thread with no state
        logger.debug("kb turn %s: transcript unavailable for the conversation state",
                     getattr(turn, "turn_id", "?"), exc_info=True)
        return []


def state(turn: Any) -> ConversationState:
    """:func:`state_from_rows` for this turn, computed once."""
    found = getattr(turn, _STATE_ATTR, None)
    if found is None:
        found = state_from_rows(_rows(turn))
        setattr(turn, _STATE_ATTR, found)
    return found


def turn_state_payload(
    *, outcome: str, source: str, detail: Sequence[str] = (),
    slot: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The ``kb_message.turn_state`` value for one turn (writer side of the contract
    read by :func:`state_from_rows`). ``slot`` holds UNREDACTED spans of the
    resolved question only — the same PII rule as ``standalone_question``."""
    payload: dict[str, Any] = {
        "v": TURN_STATE_VERSION,
        "rewrite": {"outcome": str(outcome), "source": str(source),
                    "detail": [str(d) for d in detail or ()]},
    }
    if slot:
        payload["slot"] = {str(k): str(v) for k, v in slot.items()}
    return payload


def follow_up(question: str, settled: ConversationState = EMPTY) -> bool:
    """THE one answer to "does this question need the thread?" (#2861).

    Both readers ask HERE: the rewrite gate (:func:`kb_rewrite.is_standalone_question`)
    and :func:`rewrite_inputs`. Before #2861 the gate decided from frame words alone
    while the anchor, in the same turn, treated the thread as settled — so an elided
    follow-up ("đi 3 ngày thì tổng được bao nhiêu?") was searched as typed and abstained.

    * Nothing settled yet ⇒ the structural reading only
      (:func:`kb_anaphora.self_contained`, unchanged — it is what keeps #36 gated).
    * A settled thread ⇒ the question is STANDALONE only when that is certain: no
      anaphoric frame, no quantity asked in a condition's consequent
      (:func:`kb_anaphora.elided_quantity`), a topic LONGER than
      :data:`kb_clarify_terms.TOPIC_SHORT_TERMS` words (1–3 topic words is the size of
      an elided follow-up — "hạn nộp", "thủ tục hồ sơ" — so their absence from the
      state proves nothing), and that topic NOT covered by the state's settled
      question (:func:`kb_clarify_terms.covers_topic`, the KB's one topic bar).

    Uncertain ⇒ follow-up: the cost is one rewrite call, and an echo of an earlier
    question is still caught by :func:`kb_anaphora.question_swapped`. Pure; reads no
    DB (the state is already memoised for the turn)."""
    from . import kb_anaphora as anaphora
    from .kb_clarify_terms import TOPIC_SHORT_TERMS, covers_topic, topic_terms

    if not anaphora.self_contained(question):
        return True
    if not settled.settled:
        return False
    if anaphora.elided_quantity(question):
        return True
    terms = topic_terms(question)
    if len(terms) <= TOPIC_SHORT_TERMS:
        return True
    return covers_topic(f"{settled.asked_question}\n{settled.standalone_question}", terms)


def rewrite_inputs(turn: Any) -> tuple[ConversationState, tuple[str, ...]]:
    """What the rewrite stage hands :func:`kb_rewrite.rewrite_question` for D-10: the
    state with its questions REDACTED by this turn's map (the candidate is redacted
    text, the two must be compared in one form) and the cited documents' passages.

    Passages are read only when they can matter — a settled thread and a
    :func:`follow_up` (a gated question never reaches the model, so nothing is
    checked) — and BEFORE the caller parks its connection. The decision is taken on
    the SAME (redacted question, redacted state) the rewrite gate reads, so the two
    can never disagree (#2861)."""
    from . import kb_rewrite_slots as slots

    settled = state(turn)
    if not settled.settled:
        return settled, ()
    red = turn.red
    settled = replace(settled, standalone_question=red.redact_text(settled.standalone_question),
                      asked_question=red.redact_text(settled.asked_question))
    if not follow_up(getattr(turn, "redacted_question", ""), settled):
        return settled, ()
    passages = slots.evidence_passages(turn.conn, turn.tenant_id, sorted(settled.document_ids))
    return settled, passages


def record_rewrite(turn: Any, result: Any) -> None:
    """Set ``turn.turn_state`` from the rewrite stage's :class:`kb_rewrite.Rewrite`
    (written to ``kb_message.turn_state`` by ``emit_done``). Slot spans are restored
    from this turn's redaction map; a span that cannot be restored is NOT stored (the
    ask-back then falls back to the generic copy — never a sentinel on screen)."""
    from . import kb_rewrite as rw
    from . import kb_rewrite_slots as slots

    detail = tuple(getattr(result, "detail", ()) or ())
    outcome = str(getattr(result, "outcome", "") or "")
    if rw.DETAIL_UNIT_SWITCH in detail:
        source = SOURCE_UNIT_SWITCH
    elif slots.DETAIL_SLOT_DROP in detail:
        source = SOURCE_SLOT
    elif outcome == rw.OUTCOME_GATED:
        source = SOURCE_GATED
    elif outcome in (rw.OUTCOME_APPLIED, rw.OUTCOME_UNCHANGED, rw.OUTCOME_INVALID,
                     rw.OUTCOME_UNSURE, rw.OUTCOME_SWAP_REJECTED, rw.OUTCOME_STALE_REJECTED,
                     rw.OUTCOME_LEAK_REJECTED,
                     rw.OUTCOME_CACHE_HIT):
        source = SOURCE_MODEL
    else:
        source = SOURCE_NONE
    spans = None
    found = getattr(result, "slot", None)
    if found is not None:
        restored = turn.red.unredact_obj(found.spans())
        spans = None if turn.red.leftover(restored) else restored
    turn.turn_state = turn_state_payload(outcome=outcome, source=source, detail=detail,
                                         slot=spans)


__all__ = [
    "ANCHORING_VERDICT", "EMPTY", "SOURCE_GATED", "SOURCE_MODEL", "SOURCE_NONE",
    "SOURCE_SLOT", "SOURCE_UNIT_SWITCH", "TURN_STATE_VERSION", "ConversationState",
    "document_ids_of", "follow_up", "record_rewrite", "rewrite_inputs", "state", "state_from_rows",
    "turn_state_payload",
]
