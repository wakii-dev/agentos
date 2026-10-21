"""Which tenants a reader may READ from — the ONE place that question is answered.

ADR-0067 / spec ``kb-frt-parent-tenant`` R-1, R-2, R-8. Identity still resolves to
exactly **one** tenant (``api/_auth_tenant.resolve_chain``: a single
``/chains/<x>`` group, fail-closed). What this module adds is the *read* side of a
parent relationship: a document issued by the holding company (``frt``) is stored
ONCE and read by every subsidiary, instead of being copied into each one.

    user of fptshop   reads  fptshop + frt
    user of long_chau reads  long_chau + frt
    user of frt       reads  frt only          (one-way: a parent never reads a child)
    fptshop  ⇄  long_chau                      NEVER, not even through the shared parent

**The relationship is DATA, not code** (R-2): it lives in ``tenants.parent_slug``
(``migrations/tenants.py``). Changing who the parent is MUST be an ``UPDATE``, never
a deploy — so no company slug may ever appear in a read path. Searching this
package for ``'frt'``/``'fptshop'`` must only find the seed migration and test
fixtures.

**Reads widen, writes do not** (R-3/R-4). This helper is called by the *read* paths
only — hybrid retrieval (both legs + the lexical probe + the applicability join),
served facts, the answer-cache ACL re-check, and the visible ``kb_scope`` list.
Upload / edit / approve / publish / retract / dedupe / publish-gate keep passing a
single tenant, so a subsidiary can read an ``frt`` document but can never write,
edit or retract one.

**Every failure mode narrows, never widens** (R-8):

* empty ``tenant_id`` ⇒ ``ValueError`` (same fail-closed contract as
  ``hybrid_search`` / ``list_visible_scopes`` — a read that silently spanned every
  tenant would be worse than no read);
* no ``tenants`` row, or a cluster that has not applied the ``parent_slug``
  migration yet ⇒ ``[tenant_id]`` with a warning (degrade to today's behaviour);
  the absence is proven from the catalog, never by letting a query fail — see
  :data:`_HAS_COLUMN_SQL` for why that distinction matters;
* a parent whose ``status`` is not ``active`` ⇒ dropped;
* a misconfigured cycle (a → b → a) terminates and yields each tenant once — the
  recursive term uses ``UNION`` (duplicate-eliminating), so Postgres stops when the
  walk revisits a row, and :data:`MAX_DEPTH` is a second belt.

Any OTHER database error propagates: a fault in a read path must not turn into a
quietly smaller answer.

The caller's own tenant is ALWAYS first in the result and is never filtered by
status: it comes from the verified token, and whether that tenant is still
"active" is an authentication decision, not a retrieval one.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

logger = logging.getLogger(__name__)

#: Column holding the parent relationship (R-2). Named here so the SQL below and
#: the migration that creates it are traceable to one another by grep.
PARENT_COLUMN = "parent_slug"

#: Belt-and-braces bound on the ancestor walk. ``UNION`` already terminates a
#: cycle; this keeps a pathological chain from turning one retrieval into a long
#: recursive scan. Two levels (subsidiary → holding) is the shape in production.
MAX_DEPTH = 8

# Ancestors of ``%(tenant)s``, nearest first. ``depth`` starts at 0 for the tenant
# itself and the outer SELECT drops it, so the walk and the "self is always
# included" rule cannot disagree about who the caller is. A parent is only followed
# while it is 'active' (fail-closed: an inactive holding company stops serving its
# subsidiaries, it does not keep serving them silently).
_ANCESTORS_SQL = f"""
    WITH RECURSIVE chain(slug, parent_slug, depth) AS (
        SELECT t.slug, t.{PARENT_COLUMN}, 0
        FROM tenants t
        WHERE t.slug = %(tenant)s
      UNION
        SELECT p.slug, p.{PARENT_COLUMN}, c.depth + 1
        FROM chain c
        JOIN tenants p ON p.slug = c.{PARENT_COLUMN}
        WHERE c.depth < %(max_depth)s
          AND p.status = 'active'
          AND p.slug <> %(tenant)s
    )
    SELECT slug FROM chain WHERE depth > 0 ORDER BY depth, slug
"""

# Direct children — the reverse direction, needed at INGEST time only (the parent's
# document may be uploaded after the subsidiary's, and D-2 ordering must not depend
# on upload order). Not a read-visibility query: a parent still reads only itself.
_CHILDREN_SQL = f"""
    SELECT slug FROM tenants
    WHERE {PARENT_COLUMN} = %(tenant)s AND status = 'active' AND slug <> %(tenant)s
    ORDER BY slug
"""


class _NotMigrated(Exception):
    """The cluster has no ``tenants.parent_slug`` column yet (degrade, don't fail)."""


# Does this database have the parent column? Asked from the catalog rather than
# discovered by letting the real query fail, deliberately:
#
#  * ``to_regclass`` + ``pg_attribute`` NEVER raises (a missing table yields NULL ⇒
#    no rows), so a cluster mid-migration costs a warning, not a broken turn;
#  * the alternative — run the query and catch ``UndefinedColumn`` — needs a
#    SAVEPOINT, because in Postgres a failed statement aborts the whole
#    transaction. And ``SAVEPOINT`` itself errors on an AUTOCOMMIT connection
#    (``25P01``), which would make this helper *silently narrow* to a single
#    tenant there. Narrowing is safe but invisible: the holding company's
#    documents would simply stop appearing, with nothing to point at.
#
# Not cached: a stale "missing" would keep a freshly-migrated pod degraded until
# restart, and this is one catalog lookup on a hot relation next to retrieval's
# own pgvector/FTS scans.
_HAS_COLUMN_SQL = """
    SELECT 1 AS present FROM pg_attribute
    WHERE attrelid = to_regclass('tenants') AND attname = %(column)s
      AND attnum > 0 AND NOT attisdropped
"""


def _query_slugs(conn: Any, sql: str, params: dict[str, Any]) -> list[str]:
    """Run one read-only statement, after proving the parent column exists.

    Raises :class:`_NotMigrated` when it does not, so the caller degrades to the
    reader's own tenant. Any OTHER database error propagates — §13: a read-path
    fault must not be swallowed into a quietly smaller answer.
    """
    with conn.cursor() as cur:
        cur.execute(_HAS_COLUMN_SQL, {"column": PARENT_COLUMN})
        if cur.fetchone() is None:
            raise _NotMigrated(f"tenants.{PARENT_COLUMN} does not exist")
        cur.execute(sql, params)
        return [str(r["slug"]) for r in cur.fetchall() if r.get("slug")]


def visible_tenants(conn: Any, tenant_id: str) -> list[str]:
    """Tenants ``tenant_id`` may READ from: itself first, then active ancestors.

    THE canonical answer to "whose content may this reader see" (R-1). Pass the
    result to a SQL predicate as ``= ANY(%(tenants)s::text[])`` — never filter in
    Python (ADR-0047 D-6: a Python filter is fail-open on a bug).

    Read-only; the caller owns the transaction. Deterministic order (self, then by
    depth then slug) so a query plan and a test both see the same array.

    Raises ``ValueError`` on an empty ``tenant_id``.
    """
    home = str(tenant_id or "").strip()
    if not home:
        raise ValueError("visible_tenants requires a non-empty tenant_id (fail-closed)")
    try:
        ancestors = _query_slugs(conn, _ANCESTORS_SQL,
                                 {"tenant": home, "max_depth": MAX_DEPTH})
    except _NotMigrated as exc:
        logger.warning(
            "tenant_scope: cannot read tenants.%s (%s) — tenant %r reads only itself",
            PARENT_COLUMN, exc, home)
        return [home]
    out = [home]
    for slug in ancestors:
        if slug and slug not in out:
            out.append(slug)
    return out


def child_tenants(conn: Any, tenant_id: str) -> list[str]:
    """Active tenants whose parent is ``tenant_id`` (direct children only).

    INGEST-side only (D-2 ordering must not depend on upload order: when the
    parent's document arrives last, the pass has to look down the tree). This is
    NOT a visibility helper — a parent still reads only itself, and nothing in a
    read path may call this.
    """
    home = str(tenant_id or "").strip()
    if not home:
        raise ValueError("child_tenants requires a non-empty tenant_id (fail-closed)")
    try:
        return _query_slugs(conn, _CHILDREN_SQL, {"tenant": home})
    except _NotMigrated as exc:
        logger.warning("tenant_scope: cannot read tenants.%s (%s) — no children for %r",
                       PARENT_COLUMN, exc, home)
        return []


def precedence_rank(tenant_id: Any, home_tenant: str, visible: Sequence[str]) -> int:
    """How far ``tenant_id`` is from the reader: 0 = own content, 1..n = ancestor.

    The D-2 ordering key (R-6): a subsidiary's own document outranks the holding
    company's. Anything not in ``visible`` ranks last rather than raising — a row
    from outside the visible set must never be *preferred*, and the SQL predicate
    is what guarantees it cannot be present at all.
    """
    slug = str(tenant_id or "")
    if slug and slug == str(home_tenant or ""):
        return 0
    try:
        return list(visible).index(slug)
    except ValueError:
        return len(visible) + 1


def apply_precedence(
    hits: list[dict[str, Any]], *, home_tenant: str, visible: Sequence[str],
) -> list[dict[str, Any]]:
    """D-2 (ADR-0067 R-6): for one ``doc_code``, the reader's OWN version wins.

    When the holding company (``frt``) and a subsidiary both publish a document
    under the SAME ``doc_code``, the subsidiary's text is the more specific one and
    the parent's passages are dropped from this turn's evidence. Deterministic: it
    looks at ``doc_code`` and tenant only — never at dates, scores or similarity.

    Lives here rather than in ``hybrid`` so the precedence rule has ONE owner (the
    same reason the lexical rule lives in :mod:`lexical_leg`), and the ingest-time
    half of D-2 (``supersede.apply_parent_precedence``) can share the vocabulary.

    Two properties this is built to have:

    * **Identity is ``doc_code`` equality, never a semantic guess.** A blank/NULL
      ``doc_code`` is never suppressed: "these two documents are about the same
      thing" is exactly the inference ADR-0054 forbids, and a wrong guess here
      would DELETE correct evidence from the turn.
    * **The caller applies it BEFORE any ``top_n`` cut** (``hybrid._fuse``), so a
      parent passage cannot occupy a slot the surviving subsidiary passage needed.

    Input order is preserved. No ancestor in ``visible``, no parent content, or no
    shared ``doc_code`` ⇒ the list is returned unchanged.
    """
    if len(visible) < 2:
        return hits  # no ancestor in scope: nothing can be outranked
    own_codes = {
        str(hit.get("doc_code") or "").strip()
        for hit in hits
        if hit.get("tenant_id") == home_tenant and str(hit.get("doc_code") or "").strip()
    }
    if not own_codes:
        return hits
    kept: list[dict[str, Any]] = []
    dropped: list[Any] = []
    for hit in hits:
        code = str(hit.get("doc_code") or "").strip()
        if hit.get("tenant_id") != home_tenant and code and code in own_codes:
            dropped.append(hit.get("chunk_id"))
            continue
        kept.append(hit)
    if dropped:
        logger.info(
            "tenant_scope: precedence dropped %d parent-tenant chunk(s) %s for "
            "doc_code(s) the reader's own tenant also publishes (D-2)",
            len(dropped), dropped[:10],
        )
    return kept


__all__ = ["MAX_DEPTH", "PARENT_COLUMN", "apply_precedence", "child_tenants",
           "precedence_rank", "visible_tenants"]
