"""Backfill the persisted probe policy on legacy sessions from the portal catalog.

A 2026-07-27 regression audit measured every existing session carrying a blank
``success_pattern``. The typed session probe types a blank policy as
``unknown/INVALID_POLICY``, and an unknown outcome now REFUSES interactive runs, Mode-B
trials and scheduled firings — so without this step every pre-existing login session
stops being usable at the moment the new code is deployed.

Two independent layers close that, deliberately:

* ``session_vault_probe.probe_context`` resolves the policy from the catalog at read time,
  so a session is probeable even if this backfill never ran (and stays fail-closed when
  the catalog has no pattern either).
* This step CONVERGES the stored rows, so ``sessions.success_pattern`` /
  ``target_url`` / ``target_source`` stop being permanently empty and the read-time
  fallback becomes belt-and-braces rather than load-bearing.

Idempotent and non-destructive: it only fills values that are absent or blank, only where
the catalog actually has one, and never overwrites a value a session already carries. A
second run updates zero rows.

Two traps this SQL is written to avoid (both reproduced on real PostgreSQL, 2026-07-27
senior review):

* **False provenance.** ``target_source`` describes where the *target URL* came from
  (``session_identity``: ``catalog`` | ``explicit`` | ``captured`` | ``none``), NOT where
  the pattern came from. A row that carries its OWN target must therefore keep an
  unrecorded provenance rather than be stamped ``catalog`` just because its pattern was
  filled — otherwise the row asserts the target came from a catalog it never read.
* **Non-convergence.** Every predicate in ``WHERE`` must be one the ``SET`` can actually
  satisfy. A blank/whitespace ``portal_catalog.login_url`` (the write door does not
  validate it — ledger TD-0079) cannot fill ``target_url``, so keying the predicate on
  "target is blank" alone made the same rows match on EVERY pod boot: an endless rewrite
  of a hot table instead of a one-time convergence.
"""
from __future__ import annotations

# One pass converges; the predicate is exactly "a column this UPDATE can still fill".
#   * pattern  — fillable when the row's is blank (the catalog's is non-blank per WHERE);
#   * target   — fillable when the row's is blank AND the catalog has a usable login_url;
#   * provenance — only ever ``catalog`` in the case where the TARGET came from the
#     catalog, which is subsumed by the target predicate. A row with its own target keeps
#     ``target_source`` NULL, which ``session_outcome._target_source_of`` types as the
#     closed ``none`` sentinel and ``resolve_inherited_identity`` re-derives from evidence.
BACKFILL_SQL = """
UPDATE sessions s
   SET success_pattern = COALESCE(NULLIF(btrim(s.success_pattern), ''),
                                  NULLIF(btrim(pc.success_pattern), '')),
       target_url      = COALESCE(NULLIF(btrim(s.target_url), ''),
                                  NULLIF(btrim(pc.login_url), '')),
       target_source   = COALESCE(NULLIF(btrim(s.target_source), ''),
                                  CASE WHEN NULLIF(btrim(s.target_url), '') IS NULL
                                            AND NULLIF(btrim(pc.login_url), '') IS NOT NULL
                                       THEN 'catalog' END)
  FROM portal_catalog pc
 WHERE pc.source_system = s.source_system
   -- TD-0140: the catalog is per-tenant. Without this the UPDATE would join a session
   -- against EVERY tenant's copy of its portal and converge it to an arbitrary one —
   -- writing another tenant's probe target and ALIVE oracle into the session row.
   AND pc.tenant_id = s.tenant_id
   -- A revoked session is refused by the metadata gate before the policy gate ever
   -- runs, so converging it writes columns nobody reads (2026-07-27 review residual,
   -- TD-0137a). Narrowing the UPDATE keeps the write set to rows this can help.
   AND s.revoked IS NOT TRUE
   AND NULLIF(btrim(pc.success_pattern), '') IS NOT NULL
   AND (NULLIF(btrim(s.success_pattern), '') IS NULL
        OR (NULLIF(btrim(s.target_url), '') IS NULL
            AND NULLIF(btrim(pc.login_url), '') IS NOT NULL))
"""


def apply_postgres(conn) -> int:
    """Fill blank policy columns from the catalog. Returns the number of rows changed."""
    with conn.cursor() as cur:
        cur.execute(BACKFILL_SQL)
        changed = cur.rowcount
    conn.commit()
    return changed
