"""Rows v2 no longer has: find them, and soft-retire them on request (OQ-10).

The ETL never deletes (ADR-0069 §5.3, rules §5.2). Before this module a v2 row that
disappeared after a pass simply stayed live in v3 — a retracted-by-deletion FAQ kept
answering. Now:

* :func:`missing_at_source` names every row the ETL migrated earlier (``etl_id_map``)
  whose v2 source row is gone from the WHOLE source table. A row that merely left
  the 90-day window is NOT missing (it still exists in v2), so it is never retired.
* :func:`retire` — only with ``--retire-missing`` — sets the entity's declared
  ``retire`` column/value (``status = 'archived'``). Never ``DELETE``. Idempotent:
  an already-retired row is not written again.
* The reconciliation (:mod:`reconcile`) treats a missing row as a blocker unless it
  is retired, so the operator cannot certify a pass that still serves vanished data.

An entity whose spec declares no ``retire`` column cannot be retired; its missing rows
stay a reported blocker for a person to resolve. (Since AD-S4-5 the section, audience,
scope-link, intent-example, variant and table-row tables carry ``status`` and retire.)
"""
from __future__ import annotations

from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2.translate import NULL_TOKEN, canonical_value

KEY_SEP = "\x1f"


def _q(identifier: str) -> str:
    if '"' in identifier:
        raise ValueError(f"illegal identifier in plan: {identifier!r}")
    return f'"{identifier}"'


def dst_key_expr(spec, alias: str = "t") -> str:
    """SQL rendering of the destination key exactly like ``reconcile.key_of``.

    NULL renders as ``NULL_TOKEN`` (not skipped, as ``concat_ws`` would) so a key
    with a NULL part — ``kb_shorthand (tenant_id, term)`` for the shared dictionary —
    still matches its ``etl_id_map.dst_id``.
    """
    token = NULL_TOKEN.replace("'", "''")
    parts = [f"COALESCE({alias}.{_q(k)}::text, '{token}')" for k in spec.key]
    if len(parts) == 1:
        return parts[0]
    return f"concat_ws(E'\\x1f', {', '.join(parts)})"


def _source_ids(src_conn, spec) -> set[str]:
    pk = sch.primary_key_columns(src_conn, spec.src_table) or tuple(spec.column_map)
    cols = ", ".join(_q(c) for c in pk)
    rows = src_conn.execute(f"SELECT {cols} FROM {_q(spec.src_table)}").fetchall()
    return {KEY_SEP.join(canonical_value(v) for v in row) for row in rows}


def missing_at_source(src_conn, dst_conn, spec, candidates: set[str] | None = None) -> set[str]:
    """Destination keys the ETL migrated whose every v2 source row is gone.

    ``candidates`` narrows the check to keys already known to be outside the current
    source scope (the reconciliation passes them); ``None`` checks every mapped key.
    """
    if candidates is not None and not candidates:
        return set()
    pairs = dst_conn.execute(
        "SELECT src_id, dst_id FROM etl_id_map WHERE entity = %s", (spec.entity,)
    ).fetchall()
    alive = _source_ids(src_conn, spec)
    src_conn.rollback()
    present: set[str] = set()
    mapped: set[str] = set()
    for src_id, dst_id in pairs:
        if candidates is not None and dst_id not in candidates:
            continue
        mapped.add(dst_id)
        if src_id in alive:
            present.add(dst_id)
    return mapped - present


def retired_keys(dst_conn, spec, keys: set[str]) -> set[str]:
    """Which of ``keys`` already carry the entity's retire value."""
    if not keys or not spec.retire:
        return set()
    column, value = spec.retire
    expr = dst_key_expr(spec)
    rows = dst_conn.execute(
        f"SELECT {expr} FROM {_q(spec.dst_table)} t "
        f"WHERE {expr} = ANY(%s) AND t.{_q(column)} = %s",
        (sorted(keys), value),
    ).fetchall()
    return {r[0] for r in rows}


def retire(dst_conn, spec, keys: set[str]) -> int:
    """Soft-retire ``keys`` (``UPDATE … SET <col> = <value>``). Returns rows changed."""
    if not keys or not spec.retire:
        return 0
    column, value = spec.retire
    expr = dst_key_expr(spec)
    cur = dst_conn.execute(
        f"UPDATE {_q(spec.dst_table)} t SET {_q(column)} = %s "
        f"WHERE {expr} = ANY(%s) AND t.{_q(column)} IS DISTINCT FROM %s",
        (value, sorted(keys), value),
    )
    return int(cur.rowcount or 0)


__all__ = ["dst_key_expr", "missing_at_source", "retire", "retired_keys"]
