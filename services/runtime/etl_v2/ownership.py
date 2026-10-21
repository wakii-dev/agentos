"""Natural-key guard: never let a migrated row collide with another v3 row's key.

Since T-9b the ``kb_*`` ids are no longer carried verbatim — they go through
``etl_id_map`` (:mod:`services.runtime.etl_v2.idmap`), so a v2 id can no longer land
on a row v3 created itself. What remains is the NATURAL key: v3 enforces UNIQUE
constraints other than the id (``kb_category (tenant_id, slug)``, ``kb_faq_variant
(faq_id, text)`` …). A first-sight row with the same natural key is adopted by the
id map; this guard catches the case adoption cannot settle — a row already mapped to
v3 row X whose natural key is now held by another v3 row Y (created natively after
the earlier pass). The database would raise an opaque ``UniqueViolation`` mid-batch;
this names the entity, the ids and the fix.

Only ids and counts are printed — never row contents.
"""
from __future__ import annotations

from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.translate import canonical_value

#: Ids listed in one message before it is truncated (the count is always exact).
_SHOW = 20


class IdCollisionError(EtlError):
    """A migrated row's id or natural key is already used by another v3 row."""


def _q(identifier: str) -> str:
    if '"' in identifier:
        raise ValueError(f"illegal identifier in plan: {identifier!r}")
    return f'"{identifier}"'


def key_match_sql(spec, key: tuple[str, ...], *, values: str = "v", table: str = "t") -> str:
    """``t.<col> IS NOT DISTINCT FROM v._c<i>`` for each key column, ONE rendering.

    A key column listed in ``spec.unique_match`` is compared through the declared
    expression instead (``kb_entity`` is unique on the GENERATED ``name_folded``, so
    the incoming ``canonical_name`` is folded with the migration's own expression).
    Shared by this guard and by id-map adoption so both agree on "same natural key".
    """
    parts = []
    for i, column in enumerate(key):
        incoming = f"{values}._c{i}"
        if column in spec.unique_match:
            dst_column, template = spec.unique_match[column]
            parts.append(f"{table}.{_q(dst_column)} IS NOT DISTINCT FROM "
                         f"{template.format(v=incoming)}")
        else:
            parts.append(f"{table}.{_q(column)} IS NOT DISTINCT FROM {incoming}")
    return " AND ".join(parts)


def natural_key_hits(conn, spec, dst_cols, rows: list[dict], key: tuple[str, ...]
                     ) -> dict[int, str]:
    """Row index → the v3 id (text) holding that row's ``key``, ONE query per batch.
    Shared by id-map adoption and relocation so both agree on "same natural key"."""
    pk = spec.remap_column
    types = [dst_cols[c].data_type for c in key]
    one = "(" + ", ".join(["CAST(%s AS bigint)"]
                          + [f"CAST(%s AS {t})" for t in types]) + ")"
    params: list[object] = []
    for i, row in enumerate(rows):
        params.append(i)
        params.extend(row.get(c) for c in key)
    names = ", ".join(["_i", *(f"_c{j}" for j in range(len(key)))])
    found = conn.execute(
        f"SELECT v._i, t.{_q(pk)}::text FROM (VALUES {', '.join([one] * len(rows))}) "
        f"AS v({names}) JOIN {_q(spec.dst_table)} t ON {key_match_sql(spec, key)}",
        params).fetchall()
    return {int(i): dst for i, dst in found}


def _fail(spec, what: str, ids: list[str], fix: str) -> None:
    shown = ", ".join(ids[:_SHOW]) + (" …" if len(ids) > _SHOW else "")
    raise IdCollisionError(
        f"{spec.entity}: {len(ids)} incoming row(s) {what} in {spec.dst_table} "
        f"(v3 id(s): {shown}). {fix}"
    )


def guard_batch(spec, dst_conn, dst_cols, rows: list[dict[str, object]]) -> None:
    """Raise when a natural key of the batch is held by a v3 row with another id."""
    if not spec.remap_column or not rows:
        return
    for key in spec.unique_keys:
        _guard_unique(spec, dst_conn, dst_cols, rows, key)


def _guard_unique(spec, dst_conn, dst_cols, rows, key: tuple[str, ...]) -> None:
    pk = spec.remap_column
    types = [dst_cols[c].data_type for c in (pk, *key)]
    one = "(" + ", ".join(f"CAST(%s AS {t})" for t in types) + ")"
    params: list[object] = []
    for row in rows:
        params.append(row.get(pk))
        params.extend(row.get(c) for c in key)
    names = ", ".join(["_pk", *(f"_c{i}" for i in range(len(key)))])
    sql = (
        f"SELECT DISTINCT v._pk FROM (VALUES {', '.join([one] * len(rows))}) AS v({names}) "
        f"JOIN {_q(spec.dst_table)} t ON {key_match_sql(spec, key)} "
        f"WHERE t.{_q(pk)} <> v._pk"
    )
    clashes = sorted(
        (canonical_value(r[0]) for r in dst_conn.execute(sql, params).fetchall()),
        key=lambda v: (len(v), v),
    )
    if clashes:
        _fail(
            spec, f"share their {list(key)} with a v3 row that has a different id",
            clashes,
            "The database would refuse them as a duplicate. Decide which row survives "
            "and retire the other before re-running; the ETL will not merge them.",
        )


__all__ = ["IdCollisionError", "guard_batch", "key_match_sql", "natural_key_hits"]
