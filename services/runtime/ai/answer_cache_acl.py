"""Per-asker ACL/scope re-check for an answer-cache hit (spec R-2).

When :func:`services.runtime.ai.answer_cache.get` finds a fresh entry it must
re-prove, for the CURRENT asker, that every cited chunk is still visible — a
cached answer must never reach someone who could not retrieve its evidence
themselves. This runs the SAME filter predicates as retrieval, restricted to the
cited chunk ids.

The predicate is the ONE :mod:`services.runtime.knowledge.kb_acl_predicates`
fragment retrieval's ``hybrid._FILTERS`` also composes (TD-0314), so a filter
tightened for retrieval is tightened here in the same edit.

ADR-0067 (kb-v2-port R-4/R-19) keeps the mirror honest on the tenant axis: the
fragment binds the reader's VISIBLE TENANT SET, resolved here exactly as retrieval
resolves it (:func:`knowledge.tenant_scope.visible_tenants`). A single-tenant bind
would make every cached answer citing a holding-company chunk miss the re-check —
safe, but a permanent cache miss on the documents the parent tenant exists to share.
"""
from __future__ import annotations

from typing import Any, Sequence

from services.runtime.knowledge.kb_acl_predicates import KB_ACL_PREDICATES, KB_CHUNK_FROM

# The shared retrieval predicate, projected to the cited chunk ids. ``scope_ids`` is
# the single asker scope wrapped as an array (NULL ⇒ no scope filter, exactly like
# retrieval when the caller passes no scope). Every value is a named bind.
_ACL_SQL = f"""
    SELECT c.id AS chunk_id{KB_CHUNK_FROM}
    WHERE c.id = ANY(%(ids)s::bigint[])
      AND {KB_ACL_PREDICATES}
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
    from services.runtime.knowledge import tenant_scope

    params = {
        "ids": ids,
        "tenants": tenant_scope.visible_tenants(conn, tenant_id),
        "groups": [str(g) for g in groups or []],
        "roles": [str(r) for r in roles or []],
        "scope_ids": [int(scope_id)] if scope_id is not None else None,
    }
    with conn.cursor() as cur:
        cur.execute(_ACL_SQL, params)
        return {int(r["chunk_id"]) for r in cur.fetchall()}


__all__ = ["acl_visible_chunk_ids"]
