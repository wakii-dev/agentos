"""TD-0314 — retrieval and the answer-cache ACL re-check run ONE visibility predicate.

RED when either call site goes back to a hand-kept copy: a filter tightened for retrieval
but not for the cache re-check would let a cached answer reach an asker retrieval refuses.
The behavioural guard against the real schema stays ``test_answer_cache`` (audience miss).
"""
from __future__ import annotations

from services.runtime.ai import answer_cache_acl
from services.runtime.knowledge import hybrid, lexical_leg
from services.runtime.knowledge.kb_acl_predicates import KB_ACL_PREDICATES, KB_CHUNK_FROM


def test_both_call_sites_compose_the_shared_fragment():
    for sql in (hybrid._FILTERS, answer_cache_acl._ACL_SQL):
        assert KB_CHUNK_FROM in sql
        assert KB_ACL_PREDICATES in sql


def test_every_retrieval_leg_is_gated_by_the_shared_fragment():
    legs = (hybrid._VECTOR_SQL, hybrid._FTS_SQL, hybrid._SUPPORT_SQL,
            lexical_leg.leg_sql("c.id", hybrid._FILTERS))
    for sql in legs:
        assert KB_ACL_PREDICATES in sql


def test_the_fragment_names_every_visibility_rule():
    for rule in ("col.tenant_id = ANY(%(tenants)s::text[])", "d.status = 'ready'", "d.effective_from",
                 "d.effective_to", "kb_document_audience", "kb_applicability"):
        assert rule in KB_ACL_PREDICATES
