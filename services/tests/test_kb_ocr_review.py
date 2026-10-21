"""OCR review gate — §Verification groups 5 + 6 of ``docs/specs/kb-ocr-scanned-pdf.html``.

Runs on REAL PostgreSQL (the autouse per-test clone of the migrated template; mock
embeddings), so the retrieval assertions execute the SAME SQL predicate the chat
cascade uses — ``hybrid._FILTERS``: ``d.status = 'ready'``.

Group 5 (R-7 — the gate holds):
  * ``mark_ready(provenance="ocr")`` writes ``status='ocr_review'`` +
    ``provenance='ocr'`` instead of ``ready``;
  * a document in ``ocr_review`` is ABSENT from retrieval, and absent from the T1
    FAQ router's predicate too (defence in depth);
  * the schema accepts the new status/provenance and rejects anything else.

Group 6 (R-8 — the human decision):
  * ``kb.admin`` approving flips it to ``ready`` ⇒ its chunks appear in retrieval;
  * rejecting flips it to ``archived`` ⇒ still absent;
  * every decision appends to ``kb_gate_log`` with the acting principal;
  * a principal without ``kb.admin`` gets 403, no token gets 401;
  * deciding on a document that is NOT ``ocr_review`` fails loud (409), and an
    unknown decision is 422 — neither silently succeeds.

Each test names the line it is red against if the fix is reverted; see the handoff
``docs/_handoff/kb-ocr-scanned-pdf-stage-1-B-done.md`` for the recorded evidence.
"""
from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.knowledge import doc_ingest
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.retrieve import KnowledgeRetriever

#: finance.lead → authoring group ⇒ holds kb.admin.
ADMIN = "finance.lead"
#: finance.approver → kb.read only ⇒ 403 on kb.admin.
READER = "finance.approver"
TENANT = "fptshop"
COLL = "policy"

SCAN_DOC = """Quy định QĐ-2026-099 về hợp đồng sử dụng nhân lực.

Điều 5. Loại hợp đồng
Hợp đồng xác định thời hạn có thời hạn 12 tháng.

Điều 6. Thử việc
Thời gian thử việc không quá 60 ngày.
"""


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, "FPTShop"))
        return int(cur.fetchone()["id"])


def _ingest(conn, *, markdown: str = SCAN_DOC, title: str = "Hợp đồng nhân lực") -> int:
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title=title, doc_code="QĐ-2026-099",
        scope_ids=[_scope(conn)], audience=[{"kind": "all"}])
    conn.commit()
    return int(result["document_id"])


def _ingest_as_ocr(conn) -> int:
    """A document whose text came from OCR: ingest, then apply the SAME terminal
    writer the ingestor calls, with the parse provenance the OCR path reports.

    Deliberately NOT a hand-written ``UPDATE … SET status='ocr_review'``: the point
    of R-7 is that ``mark_ready`` itself refuses to publish OCR text, so the fixture
    must go through it (revert the gate in ``doc_ingest.mark_ready`` and every
    assertion below fails rather than passing on a hand-forged row).
    """
    document_id = _ingest(conn)
    status = doc_ingest.mark_ready(
        conn, document_id, provenance=doc_ingest.OCR_PROVENANCE)
    conn.commit()
    assert status == doc_ingest.OCR_REVIEW_STATUS
    return document_id


def _row(conn, document_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT status, provenance FROM kb_document WHERE id = %s",
                    (document_id,))
        return dict(cur.fetchone())


def _retrieved_doc_ids(conn, query: str = "hợp đồng xác định thời hạn") -> set[int]:
    """Document ids the canonical retrieval path returns for an employee.

    ``KnowledgeRetriever.search`` → ``hybrid.hybrid_search``, i.e. the exact SQL the
    chat cascade grounds on (tenant + ``status='ready'`` + effectivity + audience).
    """
    hits = KnowledgeRetriever(conn, TENANT).search(
        query, groups=["finance.tax_lead"], roles=["finance.tax_lead"])
    return {int(h["document_id"]) for h in hits}


def _gate_rows(conn, document_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT subject_kind, decision, reason_code, detail, actor FROM kb_gate_log "
            "WHERE tenant_id = %s AND document_id = %s ORDER BY id",
            (TENANT, document_id))
        return [dict(r) for r in cur.fetchall()]


# ══════════════ group 5 — R-7: OCR text is held out of retrieval ══════════════


def test_schema_accepts_ocr_review_and_provenance():
    """Red before T-5: ``kb_document_status_chk`` rejected ``'ocr_review'`` and the
    ``provenance`` column did not exist."""
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)
        assert _row(conn, document_id) == {
            "status": "ocr_review", "provenance": "ocr"}


def test_schema_still_rejects_an_invented_status_or_provenance():
    """The vocabulary GREW; it did not become free text (fail-loud at the boundary)."""
    with kb_connection() as conn:
        document_id = _ingest(conn)
        with pytest.raises(psycopg.errors.CheckViolation):
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_document SET status = 'ocr_pending' WHERE id = %s",
                            (document_id,))
        conn.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_document SET provenance = 'tesseract' WHERE id = %s",
                            (document_id,))
        conn.rollback()


def test_plain_ingest_is_unchanged_by_the_gate():
    """R-1/R-7: the text-layer path still lands on ``ready`` with NULL provenance."""
    with kb_connection() as conn:
        document_id = _ingest(conn)
        assert _row(conn, document_id) == {"status": "ready", "provenance": None}
        assert document_id in _retrieved_doc_ids(conn)


def test_ocr_review_document_is_absent_from_retrieval():
    """Group 5 headline. Red when ``mark_ready``'s gate is reverted: the document
    would be ``ready`` and its chunks would ground an answer unverified."""
    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)
        with conn.cursor() as cur:   # chunks DO exist — it is the status that hides them
            cur.execute("SELECT count(*) AS n FROM kb_chunk WHERE document_id = %s",
                        (ocr_doc,))
            assert int(cur.fetchone()["n"]) > 0
        assert ocr_doc not in _retrieved_doc_ids(conn)


def test_ocr_review_document_is_absent_from_the_t1_faq_predicate():
    """Defence in depth: ``kb_answer_router`` joins ``kb_document`` with
    ``d.status = 'ready'`` too, so even a derived FAQ cannot serve OCR text that is
    still under review (R-9's serving half)."""
    from services.runtime.ai import kb_answer_router

    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)
        assert "d.status = 'ready'" in kb_answer_router._FAQ_SQL
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) AS n FROM kb_document d "
                "JOIN kb_collection col ON col.id = d.collection_id "
                "WHERE d.id = %s AND col.tenant_id = %s AND d.status = 'ready'",
                (ocr_doc, TENANT))
            assert int(cur.fetchone()["n"]) == 0


# ══════════════════ group 6 — R-8: the human review decision ══════════════════


@pytest.mark.parametrize("username,expected", [(None, 401), (READER, 403)])
def test_review_endpoint_denies_by_default(client, username, expected):
    """(c) A principal without ``kb.admin`` can never release OCR text."""
    headers = _hdr(username) if username else {}
    resp = client.post("/kb/documents/1/ocr-review",
                       json={"decision": "ready"}, headers=headers)
    assert resp.status_code == expected


def test_reader_is_refused_before_the_document_is_touched(client):
    """403 must be the AUTH decision, not a side effect: the row stays untouched."""
    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)
    assert client.post(f"/kb/documents/{ocr_doc}/ocr-review",
                       json={"decision": "ready"},
                       headers=_hdr(READER)).status_code == 403
    with kb_connection() as conn:
        assert _row(conn, ocr_doc)["status"] == "ocr_review"
        assert _gate_rows(conn, ocr_doc) == []


def test_admin_approval_releases_the_document_into_retrieval(client):
    """(b) Group 6 headline: ``ocr_review`` → ``ready`` ⇒ the chunks become
    retrievable, and the decision is journalled against the acting principal."""
    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)
        assert ocr_doc not in _retrieved_doc_ids(conn)

    resp = client.post(f"/kb/documents/{ocr_doc}/ocr-review",
                       json={"decision": "ready", "note": "đã đối chiếu 2 trang"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["decision"] == "ready"
    assert payload["document"]["status"] == "ready"
    assert payload["gate_log_id"] > 0

    with kb_connection() as conn:
        assert _row(conn, ocr_doc)["status"] == "ready"
        # provenance is KEPT: the text is approved, not re-sourced.
        assert _row(conn, ocr_doc)["provenance"] == "ocr"
        assert ocr_doc in _retrieved_doc_ids(conn)
        assert _gate_rows(conn, ocr_doc) == [{
            "subject_kind": "document", "decision": "published",
            "reason_code": "ocr_review_approved", "detail": "đã đối chiếu 2 trang",
            "actor": ADMIN,
        }]


def test_admin_rejection_archives_and_keeps_it_out_of_retrieval(client):
    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)

    resp = client.post(f"/kb/documents/{ocr_doc}/ocr-review",
                       json={"decision": "archived", "note": "OCR sai nhiều"},
                       headers=_hdr(ADMIN))
    assert resp.status_code == 200, resp.text
    assert resp.json()["document"]["status"] == "archived"

    with kb_connection() as conn:
        assert _row(conn, ocr_doc)["status"] == "archived"
        assert ocr_doc not in _retrieved_doc_ids(conn)
        assert [r["decision"] for r in _gate_rows(conn, ocr_doc)] == ["rejected"]


def test_deciding_twice_fails_loud_and_journals_once(client):
    """(d) Fail-loud, not silently idempotent — a second click must not write a
    second journal entry for a decision already taken."""
    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)

    first = client.post(f"/kb/documents/{ocr_doc}/ocr-review",
                        json={"decision": "ready"}, headers=_hdr(ADMIN))
    assert first.status_code == 200, first.text
    second = client.post(f"/kb/documents/{ocr_doc}/ocr-review",
                         json={"decision": "archived"}, headers=_hdr(ADMIN))
    assert second.status_code == 409, second.text
    body = second.json()["detail"]
    assert body["error"] == "DOCUMENT_NOT_IN_OCR_REVIEW"
    assert body["status"] == "ready"

    with kb_connection() as conn:
        assert _row(conn, ocr_doc)["status"] == "ready"   # the 409 changed nothing
        assert len(_gate_rows(conn, ocr_doc)) == 1


def test_reviewing_a_document_that_was_never_ocr_fails_loud(client):
    """(d) A plain ``ready`` document has nothing to approve."""
    with kb_connection() as conn:
        plain = _ingest(conn)
    resp = client.post(f"/kb/documents/{plain}/ocr-review",
                       json={"decision": "archived"}, headers=_hdr(ADMIN))
    assert resp.status_code == 409, resp.text
    with kb_connection() as conn:
        assert _row(conn, plain)["status"] == "ready"
        assert _gate_rows(conn, plain) == []


def test_unknown_decision_is_rejected_without_touching_the_document(client):
    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)
    resp = client.post(f"/kb/documents/{ocr_doc}/ocr-review",
                       json={"decision": "published"}, headers=_hdr(ADMIN))
    assert resp.status_code == 422, resp.text
    with kb_connection() as conn:
        assert _row(conn, ocr_doc)["status"] == "ocr_review"
        assert _gate_rows(conn, ocr_doc) == []


def test_missing_document_is_404_not_409(client):
    assert client.post("/kb/documents/999999/ocr-review",
                       json={"decision": "ready"},
                       headers=_hdr(ADMIN)).status_code == 404


def test_cross_tenant_document_is_not_reviewable(client):
    """Tenant isolation: an id from another chain is indistinguishable from absent."""
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_collection (tenant_id, name) VALUES ('long_chau', %s) "
                "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                "RETURNING id", (COLL,))
            other_coll = int(cur.fetchone()["id"])
            cur.execute(
                "INSERT INTO kb_document (collection_id, content, status, provenance) "
                "VALUES (%s, 'x', 'ocr_review', 'ocr') RETURNING id", (other_coll,))
            other_doc = int(cur.fetchone()["id"])
        conn.commit()

    # ADMIN's verified chain is fptshop, so the long_chau row must be invisible.
    assert client.post(f"/kb/documents/{other_doc}/ocr-review",
                       json={"decision": "ready"},
                       headers=_hdr(ADMIN)).status_code == 404
    with kb_connection() as conn:
        assert _row(conn, other_doc)["status"] == "ocr_review"


# ════════════════════ writer-level contract (direct, no HTTP) ═════════════════


def test_resolve_ocr_review_raises_on_a_wrong_state():
    with kb_connection() as conn:
        plain = _ingest(conn)
        with pytest.raises(doc_ingest.OcrReviewStateError) as exc:
            doc_ingest.resolve_ocr_review(conn, TENANT, plain, decision="ready")
        assert exc.value.status == "ready"
        conn.rollback()


def test_resolve_ocr_review_raises_on_an_unknown_decision():
    with kb_connection() as conn:
        ocr_doc = _ingest_as_ocr(conn)
        with pytest.raises(ValueError):
            doc_ingest.resolve_ocr_review(conn, TENANT, ocr_doc, decision="retracted")
        conn.rollback()


def test_re_ingest_from_a_text_layer_clears_a_stale_ocr_marker():
    """``find_resumable`` reuses the row, so a document OCR'd once and later
    re-ingested with a real text layer must not keep ``provenance='ocr'``."""
    with kb_connection() as conn:
        document_id = _ingest_as_ocr(conn)
        assert doc_ingest.mark_ready(conn, document_id) == "ready"
        conn.commit()
        assert _row(conn, document_id) == {"status": "ready", "provenance": None}


def test_gate_note_keeps_the_retired_ids_when_the_reviewer_note_is_at_max_length():
    """``faq_store.log_gate`` truncates ``detail`` at 1000 chars and
    ``OcrReviewBody.note`` is allowed to fill all of it, so the composition order is
    load-bearing: with the free text in front, a long note silently takes the
    retired ids — the machine-readable half of the oversight journal — with it."""
    note = "đã đối chiếu từng trang " * 50          # > 1000 chars on its own
    assert len(note) > 1000

    detail = doc_ingest.ocr_review_gate_note(note, [7, 66])[:1000]   # as log_gate stores it

    assert "#7" in detail and "#66" in detail
    assert "đã đối chiếu" in detail                 # the note is not thrown away either
