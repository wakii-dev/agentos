"""``workflow_param_sets`` — the rows a map step iterates (spec teach-recorded-workflow-e2e
D-7 / D-14, R-7).

A map node in a compiled workflow says ``"over": {"param_set_id": "wps_…"}``: the
list it fans out over is DATA, edited in the form or by chat, never baked into the
workflow definition. One row per (tenant, workflow, step) is ``active``; an edit
that replaces the list archives the old row and inserts a new one (soft-delete by
``status``, so every earlier list stays readable for audit).

* ``rows`` — a JSON array of values shaped by the recording's typed param schema.
  NEVER a secret (passwords live in the person's browser profile, not here); the
  named CHECK refuses anything that is not an array.
* ``login_policy`` — ``fresh`` (each row logs in with its own account, so each row
  gets its own isolated browser profile) | ``shared`` (one login serves every row).

Vocabularies come from ``_status_vocab`` (named CHECKs). Idempotent (``IF NOT
EXISTS``); requires ``workflows`` (core DDL) — its absence means the order is wrong
and must fail loudly.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS workflow_param_sets (
        param_set_id  TEXT PRIMARY KEY,                       -- 'wps_' + 16 hex
        tenant_id     TEXT NOT NULL,
        workflow_id   TEXT NOT NULL REFERENCES workflows(id),
        step_id       TEXT NOT NULL,                          -- the map node id
        rows          JSONB NOT NULL DEFAULT '[]'::jsonb,
        login_policy  TEXT NOT NULL DEFAULT 'fresh'
                      {_chk('workflow_param_sets', 'login_policy')},
        status        TEXT NOT NULL DEFAULT 'active'
                      {_chk('workflow_param_sets', 'status')},
        created_by    TEXT NOT NULL,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_by    TEXT,
        updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT chk_workflow_param_sets_rows_array CHECK (jsonb_typeof(rows) = 'array')
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_workflow_param_sets_active_step "
    "ON workflow_param_sets (tenant_id, workflow_id, step_id) WHERE status = 'active'",
    "CREATE INDEX IF NOT EXISTS idx_workflow_param_sets_workflow "
    "ON workflow_param_sets (tenant_id, workflow_id, created_at DESC)",
    *tenant_rls_statements("workflow_param_sets"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its indexes and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
