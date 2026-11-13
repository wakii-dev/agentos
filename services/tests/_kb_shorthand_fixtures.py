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

#: Dictionary levels come from the token (ADR-0097, spec v2 R-47): these test identities
#: are minted by :func:`_hdr` with the groups a real IdP would put in the token.
ADMIN = "dict.lead"          # Cấp 2 (kb/hr/lead) — may add, review and run the tools
AUTHOR = "dict.author"       # Cấp 1 (kb/hr/author) — proposals only
PLATFORM = "dict.root"       # platform.admin — same dictionary rights as Cấp 2
NO_LEVEL = "finance.lead"    # holds kb.admin by RBAC but no KB level ⇒ 403
READER = "finance.approver"  # no kb.admin at all ⇒ 403
TENANT = "fptshop"
OTHER_TENANT = "long_chau"

TEST_USERS: dict[str, dict] = {
    ADMIN: {"roles": ["kb.lead"], "groups": ["/kb/hr/lead"], "chain": TENANT},
    AUTHOR: {"roles": ["kb.author"], "groups": ["/kb/hr/author"], "chain": TENANT},
    PLATFORM: {"roles": ["platform.admin"], "groups": [], "chain": TENANT},
    "dict.eval": {"roles": ["kb.lead"], "groups": ["/kb/eval/lead"], "chain": TENANT},
    "dict.other": {"roles": ["kb.lead"], "groups": ["/kb/hr/lead"], "chain": OTHER_TENANT},
}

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
    """A dev bearer token: a seed user, or a :data:`TEST_USERS` identity signed the same
    way (the API reads roles / groups / chain from the verified claims)."""
    if username not in TEST_USERS:
        return {"Authorization": f"Bearer {make_dev_token(username)}"}
    import time

    import jwt

    from services.api.config import JWT_DEV_SECRET, KEYCLOAK_AUDIENCE

    user, now = TEST_USERS[username], int(time.time())
    claims = {"iss": "agentos-dev", "aud": KEYCLOAK_AUDIENCE, "sub": username,
              "preferred_username": username, "email": f"{username}@local", "name": username,
              "roles": user["roles"], "groups": user["groups"], "chain": user["chain"],
              "departments": [], "iat": now, "exp": now + 3600}
    return {"Authorization": f"Bearer {jwt.encode(claims, JWT_DEV_SECRET, algorithm='HS256')}"}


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
