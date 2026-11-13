"""Reconciliation: row counts + content checksums, source ↔ destination.

ADR-0069 §4.2 makes this mandatory and makes a mismatch fatal ("lệch ⇒ fail-loud",
never "continue and warn"). :func:`reconcile_entity` is therefore the only thing that
decides whether a pass may be certified, and :mod:`services.runtime.etl_v2.job`
turns any mismatch into a non-zero exit.

How the comparison is scoped
============================
The destination side is restricted to the keys this ETL actually migrated, via
``etl_id_map`` — not to the whole table. That matters because v3 is a live system:
T-23 seeds a tenant, users create workflows after their department cuts over, and a
whole-table count would then "mismatch" for entirely healthy reasons. Scoping by the
id map asks the only question with a single right answer: *of the rows this ETL
claims to have moved, is every one present and byte-identical to what it intended?*

Why the digest is order-independent
-----------------------------------
The destination cannot be streamed in source order (``org_units.id`` is a hash of the
source slug, so the two orders genuinely differ). The digest is therefore the sum of
per-row SHA-256 values modulo 2²⁵⁶ — a set hash. Addition, not XOR: XOR cancels on a
duplicated pair, which is exactly one of the failures this is meant to catch.

Scope is always the FULL window, never the watermark delta: a short final pass must
still verify everything earlier passes claimed, or one bad pass becomes permanent
silent loss.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
from dataclasses import dataclass, field

from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2 import workflow_scope
from services.runtime.etl_v2.engine import preflight, quote, source_select_sql
from services.runtime.etl_v2.idmap import IdMaps, resolve_rows
from services.runtime.etl_v2.ref_resolve import live_rows
from services.runtime.etl_v2.vectors import compared_columns
from services.runtime.etl_v2.metrics import ETL_MISMATCH
from services.runtime.etl_v2.retire import dst_key_expr, missing_at_source, retired_keys
from services.runtime.etl_v2.translate import canonical_row, canonical_value, translate_row
from services.runtime.etl_v2.value_map_check import reconciled_columns

_MOD = 1 << 256
KEY_SEP = "\x1f"


@dataclass
class EntityReconciliation:
    """Verdict for one entity. ``ok`` false ⇒ the cutover is blocked."""

    entity: str
    group: str
    src_table: str
    dst_table: str
    src_rows: int = 0
    expected_keys: int = 0
    dst_rows: int = 0
    expected_digest: str = ""
    actual_digest: str = ""
    folded_keys: int = 0
    #: Migrated rows outside today's source scope: still in v2 but out of the window,
    #: retired (soft-deleted) after v2 lost them, or missing and NOT retired (blocker).
    out_of_window: int = 0
    retired: int = 0
    missing_at_source: int = 0
    #: source rows not expected in v3: a non-nullable reference names a row gone from v2.
    dangling_in_source: int = 0
    compared: bool = True
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def as_dict(self) -> dict[str, object]:
        return {
            "entity": self.entity,
            "group": self.group,
            "source_table": self.src_table,
            "destination_table": self.dst_table,
            "source_rows": self.src_rows,
            "expected_keys": self.expected_keys,
            "destination_rows": self.dst_rows,
            "expected_checksum": self.expected_digest,
            "actual_checksum": self.actual_digest,
            "folded_keys": self.folded_keys,
            "out_of_window": self.out_of_window,
            "retired": self.retired,
            "missing_at_source": self.missing_at_source,
            "dangling_in_source": self.dangling_in_source,
            "compared": self.compared,
            "ok": self.ok,
            "problems": list(self.problems),
        }


def row_digest(row, columns: tuple[str, ...]) -> int:
    """SHA-256 of one canonical row, as an int for set-hash accumulation."""
    line = canonical_row(row, columns)
    return int(hashlib.sha256(line.encode("utf-8")).hexdigest(), 16)


def _render(total: int) -> str:
    return format(total % _MOD, "064x")


def key_of(row, key: tuple[str, ...]) -> str:
    """Composite key as one string — the ``etl_id_map.dst_id`` representation."""
    return KEY_SEP.join(canonical_value(row.get(k)) for k in key)


def _folds_keys(spec) -> bool:
    """True when two source rows can land on one destination key: a value
    translation on the key, or natural-key adoption through the id map (T-9b)."""
    return any(k in spec.value_maps for k in spec.key) or bool(
        spec.remap_column and spec.unique_keys)


def check_maps(dst_conn, src_conn=None) -> IdMaps:
    """Read-only id map for verification: an unmapped id gets a value that can
    never match, so a row that should have moved and did not is a mismatch. With
    ``src_conn`` a row whose parent is gone from v2 is skipped exactly as the writer
    skips it (``ref_resolve.DANGLING``)."""
    from services.runtime.etl_v2.plan import PLAN

    return IdMaps(dst_conn, mode="check", specs=PLAN, src_conn=src_conn)


def expected_side(
    src_conn, dst_conn, spec, *, cutoff, now
) -> tuple[int, int, int, str, set[str], int]:
    """Stream the full source scope through the real translation.

    Returns ``(source rows, distinct destination keys, folded keys, digest, keys,
    rows skipped as dangling in source)``.

    Memory: O(1) for the 14 entities whose key cannot fold. For the two where the
    ADR-0062 tenant merge touches the key (``tenants``, ``user_domain_assignments``)
    a per-key digest is held so the fold applies last-writer-wins exactly as the
    upsert does — both are small tables by nature.
    """
    present, dst_cols, _vocabularies = preflight(src_conn, dst_conn, spec)
    sql = source_select_sql(
        spec, present, sch.primary_key_columns(src_conn, spec.src_table), watermark=None
    )
    columns = compared_columns(spec)
    maps = check_maps(dst_conn, src_conn)
    references = sch.foreign_keys(dst_conn, spec.dst_table)
    total = 0
    rows = 0
    keys = 0
    per_key: dict[str, int] | None = {} if _folds_keys(spec) else None
    seen_keys: set[str] = set()
    dangling = 0

    with src_conn.cursor(name=f"etl_recon_{spec.entity}") as cur:
        cur.itersize = 500
        cur.execute(sql, {"cutoff": cutoff, "watermark": None, **workflow_scope.params_for(spec)})
        names = [d.name for d in cur.description or []]
        while True:
            chunk = cur.fetchmany(500)
            if not chunk:
                break
            batch = [
                translate_row(spec, dict(zip(names, raw)), present_src_columns=present,
                              dst_columns=dst_cols, now=now)
                for raw in chunk
            ]
            # The SAME id rewrite the writer applied (one translation, two consumers).
            stats = resolve_rows(spec, batch, maps, dst_cols=dst_cols,
                                 references=references)
            dangling += sum(stats.dangling.values())
            for translated in live_rows(batch):
                rows += 1
                digest = row_digest(translated, columns)
                key = key_of(translated, spec.key)
                seen_keys.add(key)
                if per_key is None:
                    total += digest
                    keys += 1
                    continue
                previous = per_key.get(key)
                if previous is not None:
                    total -= previous
                per_key[key] = digest
                total += digest
    if per_key is not None:
        keys = len(per_key)
    return rows, keys, rows - keys, _render(total), seen_keys, dangling


def actual_side(dst_conn, spec, in_scope: set[str] | None = None) -> tuple[int, str, set[str]]:
    """Digest the destination rows this ETL claims to have migrated.

    Joined against ``DISTINCT dst_id`` so a folded key (two v2 rows → one v3 row) is
    counted once rather than once per source row. With ``in_scope`` (the keys the
    source side produced today) only those rows are digested; the other migrated keys
    are returned for classification (left the window / retired / missing at source)
    instead of failing the count — a shift or chat row aging out of the 90-day window
    between two passes is not data loss.
    """
    columns = compared_columns(spec)
    col_sql = ", ".join(f"t.{quote(c)}" for c in columns)
    sql = (
        f"SELECT {col_sql} FROM {quote(spec.dst_table)} t "
        f"JOIN (SELECT DISTINCT dst_id FROM etl_id_map WHERE entity = %s) m "
        f"  ON m.dst_id = {dst_key_expr(spec)}"
    )
    total = 0
    rows = 0
    outside: set[str] = set()
    with dst_conn.cursor(name=f"etl_recon_dst_{spec.entity}") as cur:
        cur.itersize = 500
        cur.execute(sql, (spec.entity,))
        names = [d.name for d in cur.description or []]
        while True:
            chunk = cur.fetchmany(500)
            if not chunk:
                break
            for raw in chunk:
                row = dict(zip(names, raw))
                if in_scope is not None and key_of(row, spec.key) not in in_scope:
                    outside.add(key_of(row, spec.key))
                    continue
                rows += 1
                total += row_digest(row, columns)
    return rows, _render(total), outside


def reconcile_entity(
    src_conn,
    dst_conn,
    spec,
    *,
    cutoff: _dt.datetime,
    now: _dt.datetime,
    compare_destination: bool = True,
) -> EntityReconciliation:
    """Compare one entity. ``compare_destination=False`` for a dry run."""
    out = EntityReconciliation(
        entity=spec.entity,
        group=spec.group,
        src_table=spec.src_table,
        dst_table=spec.dst_table,
    )
    (out.src_rows, out.expected_keys, out.folded_keys, out.expected_digest,
     in_scope, out.dangling_in_source) = expected_side(src_conn, dst_conn, spec,
                                                        cutoff=cutoff, now=now)
    if not compare_destination:
        out.compared = False
        return out
    out.dst_rows, out.actual_digest, outside = actual_side(dst_conn, spec, in_scope)
    _classify_outside(src_conn, dst_conn, spec, outside, out)
    if out.dst_rows != out.expected_keys:
        ETL_MISMATCH.labels(spec.entity, "row_count").inc()
        out.problems.append(
            f"row count: expected {out.expected_keys} destination row(s) "
            f"(from {out.src_rows} source row(s)"
            + (f", {out.folded_keys} folded by the tenant merge" if out.folded_keys else "")
            + f") but {spec.dst_table} holds {out.dst_rows} of them"
        )
    if out.actual_digest != out.expected_digest:
        ETL_MISMATCH.labels(spec.entity, "checksum").inc()
        out.problems.append(
            f"checksum: expected {out.expected_digest[:16]}… but destination hashes "
            f"{out.actual_digest[:16]}… over columns {list(compared_columns(spec))}"
        )
    for problem in status_distribution(src_conn, dst_conn, spec):
        ETL_MISMATCH.labels(spec.entity, "distribution").inc()
        out.problems.append(problem)
    return out


def _tally(counts: dict[str, dict[str, int]], column: str, value) -> None:
    bucket = counts.setdefault(column, {})
    bucket[str(value)] = bucket.get(str(value), 0) + 1


def status_distribution(src_conn, dst_conn, spec) -> list[str]:
    """Per-value counts of each registered vocabulary column, v2 RAW vs v3 (R-8).

    The checksum cannot see a translation that folds one legal state into another:
    the expected side runs the same ``value_maps`` the writer ran, so both digests
    agree on the wrong value. This compares the UNtranslated v2 value with what v3
    holds, over the rows this ETL migrated (joined by ``etl_id_map.src_id``), so
    ``ocr_review → processing`` reads as "ocr_review: v2 14 / v3 0". Columns come
    from ``value_map_check.VOCABULARIES`` (data); an unregistered entity costs nothing.
    """
    columns = reconciled_columns(spec)
    by_dst = {d: s for s, d in {**spec.column_map, **spec.optional_column_map}.items()}
    present = set(sch.table_columns(src_conn, spec.src_table))
    columns = tuple(c for c in columns if by_dst.get(c) in present)
    if not columns:
        return []
    pk = sch.primary_key_columns(src_conn, spec.src_table) or tuple(spec.column_map)
    dst_sql = (
        f"SELECT m.src_id, {', '.join(f't.{quote(c)}' for c in columns)} "
        f"FROM {quote(spec.dst_table)} t JOIN etl_id_map m "
        f"  ON m.entity = %s AND m.dst_id = {dst_key_expr(spec)}"
    )
    migrated = {r[0]: r[1:] for r in dst_conn.execute(dst_sql, (spec.entity,)).fetchall()}
    src_sql = (
        f"SELECT {', '.join(quote(c) for c in pk)}, "
        f"{', '.join(quote(by_dst[c]) for c in columns)} FROM {quote(spec.src_table)}"
    )
    v2: dict[str, dict[str, int]] = {}
    v3: dict[str, dict[str, int]] = {}
    for raw in src_conn.execute(src_sql).fetchall():
        src_id = KEY_SEP.join(canonical_value(v) for v in raw[: len(pk)])
        if src_id not in migrated:
            continue
        for i, column in enumerate(columns):
            _tally(v2, column, raw[len(pk) + i])
            _tally(v3, column, migrated[src_id][i])
    problems = []
    for column in columns:
        left, right = v2.get(column, {}), v3.get(column, {})
        if left != right:
            diff = {v: (left.get(v, 0), right.get(v, 0))
                    for v in sorted(set(left) | set(right)) if left.get(v) != right.get(v)}
            problems.append(
                f"{spec.dst_table}.{column} distribution differs from v2 over the "
                f"migrated rows — value: (v2, v3) {diff}. A value_map folds a state "
                f"v3 has, or v3 rows changed after the pass (spec kb-faq-admin-restore R-8)"
            )
    return problems


def _classify_outside(src_conn, dst_conn, spec, outside: set[str], out) -> None:
    """Split migrated-but-out-of-scope rows; unretired vanished rows block (OQ-10)."""
    if not outside:
        return
    gone = missing_at_source(src_conn, dst_conn, spec, outside)
    done = retired_keys(dst_conn, spec, gone)
    out.out_of_window = len(outside - gone)
    out.retired = len(done)
    out.missing_at_source = len(gone - done)
    if out.missing_at_source:
        ETL_MISMATCH.labels(spec.entity, "missing_at_source").inc()
        how = (
            f"re-run with --retire-missing to set {spec.retire[0]}='{spec.retire[1]}'"
            if spec.retire else
            f"{spec.dst_table} has no soft-delete column — resolve by hand (runbook)"
        )
        out.problems.append(
            f"{out.missing_at_source} migrated row(s) no longer exist in v2 and are "
            f"still live in v3: {how}"
        )


__all__ = [
    "EntityReconciliation",
    "actual_side",
    "check_maps",
    "compared_columns",
    "expected_side",
    "key_of",
    "reconcile_entity",
    "row_digest",
    "status_distribution",
]
