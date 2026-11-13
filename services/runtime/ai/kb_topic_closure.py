"""Topic closure — close the evidence pool over what PROVABLY also applies (R-2/R-3).

Two closures, one idea, one module: after retrieval has ranked what it found, the
pool is still missing text whose relevance is a FACT in the catalogue rather than a
guess by a ranker.

* **R-3 — the scope chain** (TD-0476 / ADR-0068 A4). Retrieval filtered on exactly
  one ``scope_id``, so an employee inside a unit could not see their own company's
  whole-tenant policy. The filter becomes the asker's :func:`ancestor chain
  <kb_scope_tree.ancestor_chain>` — a document applicable to an ancestor IS
  applicable to the asker, and the chain stops at the first scope the asker cannot
  see, so a SIBLING unit's document can never enter the pool.
* **R-2 — the section and the FAQ** . A section that was chunked into "rule /
  exception / condition" can be retrieved by its first chunk alone, and then the
  condition is invisible to the composer *and* to the R-10 condition audit. So
  every admitted section is completed from its own remaining chunks
  (:func:`close`), and up to :data:`~kb_faq_evidence.MAX_PINNED_FAQ` reviewed FAQs
  may pin their source section instead of just the best-scoring one
  (:func:`pinned_pool`).

Harness mapping (``.kiro/steering/rules.md`` §0): this is a **Context**
(grounding) increment, and deliberately NOT a Validation one. Nothing here is
relaxed, no threshold moves and no model is asked anything — the composer simply
stops being asked to answer from half a section. Every passage this module adds
still has to survive the same deterministic verifier.

**The shape of the change, and why it cannot make an answer worse** — the same
contract as :func:`kb_formulations.append_new`:

1. **only ADD** — a passage the pool already held is never removed or rewritten;
2. **never REORDER** — additions are APPENDED, so ``hits[0]["score"]`` (what the
   evidence gate reads) is bit-identical to today's;
3. **never loosen DOWNSTREAM** — no gate, threshold or quote rule is touched;
4. **no fake measurement** — a sibling chunk carries :data:`SIBLING_SCORE`, the
   absence of a retrieval rank, not a borrowed one (R-2: "không mang score giả").

**Where :func:`close` runs, and why it is not before ``admit.candidates``.** R-2's
row says "a deterministic step between retrieve and admit". Read against the code,
that placement would be dead: :func:`kb_evidence_admit.admit` keeps a passage only
when the LEXICAL leg returned it, when it is ``faq_pinned``, or when it clears the
vector-only caps — and a sibling added by LINEAGE has none of those by
construction, so admission would drop every one of them. The alternatives were to
loosen ``admit`` (forbidden by R-2's own "không nới downstream", and that module is
not in this slice) or to label siblings ``faq_pinned`` (a lie: no human approved a
pointer at them). So closure runs on the pool that admission already accepted —
which is also exactly the scope R-2 (3) gives the condition audit, "toàn pool đã
admit" — at the head of :func:`kb_answer_stages.compose`. Consequence worth
stating: every DECIDING gate (admission, follow-up anchoring, scope resolution, the
evidence gate, the conflict gate, the clarify rule) provably still runs on the
UN-closed pool, so this change can only widen what the composer may read.

**Measured ceiling of the sibling leg, recorded so nobody re-litigates it from
taste** (Stage-0 probe T-1, ``kb-harness-wave-3-stage-0-baseline.md``): 90.4% of
sections hold exactly ONE chunk and 86.7% of citing-chunk turns have no sibling at
all, so on today's corpus :func:`close` buys **+0.004** 4-gram coverage. It is
shipped anyway because the mechanism is what the ingest fix (sectionisation) needs
in place to pay off, and because its cost is bounded and measurable — not because
the number is big today. See ledger TD-0542.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import kb_scope_tree as scope_tree

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: The ``score`` a SIBLING chunk carries: none. It was not returned by RRF for this
#: question, so it has no rank — and unlike a FAQ-pinned chunk (which enters at the
#: rank-1 equivalent because a human approved the pointer) nothing about it is a
#: precision signal. ``0.0`` is the one value that cannot raise a gate: every
#: evidence threshold in the cascade compares ``>=`` against a POSITIVE number
#: (``min_rrf_score()`` = ``1/(RRF_K+10)``), and the gate reads ``hits[0]`` which an
#: appended passage never is. R-2: "passage thêm phải append và không mang score giả".
SIBLING_SCORE = 0.0

#: Where :func:`remember_visible` parks the turn's visible scope catalogue. Private
#: attribute on the turn instance, the same sanctioned pattern (and the same
#: reason) as ``kb_answer_stages._HISTORY_ATTR`` and
#: ``kb_faq_evidence._PINNED_ATTR``: the field belongs on ``KbTurn`` in
#: ``kb_answer_frames``, which is outside this slice's file set.
_VISIBLE_ATTR = "_kb_visible_scopes"


def _faq_evidence() -> Any:
    """:mod:`kb_faq_evidence` (owned by kb-v2-port T-12), imported where it is used.

    Lazy so :func:`retrieval_scope_ids` — the part retrieval needs — does not pull the
    FAQ-evidence layer in at import time; ``limit=None`` resolves to that module's
    documented caps (``MAX_PINNED_CHUNKS`` / ``MAX_SIBLING_CHUNKS``) exactly as v2's
    signature defaults did.
    """
    from . import kb_faq_evidence

    return kb_faq_evidence


# ── R-3: the scope chain ─────────────────────────────────────────────────────


def remember_visible(turn: Any, visible: Sequence[Any]) -> None:
    """Park the catalogue :func:`kb_scope.list_visible_scopes` already returned.

    Called by :func:`kb_answer_stages.scope_phase`, which receives it anyway, so
    the chain below costs the cascade ZERO extra queries while
    :func:`retrieval_scope_ids` stays usable (and tested) on its own.
    """
    setattr(turn, _VISIBLE_ATTR, list(visible or ()))


def _visible(turn: Any) -> list[Any]:
    """The turn's visible scopes — parked by stage S, else read once and parked.

    Read through the ONE catalogue reader (``kb_scope.list_visible_scopes``), never
    a second query of ``kb_scope``: the chain must be computed from exactly the rows
    the resolver is allowed to see, or widening could out-run visibility.
    """
    rows = getattr(turn, _VISIBLE_ATTR, None)
    if rows is None:
        from . import kb_scope as scope_mod

        rows = scope_mod.list_visible_scopes(turn.conn, turn.tenant_id)
        logger.debug("kb: visible scopes read inside retrieval (stage S did not "
                     "park them) — %d row(s)", len(rows))
        remember_visible(turn, rows)
    return list(rows)


def retrieval_scope_ids(
    turn: Any, requested: Any, *, visible: Sequence[Any] | None = None,
) -> list[int] | None:
    """The ``scope_ids`` filter retrieval and the FAQ lookup must use (R-3).

    ``[asker's scope, its parent, …]`` for as long as the row is VISIBLE, which is
    the whole fix: a document labelled "Long Châu · Toàn công ty" applies to an
    employee of "Long Châu · Tiêm chủng", and before this the SQL asked for scope 6
    alone and never returned it (TD-0476).

    ``None`` — no scope predicate at all — when the asker's scope is not known, so
    an OPEN question keeps today's behaviour exactly (the candidate grouping in
    :func:`kb_scope.resolve_from_candidates` is what decides those turns).

    Three properties this function must keep, each with a test:

    * a SIBLING scope is never in the result: the walk only ever goes UP;
    * an invisible ancestor ENDS the chain (``ancestor_chain``'s own rule), so
      widening can never exceed what the asker may see;
    * a NULL ``parent_id``, a self-reference or a corrupted loop yields a short
      chain, never a hang — again the tree helper's own guarantee, pinned here
      because this is the call site that would hang.

    TD-0263 option A (B 2026-10-28): the chain ends with the visible FRT-wide row(s)
    (``tenant_id IS NULL``, no business unit — :func:`frt_wide_scope_ids`), which apply
    to every employee of every tenant but are tree ROOTS (``parent_id`` links a BU to
    its tenant only). This widens the POOL, not precedence: the resolver still
    elects no scope by depth, every chain document stays a candidate.

    What this deliberately does NOT change: the answer-cache key, which stays the
    asker's OWN ``requested.scope.id`` (see :func:`kb_answer_cache.cache_scope_id`).
    """
    scope = getattr(requested, "scope", None) if requested is not None else None
    if scope is None:
        return None
    own = int(scope.id)
    rows = list(visible) if visible is not None else _visible(turn)
    if not rows:
        # No catalogue ⇒ no proof of containment ⇒ today's single-scope filter.
        return [own]
    chain = [int(s) for s in scope_tree.ancestor_chain(own, {int(s.id): s for s in rows})]
    chain = chain or [own]
    return chain + [sid for sid in frt_wide_scope_ids(rows) if sid not in chain]


def frt_wide_scope_ids(rows: Sequence[Any]) -> list[int]:
    """Ids of the visible FRT-wide rows: ``tenant_id`` NULL and no business unit.

    ``rows`` is the catalogue :func:`kb_scope.list_visible_scopes` returned, which
    already admits ``tenant_id IS NULL`` for every tenant — so nothing outside the
    asker's visible set can be added here.
    """
    return [int(s.id) for s in rows
            if getattr(s, "tenant_id", None) is None
            and getattr(s, "business_unit", None) is None]


# ── R-2: multi-FAQ pinning ───────────────────────────────────────────────────


def _budgets(count: int, limit: int) -> list[int]:
    """Per-FAQ chunk budgets summing to ``limit`` — never starving a later FAQ.

    With the shipped constants (``limit`` 3, ``count`` 2) this is ``[2, 1]``: the
    higher-priority formulation keeps the bigger share, and the second FAQ is still
    guaranteed a chunk — which is the entire point of pinning two (one FAQ taking
    the whole budget would be the single-FAQ behaviour with extra steps).
    """
    if count <= 0 or limit <= 0:
        return []
    base, extra = divmod(limit, count)
    if base == 0:  # more FAQs than chunks: the first `limit` of them get one each
        return [1] * limit + [0] * (count - limit)
    return [base + (1 if i < extra else 0) for i in range(count)]


def pinned_pool(
    conn: Any, tenant_id: str, faqs: Sequence[Any], *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Source-section chunks of up to ``MAX_PINNED_FAQ`` grounding FAQs (R-2).

    The TOTAL stays bounded by ``limit`` however many FAQs are pinned, so the
    prompt ceiling (:data:`kb_answer_prompt.MAX_CONTEXT_CHUNKS`) does not move with
    the number of FAQ matches — R-2: "remember nhận danh sách ≤MAX_PINNED_FAQ FAQ
    (tổng chunk vẫn có trần)".

    Each FAQ's chunks come from :func:`kb_faq_evidence.pinned_hits`, i.e. the same
    statement, the same ACL re-assertion and the same rank-1-equivalent score a
    single pinned FAQ has always had; a chunk two FAQs share is kept once.
    """
    faq_evidence = _faq_evidence()
    if limit is None:
        limit = faq_evidence.MAX_PINNED_CHUNKS
    chosen = [f for f in faqs or () if f is not None][:faq_evidence.MAX_PINNED_FAQ]
    if not chosen or limit <= 0:
        return []
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for faq, budget in zip(chosen, _budgets(len(chosen), limit)):
        if budget <= 0 or len(out) >= limit:
            break
        for hit in faq_evidence.pinned_hits(conn, tenant_id, faq, limit=budget):
            chunk_id = int(hit["chunk_id"])
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            out.append(hit)
            if len(out) >= limit:
                break
    if len(chosen) > 1:
        logger.info("kb: %d FAQ(s) ground this turn — %d pinned chunk(s) total",
                    len(chosen), len(out))
    return out


# ── R-2: sibling-section completion ──────────────────────────────────────────


def close(
    conn: Any, tenant_id: str, hits: Sequence[dict[str, Any]], *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """The admitted pool, plus the REST of the sections it already stands on.

    One pass over the pool in its own order; for each DISTINCT ``(section,
    document)`` it still holds, the section's other chunks are appended until the
    per-turn budget ``limit`` is used up. Sections are read through the one
    :func:`kb_faq_evidence.section_hits` door, so ACL, tenant visibility, document
    lifecycle and effectivity are the FAQ-pin statement's — unchanged, and never a
    second SQL.

    Returns the pool unchanged (same list contents, same order) when there is
    nothing to add, which is the common case on today's corpus: 90.4% of sections
    hold exactly one chunk, so most turns pay one indexed lookup per distinct
    section and gain nothing. That cost is the measured price of the mechanism
    being in place before sectionisation changes (module docstring).

    A chunk with no ``section_id`` (legacy ingest) is skipped rather than guessed
    at — the same decision :func:`kb_answer_stages.annotate_sections` and the
    clarify rule already make for it.
    """
    faq_evidence = _faq_evidence()
    if limit is None:
        limit = faq_evidence.MAX_SIBLING_CHUNKS
    pool = list(hits or ())
    if limit <= 0 or not pool:
        return pool
    known = {int(h["chunk_id"]) for h in pool if h.get("chunk_id") is not None}
    seen_sections: set[tuple[int, int]] = set()
    added: list[dict[str, Any]] = []
    for hit in pool:
        if len(added) >= limit:
            break
        try:
            section_id = int(hit["section_id"])
            document_id = int(hit["document_id"])
        except (KeyError, TypeError, ValueError):
            continue
        key = (section_id, document_id)
        if key in seen_sections:
            continue
        seen_sections.add(key)
        for sibling in faq_evidence.section_hits(
                conn, tenant_id, section_id=section_id, document_id=document_id,
                limit=limit + 1, score=SIBLING_SCORE,
                provenance={"section_sibling": section_id}):
            chunk_id = int(sibling["chunk_id"])
            if chunk_id in known:
                continue
            known.add(chunk_id)
            added.append(sibling)
            if len(added) >= limit:
                break
    if added:
        logger.info(
            "kb: topic closure completed %d section(s) with %d sibling chunk(s) "
            "(budget %d)", len(seen_sections), len(added), limit)
    return pool + added


__all__ = [
    "SIBLING_SCORE", "close", "frt_wide_scope_ids", "pinned_pool", "remember_visible",
    "retrieval_scope_ids",
]
