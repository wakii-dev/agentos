"""Seeding harness for the KB document-store admin tests (spec ``kb-feedback-wave``).

Shared by ``test_kb_documents_admin.py`` (R-1/R-2/R-5/R-7/R-10) and
``test_kb_categories.py`` (R-12) — the two features are tested apart but seed the
same world, and a second copy of "ingest a document for tenant X" is how two suites
drift into disagreeing about what a seeded document looks like. Same precedent as
``_excel_multisheet_fixtures`` / ``_teams_flow_helpers``.

Everything here writes through ``kb_connection`` + ``KnowledgeIngestor`` — the SAME
doors the routes use — so a seeded document is indistinguishable from an uploaded
one (chunks, sections, audience and applicability rows all present).
"""
from __future__ import annotations

import io
import json
from datetime import date, timedelta

from services.api._kb_db import kb_connection
from services.api.auth import make_dev_token
from services.api.auth_seed_users import SEED_USERS
from services.runtime.knowledge import faq_store, fact_store
from services.runtime.knowledge.business_date import business_today
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.object_keys import kb_object_key

#: finance.lead → finance.tax_lead + finance.operator ⇒ kb.admin, tenant fptshop.
ADMIN = "finance.lead"
#: finance.approver → kb.read only ⇒ the "ordinary employee" of every R-5 case.
READER = "finance.approver"
#: Second kb.read identity in the same tenant, in NO document audience by default.
OTHER_READER = "finance.auditor"
#: platform.admin ⇒ kb.admin, but in the OTHER chain (cross-tenant assertions).
LC_ADMIN = "admin.platform"
#: The ``kb.config`` holder of ``fptshop`` (platform.admin). No seed user of that tenant
#: holds it, so the suites register this TEST-ONLY dev identity (spec v2 R-26: category /
#: scope writes are configuration). ``LC_ADMIN`` is the one of ``long_chau``.
CONFIG = "kb.config.fptshop"
SEED_USERS.setdefault(CONFIG, {
    "password": "test-only", "email": "kb.config@local", "name": "KB config (test)",
    "roles": ["platform.admin"], "groups": ["platform.admin"], "chain": "fptshop"})

#: A Cấp 1 of ``hr`` in ``fptshop`` — TEST-ONLY dev identity whose token carries the group
#: a real IdP would mint (ADR-0097). Adding a document IS acting as Cấp 1 of the category's
#: department (spec v2 R-4 / D-15), so the upload doors refuse ``ADMIN`` (``kb.admin`` by
#: RBAC, no KB level): the suites upload as this identity into :func:`upload_category`.
UPLOADER = "kb.uploader.fptshop"
SEED_USERS.setdefault(UPLOADER, {
    "password": "test-only", "email": "kb.uploader@local", "name": "KB Cấp 1 (test)",
    "roles": ["kb.author"], "groups": ["/kb/hr/author"], "chain": "fptshop"})

TENANT = "fptshop"
#: Owning department of every category the suites seed (R-25: required; ``hr`` is a
#: department the lifecycle chain knows, ``kb_lifecycle_v2.HR_DEPARTMENT``).
DEPARTMENT = "hr"
PARENT = "frt"
SIBLING = "long_chau"

BODY = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""

def today() -> date:
    """The lifecycle's BUSINESS date as the DATABASE sees it — the ONE clock the code
    under test decides on (``knowledge/business_date.business_today``, BR-08: 00:00
    Asia/Ho_Chi_Minh, read as ``now() AT TIME ZONE <zone>`` in SQL).

    Neither ``date.today()`` (the process clock) nor ``CURRENT_DATE`` (the DB session's
    UTC date): between 00:00 and 07:00 VN the latter is a day behind the business date,
    so a fixture anchored on it builds "tomorrow" = the business today and every
    effective-window assertion flips at night. Same helper as production ⇒ no hour of
    the day where the fixture and the code disagree.

    A function, not a module constant: the per-test PG clone is bound by a fixture,
    so a connection at import time would read the wrong database (or none).
    """
    with kb_connection() as conn:
        return business_today(conn)


def yesterday() -> date:
    return today() - timedelta(days=1)


def tomorrow() -> date:
    return today() + timedelta(days=1)


def days_ago(count: int) -> date:
    return today() - timedelta(days=count)


class RecordingPresigner:
    """Presign fake that keeps the ``Params`` and encodes the disposition in the URL.

    The disposition is the contract: ``view_url`` and ``download_url`` differ ONLY by
    a response-header override signed into the URL, so a test comparing two opaque
    strings would pass even if both links downloaded.
    """

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate_presigned_url(self, operation, Params=None, ExpiresIn=None):  # noqa: N803
        params = dict(Params or {})
        self.calls.append(params)
        head = str(params.get("ResponseContentDisposition", "")).split(";")[0]
        return f"https://minio.example/{params.get('Key', '')}?disposition={head}"

    def dispositions(self) -> list[str]:
        return [str(c.get("ResponseContentDisposition", "")).split(";")[0]
                for c in self.calls]


def install_presigner(monkeypatch) -> RecordingPresigner:
    """Patch the ONE seam ``presign_source_url`` imports the S3 client through."""
    fake = RecordingPresigner()
    monkeypatch.setattr("services.infra.s3_client.get_s3_presign_client", lambda: fake)
    return fake


def hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def scope(tenant: str = TENANT, label: str | None = None) -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (tenant, None, label or f"{tenant}·all"),
            )
            scope_id = int(cur.fetchone()["id"])
        conn.commit()
    return scope_id


def doc(
    *, tenant: str = TENANT, title: str = "Quyết định nghỉ phép",
    doc_code: str | None = "QĐ-2026-015", audience=None, with_key: bool = True,
    key_tenant: str | None = None, body: str = BODY, scope_id: int | None = None,
    effective_from=None, effective_to=None, supersedes_id: int | None = None,
    mime_type: str | None = "application/pdf", filename: str = "quydinh.pdf",
) -> int:
    """Ingest one document for ``tenant`` and return its id.

    ``key_tenant`` lets a test build an object key belonging to a DIFFERENT tenant
    than the owner — the shape the key validation exists to refuse.
    """
    with kb_connection() as conn:
        uid = f"uid{abs(hash((tenant, title, doc_code, body))) % 10**8}"
        key = kb_object_key(key_tenant or tenant, uid, filename) if with_key else None
        result = KnowledgeIngestor(conn, tenant).ingest_document(
            collection_name="policy", markdown=body, title=title, doc_code=doc_code,
            scope_ids=[scope_id or scope(tenant)], audience=audience or [{"kind": "all"}],
            object_key=key, mime_type=mime_type, owner_contact="nhansu@example.com",
            effective_from=effective_from, effective_to=effective_to,
            supersedes_id=supersedes_id,
        )
        conn.commit()
    return int(result["document_id"])


def section_of(document_id: int, tenant: str = TENANT) -> tuple[int, str]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, section_path FROM kb_section WHERE document_id = %s "
            "AND tenant_id = %s ORDER BY ord LIMIT 1", (document_id, tenant))
        row = cur.fetchone()
    return int(row["id"]), str(row["section_path"])


def publish_faq(document_id: int, *, tenant: str = TENANT,
                question: str = "Được nghỉ bao nhiêu ngày phép?") -> int:
    section_id, section_path = section_of(document_id, tenant)
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, tenant, question=question,
            answer="Nhân viên được nghỉ 12 ngày phép mỗi năm.",
            answer_spans=["Nhân viên được nghỉ 12 ngày phép mỗi năm."],
            document_id=document_id, section_id=section_id, section_path=section_path,
            status="published", published_by="finance.lead")
        conn.commit()
    return faq_id


def publish_fact(document_id: int, *, tenant: str = TENANT) -> int:
    section_id, _ = section_of(document_id, tenant)
    with kb_connection() as conn:
        fact_id = fact_store.insert_fact(
            conn, tenant, attribute="so_ngay_phep", value="12", value_type="number",
            evidence_span="Nhân viên được nghỉ 12 ngày phép mỗi năm.",
            section_id=section_id, status="published")
        conn.commit()
    return fact_id


def faq_row(faq_id: int, tenant: str = TENANT) -> dict:
    with kb_connection() as conn:
        return faq_store.get_faq(conn, tenant, faq_id) or {}


def fact_status(fact_id: int) -> str:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_fact WHERE id = %s", (fact_id,))
        return str(cur.fetchone()["status"])


def doc_status(document_id: int) -> str:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_document WHERE id = %s", (document_id,))
        return str(cur.fetchone()["status"])


def own_department(slug: str, tenant: str, department: str = DEPARTMENT) -> None:
    """Give this tenant's row for ``slug`` an owning department, as the ``kb.config``
    holder does (R-25 / D-17: every category has one; the DB CHECK refuses a new row
    without). Keeps a department the row (or the shared row it overrides) already has;
    never overwrites one."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT owner_department_slug FROM kb_category WHERE slug = %s "
                    "AND tenant_id IS NULL", (slug,))
        shared = cur.fetchone()
        owner = (shared or {}).get("owner_department_slug") or department
        cur.execute(
            "INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (coalesce(tenant_id, ''), slug) DO UPDATE "
            "SET owner_department_slug = COALESCE(kb_category.owner_department_slug, "
            "EXCLUDED.owner_department_slug)", (tenant, slug, slug, owner))
        conn.commit()


def upload_category(tenant: str = TENANT, slug: str = "kb-upload-test",
                    department: str = DEPARTMENT) -> int:
    """Id of this tenant's active category owned by ``department`` — where
    :data:`UPLOADER` may add documents (R-4: a Cấp 1 adds only to its department)."""
    own_department(slug, tenant, department)
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_category WHERE tenant_id = %s AND slug = %s",
                    (tenant, slug))
        return int(cur.fetchone()["id"])


def config_user(user: str) -> str:
    """The ``kb.config`` holder of ``user``'s tenant (R-26)."""
    return CONFIG if SEED_USERS[user]["chain"] == TENANT else LC_ADMIN


def category(client, *, slug: str, label: str, user: str = ADMIN, **extra) -> dict:
    """Create / re-word a category through ``POST /kb/categories`` as the ``kb.config``
    holder of ``user``'s tenant (spec v2 R-26: Cấp 1 / Cấp 2 only read the catalogue).
    Unless ``owner_department_slug`` is given, the slug's shared owner (else
    ``DEPARTMENT``) is sent — a category without one is 422 ``DEPARTMENT_REQUIRED``."""
    if "owner_department_slug" not in extra:
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT owner_department_slug FROM kb_category WHERE slug = %s "
                        "AND tenant_id IS NULL", (slug,))
            shared = cur.fetchone()
        extra["owner_department_slug"] = (shared or {}).get("owner_department_slug") \
            or DEPARTMENT
    r = client.post("/kb/categories", json={"slug": slug, "label": label, **extra},
                    headers=hdr(config_user(user)))
    assert r.status_code == 200, r.text
    return r.json()


#: v2 R-28: every upload carries an effective date (past allowed) and a document code.
UPLOAD_REQUIRED = {"effective_from": "2026-01-01", "doc_code": "QĐ-2026-015"}


def upload(client, *, user: str = UPLOADER, scope_id: int, **form):
    """``POST /kb/documents`` as a Cấp 1 of ``hr``; ``category_id`` defaults to
    :func:`upload_category` (R-25: no category ⇒ 403 ``DEPARTMENT_REQUIRED``)."""
    form.setdefault("category_id", str(upload_category()))
    return client.post(
        "/kb/documents",
        files={"file": ("quydinh.pdf", io.BytesIO(b"%PDF-1.4 noi dung"), "application/pdf")},
        data={"scope_ids": json.dumps([scope_id]), **UPLOAD_REQUIRED, **form},
        headers=hdr(user))


__all__ = [
    "ADMIN", "BODY", "CONFIG", "DEPARTMENT", "LC_ADMIN", "config_user", "OTHER_READER", "PARENT", "READER",
    "RecordingPresigner", "SIBLING", "TENANT", "UPLOAD_REQUIRED", "category", "days_ago", "doc",
    "doc_status", "fact_status", "faq_row", "hdr", "install_presigner", "own_department",
    "publish_faq", "publish_fact", "scope", "section_of", "today", "tomorrow",
    "upload", "upload_category", "UPLOADER", "yesterday",
]
