"""Add ``sessions.observed_auth_gate`` (+ ``_at``) — the cached differential auth-gate.

Fast-path graduation (R-10 / D-5). The differential fallback (tier 4) proves liveness for
a pattern-null session by opening the target ONCE more in a clean anonymous context and
reading the CONTRAST (anonymous bounced to login, this session did not). The expensive,
slow-changing half of that measurement is "does this target gate anonymous visitors?".
These two columns cache that half PER SESSION so a later probe of the same session can
reuse it instead of opening a second browser:

* ``observed_auth_gate``        — the observed anonymous side, ∈ ``auth`` / ``non_auth``.
* ``observed_auth_gate_at``     — when it was observed (wall-clock, for TTL self-healing).
* ``observed_auth_gate_target`` — the effective target URL the side was measured on, so a
  later probe reuses the cache ONLY when the target is unchanged (target-keyed cache).

Provenance is ``observed`` — deliberately SEPARATE columns from ``success_pattern`` /
``target_url`` so the probe's cache can NEVER overwrite the policy a user or the portal
catalog configured. It only ever grounds the differential's own decision.

Additive, idempotent and non-destructive: ``ADD COLUMN IF NOT EXISTS`` with no default, so
legacy rows read back ``NULL`` (cache miss → a live differential runs and refreshes it).
Old app versions ignore the columns, so rolling the application back does not require
dropping them.
"""
from __future__ import annotations

# NOT wrapped in ``EXCEPTION WHEN others THEN NULL`` — the same rationale as
# ``sessions_target_source``: a swallowed DDL failure under a lock timeout would report
# success while the columns do not exist, and every ``record_auth_gate`` / probe_context
# read would then break behind a green deploy. A lock timeout must fail the deploy.
POSTGRES_DDL = [
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS observed_auth_gate TEXT",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS observed_auth_gate_at TIMESTAMPTZ",
    # The effective probe target the anon side was measured on. The cached side is a
    # valid input to ``differential_verdict`` ONLY for the SAME target — if the session's
    # effective target later changes (a catalog ``login_url`` edit, a target re-resolve),
    # a stale ``auth`` observation must NOT be reused, or a now-public URL B could be
    # typed ALIVE without ever opening an anonymous context. NULL on legacy rows → the
    # cache is a miss (re-measure + re-write with the target).
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS observed_auth_gate_target TEXT",
]

_REQUIRED_COLUMNS = (
    "observed_auth_gate", "observed_auth_gate_at", "observed_auth_gate_target",
)


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
        # Belt and braces: prove ALL columns are really there before reporting success,
        # so a future edit cannot reintroduce a silent no-op. Resolved through
        # ``to_regclass`` + ``pg_attribute`` — the SAME relation the application's
        # unqualified SQL resolves — because an ``information_schema`` lookup by table
        # name alone is satisfied by a same-named leftover in ANY schema.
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
                    "report success; the differential auth-gate cache requires this column"
                )
    conn.commit()
