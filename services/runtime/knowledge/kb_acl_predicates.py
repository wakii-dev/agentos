"""The ONE visibility predicate for KB chunks (Security component, TD-0314).

Retrieval (:data:`services.runtime.knowledge.hybrid._FILTERS`, both legs) and the
answer-cache re-check (:mod:`services.runtime.ai.answer_cache_acl`) must prove the SAME
thing: the asker may see this chunk — tenant · ``status='ready'`` · effective window · document serving ·
``kb_document_audience`` visibility · ``kb_applicability`` scope. They used to carry two
hand-kept copies; a filter tightened in one and not the other would let a cached answer
reach someone retrieval would refuse. Both now compose these fragments.

Tenant axis (ADR-0067, kb-v2-port R-4/R-19): the bind is ``tenants`` — the reader's
VISIBLE TENANT SET from :func:`services.runtime.knowledge.tenant_scope.visible_tenants`
(own tenant first, then active ancestors), never a single ``tenant``. Both readers resolve
it from the verified identity, so retrieval and the cache re-check widen together or not
at all; a tenant with no parent binds a one-element set (same selectivity as ``=``).

Chunk lifecycle (AD-S4-3): a chunk the ETL soft-retired (``kb_chunk.status =
'archived'``, its v2 source row is gone) is never served. :func:`chunk_servable` is the
ONE rendering of that rule — inside :data:`KB_ACL_PREDICATES` here, and reused by the
serving readers that do not run the full visibility join (``vector_backend``, the
answer-cache evidence checks, the pinned-FAQ evidence, synonym-mining corpus).

Document serving (spec kb-doc-faq-lifecycle D-2, R-5/R-6, OQ-1): :func:`document_serving`
is the ONE rendering of "this document may be a source of answers". It reads the flag
``kb_document.serving`` that :mod:`.serving_gate` alone writes, so the FAQ tier
(``ai/kb_faq_sql.FAQ_SQL``) and the in-document tier (this module's
:data:`KB_ACL_PREDICATES`, composed by ``_hybrid_sql._FILTERS`` and the answer-cache
re-check) cannot disagree about which documents are "đang tra cứu". The processing axis
(``status='ready'``) and the effective window stay in it as a safety net.
TEMPORARY compatibility branch: a row with ``lifecycle_status IS NULL`` predates the
lifecycle (no writer classified it) and keeps the old rule (ready + window) until the
deploy-time KB wipe; remove the branch after that wipe (handoff stage-2-C debt note).

Fully static: only named placeholders (``tenants``, ``groups``, ``roles``, ``scope_ids``),
no user data is ever interpolated.
"""
from __future__ import annotations

from .business_date import BUSINESS_DATE_SQL

from services.runtime.migrations._kb_vocab import LIFECYCLE_EFFECTIVE

#: Chunk → document → collection join every visibility check runs over (aliases c/d/col).
KB_CHUNK_FROM = """
    FROM kb_chunk c
    JOIN kb_document d ON d.id = c.document_id
    JOIN kb_collection col ON col.id = d.collection_id"""


def _alias(alias: str) -> str:
    if not alias.isidentifier():
        raise ValueError(f"illegal row alias {alias!r}")
    return alias


def row_active(alias: str) -> str:
    """``<alias>.status = 'active'`` — an ETL soft-retirable KB row (chunk, section,
    audience, intent example) may be served. ONE rendering for every such table."""
    return f"{_alias(alias)}.status = 'active'"


def chunk_servable(alias: str = "c") -> str:
    """The chunk rule (AD-S4-3) — :func:`row_active` on ``kb_chunk``."""
    return row_active(alias)


def conflict_live(alias: str) -> str:
    """A ``kb_conflict`` row the ETL has not retired (``open`` and ``resolved`` stay)."""
    return f"{_alias(alias)}.status <> 'archived'"


def document_serving(alias: str = "d", *, today_sql: str = BUSINESS_DATE_SQL) -> str:
    """The document-serving condition over a ``kb_document`` row (no leading AND).

    Lifecycle rows serve only while ``serving`` (written by :mod:`.serving_gate`) AND
    ``lifecycle_status = 'effective'``; pre-lifecycle rows (``lifecycle_status IS NULL``)
    keep the legacy rule. Both branches also need ``status='ready'`` and an effective
    window containing the BUSINESS date (``business_date.BUSINESS_DATE_SQL`` — BR-08: dates
    turn at 00:00 local, not at the DB's UTC midnight; ``today_sql`` pins another instant
    for tests). NULL bounds open. BR-07: for lifecycle rows the
    expiry date is the first day NOT in force (the job ends them ON that day), so the
    answer-time safety net stops there too; legacy rows keep the inclusive bound."""
    d, today = _alias(alias), today_sql
    return f"""{d}.status = 'ready'
      AND ({d}.effective_from IS NULL OR {d}.effective_from <= {today})
      AND ({d}.effective_to IS NULL OR {d}.effective_to > {today}
           OR ({d}.lifecycle_status IS NULL AND {d}.effective_to = {today}))
      AND ({d}.lifecycle_status IS NULL
           OR ({d}.serving AND {d}.lifecycle_status = '{LIFECYCLE_EFFECTIVE}'))"""


#: The visibility predicate (no leading WHERE/AND). ``scope_ids`` NULL ⇒ no scope filter.
KB_ACL_PREDICATES = f"""
          {chunk_servable("c")}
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
            WHERE ap.status = 'active' AND ap.subject_kind = 'document' AND ap.subject_id = d.id
              AND ap.scope_id = ANY(%(scope_ids)s::bigint[])
      ))"""

__all__ = ["KB_ACL_PREDICATES", "KB_CHUNK_FROM", "chunk_servable", "conflict_live",
           "document_serving", "row_active"]
