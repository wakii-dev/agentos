"""Spec kb-doc-faq-lifecycle v2 T-17 (R-37, R-38, R-39; OQ-15, OQ-16; D-23).

Two departments (``hr``, ``fin``) and the platform admin, through the real routes:

* R-37 — Đánh giá (``/kb/feedback`` + summary), Câu chưa trả lời được (``/kb/unanswered``
  + export), Bảng bị giữ (``/kb/tables``), Nhật ký cổng (``gate_log_read``) and the tab
  badges (``/kb/worklist/counts``): Cấp 2 of ``hr`` never sees a ``fin`` row; rows of no
  department ("chưa phân loại", OQ-15) are seen by both; the filter runs BEFORE ``LIMIT``
  (the other department's rows are the NEWEST, so a post-page filter would lose rows).
* R-38 / OQ-16 — Dashboard AI: ``eval`` is out of a total that names no department, in
  with ``?department=eval`` for the admin, 403 ``FORBIDDEN_DEPARTMENT`` for Cấp 2; a
  ``kb/eval/*`` group opens nothing (D-17).
* R-39 — ``answer_source`` = FAQ code / document code / no basis, from the stored
  citations.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge import gate_log_read, read_scope

from ._kb_identity import claims, fake_idp, grant, principal  # noqa: F401 - autouse
from .test_kb_faq_approval import TENANT
from .test_kb_faq_quality_metrics import _document, _sql, faq

HR, FIN = "lead.hr", "lead.fin"
T0 = datetime(2026, 10, 2, 12, tzinfo=timezone.utc)
WINDOW = "since=2026-10-01T00:00:00Z&until=2026-10-08T00:00:00Z"


def _client(user: str, *roles: str) -> TestClient:
    from services.api import (routes_kb_admin, routes_kb_feedback, routes_kb_quality,
                              routes_kb_unanswered, routes_kb_worklist)

    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.add_exception_handler(AppException, app_exception_handler)
    for module in (routes_kb_admin, routes_kb_feedback, routes_kb_quality,
                   routes_kb_unanswered, routes_kb_worklist):
        app.include_router(module.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


def _hr() -> TestClient:
    return _client(HR, "kb.lead")


def _fin() -> TestClient:
    return _client(FIN, "kb.lead")


def _admin() -> TestClient:
    return _client("admin.kb", "platform.admin")


@pytest.fixture()
def world():
    grant(HR, "hr", "kb.lead")
    grant(FIN, "fin", "kb.lead")
    hr_doc, fin_doc = _document("QĐ-S-HR", "hr"), _document("QĐ-S-FIN", "fin")
    _sql("UPDATE kb_document SET display_code = 'VB-2026-00001' WHERE id = %s", (hr_doc,))
    _sql("UPDATE kb_document SET display_code = 'VB-2026-00002' WHERE id = %s", (fin_doc,))
    cats = {r["owner_department_slug"]: int(r["id"]) for r in _sql(
        "SELECT id, owner_department_slug FROM kb_category WHERE tenant_id = %s "
        "AND slug IN ('quality-hr', 'quality-fin')", (TENANT,))}
    return {"hr_doc": hr_doc, "fin_doc": fin_doc, "cats": cats}


# ── read_scope ───────────────────────────────────────────────────────────────


def test_an_eval_group_opens_no_department_on_a_read_tab():
    grant("golden.lead", "eval", "kb.lead")
    grant("golden.lead", "hr", "kb.lead")
    with kb_connection() as conn:
        seen = read_scope.visible(conn, TENANT, actor="golden.lead",
                                  roles=claims("golden.lead", "kb.lead"))
        admin = read_scope.visible(conn, TENANT, actor="a",
                                   roles=claims("a", "platform.admin"))
    assert seen == frozenset({"hr"}) and admin is None


# ── Câu chưa trả lời được (R-37, OQ-15) ──────────────────────────────────────


def _unanswered(question: str, category_id: int | None, minutes: int) -> int:
    return int(_sql(
        "INSERT INTO kb_unanswered (tenant_id, question_redacted, reason, category_id, "
        "created_at) VALUES (%s, %s, 'no_retrieval_hits', %s, %s) RETURNING id",
        (TENANT, question, category_id, T0 + timedelta(minutes=minutes)))[0]["id"])


def test_unanswered_is_scoped_before_the_limit_and_keeps_the_unclassified(world):
    hr_ids = [_unanswered(f"hr {i}", world["cats"]["hr"], i) for i in range(2)]
    loose = _unanswered("chưa phân loại", None, 5)
    fin_ids = [_unanswered(f"fin {i}", world["cats"]["fin"], 10 + i) for i in range(3)]

    page = _hr().get("/kb/unanswered?limit=3").json()
    assert [r["id"] for r in page["unanswered"]] == [loose, *reversed(hr_ids)], \
        "the 3 newest rows are fin's: a filter after LIMIT would return only 0 rows"
    assert page["total"] == 3
    assert {r["department_slug"] for r in page["unanswered"]} == {"hr", None}
    fin = _fin().get("/kb/unanswered").json()
    assert {r["id"] for r in fin["unanswered"]} == {*fin_ids, loose}
    assert _admin().get("/kb/unanswered").json()["total"] == 6
    export = _hr().get("/kb/unanswered/export?format=csv")
    assert export.status_code == 200 and "fin 0" not in export.content.decode("utf-8-sig")


def test_unanswered_row_names_the_faq_created_from_it(world):
    row = _unanswered("hr gap", world["cats"]["hr"], 0)
    faq_id = faq(world["hr_doc"], "from-gap")
    _sql("UPDATE kb_faq SET source_unanswered_id = %s, display_seq = 7 WHERE id = %s",
         (row, faq_id))
    got = _hr().get("/kb/unanswered").json()["unanswered"][0]
    assert (got["created_faq_id"], got["created_faq_code"]) == (faq_id, "VB-2026-00001-F007")
    assert got["created_faq_status"] == "candidate"


# ── Đánh giá (R-37, R-39) ────────────────────────────────────────────────────


def _rated(citations: list, minutes: int, category_id: int | None = None) -> str:
    from services.runtime.ai import kb_answer_store as store

    with kb_connection() as conn:
        conv = store.create_conversation(conn, TENANT, "nv.asker", title="q")
        store.insert_message(conn, TENANT, conv, role="user", content="câu hỏi")
        msg = store.insert_message(conn, TENANT, conv, role="assistant", content="đáp",
                                   citations=citations, verdict="answered",
                                   category_id=category_id)
    _sql("UPDATE kb_message SET feedback = -1, feedback_reason = %s, created_at = %s "
         "WHERE id = %s", (_reason(), T0 + timedelta(minutes=minutes), msg))
    return msg


def _reason() -> str:
    from services.runtime.ai.kb_feedback_store import FEEDBACK_REASONS

    return sorted(FEEDBACK_REASONS)[0]


def test_feedback_is_scoped_and_names_its_answer_source(world):
    hr_faq = faq(world["hr_doc"], "rated")
    _sql("UPDATE kb_faq SET display_seq = 3 WHERE id = %s", (hr_faq,))
    by_faq = _rated([{"faq_id": hr_faq, "document_id": world["hr_doc"], "chunk_id": None}], 1)
    # no stored category_id (a legacy row): the cited document's category decides
    by_doc = _rated([{"chunk_id": 9, "document_id": world["hr_doc"], "doc_code": "QĐ-S-HR"}],
                    2)
    none = _rated([], 3)
    fin = [_rated([{"chunk_id": 1, "document_id": world["fin_doc"]}], 10 + i,
                  category_id=world["cats"]["fin"]) for i in range(3)]

    seen, cursor = [], None
    for _ in range(5):
        page = _hr().get("/kb/feedback?limit=1" + (f"&cursor={cursor}" if cursor else ""))
        assert page.status_code == 200, page.text
        body = page.json()
        seen += body["feedback"]
        cursor = body["next_cursor"]
        if not body["has_more"]:
            break
    assert [r["id"] for r in seen] == [none, by_doc, by_faq], "cursor paging loses no row"
    src = {r["id"]: r["answer_source"] for r in seen}
    assert src[by_faq] == {"kind": "faq", "faq_id": hr_faq, "faq_code": "VB-2026-00001-F003",
                           "document_id": world["hr_doc"], "document_code": "VB-2026-00001",
                           "doc_code": None}
    assert src[by_doc]["kind"] == "document" and src[by_doc]["faq_id"] is None
    assert (src[by_doc]["document_code"], src[by_doc]["doc_code"]) == ("VB-2026-00001",
                                                                         "QĐ-S-HR")
    assert src[none] == {"kind": "none", "faq_id": None, "faq_code": None,
                         "document_id": None, "document_code": None, "doc_code": None}
    assert {r["department_slug"] for r in seen} == {"hr", None}
    assert _hr().get("/kb/feedback/summary").json()["down"] == 3
    assert _admin().get("/kb/feedback/summary").json()["down"] == 6
    assert {r["id"] for r in _fin().get("/kb/feedback").json()["feedback"]} == {*fin, none}


# ── Bảng bị giữ (R-37, R-52) + badges ────────────────────────────────────────


def _held(document_id: int, minutes: int) -> int:
    section = _sql("SELECT id FROM kb_section WHERE document_id = %s ORDER BY ord LIMIT 1",
                   (document_id,))[0]["id"]
    return int(_sql(
        "INSERT INTO kb_table (tenant_id, section_id, table_key, title, status, "
        "quarantine_reason, source_hash, created_at) VALUES (%s, %s, %s, 'Bảng', "
        "'quarantined', 'noise_token', 'h', %s) RETURNING id",
        (TENANT, section, f"t{document_id}-{minutes}", T0 + timedelta(minutes=minutes)))[0]["id"])


def test_held_tables_are_scoped_link_back_and_filter_by_document(world):
    mine = _held(world["hr_doc"], 0)
    theirs = [_held(world["fin_doc"], 10 + i) for i in range(2)]
    page = _hr().get("/kb/tables?status=quarantined&limit=1").json()
    assert [r["id"] for r in page["items"]] == [mine] and page["has_more"] is False
    row = page["items"][0]
    assert (row["document_id"], row["document_display_code"], row["department_slug"]) == (
        world["hr_doc"], "VB-2026-00001", "hr")
    admin = _admin().get(f"/kb/tables?status=quarantined&document_id={world['fin_doc']}")
    assert {r["id"] for r in admin.json()["items"]} == set(theirs)
    assert _hr().get("/kb/worklist/counts").json()["counts"]["quarantine"] == 1
    assert _admin().get("/kb/worklist/counts").json()["counts"]["quarantine"] == 3


def test_badges_count_what_the_scoped_lists_show(world):
    _unanswered("hr", world["cats"]["hr"], 0)
    _unanswered("loose", None, 1)
    _unanswered("fin", world["cats"]["fin"], 2)
    _rated([{"chunk_id": 1, "document_id": world["fin_doc"]}], 3,
           category_id=world["cats"]["fin"])
    counts = _hr().get("/kb/worklist/counts").json()["counts"]
    assert (counts["unanswered"], counts["feedback"]) == (2, 0)
    assert _admin().get("/kb/worklist/counts").json()["counts"]["unanswered"] == 3


def test_documents_badge_is_the_total_of_the_scoped_ocr_list(world):
    """#3125: the 'documents' badge is the ``total`` of the list its chip opens — the
    OCR filter narrowed to the reader's departments. Without ``my_departments`` the
    list stays cross-department (other departments' documents are readable)."""
    _sql("UPDATE kb_document SET status = 'ocr_review', lifecycle_status = 'ocr_review' "
         "WHERE id = ANY(%s)", ([world["hr_doc"], world["fin_doc"]],))
    ocr = {"lifecycle_status": "ocr_review"}
    mine = _hr().get("/kb/documents", params={**ocr, "my_departments": "true"}).json()
    assert [d["id"] for d in mine["documents"]] == [world["hr_doc"]]
    assert _hr().get("/kb/worklist/counts").json()["counts"]["documents"] == mine["total"] == 1
    assert _hr().get("/kb/documents", params=ocr).json()["total"] == 2
    everything = _admin().get("/kb/documents", params={**ocr, "my_departments": "true"}).json()
    assert _admin().get("/kb/worklist/counts").json()["counts"]["documents"] == 2
    assert everything["total"] == 2


# ── Nhật ký cổng (R-37) ──────────────────────────────────────────────────────


def test_gate_log_is_scoped_by_the_document_department(world):
    hr_faq = faq(world["hr_doc"], "g-hr", decision="published", at=T0, l1=True)
    fin_faq = faq(world["fin_doc"], "g-fin", decision="published", at=T0, l1=True)
    _sql("INSERT INTO kb_gate_log (tenant_id, subject_kind, subject_id, decision, actor) "
         "VALUES (%s, 'faq', %s, 'published', 'lead')", (TENANT, hr_faq))  # no document_id
    with kb_connection() as conn:
        hr = gate_log_read.list_gate_log(conn, TENANT, departments=frozenset({"hr"}))
        everything = gate_log_read.list_gate_log(conn, TENANT)
    assert {r["subject_id"] for r in hr} == {hr_faq}
    assert len(hr) == 2, "the FAQ's source document names the department of a bare row"
    assert {r["subject_id"] for r in everything} >= {hr_faq, fin_faq}
    assert {r["department_slug"] for r in hr} == {"hr"}


# ── Dashboard AI (R-38, OQ-16) ───────────────────────────────────────────────


def test_eval_is_out_of_the_default_total_and_admin_only(world):
    faq(world["hr_doc"], "d-hr", decision="rejected", at=T0, cancel=(1, 1, "SAI_NOI_DUNG"))
    golden = _document("QĐ-S-EVAL", "eval")
    for i in range(3):
        faq(golden, f"d-eval-{i}", decision="published", at=T0)
    admin = _admin()
    total = admin.get(f"/kb/quality/metrics?{WINDOW}").json()
    assert (total["decided"], total["excluded_departments"]) == (1, ["eval"])
    only_eval = admin.get(f"/kb/quality/metrics?{WINDOW}&department=eval").json()
    assert (only_eval["decided"], only_eval["excluded_departments"]) == (3, [])
    docs = admin.get(f"/kb/quality/metrics/documents?{WINDOW}").json()
    assert golden not in {d["document_id"] for d in docs["items"]}
    denied = _hr().get(f"/kb/quality/metrics?{WINDOW}&department=eval")
    assert denied.status_code == 403
    assert denied.json()["detail"]["error"] == "FORBIDDEN_DEPARTMENT"
    assert _client("nv.read", "kb.read").get(f"/kb/quality/metrics?{WINDOW}").status_code == 403
    assert _hr().get(f"/kb/quality/metrics?{WINDOW}").json()["decided"] == 1


def test_eval_breaches_stay_off_the_dashboard(world):
    golden = _document("QĐ-S-EVAL", "eval")
    for i in range(3):
        faq(golden, f"b-eval-{i}", decision="rejected", at=T0,
            cancel=(1, 1, "SAI_NOI_DUNG"))
    _sql("INSERT INTO kb_quality_threshold (tenant_id, department_slug, metric, period, "
         "max_ratio, min_count) VALUES (%s, NULL, 'M1', 'week', 0.1, 1)", (TENANT,))
    body = _admin().get("/kb/quality/breaches?period=week&today=2026-10-08").json()
    assert [i for i in body["items"] if i["kind"] == "breach"] == []
    assert body["excluded_departments"] == ["eval"]


def test_dashboard_without_kb_admin_is_closed():
    res = _client("nv.read", "kb.read").get("/kb/quality/facets")
    assert res.status_code == 403 and "PERMISSION_DENIED" in res.text
