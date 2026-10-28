"""Spec kb-doc-faq-lifecycle stage S3W: the lifecycle pieces talk to each other.

Each test is red when its wiring is removed (handoff
``docs/_handoff/kb-doc-faq-lifecycle-stage-3W-done.md`` lists the mapping):

* the FAQ gate's "source is live" is lifecycle-aware (Chờ hiệu lực keeps its FAQ);
* an FAQ decision that completes §3.1 runs the deferred cutover in its transaction;
* a re-upload / resume refreshes ``kb_document.content`` + hash;
* ``PATCH /kb/documents/{id}`` cannot move a managed document's dates / status;
* ``serving_gate.recompute`` keeps the BR-06 (b) marker of a not-serving document;
* BR-06 (a) / BR-15 notices + the D-11 counter at the decision call sites;
* ``approve_document`` refuses a batch row without a version.

Real Postgres clone, real ingest; helpers shared with ``test_kb_doc_lifecycle.py``.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from prometheus_client import REGISTRY

from services.api import _kb_db
from services.api._kb_db import kb_connection
from services.runtime.knowledge import (
    faq_approval, faq_delete, faq_gate, faq_lifecycle, faq_store, faq_unservable, kb_events,
    kb_warnings, replacement,
)
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.tests._kb_doc_fixtures import BODY, TENANT, scope, today
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    ANSWER, AUTHOR, AUTHOR_ROLES, LEAD, LEAD_ROLES, doc, faq, faq_row, ingest, people,
    recompute, run, serving_doc, set_state, sql, version,
)

COUNTER = "agentos_kb_faq_decision_total"


def outbox(event: str, document_id: int) -> list[dict]:
    return sql("SELECT detail FROM kb_job_run WHERE tenant_id = %s AND job = %s "
               "AND (detail->>'document_id')::bigint = %s ORDER BY id",
               (TENANT, f"kb_notify.{event}", document_id))


def chain_faq(document_id: int, *, question: str = "Được nghỉ bao nhiêu ngày?") -> int:
    """A Mở FAQ at the first stage of the document's chain (AI origin)."""
    with kb_connection() as conn:
        cat = faq_approval.category_of_document(conn, document_id)
        chain = faq_approval.resolve_chain(conn, TENANT, category_id=cat).require()
        faq_id = faq_store.insert_faq(conn, TENANT, question=question, answer=ANSWER,
                                      answer_spans=[ANSWER], document_id=document_id,
                                      status="candidate", approval_stage_id=chain[0].id)
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_faq SET origin_kind = 'AI' WHERE id = %s", (faq_id,))
        conn.commit()
    return faq_id


def approve(faq_id: int, user: str, roles: list[str]) -> dict:
    return run(faq_approval.approve, TENANT, faq_id, actor=user, roles=roles,
               row_version=int(faq_row(faq_id)["row_version"]))


def counted(**labels) -> float:
    return REGISTRY.get_sample_value(COUNTER, labels) or 0.0


# ── 1. faq_gate.verify_source_live is lifecycle-aware ────────────────────────


def test_a_pending_effective_document_keeps_its_faq_through_sync_and_sweep(people):
    pending = ingest(effective_from=today() + timedelta(days=5))
    faq_id = faq(pending)
    assert doc(pending)["lifecycle_status"] == "pending_effective"
    with kb_connection() as conn:
        assert faq_gate.verify_source_live(faq_gate.load_document(conn, TENANT, pending)).ok
        out = faq_lifecycle.sync_for_document(conn, pending, tenant_id=TENANT)
        swept = faq_unservable.sweep_unservable(conn)
        counts = faq_unservable.count_published_unservable(conn)
        conn.commit()
    assert out["live"] is True and out["retracted"] == []
    assert faq_id not in swept["retracted"] and counts.get(TENANT, 0) == 0
    assert faq_row(faq_id)["status"] == "published"


def test_an_ended_managed_document_is_not_live_and_a_legacy_row_keeps_the_window(people):
    removed = ingest()
    set_state(removed, "removed")
    legacy = ingest(uploader=None, effective_from=today() + timedelta(days=5))
    with kb_connection() as conn:
        assert not faq_gate.verify_source_live(faq_gate.load_document(conn, TENANT, removed)).ok
        assert not faq_gate.verify_source_live(faq_gate.load_document(conn, TENANT, legacy)).ok


# ── 2. an FAQ decision completes §3.1 ⇒ the deferred cutover runs now ─────────


def test_approving_the_last_faq_of_a_deferred_replacement_cuts_over_at_once(people):
    old, old_faq = serving_doc()
    new = ingest(supersedes_id=old, effective_from=today() + timedelta(days=1))
    faq(new)
    out = run(replacement.confirm, TENANT, new, actor=LEAD, roles=LEAD_ROLES,
              row_version=version(new))
    assert out["outcome"] == "deferred"
    waiting = chain_faq(new)
    set_state(new, "effective")              # the date came; one FAQ still waits
    assert recompute(new).serving is False and doc(old)["serving"] is True

    approve(waiting, LEAD, LEAD_ROLES)       # Cấp 2 releases it ⇒ §3.1 holds

    assert doc(new)["serving"] is True
    assert doc(old)["lifecycle_status"] == "superseded"
    assert faq_row(old_faq)["removal_code"] == "CASCADE_THAY_THE"


# ── 3. resume / re-upload refreshes content + hash ───────────────────────────


def test_a_resumed_ingest_stores_the_new_text_on_the_same_row(people):
    document_id = ingest()
    before = doc(document_id)
    sql("UPDATE kb_document SET status = 'processing' WHERE id = %s", (document_id,))
    text = f"{BODY}\nPhụ lục mới: nội dung đã sửa của văn bản.\n"
    with kb_connection() as conn:
        result = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown=text, title=before["title"],
            doc_code=before["doc_code"], scope_ids=[scope(TENANT)],
            audience=[{"kind": "all"}], object_key=before["object_key"])
        conn.commit()
    after = doc(document_id)
    assert int(result["document_id"]) == document_id
    assert after["content"] == text and after["hash"] != before["hash"]


# ── 4. PATCH cannot move a managed document behind the lifecycle ──────────────


@pytest.mark.parametrize("field", [
    {"effective_to": today() + timedelta(days=30)},
    {"effective_from": today() + timedelta(days=3)},
    {"clear_effective_to": True},
    {"status": "archived"},
])
def test_patch_refuses_dates_and_status_of_a_managed_document(people, field):
    document_id = ingest()
    with kb_connection() as conn, pytest.raises(HTTPException) as err:
        _kb_db.update_document(conn, TENANT, document_id, actor=LEAD, **field)
    assert err.value.status_code == 409
    assert err.value.detail["error"] == "USE_LIFECYCLE_ROUTE"


def test_patch_keeps_metadata_on_managed_and_dates_on_legacy_documents(people):
    managed, legacy = ingest(), ingest(uploader=None)
    with kb_connection() as conn:
        assert _kb_db.update_document(conn, TENANT, managed, title="Tên mới", actor=LEAD)
        assert _kb_db.update_document(conn, TENANT, legacy, actor=LEAD,
                                      effective_to=today() + timedelta(days=30))
        conn.commit()
    assert doc(managed)["title"] == "Tên mới"
    assert doc(legacy)["effective_to"] == today() + timedelta(days=30)


# ── 5. BR-06 (b) marker survives a recompute ─────────────────────────────────


def test_recompute_keeps_the_scan_marker_of_a_not_serving_document_with_no_faq(people):
    document_id = ingest()
    assert doc(document_id)["serving"] is False
    scan = run(kb_warnings.scan_empty_faq, TENANT, today())
    assert document_id in scan["entered"]
    since = doc(document_id)["empty_faq_since"]
    assert recompute(document_id).empty_faq_since == since, "an FAQ event reset BR-06 (b)"
    faq(document_id, "candidate")
    assert recompute(document_id).empty_faq_since is None


# ── 6. BR-06 (a) + BR-15 notices at the call sites ───────────────────────────


def test_removing_the_last_approved_faq_notifies_the_leads_at_once(people):
    document_id, faq_id = serving_doc()
    run(faq_delete.remove_faq, TENANT, faq_id, actor=LEAD, roles=LEAD_ROLES,
        reason="sai nội dung", row_version=int(faq_row(faq_id)["row_version"]))
    assert doc(document_id)["empty_faq_since"] is not None
    assert len(outbox("empty_faq_serving", document_id)) == 1


def test_level_one_approval_waits_for_the_lead_and_is_counted(people):
    document_id = ingest()
    faq_id = chain_faq(document_id)
    before = counted(level="1", decision="stage_approved", reason_code="none",
                     origin_kind="AI")
    approve(faq_id, AUTHOR, AUTHOR_ROLES)
    assert counted(level="1", decision="stage_approved", reason_code="none",
                   origin_kind="AI") == before + 1
    notices = outbox("faq_waiting_lead", document_id)
    assert len(notices) == 1 and notices[0]["detail"]["payload"]["count"] == 1


def test_lead_cancelling_what_level_one_approved_tells_that_person(people):
    document_id = ingest()
    faq_id = chain_faq(document_id)
    approve(faq_id, AUTHOR, AUTHOR_ROLES)
    before = counted(level="2", decision="rejected", reason_code="SAI_NOI_DUNG",
                     origin_kind="AI")
    run(faq_delete.cancel_faq, TENANT, faq_id, actor=LEAD, roles=LEAD_ROLES,
        reason_code="SAI_NOI_DUNG", row_version=int(faq_row(faq_id)["row_version"]))
    notices = outbox("faq_changed_by_lead", document_id)
    assert [n["detail"]["payload"]["author"] for n in notices] == [AUTHOR]
    assert notices[0]["detail"]["payload"]["action"] == "cancel"
    assert counted(level="2", decision="rejected", reason_code="SAI_NOI_DUNG",
                   origin_kind="AI") == before + 1


def test_generation_sets_ai_no_faq_or_tells_the_uploader(people):
    empty, with_faq = ingest(), ingest()
    chain_faq(with_faq)
    run(kb_events.generation_done, TENANT, empty)
    run(kb_events.generation_done, TENANT, with_faq)
    assert doc(empty)["ai_no_faq"] is True and len(outbox("ai_no_faq", empty)) == 1
    assert doc(with_faq)["ai_no_faq"] is False
    assert outbox("faq_waiting_author", with_faq)[0]["detail"]["payload"]["count"] == 1
    run(kb_events.generation_done, TENANT, empty)     # same file revision ⇒ no repeat
    assert len(outbox("ai_no_faq", empty)) == 1


def test_a_failed_ingest_of_a_managed_document_notifies(people, monkeypatch):
    from services.runtime.knowledge import structure

    document_id = ingest()
    row = doc(document_id)
    sql("UPDATE kb_document SET status = 'processing' WHERE id = %s", (document_id,))

    def broken(_content):
        raise RuntimeError("parse died")

    monkeypatch.setattr(structure, "split_document", broken)
    with kb_connection() as conn, pytest.raises(RuntimeError):
        KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name="policy", markdown=f"{BODY}\nbản lỗi\n", title=row["title"],
            doc_code=row["doc_code"], scope_ids=[scope(TENANT)],
            audience=[{"kind": "all"}], object_key=row["object_key"])
    assert doc(document_id)["status"] == "failed"
    assert outbox("processing_error", document_id)[0]["detail"]["payload"]["reason"] == (
        "RuntimeError")


# ── 8. approve_document: every row of the batch is version-checked ───────────


def test_approve_document_refuses_a_row_missing_from_row_versions(people):
    document_id = ingest()
    first, second = chain_faq(document_id), chain_faq(document_id, question="Phép năm?")
    sql("UPDATE kb_approval_stage SET granularity = 'per_document' WHERE id = %s",
        (faq_row(first)["approval_stage_id"],))
    with pytest.raises(ValueError, match="row_version"):
        run(faq_approval.approve_document, TENANT, document_id, actor=AUTHOR,
            roles=AUTHOR_ROLES, row_versions={first: int(faq_row(first)["row_version"])})
    assert {faq_row(first)["status"], faq_row(second)["status"]} == {"candidate"}
