"""The T0 per-intent kNN statement, both text surfaces (spec kb-harness-wave-3 R-15).

An internal 500-LOC split of :mod:`kb_answer_router` — exactly the shape
``kb_faq_sql`` (``_FAQ_SQL``), ``kb_faq_gate`` and ``kb_intent_guards`` already use —
re-exported there so ``kb_answer_router.*`` stays the ONE import surface. Nothing
imports this module directly.

Per-intent score = MEAN of that intent's :data:`INTENT_TOP_K` nearest examples,
deliberately NOT a global ``LIMIT k`` and no longer the single best neighbour.

``kb_intent_example`` is heavily IMBALANCED by construction: ``policy_question`` grows
with the corpus (``intent_seed.sync_from_published_faq``, measured 2026-10-12: 1575
rows for fptshop / 2536 for long_chau) while the hand-written minority intents stay at
8-12 rows each. Two consequences, both closed here:

1. a GLOBAL top-5 returned mostly ``policy_question`` rows and left the minority
   intents with NO score — measured on the real failing turns: "hoàng sa là của nước
   nào em" scored only {policy_question, smalltalk}. A missing minority intent can
   never win, and a missing ``policy_question`` makes the short-circuit margin in
   ``decide_intent`` compare against ``-1.0`` and end a turn it should have retrieved
   for. So the probe is driven by the LABEL SET (``unnest`` over the router's closed
   ``INTENTS``): one small ANN query per label, every label scored on every turn.
2. with 200× more examples the majority label wins on its single luckiest row — MAX
   rewards corpus size, not fit. The MEAN of the k nearest rewards a label whose
   neighbourhood is consistently close, which is what the label actually asserts
   (TD-0475: "cân bằng nhãn").

Shape is ``CROSS JOIN LATERAL (… ORDER BY <vec> <=> q LIMIT k)`` — k tiny ANN probes
that each keep the HNSW path. NOT a window function over the whole table: that is
precisely how the T1 FAQ statement lost its index (TD-0461), and this runs on the hot
path of every turn.

Two surfaces, never MAXed together (that would make every ``TAU_*`` meaningless):
:data:`INTENT_SQL` over ``embedding`` (accented both sides) and
:data:`INTENT_SQL_FOLDED` over ``embedding_folded`` (``kb_scope.fold`` both sides —
the GENERATED ``text_folded`` column of ``migrations/kb_intent_folded``).
"""
from __future__ import annotations

from services.runtime.knowledge.kb_acl_predicates import row_active

#: How many neighbours PER INTENT the per-intent score averages (R-15). A REAL
#: constant: the ``LIMIT`` of the lateral probe below, not a documentation note (it
#: was a dead ``5`` while the statement used ``DISTINCT ON``). k=3 because the score
#: is a MEAN — k=1 is the old max, and diluting one outlier is the point.
INTENT_TOP_K = 3


def _intent_sql(vector_col: str) -> str:
    """The per-intent kNN statement over ``vector_col`` (a module constant, never
    user input — same posture as the table names in ``knowledge/reembed``).

    ``FILTER (WHERE n.sim <> 'NaN')`` drops a degenerate neighbour: an all-zero
    stored vector makes pgvector's cosine distance NaN, and a MEAN would propagate it
    over the whole label — including ``policy_question``, whose absence is the unsafe
    direction above. NaN also sorts LAST in the lateral's ``ORDER BY``, so it is only
    ever picked up by a label with fewer than k scorable rows — i.e. exactly the
    hand-written minority labels. Note the test is ``<> 'NaN'`` and NOT the IEEE
    ``sim = sim`` trick: Postgres defines NaN as EQUAL to itself (so NaN can live in a
    btree), so self-equality filters nothing — verified on PG 16.4. A label with
    nothing scorable yields NULL, read as 0.0 by the router: present and low, never
    missing.
    """
    return f"""
    SELECT i.intent AS intent,
           avg(n.sim) FILTER (WHERE n.sim <> 'NaN'::float8) AS sim
      FROM unnest(%(intents)s::text[]) AS i(intent)
      CROSS JOIN LATERAL (
            SELECT 1 - (e.{vector_col} <=> %(qvec)s::vector) AS sim
              FROM kb_intent_example e
             WHERE e.tenant_id = %(tenant)s
               AND {row_active("e")}
               AND e.intent = i.intent
               AND e.{vector_col} IS NOT NULL
             ORDER BY e.{vector_col} <=> %(qvec)s::vector
             LIMIT {INTENT_TOP_K:d}  -- INTENT_TOP_K
      ) AS n
     GROUP BY i.intent
    """


#: Accented lane: question and examples both carry diacritics.
INTENT_SQL = _intent_sql("embedding")
#: FOLDED lane (R-15, closes TD-0468/TD-0475): both sides stripped of diacritics.
INTENT_SQL_FOLDED = _intent_sql("embedding_folded")

__all__ = ["INTENT_SQL", "INTENT_SQL_FOLDED", "INTENT_TOP_K"]
