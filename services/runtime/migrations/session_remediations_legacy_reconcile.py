"""Reconcile durable legacy ``expired`` remediation snapshots losslessly.

Before TTL was removed from authorization, the request path durably swept overdue
``pending`` descriptors to ``expired``.  Those rows still contain the only complete,
immutable pre-revoke target snapshot, including direct-agent delegation fields already
deleted from the owner table.  Reconstructing from current rows is therefore lossy.

This idempotent migration restores at most one ORIGINAL snapshot per
``(tenant_id, source_session_key)``: the oldest by ``created_at``, then UUID.  A current
``pending`` or ``applied`` competitor wins and no expired row is restored.  Every legacy
expired row considered is stamped ``legacy_reconciled_at`` so duplicate losers cannot be
revived on a later pod boot after the winner is consumed.  Only lifecycle metadata is
changed; target JSON/hash, authority, counts and audit timestamps are never rewritten.
"""
from __future__ import annotations


POSTGRES_DDL = [
    "ALTER TABLE session_remediations "
    "ADD COLUMN IF NOT EXISTS legacy_reconciled_at TIMESTAMPTZ NULL",
]

_RESTORE_OLDEST = """
WITH winners AS (
    SELECT DISTINCT ON (r.tenant_id, r.source_session_key)
           r.remediation_id
    FROM session_remediations r
    WHERE r.state = 'expired'
      AND r.legacy_reconciled_at IS NULL
      AND NOT EXISTS (
          SELECT 1
          FROM session_remediations active
          WHERE active.tenant_id = r.tenant_id
            AND active.source_session_key = r.source_session_key
            AND active.state IN ('pending', 'applied')
      )
      AND NOT EXISTS (
          SELECT 1
          FROM session_remediations seen
          WHERE seen.tenant_id = r.tenant_id
            AND seen.source_session_key = r.source_session_key
            AND seen.legacy_reconciled_at IS NOT NULL
      )
    ORDER BY r.tenant_id, r.source_session_key, r.created_at, r.remediation_id
)
UPDATE session_remediations restored
SET state = 'pending', legacy_reconciled_at = CURRENT_TIMESTAMP
FROM winners
WHERE restored.remediation_id = winners.remediation_id
  AND restored.state = 'expired'
  AND restored.legacy_reconciled_at IS NULL
"""

_MARK_LEGACY_LOSERS_AND_SKIPS = """
UPDATE session_remediations
SET legacy_reconciled_at = CURRENT_TIMESTAMP
WHERE state = 'expired'
  AND legacy_reconciled_at IS NULL
"""


def apply_postgres(conn) -> None:
    """Apply the marker column and one-time reconciliation atomically.

    ``SHARE ROW EXCLUSIVE`` blocks concurrent writers while winner selection and loser
    marking run, so the partial unique pending index can never race a new pending insert.
    Re-running changes zero rows because every legacy candidate has a reconciliation mark.
    """
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
        cur.execute("LOCK TABLE session_remediations IN SHARE ROW EXCLUSIVE MODE")
        cur.execute(_RESTORE_OLDEST)
        cur.execute(_MARK_LEGACY_LOSERS_AND_SKIPS)
        cur.execute(
            "SELECT 1 FROM pg_attribute "
            "WHERE attrelid = to_regclass('session_remediations') "
            "AND attname = %s AND attnum > 0 AND NOT attisdropped",
            ("legacy_reconciled_at",),
        )
        if cur.fetchone() is None:
            raise RuntimeError(
                "session_remediations.legacy_reconciled_at is absent after reconciliation"
            )
    conn.commit()


__all__ = ["POSTGRES_DDL", "apply_postgres"]
