"""Add ``sessions.target_source`` — where the probe target came from.

The typed session probe reports ``target_source`` (``catalog`` | ``explicit`` |
``captured`` | ``none``) as part of every ``ProbeOutcome``. That classification is
resolved BY THE SERVER at creation time and persisted here, because it cannot be
re-derived at probe time without guessing: the same URL can be a catalog login URL, a
client-declared target or a URL observed during a recording capture, and guessing would
be exactly the silent-wrong behaviour the typed contract exists to remove.

Additive, idempotent and non-destructive: ``ADD COLUMN IF NOT EXISTS`` with no default,
so legacy rows read back ``NULL`` and are typed as the closed ``none`` sentinel. Old app
versions ignore the column, so rolling the application back does not require dropping it.
"""
from __future__ import annotations

# NOT wrapped in ``EXCEPTION WHEN others THEN NULL``. A 2026-07-27 regression audit
# reproduced the failure that wrapper enables: with another transaction holding a lock on
# ``sessions`` and ``lock_timeout`` set, the ALTER fails, the exception is swallowed, the
# migration REPORTS SUCCESS and the job exits 0 — while the column does not exist. Every
# session read then types as ``unknown/PROBE_UNAVAILABLE`` (blocking every run) and every
# session write raises. A lock timeout must fail the deploy, not pass it.
POSTGRES_DDL = [
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS target_source TEXT",
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
        # Belt and braces: prove the column is really there before reporting success, so
        # a future edit cannot reintroduce a silent no-op. Resolved through
        # ``to_regclass`` + ``pg_attribute`` — i.e. the SAME relation the application's
        # unqualified SQL resolves — because an ``information_schema`` lookup by table
        # name alone is satisfied by a same-named leftover in ANY schema.
        cur.execute(
            "SELECT 1 FROM pg_attribute "
            "WHERE attrelid = to_regclass('sessions') AND attname = 'target_source' "
            "AND attnum > 0 AND NOT attisdropped"
        )
        if cur.fetchone() is None:
            raise RuntimeError(
                "sessions.target_source is absent after its own migration — refusing to "
                "report success; the typed session probe requires this column"
            )
    conn.commit()
