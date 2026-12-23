"""``user_domain_assignments`` table (role-parameterization P0, spec
``docs/specs/role-parameterization.html`` §D-3).

Who may act in WHICH domain at WHICH skill_type rank — the data half of the
parameterized RBAC model (the skill_type vocabulary stays in code:
``services.api.role_skill_types``). No seed: rows are written by the admin
assignment UI (P2) and the Keycloak→assignments migration script (P2). Until
then the table is empty and the dual-read evaluator derives "virtual"
assignments from legacy JWT composite roles, so behaviour is unchanged.

SECURITY: NOT the tenant boundary — ``tenant_id`` here is an AND-narrowing
denormalization; the request tenant always comes from the verified JWT
``chain`` claim (``auth.tenant_of``). A row can only ever narrow, never widen,
what the token allows. Missing rows = DENY under the new model (fail-closed).

Idempotent (CREATE TABLE/INDEX IF NOT EXISTS); skill_type CHECK mirrors
``ROLE_ARCHETYPES`` — extending the vocabulary is a deliberate code+DDL MR.
"""
from __future__ import annotations

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS user_domain_assignments (
        username    TEXT NOT NULL,
        tenant_id   TEXT NOT NULL,
        domain_id   TEXT NOT NULL REFERENCES domains(slug) ON DELETE CASCADE,
        skill_type   TEXT NOT NULL CHECK (
            skill_type IN ('lead', 'operator', 'approver', 'auditor', 'builder')),
        created_by  TEXT NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (username, tenant_id, domain_id, skill_type)
    )
    """,
    # The evaluator hot path: all assignments for (username, tenant).
    """
    CREATE INDEX IF NOT EXISTS idx_uda_user_tenant
        ON user_domain_assignments (username, tenant_id)
    """,
    # Admin UI listing: who is assigned to a domain (per tenant).
    """
    CREATE INDEX IF NOT EXISTS idx_uda_tenant_domain
        ON user_domain_assignments (tenant_id, domain_id)
    """,
)


def apply_postgres(conn) -> None:
    """Apply the assignments DDL. Idempotent; runs AFTER the domains migration
    (the FK references ``domains.slug``)."""
    with conn.cursor() as cur:
        for ddl in _DDL:
            cur.execute(ddl)
    conn.commit()
