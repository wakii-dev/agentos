"""The ONE SQL statement behind T1: nearest published FAQ for a question vector.

Split out of :mod:`services.runtime.ai.kb_answer_router` when that module reached its
500-LOC budget (rules.md §6.2) — the same shape ``kb_intent_guards`` already has
there: the router re-exports it as ``kb_answer_router._FAQ_SQL``, so there is still
exactly ONE name for this statement and the tests that assert its filters
(``test_kb_faq_workflow``, ``test_faq_clean``, ``test_kb_ocr_review``,
``test_kb_faq_approval``) keep reading the live object.

**What it returns.** One row per candidate FAQ, ordered best-first, carrying the
score AND the formulation that earned it (``matched_text``).

**R-5 (kb-harness-hardening) — max over every approved way of asking.** Until this
wave the score was ``1 - (f.embedding <=> qvec)``: the FAQ's *canonical* question and
nothing else. ``kb_faq.paraphrases`` were stored, shown and searched as text but
never embedded, so an employee asking an approved paraphrase got no T1 hit at all
(measured on the AF FPTShop sheet: #84, #124, #128 refused; report G5(a)). The
``LATERAL`` below scores the canonical column together with every
``kb_faq_variant`` row of that FAQ and keeps the best:

* ONE row per FAQ, so the runner-up margin in
  :func:`~services.runtime.ai.kb_answer_router.faq_hit_is_unambiguous` still compares
  two DIFFERENT FAQs — two formulations of the same answer must not look like an
  ambiguity;
* ``matched_text`` rides along because the acceptance gate measures word overlap
  against the formulation that matched. Measuring an approved paraphrase against the
  canonical wording is what would make R-5 depend on how closely the paraphrase
  happens to echo it — i.e. not a fix;
* the canonical question stays in ``kb_faq.embedding`` (its one home — see
  ``knowledge/faq_derived``), which keeps ``AND f.embedding IS NOT NULL`` as the
  fail-closed lock on a gate-rejected row and makes a database whose variant
  backfill has not run yet behave EXACTLY as before.

**Unchanged filters** (every one of them load-bearing, none relaxed by R-5):
published + not ``needs_review`` + inside its own and its document's effective
window; the source document ``ready`` and inside its window; the reader's visible
tenant set on both the FAQ and its collection (ADR-0067 R-1); an audience row that
matches the asker; and the requested applicability scope when one is pinned.

**Document serving** (spec kb-doc-faq-lifecycle D-2 / R-6): the source-document part
(``ready`` + window + "đang tra cứu") is :func:`kb_acl_predicates.document_serving`, the
SAME fragment the in-document tier runs, so a document that is not serving yields
nothing in either tier.

``NOT f.needs_dup_review`` is deliberately ABSENT (R-11): a near-duplicate flag asks
HR to look, it does not withdraw a correct answer from service.
"""
from __future__ import annotations

from services.runtime.knowledge.business_date import BUSINESS_DATE_SQL
from services.runtime.knowledge.kb_acl_predicates import document_serving, row_active

#: Best formulation per FAQ. ``UNION ALL`` over (canonical question, ways of asking)
#: and ``LIMIT 1`` by distance, so the subquery yields one (text, sim) pair. The tie
#: break is length-then-text, i.e. deterministic: two identical vectors (a paraphrase
#: that only re-punctuates the question) must not make the reported match wobble
#: between runs. ``v.embedding IS NOT NULL`` skips a way of asking whose embedding a
#: provider failure left NULL — it is unservable, not a zero-similarity candidate.
_BEST_FORMULATION = f"""
    CROSS JOIN LATERAL (
        SELECT w.text, 1 - (w.embedding <=> %(qvec)s::vector) AS sim
          FROM (SELECT f.question AS text, f.embedding
                 UNION ALL
                SELECT v.text, v.embedding
                  FROM kb_faq_variant v
                 WHERE v.faq_id = f.id AND v.embedding IS NOT NULL
                   AND {row_active("v")}) w
         ORDER BY w.embedding <=> %(qvec)s::vector, length(w.text), w.text
         LIMIT 1
    ) best
"""

FAQ_SQL = """
    SELECT f.id, f.question, f.answer, f.answer_spans, f.section_path, f.section_id,
           f.source_document_id, f.effective_from AS faq_effective_from,
           d.doc_code, d.title, d.owner_contact, d.effective_from,
           best.sim AS sim, best.text AS matched_text,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'faq' AND ap.subject_id = f.id) AS scope_ids
    FROM kb_faq f
    JOIN kb_document d ON d.id = f.source_document_id
    JOIN kb_collection col ON col.id = d.collection_id
""" + _BEST_FORMULATION + f"""
    WHERE f.tenant_id = ANY(%(tenants)s::text[])
      AND f.status = 'published'
      AND NOT f.needs_review
      AND f.embedding IS NOT NULL
      AND (f.effective_from IS NULL OR f.effective_from <= {BUSINESS_DATE_SQL})
      AND (f.effective_to IS NULL OR f.effective_to >= {BUSINESS_DATE_SQL})
      AND col.tenant_id = ANY(%(tenants)s::text[])
      AND {document_serving("d")}
      AND EXISTS (
            SELECT 1 FROM kb_document_audience a
            WHERE a.document_id = d.id AND {row_active("a")}
              AND (a.kind = 'all'
                   OR (a.kind = 'group' AND a.value = ANY(%(groups)s::text[]))
                   OR (a.kind = 'role'  AND a.value = ANY(%(roles)s::text[])))
      )
      AND (%(scope_ids)s::bigint[] IS NULL OR EXISTS (
            SELECT 1 FROM kb_applicability ap
            WHERE ap.status = 'active' AND ap.subject_kind = 'faq' AND ap.subject_id = f.id
              AND ap.scope_id = ANY(%(scope_ids)s::bigint[])
      ))
    ORDER BY best.sim DESC, f.id
    LIMIT %(top_k)s
"""

__all__ = ["FAQ_SQL"]
