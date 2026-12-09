"""R-31 — the DETERMINISTIC gate that decides a turn needs the table planner, and
the ONE call that wires :func:`kb_table_planner.plan` into the answer cascade.

This is the first time the KB lane calls a tool inside an end-user turn
(ADR-0074, delegation L3), so every figure it may put on the wire is a number of
money. The design keeps the reliability in the harness, not in the model
(rules.md §0 invariant 2): a **two-sided deterministic detector** decides whether
to spend a single tool loop at all, and :mod:`kb_number_grounding` decides whether
any produced figure may be stated.

**The detector has two sides and BOTH must hold** (ADR-0074 §Decision 1):

a. *Something to compute FROM is in this turn's evidence* — a ``published``
   ``kb_table`` the reader may see, read through the one serving path
   (:func:`table_verify.served_rows`, whose tenant/scope predicate lives in SQL,
   D-6 fail-closed), **or** (#2835, ADR-0080 addendum) an ADMITTED passage that
   carries at least one numeric claim — the figures of a markdown/DOCX policy live
   in prose, never in ``kb_table`` (ingest reads tables from PDF only). Neither ⇒
   the planner never runs and the turn pays **zero** tokens.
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

from ..knowledge.metrics_extra import KB_TOOL_PLANNER  # declared once (T-3)
from .kb_llm_metadata import turn_llm_metadata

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

#: #2835 — operands one plan may be offered (a bounded prompt, not a dump), and the
#: span window around a figure (enough words to tell "12 ngày phép" from "5 năm").
MENU_LIMIT = 24
SPAN_BEFORE = 40
SPAN_AFTER = 30
#: #2859 — the ``agentos_kb_tool_planner_total`` reason of a planner call that
#: RAISED (the planner's own terminal reasons never raise); one bounded value.
REASON_PLANNER_ERROR = "planner_error"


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


def _span(text: str, start: int, end: int) -> str:
    """A whole-word window of ``text`` around ``[start, end)``, inside one line.

    A SUBSTRING of ``text`` (cut only at whitespace), so the claim layer can find it
    again in the admitted chunk (:mod:`kb_number_operands`)."""
    line_lo = text.rfind("\n", 0, start) + 1
    line_hi = text.find("\n", end)
    line_hi = len(text) if line_hi < 0 else line_hi
    lo = max(line_lo, start - SPAN_BEFORE)
    hi = min(line_hi, end + SPAN_AFTER)
    if lo > line_lo:
        cut = text.find(" ", lo, start)
        lo = cut + 1 if cut >= 0 else start
    if hi < line_hi:
        cut = text.rfind(" ", end, hi)
        hi = cut if cut >= 0 else end
    return text[lo:hi].strip()


def _figures(text: str) -> list[tuple[str, int, int]]:
    """``(token, start, end)`` of every figure in ``text`` — digits, grouped
    thousands, percents and number words — skipping line-leading list ordinals
    ("3." is layout, not a figure — RC #2835 L4)."""
    from .eval.grounding import numeric_claim_occurrences
    from .kb_number_grounding import _LIST_ORDINAL_RE, normalize_claim

    ordinals = {m.end(1) for m in _LIST_ORDINAL_RE.finditer(text)}
    return [(normalize_claim(c.value), c.span[0], c.span[1])
            for c in numeric_claim_occurrences(text)
            if c.span[0] not in ordinals and normalize_claim(c.value)]


def _number(token: str) -> int | float | None:
    try:
        return int(token)
    except ValueError:
        try:
            return float(token)
        except ValueError:
            return None


def operand_menu(question: str, hits: Sequence[dict[str, Any]], *,
                 redact: Any = None) -> list[dict[str, Any]]:
    """The CODE-extracted operands a ``kb_calc`` expression may reference (#2835).

    ``q<n>`` = figures the employee stated, ``p<n>`` = figures in the admitted
    passages (rank order), each ``{op_id, value, source, chunk_id, span, shown}``.
    ``span`` is the un-redacted window the claim layer re-checks; ``shown`` is that
    window redacted with THIS turn's map (``redact``), the only form a model sees
    (§4.6). A figure the redaction hid (a phone number, an id) is NOT offered.
    """
    from .kb_number_grounding import number_token
    from .kb_number_operands import readable_values

    menu: list[dict[str, Any]] = []
    seen: set[tuple[Any, str]] = set()
    sources = [("q", "question", None, str(question or ""))] + [
        ("p", "passage", int(h["chunk_id"]), str(h.get("text") or ""))
        for h in hits or () if h.get("chunk_id") is not None]
    counters = {"q": 0, "p": 0}
    for prefix, source, chunk_id, text in sources:
        for token, start, end in _figures(text):
            value = _number(token)
            span = _span(text, start, end)
            if value is None or not span or (chunk_id, span + token) in seen:
                continue
            shown = redact(span) if redact is not None else span
            if number_token(value) not in readable_values(shown):
                continue      # the figure itself was redacted, or unreadable
            seen.add((chunk_id, span + token))
            counters[prefix] += 1
            menu.append({"op_id": f"{prefix}{counters[prefix]}", "value": value,
                         "source": source, "chunk_id": chunk_id, "span": span,
                         "shown": shown})
            if len(menu) >= MENU_LIMIT:
                return menu
    return menu


def should_plan(
    conn: Any, tenant_id: str, *, question: str, scope_ids: Sequence[int] | None,
    hits: Sequence[dict[str, Any]],
) -> str | None:
    """Both sides of the detector. Returns the ``table_hint`` when the planner
    should run — ``""`` when there is no table but an admitted passage carries a
    figure (#2835) — else ``None``. Side (b) is checked FIRST (pure, free) so a
    question that asks no figure never issues the availability query."""
    if not question_asks_a_figure(question):
        return None
    table = available_table(conn, tenant_id, scope_ids=scope_ids, hits=hits)
    if table is not None:
        return table
    numeric = any(_figures(str(h.get("text") or "")) for h in hits or ())
    return "" if numeric else None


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
            scope_ids=scope_ids, table_hint=hint, unredact=red.unredact_obj,
            # #2859: the turn's metadata (dataset_kind, tenant, turn/conversation ids)
            # — without it the M1 dataset gate refused EVERY planner call on ci.
            metadata=turn_llm_metadata(turn),
            operands=operand_menu(question, hits, redact=red.redact_text),
            evidence={int(h["chunk_id"]): str(h.get("text") or "")
                      for h in hits or () if h.get("chunk_id") is not None},
            asked=question)
    except Exception as exc:  # noqa: BLE001 — a planner fault degrades to the prose path
        # Degrade, never silently (#2859): counted on the planner's own metric with
        # ONE bounded reason; the exception class goes to the log, not a label.
        logger.warning("kb turn %s: table planner failed (%s); answering without it",
                       getattr(turn, "turn_id", "?"), type(exc).__name__, exc_info=True)
        try:  # best-effort, as the planner's own ``_count``: a metric never fails a turn
            KB_TOOL_PLANNER.labels(reason=REASON_PLANNER_ERROR).inc()
        except Exception:  # noqa: BLE001 — observability only
            logger.debug("kb tool planner metric emit failed", exc_info=True)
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
    "MENU_LIMIT", "REASON_PLANNER_ERROR", "available_table", "operand_menu",
    "question_asks_a_figure", "should_plan", "wire_table_plan",
]
