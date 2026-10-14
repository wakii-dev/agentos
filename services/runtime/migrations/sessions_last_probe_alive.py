"""Add ``sessions.last_probe_alive_at`` + ``credential_generation`` (R-11 / D-6).

When the session-liveness probe finds a session ALIVE, it stamps ``last_probe_alive_at``
(via ``vault.mark_probe_alive``). A non-NULL value is treated the same as having a compiled
success pattern for badge purposes: the session is "ready" (green) because a live probe
proved it. The column self-corrects via the normal expires_at / mark_expired (dead-probe)
path: a dead probe marks the session expired, and a (re)capture clears the column.

``credential_generation`` closes the re-capture race on the stamp above: it is bumped on
every credential write (``put``); the probe reads it at start and ``mark_probe_alive``
stamps only when it still matches, so a probe of a replaced credential cannot pin stale
proof onto the new one.

Additive, idempotent and non-destructive: both columns use ``ADD COLUMN IF NOT EXISTS``.
Legacy rows keep ``last_probe_alive_at=NULL`` while ``credential_generation`` is initialized
at the explicit safe baseline ``0``; old app versions ignore both columns.
"""
from __future__ import annotations

# NOT wrapped in ``EXCEPTION WHEN others THEN NULL`` — same rationale as
# ``sessions_observed_auth_gate``: a swallowed DDL failure under a lock timeout would
# report success while the column does not exist, and every ``mark_probe_alive`` write
# would then break behind a green deploy. A lock timeout must fail the deploy.
POSTGRES_DDL = [
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_probe_alive_at TIMESTAMPTZ",
    # R-11 race guard: a monotonic per-credential counter. ``put`` bumps it on every
    # credential write; a probe reads it at START and ``mark_probe_alive`` stamps only
    # when it is UNCHANGED, so a stale probe of an already-replaced credential cannot pin
    # probe-alive proof onto the fresh one. NOT NULL DEFAULT 0 → legacy rows start at a
    # defined generation.
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS credential_generation BIGINT NOT NULL DEFAULT 0",
]

_REQUIRED_COLUMNS = ("last_probe_alive_at", "credential_generation")


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
        # Belt and braces: prove the column is really there before reporting success.
        for column in _REQUIRED_COLUMNS:
            cur.execute(
                "SELECT 1 FROM pg_attribute "
                "WHERE attrelid = to_regclass('sessions') AND attname = %s "
                "AND attnum > 0 AND NOT attisdropped",
                (column,),
            )
            if cur.fetchone() is None:
                raise RuntimeError(
                    f"sessions.{column} is absent after its own migration — refusing to "
                    "report success; the probe-alive evidence column requires this column"
                )
    conn.commit()
