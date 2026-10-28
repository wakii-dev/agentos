"""T-6 (spec kb-doc-faq-lifecycle R-15, BR-06, OQ-5): the "văn bản thiếu FAQ" lists and
the reminder lists, and the Portal API that shows them (counts + items).

Real Postgres, real SQL: documents go through the ingest door (``_kb_doc_fixtures.doc``),
FAQ through ``faq_store.insert_faq``, serving through ``serving_gate.recompute``.
The helpers here are shared by ``test_kb_notify.py`` and ``test_kb_lifecycle_job.py``.
"""
from __future__ import annotations

import itertools
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge import faq_store, kb_notify, kb_warnings, serving_gate
from services.tests._kb_doc_fixtures import BODY, TENANT, doc, section_of, today
from services.tests._kb_identity import fake_idp, grant, principal  # noqa: F401 - autouse

HR, FIN = "hr", "finance"
HR_CATEGORY, FIN_CATEGORY = "human-resources", "finance-accounting"
_SEQ = itertools.count(1)


# ── shared helpers ───────────────────────────────────────────────────────────


def sql(statement: str, params: tuple | dict = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(statement, params)
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        conn.commit()
    return rows


def lifecycle_doc(lifecycle: str = "effective", *, category: str | None = HR_CATEGORY,
                  department: str | None = HR, uploader: str = "nv.soan", **cols) -> int:
    """An ingested document with lifecycle columns set, filed under ``category`` whose
    owner department is ``department``."""
    n = next(_SEQ)
    document_id = doc(title=f"Quy định số {n}", doc_code=f"QĐ-WN-{n:04d}",
                      body=f"{BODY}\nPhụ lục {n:04d}: đơn vị số {n}.\n")
    if category:
        sql("UPDATE kb_category SET owner_department_slug = %s WHERE slug = %s",
            (department, category))
        sql("UPDATE kb_document SET category_id = (SELECT id FROM kb_category WHERE slug = %s "
            "ORDER BY (tenant_id IS NULL) DESC, id LIMIT 1) WHERE id = %s",
            (category, document_id))
    fields = {"lifecycle_status": lifecycle, "uploader_username": uploader,
              "display_code": f"VB-2026-{n:05d}", **cols}
    if lifecycle == "ocr_review":
        fields.setdefault("status", "ocr_review")
    sets = ", ".join(f"{k} = %({k})s" for k in fields)
    sql(f"UPDATE kb_document SET {sets} WHERE id = %(id)s", {**fields, "id": document_id})
    return document_id


def add_faq(document_id: int, status: str = "published", question: str | None = None) -> int:
    section_id, section_path = section_of(document_id)
    question = question or f"Câu hỏi {next(_SEQ)} về nghỉ phép?"
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=question, answer="Nhân viên được nghỉ 12 ngày phép.",
            answer_spans=["Nhân viên được nghỉ 12 ngày phép mỗi năm."],
            document_id=document_id, section_id=section_id, section_path=section_path,
            status=status, published_by="gate:test" if status == "published" else None)
        conn.commit()
    return faq_id


def set_faq(faq_id: int, status: str) -> None:
    sql("UPDATE kb_faq SET status = %s WHERE id = %s", (status, faq_id))


def recompute(document_id: int) -> serving_gate.ServingState:
    with kb_connection() as conn:
        state = serving_gate.recompute(conn, TENANT, document_id)
        conn.commit()
    return state


def member(user: str, department: str, role: str) -> None:
    """The IdP grants ``user`` group ``kb/<department>/<level>`` (ADR-0097, no AgentOS row)."""
    grant(user, department, role)


def setting(key: str, value, *, department: str | None = None) -> None:
    import json

    sql("INSERT INTO kb_lifecycle_setting (tenant_id, department_slug, key, value) "
        "VALUES (%s, %s, %s, %s::jsonb)", (TENANT, department, key, json.dumps(value)))


def scan(day: date | None = None) -> dict:
    with kb_connection() as conn:
        result = kb_warnings.scan_empty_faq(conn, TENANT, day or today())
        conn.commit()
    return result


def warnings(kind: str, day: date | None = None, **kwargs) -> list[dict]:
    with kb_connection() as conn:
        return kb_warnings.list_warnings(conn, TENANT, day or today(), kinds=(kind,),
                                         **kwargs)[kind]


def ids(items: list[dict]) -> set[int]:
    return {int(i["document_id"]) for i in items}


def outbox(event: str | None = None) -> list[dict]:
    return sql("SELECT id, job, outcome, detail FROM kb_job_run WHERE tenant_id = %s "
               "AND job LIKE %s ORDER BY id",
               (TENANT, kb_notify.JOB_PREFIX + (event or "%")))


def serving_doc(**kwargs) -> tuple[int, int]:
    document_id = lifecycle_doc(**kwargs)
    faq_id = add_faq(document_id)
    assert recompute(document_id).serving is True
    return document_id, faq_id


# ── BR-06 (a) ────────────────────────────────────────────────────────────────


def test_a_serving_document_losing_its_last_faq_is_reported_at_once_and_listed():
    document_id, faq_id = serving_doc()
    set_faq(faq_id, "rejected")  # Huỷ the last approved FAQ — no confirmation asked
    state = recompute(document_id)
    assert state.serving is True and state.empty_faq_since is not None
    with kb_connection() as conn:
        first = kb_warnings.on_serving_state(conn, TENANT, state)
        again = kb_warnings.on_serving_state(conn, TENANT, state)  # same episode
        conn.commit()
    assert first is not None and again is None
    rows = outbox(kb_notify.EVENT_EMPTY_FAQ_SERVING)
    assert len(rows) == 1 and rows[0]["outcome"] == "running"
    assert rows[0]["detail"]["document_id"] == document_id
    assert ids(warnings(kb_warnings.WARN_EMPTY_SERVING)) == {document_id}


def test_a_document_with_an_approved_faq_is_not_reported_and_leaves_when_one_returns():
    document_id, faq_id = serving_doc()
    with kb_connection() as conn:
        assert kb_warnings.on_serving_state(
            conn, TENANT, serving_gate.recompute(conn, TENANT, document_id)) is None
    set_faq(faq_id, "rejected")
    recompute(document_id)
    add_faq(document_id)
    assert recompute(document_id).empty_faq_since is None
    assert warnings(kb_warnings.WARN_EMPTY_SERVING) == []


def test_the_scan_repairs_a_drifted_serving_flag_through_the_one_writer():
    document_id, faq_id = serving_doc()
    set_faq(faq_id, "retracted")  # an event path forgot to recompute
    assert warnings(kb_warnings.WARN_EMPTY_SERVING) == []
    assert scan()["repaired"] == [document_id]
    assert ids(warnings(kb_warnings.WARN_EMPTY_SERVING)) == {document_id}
    assert scan() == {"entered": [], "left": [], "repaired": []}


# ── BR-06 (b) ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("lifecycle", ["pending_effective", "effective"])
def test_b_not_serving_ready_document_with_no_active_faq_enters_the_job_list(lifecycle):
    empty = lifecycle_doc(lifecycle)
    ai_none = lifecycle_doc(lifecycle, ai_no_faq=True)
    with_open = lifecycle_doc(lifecycle)
    add_faq(with_open, status="candidate")
    processing = lifecycle_doc(lifecycle, status="processing")
    failed = lifecycle_doc(lifecycle, status="failed")
    assert warnings(kb_warnings.WARN_EMPTY_NOT_SERVING) == []  # listed by the JOB only
    result = scan()
    assert set(result["entered"]) == {empty, ai_none}
    listed = warnings(kb_warnings.WARN_EMPTY_NOT_SERVING)
    assert ids(listed) == {empty, ai_none}
    assert {i["document_id"]: i["ai_no_faq"] for i in listed}[ai_none] is True
    assert processing not in ids(listed) and failed not in ids(listed)
    assert scan() == {"entered": [], "left": [], "repaired": []}  # idempotent


def test_b_since_is_kept_across_scans_and_cleared_when_an_active_faq_returns():
    document_id = lifecycle_doc("pending_effective")
    scan()
    since = warnings(kb_warnings.WARN_EMPTY_NOT_SERVING)[0]["since"]
    scan(today() + timedelta(days=1))
    assert warnings(kb_warnings.WARN_EMPTY_NOT_SERVING)[0]["since"] == since
    add_faq(document_id, status="candidate")
    assert scan()["left"] == [document_id]
    assert warnings(kb_warnings.WARN_EMPTY_NOT_SERVING) == []


def test_b_a_document_back_in_processing_or_terminal_leaves_the_list():
    reupload = lifecycle_doc("effective")
    removed = lifecycle_doc("effective")
    scan()
    sql("UPDATE kb_document SET status = 'processing' WHERE id = %s", (reupload,))
    sql("UPDATE kb_document SET lifecycle_status = 'removed' WHERE id = %s", (removed,))
    assert set(scan()["left"]) == {reupload, removed}


def test_pre_lifecycle_documents_are_never_listed():
    document_id = doc(title="Văn bản cũ", doc_code="QĐ-OLD-0001")
    scan()
    for kind in kb_warnings.WARNING_KINDS:
        assert document_id not in ids(warnings(kind))


# ── reminders ────────────────────────────────────────────────────────────────


def test_expiring_within_the_notice_days_from_settings():
    soon = lifecycle_doc("effective", effective_to=today() + timedelta(days=7))
    later = lifecycle_doc("effective", effective_to=today() + timedelta(days=8))
    listed = warnings(kb_warnings.WARN_EXPIRING)
    assert ids(listed) == {soon}
    assert listed[0]["since"] == (today() + timedelta(days=7)).isoformat()
    setting("expiry_notice_days", 10, department=HR)  # department row wins over the seed
    assert ids(warnings(kb_warnings.WARN_EXPIRING)) == {soon, later}


def test_business_days_skip_weekends():
    friday = date(2026, 10, 23)
    assert kb_warnings.business_days_between(friday, date(2026, 10, 26)) == 1  # Monday
    assert kb_warnings.business_days_between(friday, date(2026, 10, 27)) == 2
    assert kb_warnings.business_days_between(friday, friday) == 0


def test_ocr_waiting_over_the_sla_in_business_days():
    document_id = lifecycle_doc("ocr_review")
    since = datetime(2026, 10, 23, 9, tzinfo=timezone.utc)  # a Friday
    sql("UPDATE kb_document SET updated_at = %s WHERE id = %s", (since, document_id))
    assert warnings(kb_warnings.WARN_OCR_OVER_SLA, date(2026, 10, 27)) == []  # 2 days
    assert ids(warnings(kb_warnings.WARN_OCR_OVER_SLA, date(2026, 10, 28))) == {document_id}


def test_a_replacement_past_its_effective_date_and_not_serving_is_overdue_with_its_pending_faq():
    old, _ = serving_doc()
    new = lifecycle_doc("effective", supersedes_id=old, replace_confirmed=True,
                        effective_from=today())
    pending = add_faq(new, status="candidate", question="Câu NV thêm chờ duyệt?")
    future = lifecycle_doc("pending_effective", supersedes_id=old,
                           effective_from=today() + timedelta(days=3))
    listed = warnings(kb_warnings.WARN_CUTOVER_OVERDUE)
    assert ids(listed) == {new} and future not in ids(listed)
    assert [f["faq_id"] for f in listed[0]["pending_faq"]] == [pending]
    sql("UPDATE kb_document SET lifecycle_status = 'superseded' WHERE id = %s", (old,))
    assert warnings(kb_warnings.WARN_CUTOVER_OVERDUE) == []  # cut over


def test_missing_setting_without_default_fails_loud():
    with kb_connection() as conn, pytest.raises(KeyError):
        kb_warnings.lifecycle_setting(conn, TENANT, "no_such_key")


def test_unknown_kind_is_refused():
    with kb_connection() as conn, pytest.raises(ValueError):
        kb_warnings.list_warnings(conn, TENANT, today(), kinds=("nope",))


# ── Portal API (R-15: counts + list) ─────────────────────────────────────────


def _client(*roles: str, user: str) -> TestClient:
    from services.api import routes_kb_warnings

    app = FastAPI()
    app.include_router(routes_kb_warnings.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def two_departments() -> dict[str, int]:
    hr = lifecycle_doc("pending_effective")
    fin = lifecycle_doc("pending_effective", category=FIN_CATEGORY, department=FIN)
    nobody = lifecycle_doc("pending_effective", category=None)
    scan()
    member("hr.lead1", HR, "kb.lead")
    member("fin.lead1", FIN, "kb.lead")
    return {"hr": hr, "fin": fin, "nobody": nobody}


def test_api_counts_and_list_are_scoped_to_the_callers_department(two_departments):
    """A lead sees their department + categories with no owner (governed by role alone,
    ``department_access``) — never another department's documents."""
    lead = _client("kb.lead", user="hr.lead1")
    res = lead.get("/kb/warnings/counts")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["counts"][kb_warnings.WARN_EMPTY_NOT_SERVING] == 2 and body["total"] == 2
    items = lead.get("/kb/warnings",
                     params={"kind": kb_warnings.WARN_EMPTY_NOT_SERVING}).json()["items"]
    assert {i["document_id"] for i in items} == {two_departments["hr"],
                                                 two_departments["nobody"]}
    items = lead.get("/kb/warnings", params={"department": HR}).json()["items"]
    assert [i["document_id"] for i in items] == [two_departments["hr"]]
    item = items[0]
    assert item["display_code"].startswith("VB-2026-") and item["title"] and item["since"]
    assert "tenant_id" not in item


def test_api_admin_reads_every_department_and_can_filter(two_departments):
    admin = _client("platform.admin", user="root.admin")
    items = admin.get("/kb/warnings").json()["items"]
    assert {i["document_id"] for i in items} == set(two_departments.values())
    only_fin = admin.get("/kb/warnings", params={"department": FIN}).json()["items"]
    assert [i["document_id"] for i in only_fin] == [two_departments["fin"]]


def test_api_a_reader_outside_every_department_sees_nothing(two_departments):
    res = _client("finance.approver", user="nv.thuong").get("/kb/warnings/counts")
    assert res.status_code == 200 and res.json()["total"] == 0
    other = _client("kb.lead", user="hr.lead1").get("/kb/warnings",
                                                    params={"department": FIN})
    assert other.json()["items"] == []


def test_api_unknown_kind_is_422(two_departments):
    res = _client("kb.lead", user="hr.lead1").get("/kb/warnings", params={"kind": "x"})
    assert res.status_code == 422
