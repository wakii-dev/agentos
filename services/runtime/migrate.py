"""Standalone, GATED database-migration entrypoint — ``python -m services.runtime.migrate``.

This is the ONE place a deploy runs schema migrations: a Helm pre-upgrade hook Job
that runs ONCE, BEFORE the app pods roll. It applies the exact same idempotent
``migrations.apply`` that every pod also runs at boot, but as a deploy gate:

* exits NON-ZERO on failure → the ``helm upgrade`` hook fails → the deploy STOPS and
  the old app pods stay up. The app is never rolled onto a stale/incompatible schema
  (the class of bug behind a runtime ``UndefinedColumn`` — e.g. a column the new code
  selects that the old schema never got);
* records the image tag / sha in ``schema_migrations`` so each environment's schema
  version is queryable and drift is visible BEFORE it bites.

Per-pod boot migration (``PgStore.__init__``) stays as a belt-and-suspenders
fallback, but this Job is the authoritative, gated, observable path that keeps
ci / uat / prod consistent. Design: docs/specs/db-migration-on-deploy.html.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.migrate")


def main() -> int:
    """Apply schema once and stamp the ledger. Returns 0 on success, 1 on failure
    (the deploy gate keys on the exit code)."""
    from services.api.config import get_migrate_version, get_pod_hostname
    from services.api.config_infra import get_db_migrate_url
    from services.runtime import migrations, migrations_phase3, migrations_phase4b, migrations_phase4c

    # TD-0318: a DIRECT (non-PgBouncer) DSN when AGENTOS_DB_MIGRATE_URL is set — the
    # advisory lock in ``migrations.apply`` is session-scoped — else AGENTOS_DB_URL.
    dsn = get_db_migrate_url()
    if not dsn or not dsn.startswith(("postgresql://", "postgres://")):
        logger.error(
            "AGENTOS_DB_MIGRATE_URL / AGENTOS_DB_URL is missing or not a postgresql:// DSN "
            "— cannot migrate (deploy gate FAILS so the app is not rolled onto an unknown "
            "schema)."
        )
        return 1

    # Ledger stamp (image tag / sha) + who ran it — via config getters (no scattered
    # env reads). NEVER the DSN (no secrets in logs).
    version = get_migrate_version()
    applied_by = get_pod_hostname()

    import psycopg

    try:
        with psycopg.connect(dsn) as conn:
            logger.info("migrate: applying schema (version=%s) …", version)
            # Full, fresh-DB-capable apply order — mirrors AND completes the app's boot
            # sequence (PgStore.__init__ runs migrations.apply; the API lifespan runs
            # ensure_phase4b + phase3 + phase4c) in ONE gated, deterministic step:
            #   1. migrations.apply — ``agentos_core`` FIRST (the whole digital-workforce
            #      schema: org tree, workers, skills, workflows + immutable versions, the
            #      typed shift record, linked machines), then the platform base schema and
            #      every per-feature step, including the table-existence-GUARDED tenant/FK
            #      augmentation (the ``tasks`` steps NO-OP here on a fresh DB because that
            #      table does not exist yet).
            #   2. phase4b — creates ``tasks`` + extends ``contributions`` (needs the
            #      contributions table from step 1).
            #   3. phase3  — no-op: its DDL moved to ``agentos_core``. Kept in the
            #      sequence so this gate and the API lifespan stay identical.
            #   4. phase4c — policy_decisions extension + the governance sentinel worker.
            #   5. migrations.apply AGAIN — idempotent second pass so the guarded
            #      augmentation (``tasks.tenant_id`` + index) lands on the table created in
            #      step 2. WITHOUT this pass a fresh DB is left missing that tenant column,
            #      the very absence that is a P0 cross-tenant leak. On an EXISTING DB every
            #      step past the first relevant one is an idempotent no-op.
            # Validated on a brand-new EMPTY DB (fresh-env bootstrap / disaster recovery).
            migrations.apply(conn)
            migrations_phase4b.apply_up(conn)
            migrations_phase3.apply_phase3(conn)
            migrations_phase4c.apply_up(conn)
            migrations.apply(conn)
            migrations.record_version(conn, version, applied_by)
        logger.info("migrate: OK — schema up to date (version=%s)", version)
        return 0
    except Exception:  # noqa: BLE001 — top-level guard: log + non-zero so the deploy gate fails loud
        logger.exception("migrate: FAILED — deploy must NOT proceed (schema not migrated)")
        return 1


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    raise SystemExit(main())
