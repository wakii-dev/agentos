"""``session_remediations`` — the durable pre-revoke repair snapshot (MR394 pkg 2B op 4).

Harness component: **Governance** (the authority behind a remediation CTA).

Why a TABLE and not a transport payload: revoking a session DELETES its bindings, so
after the mutation nothing in the database still says which recordings / workflow
bindings / agent bindings used to point at it. A client-supplied target list cannot be
trusted (it would let a caller re-point somebody else's recording), and
``bound_agents[0]`` is not an authority either — it is one row of up to four owner
shapes. This table is therefore written INSIDE the revoke transaction, BEFORE the
unbind, and carries its own immutable authorization (``tenant_id`` + ``owner_subject``)
so the descriptor can still be authorized after the source session row is gone.

Additive and idempotent: a new table plus its named constraints and three indexes.
Nothing existing is altered, so an older application version keeps working against the
new schema (it simply never reads the table) and an application rollback needs no
down-migration.

Constraint/index contract (each name is asserted by
``services/tests/test_session_remediations_migration_pg.py``):

* ``chk_session_remediations_action``      — ``action IN ('rebind','relogin')``
* ``chk_session_remediations_state``       — ``state IN ('pending','applied','expired')``
* ``chk_session_remediations_ttl``         — forensic marker remains exactly
  ``created_at + 30 minutes`` (never an authorization gate)
* ``chk_session_remediations_targets``     — non-empty JSONB **array**
* ``chk_session_remediations_applied_iff`` — the exact applied-state iff invariant
* ``uq_session_remediations_pending``      — partial UNIQUE ``(tenant_id,
  source_session_key) WHERE state='pending'``: at most ONE live descriptor per session
* ``idx_session_remediations_owner``       — ``(tenant_id, owner_subject, state)``
* ``idx_session_remediations_expiry``      — ``(expires_at) WHERE state='pending'``

There is deliberately **no foreign key** to ``sessions``: the descriptor has to outlive
(and stay authorizable after) the source row's soft-delete, and a tenant-scoped hard
delete of a session must never cascade the audit trail of what it owned away.
"""
from __future__ import annotations

# One CREATE + five named CHECKs + three indexes. Every statement is guarded so
# re-running the registry on an already-migrated database is a true no-op.
POSTGRES_SESSION_REMEDIATIONS = [
    """
    CREATE TABLE IF NOT EXISTS session_remediations (
        remediation_id UUID PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        owner_subject TEXT NOT NULL,
        action TEXT NOT NULL,
        state TEXT NOT NULL,
        source_session_key TEXT NOT NULL,
        source_system TEXT NOT NULL,
        binding_targets JSONB NOT NULL,
        return_to TEXT NOT NULL,
        target_set_hash CHAR(64) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL,
        applied_at TIMESTAMPTZ NULL,
        destination_session_key TEXT NULL
    )
    """,
    # ── named CHECK constraints ──────────────────────────────────────────────
    # ``IF NOT EXISTS`` does not exist for ADD CONSTRAINT, so each one is guarded by
    # a pg_constraint lookup instead of an exception swallow: a REAL failure (e.g. a
    # legacy row violating the invariant) still surfaces loudly.
    """
    DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'chk_session_remediations_action'
              AND conrelid = 'session_remediations'::regclass
        ) THEN
            ALTER TABLE session_remediations
                ADD CONSTRAINT chk_session_remediations_action
                CHECK (action IN ('rebind', 'relogin'));
        END IF;
    END $$
    """,
    """
    DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'chk_session_remediations_state'
              AND conrelid = 'session_remediations'::regclass
        ) THEN
            ALTER TABLE session_remediations
                ADD CONSTRAINT chk_session_remediations_state
                CHECK (state IN ('pending', 'applied', 'expired'));
        END IF;
    END $$
    """,
    # Preserve the historical 30-minute forensic marker shape. It supports audit
    # correlation only; runtime lookup/apply never treats it as an authorization deadline.
    """
    DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'chk_session_remediations_ttl'
              AND conrelid = 'session_remediations'::regclass
        ) THEN
            ALTER TABLE session_remediations
                ADD CONSTRAINT chk_session_remediations_ttl
                CHECK (expires_at = created_at + INTERVAL '30 minutes');
        END IF;
    END $$
    """,
    # A descriptor with no targets would be a dead-end CTA: a zero-owner session is
    # revoked WITHOUT a descriptor (``remediation_id: null``) instead.
    """
    DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'chk_session_remediations_targets'
              AND conrelid = 'session_remediations'::regclass
        ) THEN
            ALTER TABLE session_remediations
                ADD CONSTRAINT chk_session_remediations_targets
                CHECK (jsonb_typeof(binding_targets) = 'array'
                       AND jsonb_array_length(binding_targets) > 0);
        END IF;
    END $$
    """,
    # The applied-state iff invariant: applied ⇔ (applied_at AND destination) present.
    # Makes "half-applied" unrepresentable, so a crashed apply cannot leave a row that
    # looks consumed without recording WHERE it was consumed to.
    """
    DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'chk_session_remediations_applied_iff'
              AND conrelid = 'session_remediations'::regclass
        ) THEN
            ALTER TABLE session_remediations
                ADD CONSTRAINT chk_session_remediations_applied_iff
                CHECK (
                    (state = 'applied'
                     AND applied_at IS NOT NULL
                     AND destination_session_key IS NOT NULL)
                    OR
                    (state IN ('pending', 'expired')
                     AND applied_at IS NULL
                     AND destination_session_key IS NULL)
                );
        END IF;
    END $$
    """,
    # ── indexes ─────────────────────────────────────────────────────────────
    # LIVE ownership: at most one PENDING descriptor per (tenant, source session).
    # A concurrent second revoke of the same session loses at the data layer rather
    # than minting a second grant to the same targets.
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_session_remediations_pending
        ON session_remediations (tenant_id, source_session_key)
        WHERE state = 'pending'
    """,
    # Owner-scoped reads (the load/apply authorization path).
    """
    CREATE INDEX IF NOT EXISTS idx_session_remediations_owner
        ON session_remediations (tenant_id, owner_subject, state)
    """,
    # Historical audit index retained for compatibility with already-migrated schemas.
    # No request-path expiry sweep consumes it; expires_at is forensic metadata only.
    """
    CREATE INDEX IF NOT EXISTS idx_session_remediations_expiry
        ON session_remediations (expires_at)
        WHERE state = 'pending'
    """,
]


def apply_postgres(conn) -> None:
    """Create ``session_remediations`` with its checks/indexes. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_SESSION_REMEDIATIONS:
            cur.execute(ddl)
    conn.commit()
