"""Per-asker ACL/scope re-check for an answer-cache hit (spec R-2).

When :func:`services.runtime.ai.answer_cache.get` finds a fresh entry it must
re-prove, for the CURRENT asker, that every cited chunk is still visible — a
cached answer must never reach someone who could not retrieve its evidence
themselves. This runs the SAME filter predicates as retrieval, restricted to the
cited chunk ids.

DRY NOTE (TD): the predicate block below MIRRORS
:data:`services.runtime.knowledge.hybrid._FILTERS` (tenant · ``status='ready'`` ·
effective window · ``kb_document_audience`` visibility · ``kb_applicability``
scope). The task for this slice forbids editing ``hybrid.py``, so the predicates
are duplicated here rather than extracted into a shared helper. If they ever
diverge a cached answer could leak past a filter that retrieval tightened — so
this duplication is logged as tech-debt (TD: fold both call sites onto one shared
``kb_acl_predicates`` SQL fragment) and the contract test
``test_answer_cache_acl`` pins the behaviour against the real schema.
"""
from __future__ import annotations

from typing import Any, Sequence

# Mirror of hybrid._FILTERS, projected to the cited chunk ids. ``scope_ids`` is the
# single asker scope wrapped as an array (NULL ⇒ no scope filter, exactly like
# retrieval when the caller passes no scope). Every value is a named bind — no user
# data is interpolated.
_ACL_SQL = """
    SELECT c.id AS chunk_id
    FROM kb_chunk c
    JOIN kb_document d ON d.id = c.document_id
    JOIN kb_collection col ON col.id = d.collection_id
    WHERE c.id = ANY(%(ids)s::bigint[])
      AND col.tenant_id = %(tenant)s
      AND d.status = 'ready'
      AND (d.effective_from IS NULL OR d.effective_from <= CURRENT_DATE)
      AND (d.effective_to IS NULL OR d.effective_to >= CURRENT_DATE)
      AND EXISTS (
            SELECT 1 FROM kb_document_audience a
            WHERE a.document_id = d.id
              AND (a.kind = 'all'
                   OR (a.kind = 'group' AND a.value = ANY(%(groups)s::text[]))
                   OR (a.kind = 'role'  AND a.value = ANY(%(roles)s::text[])))
      )
      AND (%(scope_ids)s::bigint[] IS NULL OR EXISTS (
            SELECT 1 FROM kb_applicability ap
            WHERE ap.subject_kind = 'document' AND ap.subject_id = d.id
              AND ap.scope_id = ANY(%(scope_ids)s::bigint[])
      ))
"""


def acl_visible_chunk_ids(
    conn: Any, *, tenant_id: str, chunk_ids: Sequence[int],
    groups: Sequence[str], roles: Sequence[str], scope_id: int | None,
) -> set[int]:
    """Subset of ``chunk_ids`` the asker may currently see (retrieval predicates).

    Read-only, tenant-scoped by explicit ``WHERE`` (the active guarantee, same as
    hybrid retrieval — RLS is enabled-not-forced). The caller compares the result
    to the full cited set: equal ⇒ serve, any missing ⇒ ``acl_miss`` recompute.
    """
    ids = sorted({int(c) for c in chunk_ids if c is not None})
    if not ids:
        return set()
    params = {
        "ids": ids,
        "tenant": tenant_id,
        "groups": [str(g) for g in groups or []],
        "roles": [str(r) for r in roles or []],
        "scope_ids": [int(scope_id)] if scope_id is not None else None,
    }
    with conn.cursor() as cur:
        cur.execute(_ACL_SQL, params)
        return {int(r["chunk_id"]) for r in cur.fetchall()}


__all__ = ["acl_visible_chunk_ids"]
