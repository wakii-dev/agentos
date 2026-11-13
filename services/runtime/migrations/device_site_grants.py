"""``device_site_grants`` — "this person lets their machine READ this site" (spec
cowork-sheet-row-enrich H9, OQ-8/OQ-11).

Reading a page in the person's own Chrome is allowed only on an origin that is in the
tenant's ``portal_catalog`` OR that THIS person granted here. One row = one consent,
per person × origin (never per tenant, never per device): the policy pack of a
machine carries its owner's live ``read`` grants, and only for jobs whose effect is
``read``.

* ``grant_id`` — ``'dsg_' + 16 hex``, server-minted.
* ``origin``   — ``scheme://host[:port]`` exactly (no path / query / fragment): the
  host compares the origin of every ``navigate`` URL against it. The named CHECK
  refuses anything with a path so a malformed grant fails at write time, not as a
  silent miss on the machine.
* ``scope``    — ``read`` only (vocabulary in ``_status_vocab``).
* ``revoked_at`` — soft-delete: a revoked grant stays for audit; the partial unique
  index allows ONE live grant per (tenant, person, origin) and a fresh one after a
  revoke.

Idempotent (``IF NOT EXISTS``); standalone tenant table (declarative RLS).
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS device_site_grants (
        grant_id    TEXT PRIMARY KEY,                         -- 'dsg_' + 16 hex
        tenant_id   TEXT NOT NULL,
        user_sub    TEXT NOT NULL,
        origin      TEXT NOT NULL,
        scope       TEXT NOT NULL DEFAULT 'read'
                    {_chk('device_site_grants', 'scope')},
        granted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        revoked_at  TIMESTAMPTZ,
        CONSTRAINT chk_device_site_grants_origin
            CHECK (origin ~ '^https?://[^/?#[:space:]]+$')
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_device_site_grants_active "
    "ON device_site_grants (tenant_id, user_sub, origin) WHERE revoked_at IS NULL",
    *tenant_rls_statements("device_site_grants"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its index and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
