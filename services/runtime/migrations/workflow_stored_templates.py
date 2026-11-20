"""``workflow_stored_templates`` — a workflow file input kept ONCE by its owner (spec
``hr-12-bhxh-decrease-resigned`` R-11 / R-12, T-16).

A workflow input of type ``file`` declared ``"stored": true`` may have its workbook
uploaded once on the workflow settings page; every run that does not supply its own
file uses the newest ``active`` version. One row per (tenant, workflow, input, version):
replacing the file is a NEW version, the older rows stay (soft-delete by ``status`` —
never a hard delete, so the version a past run used stays readable for audit).

* ``object_key`` — the MinIO object, under
  ``tenants/{tenant}/workflow-templates/{workflow}/{input}/v{version}/`` (tenant-scoped,
  so the worker's ``require_tenant_scoped_key`` check holds for it too).
* ``header_fingerprint`` — per marker sheet, the cell values of the header block above
  the marker row (R-12); ``header_digest`` is its sha256. A run whose template differs
  stops and names the first differing cell.
* ``role`` (spec ``run-input-sample-file`` AD-1) — ``stored`` (the file runs use) or
  ``sample`` (a sample file a run form offers for download, object under
  ``…/{input}/sample/v{version}/``; never read by a run). Versions are numbered per role.

Idempotent (``IF NOT EXISTS``); requires ``workflows`` (core DDL) — its absence means
the order is wrong and must fail loudly.
"""
from __future__ import annotations

from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS workflow_stored_templates (
        template_id        TEXT PRIMARY KEY,                    -- 'wst_' + 16 hex
        tenant_id          TEXT NOT NULL,
        workflow_id        TEXT NOT NULL REFERENCES workflows(id),
        input_name         TEXT NOT NULL,
        version            INTEGER NOT NULL CHECK (version >= 1),
        object_key         TEXT NOT NULL,
        filename           TEXT NOT NULL,
        size_bytes         BIGINT NOT NULL CHECK (size_bytes >= 0),
        content_sha256     TEXT NOT NULL,
        header_fingerprint JSONB NOT NULL DEFAULT '{}'::jsonb,
        header_digest      TEXT NOT NULL,
        uploaded_by        TEXT NOT NULL,
        uploaded_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        status             TEXT NOT NULL DEFAULT 'active'
                           CONSTRAINT chk_workflow_stored_templates_status
                           CHECK (status IN ('active', 'archived')),
        CONSTRAINT chk_workflow_stored_templates_fingerprint_object
                   CHECK (jsonb_typeof(header_fingerprint) = 'object')
    )
    """,
    # Spec ``run-input-sample-file`` AD-1: ``role`` separates the file a run USES
    # (``stored``) from the sample a run form offers for download (``sample``) — rows that
    # existed before the column are ``stored``, so their behaviour is unchanged.
    "ALTER TABLE workflow_stored_templates "
    "ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'stored'",
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint
                       WHERE conname = 'chk_workflow_stored_templates_role'
                         AND conrelid = 'workflow_stored_templates'::regclass) THEN
            ALTER TABLE workflow_stored_templates
                ADD CONSTRAINT chk_workflow_stored_templates_role
                CHECK (role IN ('stored', 'sample'));
        END IF;
    END $$
    """,
    # Version numbering + "newest version" are per role: create the role-aware indexes,
    # then drop the role-less ones they replace (both steps no-ops on a second apply).
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_workflow_stored_templates_role_version "
    "ON workflow_stored_templates (tenant_id, workflow_id, input_name, role, version)",
    "CREATE INDEX IF NOT EXISTS idx_workflow_stored_templates_role_latest "
    "ON workflow_stored_templates (tenant_id, workflow_id, input_name, role, version DESC) "
    "WHERE status = 'active'",
    "DROP INDEX IF EXISTS uq_workflow_stored_templates_version",
    "DROP INDEX IF EXISTS idx_workflow_stored_templates_latest",
    *tenant_rls_statements("workflow_stored_templates"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its indexes and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
