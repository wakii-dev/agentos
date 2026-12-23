"""Workflow name backfill — restore real team names on legacy activated workflows.

Symptom: an activated team (e.g. "Đối soát hoá đơn v15") shows on /templates under
a GENERIC name like "finance"/"ops" — all legacy activated workflows collide on the
domain word, so users can't tell them apart.

Root cause (legacy, fixed forward): ``activate_workflow`` used
``name = analysis.process_name or analysis.domain_detected or name`` → it took the
DETECTED DOMAIN as the workflow name, ignoring the user-confirmed team name. MR86
fixed it forward (``name = workflow_name or name`` — the user's confirmed name), so
NEW activations are named correctly. This repairs the existing rows.

Precise filter: the bug set ``name == domain``, so a non-archived workflow whose
``name`` equals its ``domain`` is exactly a mis-named activation. We restore the
name from the ORIGINATING team session (the session blob references the activated
``wf_…`` id; the session's top-level ``name`` is the user's team name). Seed
templates + builder-named workflows have descriptive names (``name != domain``) so
they are never touched.

Postgres-only (the SQLite TestStore self-heals separately). Idempotent: after the
rename ``name != domain`` so a re-run matches nothing. Runs on boot → also repairs
the company prod env (deployed 2026-05-26, in the bug window).
"""
from __future__ import annotations

POSTGRES_WORKFLOW_NAME_BACKFILL = [
    # Restore name from the originating session's top-level name. Only non-archived
    # workflows whose name == domain (the legacy domain-as-name bug), and only when
    # the linked session carries a non-empty, different name.
    # Wrapped in exception handler: workflows table may not exist on fresh DB.
    "DO $$ BEGIN UPDATE workflows w SET name = s.data::jsonb->>'name' FROM team_sessions s WHERE w.status <> 'archived' AND w.name = w.domain AND s.data::text LIKE '%' || w.id || '%' AND (s.data::jsonb->>'name') IS NOT NULL AND (s.data::jsonb->>'name') <> '' AND (s.data::jsonb->>'name') <> w.name; EXCEPTION WHEN undefined_table OR undefined_column OR invalid_text_representation THEN NULL; END $$;",
]


def apply_postgres(conn) -> None:
    """Restore real team names on legacy domain-named activated workflows. Idempotent."""
    with conn.cursor() as cur:
        for sql in POSTGRES_WORKFLOW_NAME_BACKFILL:
            cur.execute(sql)
    conn.commit()
