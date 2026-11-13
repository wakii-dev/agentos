"""Every v3 UNIQUE index, checked before a batch is written — dry run included (TD-1209).

``ownership.guard_batch`` only knows the natural keys the plan DECLARES
(``unique_keys``). v3 has others the plan never mentions, some on expressions or
partial: ``uq_workers_tenant_display_name_ci (tenant_id, lower(display_name)) WHERE display_name <> ''``,
``uq_workflow_versions (workflow_id, version)``. A dry run therefore said PASS and the
write pass died mid-entity on an opaque ``UniqueViolation`` (v3 CI 2026-10-22).

Here the database answers the question itself, for EVERY unique index of the
destination table (read from ``pg_index``, never hand-listed): the batch is loaded
into a temporary copy of the table (``LIKE … INCLUDING DEFAULTS INCLUDING
GENERATED``, so generated columns are computed exactly as v3 computes them), and each
index's key expressions and predicate — rendered by ``pg_get_indexdef`` /
``pg_get_expr`` — are evaluated on both sides. A clash is a batch row whose index key
equals the key of a v3 row with a DIFFERENT upsert identity (``spec.key`` /
``conflict_target`` columns — the row the upsert would not update), or two batch rows
sharing one index key. NULL keys never clash (default UNIQUE semantics: row
comparison with a NULL is not true).

The temp table lives in a savepoint and is dropped before returning, so a dry run
still persists nothing. Only index names, identities and counts are reported.
"""
from __future__ import annotations

from services.runtime.etl_v2.ownership import IdCollisionError

#: Identities listed per index before truncation (the count is always exact).
_SHOW = 10
_TMP = "_etl_unique_probe"


def _q(identifier: str) -> str:
    if '"' in identifier:
        raise ValueError(f"illegal identifier: {identifier!r}")
    return f'"{identifier}"'


def unique_indexes(dst_conn, table: str) -> list[tuple[str, list[str], str | None]]:
    """``(index name, key expressions, predicate)`` of every non-primary UNIQUE index."""
    rows = dst_conn.execute(
        "SELECT c.relname, i.indexrelid, i.indnkeyatts, "
        "pg_get_expr(i.indpred, i.indrelid, true) "
        "FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
        "WHERE i.indrelid = to_regclass(%s) AND i.indisunique AND NOT i.indisprimary "
        "ORDER BY c.relname", (f"public.{table}",)).fetchall()
    out = []
    for name, oid, nkeys, pred in rows:
        keys = [dst_conn.execute("SELECT pg_get_indexdef(%s, %s, true)", (oid, k)).fetchone()[0]
                for k in range(1, nkeys + 1)]
        out.append((name, keys, pred))
    return out


def _identity(spec) -> list[str]:
    return list(spec.key)


def guard_unique_indexes(spec, dst_conn, columns: tuple[str, ...], bound: list[list[object]]
                         ) -> None:
    """Raise :class:`IdCollisionError` naming every v3 unique index the batch would break."""
    if not bound:
        return
    indexes = unique_indexes(dst_conn, spec.dst_table)
    if not indexes:
        return
    ident = _identity(spec)
    ident_sql = "ROW(" + ", ".join(_q(c) for c in ident) + ")"
    problems: list[str] = []
    with dst_conn.transaction():  # savepoint: the probe never outlives this call
        dst_conn.execute(f"CREATE TEMP TABLE {_TMP} (LIKE {_q(spec.dst_table)} "
                         "INCLUDING DEFAULTS INCLUDING GENERATED)")
        try:
            cols = ", ".join(_q(c) for c in columns)
            marks = ", ".join(["%s"] * len(columns))
            with dst_conn.cursor() as cur:
                cur.executemany(f"INSERT INTO {_TMP} ({cols}) VALUES ({marks})", bound)
            for name, keys, pred in indexes:
                key_sql = "ROW(" + ", ".join(keys) + ")"
                where = f" WHERE {pred}" if pred else ""
                clash = dst_conn.execute(
                    f"WITH a AS (SELECT {ident_sql} AS id, {key_sql} AS k FROM {_TMP}{where}), "
                    f"b AS (SELECT {ident_sql} AS id, {key_sql} AS k "
                    f"FROM {_q(spec.dst_table)}{where}) "
                    "SELECT DISTINCT a.id::text FROM a JOIN b ON a.k = b.k "
                    "AND a.id IS DISTINCT FROM b.id "
                    "UNION SELECT DISTINCT a.id::text FROM a JOIN a a2 ON a.k = a2.k "
                    "AND a.id IS DISTINCT FROM a2.id ORDER BY 1").fetchall()
                if clash:
                    ids = [r[0] for r in clash]
                    shown = ", ".join(ids[:_SHOW]) + (" …" if len(ids) > _SHOW else "")
                    problems.append(f"{name}: {len(ids)} row(s) [{shown}]")
        finally:
            dst_conn.execute(f"DROP TABLE IF EXISTS {_TMP}")
    if problems:
        raise IdCollisionError(
            f"{spec.entity}: the batch would violate v3 unique index(es) not covered by "
            f"the plan's natural keys — identities {ident} already held by another v3 row "
            "(or twice in the batch):\n  - " + "\n  - ".join(problems)
            + "\nDecide which row survives (or map the id in the plan) before the write "
            "pass; the ETL never overwrites another row's unique key.")


__all__ = ["guard_unique_indexes", "unique_indexes"]
