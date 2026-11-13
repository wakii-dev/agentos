"""Spec kb-doc-faq-lifecycle — senior review pass 1 (2026-10-27): one regression test per
finding fixed, each RED when its fix is reverted.

* R-4 the approval queue filters departments BEFORE its LIMIT (``faq_store.list_faq``);
* R-4 / D-15 / D-12 ``PATCH /kb/documents/{id}`` on a lifecycle document: department of
  the document AND of the target category, admin read-only, ``row_version`` bump;
* R-4 a replacement confirm also needs Cấp 2 of the OLD document's department;
* D-15 an admin without a level is read-only also where no department owns the row;
* UC12 / BR-15 a fresh upload whose first ingest failed is lifecycle-managed;
* D-1 no removal while the document is processing;
* BR-07 the answer-time safety net stops serving ON the expiry date (lifecycle rows);
* auth: an IdP identity can never be the in-process ``seed:`` system actor;
* the AI-quality reads are the KB admin surface, not every ``kb.read`` user.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException

from services.api._kb_db import kb_connection
from services.runtime.knowledge import department_access as access
from services.runtime.knowledge import doc_lifecycle as lc
from services.runtime.knowledge import doc_lifecycle_actions as actions
from services.runtime.knowledge import faq_store, replacement
from services.runtime.knowledge.kb_acl_predicates import document_serving
from services.tests._kb_doc_fixtures import TENANT, today
from services.tests._kb_identity import claims, fake_idp, principal  # noqa: F401 - autouse
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    ADMIN, AUTHOR, LEAD, LEAD_ROLES, OTHER_LEAD, category_id, doc, faq, ingest, people,
    run, serving_doc, set_state, sql, version,
)


def _client(user: str, *roles: str):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import routes_kb_admin, routes_kb_faq_lifecycle
    from services.api.auth import current_principal

    app = FastAPI()
    app.include_router(routes_kb_faq_lifecycle.router)
    app.include_router(routes_kb_admin.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


def _err(res) -> str:
    return res.json()["detail"]["error"]


# ── R-4: worklist filtered before the page limit ─────────────────────────────


def test_the_queue_limit_applies_after_the_department_filter(people):
    stage_id = int(sql("SELECT id FROM kb_approval_stage WHERE status = 'active' "
                       "ORDER BY id LIMIT 1")[0]["id"])
    hr_doc, fin_doc = ingest(), ingest(slug="fin-policy", uploader=OTHER_LEAD)
    with kb_connection() as conn:
        mine = faq_store.insert_faq(conn, TENANT, question="Của phòng HR?", answer="a",
                                    answer_spans=["a"], document_id=hr_doc,
                                    status="candidate", approval_stage_id=stage_id)
        for n in range(3):   # newer rows of another department fill a 2-row page
            faq_store.insert_faq(conn, TENANT, question=f"Của tài chính {n}?", answer="a",
                                 answer_spans=["a"], document_id=fin_doc,
                                 status="candidate", approval_stage_id=stage_id)
        conn.commit()
        rows = faq_store.list_faq(conn, TENANT, approval_stage_ids=[stage_id], pending=True,
                                  limit=2, departments=["hr"])
    assert [r["id"] for r in rows] == [mine]


# ── R-4 / D-15 / D-12: document metadata PATCH ───────────────────────────────


def test_metadata_patch_is_department_scoped_and_bumps_the_version(people):
    document_id = ingest()
    seen = version(document_id)
    ok = _client(AUTHOR, "kb.author").patch(f"/kb/documents/{document_id}",
                                            json={"title": "Tên mới"})
    assert ok.status_code == 200, ok.text
    assert doc(document_id)["title"] == "Tên mới" and version(document_id) == seen + 1
    other = _client(OTHER_LEAD, "kb.lead").patch(f"/kb/documents/{document_id}",
                                                 json={"title": "x"})
    assert other.status_code == 403 and _err(other) == "FORBIDDEN_DEPARTMENT"
    admin = _client(ADMIN, "platform.admin").patch(f"/kb/documents/{document_id}",
                                                   json={"title": "x"})
    assert admin.status_code == 403 and _err(admin) == "ADMIN_READ_ONLY"
    moved = _client(AUTHOR, "kb.author").patch(
        f"/kb/documents/{document_id}", json={"category_id": category_id("fin-policy")})
    assert moved.status_code == 403 and _err(moved) == "FORBIDDEN_DEPARTMENT"
    assert doc(document_id)["title"] == "Tên mới"
    assert doc(document_id)["category_id"] == category_id()


# ── R-4: replacement confirm across departments ──────────────────────────────


def test_confirming_a_replacement_needs_lead_of_the_old_documents_department(people):
    old, _ = serving_doc(slug="fin-policy", uploader=OTHER_LEAD)
    new = ingest(supersedes_id=old)
    faq(new)
    with pytest.raises(PermissionError) as err:
        run(replacement.confirm, TENANT, new, actor=LEAD, roles=LEAD_ROLES,
            row_version=version(new))
    assert err.value.code == access.CODE_FORBIDDEN_DEPARTMENT
    assert doc(old)["lifecycle_status"] == "effective" and doc(old)["serving"] is True


# ── D-15 / v2 R-25: a row no department owns is nobody's ─────────────────────


def test_without_an_owner_department_nobody_acts_admin_included(people):
    """v2 R-25 replaced "no owner ⇒ governed by the role": an unowned row is refused
    for everyone (``DEPARTMENT_REQUIRED``) until ``kb.config`` gives it a department."""
    with kb_connection() as conn:
        for actor, role in ((ADMIN, "platform.admin"), (LEAD, "kb.lead")):
            with pytest.raises(access.DepartmentDenied) as err:
                access.scope_roles(conn, TENANT, actor=actor,
                                   roles=claims(actor, role), department=None)
            assert err.value.code == access.CODE_DEPARTMENT_REQUIRED, actor


# ── UC12 / BR-15: a fresh upload that failed processing ──────────────────────


def test_a_failed_first_ingest_is_managed_and_its_uploader_may_remove_it(people, monkeypatch):
    from services.runtime.knowledge import doc_ingest

    def boom(*args, **kwargs):
        raise RuntimeError("embed down")

    monkeypatch.setattr(doc_ingest, "write_chunks", boom)
    with pytest.raises(RuntimeError):
        ingest()
    row = sql("SELECT * FROM kb_document ORDER BY id DESC LIMIT 1")[0]
    assert row["status"] == "failed" and row["lifecycle_status"] == "effective"
    assert row["uploader_username"] == AUTHOR and row["display_code"]
    notices = sql("SELECT 1 FROM kb_job_run WHERE job = 'kb_notify.processing_error' "
                  "AND (detail->>'document_id')::bigint = %s", (int(row["id"]),))
    assert len(notices) == 1
    # v2 R-25: the category (⇒ department) the upload form chose is applied to the row
    # (``PATCH /kb/documents``) — without one nobody may act (DEPARTMENT_REQUIRED).
    sql("UPDATE kb_document SET category_id = %s WHERE id = %s", (category_id(), row["id"]))
    out = run(actions.remove, TENANT, int(row["id"]), actor=AUTHOR, roles=["kb.author"],
              row_version=int(row["row_version"]), reason="tệp hỏng")
    assert out["to"] == "removed"


# ── D-1: no removal while processing ─────────────────────────────────────────


def test_a_document_being_processed_cannot_be_removed(people):
    document_id = ingest()
    sql("UPDATE kb_document SET status = 'processing' WHERE id = %s", (document_id,))
    with pytest.raises(lc.InvalidTransition) as err:
        run(actions.remove, TENANT, document_id, actor=LEAD, roles=LEAD_ROLES,
            row_version=version(document_id), reason="gỡ")
    assert err.value.code == "DOCUMENT_PROCESSING"


# ── BR-07: expiry date is not in force ───────────────────────────────────────


def _served(document_id: int) -> bool:
    return bool(sql(f"SELECT 1 FROM kb_document d WHERE d.id = %s AND {document_serving('d')}",
                    (document_id,)))


def test_the_safety_net_stops_serving_on_the_expiry_date(people):
    document_id, _ = serving_doc()
    assert _served(document_id)
    sql("UPDATE kb_document SET effective_to = %s WHERE id = %s", (today(), document_id))
    assert not _served(document_id)           # lifecycle row: the job ends it today
    sql("UPDATE kb_document SET lifecycle_status = NULL, serving = FALSE WHERE id = %s",
        (document_id,))
    assert _served(document_id)               # legacy row keeps the inclusive bound
    sql("UPDATE kb_document SET effective_to = %s WHERE id = %s",
        (today() - timedelta(days=1), document_id))
    assert not _served(document_id)


# ── auth: reserved system actor ──────────────────────────────────────────────


def test_an_idp_identity_can_never_be_the_seed_system_actor():
    from services.api.auth import principal_from_claims

    with pytest.raises(HTTPException) as err:
        principal_from_claims({"preferred_username": "seed:hr.lead", "roles": []})
    assert err.value.status_code == 401
    assert principal_from_claims({"preferred_username": "hr.lead", "roles": []}).username \
        == "hr.lead"


# ── AI-quality reads: KB admin surface ───────────────────────────────────────


def test_quality_metrics_are_not_open_to_every_chat_user(people):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from services.api import routes_kb_quality
    from services.api.auth import current_principal
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    def client(user: str, *roles: str) -> TestClient:
        app = FastAPI()
        app.add_exception_handler(AppException, app_exception_handler)
        app.include_router(routes_kb_quality.router)
        app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
        return TestClient(app, raise_server_exceptions=False)

    assert client("nv.thuong", "tenant.member").get("/kb/quality/metrics").status_code == 403
    assert client(LEAD, "kb.lead").get("/kb/quality/metrics").status_code == 200
