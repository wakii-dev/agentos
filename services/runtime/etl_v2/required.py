"""Rows v3 refuses without a value v2 may not hold — skipped and counted, never invented.

Why (kb-doc-faq-lifecycle v2, D-17 / R-25)
==========================================
v3 requires ``kb_category.owner_department_slug`` (CHECK
``kb_category_owner_department_chk``); v2 has the column but it may be NULL, and an
older v2 may not have it at all. B decided there is no KB data migration (the KB is
wiped and re-uploaded), so the ETL must neither invent a department nor die on a raw
CHECK violation. The generic rule, declared per entity by ``EntitySpec.required``:

* a source row whose required column is NULL / blank — or whose v2 table lacks the
  column — is marked with the ONE skip marker (``ref_resolve.DANGLING``), so the writer,
  the reconciliation and the verifier skip it alike (they all go through
  ``idmap.resolve_rows``), and it is counted under ``"<column> (required)"``;
* a row whose reference names such a row, directly or through a chain of references
  (a document of a skipped category, the sections / FAQs of that document …), is
  skipped the same way and counted under the referring column.

Existence is asked of the read-only SOURCE, stateless and batched per target entity,
so an incremental pass or the check-mode maps of the reconciliation reach the same
answer as the full write pass (no "who was skipped earlier" bookkeeping to go stale).
The required value is judged on the raw v2 value (no plan value map touches these
columns).
"""
from __future__ import annotations

from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2.ref_resolve import DANGLING
from services.runtime.etl_v2.succession import KEY_SEP, _q, _source_where
from services.runtime.etl_v2.translate import canonical_value

#: Suffix of the report key for a row skipped for its OWN missing value.
OWN_SUFFIX = " (required)"


def _blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def mark_required(spec, rows: list[dict], stats) -> None:
    """Mark (and count) the translated rows of ``spec`` lacking a required value."""
    if not spec.required:
        return
    for row in rows:
        if row.get(DANGLING):
            continue
        missing = [c for c in spec.required if _blank(row.get(c))]
        if missing:
            row[DANGLING] = True
            key = missing[0] + OWN_SUFFIX
            stats.excluded[key] = stats.excluded.get(key, 0) + 1


def affected_entities(specs: dict) -> frozenset[str]:
    """Entities that can be skipped by a requirement: own ``required`` or a plain
    reference (other than to itself) to such an entity — fixed point over the plan."""
    out = {name for name, spec in specs.items() if spec.required}
    grew = True
    while grew:
        grew = False
        for name, spec in specs.items():
            if name not in out and any(t in out for t in spec.id_refs.values() if t != name):
                out.add(name)
                grew = True
    return frozenset(out)


def _src_column(spec, dst: str) -> str | None:
    for mapping in (spec.column_map, spec.optional_column_map):
        for src, target in mapping.items():
            if target == dst:
                return src
    return None


def excluded_at_source(src_conn, specs: dict, entity: str, ids: set[str],
                       affected: frozenset[str] | None = None) -> set[str]:
    """Which of ``ids`` (canonical v2 ids of ``entity``) a requirement skips."""
    affected = affected_entities(specs) if affected is None else affected
    spec = specs.get(entity)
    if not ids or spec is None or entity not in affected:
        return set()
    present = sch.table_columns(src_conn, spec.src_table)
    need = [_src_column(spec, c) for c in spec.required]
    absent = any(c is None or c not in present for c in need)
    refs = {src: target for dst, target in spec.id_refs.items()
            if target != entity and target in affected
            and (src := _src_column(spec, dst)) is not None and src in present}
    pk, where = _source_where(src_conn, spec)
    cols = list(dict.fromkeys([*pk, *(c for c in need if c and c in present), *refs]))
    rows = src_conn.execute(
        f"SELECT {', '.join(_q(c) for c in cols)} FROM {_q(spec.src_table)} WHERE {where}",
        {"ids": sorted(ids)}).fetchall()
    out: set[str] = set()
    pending: list[tuple[str, dict[str, str]]] = []
    for raw in rows:
        row = dict(zip(cols, raw))
        ident = KEY_SEP.join(canonical_value(row[c]) for c in pk)
        if absent or any(_blank(row.get(c)) for c in need):
            out.add(ident)
            continue
        parents = {target: canonical_value(row[src]) for src, target in refs.items()
                   if row.get(src) is not None}
        if parents:
            pending.append((ident, parents))
    for target in {t for _, parents in pending for t in parents}:
        wanted = {parents[target] for _, parents in pending if target in parents}
        cut = excluded_at_source(src_conn, specs, target, wanted, affected)
        out |= {ident for ident, parents in pending if parents.get(target) in cut}
    return out & set(ids)


__all__ = ["OWN_SUFFIX", "affected_entities", "excluded_at_source", "mark_required"]
