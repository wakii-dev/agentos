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
from services.api.app import app
from services.api.auth import current_principal
from services.runtime.knowledge import (
    faq_store, kb_audience_directory, kb_notify, kb_warnings, serving_gate,
)
from services.runtime.migrations._kb_vocab import DOC_LIFECYCLE_TERMINAL
from services.tests._kb_directory import install
from services.tests._kb_doc_fixtures import BODY, TENANT, UPLOADER, doc, hdr, section_of, today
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
    """The items of ``kind``; ``[]`` for ``audience_unmatched`` read WITHOUT a directory set
    (that kind is then absent from the result — see the audience cases below)."""
    with kb_connection() as conn:
        return kb_warnings.list_warnings(conn, TENANT, day or today(), kinds=(kind,),
                                         **kwargs).get(kind, [])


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


# ── audience_unmatched (spec kb-audience-directory-picker R-7, R-8) ──────────

AUDIENCE = kb_warnings.WARN_AUDIENCE_UNMATCHED
#: What the identity directory knows (``kb_audience_directory.options(...).known_pairs()``).
KNOWN = frozenset({("group", "/kb/hr/lead"), ("role", "hr.lead")})
OLD_KINDS = tuple(k for k in kb_warnings.WARNING_KINDS if k != AUDIENCE)


def set_audience(document_id: int, *pairs: tuple[str, str]) -> None:
    sql("DELETE FROM kb_document_audience WHERE document_id = %s", (document_id,))
    for kind, value in pairs:
        sql("INSERT INTO kb_document_audience (document_id, tenant_id, kind, value) "
            "VALUES (%s, %s, %s, %s)", (document_id, TENANT, kind, value))


def unmatched_docs(**kwargs) -> list[dict]:
    return warnings(AUDIENCE, known_audience=KNOWN, **kwargs)


def test_audience_a_document_naming_a_group_the_directory_lacks_is_listed_with_it():
    document_id = lifecycle_doc("effective")
    set_audience(document_id, ("group", "ECOM"), ("group", "/kb/hr/lead"), ("role", "hr.lead"))
    listed = unmatched_docs()
    assert ids(listed) == {document_id}
    item = listed[0]
    assert item["kind"] == AUDIENCE and item["unmatched"] == [{"kind": "group", "value": "ECOM"}]
    assert item["since"] is None and item["department_slug"] == HR
    assert item["display_code"].startswith("VB-2026-") and item["title"]
    assert not {"aud_kind", "aud_value", "tenant_id"} & set(item)


def test_audience_one_item_per_document_names_every_unmatched_entry():
    document_id = lifecycle_doc("pending_effective")
    set_audience(document_id, ("role", "ghost.role"), ("group", "ECOM"), ("group", "/kb/hr/lead"))
    listed = unmatched_docs()
    assert len(listed) == 1
    assert listed[0]["unmatched"] == [{"kind": "group", "value": "ECOM"},
                                      {"kind": "role", "value": "ghost.role"}]


def test_audience_known_entries_and_all_are_not_reported():
    on_group = lifecycle_doc("effective")
    set_audience(on_group, ("group", "/kb/hr/lead"))
    on_role = lifecycle_doc("effective")
    set_audience(on_role, ("role", "hr.lead"))
    everyone = lifecycle_doc("effective")
    set_audience(everyone, ("all", ""))
    assert unmatched_docs() == []


@pytest.mark.parametrize("lifecycle", DOC_LIFECYCLE_TERMINAL)
def test_audience_a_document_in_a_terminal_state_is_not_reported(lifecycle):
    document_id = lifecycle_doc(lifecycle)
    set_audience(document_id, ("group", "ECOM"))
    assert unmatched_docs() == []


def test_audience_pre_lifecycle_documents_and_other_tenants_are_not_reported():
    document_id = doc(title="Văn bản cũ", doc_code="QĐ-OLD-0002",
                      audience=[{"kind": "group", "value": "ECOM"}])
    assert document_id not in ids(unmatched_docs())
    with kb_connection() as conn:
        assert kb_warnings.list_warnings(conn, "long_chau", today(), kinds=(AUDIENCE,),
                                         known_audience=KNOWN)[AUDIENCE] == []


def test_audience_follows_the_department_scope_of_the_other_kinds():
    hr_doc = lifecycle_doc("effective")
    fin_doc = lifecycle_doc("effective", category=FIN_CATEGORY, department=FIN)
    no_owner = lifecycle_doc("effective", category=None)
    for document_id in (hr_doc, fin_doc, no_owner):
        set_audience(document_id, ("group", "ECOM"))
    assert ids(unmatched_docs()) == {hr_doc, fin_doc, no_owner}
    assert ids(unmatched_docs(departments=frozenset({HR}))) == {hr_doc, no_owner}
    assert ids(unmatched_docs(departments=frozenset({HR}), include_unowned=False)) == {hr_doc}


def test_audience_without_a_directory_set_the_kind_is_skipped_not_zero():
    """The daily job passes no set (it must never reach Keycloak): the kind is ABSENT from
    the result — also when asked for by name — never an empty list that reads as "all ok"."""
    document_id = lifecycle_doc("effective")
    set_audience(document_id, ("group", "ECOM"))
    with kb_connection() as conn:
        everything = kb_warnings.list_warnings(conn, TENANT, today())
        named = kb_warnings.list_warnings(conn, TENANT, today(), kinds=(AUDIENCE,))
        tally = kb_warnings.counts(conn, TENANT, today())
        with_set = kb_warnings.counts(conn, TENANT, today(), known_audience=KNOWN)
    assert set(everything) == set(OLD_KINDS) and named == {}
    assert AUDIENCE not in tally and with_set[AUDIENCE] == 1


# ── the Portal reads: the set comes from the directory, once per request ─────


@pytest.fixture()
def directory(monkeypatch):
    return install(monkeypatch)


def _admin() -> TestClient:
    return _client("platform.admin", user="root.admin")


def test_audience_api_lists_the_item_and_counts_it_with_nothing_unavailable(directory):
    bad = lifecycle_doc("effective")
    set_audience(bad, ("group", "ECOM"))
    good = lifecycle_doc("effective")
    set_audience(good, ("group", "/kb/hr/lead"))
    body = _admin().get("/kb/warnings", params={"kind": AUDIENCE}).json()
    assert [i["document_id"] for i in body["items"]] == [bad]
    assert body["items"][0]["unmatched"] == [{"kind": "group", "value": "ECOM"}]
    assert body["counts"] == {AUDIENCE: 1} and body["unavailable"] == []
    counts = _admin().get("/kb/warnings/counts").json()
    assert counts["counts"][AUDIENCE] == 1 and counts["unavailable"] == []
    assert counts["total"] == sum(counts["counts"].values())


def test_audience_api_a_directory_that_cannot_answer_is_unavailable_and_the_rest_is_intact(
        directory):
    lifecycle_doc("pending_effective")
    scan()
    bad = lifecycle_doc("effective")
    set_audience(bad, ("group", "ECOM"))
    up = _admin().get("/kb/warnings/counts").json()
    directory.fail = True
    kb_audience_directory.clear_cache()  # the first read cached the set; start cold
    down = _admin().get("/kb/warnings/counts")
    assert down.status_code == 200
    down = down.json()
    assert down["unavailable"] == [AUDIENCE] and up["unavailable"] == []
    assert AUDIENCE not in down["counts"]  # not 0: not checked
    assert down["counts"] == {k: v for k, v in up["counts"].items() if k != AUDIENCE}
    assert set(down["counts"]) == set(OLD_KINDS) and down["total"] == sum(down["counts"].values())
    listed = _admin().get("/kb/warnings").json()
    assert listed["unavailable"] == [AUDIENCE] and bad not in {
        i["document_id"] for i in listed["items"] if i["kind"] == AUDIENCE}
    named = _admin().get("/kb/warnings", params={"kind": AUDIENCE}).json()
    assert named["items"] == [] and named["counts"] == {} and named["unavailable"] == [AUDIENCE]


def test_audience_api_an_outage_is_not_retried_on_every_read_for_the_backoff(
        directory, monkeypatch):
    """Review F1: while the directory is down, a warnings read does not pay the admin
    client's retry again for ``DIRECTORY_DOWN_BACKOFF_SECONDS`` — it still says
    ``unavailable`` (never a set) — and asks again once the window is over."""
    from services.api import routes_kb_warnings

    directory.fail = True
    clock = [1000.0]
    monkeypatch.setattr(routes_kb_warnings, "_clock", lambda: clock[0])
    assert _admin().get("/kb/warnings/counts").json()["unavailable"] == [AUDIENCE]
    asked = len(directory.calls)
    assert asked > 0
    assert _admin().get("/kb/warnings/counts").json()["unavailable"] == [AUDIENCE]
    assert len(directory.calls) == asked  # inside the window: not asked again
    directory.fail = False
    clock[0] += routes_kb_warnings.DIRECTORY_DOWN_BACKOFF_SECONDS + 1
    assert _admin().get("/kb/warnings/counts").json()["unavailable"] == []
    assert len(directory.calls) > asked


def test_audience_api_the_directory_is_not_asked_for_other_kinds(directory):
    lifecycle_doc("effective")
    res = _admin().get("/kb/warnings", params={"kind": kb_warnings.WARN_EXPIRING})
    assert res.status_code == 200 and res.json()["unavailable"] == []
    assert directory.calls == []


def test_audience_api_patching_the_audience_to_a_known_group_clears_the_warning(directory):
    """R-8: the HR fix path — PATCH the audience through the real door, the next read of the
    warning no longer lists the document."""
    document_id = lifecycle_doc("effective")
    set_audience(document_id, ("group", "ECOM"))
    assert [i["document_id"] for i in
            _admin().get("/kb/warnings", params={"kind": AUDIENCE}).json()["items"]] == [
                document_id]
    res = TestClient(app, raise_server_exceptions=False).patch(
        f"/kb/documents/{document_id}", headers=hdr(UPLOADER),
        json={"audience": [{"kind": "group", "value": "/kb/hr/lead"}]})
    assert res.status_code == 200, res.text
    assert _admin().get("/kb/warnings", params={"kind": AUDIENCE}).json()["items"] == []
    refused = TestClient(app, raise_server_exceptions=False).patch(
        f"/kb/documents/{document_id}", headers=hdr(UPLOADER),
        json={"audience": [{"kind": "group", "value": "ECOM"}]})
    assert refused.status_code == 422  # and it cannot be put back
