"""A published FAQ as EVIDENCE for T2, not as a boxed answer (spec kb-faq-as-evidence).

B's decision D-4: employees ask in every shape (GenZ, abbreviations), so a curated
FAQ must stop being the answer and start being the *grounds* for one. Only a
**near-exact** question still gets the verbatim fast reply; a merely RELATED FAQ —
one that clears the UNCHANGED T1 gate (:func:`kb_answer_router.faq_hit_is_unambiguous`)
without clearing the near-exact bar — hands its SOURCE SECTION to T2 as
high-priority evidence, and the composer writes the answer in the asker's own
shape while the deterministic verifier proves every figure.

Harness mapping (rules.md §0): this is a **Context** (grounding) increment. A
reviewed FAQ is a human-approved POINTER to the section that answers a question.
Today that pointer is used at the wrong layer — it REPLACES the answer and so
skips Validation. Here it grounds the composer instead, and
:mod:`kb_answer_verify` stays the one thing that decides whether a sentence may
be shown. Reliability comes from the harness, never from "a better prompt".

Why pinning the SECTION is enough to keep R-3 ("every figure must be in the
original text or in the FAQ's approved ``answer_spans``") — MEASURED on the whole
real corpus with the verifier's OWN extractor (``kb_answer_verify._claim_set``),
2026-10-15, api pod::

    FAQs whose answer_spans carry >=1 number/date : 1246
    span claims SUBSET of section-chunk claims    : 1246/1246 = 100.00%

So the section's chunks SUBSUME the approved spans for grounding purposes: any
figure the FAQ was approved to state is provable from the original document text,
with the verifier untouched. (A *string* containment check scores only 85.8% —
the gap is purely line breaks introduced when the span was extracted. The
verifier compares NUMBERS, not whitespace, which is why 100% is the number this
design rests on and 85.8% is not.) Only :data:`MAX_PINNED_CHUNKS` chunks of the
section are pinned, though; once whole-document sections arrived (OCR ingest) the
first-by-``ord`` cut covered every approved figure for only 61.4% of the FAQs whose
section is longer than that — :func:`rank_section_rows` (#2982) keeps the chunks
that carry the FAQ, 98.1% (dev corpus, 2026-12-10).

What this module deliberately does NOT do: put the FAQ's answer TEXT into the
prompt. That would invite the composer to copy it, which is the boxed answer
again by another road. The FAQ contributes its *location* (and, since #2982, which
chunks of that location are pinned), never its prose in the prompt.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from services.runtime.knowledge.kb_acl_predicates import chunk_servable

from .kb_answer_router import FaqHit, faq_overlap

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Minimum content-word Jaccard overlap (:func:`kb_answer_router.faq_overlap`) for
#: a published FAQ to still be served VERBATIM at T1 — i.e. "the employee asked
#: THIS question", not "a related one".
#:
#: Measured 2026-10-15 in the api pod on the real corpus (fptshop 797 +
#: long_chau 1561 = 2358 servable published FAQs; 606 stored paraphrases), real e5
#: model, real ``_FAQ_SQL``, candidate rule simulated inline BEFORE the code
#: changed. Per 606-paraphrase leg, at the shipped gate's accepted set:
#:
#: ===== ================== ================== ===============
#: bar   verbatim right     verbatim WRONG     verbatim prec.
#: ===== ================== ================== ===============
#: —     275 (45.4%)        45 (7.4%)          85.9%
#: 0.70   70 (11.6%)        19 (3.1%)          78.7%
#: 0.75   56  (9.2%)        16 (2.6%)          77.8%
#: 0.80   44  (7.3%)        11 (1.8%)          80.0%   ← chosen
#: 0.85   29  (4.8%)         9 (1.5%)          76.3%
#: 0.90   18  (3.0%)         6 (1.0%)          75.0%
#: 1.00   15  (2.5%)         6 (1.0%)          71.4%
#: ===== ================== ================== ===============
#:
#: Why 0.80, from the data and not from taste:
#:
#: 1. **The primary recall leg pays exactly ZERO.** The overlap distribution of
#:    the 2225 accepted self-probes (each FAQ asked in its own words) is
#:    degenerate: min = p05 = p50 = max = 1.000, ``exactly_1.0 = 2225/2225``. So
#:    EVERY bar <= 1.0 leaves the self leg bit-identical (2214 right / 11 wrong
#:    before and after) — a measured 0.0-point cost, not a small one.
#: 2. **0.80 is the precision PEAK** of the verbatim path among the six bars
#:    tried (80.0%); both higher and lower bars score worse, because the
#:    surviving wrong answers concentrate at HIGH overlap (point 4).
#: 3. It is genuinely a high bar: 2.3x :data:`~kb_answer_router.FAQ_MIN_OVERLAP`
#:    (0.35) and above the p75 (0.714) of accepted paraphrase overlaps, so only
#:    the closest ~quarter of paraphrases keep the fast path.
#: 4. **A second bar on the cosine axis was measured and REJECTED.** Sweeping
#:    6 overlap bars x sim in {0.88, 0.92, 0.95} moved the wrong-verbatim count by
#:    ZERO at every overlap bar (19/19/19, 16/16/16, 11/11/11, 9/9/9, 6/6/6), and
#:    the sim distributions of right vs wrong are indistinguishable (p50 0.960 vs
#:    0.963). One constant on one axis; a knob that buys nothing is not added
#:    (rules §13.1.6).
#: 5. The residual 6 wrong at overlap 1.0 are near-DUPLICATE FAQ pairs (identical
#:    content-word set, different answer, sim up to 1.000 and margin 0.021-0.044 so
#:    :data:`~kb_answer_router.FAQ_MARGIN` passes them). No bar on this axis can
#:    separate those: it is corpus dedupe debt, logged rather than patched here.
#:
#: Like ``TAU_FAQ`` / ``FAQ_MIN_OVERLAP`` this is ranking SEMANTICS, not an
#: operational knob: it may only move together with a fresh measurement, so it
#: stays a module constant rather than a ``Settings`` field (ADR-0048).
TAU_FAQ_NEAR_EXACT = 0.80

#: How many chunks of the FAQ's source section may be pinned into one turn's
#: evidence. Measured on the same corpus: a FAQ's section holds 1 chunk for
#: 2108/2358 FAQs, 1.31 on average, 15 at worst — so 3 covers all but a long tail
#: while bounding the prompt (the pool is otherwise ``RETRIEVAL_TOP_N`` = 5).
#: Superseded 2026-12-10 (#2982): 1306/2748 published FAQs pin a section of more
#: than 3 chunks (max 39); WHICH 3 is decided by :func:`rank_section_rows`.
MAX_PINNED_CHUNKS = 3

#: How many chunks of ONE pinned section are read so the pin can choose among them
#: (:func:`rank_section_rows`) instead of keeping the section's first
#: :data:`MAX_PINNED_CHUNKS` by ``ord``. #2982: whole-document sections (OCR /
#: unstructured ingest) made the head-by-``ord`` cut pin a document's preamble —
#: measured on dev 2026-12-10: 1306 of 2748 published FAQs pin a section of more
#: than 3 chunks, the longest 39. 64 covers that with headroom; a longer section is
#: ranked over its first 64 chunks and logged (degrade, never fail).
MAX_SECTION_SCAN = 64

#: How many chunks of the already-admitted sections R-2's sibling-section
#: completion (:mod:`kb_topic_closure`) may add back — a TOTAL per turn, not a
#: budget per section, so the composer's prompt ceiling stays a number anyone can
#: compute (:data:`kb_answer_prompt.MAX_CONTEXT_CHUNKS`).
#:
#: Measured by the Stage-0 probe (T-1, ``kb-harness-wave-3-stage-0-baseline.md``):
#: the expected answer's 4-gram coverage of the pool SATURATES at N=3 (Δ=+0.0000
#: from N=4), and 3 is also the p95 of chunks-per-section — the same number
#: :data:`MAX_PINNED_CHUNKS` was measured to need, which is why the two live
#: together instead of in two modules (TD-0521).
#:
#: ⚠ The same probe measured this leg's CEILING on today's corpus: **90.4% of
#: sections hold exactly one chunk** (per SECTION — per FAQ see
#: :data:`MAX_SECTION_SCAN`) and 86.7% of citing-chunk turns have no
#: sibling at all, so sibling completion buys **+0.004** coverage until
#: sectionisation changes. Not calibrated on the real corpus — same class of debt
#: as ``kb_evidence_admit.VECTOR_ONLY_MIN_SIMILARITY = 0.82`` (ledger TD-0542).
MAX_SIBLING_CHUNKS = 3

#: How many published FAQs may GROUND one turn (R-2 multi-FAQ pinning).
#:
#: Stage 0 measured the whole coverage gain at M=1, so M=2 is one unit of headroom
#: for the two cases the measurements actually found: the two FORMULATIONS of a
#: follow-up match DIFFERENT FAQs (the CI table in :mod:`kb_faq_grounding`:
#: own wording → the FAQ whose answer matches, rewrite → another one), and the
#: ``FAQ_MARGIN`` tie-break's runner-up (that module's "residual risk" paragraph —
#: pinning both sections is what removes it). Precision is unaffected: a FAQ may
#: still never BE the answer, and the total pinned chunks stay bounded by
#: :data:`MAX_PINNED_CHUNKS` whatever M is (``kb_topic_closure.pinned_pool``).
MAX_PINNED_FAQ = 2

#: Where :func:`remember` parks the related FAQ(s) for the retrieval stage — a
#: list, in priority order, capped at :data:`MAX_PINNED_FAQ`. A private attribute
#: on the turn instance (``KbTurn`` is a plain dataclass), the SAME pattern and the
#: same reason as ``kb_answer_stages._HISTORY_ATTR``: the field belongs on
#: ``KbTurn`` in ``kb_answer_frames``, which is outside this change's file scope.
#: Lifetime is exactly the turn's, so nothing leaks.
_PINNED_ATTR = "_kb_faq_pinned"

# Chunks of the FAQ's source section, shaped EXACTLY like ``hybrid._row_to_hit``
# (same keys, same types) so a pinned hit is indistinguishable downstream — the
# citation builder, the verifier's ``by_id`` map and the cache all read one shape.
#
# ACL: the document is ALREADY proven visible to this asker by ``_FAQ_SQL``, which
# gated the FAQ on ``d.status='ready'``, the document's effective window, its
# audience rows and ``col.tenant_id`` — and audience/lifecycle are DOCUMENT-level,
# so every chunk of that document inherits the decision. The tenant predicate is
# re-asserted here anyway (defence in depth, and it keeps this query readable on
# its own). ``scope_ids`` comes from the same place ``hybrid._SCOPE_SQL`` reads it
# (``subject_kind='document'``), because ``kb_scope.resolve_from_candidates`` treats
# an unlabelled candidate as "no visible scope" ⇒ ``no_evidence``.
_PINNED_SQL = f"""
    SELECT ch.id AS chunk_id, ch.document_id, ch.text, ch.section_path,
           ch.page_from, ch.section_id,
           d.doc_code, d.title, d.effective_from, d.effective_to,
           col.tenant_id, ch.metadata,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'document' AND ap.subject_id = d.id
               AND ap.tenant_id = ANY(%(tenants)s::text[])) AS scope_ids
    FROM kb_chunk ch
    JOIN kb_document d ON d.id = ch.document_id
    JOIN kb_collection col ON col.id = d.collection_id
    WHERE ch.section_id = %(section)s
      AND ch.document_id = %(doc)s
      AND col.tenant_id = ANY(%(tenants)s::text[])
      AND {chunk_servable("ch")}
    ORDER BY ch.ord, ch.id
    LIMIT %(limit)s
"""


def is_near_exact(question: str, faq_question: str) -> bool:
    """Did the employee ask THIS FAQ's question (modulo stop-words / word order)?

    Pure. The gate that admits the FAQ at all is unchanged and lives in
    :func:`kb_answer_router.faq_hit_is_unambiguous`; this is the STRICTER second
    step on top of it, and the only thing it decides is verbatim-vs-evidence.
    Either way the FAQ is used — so being wrong here costs latency, never
    correctness (see :data:`TAU_FAQ_NEAR_EXACT`).
    """
    if not (question or "").strip() or not (faq_question or "").strip():
        return False
    return faq_overlap(question, faq_question) >= TAU_FAQ_NEAR_EXACT


def remember(turn: Any, faq: FaqHit) -> None:
    """Park a RELATED (not near-exact) FAQ so :func:`pinned_hits` can use it.

    R-2: up to :data:`MAX_PINNED_FAQ` DISTINCT FAQs accumulate, in CALL order —
    the first caller is the higher-priority formulation
    (:func:`kb_faq_grounding.turn_formulations` puts the employee's own wording
    first). A repeat of the same FAQ id is a no-op rather than a second slot, and
    over the cap the extra FAQ is DROPPED rather than rotated in: the earlier
    calls are the higher-precision matches, and the cap is what keeps the pinned
    chunk budget (:data:`MAX_PINNED_CHUNKS`) and the prompt ceiling bounded.
    """
    found = list(getattr(turn, _PINNED_ATTR, ()) or ())
    if any(int(f.id) == int(faq.id) for f in found):
        return
    if len(found) >= MAX_PINNED_FAQ:
        logger.info("kb: FAQ %s not pinned — this turn already holds %d (cap %d)",
                    faq.id, len(found), MAX_PINNED_FAQ)
        return
    found.append(faq)
    setattr(turn, _PINNED_ATTR, found)


def pinned_faqs(turn: Any) -> tuple[FaqHit, ...]:
    """Every FAQ parked by :func:`remember` this turn, in priority order (R-2)."""
    return tuple(getattr(turn, _PINNED_ATTR, ()) or ())


def pinned_faq(turn: Any) -> FaqHit | None:
    """The HIGHEST-priority FAQ parked this turn, or ``None``.

    The single-FAQ reader, kept because that is the question most callers ask
    ("did a FAQ ground this turn?"); :func:`pinned_faqs` is the whole list and is
    what builds the evidence pool.
    """
    found = pinned_faqs(turn)
    return found[0] if found else None


def _rank_one_score() -> float:
    """RRF score of a rank-1 passage, read from retrieval's own constant so the
    two cannot drift (same posture as ``kb_answer.min_rrf_score``)."""
    from services.runtime.knowledge.hybrid import RRF_K

    return 1.0 / (RRF_K + 1)




def rank_section_rows(
    rows: Sequence[dict[str, Any]], rank_by: str, limit: int,
) -> list[dict[str, Any]]:
    """The ``limit`` chunks of one section that best carry ``rank_by`` (the FAQ's
    approved question + answer), best first; ties keep section order.

    Pure. A section that fits in ``limit`` is returned whole and in order — the
    pre-#2982 result — so the 1-chunk sections that are most of the corpus are
    untouched. With nothing to rank by (empty text, no claim and no content word)
    the head-by-``ord`` cut is kept: degrade to the old behaviour, never guess."""
    from . import kb_clarify_terms as terms_mod
    from .kb_number_grounding import claim_set, passage_claim_set

    rows = list(rows)
    if len(rows) <= limit:
        return rows
    claims = claim_set(rank_by)
    terms = terms_mod.topic_terms(rank_by)
    if not claims and not terms:
        return rows[:limit]

    def support(row: dict[str, Any]) -> tuple[int, int]:
        # (shared figures, shared content words) — the verifier's extractor and the
        # clarify rule's splitter, never a second tokenizer. A figure outranks any
        # number of words because it is what the verifier will demand; residual
        # risk: a small figure ("3") also matching a "Điều 3." heading (measured
        # 98.1% full coverage regardless, #2982).
        text = str(row.get("text") or "")
        return (len(claims & passage_claim_set(text)) if claims else 0,
                len(terms & set(terms_mod.words(text))) if terms else 0)

    scores = [support(row) for row in rows]
    order = sorted(range(len(rows)), key=lambda i: (-scores[i][0], -scores[i][1], i))
    return [rows[i] for i in order[:limit]]


def section_hits(
    conn: Any, tenant_id: str, *, section_id: int, document_id: int, limit: int,
    score: float, provenance: dict[str, Any], rank_by: str = "",
) -> list[dict[str, Any]]:
    """One SECTION's chunks as retrieval-shaped evidence hits — the ONE door onto
    :data:`_PINNED_SQL`, so R-2's sibling completion cannot mint a second SQL for
    the same question (spec §Design 1.1, canonical-path table).

    ``score`` and ``provenance`` are the caller's, because they are the two fields
    that are NOT a property of the section: a FAQ-pinned chunk enters at the rank-1
    equivalent because a human approved the pointer (:func:`pinned_hits`), while a
    SIBLING chunk has no retrieval measurement at all and must not pretend to one
    (``kb_topic_closure.SIBLING_SCORE``). Everything else — ACL, tenant, lifecycle,
    effectivity, the applicability ``scope_ids`` — comes from the shared statement
    and is therefore identical for both.

    ``rank_by`` (the FAQ pin only): read up to :data:`MAX_SECTION_SCAN` chunks and
    keep the ``limit`` that best carry that text (:func:`rank_section_rows`)
    instead of the section's first ``limit`` by ``ord`` (#2982).
    """
    from services.runtime.knowledge import tenant_scope

    limit = max(1, int(limit))
    with conn.cursor() as cur:
        cur.execute(_PINNED_SQL, {
            "tenants": tenant_scope.visible_tenants(conn, tenant_id),
            "section": int(section_id), "doc": int(document_id),
            "limit": max(limit, MAX_SECTION_SCAN) if rank_by else limit,
        })
        rows = [dict(r) for r in cur.fetchall()]
    if rank_by:
        if len(rows) >= MAX_SECTION_SCAN:
            logger.debug("kb: pinned section %s holds >= %d chunks — ranked over the "
                        "first %d only", section_id, MAX_SECTION_SCAN, MAX_SECTION_SCAN)
        rows = rank_section_rows(rows, rank_by, limit)
    out: list[dict[str, Any]] = []
    for row in rows:
        eff_from, eff_to = row.get("effective_from"), row.get("effective_to")
        out.append({
            "chunk_id": int(row["chunk_id"]),
            "document_id": int(row["document_id"]),
            "text": row["text"],
            "section_path": row.get("section_path") or "",
            "section_id": row.get("section_id"),
            "page_from": row.get("page_from"),
            "doc_code": row.get("doc_code"),
            "title": row.get("title") or "",
            "tenant_id": row.get("tenant_id") or "",
            "effective_from": eff_from.isoformat() if eff_from else None,
            "effective_to": eff_to.isoformat() if eff_to else None,
            "score": score,
            "vector_rank": None,
            "fts_rank": None,
            "vector_score": None,
            "fts_score": None,
            "scope_ids": [int(s) for s in (row.get("scope_ids") or [])],
            "metadata": row.get("metadata"),
            **provenance,
        })
    return out


def pinned_hits(
    conn: Any, tenant_id: str, faq: FaqHit, *, limit: int = MAX_PINNED_CHUNKS,
) -> list[dict[str, Any]]:
    """The FAQ's source-section chunks, as retrieval-shaped evidence hits — the
    ones that best carry the FAQ, best first (not ``ord`` order: #2982).

    ``[]`` when the FAQ carries no section or the section has no chunk — the turn
    then proceeds on retrieval alone, which is the pre-change behaviour (degrade,
    never fail: a missing pin must not cost the answer).

    ``score`` is the ONE field that is not a retrieval measurement: a pinned chunk
    was not returned by RRF, so it has no rank. It enters at the rank-1 EQUIVALENT
    because a published FAQ matching at ``sim >= TAU_FAQ`` is a stronger precision
    signal than any single leg's rank-1 (that is the whole premise of T1). The
    deliberate consequence is that such a turn clears the evidence gate
    (``min_rrf_score()`` = ``1/(RRF_K+10)``) — correct, because a human reviewer
    already asserted this KB answers this question. Nothing is laundered: the
    verifier is NOT relaxed, so a mis-pinned section still fails Validation, and
    ``faq_pinned`` keeps the provenance visible to every consumer and log.
    """
    if faq.section_id is None or faq.document_id is None:
        return []
    return section_hits(
        conn, tenant_id, section_id=int(faq.section_id),
        document_id=int(faq.document_id), limit=limit, score=_rank_one_score(),
        provenance={"faq_pinned": int(faq.id)},
        rank_by=f"{faq.question or ''}\n{faq.answer or ''}")


def merge(
    hits: Sequence[dict[str, Any]], pinned: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Pinned evidence FIRST, then retrieval, de-duplicated by ``chunk_id``.

    A chunk the retriever ALSO returned keeps its real retrieval measurements
    (score / ranks) and only gains ``faq_pinned`` — fabricating a rank over a
    measured one would lie to the evidence gate and to every log line. Pinned
    chunks lead because they are the reviewed answer location; retrieval keeps
    every one of its own candidates, so this can only ADD evidence, never remove
    a passage the turn would otherwise have seen.
    """
    if not pinned:
        return list(hits)
    by_id = {int(h["chunk_id"]): h for h in hits if h.get("chunk_id") is not None}
    out: list[dict[str, Any]] = []
    for hit in pinned:
        existing = by_id.get(int(hit["chunk_id"]))
        if existing is not None:
            existing["faq_pinned"] = hit["faq_pinned"]
        else:
            out.append(hit)
    logger.info("kb: pinned %d FAQ-section chunk(s) into the evidence pool "
                "(%d already retrieved)", len(out), len(pinned) - len(out))
    return out + list(hits)


__all__ = [
    "MAX_PINNED_CHUNKS", "MAX_PINNED_FAQ", "MAX_SECTION_SCAN", "MAX_SIBLING_CHUNKS",
    "TAU_FAQ_NEAR_EXACT", "is_near_exact", "merge", "pinned_faq", "pinned_faqs",
    "pinned_hits", "rank_section_rows", "remember", "section_hits",
]
