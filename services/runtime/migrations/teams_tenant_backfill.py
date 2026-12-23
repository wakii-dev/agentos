"""Teams tenant backfill — repair legacy NULL/username tenant tags.

Two since-fixed bugs left bad tenant data that the STRICT multi-tenant filters
now hide (so old team drafts vanish from /workflows/drafts and old activated
workflows from /templates):

  Bug A — tenant fell back to the USERNAME (pre Stage-3H ``tenant_of`` fail-closed,
    ~before 2026-05-28). ``team_sessions.tenant_id`` was stamped with the username
    (e.g. ``finance.lead``) instead of the chain (``fptshop``). list_by_owner now
    filters by the real chain → those drafts are invisible.
  Bug B — ``activate_workflow`` did not stamp ``workflows.tenant_id`` at all
    (pre ``3b2f557``, ~before 2026-06-06) → NULL. The strict ``tenant_id = tenant_of(p)``
    filter on /templates never serves NULL → those activated teams are invisible.

Both are fixed forward (tenant_of fail-closed from the chain claim; activate stamps
the chain). This migration repairs the EXISTING rows so the items reappear. The
company prod env (deployed 2026-05-26) is squarely in the bug window, so this runs
there too.

Idempotent + conservative (only touches bad rows; never re-touches a valid chain):
  1. team_sessions: a tenant_id that is NOT a valid chain is a leaked username →
     map to its chain. The realm's two chains are ``fptshop`` + ``long_chau``;
     ``long_chau`` users are ``longchau.*`` / ``long_chau.*`` and ``admin.platform``
     (realm attribute), everything else (finance/hr/legal/builder/…) is ``fptshop``.
  2. workflows: a NULL-tenant NON-ARCHIVED workflow is linked back to its
     originating session (the session blob references the activated ``wf_…`` id) and
     inherits that session's (now-repaired) chain. Archived rows are left NULL
     (not served anyway — repairing them would be churn with no user benefit).

Postgres-only (the SQLite TestStore self-heals its own schema). tenant_id is bound
as TEXT throughout (recall the int-into-BOOLEAN / type-cast class — psycopg does
not implicitly cast).
"""
from __future__ import annotations

_VALID_CHAINS = ("fptshop", "long_chau")

POSTGRES_TEAMS_TENANT_BACKFILL = [
    # 1) team_sessions: leaked-username tenant → chain. Conservative mapping:
    #    long_chau for longchau.*/long_chau.*/admin.platform, else fptshop.
    #    Only touches rows whose tenant_id is not already a valid chain (idempotent).
    """
    UPDATE team_sessions
       SET tenant_id = CASE
             WHEN tenant_id ILIKE 'longchau%%'
               OR tenant_id ILIKE 'long\\_chau%%'
               OR tenant_id = 'admin.platform'
             THEN 'long_chau'
             ELSE 'fptshop'
           END
     WHERE tenant_id IS NOT NULL
       AND tenant_id NOT IN ('fptshop', 'long_chau')
    """,
    # 2) workflows: NULL-tenant non-archived → the chain of the linked session.
    #    The session blob (data) references the activated workflow id, so we match
    #    on it. Only sessions that now carry a valid chain are used as the source.
    #    Idempotent: re-running matches nothing (no NULL non-archived left to link).
    #    Wrapped in exception handler: workflows table may not exist on fresh DB.
    "DO $$ BEGIN UPDATE workflows w SET tenant_id = (SELECT s.tenant_id FROM team_sessions s WHERE s.tenant_id IN ('fptshop', 'long_chau') AND s.data::text LIKE '%' || w.id || '%' LIMIT 1) WHERE w.tenant_id IS NULL AND w.status <> 'archived' AND EXISTS (SELECT 1 FROM team_sessions s2 WHERE s2.tenant_id IN ('fptshop', 'long_chau') AND s2.data::text LIKE '%' || w.id || '%'); EXCEPTION WHEN undefined_table OR undefined_column OR invalid_text_representation THEN NULL; END $$;",
]


def apply_postgres(conn) -> None:
    """Repair legacy team_sessions/workflows tenant tags. Idempotent."""
    with conn.cursor() as cur:
        for sql in POSTGRES_TEAMS_TENANT_BACKFILL:
            cur.execute(sql)
    conn.commit()
