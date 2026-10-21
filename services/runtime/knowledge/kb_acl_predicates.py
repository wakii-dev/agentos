"""The ONE visibility predicate for KB chunks (Security component, TD-0314).

Retrieval (:data:`services.runtime.knowledge.hybrid._FILTERS`, both legs) and the
answer-cache re-check (:mod:`services.runtime.ai.answer_cache_acl`) must prove the SAME
thing: the asker may see this chunk — tenant · ``status='ready'`` · effective window ·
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

Fully static: only named placeholders (``tenants``, ``groups``, ``roles``, ``scope_ids``),
no user data is ever interpolated.
"""
from __future__ import annotations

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


#: The visibility predicate (no leading WHERE/AND). ``scope_ids`` NULL ⇒ no scope filter.
KB_ACL_PREDICATES = f"""
          {chunk_servable("c")}
      AND col.tenant_id = ANY(%(tenants)s::text[])
      AND d.status = 'ready'
      AND (d.effective_from IS NULL OR d.effective_from <= CURRENT_DATE)
      AND (d.effective_to IS NULL OR d.effective_to >= CURRENT_DATE)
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
           "row_active"]
