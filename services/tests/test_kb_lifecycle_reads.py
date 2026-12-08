"""Spec kb-doc-faq-lifecycle S4c-BE: the server-side reads the Portal renders instead of
re-deriving rules — document lifecycle filters + ``faq_counts`` (one query), FAQ
``review_state`` / ``display_code`` / lifecycle facts on list rows, the per-FAQ history,
the ORIGINAL OCR text (+ the redaction-placeholder guard on save) and the quality-tab
facets. Real router tree, real department rule, per-test Postgres clone.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_approval
from services.runtime.knowledge.approval_chain import resolve_chain
from services.tests._kb_doc_fixtures import TENANT, today
from services.tests._kb_identity import claims, fake_idp  # noqa: F401 - autouse fixture
from services.tests.test_kb_doc_actions_matrix import client_for
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    ADMIN, AUTHOR, LEAD, OTHER_LEAD, category_id, doc, faq, faq_row, ingest, people,
    serving_doc, sql,
)
from services.tests.test_kb_doc_lifecycle_api import NEW_TEXT, temporal  # noqa: F401


def author():
    return client_for(AUTHOR, "kb.author")


def lead():
    return client_for(LEAD, "kb.lead")


def _chain():
    with kb_connection() as conn:
        return resolve_chain(conn, TENANT, category_id=category_id()).require()


def _at(faq_id: int, stage) -> None:
    sql("UPDATE kb_faq SET approval_stage_id = %s WHERE id = %s", (stage.id, faq_id))


def _err(res) -> str:
    return res.json()["detail"]["error"]


# ── documents: filters + faq_counts ──────────────────────────────────────────


def _six_states(document_id: int) -> dict[str, int]:
    chain = _chain()
    ids = {"open": faq(document_id, "candidate"), "pending": faq(document_id, "candidate"),
           "approved": faq(document_id, "published"),
           "cancelled": faq(document_id, "rejected"),
           "removed": faq(document_id, "retracted"),
           "blocked": faq(document_id, "rejected")}
    # "Huỷ" is a PERSON's decision (R-7 code); the gate's own quarantine is "Cổng chặn" (#2769)
    sql("UPDATE kb_faq SET cancel_reason_code = 'SAI_NOI_DUNG', cancel_by_level = 1 "
        "WHERE id = %s", (ids["cancelled"],))
    _at(ids["open"], chain[0])
    _at(ids["pending"], chain[1])
    return ids


def test_faq_counts_by_review_state_match_the_faq_rows(people):
    document_id = ingest()
    ids = _six_states(document_id)
    res = author().get(f"/kb/documents/{document_id}")
    assert res.status_code == 200, res.text
    counts = res.json()["faq_counts"]
    states = ("open", "pending", "approved", "cancelled", "removed", "blocked")
    assert {k: counts[k] for k in states} == dict.fromkeys(states, 1)
    assert counts["total"] == 6 and counts["served"] == 0 and counts["unresolved"] == 0
    rows = author().get("/kb/faq", params={"document_id": document_id}).json()["faq"]
    assert {r["id"]: r["review_state"] for r in rows} == {v: k for k, v in ids.items()}, (
        "the counts and the list rows use the SAME classifier")


def test_served_counts_approved_faq_of_a_serving_document(people):
    document_id, _ = serving_doc()
    counts = author().get(f"/kb/documents/{document_id}").json()["faq_counts"]
    assert (counts["approved"], counts["served"]) == (1, 1)


def test_counts_cost_a_fixed_number_of_queries_not_one_per_document(people, monkeypatch):
    from services.runtime.knowledge import doc_actions

    for _ in range(4):
        _six_states(ingest())
    calls = []
    real = doc_actions.faq_counts
    monkeypatch.setattr(doc_actions, "faq_counts",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    res = author().get("/kb/documents")
    assert res.status_code == 200 and len(res.json()["documents"]) >= 4
    assert len(calls) == 1, "one grouped count query for the whole page"
    assert all(r["faq_counts"]["total"] == 6 for r in res.json()["documents"])


def test_lifecycle_filters_and_total_agree(people):
    effective = ingest()
    pending = ingest(effective_from=today() + timedelta(days=3))
    serving, _ = serving_doc()
    other = ingest(slug="fin-policy")
    client = lead()

    def ids(**params) -> tuple[set[int], int]:
        res = client.get("/kb/documents", params=params)
        assert res.status_code == 200, res.text
        body = res.json()
        return {r["id"] for r in body["documents"]}, body["total"]

    got, total = ids(lifecycle_status="pending_effective")
    assert got == {pending} and total == 1
    got, _ = ids(lifecycle_status="effective,pending_effective", department="hr")
    assert got == {effective, pending, serving}
    assert ids(serving="true")[0] == {serving}
    assert ids(department="finance")[0] == {other}
    sql("UPDATE kb_document SET empty_faq_since = NOW() WHERE id = %s", (effective,))
    assert ids(empty_faq_warning="true")[0] == {effective}
    assert effective not in ids(empty_faq_warning="false")[0]
    bad = client.get("/kb/documents", params={"lifecycle_status": "dang_hieu_luc"})
    assert bad.status_code == 422


def test_needs_my_review_lists_documents_with_an_faq_the_caller_may_approve(people):
    mine = ingest()
    waiting = faq(mine, "candidate")
    _at(waiting, _chain()[0])
    later = ingest()
    _at(faq(later, "candidate"), _chain()[1])          # Cấp 2's step
    got = {r["id"] for r in author().get(
        "/kb/documents", params={"needs_my_review": "true"}).json()["documents"]}
    assert got == {mine}
    got_lead = {r["id"] for r in lead().get(
        "/kb/documents", params={"needs_my_review": "true"}).json()["documents"]}
    assert got_lead == {mine, later}, "Cấp 2 may approve at both steps (skip-ahead)"
    other = client_for(OTHER_LEAD, "kb.lead").get(
        "/kb/documents", params={"needs_my_review": "true"}).json()
    assert other["documents"] == [] and other["total"] == 0


# ── FAQ rows ─────────────────────────────────────────────────────────────────


def test_faq_rows_carry_display_code_and_lifecycle_facts(people):
    document_id = ingest()
    faq_id = faq(document_id, "rejected")
    sql("UPDATE kb_faq SET display_seq = 7, cancel_reason_code = 'THIEU_Y', "
        "cancel_by_level = 1, cancel_note = 'thiếu ý', origin_kind = 'AI', "
        "source_kind = 'TEXT' WHERE id = %s", (faq_id,))
    row = next(r for r in author().get("/kb/faq", params={"document_id": document_id})
               .json()["faq"] if r["id"] == faq_id)
    assert row["display_code"] == f"{doc(document_id)['display_code']}-F007"
    assert (row["review_state"], row["cancel_reason_code"], row["cancel_by_level"],
            row["cancel_note"], row["origin_kind"], row["source_kind"]) == (
        "cancelled", "THIEU_Y", 1, "thiếu ý", "AI", "TEXT")
    for key in ("gate_override", "cancel_stage", "cancel_revision", "cancel_edited_before",
                "removal_code", "removal_note", "display_seq"):
        assert key in row, key


# ── per-FAQ history ──────────────────────────────────────────────────────────


def test_history_has_revisions_and_journal_lines(people):
    document_id = ingest()
    faq_id = faq(document_id, "candidate")
    _at(faq_id, _chain()[0])
    with kb_connection() as conn:
        faq_approval.approve(conn, TENANT, faq_id, actor=AUTHOR,
                             roles=claims(AUTHOR, "kb.author"))   # the token (ADR-0097)
        conn.commit()
    res = client_for(AUTHOR, "kb.author").get(f"/kb/faq/{faq_id}/history")
    assert res.status_code == 200, res.text
    body = res.json()
    line = body["journal"][0]
    assert (line["actor"], line["decision"]) == (AUTHOR, "stage_approved")
    assert line["actor_role"] and line["stage_key"] and line["at"]
    assert body["journal_truncated"] is False and isinstance(body["revisions"], list)


def test_history_is_department_scoped(people):
    faq_id = faq(ingest(), "candidate")
    other = client_for(OTHER_LEAD, "kb.lead").get(f"/kb/faq/{faq_id}/history")
    assert other.status_code == 403 and _err(other) == "FORBIDDEN_DEPARTMENT"
    assert client_for(ADMIN, "platform.admin").get(
        f"/kb/faq/{faq_id}/history").status_code == 200, "admin reads every department"
    assert lead().get("/kb/faq/999999/history").status_code == 404


# ── OCR original text ────────────────────────────────────────────────────────


def _audits(event: str) -> list[dict]:
    return sql("SELECT actor, payload_json FROM audit_events WHERE event_type = %s "
               "ORDER BY id", (event,))


def test_ocr_text_read_returns_the_original_to_level_one_and_two_only(people):
    document_id = ingest(ocr=True)
    original = doc(document_id)["content"]
    res = author().get(f"/kb/documents/{document_id}/ocr-text")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["text"] == original and body["redaction_placeholders"] == 0
    assert body["row_version"] == doc(document_id)["row_version"]
    audits = _audits("kb.document.ocr_text.read")
    assert [a["actor"] for a in audits] == [AUTHOR]
    assert original not in str(audits[0]["payload_json"]), "the text is never audited"
    admin = client_for(ADMIN, "platform.admin", "kb.admin").get(
        f"/kb/documents/{document_id}/ocr-text")
    assert admin.status_code == 403 and _err(admin) == "ADMIN_READ_ONLY"
    other = client_for(OTHER_LEAD, "kb.lead").get(f"/kb/documents/{document_id}/ocr-text")
    assert other.status_code == 403 and _err(other) == "FORBIDDEN_DEPARTMENT"
    text_doc = ingest()
    res = author().get(f"/kb/documents/{text_doc}/ocr-text")
    assert res.status_code == 409 and _err(res) == "DOCUMENT_NOT_IN_OCR_REVIEW"
    assert len(_audits("kb.document.ocr_text.read")) == 1, "refused reads leave no read"


def test_ocr_text_save_refuses_redaction_placeholders(people, temporal):  # noqa: F811
    document_id = ingest(ocr=True)
    before = doc(document_id)
    masked = NEW_TEXT + "\nNgười ký: «PERSON_1», điện thoại «PHONE_NUMBER_2».\n"
    res = author().patch(f"/kb/documents/{document_id}/ocr-text",
                         json={"text": masked, "row_version": before["row_version"]})
    assert res.status_code == 422 and _err(res) == "OCR_TEXT_REDACTED"
    assert "PERSON_1" not in res.json()["detail"]["message_vi"]
    after = doc(document_id)
    assert (after["content"], after["row_version"]) == (before["content"],
                                                         before["row_version"])


# ── quality facets ───────────────────────────────────────────────────────────


@pytest.fixture()
def decided(people):
    hr_faq = faq(ingest(), "published")
    fin_faq = faq(ingest(slug="fin-policy"), "published")
    at = datetime.now(timezone.utc)
    for faq_id, model, prompt, kind in ((hr_faq, "gemma-4", "p-v3", "OCR"),
                                        (fin_faq, "qwen-3", "p-v2", "TEXT")):
        sql("UPDATE kb_faq SET first_decided_at = %s, first_decision = 'published', "
            "ai_model_version = %s, prompt_version = %s, source_kind = %s, "
            "origin_kind = 'AI' WHERE id = %s", (at, model, prompt, kind, faq_id))
    faq(ingest(), "candidate")   # undecided: never a facet value
    return hr_faq, fin_faq


def test_facets_are_distinct_values_in_the_callers_scope(decided):
    res = client_for(ADMIN, "platform.admin").get("/kb/quality/facets")
    assert res.status_code == 200, res.text
    # v2 R-25: every category owns a department (the shared seed rows too), so the
    # admin's department list is every owner department of the catalogue.
    owners = sorted({r["d"] for r in sql(
        "SELECT owner_department_slug AS d FROM kb_category WHERE tenant_id IS NULL "
        "OR tenant_id = %s", (TENANT,))})
    assert {"finance", "hr"} <= set(owners)
    assert res.json() == {"model_versions": ["gemma-4", "qwen-3"],
                          "prompt_versions": ["p-v2", "p-v3"],
                          "source_kinds": ["OCR", "TEXT"],
                          "departments": owners}
    mine = client_for(OTHER_LEAD, "kb.lead").get("/kb/quality/facets").json()
    assert mine == {"model_versions": ["qwen-3"], "prompt_versions": ["p-v2"],
                    "source_kinds": ["TEXT"], "departments": ["finance"]}
