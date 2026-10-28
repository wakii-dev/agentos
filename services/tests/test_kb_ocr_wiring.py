"""OCR wiring — stage 2 of ``docs/specs/kb-ocr-scanned-pdf.html`` (R-7, R-8, R-9).

Stage 1 built the parts (OCR module, ``provenance`` column, ``mark_ready`` gate,
review endpoint) but nothing connected them: ``activities/kb_ingest.py`` did not pass
``tenant_id`` to ``to_markdown`` (so OCR never fired) nor ``provenance`` to
``ingest_document`` (so OCR text would have been published as ``ready``). These tests
drive the REAL ingest activity — ``kb_ingest_document`` → ``_run_ingest`` →
``to_markdown`` → ``KnowledgeIngestor.ingest_document`` → ``mark_ready`` — on real
Postgres, so a regression in any link is red here rather than at a user's upload.

Only the three things outside the process are doubles (no model, no GPU, no network,
no MinIO): the gateway, the OCR page-image store, and the original-download seam. The
PDFs are produced in-process by reportlab, matching ``test_kb_pdf_ocr.py``.

Groups (each red when its fix is reverted — see the stage-2 handoff for the
recorded evidence):

A. a scanned PDF through the real path ends on ``ocr_review`` + ``provenance='ocr'``
   and is NOT retrievable                                               — W-1/W-2, R-7
B. a text-layer PDF through the same path still ends ``ready`` / NULL   — R-1 no-regress
C. ``PATCH {"status": …}`` on an ``ocr_review`` document is refused and
   writes no ``kb_gate_log`` row                                        — F-1, R-8
D. FAQ autogen on an ``ocr_review`` document is skipped                 — F-2, R-9
E. ``GET /kb/documents*`` projects ``provenance``                       — F-4
F. the ingest job of an ``ocr_review`` document never reports ``ready`` — F-3
"""
from __future__ import annotations

import asyncio
import io
import threading
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.knowledge import pdf_ocr

pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency (requirements.txt)")
pytest.importorskip("reportlab", reason="reportlab is a pinned dependency")

#: finance.lead → authoring group ⇒ holds kb.admin.
ADMIN = "finance.lead"
TENANT = "fptshop"
COLL = "policy"
PDF_MIME = "application/pdf"

#: One page of plausible OCR output, comfortably above the R-6 per-page threshold so
#: the document passes the quality gate on content rather than on luck.
OCR_PAGE = (
    "## Điều {n}. Thời hạn hợp đồng\n"
    "Hợp đồng lao động xác định thời hạn áp dụng cho nhân viên thử việc đạt yêu cầu, "
    "thời hạn 12 tháng kể từ ngày ký tại trang {n}."
)


# ── PDFs ─────────────────────────────────────────────────────────────────────


def _pdf(page_texts: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    doc = canvas.Canvas(buf, pagesize=A4)
    for text in page_texts:
        doc.drawString(72, 760, text)
        doc.showPage()
    doc.save()
    return buf.getvalue()


def _scanned_pdf(pages: int = 2) -> bytes:
    """Scan-shaped: real pages, a stray character or two of text each."""
    return _pdf([str(i + 1) for i in range(pages)])


def _text_pdf(pages: int = 2) -> bytes:
    """A genuine text layer (well above ``MIN_PDF_CHARS_PER_PAGE``)."""
    line = ("Dieu 1. Nhan vien duoc huong phu cap an trua 30.000 dong "
            "moi ngay lam viec thuc te theo quy dinh.")
    return _pdf([line] * pages)


# ── Doubles ──────────────────────────────────────────────────────────────────


class _GatewayDouble:
    """Stands in for ``LLMService``; keyword-only, exactly like the real gateway."""

    def __init__(self, pages: int) -> None:
        self.texts = [OCR_PAGE.format(n=i + 1) for i in range(pages)]
        self.calls: list[dict] = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        index = len(self.calls) - 1
        return SimpleNamespace(
            text=self.texts[index] if index < len(self.texts) else "",
            model="vision-double", usage={"input_tokens": 320, "output_tokens": 670},
            latency_ms=1.0, cost_usd=0.0, provider="openai_compat",
        )


class _ObjectStoreDouble:
    """Stands in for the shared S3 gateway (page-image write + presign)."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str = ""):
        self.objects[Key] = Body
        return {"ETag": "x"}

    def generate_presigned_url(self, operation: str, *, Params: dict, ExpiresIn: int):
        return (f"https://s3-sgn10.fptcloud.com/{Params['Bucket']}/{Params['Key']}"
                f"?op={operation}&ttl={ExpiresIn}")


@pytest.fixture()
def ocr_store(monkeypatch) -> _ObjectStoreDouble:
    double = _ObjectStoreDouble()
    monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: double)
    monkeypatch.setattr(pdf_ocr, "_s3_presign_client", lambda: double)
    return double


@pytest.fixture()
def gateway(monkeypatch):
    """Bind ``LLMService`` to a double so nothing can reach a model."""
    def _install(pages: int) -> _GatewayDouble:
        from services.runtime.ai import llm_service

        double = _GatewayDouble(pages)
        monkeypatch.setattr(llm_service, "LLMService", lambda *a, **k: double)
        return double

    return _install


@pytest.fixture()
def originals(monkeypatch) -> dict[str, bytes]:
    """In-memory stand-in for the MinIO read of the uploaded original."""
    from services.runtime.activities import _s3

    stored: dict[str, bytes] = {}
    monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: stored[key])
    return stored


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str = ADMIN) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── Driving the real activity ────────────────────────────────────────────────


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, "FPTShop"))
        return int(cur.fetchone()["id"])


def _ingest_pdf(originals: dict[str, bytes], content: bytes, *, filename: str,
                with_job: bool = False) -> tuple[dict, str | None]:
    """Run the production ingest activity over ``content``.

    Returns ``(activity_result, job_id)``. This deliberately calls
    ``kb_ingest_document`` — not ``to_markdown`` or ``ingest_document`` directly —
    because the whole point of stage 2 is the two kwargs that connect them.
    """
    from services.runtime.activities import kb_ingest

    store = get_store()
    object_key = f"kb/{TENANT}/{uuid.uuid4().hex[:12]}/{filename}"
    originals[object_key] = content

    with kb_connection() as conn:
        scope_id = _scope(conn)
        conn.commit()

    job_id = None
    if with_job:
        job_id = f"job-{uuid.uuid4().hex[:12]}"
        with kb_connection() as conn:
            conn.execute(
                "INSERT INTO kb_ingest_job (id, tenant_id, object_key, filename, title, "
                "collection_name, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (job_id, TENANT, object_key, filename, filename, COLL, ADMIN))
            conn.commit()

    payload = {
        "tenant_id": TENANT, "object_key": object_key, "filename": filename,
        "title": filename, "collection_name": COLL, "content_type": PDF_MIME,
        "mime_type": PDF_MIME, "scope_ids": [scope_id], "audience": [{"kind": "all"}],
    }
    if job_id:
        payload["job_id"] = job_id
    result = asyncio.run(kb_ingest.kb_ingest_document({"store": store}, params=payload))
    return result, job_id


def _row(document_id: int) -> dict:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, provenance FROM kb_document WHERE id = %s",
                        (int(document_id),))
            return dict(cur.fetchone())


def _gate_rows(document_id: int) -> list[dict]:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT decision, reason_code, actor FROM kb_gate_log "
                "WHERE tenant_id = %s AND document_id = %s ORDER BY id",
                (TENANT, int(document_id)))
            return [dict(r) for r in cur.fetchall()]


def _retrieved_doc_ids(query: str = "hợp đồng xác định thời hạn") -> set[int]:
    """Ids the canonical retrieval path returns (``hybrid._FILTERS``: status='ready')."""
    from services.runtime.knowledge.retrieve import KnowledgeRetriever

    with kb_connection() as conn:
        hits = KnowledgeRetriever(conn, TENANT).search(
            query, groups=["finance.tax_lead"], roles=["finance.tax_lead"])
    return {int(h["document_id"]) for h in hits}


# ═════════ group A — a scan through the REAL path lands in review (R-7) ═══════


def test_scanned_pdf_upload_ends_in_ocr_review_with_ocr_provenance(
        originals, ocr_store, gateway):
    """Headline of stage 2.

    Red when either wiring kwarg is dropped:
      * without ``tenant_id=tenant_id`` on ``to_markdown`` the scan branch stays
        fail-closed and the upload fails with ``scanned_pdf`` (no document at all);
      * without ``provenance=parsed.provenance`` on ``ingest_document`` the document
        is published as ``ready`` — unverified machine-read text in retrieval.
    """
    double = gateway(2)
    result, _ = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf")

    document_id = int(result["document_id"])
    # The parse really went through OCR (one vision call per page, not a text layer).
    assert len(double.calls) == 2
    assert {c["feature"] for c in double.calls} == {"kb.ocr"}
    assert {c["model_tier"] for c in double.calls} == {"vision"}
    assert len(ocr_store.objects) == 2

    # …and the terminal status is the review gate, reported back to the caller.
    assert result["status"] == "ocr_review"
    assert _row(document_id) == {"status": "ocr_review", "provenance": "ocr"}
    # Chunks EXIST — it is the status, not missing content, that withholds the text.
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kb_chunk WHERE document_id = %s",
                        (document_id,))
            assert int(cur.fetchone()["n"]) > 0
    assert document_id not in _retrieved_doc_ids()


def test_approving_the_ocr_document_releases_it_into_retrieval(
        client, originals, ocr_store, gateway):
    """One value traced across the whole boundary (§8.5): scanned bytes → OCR →
    ``ocr_review`` → human decision → retrievable text."""
    gateway(2)
    result, _ = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf")
    document_id = int(result["document_id"])
    assert document_id not in _retrieved_doc_ids()

    resp = client.post(f"/kb/documents/{document_id}/ocr-review",
                       json={"decision": "ready", "note": "đã đối chiếu 2 trang"},
                       headers=_hdr())
    assert resp.status_code == 200, resp.text
    assert _row(document_id) == {"status": "ready", "provenance": "ocr"}
    assert document_id in _retrieved_doc_ids()
    assert [r["reason_code"] for r in _gate_rows(document_id)] == ["ocr_review_approved"]


# ═════════ group B — the text-layer path is unchanged (R-1 no-regress) ═══════


def test_text_layer_pdf_still_lands_ready_with_null_provenance(
        originals, ocr_store, gateway):
    """The wiring must not drag a normal upload into the review queue: a PDF with a
    text layer never reaches OCR, so provenance stays NULL and status stays ``ready``."""
    double = gateway(2)
    result, _ = _ingest_pdf(originals, _text_pdf(2), filename="policy.pdf")

    document_id = int(result["document_id"])
    assert double.calls == []          # no model call at all
    assert ocr_store.objects == {}     # no page image written
    assert result["status"] == "ready"
    assert _row(document_id) == {"status": "ready", "provenance": None}


# ═════════ group C — PATCH cannot bypass the review gate (F-1, R-8) ══════════


@pytest.mark.parametrize("status", ["ready", "archived"])
def test_patch_cannot_change_status_while_awaiting_ocr_review(
        client, originals, ocr_store, gateway, status):
    """The gate's whole value is that the decision is journalled. Before this fix a
    ``kb.admin`` got 200 + ``status='ready'`` + ZERO ``kb_gate_log`` rows — releasing
    unverified OCR text with no audit trail."""
    gateway(2)
    result, _ = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf")
    document_id = int(result["document_id"])

    resp = client.patch(f"/kb/documents/{document_id}", json={"status": status},
                        headers=_hdr())
    assert resp.status_code == 409, resp.text
    body = resp.json()["detail"]
    assert body["error"] == "DOCUMENT_IN_OCR_REVIEW"
    assert body["status"] == "ocr_review"
    assert "ocr-review" in body["detail"]          # points at the endpoint that works

    # Nothing moved, and no journal row was forged.
    assert _row(document_id) == {"status": "ocr_review", "provenance": "ocr"}
    assert _gate_rows(document_id) == []
    assert document_id not in _retrieved_doc_ids()


def test_patch_still_edits_metadata_of_a_document_under_review(
        client, originals, ocr_store, gateway):
    """Only the STATUS transition is reserved for the gate — a reviewer may still fix
    the title before deciding (the refusal must not be a blanket freeze)."""
    gateway(2)
    result, _ = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf")
    document_id = int(result["document_id"])

    resp = client.patch(f"/kb/documents/{document_id}",
                        json={"title": "Quy định hợp đồng (bản scan)"}, headers=_hdr())
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Quy định hợp đồng (bản scan)"
    assert _row(document_id)["status"] == "ocr_review"


def test_patch_status_on_a_normal_document_is_unaffected(client, originals,
                                                         ocr_store, gateway):
    """Guard against over-blocking: archiving a plain ``ready`` document still works."""
    gateway(2)
    result, _ = _ingest_pdf(originals, _text_pdf(2), filename="policy.pdf")
    document_id = int(result["document_id"])

    resp = client.patch(f"/kb/documents/{document_id}", json={"status": "archived"},
                        headers=_hdr())
    assert resp.status_code == 200, resp.text
    assert _row(document_id)["status"] == "archived"


# ═════════ group D — FAQ autogen skips documents under review (F-2, R-9) ═════


def test_faq_autogen_is_skipped_while_the_document_awaits_ocr_review(
        originals, ocr_store, gateway):
    """R-9: deriving FAQ from text a human has not released burns tokens on output
    that may still be rejected. Red when the status check is removed — the activity
    then runs the proposer and returns a gate report instead of ``skipped``."""
    from services.runtime.activities import kb_derive

    gateway(2)
    result, _ = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf")
    document_id = int(result["document_id"])

    out = asyncio.run(kb_derive.kb_derive_knowledge(
        {"store": get_store()},
        params={"tenant_id": TENANT, "document_id": document_id, "mock": True}))
    assert out == {"skipped": True, "reason": "ocr_review", "document_id": document_id}

    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) AS n FROM kb_faq WHERE source_document_id = %s",
                (document_id,))
            assert int(cur.fetchone()["n"]) == 0


def test_faq_autogen_still_runs_on_a_ready_document(originals, ocr_store, gateway):
    """The skip must be keyed on ``ocr_review``, not on "any OCR document": once a
    human approves, derivation proceeds normally."""
    from services.runtime.activities import kb_derive

    gateway(2)
    result, _ = _ingest_pdf(originals, _text_pdf(2), filename="policy.pdf")
    document_id = int(result["document_id"])

    out = asyncio.run(kb_derive.kb_derive_knowledge(
        {"store": get_store()},
        params={"tenant_id": TENANT, "document_id": document_id, "mock": True}))
    assert out["skipped"] is False
    assert out.get("reason") != "ocr_review"


# ═════════ group E — the read contract exposes provenance (F-4) ══════════════


def test_document_reads_project_provenance(client, originals, ocr_store, gateway):
    """The admin table renders "chữ do OCR" from this field; without it in
    ``_DOC_COLS`` that copy could never appear (FE ↔ API boundary, both sides read)."""
    gateway(2)
    result, _ = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf")
    document_id = int(result["document_id"])

    listing = client.get("/kb/documents", headers=_hdr())
    assert listing.status_code == 200, listing.text
    rows = {int(d["id"]): d for d in listing.json()["documents"]}
    assert "provenance" in rows[document_id], "GET /kb/documents must expose provenance"
    assert rows[document_id]["provenance"] == "ocr"
    assert rows[document_id]["status"] == "ocr_review"

    one = client.get(f"/kb/documents/{document_id}", headers=_hdr())
    assert one.status_code == 200, one.text
    assert one.json()["provenance"] == "ocr"


def test_a_text_layer_document_reports_null_provenance(client, originals,
                                                       ocr_store, gateway):
    """The field is present but NULL — the FE marker is driven by a value, not by the
    key's absence."""
    gateway(2)
    result, _ = _ingest_pdf(originals, _text_pdf(2), filename="policy.pdf")
    document_id = int(result["document_id"])

    one = client.get(f"/kb/documents/{document_id}", headers=_hdr())
    assert one.status_code == 200, one.text
    assert one.json()["provenance"] is None


# ═════════ group F — the job never claims "ready" too early (F-3) ════════════


def test_job_of_a_document_awaiting_review_does_not_report_ready(
        client, originals, ocr_store, gateway):
    """Both halves of the contract, because either one alone leaks the wrong answer:

    * the activity's own terminal write (``_finish_job``) must not stamp ``ready``;
    * ``sync_ingest_job`` must not map ``ocr_review`` onto ``ready`` either.

    ``sync_ingest_job`` short-circuits on a job that already reads ``ready``, so a
    producer-side bug would make a consumer-side fix dead code — hence asserting the
    stored row AND the endpoint.
    """
    gateway(2)
    result, job_id = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf",
                                 with_job=True)
    document_id = int(result["document_id"])

    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM kb_ingest_job WHERE id = %s", (job_id,))
            stored = str(cur.fetchone()["status"])
    assert stored != "ready", "the activity stamped a finished upload on unapproved text"
    assert stored == "processing"

    resp = client.get(f"/kb/jobs/{job_id}", headers=_hdr())
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "processing"

    # After the human decision the job settles on ready — it was pending, not stuck.
    # spec kb-doc-faq-lifecycle T-4: an uploaded document is lifecycle-managed, so the
    # decision is a Cấp 1/Cấp 2 write carrying the row version it was read at (D-12).
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT row_version FROM kb_document WHERE id = %s", (document_id,))
        seen = int(cur.fetchone()["row_version"])
    from services.api.auth import Principal, current_principal

    from services.tests._kb_faq_support import DEPT, file_under_hr

    with kb_connection() as conn:   # v2 R-25: the document's department decides who acts
        file_under_hr(conn, document_id)
        conn.commit()
    lead = Principal(username="hr.lead1", email="l@local", name="L", roles=["kb.lead"],
                     groups=["kb.lead"], tenant_id=TENANT, departments=[DEPT])
    app.dependency_overrides[current_principal] = lambda: lead
    try:
        decided = client.post(f"/kb/documents/{document_id}/ocr-review",
                              json={"decision": "ready", "row_version": seen})
    finally:
        app.dependency_overrides.pop(current_principal, None)
    assert decided.status_code == 200, decided.text
    assert client.get(f"/kb/jobs/{job_id}", headers=_hdr()).json()["status"] == "ready"


def test_job_of_a_text_layer_upload_still_reports_ready(client, originals,
                                                        ocr_store, gateway):
    """No-regress: a normal upload is still terminal the moment ingest finishes."""
    gateway(2)
    _result, job_id = _ingest_pdf(originals, _text_pdf(2), filename="policy.pdf",
                                  with_job=True)
    resp = client.get(f"/kb/jobs/{job_id}", headers=_hdr())
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ready"


# ═════════ group G — OCR may not run on the worker's event loop (review P1) ══


def test_the_scan_parse_runs_in_a_thread_and_heartbeats(
        originals, ocr_store, gateway, monkeypatch):
    """OCR turned ``parse`` into minutes of blocking I/O — it must leave the loop.

    Red when the parse is awaited inline again (``parsed = to_markdown(...)``):
    ``to_markdown`` then runs on the event-loop thread, which freezes every other
    workflow task on the pod, and NOTHING heartbeats while a multi-page scan is
    OCR'd — so Temporal times the activity out after ``INGEST_HEARTBEAT_TIMEOUT``
    (2 minutes; measured 12.4 s/page ⇒ any scan past ~10 pages) and retries it,
    re-OCR-ing the whole document at full model cost.
    """
    from services.runtime.activities import _heartbeat
    from services.runtime.knowledge import source_parse

    gateway(2)
    on_main: list[bool] = []
    real_to_markdown = source_parse.to_markdown

    def _spy(*args, **kwargs):
        on_main.append(threading.current_thread() is threading.main_thread())
        return real_to_markdown(*args, **kwargs)

    beats: list[dict] = []

    def _beat(label: str, detail: dict | None = None) -> bool:
        beats.append({"label": label, **(detail or {})})
        return True

    monkeypatch.setattr(source_parse, "to_markdown", _spy)
    monkeypatch.setattr(_heartbeat, "heartbeat_once", _beat)

    result, _ = _ingest_pdf(originals, _scanned_pdf(2), filename="scan.pdf")

    assert result["status"] == "ocr_review"          # the real OCR path really ran
    assert on_main == [False], "the scan parse blocked the activity's event loop"
    assert any(b.get("phase") == "parse" for b in beats), \
        "nothing heartbeated while the pages were being OCR'd"
