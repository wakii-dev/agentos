"""Shared constants, fixtures and helpers for the kb_shorthand test modules
(split out of test_kb_shorthand.py for the 800-LOC test budget; no test logic here)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.ai import kb_query_norm
from services.runtime.knowledge.ingest import KnowledgeIngestor

ADMIN = "finance.lead"
READER = "finance.approver"
TENANT = "fptshop"
OTHER_TENANT = "long_chau"

LEAVE_DOC = """Quyết định QĐ-2026-015 về chế độ nghỉ phép năm.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.

Điều 7. Tài khoản nhận lương
Nhân viên muốn đổi tài khoản ngân hàng nhận lương thì gửi đơn cho Nhân sự.
"""


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _fresh_dictionary_cache():
    """The dictionary is cached per replica; drop it around every test so a case
    reads the rows IT wrote (and does not leak them into the next case)."""
    kb_query_norm.invalidate_cache()
    yield
    kb_query_norm.invalidate_cache()


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _rows(where: str = "", params: tuple = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM kb_shorthand {where} ORDER BY term", params)
        return [dict(r) for r in cur.fetchall()]


def _put(term: str, expansion: str, *, status: str = "active", tenant=None,
         source: str = "admin", note: str = "") -> int:
    """Insert/replace one row directly (test setup, not through the store)."""
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_shorthand (tenant_id, term, expansion, status, source, note) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), term) DO UPDATE "
                "SET expansion = EXCLUDED.expansion, status = EXCLUDED.status, "
                "    source = EXCLUDED.source, note = EXCLUDED.note "
                "RETURNING id",
                (tenant, term, expansion, status, source, note),
            )
            row_id = int(cur.fetchone()["id"])
        conn.commit()
    kb_query_norm.invalidate_cache()
    return row_id


def _log_unanswered(question: str, *, tenant: str = TENANT) -> None:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_unanswered (tenant_id, question_redacted, reason, "
                "stopped_at_tier) VALUES (%s, %s, 'abstained', 't2')",
                (tenant, question),
            )
        conn.commit()


def _ingest(markdown: str = LEAVE_DOC, *, tenant: str = TENANT) -> dict:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) "
                "VALUES (%s, NULL, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (tenant, tenant.upper()),
            )
            scope_id = int(cur.fetchone()["id"])
        conn.commit()
        return KnowledgeIngestor(conn, tenant).ingest_document(
            collection_name="policy", markdown=markdown, title="Nghỉ phép",
            scope_ids=[scope_id], audience=[{"kind": "all"}], doc_code="QĐ-2026-015")
