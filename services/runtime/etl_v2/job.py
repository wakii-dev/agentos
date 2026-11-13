"""The job: verify the plan, move every entity, reconcile, write the evidence.

Order is the contract
=====================
1. **Naming contract first.** ``verify_plan_against_contract`` runs before a single
   row is read. A plan that disagrees with ``contracts/naming-map.json`` is a bug in
   the plan, and finding it after writing half the identity group is strictly worse.
2. **Entities in dependency order**, each in its own destination transaction, so a
   failure leaves earlier entities committed and verified rather than rolling back a
   three-hour pass.
3. **Reconcile, then certify.** The watermark for an entity is only advanced after
   that entity reconciled — otherwise a bad pass would teach the next pass to skip
   exactly the rows that failed to verify.
4. **Report always, exit non-zero on any mismatch** (ADR-0069 §4.2: fail-loud, never
   "continue and warn").

Source is read-only
-------------------
The source connection is opened ``read_only=True`` at the transaction level, so the
one-way guarantee (ADR-0069 §4.3) is enforced by PostgreSQL rather than by reviewer
attention.
"""
from __future__ import annotations

import datetime as _dt
import logging
from dataclasses import dataclass, field

import psycopg

from services.runtime.etl_v2 import (
    bookkeeping,
    config,
    coverage,
    idmap,
    objects,
    report,
    retire,
    tenant_gate,
    tenant_home,
    workflow_scope,
)
from services.runtime.etl_v2.errors import EtlError
from services.runtime.etl_v2.ownership import IdCollisionError
from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2.engine import migrate_entity
from services.runtime.etl_v2.naming import verify_plan_against_contract
from services.runtime.etl_v2.plan import GROUPS, specs_for
from services.runtime.etl_v2.reconcile import key_of, reconcile_entity

logger = logging.getLogger("agentos.etl_v2")


class EtlFailure(EtlError):
    """The pass cannot be certified. Carries the report so evidence survives."""

    def __init__(self, message: str, body: dict | None = None):
        super().__init__(message)
        self.body = body or {}


@dataclass
class JobOutcome:
    """Everything one pass produced."""

    body: dict = field(default_factory=dict)
    json_path: str = ""
    markdown_path: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.body.get("verdict", {}).get("ok"))


def _src_key(spec, raw_row, primary_key: tuple[str, ...]) -> str:
    """Source identity for ``etl_id_map.src_id``."""
    from services.runtime.etl_v2.translate import canonical_value

    columns = primary_key or tuple(spec.column_map)
    return "\x1f".join(canonical_value(raw_row.get(c)) for c in columns)


def _run(
    *,
    groups: tuple[str, ...] = GROUPS,
    dry_run: bool = False,
    incremental: bool = False,
    window_days: int | None = None,
    report_dir: str | None = None,
    copy_artifacts: bool = True,
    retire_missing: bool = False,
    chain_exists: tenant_gate.ChainExists | None = None,
) -> JobOutcome:
    """Run one ETL pass. Raises :class:`EtlFailure` when it cannot be certified.

    Pre-flight, before anything is written (dry run included): naming contract →
    source coverage (R-25) → tenant gate (R-29). ``retire_missing`` soft-retires
    migrated rows whose v2 source row is gone (OQ-10); ``chain_exists`` replaces the
    Keycloak ``/chains/<tenant>`` lookup (tests).
    """
    config.assert_distinct_endpoints()
    specs = specs_for(groups)
    drift = verify_plan_against_contract(specs)
    if drift:
        raise EtlFailure(
            "ETL plan disagrees with contracts/naming-map.json — refusing to move "
            "data:\n  - " + "\n  - ".join(drift)
        )

    days = window_days or config.get_run_window_days()
    started = sch.utc_now()
    cutoff = started - _dt.timedelta(days=days)
    results, reconciliations = [], []

    with psycopg.connect(config.get_source_db_url()) as src_conn, psycopg.connect(
        config.get_dest_db_url()
    ) as dst_conn:
        # One-way, enforced by the server: the source transaction cannot write.
        src_conn.read_only = True
        role = sch.role_facts(dst_conn)
        covered = coverage.check_source_coverage(src_conn, specs)
        idmap.check_plan(specs, dst_conn)
        gate = tenant_gate.check(src_conn, dst_conn, specs, chain_exists=chain_exists)
        workflow_scope.activate(src_conn, dst_conn, specs)  # TD-1206: one converter decides
        homes = tenant_home.summarize(src_conn, specs)  # TD-1202: ambiguous rows named
        if not dry_run:
            bookkeeping.ensure_tables(dst_conn)
            dst_conn.commit()
        # ONE id map for the whole pass: entity N's new ids are what entity N+1's
        # references are rewritten through (T-9b).
        id_maps = idmap.IdMaps(dst_conn, mode="dry" if dry_run else "write", specs=specs,
                               pass_entities={s.entity for s in specs}, src_conn=src_conn,
                               collect=dry_run)

        aborted: dict | None = None
        failure: BaseException | None = None
        for spec in specs:
            try:
                watermark = (
                    bookkeeping.get_watermark(dst_conn, spec.entity)
                    if incremental and not dry_run
                    # a referenced entity was re-keyed this pass: re-read every referrer
                    # so its references follow the new map (succession module docstring)
                    and not (idmap.ref_targets(spec) & id_maps.rekeyed)
                    else None
                )
                result = _migrate_one(
                    src_conn, dst_conn, spec,
                    cutoff=cutoff, now=started, watermark=watermark, dry_run=dry_run,
                    id_maps=id_maps,
                    # A dry run writes nothing, so a parent row this same pass would have
                    # created cannot be found yet (see engine.check_references).
                    skip_parents=frozenset(s.dst_table for s in specs) if dry_run else frozenset(),
                )
                results.append(result)
                if retire_missing and not dry_run:
                    result.retired = _retire(src_conn, dst_conn, spec)
                recon = reconcile_entity(
                    src_conn, dst_conn, spec,
                    cutoff=cutoff, now=started, compare_destination=not dry_run,
                )
                reconciliations.append(recon)
                if not dry_run:
                    _certify(dst_conn, spec, result, recon, now=started)
                logger.info(
                    "etl %s: read=%d inserted=%d updated=%d unchanged=%d reconciled=%s",
                    spec.entity, result.read, result.inserted, result.updated,
                    result.unchanged, "ok" if recon.ok else "MISMATCH",
                )
            except Exception as exc:  # noqa: BLE001 — recorded in the report, re-raised
                # A failed write pass still leaves its evidence (report module doc).
                aborted, failure = _aborted(spec, exc), exc
                break

        artifacts = None
        refs = objects.object_refs(specs)
        if copy_artifacts and refs and failure is None:
            artifacts = objects.copy_objects(
                src_conn, dst_conn, config.get_source_object_store(), refs, dry_run=dry_run
            )

        body = report.build(
            started_at=started, finished_at=sch.utc_now(), groups=groups,
            window_days=days, cutoff=cutoff, dry_run=dry_run, incremental=incremental,
            role=role, results=results, reconciliations=reconciliations,
            objects=artifacts, coverage=covered, tenant_gate=gate, tenant_homes=homes,
            workflow_scope=(workflow_scope.current().as_dict()
                            if workflow_scope.needed(specs) else None),
            retire_missing=retire_missing, aborted=aborted,
            collisions=id_maps.collected or (),
        )

    json_path, md_path = report.write(body, report_dir or config.get_report_dir())
    outcome = JobOutcome(body=body, json_path=json_path, markdown_path=md_path)
    if failure is not None:
        failure.add_note(f"Report: {md_path}")
        raise failure
    if id_maps.collected:
        # Dry run: every natural-key collision of every entity, in one failure.
        raise IdCollisionError(
            f"dry run found {len(id_maps.collected)} natural-key collision(s):\n  - "
            + "\n  - ".join(id_maps.collected) + f"\nReport: {md_path}")
    if not body["verdict"]["ok"]:
        raise EtlFailure(
            "reconciliation FAILED for: "
            + ", ".join(body["verdict"]["failed_entities"])
            + f". Report: {md_path}",
            body,
        )
    if artifacts is not None and artifacts.status == "failed":
        raise EtlFailure(f"object copy failed: {artifacts.reason}", body)
    return outcome


def _aborted(spec, exc: BaseException) -> dict:
    """Where and why the pass stopped. ETL errors print ids/counts only (their own
    contract); any other error may quote row data (a driver DETAIL), so only its
    type is recorded."""
    detail = str(exc) if isinstance(exc, EtlError) else ""
    return {"entity": spec.entity, "error": type(exc).__name__, "detail": detail}


def _retire(src_conn, dst_conn, spec) -> int:
    """Soft-retire this entity's migrated rows that v2 no longer has (own transaction)."""
    if not spec.retire:
        return 0
    try:
        gone = retire.missing_at_source(src_conn, dst_conn, spec)
        changed = retire.retire(dst_conn, spec, gone)
        dst_conn.commit()
    except Exception:
        dst_conn.rollback()
        raise
    if changed:
        logger.info("etl %s: retired %d row(s) missing at source", spec.entity, changed)
    return changed


def _migrate_one(src_conn, dst_conn, spec, *, cutoff, now, watermark, dry_run, skip_parents,
                 id_maps):
    """Move one entity in its own destination transaction, recording provenance."""
    primary_key = sch.primary_key_columns(src_conn, spec.src_table)
    pairs: list[tuple[str, str]] = []

    def collect(spec_, raw_rows, translated_rows):
        for raw, translated in zip(raw_rows, translated_rows):
            pairs.append((_src_key(spec_, raw, primary_key), key_of(translated, spec_.key)))

    try:
        result = migrate_entity(
            src_conn, dst_conn, spec,
            cutoff=cutoff, now=now, watermark=watermark, dry_run=dry_run,
            skip_parents=skip_parents, on_rows=collect, id_maps=id_maps,
        )
        if not dry_run:
            bookkeeping.record_ids(dst_conn, spec.entity, pairs)
            dst_conn.commit()
        else:
            dst_conn.rollback()
    except Exception:
        dst_conn.rollback()
        raise
    # The named source cursor holds a transaction open; close it so the next entity
    # (and the reconciliation) start from a fresh snapshot that sees nothing stale.
    src_conn.commit()
    return result


def _certify(dst_conn, spec, result, recon, *, now) -> None:
    """Advance (or quarantine) the entity's watermark according to its verdict."""
    bookkeeping.set_watermark(
        dst_conn, spec.entity,
        value=now if (recon.ok and spec.watermark_column) else None,
        rows_read=result.read, rows_written=result.written,
        status="ok" if recon.ok else "mismatch",
    )
    dst_conn.commit()


def run(*, groups: tuple[str, ...] = GROUPS, **kwargs) -> JobOutcome:
    """One ETL pass (see :func:`_run`). Binds the v2 workflow scope (TD-1206) for the
    pass when a selected entity reads it, so the writer, the reconciliation and the
    report all see the SAME converted population."""
    with workflow_scope.isolated():
        return _run(groups=groups, **kwargs)


__all__ = ["EtlFailure", "JobOutcome", "run"]
