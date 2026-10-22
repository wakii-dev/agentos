"""Natural-key identity for entities with ``unique_keys`` (succession · rename · permutation).

Why (rules §13.3.6 — third failure in this region, analysis rewritten)
======================================================================
For an entity with ``unique_keys`` the NATURAL KEY is the identity; the v2 id is not
stable. v2 re-ingest hard-deletes child rows and re-creates them under new ids
(succession); v2 re-derivation reuses ids for different rows (permutation, incl.
cycles). The earlier rules assumed "the v2 id that owns the v3 row still exists ⇒ a
duplicate" — wrong for a permutation, where that owner now carries ANOTHER key.

The rule, per batch, applied by :func:`resolve_batch` (write and dry; never ``check``):

* a row's key is held by v3 row H (one shared query, :func:`ownership.natural_key_hits`);
  if H is already this row's mapping, nothing changes;
* H's other owners (``etl_id_map``) are classified on the SOURCE (read-only, batched):
  **vanished** ⇒ stale; **live with a different current key** ⇒ renamed, displaced;
  **live with the SAME current key** ⇒ a true duplicate ⇒ fail loud (dry run: collected);
* otherwise the row takes H (the map is re-pointed, stale/displaced ``src_id`` rows are
  removed in the entity's transaction); a displaced owner in the batch is re-resolved
  by its own key (cycles close because each row lands on the row holding its key);
  one with no holder gets a new id; a v3 row left with no owner becomes an ORPHAN
  (``IdMaps.orphan``: reported missing, retired by ``--retire-missing``);
* owners that took H earlier in THIS pass are fold partners (ho→frt tenant merge), not
  duplicates; a mapped row whose key is held by an UNOWNED v3 row is left to
  ``ownership.guard_batch`` (still fails loud).

Downstream references follow the updated map: referencing entities run later in the
same pass (``check_plan``) and, in an incremental pass, re-read in full when an entity
they reference was re-keyed (``job``).
"""
from __future__ import annotations

import datetime as _dt
from collections import deque

from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2.ownership import IdCollisionError, natural_key_hits
from services.runtime.etl_v2.translate import canonical_value

KEY_SEP = "\x1f"
#: Window lower bound for an owner lookup: the WHOLE table, never the run window.
_EPOCH = _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)
#: Source PK types compared natively (index-friendly); anything else compares as text.
_NATIVE_TYPES = frozenset({"bigint", "integer", "smallint", "text", "character varying",
                           "uuid"})


def _q(identifier: str) -> str:
    if '"' in identifier:
        raise ValueError(f"illegal identifier in plan: {identifier!r}")
    return f'"{identifier}"'


def _source_where(src_conn, spec) -> tuple[tuple[str, ...], str]:
    pk = sch.primary_key_columns(src_conn, spec.src_table) or tuple(spec.column_map)
    data_type = sch.table_columns(src_conn, spec.src_table)[pk[0]].data_type
    if len(pk) == 1 and data_type in _NATIVE_TYPES:
        return pk, f"{_q(pk[0])} = ANY(CAST(%(ids)s AS {data_type}[]))"
    return pk, (f"concat_ws(E'\\x1f', {', '.join(f'{_q(c)}::text' for c in pk)}) "
                f"= ANY(%(ids)s)")


def _live(src_ids: set[str]) -> set[str]:
    from services.runtime.etl_v2.idmap import ORPHAN_PREFIX

    return {s for s in src_ids if not s.startswith(ORPHAN_PREFIX)}  # orphans never live


def alive_at_source(src_conn, spec, src_ids: set[str]) -> set[str]:
    """Which of ``src_ids`` (``etl_id_map.src_id`` form) still exist in the WHOLE
    v2 table — one query, never row by row, never windowed."""
    src_ids = _live(src_ids)
    if not src_ids:
        return set()
    pk, where = _source_where(src_conn, spec)
    cols = ", ".join(_q(c) for c in pk)
    rows = src_conn.execute(f"SELECT {cols} FROM {_q(spec.src_table)} WHERE {where}",
                            {"ids": sorted(src_ids)}).fetchall()
    return {KEY_SEP.join(canonical_value(v) for v in row) for row in rows} & src_ids


def current_holders(maps, spec, dst_cols, src_ids: set[str], key) -> dict[str, str | None]:
    """v2 id → the v3 row its CURRENT v2 natural key names (``None``: no v3 row).

    The owner's source row goes through the writer's own translation + key-reference
    rewrite and the shared natural-key query — one rendering of "same key"."""
    from services.runtime.etl_v2.engine import preflight, source_select_sql

    src_ids = _live(src_ids)
    if not src_ids:
        return {}
    present, _cols, _ = preflight(maps.src_conn, maps.conn, spec)
    pk, _where = _source_where(maps.src_conn, spec)
    inner = source_select_sql(spec, present, pk, watermark=None)
    ident = " || E'\\x1f' || ".join(f"COALESCE(q.{_q(c)}::text, '')" for c in pk)
    cur = maps.src_conn.execute(f"SELECT * FROM ({inner}) q WHERE {ident} = ANY(%(ids)s)",
                                {"ids": sorted(src_ids), "cutoff": _EPOCH, "watermark": None})
    names = [d.name for d in cur.description or []]
    from services.runtime.etl_v2.translate import translate_row

    srcs, rows = [], []
    for raw in cur.fetchall():
        record = dict(zip(names, raw))
        srcs.append(KEY_SEP.join(canonical_value(record.get(c)) for c in pk))
        row = translate_row(spec, record, present_src_columns=present, dst_columns=dst_cols)
        for column in key:
            target = spec.id_refs.get(column)
            if target and row.get(column) is not None:
                mapped = maps.lookup(target, canonical_value(row[column]))
                row[column] = maps._typed(maps.specs[target], mapped) if mapped else None
        rows.append(row)
    hits = natural_key_hits(maps.conn, spec, dst_cols, rows, key) if rows else {}
    return {src: hits.get(i) for i, src in enumerate(srcs)}


def resolve_batch(maps, spec, dst_cols, rows: list[dict], srcs: list[str],
                  seen: dict, ukey) -> tuple[dict[str, str | None], dict[str, str]]:
    """``(final v3 id per src — None ⇒ new id, outcome per src)``.

    Outcomes: ``adopted`` · ``succeeded`` (took a row from vanished owners) ·
    ``rekeyed`` (a live v2 id changed v3 row, or took one from a renamed owner)."""
    entity = spec.entity
    prev = {s: maps.lookup(entity, s) for s in srcs}
    assign: dict[str, str | None] = dict(prev)
    outcome: dict[str, str] = {}
    index = {s: i for i, s in enumerate(srcs)}
    hit: dict[str, str | None] = {s: None for s in srcs}
    fold: set[str] = set()
    for key in spec.unique_keys:
        found = natural_key_hits(maps.conn, spec, dst_cols, rows, key)
        for i, s in enumerate(srcs):
            dst = seen.get(ukey(key, rows[i]))
            if dst is not None:
                fold.add(s)
            dst = dst or found.get(i)
            if dst is None:
                continue
            if hit[s] is not None and hit[s] != dst:
                maps.collision(IdCollisionError(
                    f"{entity}: v2 id {s} matches v3 row {hit[s]} on one natural key and "
                    f"v3 row {dst} on another ({list(spec.unique_keys)}). Decide which v3 "
                    f"row it is and retire the other before re-running."))
                continue
            hit[s] = dst
    claimed: dict[str, set[str]] = {}
    queue = deque(srcs)
    while queue:
        s = queue.popleft()
        h = hit[s]
        if h is None or assign[s] == h:
            continue
        partner = s in fold or bool(claimed.get(h))
        others = maps.owners(entity).get(h, set()) - {s} - claimed.get(h, set())
        if partner or not others:
            if not partner and prev[s] is not None:
                continue  # held by an UNOWNED v3 row: guard_batch fails loud
            _take(maps, spec, s, h, assign, claimed)
            outcome.setdefault(s, "adopted" if prev[s] is None else "rekeyed")
            continue
        live = _live(others)
        if maps.src_conn is not None:
            live &= alive_at_source(maps.src_conn, spec, others)
        dup = sorted(o for o in live
                     if maps.src_conn is None or _same_key(maps, spec, dst_cols, o, h, hit))
        if dup:
            maps.collision(IdCollisionError(
                f"{entity}: v2 id {s} has the natural key {list(spec.unique_keys)} of v3 "
                f"row {h}, which v2 id(s) {dup[:5]} still exist in v2 WITH THE SAME key "
                f"(a true duplicate). Resolve it in v2 (or retire the v3 row) and re-run."))
            continue
        maps.forget(entity, others)
        for o in live & set(index):
            assign[o] = None
            outcome[o] = "rekeyed"
            queue.append(o)
        _take(maps, spec, s, h, assign, claimed)
        # a live v2 id that changes v3 row is a re-key; a NEW id taking a row only from
        # vanished owners is a succession
        outcome[s] = "rekeyed" if (live or prev[s] is not None) else "succeeded"
    return assign, outcome


def _same_key(maps, spec, dst_cols, owner: str, h: str, hit) -> bool:
    """Does live v2 row ``owner`` STILL name v3 row ``h`` by its current natural key?"""
    if owner in hit:  # in this batch: its key was resolved with the batch
        return hit[owner] == h
    return any(current_holders(maps, spec, dst_cols, {owner}, key).get(owner) == h
               for key in spec.unique_keys)


def _take(maps, spec, s: str, h: str, assign, claimed) -> None:
    """``s`` takes v3 row ``h``; the row it leaves becomes an orphan if nobody holds it."""
    old = assign[s]
    assign[s] = h
    maps._put(spec.entity, s, h)
    claimed.setdefault(h, set()).add(s)
    if old is not None and old != h and not maps.owners(spec.entity).get(old) \
            and not claimed.get(old):
        maps.orphan(spec.entity, old)


__all__ = ["alive_at_source", "current_holders", "resolve_batch"]
