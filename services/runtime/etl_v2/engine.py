"""The one engine that moves every entity. Idempotent by construction.

Idempotency is not bookkeeping
==============================
Re-running is safe because of three properties, not because the job remembers what
it did:

1. **Upsert on the natural key.** Every destination row is addressed by a key the
   source already determines (``ON CONFLICT`` on a real unique index — verified per
   entity, see ``plan``), so a second pass addresses the same row.
2. **Pure derivation.** Where v3 has an id v2 lacks, it is ``sha1`` of the source key
   (``DerivedId``), so pass two derives the same id.
3. **No-op on unchanged rows.** ``DO UPDATE … WHERE (row) IS DISTINCT FROM
   (EXCLUDED row)`` means an unchanged row is not written at all. That matters beyond
   efficiency: ``workers`` carries a ``BEFORE UPDATE`` trigger that rewrites
   ``updated_at``, so a pointless UPDATE would mutate data on every pass and make the
   checksum move. Pass two writes nothing and changes nothing.

``etl_id_map`` (ADR-0069 §4.1) is therefore an **audit trail** for cutover and
rollback, not the mechanism — see :mod:`services.runtime.etl_v2.bookkeeping`.
"""
from __future__ import annotations

import datetime as _dt
import time
from dataclasses import dataclass, field

from psycopg.types.json import Jsonb

from services.runtime.etl_v2 import schema as sch, workflow_scope
from services.runtime.etl_v2.idmap import IdMapError, IdMaps, ResolveStats, resolve_rows
from services.runtime.etl_v2.ref_resolve import drop_dangling
from services.runtime.etl_v2.vectors import upsert_assignments
from services.runtime.etl_v2.metrics import ETL_ERRORS, ETL_ROWS, ETL_SECONDS
from services.runtime.etl_v2.ownership import IdCollisionError, guard_batch
from services.runtime.etl_v2.unique_guard import guard_unique_indexes
from services.runtime.etl_v2.translate import (
    EXPR_ALIAS,
    MissingParentError,
    TranslateError,
    translate_row,
)

#: Rows per fetch from the source cursor, and per pipelined upsert batch. Big enough
#: to amortise round-trips, small enough that one batch stays debuggable and a
#: failure names a narrow range of the stream.
BATCH_SIZE = 500


@dataclass
class EntityResult:
    """What one entity did — the row of the reconciliation report."""

    entity: str
    group: str
    src_table: str
    dst_table: str
    read: int = 0
    folded: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    adopted: int = 0
    #: S4: succession (vanished v2 id) · natural-key re-key · rows whose parent is gone
    #: from v2 (skipped, per column) — ``succession`` / ``ref_resolve``.
    succeeded: int = 0
    rekeyed: int = 0
    dangling_in_source: dict[str, int] = field(default_factory=dict)
    #: rows skipped because v3 requires a value v2 lacks (``required``) — key → count.
    excluded_by_requirement: dict[str, int] = field(default_factory=dict)
    retired: int = 0
    #: v2 ids that got a NEW v3 id this pass (T-9b, ``etl_id_map``).
    new_ids: int = 0
    #: soft references whose target was never migrated, set NULL — column → count.
    unresolved_refs: dict[str, int] = field(default_factory=dict)
    skipped_columns: tuple[str, ...] = ()
    status_audit: dict[str, dict[str, int]] = field(default_factory=dict)
    seconds: float = 0.0
    dry_run: bool = False

    @property
    def written(self) -> int:
        return self.inserted + self.updated


def quote(identifier: str) -> str:
    """Quote an identifier that comes from the plan (never from user input)."""
    if '"' in identifier:
        raise ValueError(f"illegal identifier in plan: {identifier!r}")
    return f'"{identifier}"'


def preflight(
    src_conn, dst_conn, spec
) -> tuple[frozenset[str], dict[str, sch.Column], dict[str, frozenset[str]]]:
    """Verify both sides can satisfy the plan before a single row moves.

    Returns ``(present source columns, destination columns, CHECK vocabularies)``.
    The vocabularies cover EVERY written column that v3 constrains — discovered from
    the catalogue, so a new CHECK on an existing column starts being enforced here
    without the plan being edited. Raises
    :class:`services.runtime.etl_v2.schema.SchemaError` with a cutover-actionable
    message — a missing required column must not surface as an opaque SQL error
    halfway through a batch.
    """
    src_cols = sch.require_table(src_conn, spec.src_table, side="source (v2)")
    dst_cols = sch.require_table(dst_conn, spec.dst_table, side="destination (v3)")

    missing_src = [c for c in spec.column_map if c not in src_cols]
    if missing_src:
        raise sch.SchemaError(
            f"{spec.entity}: source table {spec.src_table} lacks required column(s) "
            f"{missing_src}. Present: {sorted(src_cols)}"
        )
    missing_dst = [c for c in spec.dst_columns if c not in dst_cols]
    if missing_dst:
        raise sch.SchemaError(
            f"{spec.entity}: destination table {spec.dst_table} lacks column(s) "
            f"{missing_dst} the plan writes. The plan and the v3 schema disagree."
        )
    generated = [c for c in spec.dst_columns if dst_cols[c].generated]
    if generated:
        raise sch.SchemaError(
            f"{spec.entity}: plan writes GENERATED destination column(s) {generated}; "
            f"v3 computes these itself."
        )
    if spec.watermark_column and spec.watermark_column not in src_cols:
        raise sch.SchemaError(
            f"{spec.entity}: watermark column {spec.watermark_column!r} is not in "
            f"source table {spec.src_table}"
        )
    vocabularies = {}
    for column in spec.dst_columns:
        allowed = sch.check_vocabulary(dst_conn, spec.dst_table, column)
        if allowed:
            vocabularies[column] = allowed
    return frozenset(src_cols), dst_cols, vocabularies


def check_references(
    spec, dst_conn, foreign_keys, rows: list[dict[str, object]], *, skip_parents=frozenset()
) -> None:
    """Refuse a batch whose FK values have no parent row, naming what is missing.

    The database would refuse it too — as a bare ``ForeignKeyViolation`` that says
    nothing about which entity, how many rows, or what to do. Real v2 data hits this:
    an ``archetype`` that the v3 ``skill_types`` seed does not contain, a shift whose
    workflow was deleted. The operator needs the value, the count and the parent
    table, which is what this raises. (rules §0: fail loud OR degrade to resolvable —
    an opaque error at 2 a.m. is neither.)

    Two exclusions, both load-bearing:

    * **self-references** (``kb_document.supersedes_id``,
      ``skill_recordings.parent_recording_id``) — a row may legitimately point at
      another row in the SAME batch, which is not inserted yet. PostgreSQL checks
      those at statement end and gets it right; checking them up front would reject
      valid data.
    * **``skip_parents``** — tables this pass itself writes, passed in by a DRY RUN
      (nothing is written, so a parent this pass would create cannot be found). The
      write path passes nothing: there, entities commit in dependency order, so the
      parent genuinely must already exist. A rehearsal therefore still catches a
      value whose parent is a table the ETL does NOT write (``skill_types``), which
      is the case real v2 data hits.
    """
    for column, (parent_table, parent_column) in foreign_keys.items():
        if parent_table == spec.dst_table or parent_table in skip_parents:
            continue
        values = {row.get(column) for row in rows if row.get(column) is not None}
        if not values:
            continue
        present = {
            r[0]
            for r in dst_conn.execute(
                f'SELECT {quote(parent_column)} FROM {quote(parent_table)} '
                f"WHERE {quote(parent_column)} = ANY(%s)",
                (list(values),),
            ).fetchall()
        }
        missing = values - present
        if missing:
            counts = {
                value: sum(1 for row in rows if row.get(column) == value)
                for value in sorted(missing, key=str)
            }
            raise MissingParentError(
                f"{spec.entity}: {spec.dst_table}.{column} references "
                f"{parent_table}({parent_column}), but these value(s) have no parent "
                f"row: {counts}. Either seed/migrate the parent first, or declare a "
                f"translation in the plan — the ETL will not drop the rows silently."
            )


def source_select_sql(
    spec, present: frozenset[str], order_by: tuple[str, ...], *, watermark
) -> str:
    """The ONE source query for an entity — shared with the reconciliation.

    Public on purpose: the verifier must read exactly what the writer reads, or it
    verifies a different population than the one that moved.
    """
    cols = [c for c in spec.column_map if c in present]
    cols += [c for c in spec.optional_column_map if c in present]
    if spec.watermark_column and spec.watermark_column not in cols:
        cols.append(spec.watermark_column)
    # The source primary key is always selected, even when the plan does not carry it
    # (``run_steps`` drops the v2 serial id): it is the SOURCE identity recorded in
    # ``etl_id_map``, and provenance that says "unknown" is not provenance.
    cols += [c for c in order_by if c in present]
    select = [f"s.{quote(c)}" for c in dict.fromkeys(cols)]
    select += [
        f"({expr}) AS {quote(EXPR_ALIAS + dst)}" for dst, expr in spec.select_exprs.items()
    ]
    sql = f"SELECT {', '.join(select)} FROM {quote(spec.src_table)} s"
    clauses = []
    if spec.where:
        clauses.append(f"({spec.where})")
    if watermark is not None and spec.watermark_column:
        clauses.append(f"s.{quote(spec.watermark_column)} > %(watermark)s")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    if order_by:
        sql += " ORDER BY " + ", ".join(f"s.{quote(c)}" for c in order_by)
    return sql


def _upsert_sql(spec, columns: tuple[str, ...]) -> str:
    """``INSERT … ON CONFLICT`` with the unchanged-row no-op guard."""
    col_list = ", ".join(quote(c) for c in columns)
    placeholders = ", ".join(["%s"] * len(columns))
    conflict = spec.conflict_target or ", ".join(quote(c) for c in spec.key)
    updatable = [c for c in columns if c not in spec.key]
    head = (
        f"INSERT INTO {quote(spec.dst_table)} AS t ({col_list}) VALUES ({placeholders}) "
        f"ON CONFLICT ({conflict}) "
    )
    if not updatable:
        # Every written column is part of the key: there is nothing to update, and
        # DO NOTHING is then the honest statement of that.
        return head + "DO NOTHING RETURNING (xmax = 0) AS inserted"
    assignments, guard = upsert_assignments(spec, updatable)  # vectors: etl_v2.vectors
    left, right = (", ".join(f"{p}{quote(c)}" for c in guard) for p in ("t.", "EXCLUDED."))
    return (head + f"DO UPDATE SET {assignments} WHERE ROW({left}) IS DISTINCT FROM "
            f"ROW({right}) RETURNING (xmax = 0) AS inserted")


def _bind(row: dict[str, object], columns: tuple[str, ...], dst_cols) -> list[object]:
    """Positional parameters, wrapping json values (psycopg needs it explicitly)."""
    out: list[object] = []
    for col in columns:
        value = row.get(col)
        if dst_cols[col].is_json and isinstance(value, (dict, list)):
            value = Jsonb(value)
        out.append(value)
    return out


def _dedupe_by_key(spec, rows: list[dict[str, object]], result: EntityResult):
    """Collapse rows that translate onto the SAME destination key, keeping the last.

    The ADR-0062 tenant merge can send two v2 rows to one v3 key (``frt`` and ``ho``
    both become ``ho``). Writing both in one batch would upsert the same row twice —
    wasted work, and worse: if their content differs, every pass would rewrite the row
    and "re-running writes nothing" would be false forever. Last-writer-wins in source
    primary-key order, which is the deterministic order the stream is read in, and the
    same rule the reconciliation applies when it computes the expected digest.
    """
    if len(rows) < 2:
        return rows
    collapsed: dict[str, dict[str, object]] = {}
    for row in rows:
        collapsed["\x1f".join(str(row.get(k)) for k in spec.key)] = row
    result.folded += len(rows) - len(collapsed)
    return list(collapsed.values())


def _defer_forward_self_refs(spec, dst_conn, references, rows, seen: set, deferred: list) -> None:
    """Null a self-reference whose target row is not written yet; re-apply it later.

    ``executemany`` checks the FK per statement, so a row pointing FORWARD in the
    stream (real v2 data: a document that supersedes a higher id) is rejected even
    though the parent arrives a few rows later. The value is parked in ``deferred``
    and written by :func:`_apply_deferred` once the whole entity is in. A re-run
    finds the parent present and writes the value directly, so the second pass is
    still a no-op.
    """
    for column, (parent_table, parent_column) in references.items():
        if parent_table != spec.dst_table:
            continue
        wanted = {row.get(column) for row in rows if row.get(column) is not None} - seen
        present = set()
        if wanted:
            present = {r[0] for r in dst_conn.execute(
                f"SELECT {quote(parent_column)} FROM {quote(parent_table)} "
                f"WHERE {quote(parent_column)} = ANY(%s)", (list(wanted),))}
        for row in rows:
            value = row.get(column)
            if value is not None and value not in seen and value not in present:
                deferred.append(({k: row.get(k) for k in spec.key}, column, value))
                row[column] = None
    for column, (parent_table, parent_column) in references.items():
        if parent_table == spec.dst_table:
            seen.update(row.get(parent_column) for row in rows)


def _apply_deferred(spec, dst_conn, deferred: list) -> None:
    for key, column, value in deferred:
        where = " AND ".join(f"{quote(k)} = %s" for k in key)
        dst_conn.execute(f"UPDATE {quote(spec.dst_table)} SET {quote(column)} = %s WHERE {where}",
                         (value, *key.values()))


def _write_batch(dst_conn, upsert: str, rows: list[list[object]], result: EntityResult) -> None:
    """Run one pipelined batch of upserts and count insert / update / no-op exactly.

    ``executemany(..., returning=True)`` yields one result set per row:
    ``[(True,)]`` for an insert (``xmax = 0``), ``[(False,)]`` for a real update, and
    an EMPTY set for a row the ``IS DISTINCT FROM`` guard skipped — which is what
    makes "pass two writes nothing" observable rather than merely claimed.
    """
    if not rows:
        return
    with dst_conn.cursor() as out:
        out.executemany(upsert, rows, returning=True)
        while True:
            returned = out.fetchall() if out.description else []
            if not returned:
                result.unchanged += 1
            elif returned[0][0]:
                result.inserted += 1
            else:
                result.updated += 1
            if not out.nextset():
                break


def _audit_status(
    spec, vocabularies: dict[str, frozenset[str]], rows: list[dict[str, object]]
) -> dict[str, dict[str, int]]:
    """Distribution of each constrained column, and a hard stop on a rejected value.

    ``vocabularies`` comes from the destination catalogue (see :func:`preflight`), not
    from a list in the plan: a hand-maintained list is one someone forgets to extend,
    and the first symptom would be an opaque CheckViolation mid-batch. This way every
    CHECK-constrained column the plan writes is audited, automatically.

    The destination CHECK would reject the value anyway; doing it here means the error
    names the entity, the column, the offending value and the allowed set.
    """
    audit: dict[str, dict[str, int]] = {}
    for column, allowed in vocabularies.items():
        counts: dict[str, int] = {}
        for row in rows:
            value = row.get(column)
            counts[str(value)] = counts.get(str(value), 0) + 1
        audit[column] = dict(sorted(counts.items()))
        rejected = {
            v: n for v, n in counts.items() if v != str(None) and v not in allowed
        }
        if rejected:
            raise TranslateError(
                f"{spec.entity}: {spec.dst_table}.{column} would receive value(s) v3 "
                f"does not allow: {rejected}. Allowed: {sorted(allowed)}. Add the "
                f"translation to the plan's value_maps (and to "
                f"contracts/naming-map.json::enum_values) — do not widen the CHECK."
            )
    return audit


def migrate_entity(
    src_conn,
    dst_conn,
    spec,
    *,
    cutoff: _dt.datetime,
    now: _dt.datetime,
    watermark: _dt.datetime | None = None,
    batch_size: int = BATCH_SIZE,
    dry_run: bool = False,
    skip_parents=frozenset(),
    on_rows=None,
    id_maps: IdMaps | None = None,
) -> EntityResult:
    """Move one entity. ``dry_run`` reads and validates but writes nothing.

    ``on_rows(spec, raw_rows, translated_rows)`` receives every batch — the job uses
    it to record ``etl_id_map`` provenance, which needs the SOURCE identity (raw) and
    the DESTINATION key (translated, ids already remapped) side by side.
    ``id_maps`` is the pass's shared id map (T-9b); a standalone call builds its own.
    """
    started = time.perf_counter()
    result = EntityResult(
        entity=spec.entity,
        group=spec.group,
        src_table=spec.src_table,
        dst_table=spec.dst_table,
        dry_run=dry_run,
    )
    present, dst_cols, vocabularies = preflight(src_conn, dst_conn, spec)
    references = sch.foreign_keys(dst_conn, spec.dst_table)
    result.skipped_columns = tuple(
        f"{spec.src_table}.{c}" for c in spec.optional_column_map if c not in present
    )
    order_by = sch.primary_key_columns(src_conn, spec.src_table)
    sql = source_select_sql(spec, present, order_by, watermark=watermark)
    params = {"cutoff": cutoff, "watermark": watermark, **workflow_scope.params_for(spec)}
    columns = spec.dst_columns
    upsert = _upsert_sql(spec, columns)
    seen_self: set = set()
    deferred: list = []
    if id_maps is None:
        from services.runtime.etl_v2.plan import PLAN

        id_maps = IdMaps(dst_conn, mode="dry" if dry_run else "write", specs=PLAN,
                         pass_entities={s.entity for s in PLAN}, src_conn=src_conn)
    stats = ResolveStats()

    try:
        # Server-side cursor: a 90-day shift history must not be materialised in the
        # job's memory. Named cursors require a transaction, which psycopg opens here.
        with src_conn.cursor(name=f"etl_{spec.entity}") as cur:
            cur.itersize = batch_size
            cur.execute(sql, params)
            src_columns = [d.name for d in cur.description or []]
            while True:
                chunk = cur.fetchmany(batch_size)
                if not chunk:
                    break
                raw = [dict(zip(src_columns, r)) for r in chunk]
                translated = [
                    translate_row(
                        spec,
                        row,
                        present_src_columns=present,
                        dst_columns=dst_cols,
                        now=now,
                    )
                    for row in raw
                ]
                result.read += len(translated)
                ETL_ROWS.labels(spec.entity, "read").inc(len(translated))
                resolve_rows(spec, translated, id_maps, dst_cols=dst_cols,
                             references=references, stats=stats)
                raw, translated = drop_dangling(raw, translated)  # gone from v2 / v3 requirement
                check_references(
                    spec, dst_conn, references, translated, skip_parents=skip_parents
                )
                audited = _audit_status(spec, vocabularies, translated)
                for column, counts in audited.items():
                    merged = result.status_audit.setdefault(column, {})
                    for value, n in counts.items():
                        merged[value] = merged.get(value, 0) + n
                if on_rows is not None:
                    on_rows(spec, raw, translated)
                translated = _dedupe_by_key(spec, translated, result)
                try:
                    guard_batch(spec, dst_conn, dst_cols, translated)
                    guard_unique_indexes(spec, dst_conn, columns,  # TD-1209: every v3 index
                                         [_bind(r, columns, dst_cols) for r in translated])
                except IdCollisionError as exc:
                    id_maps.collision(exc)  # re-raised unless a collecting dry run
                if dry_run:
                    continue
                _defer_forward_self_refs(spec, dst_conn, references, translated, seen_self, deferred)
                _write_batch(
                    dst_conn,
                    upsert,
                    [_bind(row, columns, dst_cols) for row in translated],
                    result,
                )
    except (TranslateError, MissingParentError, IdCollisionError, IdMapError):
        ETL_ERRORS.labels(spec.entity, "translate").inc()
        raise
    except sch.SchemaError:
        ETL_ERRORS.labels(spec.entity, "schema").inc()
        raise
    except Exception:
        ETL_ERRORS.labels(spec.entity, "write").inc()
        raise

    if deferred:
        _apply_deferred(spec, dst_conn, deferred)
    result.new_ids, result.adopted = stats.new_ids, stats.adopted
    result.succeeded, result.rekeyed = stats.succeeded, stats.rekeyed
    result.dangling_in_source = dict(stats.dangling)
    result.excluded_by_requirement = dict(stats.excluded)
    result.unresolved_refs = dict(stats.unresolved_refs)
    for action in ("inserted", "updated", "unchanged"):
        ETL_ROWS.labels(spec.entity, action).inc(getattr(result, action))
    result.seconds = time.perf_counter() - started
    ETL_SECONDS.labels(spec.entity).observe(result.seconds)
    return result


__all__ = ["BATCH_SIZE", "check_references", "EntityResult", "migrate_entity", "preflight",
           "quote", "source_select_sql"]
