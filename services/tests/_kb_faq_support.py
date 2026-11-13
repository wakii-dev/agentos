"""Shared helpers of the KB FAQ test files (spec kb-doc-faq-lifecycle D-12 / R-17, v2
R-25)."""
from __future__ import annotations

from services.api._kb_db import kb_connection
from services.runtime.knowledge.kb_claims import KbClaims

#: v2 R-25 (no "no department ⇒ by role" branch): the legacy suites file their documents
#: under the shared ``human-resources`` category, owned by ``hr``
#: (``kb_lifecycle_v2.seed_category_department``), and their tokens carry the SSO
#: department ``hr`` (ADR-0097 roles × departments) — so the role still decides the step.
DEPT, CATEGORY = "hr", "human-resources"
#: A TEST-ONLY dev identity of ``fptshop``: Cấp 2 (``kb.lead``) of :data:`DEPT` through the
#: SSO ``departments`` claim — the dev-token catalog has no seed user with a department.
HR_EDITOR = "kb.hr.editor"


def _register_hr_editor() -> None:
    from services.api.auth_seed_users import SEED_USERS

    SEED_USERS.setdefault(HR_EDITOR, {
        "password": "test-only", "email": "kb.hr.editor@local", "name": "HR editor (test)",
        "roles": ["kb.lead"], "groups": [], "chain": "fptshop", "departments": [DEPT]})


_register_hr_editor()


def file_under_hr(conn, document_id: int) -> None:
    """File the document under :data:`CATEGORY` (owner :data:`DEPT`), caller commits."""
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET category_id = (SELECT id FROM kb_category "
                    "WHERE slug = %s AND tenant_id IS NULL) WHERE id = %s",
                    (CATEGORY, int(document_id)))


def as_hr(*roles: str) -> KbClaims:
    """The token claims of ``roles`` in :data:`DEPT` (what ``department_access`` reads)."""
    return KbClaims(roles, departments=[DEPT])


def no_chain(tenant: str = "fptshop") -> None:
    """Make ``tenant`` a tenant WITHOUT a chain (every shared floor step archived by a
    tenant override row). Spec v2 R-34 / D-20: the historical doors (retract · restore ·
    acknowledge · request changes) are closed under a chain and KEPT for such a tenant."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_approval_stage (tenant_id, stage_key, label, role, granularity, "
            "can_edit, ord, status) SELECT %s, stage_key, label, role, granularity, "
            "can_edit, ord, 'archived' FROM kb_approval_stage WHERE tenant_id IS NULL "
            "AND category_id IS NULL AND status = 'active' "
            "ON CONFLICT (coalesce(tenant_id,''), coalesce(category_id,0), stage_key) "
            "DO UPDATE SET status = 'archived'", (tenant,))
        conn.commit()


def rv(faq_id) -> int:
    """The version the screen showed — required on every FAQ write; 1 when the FAQ does
    not exist, so a 404 test still reaches the lookup."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT row_version FROM kb_faq WHERE id = %s", (int(faq_id),))
        row = cur.fetchone()
    return int(row["row_version"]) if row else 1
