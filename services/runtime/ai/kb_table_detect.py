"""R-31 — the DETERMINISTIC gate that decides a turn needs the table planner, and
the ONE call that wires :func:`kb_table_planner.plan` into the answer cascade.

This is the first time the KB lane calls a tool inside an end-user turn
(ADR-0074, delegation L3), so every figure it may put on the wire is a number of
money. The design keeps the reliability in the harness, not in the model
(rules.md §0 invariant 2): a **two-sided deterministic detector** decides whether
to spend a single tool loop at all, and :mod:`kb_number_grounding` decides whether
any produced figure may be stated.

**The detector has two sides and BOTH must hold** (ADR-0074 §Decision 1):

a. *A table is available in this turn's scope* — a ``published`` ``kb_table`` the
   reader may see, read through the one serving path
   (:func:`table_verify.served_rows`, whose tenant/scope predicate lives in SQL,
   D-6 fail-closed). No table ⇒ the planner never runs and the turn pays **zero**
   tokens, exactly as today (ADR-0074 §Consequences: a turn with no table in scope
   is unchanged).
b. *The question asks a figure* — a STRUCTURAL signal, never a business-topic word
   list (``§6`` forbids an ``if "<topic>" in question`` branch and table-name
   whitelists). The signal is: the question carries a digit, OR a generic
   quantity/aggregation INTERROGATIVE ("bao nhiêu", "tổng", "mỗi", …) — these are
   grammar, not a topic — AND a table is already in the retrieved pool. A pure
   "what documents do I need" ask has neither a digit nor an aggregation
   interrogative, so it does not trip (the same false-frame cases T-24/T-25 guard).

Only when **a AND b** hold does :func:`wire_table_plan` call ``plan()`` and record
its result on the turn with ``setattr(turn, kb_number_grounding.TURN_ATTR, plan)``
— BEFORE the composer verify runs, so :func:`kb_number_grounding.from_turn` reads a
real :class:`~kb_table_planner.TablePlan` instead of ``None`` (ADR-0074 §Decision
3). Wiring is one call in :mod:`kb_answer` precisely so that module stays at its
LOC budget and the detection logic has a home it can be tested against.

Fail-loud-or-degrade (rules.md §0 invariant 4): the detector NEVER raises into the
cascade. Any fault resolving availability is logged and treated as "no table"
(degrade to the pre-R-31 behaviour — the turn answers from prose alone), because a
detector that crashed a healthy turn would be strictly worse than today's zero
call sites.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Sequence

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Generic Vietnamese quantity / aggregation INTERROGATIVES — grammar, not a
#: business topic. "bao nhiêu" (how much), "tổng" (total), "tính" (compute),
#: "cộng" (sum), "mỗi"/"một ngày" (per-unit). None of these names a table, a
#: category or a policy subject, so they survive the §6 ban a topic keyword
#: would not. A digit in the question is the other half of signal (b); either is
#: enough, because a bare "150000 nhân 3" is as much a calculation ask as
#: "tổng bao nhiêu".
_QUANTITY_INTERROGATIVE = re.compile(
    r"bao nhiêu|tổng|tính|cộng|nhân|mỗi ngày|một ngày|mỗi tháng|bao lâu|mấy ",
    re.IGNORECASE)
#: Any Arabic digit — a question that states a number ("35 ngày", "cấp 4") is
#: asking about a figure, whatever the topic. Structural, topic-free.
_HAS_DIGIT = re.compile(r"\d")


def question_asks_a_figure(question: str) -> bool:
    """Signal (b): does the question ask about a FIGURE, by STRUCTURE?

    True when it carries a digit or a generic quantity/aggregation interrogative.
    No table name, category or policy subject appears here — the §6 ban is on
    business-topic keywords, not on Vietnamese grammar words like "tổng".
    """
    text = str(question or "")
    return bool(_HAS_DIGIT.search(text) or _QUANTITY_INTERROGATIVE.search(text))


def _hint_keys_from_hits(hits: Sequence[dict[str, Any]]) -> set[str]:
    """``tbl-<doc>-`` prefixes of the documents this turn actually retrieved.

    A table's ``table_key`` is ``tbl-<document_id>-p<page>-<i>`` (wave-3 T-14), so a
    served table whose key starts with one of these prefixes belongs to a document
    THIS turn cited — which is what makes the hint point at the user's own evidence
    rather than at any table the reader happens to be allowed to see.
    """
    prefixes: set[str] = set()
    for hit in hits or ():
        doc = hit.get("document_id")
        if doc is not None:
            prefixes.add(f"tbl-{doc}-")
    return prefixes


def available_table(
    conn: Any, tenant_id: str, *, scope_ids: Sequence[int] | None,
    hits: Sequence[dict[str, Any]],
) -> str | None:
    """Signal (a): a ``published`` table in scope, preferring one of THIS turn's docs.

    Returns the ``table_key`` to hint the planner with, or ``None`` when no table is
    visible. Reads through :func:`table_verify.served_rows` — the one path whose
    tenant/scope predicate is in SQL (D-6: a Python filter would be fail-open on a
    bug). Any fault ⇒ ``None`` (degrade to no-table; never raises into the cascade).
    """
    try:
        from services.runtime.knowledge import table_verify

        rows = table_verify.served_rows(
            conn, str(tenant_id), scope_ids=list(scope_ids) if scope_ids else None,
            limit=500)
    except Exception:  # noqa: BLE001 — availability is best-effort; degrade to none
        logger.debug("kb table detect: served_rows unavailable", exc_info=True)
        return None
    if not rows:
        return None
    wanted = _hint_keys_from_hits(hits)
    keys = [str(r.get("table_key") or "") for r in rows if r.get("table_key")]
    # Prefer a table belonging to a retrieved document; otherwise the first visible
    # table (the planner still verifies coordinates and abstains if they do not fit).
    for key in keys:
        if any(key.startswith(prefix) for prefix in wanted):
            return key
    return keys[0] if keys else None


def should_plan(
    conn: Any, tenant_id: str, *, question: str, scope_ids: Sequence[int] | None,
    hits: Sequence[dict[str, Any]],
) -> str | None:
    """Both sides of the detector. Returns the ``table_hint`` when the planner
    should run, else ``None``. Side (b) is checked FIRST (pure, free) so a question
    that asks no figure never issues the availability query."""
    if not question_asks_a_figure(question):
        return None
    return available_table(conn, tenant_id, scope_ids=scope_ids, hits=hits)


def wire_table_plan(
    turn: Any, hits: Sequence[dict[str, Any]], *,
    scope_ids: Sequence[int] | None, mock: bool,
) -> Any | None:
    """Run the planner for this turn IFF the detector fires, and record it.

    The single call :mod:`kb_answer` makes before the composer. When both detector
    sides hold it calls :func:`kb_table_planner.plan` and does the one load-bearing
    ``setattr(turn, kb_number_grounding.TURN_ATTR, plan)`` **before** the composer
    verify, so :func:`kb_number_grounding.from_turn` sees a real plan. Returns the
    plan (or ``None``) for the caller/tests; the authoritative hand-off is the
    attribute.

    Skipped in ``mock`` (keyless dev has no tool/model endpoint), and never raises
    into the cascade: a planner fault degrades to the pre-R-31 path (no plan, prose
    answers as before), because R-31 must not make a healthy turn worse than today.
    """
    if mock:
        return None
    from . import kb_number_grounding as grounding

    question = str(getattr(turn, "search_question", "") or "")
    conn = getattr(turn, "conn", None)
    tenant_id = getattr(turn, "tenant_id", "") or ""
    hint = should_plan(conn, tenant_id, question=question,
                       scope_ids=scope_ids, hits=hits)
    if hint is None:
        return None
    try:
        from . import kb_table_planner

        # §4.6: the planner prompt is the user's words — redacted with THIS turn's
        # map like every other model call of the turn; the model's tool arguments
        # are un-redacted before a tool runs. No ``turn.red`` ⇒ AttributeError ⇒ the
        # degrade path below (no model call), never a raw question to the model.
        red = turn.red
        plan = kb_table_planner.plan(
            red.redact_text(question), conn=conn, tenant_id=tenant_id,
            scope_ids=scope_ids, table_hint=hint, unredact=red.unredact_obj)
    except Exception:  # noqa: BLE001 — a planner fault degrades to the prose path
        logger.warning("kb turn %s: table planner failed; answering without it",
                       getattr(turn, "turn_id", "?"), exc_info=True)
        return None
    # The one door the composer's verifier reads (ADR-0074 §Decision 3). Set even
    # when the plan abstained: ``from_turn`` of an empty plan is ``()``, identical
    # to no attribute, so an abstain cannot accidentally ground anything.
    setattr(turn, grounding.TURN_ATTR, plan)
    logger.info("kb turn %s: table plan ran (reason=%s, %d result(s))",
                getattr(turn, "turn_id", "?"), getattr(plan, "reason", "?"),
                len(getattr(plan, "results", ()) or ()))
    return plan


__all__ = [
    "available_table", "question_asks_a_figure", "should_plan", "wire_table_plan",
]
