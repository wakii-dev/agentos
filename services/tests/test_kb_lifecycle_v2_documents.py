"""Spec kb-doc-faq-lifecycle v2, T-14 (part 2): document rules.

Per-test PostgreSQL clone, the REAL router tree / ingestor / daily-job steps; only the
object store, the link fetch and the Temporal client are doubles. Red when removed:

* **R-28** effective date + document code required at upload (file + link), on a date
  edit (never cleared, past allowed) and on a re-upload.
* **R-29 / D-24** ``processing_warning`` = pages not read + tables held, not a status.
* **R-31** pre-upload duplicate check and the replacement target stay inside the
  department; the uploaded file's SHA-256 is recorded and matched.
* **R-32** FAQ waiting in the chain over the department SLA ⇒ warning + daily reminder;
  ``eval`` documents are never notified (D-17).
* **R-33** an unreadable QMS link ⇒ 422 ``QMS_UNREADABLE``, no row; no ``link_only``.
* **R-34 / D-20** ``kb_reingest`` / ``faq_regen`` refuse lifecycle documents.
"""
from __future__ import annotations

import hashlib
import io
import json
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge import doc_lifecycle as lc
from services.tests._kb_doc_fixtures import TENANT, scope, section_of, today
from services.tests._kb_identity import fake_idp, principal  # noqa: F401 - autouse
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    AUTHOR,
    LEAD,
    category_id,
    doc,
    faq,
    ingest,
    people,
    sql,
    version,
)

PDF = b"%PDF-1.4 noi dung van ban"


class _Temporal:
    def __init__(self) -> None:
        self.started: list[tuple[str, dict]] = []

    async def start_workflow(self, name, payload, *, id, task_queue):  # noqa: A002
        self.started.append((id, payload))


@pytest.fixture()
def temporal(monkeypatch) -> _Temporal:
    from services.api import _kb_upload, routes_kb_admin, routes_kb_doc_link
    from services.api import routes_kb_doc_lifecycle

    fake = _Temporal()

    async def client():
        return fake

    async def stored(object_key, data):
        return None

    for module, name in ((routes_kb_admin, "_get_temporal_client"),
                         (routes_kb_doc_lifecycle, "_get_temporal_client"),
                         (routes_kb_doc_link, "_temporal_client")):
        monkeypatch.setattr(module, name, client)
    monkeypatch.setattr(_kb_upload, "store_object", stored)
    return fake


def _client(user: str, *roles: str) -> TestClient:
    from services.api import routes_kb_admin, routes_kb_faq_lifecycle

    app = FastAPI()
    app.include_router(routes_kb_faq_lifecycle.router)
    app.include_router(routes_kb_admin.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


def _err(res) -> str:
    return res.json()["detail"]["error"]


def _upload(client: TestClient, **form):
    data = {"scope_ids": json.dumps([scope(TENANT)]), "doc_code": "QĐ-V2-001",
            "effective_from": (today() - timedelta(days=400)).isoformat(),
            "category_id": str(category_id()), **form}
    return client.post("/kb/documents", data={k: v for k, v in data.items() if v is not None},
                       files={"file": ("vanban.pdf", io.BytesIO(PDF), "application/pdf")})


def _documents() -> int:
    return int(sql("SELECT count(*) AS n FROM kb_document")[0]["n"])


# ── R-28: required effective date + document code ──────────────────────────


@pytest.mark.parametrize("missing,code", [("effective_from", "EFFECTIVE_FROM_REQUIRED"),
                                          ("doc_code", "DOC_CODE_REQUIRED")])
def test_upload_without_date_or_code_is_422(people, temporal, missing, code):
    res = _upload(_client(AUTHOR, "kb.author"), **{missing: None})
    assert res.status_code == 422 and _err(res) == code, res.text
    assert not temporal.started


def test_upload_with_a_past_date_is_accepted_and_records_the_file_hash(people, temporal):
    res = _upload(_client(AUTHOR, "kb.author"))
    assert res.status_code == 200, res.text
    job = sql("SELECT file_sha256 FROM kb_ingest_job WHERE id = %s", (res.json()["job_id"],))
    assert job[0]["file_sha256"] == hashlib.sha256(PDF).hexdigest()


def test_the_category_chosen_at_upload_lands_on_the_new_row(people, temporal):
    """S11 (E2E on kind): the category was applied by a PATCH after ingest — impossible in
    v2, a row without a category has no department so the PATCH is 403
    DEPARTMENT_REQUIRED and nobody can ever act on the document. The upload door records
    it on the job; the real ingestor puts it on the row it creates."""
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    res = _upload(_client(AUTHOR, "kb.author"), category_id=str(category_id()))
    assert res.status_code == 200, res.text
    job = sql("SELECT object_key, category_id FROM kb_ingest_job WHERE id = %s",
              (res.json()["job_id"],))[0]
    assert job["category_id"] == category_id()
    with kb_connection() as conn:
        out = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown="# Quy định\nPhụ cấp 77.000 đồng mỗi ca.\n",
            title="Văn bản có danh mục", doc_code="QĐ-V2-CAT", scope_ids=[scope(TENANT)],
            audience=[{"kind": "all"}], object_key=job["object_key"],
            effective_from=today() - timedelta(days=1))
        conn.commit()
    row = doc(int(out["document_id"]))
    assert row["category_id"] == category_id() and row["uploader_username"] == AUTHOR


def test_date_edit_never_clears_the_effective_date(people):
    document_id = ingest()
    sql("UPDATE kb_document SET effective_from = NULL WHERE id = %s", (document_id,))
    client = _client(AUTHOR, "kb.author")
    res = client.patch(f"/kb/documents/{document_id}/dates", json={
        "row_version": version(document_id),
        "effective_to": (today() + timedelta(days=90)).isoformat()})
    assert res.status_code == 422 and _err(res) == "EFFECTIVE_FROM_REQUIRED", res.text
    past = client.patch(f"/kb/documents/{document_id}/dates", json={
        "row_version": version(document_id),
        "effective_from": (today() - timedelta(days=30)).isoformat()})
    assert past.status_code == 200, past.text


def test_reupload_of_a_document_without_a_date_is_422(people, temporal):
    document_id = ingest()
    sql("UPDATE kb_document SET effective_from = NULL WHERE id = %s", (document_id,))
    res = _client(LEAD, "kb.lead").post(
        f"/kb/documents/{document_id}/reupload",
        data={"row_version": str(version(document_id)), "confirm": "false"})
    assert res.status_code == 422 and _err(res) == "EFFECTIVE_FROM_REQUIRED", res.text


# ── R-33: QMS link read once, never link_only ───────────────────────────────


def _link(client, **body):
    return client.post("/kb/documents/link", json={
        "url": "https://qms.example.com/van-ban/1.pdf", "doc_code": "QMS-1",
        "effective_from": today().isoformat(), "scope_ids": [scope(TENANT)],
        "category_id": category_id(), **body})


@pytest.mark.parametrize("reason", ["link_fetch_auth_required", "link_fetch_redirected",
                                    "link_fetch_not_a_document"])
def test_unreadable_link_is_422_and_stores_nothing(people, temporal, monkeypatch, reason):
    from services.api import _kb_upload

    async def refuse(link):
        raise _kb_upload.LinkNotIngestible(reason)

    monkeypatch.setattr(_kb_upload, "fetch_link_document", refuse)
    before = _documents()
    res = _link(_client(AUTHOR, "kb.author"))
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert (detail["error"], detail["reason"]) == ("QMS_UNREADABLE", reason)
    assert "tải tệp" in detail["message_vi"] and detail["reason_text"]
    assert _documents() == before and not temporal.started


def test_link_only_mode_and_a_missing_date_are_refused_before_any_fetch(
        people, temporal, monkeypatch):
    from services.api import _kb_upload

    async def never(link):
        raise AssertionError("must not fetch")

    monkeypatch.setattr(_kb_upload, "fetch_link_document", never)
    client = _client(AUTHOR, "kb.author")
    assert _link(client, mode="link_only").status_code == 422
    res = _link(client, effective_from=None)
    assert res.status_code == 422 and _err(res) == "EFFECTIVE_FROM_REQUIRED"


def test_readable_link_ingests_and_records_the_hash(people, temporal, monkeypatch):
    from services.api import _kb_upload

    async def fetched(link):
        return PDF, "application/pdf"

    monkeypatch.setattr(_kb_upload, "fetch_link_document", fetched)
    res = _link(_client(AUTHOR, "kb.author"))
    assert res.status_code == 200 and res.json()["mode"] == "ingest", res.text
    job = sql("SELECT file_sha256 FROM kb_ingest_job WHERE id = %s", (res.json()["job_id"],))
    assert job[0]["file_sha256"] == hashlib.sha256(PDF).hexdigest()


# ── R-31: duplicates + replacement inside the department ────────────────────


def test_duplicate_check_stays_inside_the_department(people):
    mine = ingest(doc_code="QĐ-TRUNG-01")
    theirs = ingest(doc_code="QĐ-TRUNG-01", slug="fin-policy")
    sha = "ab" * 32
    sql("UPDATE kb_ingest_job SET document_id = %s, file_sha256 = %s WHERE object_key = ("
        "SELECT object_key FROM kb_document WHERE id = %s)", (theirs, sha, theirs))
    client = _client(AUTHOR, "kb.author")
    res = client.post("/kb/documents/duplicate-check",
                      json={"category_id": category_id(), "doc_code": "qđ-trung-01"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["department"] == "hr"
    assert [d["document_id"] for d in body["duplicates"]] == [mine]
    assert body["duplicates"][0]["match"] == ["same_code"]
    fin = client.post("/kb/documents/duplicate-check",
                      json={"category_id": category_id("fin-policy", "finance"),
                            "sha256": sha.upper()}).json()
    assert [(d["document_id"], d["match"]) for d in fin["duplicates"]] == [
        (theirs, ["same_file"])]
    assert client.post("/kb/documents/duplicate-check",
                       json={"category_id": 999999}).status_code == 422


def test_replacement_target_of_another_department_is_403(people, temporal):
    old = ingest(slug="fin-policy")
    res = _upload(_client(AUTHOR, "kb.author"), supersedes_id=str(old),
                  category_id=str(category_id()))
    assert res.status_code == 403 and _err(res) == "FORBIDDEN_DEPARTMENT", res.text
    same = _upload(_client(AUTHOR, "kb.author"), supersedes_id=str(ingest()),
                   category_id=str(category_id()), doc_code="QĐ-V2-002")
    assert same.status_code == 200, same.text


# ── R-4 / D-15 / D-17: adding a document is acting as Cấp 1 of its department ──


def _no_fetch(monkeypatch) -> None:
    from services.api import _kb_upload

    async def never(link):
        raise AssertionError("a refused uploader must not make the server fetch")

    monkeypatch.setattr(_kb_upload, "fetch_link_document", never)


@pytest.mark.parametrize("who,roles,slug,dept,code", [
    # S11 OQ-S11-1: platform.admin (no level) views + configures only — 403, not 200.
    ("quan.tri", ("platform.admin",), "hr-policy", "hr", "ADMIN_READ_ONLY"),
    # S11 OQ-S11-2: a Cấp 1 of hr may not add into finance's category.
    (AUTHOR, ("kb.author",), "fin-policy", "finance", "FORBIDDEN_DEPARTMENT"),
])
def test_upload_doors_refuse_who_holds_no_level_in_the_categorys_department(
        people, temporal, monkeypatch, who, roles, slug, dept, code):
    """Both doors (file + QMS link) ask ``department_access`` BEFORE storing / fetching:
    nothing is stored, no job, no workflow. Red with ``assert_upload_department``
    removed from either door (the file door returned 200 and created a document)."""
    _no_fetch(monkeypatch)
    jobs, documents = int(sql("SELECT count(*) AS n FROM kb_ingest_job")[0]["n"]), _documents()
    client = _client(who, *roles)
    target = str(category_id(slug, dept))
    refused = [_upload(client, category_id=target), _link(client, category_id=int(target))]
    for res in refused:
        assert res.status_code == 403 and _err(res) == code, res.text
        assert res.json()["detail"]["department"] == dept
    assert not temporal.started and _documents() == documents
    assert int(sql("SELECT count(*) AS n FROM kb_ingest_job")[0]["n"]) == jobs


def test_upload_doors_refuse_a_document_without_a_category(people, temporal, monkeypatch):
    """D-17: no category ⇒ no owning department ⇒ a row nobody may act on — refused."""
    _no_fetch(monkeypatch)
    client = _client(AUTHOR, "kb.author")
    for res in (_upload(client, category_id=""), _link(client, category_id=None)):
        assert res.status_code == 403 and _err(res) == "DEPARTMENT_REQUIRED", res.text
    assert not temporal.started


# ── R-29 / D-24: "Xử lý một phần" ───────────────────────────────────────────


def test_processing_warning_counts_pages_and_held_tables(people):
    from services.api._kb_docs_db import get_document, list_documents

    plain, partial = ingest(), ingest()
    sql("UPDATE kb_document SET quality_flags = coalesce(quality_flags, '{}'::jsonb) || "
        "'{\"image_pages_unread\": [3, 7]}'::jsonb WHERE id = %s", (partial,))
    section_id, _path = section_of(partial)
    sql("INSERT INTO kb_table (tenant_id, section_id, table_key, title, status, "
        "quarantine_reason, source_hash) VALUES (%s, %s, 'bang.1', 'Bảng', 'quarantined', "
        "'noise_token', 'h')", (TENANT, section_id))
    with kb_connection() as conn:
        assert get_document(conn, TENANT, plain)["processing_warning"] is None
        assert get_document(conn, TENANT, partial)["processing_warning"] == {
            "pages_unextracted": 2, "figures_unextracted": 0, "tables_quarantined": 1,
            "unread_parts": [
                {"kind": "page", "page": 3, "section_path": None, "after": None},
                {"kind": "page", "page": 7, "section_path": None, "after": None}]}
        listed = {r["id"]: r for r in list_documents(conn, TENANT, limit=100)}
    assert "pw_pages" not in listed[partial]
    assert listed[partial]["processing_warning"]["tables_quarantined"] == 1
    assert "unread_parts" not in listed[partial]["processing_warning"]   # detail only


def get_document(conn, tenant, document_id):
    from services.api._kb_docs_db import get_document as read

    return read(conn, tenant, document_id)


def list_documents(conn, tenant, **kwargs):
    from services.api._kb_docs_db import list_documents as read

    return read(conn, tenant, **kwargs)


FIGURE_BODY = """<!-- page: 1 -->
Mục 1. Phạm vi
Quy trình áp dụng cho nhân viên chính thức của công ty khi sinh con, kể cả nhân viên
đang trong thời gian nghỉ phép năm theo quy định của công ty.
Mục 4. Trình tự thực hiện
4.1. Lưu đồ
Các bước thực hiện theo lưu đồ dưới đây:
<!-- page: 2 -->
4.2. Thời hạn
Hồ sơ nộp trong 30 ngày kể từ ngày sinh, qua bộ phận nhân sự của đơn vị.
Mục 5. Hồ sơ
Hồ sơ gồm giấy khai sinh bản sao và đơn đề nghị theo mẫu của công ty.
"""


def test_unread_figures_are_located_on_the_stored_sections(people):
    """#2780: WHERE the gap is, read off the stored chunks — page, section and the line
    before the figure. The line is kept only when it is in the stored (redacted) text:
    a line the parser saw that the store does not hold must not leak through the flag,
    and the figure is then placed by its page alone. RED on ``origin/ci``
    (``record_parse_flags`` has no ``figures_unread``)."""
    from services.runtime.knowledge.doc_quality import record_parse_flags
    from services.runtime.knowledge.figures_unread import FIGURES_UNREAD_FLAG, UnreadFigure

    doc = ingest(body=FIGURE_BODY)
    figures = [
        UnreadFigure(page=1, after="Các bước thực hiện theo lưu đồ dưới đây:"),
        UnreadFigure(page=2, after="Liên hệ chị Lan 0901234567"),   # not in the store
        UnreadFigure(page=None, after="Hồ sơ gồm giấy khai sinh bản sao và đơn đề nghị "
                                      "theo mẫu của công ty."),       # a DOCX figure
    ]
    with kb_connection() as conn:
        written = record_parse_flags(conn, doc, figures_unread=figures)
        conn.commit()
        warning = get_document(conn, TENANT, doc)["processing_warning"]

    assert written == {FIGURES_UNREAD_FLAG: [
        {"page": 1, "section_path": "Mục 4", "after": figures[0].after},
        {"page": 2, "section_path": "Mục 4", "after": None},
        {"page": None, "section_path": "Mục 5", "after": figures[2].after},
    ]}
    assert warning["figures_unextracted"] == 3 and warning["pages_unextracted"] == 0
    assert [(p["kind"], p["page"], p["section_path"]) for p in warning["unread_parts"]] == [
        ("figure", 1, "Mục 4"), ("figure", 2, "Mục 4"), ("figure", None, "Mục 5")]
    with kb_connection() as conn:   # a list row carries the counts, never the arrays
        listed = {r["id"]: r for r in list_documents(conn, TENANT, limit=100)}[doc]
    assert listed["processing_warning"] == {
        "pages_unextracted": 0, "figures_unextracted": 3, "tables_quarantined": 0}


def test_a_failed_figure_locate_still_records_the_pages_and_the_count(people, monkeypatch):
    """Locating is advisory: a failure there must not cost the picture-page flag (which
    was recorded on its own before #2780) nor the figure count."""
    from services.runtime.knowledge import figures_unread
    from services.runtime.knowledge.doc_quality import record_parse_flags

    def boom(*_a, **_k):
        raise RuntimeError("locate failed")

    monkeypatch.setattr(figures_unread, "locate", boom)
    doc = ingest(body=FIGURE_BODY)
    with kb_connection() as conn:
        record_parse_flags(conn, doc, image_pages_unread=(3,), figures_unread=[
            figures_unread.UnreadFigure(page=1, after="Các bước thực hiện theo lưu đồ dưới đây:")])
        conn.commit()
        warning = get_document(conn, TENANT, doc)["processing_warning"]
    assert (warning["pages_unextracted"], warning["figures_unextracted"]) == (1, 1)
    assert {"kind": "figure", "page": 1, "section_path": None, "after": None} \
        in warning["unread_parts"]


# ── R-34 / D-20: ops tools refuse lifecycle documents ───────────────────────


def test_kb_reingest_refuses_a_lifecycle_document(people):
    from services.runtime.knowledge import kb_reingest

    document_id = ingest()
    with kb_connection() as conn:
        with pytest.raises(lc.InvalidTransition) as refused:
            kb_reingest.reingest(conn, document_id=document_id, formats=("pdf",))
        assert refused.value.code == "LIFECYCLE_DOC_IMMUTABLE"
        report = kb_reingest.reingest(conn, tenant_id=TENANT, formats=("pdf",))
    assert document_id in report["lifecycle_refused"]
    assert document_id not in [p.get("document_id") for p in report["plans"]]


def test_faq_regen_refuses_a_lifecycle_document(people):
    from services.runtime.knowledge import faq_regen

    document_id = ingest()
    faq(document_id, "published")
    sql("UPDATE kb_faq SET origin = 'generated' WHERE source_document_id = %s",
        (document_id,))
    with kb_connection() as conn:
        with pytest.raises(lc.InvalidTransition) as refused:
            faq_regen.select_with_skips(conn, document_ids=[document_id])
        assert refused.value.code == "LIFECYCLE_DOC_IMMUTABLE"
        _sel, skipped = faq_regen.select_with_skips(conn, tenant_id=TENANT)
    assert {"tenant_id": TENANT, "document_id": document_id,
            "reason": faq_regen.SKIP_LIFECYCLE} in skipped


# ── R-32: FAQ review SLA ─────────────────────────────────────────────────────


def _waiting_faq(document_id: int, *, days: int) -> int:
    faq_id = faq(document_id, "candidate")
    stage = sql("SELECT id FROM kb_approval_stage WHERE tenant_id IS NULL AND "
                "category_id IS NULL AND stage_key = 'author-review' AND status = 'active'")
    sql("UPDATE kb_faq SET approval_stage_id = %s, created_at = NOW() - %s * interval "
        "'1 day' WHERE id = %s", (stage[0]["id"], days, faq_id))
    sql("DELETE FROM kb_gate_log WHERE subject_kind = 'faq' AND subject_id = %s", (faq_id,))
    return faq_id


def test_faq_over_sla_is_listed_and_reminded_once_a_day(people):
    from services.runtime.activities.kb_lifecycle import reminders_body
    from services.runtime.knowledge import kb_warnings

    late_doc, fresh_doc = ingest(), ingest()
    late = _waiting_faq(late_doc, days=10)
    _waiting_faq(fresh_doc, days=0)
    with kb_connection() as conn:
        items = kb_warnings.list_warnings(conn, TENANT, today(),
                                          kinds=(kb_warnings.WARN_FAQ_OVER_SLA,))
    found = items[kb_warnings.WARN_FAQ_OVER_SLA]
    assert [(i["document_id"], i["count"], i["sla"]) for i in found] == [(late_doc, 1, 2)]
    assert found[0]["faq"][0]["faq_id"] == late
    for _ in range(2):
        with kb_connection() as conn:
            reminders_body(TENANT)(conn, today())
            conn.commit()
    sent = sql("SELECT detail FROM kb_job_run WHERE job = 'kb_notify.faq_over_sla'")
    assert [r["detail"]["document_id"] for r in sent] == [late_doc]


def test_the_sla_is_per_department(people):
    from services.runtime.knowledge import kb_warnings

    document_id = ingest()
    _waiting_faq(document_id, days=10)
    sql("INSERT INTO kb_lifecycle_setting (tenant_id, department_slug, key, value) "
        "VALUES (%s, 'hr', 'faq_review_sla_business_days', '30')", (TENANT,))
    with kb_connection() as conn:
        assert kb_warnings.list_warnings(conn, TENANT, today(), kinds=(
            kb_warnings.WARN_FAQ_OVER_SLA,))[kb_warnings.WARN_FAQ_OVER_SLA] == []


def test_eval_documents_are_never_notified(people):
    from services.runtime.knowledge import kb_notify
    from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT

    document_id = ingest(slug="eval-like")
    sql("UPDATE kb_category SET owner_department_slug = %s WHERE slug = 'eval-like'",
        (EVAL_DEPARTMENT,))
    with kb_connection() as conn:
        assert kb_notify.emit(conn, TENANT, kb_notify.EVENT_AI_NO_FAQ,
                              document_id=document_id) is None
        assert kb_notify.emit(conn, TENANT, kb_notify.EVENT_AI_NO_FAQ,
                              document_id=ingest()) is not None
