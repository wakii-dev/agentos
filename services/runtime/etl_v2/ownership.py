"""Id-ownership guard: never let a carried v2 id overwrite a row v3 created itself.

Why this exists (R-25/R-29, found while reading the v3 local data)
===================================================================
The ``kb_*`` tables carry v2 ids verbatim (``serial_pk``) because other rows point at
them. v3 kept creating rows after the first ETL pass (FAQs, intent examples, seeded
categories/approval stages), and v2 kept creating rows too — so the same id can now
mean two different things. The upsert is ``ON CONFLICT (id) DO UPDATE``: without this
guard it would silently REPLACE the v3 row with the v2 one (silent-wrong, rules §0).

The rule, per row of a ``serial_pk`` entity:

* the destination has no row with that id → insert (normal);
* the row exists and ``etl_id_map`` says the ETL wrote it → update (normal re-run);
* the row exists, the ETL did not write it, and it agrees with the incoming row on
  every declared ``unique_keys`` tuple → it is the SAME thing (a v3 migration seeded
  ``kb_category`` id 1 ``human-resources`` exactly as v2 did) → adopt it;
* anything else → :class:`IdCollisionError`, naming the entity, the ids and the fix.

Independently, a ``unique_keys`` tuple held by a destination row with a DIFFERENT id
is refused here too: the database would raise an opaque ``UniqueViolation`` mid-batch.

Only ids and counts are printed — never row contents.
"""
from __future__ import annotations

from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.translate import canonical_value

#: Ids listed in one message before it is truncated (the count is always exact).
_SHOW = 20


class IdCollisionError(EtlError):
    """A carried v2 id or natural key is already used by a row the ETL did not write."""


def _q(identifier: str) -> str:
    if '"' in identifier:
        raise ValueError(f"illegal identifier in plan: {identifier!r}")
    return f'"{identifier}"'


def _owned(dst_conn, entity: str, ids: list[str]) -> set[str]:
    present = dst_conn.execute("SELECT to_regclass('etl_id_map') IS NOT NULL").fetchone()[0]
    if not present or not ids:
        return set()
    rows = dst_conn.execute(
        "SELECT dst_id FROM etl_id_map WHERE entity = %s AND dst_id = ANY(%s)",
        (entity, ids),
    ).fetchall()
    return {r[0] for r in rows}


def _same(existing: dict, incoming: dict, columns: tuple[str, ...]) -> bool:
    return all(
        canonical_value(existing.get(c)) == canonical_value(incoming.get(c)) for c in columns
    )


def _fail(spec, what: str, ids: list[str], fix: str) -> None:
    shown = ", ".join(ids[:_SHOW]) + (" …" if len(ids) > _SHOW else "")
    raise IdCollisionError(
        f"{spec.entity}: {len(ids)} incoming row(s) {what} in {spec.dst_table} "
        f"(v2 id(s): {shown}). {fix}"
    )


def guard_batch(spec, dst_conn, dst_cols, rows: list[dict[str, object]]) -> int:
    """Raise on an id or natural-key collision with a row the ETL does not own.

    Returns the number of v3 rows adopted as "the same thing" (seed rows).
    """
    if not spec.serial_pk or not rows:
        return 0
    pk = spec.serial_pk
    unique_cols = tuple(dict.fromkeys(c for key in spec.unique_keys for c in key))
    by_id = {canonical_value(r.get(pk)): r for r in rows}
    select = ", ".join(_q(c) for c in (pk, *unique_cols))
    existing = {
        canonical_value(r[0]): dict(zip((pk, *unique_cols), r))
        for r in dst_conn.execute(
            f"SELECT {select} FROM {_q(spec.dst_table)} WHERE {_q(pk)} = ANY(%s)",
            ([r.get(pk) for r in rows],),
        ).fetchall()
    }
    owned = _owned(dst_conn, spec.entity, list(existing))
    foreign = [i for i in existing if i not in owned]
    adopted = [
        i for i in foreign
        if spec.unique_keys
        and all(_same(existing[i], by_id[i], key) for key in spec.unique_keys)
    ]
    clashing = sorted(set(foreign) - set(adopted), key=lambda v: (len(v), v))
    if clashing:
        _fail(
            spec, "carry an id that a row v3 created itself already uses", clashing,
            "Writing them would overwrite that v3 row. Move the v3 row to a new id (or "
            "retire it) and re-run; see docs/runbook/etl-v2-to-v3.md §Id collisions.",
        )
    for key in spec.unique_keys:
        _guard_unique(spec, dst_conn, dst_cols, rows, key)
    return len(adopted)


def _guard_unique(spec, dst_conn, dst_cols, rows, key: tuple[str, ...]) -> None:
    """A destination row with the same natural key but another id ⇒ fail loud."""
    pk = spec.serial_pk
    types = [dst_cols[c].data_type for c in (pk, *key)]
    one = "(" + ", ".join(f"CAST(%s AS {t})" for t in types) + ")"
    params: list[object] = []
    for row in rows:
        params.append(row.get(pk))
        params.extend(row.get(c) for c in key)
    names = ", ".join(["_pk", *(f"_c{i}" for i in range(len(key)))])
    match = " AND ".join(
        f"t.{_q(c)} IS NOT DISTINCT FROM v._c{i}" for i, c in enumerate(key)
    )
    sql = (
        f"SELECT DISTINCT v._pk FROM (VALUES {', '.join([one] * len(rows))}) AS v({names}) "
        f"JOIN {_q(spec.dst_table)} t ON {match} WHERE t.{_q(pk)} <> v._pk"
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


__all__ = ["IdCollisionError", "guard_batch"]
