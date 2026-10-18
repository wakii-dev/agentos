"""Additive column: ``edge_pairings.display_name`` (spec v3-device-execution O-1).

Why this exists as its own module
---------------------------------
``contracts/openapi/agentos-core.yaml`` declares ``DevicePairingCreate`` with a
required ``display_name``, and the Cowork host sends the machine's hostname there
(``apps/cowork/src-tauri/src/device.rs::suggested_display_name``). The enrolment
request that follows carries **no** name — only ``{pairing_token,
pubkey_ed25519, os_info, proof}`` — so the name a person chose when they pressed
"Liên kết máy này" has to survive on the pairing row until the machine redeems
it. Without this column that name is silently dropped and the device list shows
an operating-system family instead of "Máy của Khôi" (O-1: *"máy hiện trong
Portal (tên, trạng thái online)"*).

Kept out of ``_core_ddl_edge.py`` deliberately: that module is the CREATE TABLE
statement list owned by the core DDL entrypoint, and this slice does not own it.
An additive, idempotent ALTER in its own module is the same shape the sibling
slices used (``worker_members``, ``worker_service_grants``) and leaves the
registry a one-line wiring change.

Idempotent by construction (``ADD COLUMN IF NOT EXISTS``), so the two-pass
migration run is a no-op on the second pass.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.runtime.migrations.edge_pairing_display")

#: One statement, additive, with a default so the NOT NULL is satisfiable on a
#: table that already has rows.
STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE edge_pairings "
    "ADD COLUMN IF NOT EXISTS display_name TEXT NOT NULL DEFAULT ''",
)


def apply_postgres(conn) -> None:
    """Apply the additive column. Safe to call repeatedly and concurrently.

    A missing ``edge_pairings`` table is NOT papered over: the core DDL creates
    it, so its absence means the migration order is wrong and that has to fail
    loudly rather than leave the pairing surface half-shaped.
    """
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)
    logger.debug("edge_pairings.display_name ensured")


__all__ = ["STATEMENTS", "apply_postgres"]
