"""Migration: ``worker_service_grants`` — licensed service identity (v3-teach-byot O-6).

Harness component (rules.md §0): **Governance** — the authority that lets ONE digital
worker call ONE read tool under a platform service identity instead of the requesting
person's token. Policy as DATA: granting is an INSERT, revoking an UPDATE; no deploy.

Why a table and not a flag on ``mcp_servers``
=============================================
``token_strategy='client_credentials'`` is server-wide, so a single flag would hand a
shared service identity to EVERY tool of that server — including writes, and including
workers nobody authorised. The grant is therefore per
``(tenant, worker, server, tool)``, carries an accountable human and an expiry, and is
the ONLY thing that can unlock the service identity at run time
(``tools/service_grants.assert_service_identity_allowed``).

Three invariants are enforced by the SCHEMA, not by convention — a caller cannot write
a row that violates them even by going around the API:

* ``chk_worker_service_grants_effects`` — ``effects = 'read'``. OQ-2 is decided: a WRITE
  tool is always BYOT. A write grant is not "discouraged", it is unrepresentable.
* ``chk_worker_service_grants_accountable`` / ``_granted_by`` — a non-empty accountable
  subject and granter. An unattributable grant is worse than no grant.
* ``uq_worker_service_grants_live`` — partial UNIQUE over the LIVE rows
  (``revoked_at IS NULL``): at most one live grant per (tenant, worker, server, tool),
  so "which grant allowed this call" always has exactly one answer. Revoked rows stay
  for forensics (soft-delete, rules.md §5.3) and do not block a re-grant.

``expires_at`` is NOT NULL on purpose: a service identity that never lapses is how a
one-off exception becomes permanent ambient authority.

This module also adds the two audit columns the identity decision is recorded in
(``tool_invocations.identity_kind`` / ``identity_sub``) — the ledger has to answer
"was this call made as a person or as the platform, and which subject?" for every row,
which is the ``AgentOps`` component's side of the same outcome.

Idempotent: every statement is ``IF NOT EXISTS`` / ``DO $$ … EXCEPTION`` guarded, so a
second pass over an already-migrated database is a true no-op (applied twice in
``services/tests/test_tb_byot_service_grants.py``). It is NOT order-independent: the
two ``ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS`` statements are bare, so
running this step before ``mcp_hub`` (which owns that table) raises ``UndefinedTable``
and aborts the pass. That is deliberate — a missing audit column must fail loud, not
silently — and the registry orders it correctly (``migrations/__init__`` calls
``mcp_hub`` first). Only the CHECK below is exception-guarded, because re-adding an
existing constraint is the normal second-pass case.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

TABLE_SERVICE_GRANTS = "worker_service_grants"

#: The only ``effects`` value a grant may carry (see the module docstring).
GRANTABLE_EFFECTS = "read"

POSTGRES_WORKER_SERVICE_GRANTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS {TABLE_SERVICE_GRANTS} (
        id              TEXT PRIMARY KEY,
        tenant_id       TEXT NOT NULL,
        worker_id       TEXT NOT NULL,
        server_key      TEXT NOT NULL,
        tool_name       TEXT NOT NULL,
        effects         TEXT NOT NULL DEFAULT '{GRANTABLE_EFFECTS}',
        accountable_sub TEXT NOT NULL,
        granted_by      TEXT NOT NULL,
        reason          TEXT NOT NULL DEFAULT '',
        granted_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at      TIMESTAMPTZ NOT NULL,
        revoked_at      TIMESTAMPTZ NULL,
        revoked_by      TEXT NULL
    )
    """,
    # ── named CHECKs (added separately so an existing table also gets them) ──
    f"""
    DO $$ BEGIN
        ALTER TABLE {TABLE_SERVICE_GRANTS} ADD CONSTRAINT
            chk_worker_service_grants_effects
            CHECK (effects = '{GRANTABLE_EFFECTS}');
    EXCEPTION WHEN duplicate_object OR undefined_table THEN NULL;
    END $$
    """,
    f"""
    DO $$ BEGIN
        ALTER TABLE {TABLE_SERVICE_GRANTS} ADD CONSTRAINT
            chk_worker_service_grants_accountable
            CHECK (length(btrim(accountable_sub)) > 0);
    EXCEPTION WHEN duplicate_object OR undefined_table THEN NULL;
    END $$
    """,
    f"""
    DO $$ BEGIN
        ALTER TABLE {TABLE_SERVICE_GRANTS} ADD CONSTRAINT
            chk_worker_service_grants_granted_by
            CHECK (length(btrim(granted_by)) > 0);
    EXCEPTION WHEN duplicate_object OR undefined_table THEN NULL;
    END $$
    """,
    # A revoked row must say WHO revoked it (and vice versa) — the exact iff, so a
    # half-written revoke cannot pass for a live grant or an unattributable one.
    f"""
    DO $$ BEGIN
        ALTER TABLE {TABLE_SERVICE_GRANTS} ADD CONSTRAINT
            chk_worker_service_grants_revoked_iff
            CHECK ((revoked_at IS NULL AND revoked_by IS NULL)
                OR (revoked_at IS NOT NULL AND length(btrim(revoked_by)) > 0));
    EXCEPTION WHEN duplicate_object OR undefined_table THEN NULL;
    END $$
    """,
    # At most ONE live grant per (tenant, worker, server, tool).
    f"CREATE UNIQUE INDEX IF NOT EXISTS uq_worker_service_grants_live ON "
    f"{TABLE_SERVICE_GRANTS} (tenant_id, worker_id, server_key, tool_name) "
    f"WHERE revoked_at IS NULL",
    # Run-time lookup: the hub resolves by (tenant, worker, server) then matches the
    # tool (exact row or the server-wide '*' row) in one indexed read.
    f"CREATE INDEX IF NOT EXISTS idx_worker_service_grants_lookup ON "
    f"{TABLE_SERVICE_GRANTS} (tenant_id, worker_id, server_key) "
    f"WHERE revoked_at IS NULL",
    # Governance review: "what is this person accountable for, and when does it lapse?"
    f"CREATE INDEX IF NOT EXISTS idx_worker_service_grants_accountable ON "
    f"{TABLE_SERVICE_GRANTS} (tenant_id, accountable_sub, expires_at DESC)",
    # ── audit: WHICH identity each tool call was made as (O-6) ───────────────
    "ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS identity_kind TEXT",
    "ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS identity_sub TEXT",
    """
    DO $$ BEGIN
        ALTER TABLE tool_invocations ADD CONSTRAINT chk_tool_invocations_identity_kind
            CHECK (identity_kind IS NULL OR identity_kind IN ('user', 'service'));
    EXCEPTION WHEN duplicate_object OR undefined_table THEN NULL;
    END $$
    """,
)


def statements() -> tuple[str, ...]:
    """Every DDL statement for the licensed service identity, in dependency order."""
    return POSTGRES_WORKER_SERVICE_GRANTS


def apply_postgres(conn) -> None:
    """Apply ``worker_service_grants`` + the tool-invocation identity columns.

    Idempotent, but ORDER-DEPENDENT: it must run AFTER ``mcp_hub``, which owns
    ``tool_invocations``. The two ``ADD COLUMN IF NOT EXISTS`` statements are not
    exception-guarded, so a wrong order fails the pass loudly instead of leaving the
    O-6 audit columns quietly absent (which would make every tool call
    unattributable — the one thing this migration exists to prevent).
    """
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("worker_service_grants schema applied (%d statements)", len(sqls))


__all__ = [
    "GRANTABLE_EFFECTS",
    "POSTGRES_WORKER_SERVICE_GRANTS",
    "TABLE_SERVICE_GRANTS",
    "apply_postgres",
    "statements",
]
