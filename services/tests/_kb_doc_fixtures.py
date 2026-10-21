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
from services.runtime.knowledge import faq_store, fact_store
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

TENANT = "fptshop"
PARENT = "frt"
SIBLING = "long_chau"

BODY = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.
"""

def today() -> date:
    """``CURRENT_DATE`` as the DATABASE sees it — the clock the SQL under test uses.

    Not ``date.today()``: the test Postgres runs in GMT while the developer machine
    is UTC+7, so between local midnight and 07:00 the two disagree by a day and every
    effective-window assertion flips. Anchoring on the DB removes a whole class of
    "passes in the afternoon, fails at night" flake, and is also what the production
    comparison does (``knowledge/hybrid``, ``ai/kb_answer_router``).

    A function, not a module constant: the per-test PG clone is bound by a fixture,
    so a connection at import time would read the wrong database (or none).
    """
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT CURRENT_DATE AS today")
        return cur.fetchone()["today"]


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
    mime_type: str | None = "application/pdf",
) -> int:
    """Ingest one document for ``tenant`` and return its id.

    ``key_tenant`` lets a test build an object key belonging to a DIFFERENT tenant
    than the owner — the shape the key validation exists to refuse.
    """
    with kb_connection() as conn:
        uid = f"uid{abs(hash((tenant, title, doc_code, body))) % 10**8}"
        key = kb_object_key(key_tenant or tenant, uid, "quydinh.pdf") if with_key else None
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


def category(client, *, slug: str, label: str, user: str = ADMIN, **extra) -> dict:
    r = client.post("/kb/categories", json={"slug": slug, "label": label, **extra},
                    headers=hdr(user))
    assert r.status_code == 200, r.text
    return r.json()


def upload(client, *, user: str = ADMIN, scope_id: int, **form):
    return client.post(
        "/kb/documents",
        files={"file": ("quydinh.pdf", io.BytesIO(b"%PDF-1.4 noi dung"), "application/pdf")},
        data={"scope_ids": json.dumps([scope_id]), **form}, headers=hdr(user))


__all__ = [
    "ADMIN", "BODY", "LC_ADMIN", "OTHER_READER", "PARENT", "READER",
    "RecordingPresigner", "SIBLING", "TENANT", "category", "days_ago", "doc",
    "doc_status", "fact_status", "faq_row", "hdr", "install_presigner",
    "publish_faq", "publish_fact", "scope", "section_of", "today", "tomorrow",
    "upload", "yesterday",
]
