"""Lower-case any legacy ``portal_catalog.source_system`` slug (TD-0078).

``POST /portal-catalog`` has always STORED the slug lowercased, but the session lanes
(``/sessions/start``, capture, the identity resolver) used to look it up WITHOUT folding
case — so a mixed-case ``source_system`` missed the case-sensitive
``WHERE source_system=%s`` lookup and the session degraded to ``unknown``/``UNPROBEABLE``.
The code fix normalizes at both the write door and every lookup; this step CONVERGES any
pre-existing non-lowercase catalog rows so the stored data matches the invariant too.

Idempotent + PG-only + guarded:

* Runs only when the table exists (``to_regclass``) — no-op on a not-yet-created catalog.
* Updates ONLY rows whose slug is not already lowercase
  (``source_system <> lower(source_system)``), so a second run changes ZERO rows.
* Skips a row whose lowercased twin already exists for the SAME tenant — the primary key
  is ``(tenant_id, source_system)`` (TD-0140), so blindly lowercasing a duplicate would
  raise a ``UniqueViolation`` mid-migration. The canonical lowercase row already serves
  every normalized lookup, so leaving the mixed-case orphan is safe (it was already dead
  to the case-folded lookup) and non-destructive — no ``DELETE`` here.

Like ``sessions_policy_backfill`` and ``portal_catalog_tenant``, no statement is wrapped in
an exception swallower: a lock timeout must fail the deploy loudly, not report success over
a half-converged catalog.
"""
from __future__ import annotations

# One pass converges; the guard makes it a one-time, collision-safe UPDATE.
LOWERCASE_SQL = """
UPDATE portal_catalog p
   SET source_system = lower(p.source_system),
       updated_at    = NOW()
 WHERE p.source_system <> lower(p.source_system)
   AND NOT EXISTS (
       SELECT 1 FROM portal_catalog q
        WHERE q.tenant_id = p.tenant_id
          AND q.source_system = lower(p.source_system)
   )
"""


def apply_postgres(conn) -> int:
    """Lowercase legacy non-lowercase catalog slugs. Returns the number of rows changed."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_class WHERE oid = to_regclass('portal_catalog')")
        if cur.fetchone() is None:  # pragma: no cover - base schema creates it first
            return 0
        cur.execute(LOWERCASE_SQL)
        changed = cur.rowcount
    conn.commit()
    return changed
