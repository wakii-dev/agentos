"""Migration: ``kb_shorthand.group_id`` — synonyms become an UNDIRECTED GROUP (R-23).

ADR-0078. Synonyms were stored as DIRECTED PAIRS: ``kb_synonym_mining._rows_for``
wrote TWO rows per pair (``term→expansion`` and ``expansion→term``) so widening
could fire either way. That breaks TRANSITIVITY — ``{A↔B}`` and ``{B↔C}`` as two
independent pairs never let a query on ``A`` reach ``C``, and a reviewer sees two
rows for one relation. R-23 makes synonymy what it is: an equivalence relation,
stored as a ``group_id`` label, and query expansion the CLOSURE of the group.

Harness component: **Context** (query normalisation + expansion before retrieval).

What this migration does, idempotently, on every boot:

* ``ALTER TABLE kb_shorthand ADD COLUMN IF NOT EXISTS group_id BIGINT`` — NULLABLE,
  and that null is MEANINGFUL ("this term belongs to no synonym cluster yet" — e.g.
  an ``abbreviation`` row, or a term nobody grouped). ``group_id`` is **data**, not
  an enum, and is **NOT** part of the uniqueness key — ``(coalesce(tenant_id,''),
  term)`` is kept EXACTLY as-is (AD / ADR-0078 §2): renaming it would make the
  wave-3 seed/converge rebuild the old key and collide.
* Build connected components over the UNDIRECTED edges ``(term, expansion)`` of
  **only** ``kind='synonym'`` rows, **per tenant** (an edge of tenant A never joins
  tenant B, and a shared ``tenant_id IS NULL`` row groups within the shared set).
  Union-find is expressed as ``WITH RECURSIVE … UNION`` label propagation in SQL.
* Assign every member of a component the SAME ``group_id`` (the minimum ``id`` in
  the component — a stable, deterministic representative). Idempotent: once the
  labels are the fixed point, a re-run computes the same labels and UPDATEs zero
  rows, so ``schema_complete`` is true after the first pass.

AD-1 / AD-5 (ADR-0078 §4–5): override/negation semantics are a property of a row's
``kind``, NOT of the undirected relation. Only ``kind='synonym'`` rows take part in
the grouping; a one-directional ``abbreviation`` row is left with ``group_id =
NULL`` so a tenant override can never leak across a synonym cluster.

Shape follows ``kb_governance_wave3``: :func:`schema_complete` is a LOCK-FREE
catalog + data probe and :func:`apply_postgres` returns at once when it holds —
``migrations.apply`` runs on EVERY ``Store()`` construction, and a re-issued
``ALTER``/``UPDATE`` is avoided when nothing changes. Self-skips when the KB layer
(``kb_shorthand``) is absent (a DB without pgvector).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: The one table this migration touches. Absent ⇒ the KB dictionary was never
#: created on this database ⇒ the whole change set self-skips.
_TABLE = "kb_shorthand"

#: The synonym ``kind`` whose edges form the undirected graph. Mirrors
#: ``kb_shorthand_store.KIND_SYNONYM`` — only synonym rows are grouped (AD-1).
_SYNONYM_KIND = "synonym"

#: Build the per-tenant connected components and the target label for every
#: synonym row, then UPDATE only the rows whose ``group_id`` is not already the
#: computed label. Union-find via recursive label propagation:
#:
#: * ``node``  — every synonym term, keyed by (tenant-bucket, folded term), with the
#:               row's own id. The bucket ``coalesce(tenant_id,'')`` is the SAME
#:               expression as the uniqueness key, so "shared" rows group among
#:               themselves and a tenant's rows never join another tenant's.
#: * ``edge``  — the UNDIRECTED edges: a synonym row contributes ``term — expansion``
#:               (both endpoints resolved to a node id within the same bucket). Each
#:               edge is emitted in both directions so propagation is symmetric.
#: * ``prop``  — recursive min-label propagation: a node's label is the minimum id
#:               reachable from it over the edges. Converges because labels only ever
#:               decrease and are bounded below by the component's minimum id.
#: * ``label`` — the fixed point: MIN(label) per node = the component representative.
#:
#: Terms are matched on the FOLDED form ``lower(btrim(...))`` so "Lên Lương" and
#: "lên lương" are the same node, consistent with how the dictionary stores terms
#: (every writer lower-cases ``term``; ``expansion`` is compared folded here).
_BUILD_SQL = """
WITH RECURSIVE
syn AS (
    SELECT id,
           coalesce(tenant_id, '') AS bucket,
           lower(btrim(term))      AS term_f,
           lower(btrim(expansion)) AS exp_f
    FROM kb_shorthand
    WHERE kind = %(kind)s AND btrim(expansion) <> ''
),
node AS (
    -- one node per (bucket, folded-term); its id is the MIN row id carrying it
    SELECT bucket, term_f AS name, min(id) AS node_id
    FROM syn
    GROUP BY bucket, term_f
),
raw_edge AS (
    -- a synonym row is an undirected edge between its two folded endpoints,
    -- but only when BOTH endpoints are known terms in the same bucket
    SELECT s.bucket, a.node_id AS u, b.node_id AS v
    FROM syn s
    JOIN node a ON a.bucket = s.bucket AND a.name = s.term_f
    JOIN node b ON b.bucket = s.bucket AND b.name = s.exp_f
    WHERE a.node_id <> b.node_id
),
edge AS (
    SELECT bucket, u, v FROM raw_edge
    UNION
    SELECT bucket, v AS u, u AS v FROM raw_edge
),
prop(bucket, node_id, label) AS (
    SELECT bucket, node_id, node_id FROM node
    UNION
    SELECT e.bucket, e.v, p.label
    FROM prop p
    JOIN edge e ON e.bucket = p.bucket AND e.u = p.node_id
    WHERE e.v <> p.label
),
label AS (
    SELECT bucket, node_id, min(label) AS group_id
    FROM prop
    GROUP BY bucket, node_id
)
UPDATE kb_shorthand s
SET group_id = l.group_id
FROM syn, label l
WHERE s.id = syn.id
  AND syn.bucket = l.bucket
  AND syn.term_f = (SELECT name FROM node n WHERE n.node_id = l.node_id
                    AND n.bucket = l.bucket)
  AND s.group_id IS DISTINCT FROM l.group_id
"""


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py``
    (the DEPLOY GATE) uses psycopg's DEFAULT tuple factory, the app paths
    ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _table_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass('public.kb_shorthand') IS NOT NULL AS present")
        return bool(cur.fetchone()["present"])


def _column_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s "
            "AND column_name = 'group_id') AS present", (_TABLE,))
        return bool(cur.fetchone()["present"])


def _unlabelled_rows(conn: Any) -> int:
    """How many rows the build WOULD relabel — the data half of the gate.

    Mirrors ``_BUILD_SQL``'s label computation and counts rows whose stored
    ``group_id`` is not yet the computed component representative. Zero ⇒ the labels
    are at the fixed point, so :func:`apply_postgres` has nothing to do."""
    with _cursor(conn) as cur:
        cur.execute(
            "WITH RECURSIVE "
            "syn AS ("
            "  SELECT id, coalesce(tenant_id,'') AS bucket, lower(btrim(term)) AS term_f,"
            "         lower(btrim(expansion)) AS exp_f, group_id"
            "    FROM kb_shorthand WHERE kind = %(kind)s AND btrim(expansion) <> ''),"
            "node AS (SELECT bucket, term_f AS name, min(id) AS node_id"
            "           FROM syn GROUP BY bucket, term_f),"
            "raw_edge AS ("
            "  SELECT s.bucket, a.node_id AS u, b.node_id AS v FROM syn s"
            "    JOIN node a ON a.bucket=s.bucket AND a.name=s.term_f"
            "    JOIN node b ON b.bucket=s.bucket AND b.name=s.exp_f"
            "   WHERE a.node_id <> b.node_id),"
            "edge AS (SELECT bucket,u,v FROM raw_edge"
            "         UNION SELECT bucket,v AS u,u AS v FROM raw_edge),"
            "prop(bucket,node_id,label) AS ("
            "  SELECT bucket,node_id,node_id FROM node"
            "  UNION SELECT e.bucket,e.v,p.label FROM prop p"
            "    JOIN edge e ON e.bucket=p.bucket AND e.u=p.node_id WHERE e.v<>p.label),"
            "label AS (SELECT bucket,node_id,min(label) AS group_id FROM prop"
            "          GROUP BY bucket,node_id)"
            "SELECT count(*) AS n FROM kb_shorthand s JOIN syn ON syn.id = s.id "
            "JOIN label l ON l.bucket = syn.bucket "
            "AND syn.term_f = (SELECT name FROM node n WHERE n.node_id = l.node_id "
            "                  AND n.bucket = l.bucket) "
            "WHERE s.group_id IS DISTINCT FROM l.group_id",
            {"kind": _SYNONYM_KIND})
        return int(cur.fetchone()["n"])


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: column present AND every synonym row already labelled?

    Read-only. Two early returns keep boots cheap: no KB layer ⇒ nothing to do;
    column present with zero rows to relabel ⇒ the fixed point is reached."""
    if not _table_present(conn):
        return True  # no KB dictionary on this database
    if not _column_present(conn):
        return False
    return _unlabelled_rows(conn) == 0


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete` reading "a probed relation/column does not exist yet"
    as incomplete (fresh DB) rather than an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def apply_postgres(conn: Any) -> None:
    """Add ``group_id`` + build per-tenant synonym components. Idempotent."""
    if _schema_complete_safe(conn):
        return
    if not _table_present(conn):
        logger.warning("kb_shorthand_group: kb_shorthand missing (pgvector "
                       "unavailable) — synonym grouping skipped")
        return
    with conn.cursor() as cur:
        cur.execute(
            f"ALTER TABLE {_TABLE} ADD COLUMN IF NOT EXISTS group_id BIGINT")
        # A grouped-read of a tenant's cluster starts from (bucket, group_id).
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_kb_shorthand_group "
            "ON kb_shorthand (coalesce(tenant_id, ''), group_id) "
            "WHERE group_id IS NOT NULL")
    conn.commit()
    with conn.cursor() as cur:
        cur.execute(_BUILD_SQL, {"kind": _SYNONYM_KIND})
        relabelled = int(cur.rowcount or 0)
    conn.commit()
    if relabelled:
        logger.info("kb_shorthand_group: labelled %d synonym row(s) into connected "
                    "components (R-23)", relabelled)


__all__ = ["apply_postgres", "schema_complete"]
