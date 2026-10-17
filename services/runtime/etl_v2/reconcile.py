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
from services.runtime.etl_v2.engine import preflight, quote, source_select_sql
from services.runtime.etl_v2.metrics import ETL_MISMATCH
from services.runtime.etl_v2.translate import canonical_row, canonical_value, translate_row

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


def _dst_key_expr(spec) -> str:
    """SQL rendering the destination natural key the same way :func:`key_of` does."""
    parts = [f"t.{quote(k)}::text" for k in spec.key]
    if len(parts) == 1:
        return parts[0]
    return f"concat_ws(E'\\x1f', {', '.join(parts)})"


def _folds_keys(spec) -> bool:
    """True when a value translation can collapse two source rows onto one key."""
    return any(k in spec.value_maps for k in spec.key)


def expected_side(src_conn, dst_conn, spec, *, cutoff, now) -> tuple[int, int, int, str]:
    """Stream the full source scope through the real translation.

    Returns ``(source rows, distinct destination keys, folded keys, digest)``.

    Memory: O(1) for the 14 entities whose key cannot fold. For the two where the
    ADR-0062 tenant merge touches the key (``tenants``, ``user_domain_assignments``)
    a per-key digest is held so the fold applies last-writer-wins exactly as the
    upsert does — both are small tables by nature.
    """
    present, dst_cols, _vocabularies = preflight(src_conn, dst_conn, spec)
    sql = source_select_sql(
        spec, present, sch.primary_key_columns(src_conn, spec.src_table), watermark=None
    )
    columns = spec.dst_columns
    total = 0
    rows = 0
    keys = 0
    per_key: dict[str, int] | None = {} if _folds_keys(spec) else None

    with src_conn.cursor(name=f"etl_recon_{spec.entity}") as cur:
        cur.itersize = 500
        cur.execute(sql, {"cutoff": cutoff, "watermark": None})
        names = [d.name for d in cur.description or []]
        while True:
            chunk = cur.fetchmany(500)
            if not chunk:
                break
            for raw in chunk:
                translated = translate_row(
                    spec,
                    dict(zip(names, raw)),
                    present_src_columns=present,
                    dst_columns=dst_cols,
                    now=now,
                )
                rows += 1
                digest = row_digest(translated, columns)
                if per_key is None:
                    total += digest
                    keys += 1
                    continue
                key = key_of(translated, spec.key)
                previous = per_key.get(key)
                if previous is not None:
                    total -= previous
                per_key[key] = digest
                total += digest
    if per_key is not None:
        keys = len(per_key)
    return rows, keys, rows - keys, _render(total)


def actual_side(dst_conn, spec) -> tuple[int, str]:
    """Digest the destination rows this ETL claims to have migrated.

    Joined against ``DISTINCT dst_id`` so a folded key (two v2 rows → one v3 row) is
    counted once rather than once per source row.
    """
    columns = spec.dst_columns
    col_sql = ", ".join(f"t.{quote(c)}" for c in columns)
    sql = (
        f"SELECT {col_sql} FROM {quote(spec.dst_table)} t "
        f"JOIN (SELECT DISTINCT dst_id FROM etl_id_map WHERE entity = %s) m "
        f"  ON m.dst_id = {_dst_key_expr(spec)}"
    )
    total = 0
    rows = 0
    with dst_conn.cursor(name=f"etl_recon_dst_{spec.entity}") as cur:
        cur.itersize = 500
        cur.execute(sql, (spec.entity,))
        names = [d.name for d in cur.description or []]
        while True:
            chunk = cur.fetchmany(500)
            if not chunk:
                break
            for raw in chunk:
                rows += 1
                total += row_digest(dict(zip(names, raw)), columns)
    return rows, _render(total)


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
    out.src_rows, out.expected_keys, out.folded_keys, out.expected_digest = expected_side(
        src_conn, dst_conn, spec, cutoff=cutoff, now=now
    )
    if not compare_destination:
        out.compared = False
        return out
    out.dst_rows, out.actual_digest = actual_side(dst_conn, spec)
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
            f"{out.actual_digest[:16]}… over columns {list(spec.dst_columns)}"
        )
    return out


__all__ = [
    "EntityReconciliation",
    "actual_side",
    "expected_side",
    "key_of",
    "reconcile_entity",
    "row_digest",
]
