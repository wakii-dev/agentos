"""The ONE seam between a run rejection row and the durable remediation snapshot.

Harness component: **Governance**.

Operation 3 of MR !394 package 2B froze the rejection envelope
(``RunSessionOutcome.remediation_id``); operation 4 landed the durable authority behind it
(the additive ``session_remediations`` table, the pre-revoke snapshot transaction and the
``/session-remediations/*`` routes). This module is the only place the two meet, and it is
the single call site's ONLY dependency on the snapshot store (see
``session_run_gate.build_blocking_rows``).

What the lookup guarantees:

* a non-blank ``remediation_id`` ONLY for a PENDING descriptor — a consumed/expired
  snapshot answers ``None`` rather than a dangling id that would dead-end the CTA. TTL is
  NOT a condition (spec session-rebind-ttl-decouple): a session revoked long ago stays
  repairable, so an overdue pending descriptor still yields its id (the store re-validates
  the closed target union and the integrity hash on ``load``, so completeness is proven,
  not assumed);
* ``None`` for a non-remediable ``action`` (the caller already drops it, but the seam does
  not depend on that);
* it never raises: a store/DB failure degrades to ``None`` so the REFUSAL itself is
  preserved — an unreachable descriptor must not turn a blocked run into a 500.

It is deliberately READ-ONLY. Explaining a refusal never mints, expires or consumes a
descriptor; only the revoke transaction creates one and only the apply consumes it.
"""
from __future__ import annotations

import logging

import psycopg

from .log_redaction import redacted_cause
from .session_run_outcome import REMEDIABLE_ACTIONS, RecommendedAction

logger = logging.getLogger("agentops.runtime.session_remediation_ref")


def pending_remediation_id(
    *,
    tenant_id: str | None,
    session_key: str,
    action: RecommendedAction,
) -> str | None:
    """Remediation id for a remediable blocking session, or ``None`` when the server
    holds no complete pending descriptor."""
    if action not in REMEDIABLE_ACTIONS:
        return None
    if not tenant_id or not session_key:
        # Authority is tenant-scoped; without a tenant there is nothing to authorize.
        return None
    from .session_remediation_store import pending_id_for_session

    try:
        from services.api.config import get_db_url

        from .db_pool import pooled_connection

        dsn = get_db_url()
        if not dsn or not dsn.startswith(("postgresql://", "postgres://")):
            return None
        with pooled_connection(dsn) as conn:
            return pending_id_for_session(
                conn, tenant_id=tenant_id, session_key=session_key
            )
    except (psycopg.Error, OSError, RuntimeError, ValueError) as exc:
        # Store unavailable / row unreadable → the refusal stands, without a CTA.
        # TD-0149: log only the exception TYPE — a psycopg/OS error message here can embed
        # the connection DSN (host/port) or a URL, so ``str(exc)`` must never reach the log.
        logger.warning(
            "remediation lookup failed (tenant=%s session=%s action=%s exception_type=%s)",
            tenant_id, session_key, action.value, redacted_cause(exc),
        )
        return None


__all__ = ["pending_remediation_id"]
