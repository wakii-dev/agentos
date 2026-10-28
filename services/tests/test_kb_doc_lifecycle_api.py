"""Spec kb-doc-faq-lifecycle T-4: the HTTP surface of the document lifecycle —
``routes_kb_doc_lifecycle`` (dates, remove, re-upload, replacement) and the lifecycle
branch of ``routes_kb_ocr`` (approve / reject / edit OCR text), through the real router
tree, the real department checks and the per-test Postgres clone. Only the object store
and the Temporal client are doubles (no infra in a unit run); the "activity" half of a
re-upload is replayed with the real ingestor on the same object key.
"""
from __future__ import annotations

import io
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.tests._kb_doc_fixtures import BODY, TENANT, scope, today
from services.tests._kb_identity import fake_idp, principal  # noqa: F401 - autouse
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    ADMIN,
    AUTHOR,
    LEAD,
    doc,
    faq,
    faq_row,
    ingest,
    people,
    serving_doc,
    sql,
    version,
)

NEW_TEXT = BODY + "\nĐiều 6. Nghỉ bù\nNhân viên được nghỉ bù 2 ngày khi làm thêm lễ.\n"


class FakeTemporal:
    def __init__(self) -> None:
        self.started: list[tuple[str, dict]] = []

    async def start_workflow(self, name, payload, *, id, task_queue):  # noqa: A002
        self.started.append((id, payload))


@pytest.fixture()
def temporal(monkeypatch) -> FakeTemporal:
    from services.api import _kb_upload, routes_kb_doc_lifecycle, routes_kb_ocr

    fake = FakeTemporal()

    async def client():
        return fake

    async def no_client():
        return None

    async def stored(object_key, data):
        return None

    monkeypatch.setattr(routes_kb_doc_lifecycle, "_get_temporal_client", client)
    monkeypatch.setattr(routes_kb_ocr, "_get_temporal_client", no_client)
    monkeypatch.setattr(_kb_upload, "store_object", stored)
    return fake


def _client(user: str, *roles: str) -> TestClient:
    from services.api import routes_kb_admin, routes_kb_faq_lifecycle

    app = FastAPI()
    app.include_router(routes_kb_faq_lifecycle.router)
    app.include_router(routes_kb_admin.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


def author() -> TestClient:
    return _client(AUTHOR, "kb.author")


def lead() -> TestClient:
    return _client(LEAD, "kb.lead")


def _err(res) -> str:
    return res.json()["detail"]["error"]


# ── dates · remove · stale ───────────────────────────────────────────────────


def test_patch_dates_and_stale_version(people):
    document_id = ingest()
    seen = version(document_id)
    res = author().patch(f"/kb/documents/{document_id}/dates", json={
        "effective_from": (today() + timedelta(days=3)).isoformat(), "row_version": seen})
    assert res.status_code == 200, res.text
    body = res.json()["document"]
    assert body["lifecycle_status"] == "pending_effective"
    assert body["row_version"] > seen and "duplicate_warnings" in body
    again = author().patch(f"/kb/documents/{document_id}/dates", json={
        "effective_to": (today() + timedelta(days=30)).isoformat(), "row_version": seen})
    assert again.status_code == 409 and _err(again) == "STALE_VERSION"
    assert again.json()["detail"]["edited_by"] == AUTHOR


def test_patch_dates_refuses_bad_expiry_with_422(people):
    document_id = ingest()
    res = author().patch(f"/kb/documents/{document_id}/dates", json={
        "effective_to": today().isoformat(), "row_version": version(document_id)})
    assert res.status_code == 422 and _err(res) == "VALIDATION_ERROR"


def test_remove_levels_admin_and_terminal(people):
    document_id, faq_id = serving_doc()
    body = {"reason": "hết áp dụng", "row_version": version(document_id)}
    assert _err(author().post(f"/kb/documents/{document_id}/remove", json=body)) == "LEAD_ONLY"
    admin = _client(ADMIN, "platform.admin").post(f"/kb/documents/{document_id}/remove",
                                                  json=body)
    assert admin.status_code == 403 and _err(admin) == "ADMIN_READ_ONLY"
    ok = lead().post(f"/kb/documents/{document_id}/remove", json=body)
    assert ok.status_code == 200, ok.text
    assert ok.json()["result"]["to"] == "removed"
    assert faq_row(faq_id)["removal_code"] == "CASCADE_VB_GO"
    again = lead().post(f"/kb/documents/{document_id}/remove",
                        json={**body, "row_version": version(document_id)})
    assert again.status_code == 409 and _err(again) == "DOCUMENT_TERMINAL"


def test_unknown_document_is_404(people):
    res = lead().post("/kb/documents/999999/remove", json={"reason": "x", "row_version": 1})
    assert res.status_code == 404 and _err(res) == "DOCUMENT_NOT_FOUND"


# ── replacement ──────────────────────────────────────────────────────────────


def test_replacement_confirm_and_reject_routes(people):
    old, _ = serving_doc()
    new = ingest(supersedes_id=old)
    faq(new)
    res = lead().post(f"/kb/documents/{new}/replacement/confirm",
                      json={"row_version": version(new)})
    assert res.status_code == 200, res.text
    assert res.json()["result"]["outcome"] == "cut_over"
    old2, _ = serving_doc()
    new2 = ingest(supersedes_id=old2)
    bad = lead().post(f"/kb/documents/{new2}/replacement/reject",
                      json={"reason": "", "row_version": version(new2)})
    assert bad.status_code == 422
    ok = lead().post(f"/kb/documents/{new2}/replacement/reject",
                     json={"reason": "sai văn bản", "row_version": version(new2)})
    assert ok.status_code == 200 and ok.json()["document"]["lifecycle_status"] == (
        "replace_rejected")


def test_confirm_not_ready_is_409(people):
    old, _ = serving_doc()
    new = ingest(supersedes_id=old)
    res = lead().post(f"/kb/documents/{new}/replacement/confirm",
                      json={"row_version": version(new)})
    assert res.status_code == 409 and _err(res) == "REPLACEMENT_NOT_READY"


# ── UC6 re-upload ────────────────────────────────────────────────────────────


def _reupload(client, document_id, *, confirm: bool, name="moi.pdf"):
    files = {"file": (name, io.BytesIO(b"%PDF-1.4 noi dung moi"), "application/pdf")}
    return client.post(f"/kb/documents/{document_id}/reupload",
                       data={"row_version": str(version(document_id)),
                             "confirm": "true" if confirm else "false"},
                       files=files if confirm else None)


def _replay_ingest(payload: dict, *, ocr: bool) -> dict:
    """What the ingest activity does with the payload: same row, new text."""
    with kb_connection() as conn:
        out = KnowledgeIngestor(conn, TENANT).ingest_document(
            collection_name=payload["collection_name"], markdown=NEW_TEXT,
            title=payload["title"], scope_ids=payload["scope_ids"] or [scope(TENANT)],
            audience=payload["audience"], object_key=payload["object_key"],
            provenance="ocr" if ocr else None)
        conn.commit()
    return out


@pytest.mark.parametrize("ocr", [False, True], ids=["text", "image"])
def test_reupload_preview_then_confirm(people, temporal, ocr):
    document_id = ingest(uploader=AUTHOR)
    ai = faq(document_id, "candidate")
    manual = faq(document_id, "candidate", origin_kind="MANUAL_AUTHOR")
    cancelled = faq(document_id, "rejected")
    preview = lead().post(f"/kb/documents/{document_id}/reupload",
                          data={"row_version": str(version(document_id))})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert (body["confirm_required"], body["active_faq"], body["manual_faq"]) == (True, 2, 1)
    assert body["message_vi"] == "Sẽ gỡ 2 FAQ, trong đó 1 FAQ thêm thủ công."
    assert faq_row(ai)["status"] == "candidate", "preview writes nothing"
    res = _reupload(lead(), document_id, confirm=True)
    assert res.status_code == 200, res.text
    for faq_id in (ai, manual):
        assert faq_row(faq_id)["removal_code"] == "CLEAR_TAI_LAI_FILE"
    assert faq_row(cancelled)["status"] == "rejected"
    row = doc(document_id)
    assert (row["status"], row["uploader_username"], row["file_revision"]) == (
        "processing", LEAD, 2)
    job_id, payload = temporal.started[-1]
    assert payload["object_key"] == row["object_key"] and job_id == res.json()["job_id"]
    job = sql("SELECT created_by FROM kb_ingest_job WHERE id = %s", (job_id,))[0]
    assert job["created_by"] == LEAD
    out = _replay_ingest(payload, ocr=ocr)
    assert out["document_id"] == document_id, "the SAME document is reprocessed"
    after = doc(document_id)
    expected = ("ocr_review", "ocr_review") if ocr else ("effective", "ready")
    assert (after["lifecycle_status"], after["status"]) == expected
    assert after["display_code"] == row["display_code"]


def test_reupload_refusals(people, temporal):
    document_id = ingest()
    assert _err(_reupload(author(), document_id, confirm=False)) == "LEAD_ONLY"
    serving, _ = serving_doc()
    res = _reupload(lead(), serving, confirm=True)
    assert res.status_code == 409 and _err(res) == "DOCUMENT_SERVING"
    assert temporal.started == [], "nothing dispatched for a refused re-upload"
    sql("UPDATE kb_document SET lifecycle_status = 'expired' WHERE id = %s", (document_id,))
    assert _err(_reupload(lead(), document_id, confirm=False)) == "INVALID_TRANSITION"


# ── OCR (UC3 / UC4, R-12) ────────────────────────────────────────────────────


def _review(client, document_id, decision, **extra):
    return client.post(f"/kb/documents/{document_id}/ocr-review",
                       json={"decision": decision, **extra})


def test_ocr_approve_by_author_lands_by_date(people, temporal):
    document_id = ingest(ocr=True, effective_from=today() + timedelta(days=2))
    assert _review(author(), document_id, "ready").status_code == 422, "row_version needed"
    res = _review(author(), document_id, "ready", row_version=version(document_id))
    assert res.status_code == 200, res.text
    assert res.json()["document"]["lifecycle_status"] == "pending_effective"
    assert doc(document_id)["status"] == "ready"
    assert res.json()["gate_log_id"]


def test_ocr_approve_blocked_after_expiry_and_reject_is_terminal(people, temporal):
    document_id = ingest(ocr=True, effective_to=today() + timedelta(days=2))
    sql("UPDATE kb_document SET effective_to = %s WHERE id = %s", (today(), document_id))
    res = _review(lead(), document_id, "ready", row_version=version(document_id))
    assert res.status_code == 409 and _err(res) == "EXPIRY_PASSED"
    rej = _review(lead(), document_id, "archived", row_version=version(document_id),
                  note="ảnh mờ")
    assert rej.status_code == 200, rej.text
    row = doc(document_id)
    assert (row["lifecycle_status"], row["status"]) == ("ocr_rejected", "archived")
    again = _review(lead(), document_id, "ready", row_version=version(document_id))
    assert again.status_code == 409


def test_ocr_text_edit_rechunks_and_stays_in_review(people, temporal):
    document_id = ingest(ocr=True)
    res = author().patch(f"/kb/documents/{document_id}/ocr-text",
                         json={"text": NEW_TEXT, "row_version": version(document_id)})
    assert res.status_code == 200, res.text
    row = doc(document_id)
    assert (row["lifecycle_status"], row["status"]) == ("ocr_review", "ocr_review")
    assert "Nghỉ bù" in row["content"]
    chunks = sql("SELECT text FROM kb_chunk WHERE document_id = %s", (document_id,))
    assert any("nghỉ bù 2 ngày" in c["text"] for c in chunks)
    edited = sql("SELECT reason_code FROM kb_gate_log WHERE document_id = %s "
                 "AND reason_code = 'document_ocr_edited'", (document_id,))
    assert len(edited) == 1


def test_legacy_ocr_document_keeps_the_old_door(people, temporal):
    document_id = ingest(ocr=True, uploader=None)
    res = _review(lead(), document_id, "ready")
    assert res.status_code == 200, res.text
    row = doc(document_id)
    assert (row["status"], row["lifecycle_status"]) == ("ready", None)
