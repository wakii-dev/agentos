"""Versioned destination-session snapshot for atomic remediation apply.

Harness components: **Validation** (proof belongs to the row that was probed) and
**Orchestration** (re-check that proof under a row lock before mutation).

A browser liveness probe is deliberately outside database locks.  This module captures
all authority/state/version fields before that probe and reads the same shape ``FOR
UPDATE`` in the mutation transaction.  Callers compare the two snapshots and fail closed
when any field changed; ``credential_generation`` is the credential-version authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class DestinationSessionSnapshot:
    """Authority and liveness-version state of one tenant-scoped session row."""

    key: str
    tenant_id: str
    actor: str | None
    source_system: str | None
    revoked: bool
    status: str | None
    expires_at: datetime | None
    expiry_elapsed: bool
    credential_generation: int

    @property
    def metadata_ready(self) -> bool:
        """Metadata preconditions required before browser proof can be authoritative."""
        return not self.revoked and not self.expiry_elapsed and self.status == "captured"


def load_destination_snapshot(
    conn, *, session_key: str, tenant_id: str, for_update: bool = False
) -> DestinationSessionSnapshot | None:
    """Read a destination in ``tenant_id``; optionally lock it for the caller's txn.

    The expiry verdict is computed by PostgreSQL in each phase, so a deadline crossed
    while the browser probe ran is observed even when the stored timestamp did not
    change.  The optional lock is used only in phase 3, never during the long probe.
    """
    suffix = " FOR UPDATE" if for_update else ""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT key, tenant_id, actor, source_system, revoked, status, expires_at, "
            "(expires_at IS NOT NULL AND expires_at < CURRENT_TIMESTAMP) AS expiry_elapsed, "
            "COALESCE(credential_generation, 0) AS credential_generation "
            "FROM sessions WHERE key = %s AND tenant_id = %s" + suffix,
            (session_key, tenant_id),
        )
        row = cur.fetchone()
    if row is None:
        return None

    def value(name: str, index: int):
        return row[name] if isinstance(row, dict) else row[index]

    generation = value("credential_generation", 8)
    return DestinationSessionSnapshot(
        key=str(value("key", 0)),
        tenant_id=str(value("tenant_id", 1)),
        actor=value("actor", 2),
        source_system=value("source_system", 3),
        revoked=bool(value("revoked", 4)),
        status=value("status", 5),
        expires_at=value("expires_at", 6),
        expiry_elapsed=bool(value("expiry_elapsed", 7)),
        credential_generation=int(generation or 0),
    )


def changed_destination_fields(
    before: DestinationSessionSnapshot,
    after: DestinationSessionSnapshot,
) -> frozenset[str]:
    """Exact authority/state/version drift between probe start and phase 3."""
    fields = (
        "key",
        "tenant_id",
        "actor",
        "source_system",
        "revoked",
        "status",
        "expires_at",
        "expiry_elapsed",
        "credential_generation",
    )
    return frozenset(name for name in fields if getattr(before, name) != getattr(after, name))


__all__ = [
    "DestinationSessionSnapshot",
    "changed_destination_fields",
    "load_destination_snapshot",
]
