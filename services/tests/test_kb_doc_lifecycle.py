"""Spec kb-doc-faq-lifecycle T-4: the DOCUMENT lifecycle — states (R-1), cascade (BR-02),
classification at upload, the daily date step, dates (R-13 / UC11 / BR-07), removal
(UC5 / UC12) and the audit rows (BR-14).

Real Postgres clone, real ingest (``KnowledgeIngestor`` with a recorded
``kb_ingest_job`` — the upload door), real ``serving_gate``. The helpers here are shared
by ``test_kb_doc_lifecycle_replacement.py`` and ``test_kb_doc_lifecycle_api.py``.
"""
from __future__ import annotations

import itertools
import json
from datetime import timedelta

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import doc_lifecycle as lc
from services.runtime.knowledge import doc_lifecycle_actions as actions
from services.runtime.knowledge import faq_store, serving_gate
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.object_keys import kb_object_key
from services.runtime.migrations import _kb_vocab as V
from services.tests._kb_doc_fixtures import BODY, TENANT, scope, today
from services.tests._kb_identity import (  # noqa: F401 - autouse
    claims, fake_idp, grant, principal)

AUTHOR, LEAD, OTHER_LEAD, ADMIN = "hr.author1", "hr.lead1", "fin.lead1", "plat.admin1"
AUTHOR_ROLES, LEAD_ROLES, ADMIN_ROLES = ["kb.author"], ["kb.lead"], ["platform.admin"]
DEPT, CATEGORY = "hr", "hr-policy"
ANSWER = "Nhân viên được nghỉ 12 ngày phép mỗi năm."
_SEQ = itertools.count(1)


# ── shared helpers ───────────────────────────────────────────────────────────


def sql(statement: str, params: tuple | dict = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(statement, params)
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        conn.commit()
    return rows


def run(fn, *args, **kwargs):
    """Call ``fn(conn, *args, **kwargs)`` in one transaction and commit. ``roles`` given
    with an ``actor`` become that actor's token claims (fake IdP groups, ADR-0097)."""
    if "actor" in kwargs and isinstance(kwargs.get("roles"), (list, tuple)):
        kwargs["roles"] = claims(kwargs["actor"], *kwargs["roles"])
    with kb_connection() as conn:
        out = fn(conn, *args, **kwargs)
        conn.commit()
    return out


def category_id(slug: str = CATEGORY, dept: str = DEPT) -> int:
    rows = sql("SELECT id FROM kb_category WHERE tenant_id = %s AND slug = %s", (TENANT, slug))
    if rows:
        return int(rows[0]["id"])
    return int(sql("INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
                   "VALUES (%s, %s, %s, %s) RETURNING id",
                   (TENANT, slug, f"Danh mục {slug}", dept))[0]["id"])


def member(user: str, role: str, dept: str = DEPT) -> None:
    """The IdP grants ``user`` group ``kb/<dept>/<level>`` (no AgentOS row, ADR-0097)."""
    grant(user, dept, role)


@pytest.fixture()
def people():
    """Cấp 1 + Cấp 2 of ``hr``; a Cấp 2 of ``finance``."""
    category_id()
    category_id("fin-policy", "finance")
    member(AUTHOR, "kb.author")
    member(LEAD, "kb.lead")
    member(OTHER_LEAD, "kb.lead", "finance")


def ingest(*, uploader: str | None = AUTHOR, doc_code: str | None = None,
           effective_from=..., effective_to=None, supersedes_id: int | None = None,
           ocr: bool = False, body: str | None = None, object_key: str | None = None,
           slug: str = CATEGORY) -> int:
    """Upload door: a recorded ingest job (who uploaded) + the real ingestor. The effective
    date defaults to 30 days ago (v2 R-28: every lifecycle document carries one)."""
    if effective_from is ...:
        effective_from = today() - timedelta(days=30)
    n = next(_SEQ)
    key = object_key or kb_object_key(TENANT, f"lc{n:06d}", "vanban.pdf")
    if uploader:
        sql("INSERT INTO kb_ingest_job (id, tenant_id, object_key, filename, created_by) "
            "VALUES (%s, %s, %s, 'vanban.pdf', %s)", (f"kb-ingest-lc{n}", TENANT, key, uploader))
    text = body or f"{BODY}\nPhụ lục {n:05d}: áp dụng cho đơn vị số {n}.\n"
    with kb_connection() as conn:
        result = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown=text, title=f"Văn bản {n}",
            doc_code=doc_code or f"QĐ-LC-{n:05d}", scope_ids=[scope(TENANT)],
            audience=[{"kind": "all"}], object_key=key, effective_from=effective_from,
            effective_to=effective_to, supersedes_id=supersedes_id,
            provenance="ocr" if ocr else None)
        conn.commit()
    document_id = int(result["document_id"])
    sql("UPDATE kb_document SET category_id = %s WHERE id = %s", (category_id(slug),
                                                                  document_id))
    return document_id


def doc(document_id: int) -> dict:
    return sql("SELECT * FROM kb_document WHERE id = %s", (document_id,))[0]


def faq(document_id: int, status: str = "published", *, origin_kind: str | None = None,
        question: str | None = None) -> int:
    n = next(_SEQ)
    with kb_connection() as conn:
        faq_id = faq_store.insert_faq(
            conn, TENANT, question=question or f"Câu hỏi số {n}?", answer=ANSWER,
            answer_spans=[ANSWER], document_id=document_id, status=status,
            published_by="t" if status == "published" else None)
        if origin_kind:
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_faq SET origin_kind = %s WHERE id = %s",
                            (origin_kind, faq_id))
        conn.commit()
    return faq_id


def faq_row(faq_id: int) -> dict:
    return sql("SELECT * FROM kb_faq WHERE id = %s", (faq_id,))[0]


def set_state(document_id: int, state: str, **cols) -> None:
    """Force a lifecycle state (the processing axis follows the pairing CHECK)."""
    status = "ocr_review" if state == V.LIFECYCLE_OCR_REVIEW else cols.pop("status", "ready")
    sets = ", ".join(f"{k} = %({k})s" for k in cols)
    sql("UPDATE kb_document SET lifecycle_status = %(s)s, status = %(st)s"
        + (f", {sets}" if sets else "") + " WHERE id = %(id)s",
        {"s": state, "st": status, "id": document_id, **cols})


def recompute(document_id: int):
    return run(serving_gate.recompute, TENANT, document_id)


def serving_doc(**kwargs) -> tuple[int, int]:
    """A Hiệu lực document with one published FAQ, in serving."""
    document_id = ingest(**kwargs)
    faq_id = faq(document_id)
    assert recompute(document_id).serving is True
    return document_id, faq_id


def journal(document_id: int) -> list[dict]:
    return sql("SELECT decision, reason_code, actor, detail FROM kb_gate_log "
               "WHERE document_id = %s AND subject_kind = 'document' ORDER BY id",
               (document_id,))


def version(document_id: int) -> int:
    return int(doc(document_id)["row_version"])


# ── upload classification (R-1, R-21, D-9) ───────────────────────────────────


def test_text_upload_is_effective_or_pending_by_date_with_uploader_and_code(people):
    now = ingest(effective_from=today() - timedelta(days=30))
    later = ingest(effective_from=today() + timedelta(days=3))
    a, b = doc(now), doc(later)
    assert (a["lifecycle_status"], a["status"]) == ("effective", "ready")
    assert b["lifecycle_status"] == "pending_effective"
    assert a["uploader_username"] == AUTHOR and a["replace_confirmed"] is None
    assert a["display_code"].startswith(f"VB-{today().year}-")
    assert int(b["display_code"][-5:]) == int(a["display_code"][-5:]) + 1
    created = journal(now)[-1]
    assert (created["decision"], created["reason_code"], created["actor"]) == (
        "created", "document_created", AUTHOR)


def test_image_upload_lands_on_ocr_review_on_both_axes(people):
    document_id = ingest(ocr=True)
    row = doc(document_id)
    assert (row["lifecycle_status"], row["status"], row["provenance"]) == (
        "ocr_review", "ocr_review", "ocr")


def test_upload_door_records_the_uploaders_token_levels(people):
    """ADR-0097: the upload door snapshots the uploader's levels from the TOKEN onto the
    job (``create_ingest_job(uploader=…)``), and the ingest copies them onto the document
    (``kb_document.uploader_levels``) — the input of ``origin_kind`` LEAD."""
    from services.api._kb_jobs_db import create_ingest_job

    key = kb_object_key(TENANT, "lc-door-levels", "vanban.pdf")
    with kb_connection() as conn:
        create_ingest_job(conn, TENANT, "kb-ingest-door-levels", object_key=key,
                          filename="vanban.pdf", title="t", collection_name="policy",
                          created_by=LEAD, uploader=principal(LEAD, LEAD_ROLES, TENANT))
    row = doc(ingest(uploader=None, object_key=key))
    assert row["uploader_username"] == LEAD
    assert row["uploader_levels"] == {"source": "groups", "departments": {DEPT: "kb.lead"},
                                      "role_level": "kb.lead"}


def test_ingest_without_a_person_stays_on_the_pre_lifecycle_rule(people):
    row = doc(ingest(uploader=None))
    assert row["lifecycle_status"] is None and row["display_code"] is None


def test_same_doc_code_never_retires_a_managed_document_only_proposes(people):
    from services.runtime.knowledge import supersede

    old, _ = serving_doc(doc_code="QĐ-TRUNG-01")
    new = ingest(doc_code="QĐ-TRUNG-01")
    result = run(supersede.apply_date_supersede, TENANT, new)
    assert result["superseded_ids"] == [] and result["proposal_ids"]
    assert doc(old)["lifecycle_status"] == "effective" and doc(old)["serving"] is True
    conflict = sql("SELECT subject_a, subject_b, status FROM kb_conflict WHERE id = %s",
                   (result["proposal_ids"][0],))[0]
    assert conflict["subject_a"].startswith("proposal:document:")


def test_explicit_supersedes_id_waits_for_confirmation(people):
    old, faq_id = serving_doc()
    new = ingest(supersedes_id=old)
    assert doc(new)["replace_confirmed"] is False
    assert doc(old)["status"] == "ready" and doc(old)["lifecycle_status"] == "effective"
    assert faq_row(faq_id)["status"] == "published"


# ── R-1 state machine ────────────────────────────────────────────────────────

_ALL = V.DOC_LIFECYCLE_STATUSES


@pytest.mark.parametrize("source", lc.NON_TERMINAL)
@pytest.mark.parametrize("target", _ALL)
def test_every_arrow_of_the_diagram_and_only_those(people, source, target):
    document_id = ingest(supersedes_id=None)
    old = ingest()
    set_state(document_id, source, supersedes_id=old)
    legal = target in lc.TRANSITIONS[source]
    if legal:
        out = run(lc.transition, TENANT, document_id, target, actor=LEAD, reason="test")
        row = doc(document_id)
        assert out["to"] == row["lifecycle_status"] == target
        if source == "ocr_review":
            assert row["status"] == ("ready" if target in lc.ACTIVE_STATES else "archived")
    else:
        with pytest.raises(lc.InvalidTransition) as err:
            run(lc.transition, TENANT, document_id, target, actor=LEAD)
        assert err.value.code == "INVALID_TRANSITION"
        assert doc(document_id)["lifecycle_status"] == source


@pytest.mark.parametrize("terminal", V.DOC_LIFECYCLE_TERMINAL)
def test_terminal_states_have_no_way_out(people, terminal):
    document_id = ingest()
    set_state(document_id, terminal)
    for target in _ALL:
        with pytest.raises(lc.InvalidTransition) as err:
            run(lc.transition, TENANT, document_id, target, actor=LEAD)
        assert err.value.code == "DOCUMENT_TERMINAL"


def test_replace_rejected_needs_a_replacement(people):
    document_id = ingest()
    with pytest.raises(lc.InvalidTransition) as err:
        run(lc.transition, TENANT, document_id, "replace_rejected", actor=LEAD)
    assert err.value.code == "NOT_A_REPLACEMENT"


def test_pre_lifecycle_document_is_refused(people):
    document_id = ingest(uploader=None)
    with pytest.raises(lc.InvalidTransition) as err:
        run(lc.transition, TENANT, document_id, "removed", actor=LEAD)
    assert err.value.code == "NOT_LIFECYCLE_MANAGED"


# ── BR-02 cascade ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("terminal,code", [
    ("removed", "CASCADE_VB_GO"), ("expired", "CASCADE_HET_HL"),
    ("superseded", "CASCADE_THAY_THE"), ("replace_rejected", "CASCADE_TU_CHOI_THAY_THE"),
])
def test_terminal_state_removes_every_active_faq_with_its_code(people, terminal, code):
    old = ingest()
    document_id, published = serving_doc()
    set_state(document_id, "effective", supersedes_id=old)
    candidate = faq(document_id, "candidate")
    cancelled = faq(document_id, "rejected")
    sql("UPDATE kb_faq SET cancel_reason_code = 'SAI_NOI_DUNG' WHERE id = %s", (cancelled,))
    out = run(lc.transition, TENANT, document_id, terminal, actor=LEAD, reason="lý do")
    assert sorted(out["retracted_faq"]) == sorted([published, candidate])
    for faq_id in (published, candidate):
        row = faq_row(faq_id)
        assert (row["status"], row["removal_code"], row["retract_reason"]) == (
            "retracted", code, code)
        assert row["cancel_reason_code"] is None
    assert faq_row(cancelled)["status"] == "rejected"
    assert faq_row(cancelled)["removal_code"] is None
    assert doc(document_id)["serving"] is False
    faq_log = sql("SELECT reason_code FROM kb_gate_log WHERE subject_kind = 'faq' AND "
                  "subject_id = %s AND decision = 'retracted'", (published,))
    assert [r["reason_code"] for r in faq_log] == [code]


def test_cascade_is_atomic_with_the_state_change(people):
    document_id, faq_id = serving_doc()
    with kb_connection() as conn:
        lc.transition(conn, TENANT, document_id, "removed", actor=LEAD, reason="x")
        conn.rollback()
    assert doc(document_id)["lifecycle_status"] == "effective"
    assert faq_row(faq_id)["status"] == "published" and doc(document_id)["serving"]


def test_cascaded_faq_is_never_restored_by_the_legacy_reconcile(people):
    from services.runtime.knowledge import faq_lifecycle

    document_id, faq_id = serving_doc()
    run(lc.transition, TENANT, document_id, "removed", actor=LEAD, reason="x")
    run(faq_lifecycle.restore_for_document, TENANT, document_id)
    assert faq_row(faq_id)["status"] == "retracted"


# ── daily date step (R-14 half, BR-08) ───────────────────────────────────────


def test_apply_dates_moves_due_documents_and_is_idempotent(people):
    pending = ingest(effective_from=today() + timedelta(days=2))
    sql("UPDATE kb_document SET effective_from = %s WHERE id = %s", (today(), pending))
    expiring, faq_id = serving_doc(effective_to=today() + timedelta(days=5))
    sql("UPDATE kb_document SET effective_to = %s WHERE id = %s", (today(), expiring))
    scan = ingest(ocr=True, effective_to=today() + timedelta(days=5))
    sql("UPDATE kb_document SET effective_to = %s WHERE id = %s", (today(), scan))
    first = run(lc.apply_dates, TENANT, today())
    assert (first["effective"], first["expired"]) == (1, 1)
    assert doc(pending)["lifecycle_status"] == "effective"
    assert doc(expiring)["lifecycle_status"] == "expired"
    assert faq_row(faq_id)["removal_code"] == "CASCADE_HET_HL"
    assert doc(scan)["lifecycle_status"] == "ocr_review"
    second = run(lc.apply_dates, TENANT, today())
    assert (second["effective"], second["expired"]) == (0, 0)


def test_effective_by_job_rechecks_3_1(people):
    document_id = ingest(effective_from=today() + timedelta(days=1))
    faq(document_id)
    assert recompute(document_id).serving is False
    run(lc.apply_dates, TENANT, today() + timedelta(days=1))
    assert doc(document_id)["serving"] is True


# ── UC11 dates · BR-07 ───────────────────────────────────────────────────────


def _edit(user, roles, document_id, **dates):
    return run(actions.edit_dates, TENANT, document_id, actor=user, roles=roles,
               row_version=version(document_id), **dates)


def test_author_edits_dates_of_a_document_not_yet_serving(people):
    document_id = ingest()
    _edit(AUTHOR, AUTHOR_ROLES, document_id, effective_from=today() + timedelta(days=4))
    row = doc(document_id)
    assert row["lifecycle_status"] == "pending_effective"
    edited = [j for j in journal(document_id) if j["reason_code"] == "document_dates_edited"]
    facts = json.loads(edited[-1]["detail"])
    assert facts["effective_from"][1] == (today() + timedelta(days=4)).isoformat()


def test_serving_document_dates_are_lead_only(people):
    document_id, _ = serving_doc()
    with pytest.raises(actions.DocumentForbidden) as err:
        _edit(AUTHOR, AUTHOR_ROLES, document_id, effective_to=today() + timedelta(days=9))
    assert err.value.code == "LEAD_ONLY"


def test_moving_effective_date_to_the_future_leaves_serving(people):
    document_id, faq_id = serving_doc()
    _edit(LEAD, LEAD_ROLES, document_id, effective_from=today() + timedelta(days=3))
    row = doc(document_id)
    assert (row["lifecycle_status"], row["serving"]) == ("pending_effective", False)
    assert faq_row(faq_id)["status"] == "published", "leaving serving is not a cascade"


@pytest.mark.parametrize("bad", ["past_expiry", "today_expiry", "before_effective"])
def test_br07_refuses_bad_expiry(people, bad):
    document_id = ingest(effective_from=today() - timedelta(days=10))
    value = {"past_expiry": today() - timedelta(days=1), "today_expiry": today(),
             "before_effective": today() - timedelta(days=10)}[bad]
    if bad == "before_effective":
        _edit(AUTHOR, AUTHOR_ROLES, document_id, effective_from=today() + timedelta(days=5))
        value = today() + timedelta(days=5)
    with pytest.raises(ValueError):
        _edit(AUTHOR, AUTHOR_ROLES, document_id, effective_to=value)


def test_unchanged_expiry_is_not_rechecked(people):
    document_id = ingest(effective_to=today() + timedelta(days=1))
    sql("UPDATE kb_document SET effective_to = %s WHERE id = %s", (today(), document_id))
    _edit(AUTHOR, AUTHOR_ROLES, document_id, effective_from=today() - timedelta(days=3))


def test_upload_dates_br07(people, monkeypatch):
    from fastapi import HTTPException

    from services.api import _kb_upload as kbup

    kbup.validate_lifecycle_upload(TENANT, None, today() - timedelta(days=400), None, None,
                                   doc_code="QĐ-1")
    sql("INSERT INTO kb_ingest_job (id, tenant_id, object_key, created_by) "
        "VALUES ('kb-ingest-bad', %s, 'k', 'u')", (TENANT,))
    for frm, to in ((None, today()), (today() + timedelta(days=9),
                                      today() + timedelta(days=9))):
        with pytest.raises(HTTPException) as err:
            kbup.validate_lifecycle_upload(TENANT, "kb-ingest-bad", frm, to, None,
                                           doc_code="QĐ-1")
        assert err.value.status_code == 422
    job = sql("SELECT status, error_code FROM kb_ingest_job WHERE id = 'kb-ingest-bad'")[0]
    # the last refusal (expiry not after the effective date) is a plain VALIDATION_ERROR;
    # the first (no effective date, v2 R-28) is EFFECTIVE_FROM_REQUIRED
    assert (job["status"], job["error_code"]) == ("failed", "VALIDATION_ERROR")


# ── UC5 / UC12 remove ────────────────────────────────────────────────────────


def test_lead_removes_with_reason_and_author_cannot(people):
    document_id, faq_id = serving_doc()
    with pytest.raises(actions.DocumentForbidden):
        run(actions.remove, TENANT, document_id, actor=AUTHOR, roles=AUTHOR_ROLES,
            row_version=version(document_id), reason="hết dùng")
    with pytest.raises(ValueError):
        run(actions.remove, TENANT, document_id, actor=LEAD, roles=LEAD_ROLES,
            row_version=version(document_id), reason="  ")
    run(actions.remove, TENANT, document_id, actor=LEAD, roles=LEAD_ROLES,
        row_version=version(document_id), reason="hết dùng")
    assert doc(document_id)["lifecycle_status"] == "removed"
    assert faq_row(faq_id)["removal_code"] == "CASCADE_VB_GO"
    last = journal(document_id)[-1]
    assert (last["reason_code"], last["actor"]) == ("document_removed", LEAD)
    assert json.loads(last["detail"])["reason"] == "hết dùng"


def test_uploader_removes_own_failed_document_only(people):
    document_id = ingest()
    sql("UPDATE kb_document SET status = 'failed' WHERE id = %s", (document_id,))
    member("hr.author2", "kb.author")
    with pytest.raises(actions.DocumentForbidden):
        run(actions.remove, TENANT, document_id, actor="hr.author2", roles=AUTHOR_ROLES,
            row_version=version(document_id), reason="lỗi")
    run(actions.remove, TENANT, document_id, actor=AUTHOR, roles=AUTHOR_ROLES,
        row_version=version(document_id), reason="lỗi xử lý")
    assert doc(document_id)["lifecycle_status"] == "removed"


def test_stale_version_names_the_last_actor(people):
    document_id, _ = serving_doc()
    stale = version(document_id)
    _edit(LEAD, LEAD_ROLES, document_id, effective_to=today() + timedelta(days=30))
    with pytest.raises(actions.DocumentStaleVersion) as err:
        run(actions.remove, TENANT, document_id, actor=LEAD, roles=LEAD_ROLES,
            row_version=stale, reason="x")
    assert err.value.edited_by == LEAD and err.value.current == stale + 1


def test_department_and_admin_are_refused(people):
    from services.runtime.knowledge.department_access import DepartmentDenied

    document_id, _ = serving_doc()
    with pytest.raises(DepartmentDenied) as err:
        run(actions.remove, TENANT, document_id, actor=OTHER_LEAD, roles=LEAD_ROLES,
            row_version=version(document_id), reason="x")
    assert err.value.code == "FORBIDDEN_DEPARTMENT"
    with pytest.raises(DepartmentDenied) as err:
        run(actions.remove, TENANT, document_id, actor=ADMIN, roles=ADMIN_ROLES,
            row_version=version(document_id), reason="x")
    assert err.value.code == "ADMIN_READ_ONLY"
