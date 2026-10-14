"""Persistence for ``session_remediations`` — the snapshot store.

Harness component: **Governance**.

Every function here takes an EXISTING connection so the caller owns the transaction
boundary: the pre-revoke snapshot, the revoke and the unbind are one atomic unit, and so
are the apply's re-point and the descriptor's consumption. Nothing in this module commits
or rolls back on its own.

Invariants enforced here (in addition to the schema's named checks):

* immutable columns are never UPDATEd — request-path writes are the INSERT and one-time
  ``pending → applied`` consumption; no public clock-based state transition exists;
* every load re-validates the closed target union and integrity hash, so a row that was
  tampered with (or written by a future/rolled-back version) fails loudly;
* TTL never gates consumability: ``expires_at`` is audit/forensic metadata. A migration
  restores one original legacy ``expired`` row when safe and marks duplicate history so it
  cannot later revive; every current ``pending`` row remains usable until applied.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

from .session_remediation import (
    SessionRemediation,
    RemediationState,
    normalize_targets,
    target_payload,
)

logger = logging.getLogger("agentops.runtime.session_remediation_store")

_COLUMNS = (
    "remediation_id, tenant_id, owner_subject, action, state, source_session_key, "
    "source_system, binding_targets, return_to, target_set_hash, created_at, expires_at, "
    "applied_at, destination_session_key"
)


class RemediationStateError(RuntimeError):
    """A stored descriptor cannot be used as asked (already applied / expired / stale)."""


def insert_pending(conn, descriptor: SessionRemediation) -> str:
    """Insert the immutable PENDING snapshot. Returns the remediation id.

    The partial unique index ``uq_session_remediations_pending`` makes a second live
    descriptor for the same ``(tenant_id, source_session_key)`` impossible; a concurrent
    duplicate raises ``psycopg.errors.UniqueViolation``, which the caller treats as a
    failure of the whole revoke (fail-closed, never a second grant).
    """
    if descriptor.state is not RemediationState.PENDING:
        raise RemediationStateError("only a pending descriptor may be inserted")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO session_remediations ("
            "remediation_id, tenant_id, owner_subject, action, state, source_session_key, "
            "source_system, binding_targets, return_to, target_set_hash, created_at, "
            "expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                descriptor.remediation_id,
                descriptor.tenant_id,
                descriptor.owner_subject,
                descriptor.action.value,
                descriptor.state.value,
                descriptor.source_session_key,
                descriptor.source_system,
                Jsonb(target_payload(descriptor.binding_targets)),
                descriptor.return_to,
                descriptor.target_set_hash,
                descriptor.created_at,
                descriptor.expires_at,
            ),
        )
    return descriptor.remediation_id


def _is_uuid(remediation_id: str) -> bool:
    """Guard the UUID column: a malformed id must be a clean 404, never a 500.

    ``WHERE remediation_id = %s`` on a UUID column raises
    ``InvalidTextRepresentation`` for a non-UUID string, which would surface as an
    unexpected 500 for what is really "no such descriptor".
    """
    from uuid import UUID

    try:
        UUID(str(remediation_id))
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def load(conn, remediation_id: str, *, for_update: bool = False) -> tuple | None:
    """``(descriptor, applied_at, destination_session_key)`` or ``None`` when absent.

    ``for_update=True`` row-locks the descriptor for the apply transaction. The row is
    re-validated through the model, so a corrupt/unknown target shape raises rather than
    being repaired blindly.
    """
    if not _is_uuid(remediation_id):
        return None
    suffix = " FOR UPDATE" if for_update else ""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_COLUMNS} FROM session_remediations WHERE remediation_id = %s{suffix}",
            (remediation_id,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return _hydrate(row)


def pending_id_for_session(
    conn, *, tenant_id: str, session_key: str
) -> str | None:
    """The resolvable descriptor id for a session, or ``None``.

    "Resolvable" = ``state='pending'`` (i.e. not yet consumed). TTL is intentionally NOT a
    condition: a login session that was revoked but never re-bound must stay repairable
    regardless of how long ago it was revoked (spec session-rebind-ttl-decouple). Elapsed
    time is not an authorization signal — the apply route re-checks role + tenant + owner +
    portal + destination liveness on every consumption, so identity is what gates a repair.
    Read-only on purpose: the run-gate seam must never mutate state while merely explaining
    a refusal.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT remediation_id FROM session_remediations "
            "WHERE tenant_id = %s AND source_session_key = %s AND state = 'pending' "
            "ORDER BY created_at DESC LIMIT 1",
            (tenant_id, session_key),
        )
        row = cur.fetchone()
    if row is None:
        return None
    value = row["remediation_id"] if isinstance(row, dict) else row[0]
    return str(value) if value else None


def mark_applied(
    conn, remediation_id: str, *, destination_session_key: str, now: datetime | None = None
) -> None:
    """One-time consumption: ``pending → applied`` with the destination recorded.

    Guarded by ``state = 'pending'`` in the WHERE clause, so a replay that raced past the
    read-time check still affects zero rows and raises here (the caller rolls the whole
    apply back and answers ``409 REMEDIATION_ALREADY_APPLIED``).
    """
    moment = now or datetime.now(timezone.utc)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE session_remediations SET state = 'applied', applied_at = %s, "
            "destination_session_key = %s "
            "WHERE remediation_id = %s AND state = 'pending'",
            (moment, destination_session_key, remediation_id),
        )
        if (cur.rowcount or 0) != 1:
            raise RemediationStateError(
                f"remediation {remediation_id} was not pending at consumption time"
            )


def _hydrate(row) -> tuple:
    """Row → ``(SessionRemediation, applied_at, destination_session_key)``."""
    def value(key: str, index: int):
        return row[key] if isinstance(row, dict) else row[index]

    raw_targets = value("binding_targets", 7)
    descriptor = SessionRemediation(
        remediation_id=str(value("remediation_id", 0)),
        action=str(value("action", 3)),
        state=str(value("state", 4)),
        tenant_id=str(value("tenant_id", 1)),
        owner_subject=str(value("owner_subject", 2)),
        source_session_key=str(value("source_session_key", 5)),
        source_system=str(value("source_system", 6)),
        # Re-validated through the closed union; an unknown owner_kind/extra field or a
        # hash mismatch raises instead of driving a repair on a shape we cannot vouch for.
        binding_targets=normalize_targets(raw_targets),
        return_to=str(value("return_to", 8)),
        created_at=value("created_at", 10),
        expires_at=value("expires_at", 11),
        target_set_hash=str(value("target_set_hash", 9)).strip(),
    )
    return descriptor, value("applied_at", 12), value("destination_session_key", 13)


__all__ = [
    "RemediationStateError",
    "insert_pending",
    "load",
    "mark_applied",
    "pending_id_for_session",
]
