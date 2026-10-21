"""Per-page PDF rules for ingest (spec kb-harness-hardening T-2 / R-3; TD-0450, TD-0451).

R-3 has TWO halves, and group A is the one that was corrected after measurement
(``reembed --rechunk`` dry-run on the kind corpus, 2026-10-17):

A. **a document that passes the whole-document text gate stays on the text-layer
   path** — its unreadable image pages are RECORDED, never OCR'd. The first version
   of R-3 OCR'd them, which took **27 documents that are ``ready`` today** out of
   service: screenshot-heavy user guides ("Demo-RSA-LAB-30.10 - HDSD",
   "HDSD-Tư-vấn-đơn-nhóm-Gia-Đình") have a real text layer AND many picture pages, so
   the whole file parked on ``ocr_review`` with OCR available and was refused without
   it. No silent loss (the page numbers land on ``kb_document.quality_flags``) and no
   availability regression;
B. a PDF with ZERO extractable characters — the clearest scan there is — never
   reached the OCR branch at all: ``materialize_document`` raised "no extractable
   text" and ``to_markdown`` refused it as ``parse_failed`` (TD-0450);
C. a page image the gateway could not deliver (host outside
   ``AGENTOS_IMAGE_HOST_ALLOWLIST``, plain ``http``, over the byte cap) was silently
   dropped and the model was called TEXT-ONLY, so it invented the page
   (measured ``tokens_in=242``, ``tokens_out=3000``, TD-0451).

Plus the two unit changes those require: the page cap counts the pages that will be
OCR'd (D), the R-6 quality threshold is measured over those pages (E), and the
recorded flag reaches the document row without erasing the content measurements (F).

Everything outside the unit under test is a double — no model, no GPU, no network, no
MinIO. The PDFs are built in-process with PyMuPDF (1.28.2) because this suite needs
pages that carry a REAL raster image, which is what distinguishes a picture page from
a short one; the existing reportlab fixtures in ``test_kb_pdf_ocr.py`` cannot express
that.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.knowledge import pdf_ocr, pdf_pages, source_parse
from services.runtime.knowledge.pdf_pages import MIN_PDF_CHARS_PER_PAGE
from services.runtime.knowledge.source_parse import SourceParseError, to_markdown

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

TENANT = "fptshop"
PDF_MIME = "application/pdf"
#: Well above ``MIN_PDF_CHARS_PER_PAGE`` per page AND above it on the whole-document
#: average, so a document built from these pages is one the OLD gate called "has
#: text" and therefore never OCR'd — group A's whole point.
TEXT_LINES = [
    "Dieu {n}. Nhan vien duoc huong phu cap an trua 30.000 dong moi ngay lam viec",
    "thuc te theo quy dinh cua cong ty, chi tra cung ky luong hang thang.",
    "Truong hop nghi khong huong luong thi khong duoc tinh phu cap cho ngay do.",
]
#: What the vision tier "reads" off a scanned page — comfortably over the per-page
#: threshold so the R-6 gate passes on content rather than on luck.
OCR_PAGE = (
    "## Điều {n}. Thời hạn hợp đồng\n"
    "Hợp đồng lao động xác định thời hạn áp dụng cho nhân viên thử việc đạt yêu cầu, "
    "thời hạn 12 tháng kể từ ngày ký tại trang {n}."
)


# ── PDFs: text pages, image-only (scan) pages ────────────────────────────────


#: A screenshot page's caption — UNDER ``MIN_PDF_CHARS_PER_PAGE``, which is the shape
#: that triggered the regression: the page has *some* text, just not enough to be
#: readable content on its own.
SHOT_CAPTION = "Hinh {n}. Man hinh dang nhap"


def _pdf(kinds: list[str]) -> bytes:
    """A real PDF, one page per entry:

    * ``"text"`` — a text layer, no image;
    * ``"scan"`` — a raster image, NO text at all (what a scanner produces);
    * ``"shot"`` — a raster image plus a short caption (a user-guide screenshot).
    """
    doc = pymupdf.open()
    for index, kind in enumerate(kinds, start=1):
        page = doc.new_page()
        if kind == "text":
            page.insert_text((72, 740), [line.format(n=index) for line in TEXT_LINES],
                             fontsize=11)
            continue
        if kind == "shot":
            page.insert_text((72, 740), SHOT_CAPTION.format(n=index), fontsize=11)
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 300))
        pix.set_rect(pix.irect, (210, 210, 210))
        page.insert_image(pymupdf.Rect(60, 200, 520, 545), pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return bytes(data)


def _short_text_pdf() -> bytes:
    """A text document whose LAST page is a short heading with no image — a cover /
    separator / appendix page, which must NOT be mistaken for a scan."""
    doc = pymupdf.open()
    first = doc.new_page()
    first.insert_text((72, 740), [line.format(n=1) for line in TEXT_LINES], fontsize=11)
    doc.new_page().insert_text((72, 740), "Phu luc A", fontsize=11)
    data = doc.tobytes()
    doc.close()
    return bytes(data)


# ── Doubles ──────────────────────────────────────────────────────────────────


class _GatewayDouble:
    """Stands in for ``LLMService`` — keyword-only, exactly like the real gateway."""

    def __init__(self, texts: list[str] | None = None) -> None:
        self.texts = texts
        self.calls: list[dict] = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        index = len(self.calls) - 1
        text = self.texts[index] if self.texts and index < len(self.texts) else ""
        return SimpleNamespace(
            text=text, model="vision-double",
            usage={"input_tokens": 320, "output_tokens": 670},
            latency_ms=1.0, cost_usd=0.0, provider="openai_compat",
        )


class _ObjectStoreDouble:
    """Stands in for the shared S3 gateway (page-image write + presign)."""

    def __init__(self, scheme: str = "https", host: str = "s3-sgn10.fptcloud.com") -> None:
        self.objects: dict[str, bytes] = {}
        self.scheme, self.host = scheme, host

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str = ""):
        self.objects[Key] = Body
        return {"ETag": "x"}

    def generate_presigned_url(self, operation: str, *, Params: dict, ExpiresIn: int):
        return (f"{self.scheme}://{self.host}/{Params['Bucket']}/{Params['Key']}"
                f"?op={operation}&ttl={ExpiresIn}")


@pytest.fixture
def store(monkeypatch):
    """Both S3 seams bound to one in-memory double; the fixture can mint a url on a
    host the image guard REFUSES (``local=True``) — the kind deploy's
    ``http://s3.agentops.test`` shape, which is what TD-0451 was measured on."""
    def _install(*, local: bool = False) -> _ObjectStoreDouble:
        double = (_ObjectStoreDouble(scheme="http", host="s3.agentops.test")
                  if local else _ObjectStoreDouble())
        monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: double)
        monkeypatch.setattr(pdf_ocr, "_s3_presign_client", lambda: double)
        return double

    return _install


@pytest.fixture
def gateway(monkeypatch):
    """Install a gateway double as the DEFAULT service — nothing may reach a model."""
    def _install(texts: list[str] | None = None) -> _GatewayDouble:
        from services.runtime.ai import llm_service

        double = _GatewayDouble(texts)
        monkeypatch.setattr(llm_service, "LLMService", lambda *a, **k: double)
        return double

    return _install


# ═══ group A — a serviceable document is kept and FLAGGED, not OCR'd (R-3) ══


def _whole_document_gate_passes(content: bytes, filename: str) -> int:
    """Assert the fixture is one the whole-document text gate ACCEPTS, and return its
    page count. This is the pre-condition that makes group A the interesting case:
    the document can already answer questions from its own text layer, so taking it
    to OCR would remove a working document from service."""
    from services.runtime.document_content import materialize_document

    envelope = materialize_document(content, format_id="pdf", filename=filename,
                                    store=source_parse._InlineCapture())
    pages = int(envelope["metadata"]["pages"])
    assert len(str(envelope["text"])) >= MIN_PDF_CHARS_PER_PAGE * pages, (
        "fixture must look like a text document to the whole-document gate")
    return pages


def test_a_screenshot_heavy_guide_stays_in_service_and_records_the_unread_pages(
        store, gateway):
    """The headline of the R-3 correction, in the shape it was measured in.

    A four-page user guide: two pages of prose, two screenshots whose caption is
    under the per-page threshold. The document answers questions from its text layer
    today, so it keeps that path and its status, and the two picture pages are
    reported on ``ParsedSource.image_pages_unread`` for the quality flag.

    RED when the correction is reverted: the pre-correction rule sent every thin
    image page to OCR, so ``double.calls`` would be non-empty, ``provenance`` would
    be ``"ocr"`` (⇒ the whole document parks on ``ocr_review``, out of service) and
    ``image_pages_unread`` would be empty.
    """
    content = _pdf(["text", "shot", "text", "shot"])
    assert _whole_document_gate_passes(content, "huong-dan.pdf") == 4

    double = gateway([OCR_PAGE.format(n=2)])
    objects = store()

    parsed = to_markdown(content, "huong-dan.pdf", PDF_MIME, tenant_id=TENANT)

    # Nothing was OCR'd and no page image was written: no model spend, no review queue.
    assert double.calls == []
    assert objects.objects == {}
    # The document keeps the text-layer outcome it has today.
    assert parsed.provenance is None
    assert parsed.page_count == 4
    assert "phu cap an trua" in parsed.markdown
    # …and says exactly which pages it could not read.
    assert parsed.image_pages_unread == (2, 4)


def test_a_scanned_page_inside_a_text_pdf_is_recorded_not_ocred(store, gateway):
    """The original R-3 example (spec G3) under the corrected rule: a fully scanned
    page bound into a three-page policy that otherwise has text.

    The page is still not silently lost — it is named on the row — but the document
    stays answerable instead of being parked for human review on account of one page.
    """
    content = _pdf(["text", "scan", "text"])
    assert _whole_document_gate_passes(content, "mixed.pdf") == 3

    double = gateway([OCR_PAGE.format(n=2)])
    objects = store()

    parsed = to_markdown(content, "mixed.pdf", PDF_MIME, tenant_id=TENANT)

    assert double.calls == [] and objects.objects == {}
    assert parsed.provenance is None
    assert parsed.image_pages_unread == (2,)
    assert "Dieu 1." in parsed.markdown and "Dieu 3." in parsed.markdown


def test_a_short_page_with_no_image_is_neither_ocred_nor_flagged(store, gateway):
    """Guard against a FALSE flag (R-8 "không bị đánh dấu oan"): a cover / separator /
    "Phụ luc A" page is short because it holds a heading, not because content was
    lost. It draws no image, so there is nothing a reader can see that the text layer
    missed, and reporting it would train admins to ignore the flag.

    RED when the ``has_image`` half of :func:`pdf_pages.image_pages_unread` is
    dropped (page 2 holds 9 characters, far under the threshold).
    """
    double = gateway([OCR_PAGE.format(n=2)])
    objects = store()

    parsed = to_markdown(_short_text_pdf(), "policy.pdf", PDF_MIME, tenant_id=TENANT)

    assert double.calls == []
    assert objects.objects == {}
    assert parsed.provenance is None           # text layer ⇒ publishable as today
    assert parsed.image_pages_unread == ()
    assert "phu cap an trua" in parsed.markdown


def test_the_two_page_rules_answer_two_different_questions():
    """Both rules in one place, on the signals they read.

    ``image_pages_unread`` (the quality flag, for a document that PASSES the
    whole-document gate) needs thin text **and** an image. ``thin_text_pages`` (the
    OCR work list, consulted only for a document that FAILED that gate) needs thin
    text alone — so a fully scanned file behaves exactly as it did before R-3,
    including a scan whose page image we fail to detect.
    """
    page = pdf_pages.PdfPage
    long_text, short_text = "x" * (MIN_PDF_CHARS_PER_PAGE + 1), "y" * 5
    pages = (page(1, long_text, False), page(2, "", True),
             page(3, short_text, False), page(4, long_text, True))

    assert pdf_pages.image_pages_unread(pages) == (2,)
    assert pdf_pages.thin_text_pages(pages) == (2, 3)
    assert pdf_pages.image_pages_unread(()) == ()
    assert pdf_pages.thin_text_pages(()) == ()
    # Exactly at the threshold is enough text (no off-by-one), on both rules.
    at_threshold = (page(1, "z" * MIN_PDF_CHARS_PER_PAGE, True),)
    assert pdf_pages.image_pages_unread(at_threshold) == ()
    assert pdf_pages.thin_text_pages(at_threshold) == ()


def test_page_inspection_reports_text_and_images_per_page():
    """The observation both rules run on, straight off PyMuPDF (API verified via
    Context7 2026-10-17: ``Page.get_text`` / ``Page.get_images`` /
    ``Page.get_image_info``)."""
    pages = pdf_pages.inspect_pdf_pages(_pdf(["text", "scan", "shot"]), "mixed.pdf")

    assert [p.number for p in pages] == [1, 2, 3]
    assert len(pages[0].text) >= MIN_PDF_CHARS_PER_PAGE and not pages[0].has_image
    assert pages[1].text == "" and pages[1].has_image
    # A screenshot: an image AND a caption too short to be content.
    assert 0 < len(pages[2].text) < MIN_PDF_CHARS_PER_PAGE and pages[2].has_image


def test_page_inspection_degrades_instead_of_crashing():
    """A PDF PyMuPDF cannot open must not take the ingest down: the inspection
    returns nothing (logged) and the caller falls back to the pre-existing
    whole-document gate — which is what keeps
    ``test_a_real_parse_error_is_still_parse_failed`` below true."""
    assert pdf_pages.inspect_pdf_pages(b"%PDF-1.4 not really a pdf", "broken.pdf") == ()
    assert pdf_pages.inspect_pdf_pages(b"", "empty.pdf") == ()


def _whole_document_gate_fails(content: bytes, filename: str) -> int:
    """Assert the fixture is one the whole-document text gate REJECTS, and return its
    page count. Groups D and E exercise the OCR branch, which is now reached only by
    a document that cannot serve from its own text layer — asserting the pre-condition
    means a drifting fixture fails loudly instead of silently testing the text path."""
    from services.runtime.document_content import materialize_document

    envelope = materialize_document(content, format_id="pdf", filename=filename,
                                    store=source_parse._InlineCapture())
    pages = int(envelope["metadata"]["pages"])
    assert len(str(envelope["text"])) < MIN_PDF_CHARS_PER_PAGE * pages, (
        "fixture must fail the whole-document gate to reach the OCR branch")
    return pages


# ═══ group B — a PDF with ZERO text reaches OCR (TD-0450) ════════════════════


def test_an_image_only_pdf_is_ocred_instead_of_refused_as_parse_failed(store, gateway):
    """TD-0450: the 13 AF Long Châu photos (wrapped as one-page PDFs) and the two
    clean scans produced ZERO characters, so Part A raised "no extractable text" and
    ``to_markdown`` refused them as ``parse_failed`` — blaming the file and holding
    back exactly the documents OCR exists for.

    RED when the ``DocumentHasNoText`` arm is reverted: the generic ``OperationError``
    arm catches it again and this raises ``parse_failed`` with no model call.
    """
    double = gateway([OCR_PAGE.format(n=1), OCR_PAGE.format(n=2)])
    objects = store()
    content = _pdf(["scan", "scan"])
    # The file really does parse to nothing — this is not a near-empty text layer.
    from services.runtime.document_content import DocumentHasNoText, materialize_document

    with pytest.raises(DocumentHasNoText):
        materialize_document(content, format_id="pdf", filename="scan.pdf",
                             store=source_parse._InlineCapture())

    parsed = to_markdown(content, "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert len(double.calls) == 2
    assert len(objects.objects) == 2
    assert parsed.provenance == "ocr"
    assert parsed.page_count == 2
    assert parsed.page_markers == (1, 2)
    assert "trang 1" in parsed.markdown and "trang 2" in parsed.markdown


def test_an_image_only_pdf_is_refused_as_a_scan_when_ocr_is_off(store, gateway,
                                                                monkeypatch):
    """Same file, kill-switch off (``AGENTOS_KB_OCR_ENABLED=false``): the refusal
    must name the real cause — a scan — not a broken file. Before the fix this said
    ``parse_failed``, which sent the uploader looking for a corrupt PDF."""
    monkeypatch.setenv("AGENTOS_KB_OCR_ENABLED", "false")
    double = gateway()
    objects = store()

    with pytest.raises(SourceParseError) as err:
        to_markdown(_pdf(["scan"]), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert "bản scan" in str(err.value)
    assert double.calls == [] and objects.objects == {}


def test_an_image_only_pdf_without_a_tenant_keeps_the_scan_refusal(store, gateway):
    """Fail-closed (R-4): no tenant ⇒ no page-image prefix ⇒ no OCR, and still the
    scan refusal rather than ``parse_failed``."""
    double = gateway()
    objects = store()

    with pytest.raises(SourceParseError) as err:
        to_markdown(_pdf(["scan"]), "scan.pdf", PDF_MIME)

    assert err.value.code == "scanned_pdf"
    assert double.calls == [] and objects.objects == {}


def test_a_real_parse_error_is_still_parse_failed(store, gateway):
    """The other half of TD-0450: only the "no text" shape moved. A file that is not
    a readable PDF must keep its own refusal and never reach the vision tier."""
    double = gateway()
    objects = store()

    with pytest.raises(SourceParseError) as err:
        to_markdown(b"%PDF-1.4 broken bytes, no xref", "broken.pdf", PDF_MIME,
                    tenant_id=TENANT)

    assert err.value.code == "parse_failed"
    assert double.calls == [] and objects.objects == {}


def test_a_non_pdf_with_no_text_is_still_parse_failed(store, gateway):
    """The no-text signal must not widen the OCR branch to other formats: there is no
    page to render for a blank Markdown/txt upload."""
    double = gateway()

    with pytest.raises(SourceParseError) as err:
        to_markdown(b"   \n  \n", "empty.md", "text/markdown", tenant_id=TENANT)

    assert err.value.code == "parse_failed"
    assert double.calls == []


# ═══ group C — an undeliverable page image fails loud (TD-0451) ══════════════


def test_a_page_image_the_gateway_cannot_fetch_makes_no_model_call(store, gateway):
    """TD-0451, measured on kind: MinIO presigns ``http://s3.agentops.test/...``,
    which the image guard refuses (https + host allowlist), so
    ``build_openai_image_parts`` dropped the image and the gateway called the model
    TEXT-ONLY — ``tokens_in=242``, ``tokens_out=3000`` of invented "OCR" for a page
    nobody read. The document must fail loud instead, BEFORE any model call.

    RED when the ``can_deliver_image`` pre-check is removed: the call goes out with
    ``images=[<undeliverable url>]`` and the fabricated text is ingested for review.
    """
    double = gateway([OCR_PAGE.format(n=1)])
    objects = store(local=True)

    with pytest.raises(SourceParseError) as err:
        to_markdown(_pdf(["scan"]), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert double.calls == [], "the model was called without the page image"
    # The page image was still written (it is the artefact a human reviews), but the
    # document never became text.
    assert len(objects.objects) == 1


def test_an_oversize_page_image_makes_no_model_call(store, gateway, monkeypatch):
    """The second way the gateway drops an image: over ``AGENTOS_IMAGE_MAX_BYTES``
    the streamed fetch aborts. Same loud outcome, before the call."""
    monkeypatch.setenv("AGENTOS_IMAGE_MAX_BYTES", "128")
    double = gateway([OCR_PAGE.format(n=1)])
    store()

    with pytest.raises(SourceParseError) as err:
        to_markdown(_pdf(["scan"]), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert double.calls == []


def test_a_deliverable_page_image_is_handed_to_the_model_unchanged(store, gateway):
    """No-regress on the delivery itself: an allowlisted https url still goes through
    as ``images=[url]`` (the gateway inlines or passes it through per tier config)."""
    double = gateway([OCR_PAGE.format(n=1)])
    objects = store()

    to_markdown(_pdf(["scan"]), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    key = next(iter(objects.objects))
    assert double.calls[0]["images"] == [
        objects.generate_presigned_url(
            "get_object", Params={"Bucket": _bucket(), "Key": key},
            ExpiresIn=pdf_ocr.OCR_IMAGE_URL_TTL_SECONDS)
    ]


def test_the_delivery_signal_reports_the_guard_verdict():
    """The signal itself (``ai/image_fetch.can_deliver_image``) — pure, no network:
    the SSRF guard's verdict plus the byte cap when the caller knows the size."""
    from services.runtime.ai.image_fetch import can_deliver_image

    assert can_deliver_image("https://s3-sgn10.fptcloud.com/b/k.jpg") is True
    assert can_deliver_image("http://s3-sgn10.fptcloud.com/b/k.jpg") is False   # no https
    assert can_deliver_image("http://s3.agentops.test/b/k.jpg") is False        # kind
    assert can_deliver_image("https://evilfptcloud.com/k.jpg") is False         # look-alike
    assert can_deliver_image("https://10.0.0.5/k.jpg") is False                 # internal
    assert can_deliver_image("https://s3-sgn10.fptcloud.com/b/k.jpg",
                             size_bytes=5) is True
    assert can_deliver_image("https://s3-sgn10.fptcloud.com/b/k.jpg",
                             size_bytes=99 * 1024 * 1024) is False              # byte cap


# ═══ group D — the page cap counts the pages that will be OCR'd (R-5) ═══════


def test_the_cap_counts_the_pages_needing_ocr_not_the_document(store, gateway,
                                                               monkeypatch):
    """A three-page document that fails the whole-document gate with TWO scanned
    pages is two pages of OCR work, so a 2-page cap must not refuse it: the cap bounds
    the model work, and the document's own page count is already capped upstream by
    Part A (``PAGE_LIMIT_EXCEEDED``)."""
    content = _pdf(["text", "scan", "scan"])
    assert _whole_document_gate_fails(content, "mixed.pdf") == 3
    monkeypatch.setenv("AGENTOS_KB_OCR_MAX_PAGES", "2")
    double = gateway([OCR_PAGE.format(n=2), OCR_PAGE.format(n=3)])
    store()

    parsed = to_markdown(content, "mixed.pdf", PDF_MIME, tenant_id=TENANT)

    assert len(double.calls) == 2
    assert parsed.provenance == "ocr" and parsed.page_count == 3
    # Page 1's own text layer was kept, not re-read by the model.
    assert "phu cap an trua" in parsed.markdown


def test_more_pages_to_ocr_than_the_cap_refuses_before_any_model_call(store, gateway,
                                                                      monkeypatch):
    """R-5 unchanged in substance: over the cap ⇒ ``scanned_pdf_too_long``, zero model
    calls, zero page images — a partial OCR is never passed off as a document."""
    monkeypatch.setenv("AGENTOS_KB_OCR_MAX_PAGES", "1")
    double = gateway([OCR_PAGE.format(n=1)])
    objects = store()

    with pytest.raises(SourceParseError) as err:
        to_markdown(_pdf(["scan", "scan"]), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf_too_long"
    assert "2 trang" in str(err.value) and "1 trang" in str(err.value)
    assert double.calls == [] and objects.objects == {}


# ═══ group E — the R-6 quality gate measures the OCR'd pages (R-6) ══════════


def test_the_quality_gate_divides_by_the_ocred_pages_only(store, gateway):
    """Two scanned pages in a three-page document, each returning exactly the per-page
    threshold, is GOOD OCR. Red when the divisor is reverted to the document page
    count: 160 characters would then be compared against 3 × 80 and two perfectly read
    pages would be refused as noise."""
    content = _pdf(["text", "scan", "scan"])
    assert _whole_document_gate_fails(content, "mixed.pdf") == 3
    double = gateway(["b" * MIN_PDF_CHARS_PER_PAGE, "c" * MIN_PDF_CHARS_PER_PAGE])
    store()

    parsed = to_markdown(content, "mixed.pdf", PDF_MIME, tenant_id=TENANT)

    assert len(double.calls) == 2
    assert parsed.provenance == "ocr"
    assert "b" * MIN_PDF_CHARS_PER_PAGE in parsed.markdown


def test_noise_on_the_scanned_pages_still_refuses_the_whole_document(store, gateway):
    """The gate is not relaxed by the kept text layer: pages the model could not read
    are still noise, and noise is never ingested — even when the rest of the document
    carries real text."""
    content = _pdf(["text", "scan", "scan"])
    assert _whole_document_gate_fails(content, "mixed.pdf") == 3
    double = gateway(["x", "y"])
    store()

    with pytest.raises(SourceParseError) as err:
        to_markdown(content, "mixed.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert "OCR" in str(err.value)             # the wording says OCR was tried
    assert len(double.calls) == 2


def test_the_result_reports_how_many_pages_were_ocred(store, gateway):
    """The number the caller's gate divides by, straight off the module (producer ↔
    consumer: ``OcrResult.ocr_page_count`` is what ``_scanned_pdf_source`` reads)."""
    double = gateway([OCR_PAGE.format(n=2)])
    store()

    result = pdf_ocr.ocr_pdf_to_markdown(
        _pdf(["text", "scan", "text"]), filename="mixed.pdf", tenant_id=TENANT,
        page_count=1, pages=(2,), keep_text={1: "Dieu 1. giu nguyen", 3: "Dieu 3. giu"},
        service=double)

    assert (result.page_count, result.ocr_page_count, result.pages_with_text) == (3, 1, 1)
    assert result.characters == len(OCR_PAGE.format(n=2))   # OCR text only
    assert result.markdown.startswith("<!-- page: 1 -->")
    assert "Dieu 1. giu nguyen" in result.markdown and "Dieu 3. giu" in result.markdown
    assert len(double.calls) == 1


# ═══ group F — the recorded pages reach the document row (R-3) ══════════════


#: Enough real body to clear the content gate (``HOLLOW_BODY_MIN_CHARS``), so this
#: document reaches ``ready`` and group F measures the flag, not a held document.
GUIDE_CONTENT = ("## Huong dan dang nhap\n"
                 + ("Nhan vien mo trinh duyet, nhap tai khoan cong ty roi chon dang "
                    "nhap bang tai khoan noi bo theo huong dan cua phong IT. ") * 6)


def _seed_ready_document(conn, content: str = GUIDE_CONTENT) -> int:
    """One committed ``processing`` document — the state ``mark_ready`` runs on."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                    "RETURNING id", (TENANT, "policy"))
        collection_id = int(cur.fetchone()["id"])
        cur.execute(
            "INSERT INTO kb_document (collection_id, title, content, hash, status, "
            "mime_type) VALUES (%s, %s, %s, %s, 'processing', %s) RETURNING id",
            (collection_id, "huong-dan.pdf", content,
             f"h{abs(hash(content)) % 10**12}", PDF_MIME))
        document_id = int(cur.fetchone()["id"])
    conn.commit()
    return document_id


def _flags(conn, document_id: int) -> tuple[str, dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT status, quality_flags FROM kb_document WHERE id = %s",
                    (document_id,))
        row = cur.fetchone()
    return str(row["status"]), dict(row["quality_flags"] or {})


def test_the_recorded_pages_land_on_the_row_without_erasing_the_measurements(pg_conn):
    """The boundary ``ParsedSource.image_pages_unread`` → ``kb_document.quality_flags``.

    ``doc_quality.write_terminal_status`` writes the CONTENT measurements (it reads
    the stored text and knows nothing about the original file);
    ``doc_quality.record_parse_flags`` adds what only the parser saw. BOTH must end up
    on the row, so the merge is asserted rather than trusted — a replace would
    silently drop ``body_chars`` / ``hollow``, the evidence an admin reads to judge a
    document.

    RED when ``record_parse_flags`` is reverted (no key) or written as a replace (the
    content measurements disappear).
    """
    from services.runtime.knowledge.doc_ingest import mark_ready
    from services.runtime.knowledge.doc_quality import (
        IMAGE_PAGES_UNREAD_FLAG,
        record_parse_flags,
    )

    document_id = _seed_ready_document(pg_conn)
    assert mark_ready(pg_conn, document_id) == "ready"
    pg_conn.commit()
    status, measured = _flags(pg_conn, document_id)
    assert status == "ready" and "body_chars" in measured   # pre-condition

    written = record_parse_flags(pg_conn, document_id, image_pages_unread=(2, 4))
    pg_conn.commit()

    status, flags = _flags(pg_conn, document_id)
    assert written == {IMAGE_PAGES_UNREAD_FLAG: [2, 4]}
    assert flags[IMAGE_PAGES_UNREAD_FLAG] == [2, 4]
    # The document stays in service, and the content measurements survived the merge.
    assert status == "ready"
    assert flags["body_chars"] == measured["body_chars"]
    assert flags["hollow"] is False


def test_recording_the_same_pages_twice_changes_nothing(pg_conn):
    """Idempotent, because a re-ingest runs the whole chain again (and the terminal
    writer clears the key first, so a page list that no longer applies cannot linger)."""
    from services.runtime.knowledge.doc_ingest import mark_ready
    from services.runtime.knowledge.doc_quality import (
        IMAGE_PAGES_UNREAD_FLAG,
        record_parse_flags,
    )

    document_id = _seed_ready_document(pg_conn)
    mark_ready(pg_conn, document_id)
    record_parse_flags(pg_conn, document_id, image_pages_unread=(2,))
    record_parse_flags(pg_conn, document_id, image_pages_unread=(2,))
    pg_conn.commit()

    _, flags = _flags(pg_conn, document_id)
    assert flags[IMAGE_PAGES_UNREAD_FLAG] == [2]

    # A re-ingest of a now-clean file: the terminal writer rewrites the flags from the
    # content, so the stale page list is gone rather than kept.
    mark_ready(pg_conn, document_id)
    assert record_parse_flags(pg_conn, document_id, image_pages_unread=()) == {}
    pg_conn.commit()
    _, flags = _flags(pg_conn, document_id)
    assert IMAGE_PAGES_UNREAD_FLAG not in flags


def test_a_document_with_nothing_unread_gets_no_flag(pg_conn):
    """No key at all when there is nothing to report: absence means "nothing unread",
    so an admin screen can treat the key's presence as the signal."""
    from services.runtime.knowledge.doc_ingest import mark_ready
    from services.runtime.knowledge.doc_quality import (
        IMAGE_PAGES_UNREAD_FLAG,
        record_parse_flags,
    )

    document_id = _seed_ready_document(pg_conn)
    mark_ready(pg_conn, document_id)
    assert record_parse_flags(pg_conn, document_id) == {}
    pg_conn.commit()

    status, flags = _flags(pg_conn, document_id)
    assert status == "ready" and IMAGE_PAGES_UNREAD_FLAG not in flags


# ═══ group G — the flag travels through the REAL ingest activity ════════════


@pytest.fixture()
def originals(monkeypatch) -> dict[str, bytes]:
    """In-memory stand-in for the MinIO read of the uploaded original."""
    from services.runtime.activities import _s3

    stored: dict[str, bytes] = {}
    monkeypatch.setattr(_s3, "download_bytes_from_s3", lambda key: stored[key])
    return stored


def test_the_unread_pages_reach_the_document_through_the_real_ingest_activity(originals):
    """The wiring that makes the flag exist at all: ``kb_ingest_document`` →
    ``_record_parse_flags`` → ``kb_document.quality_flags``.

    Driven through the production activity rather than ``to_markdown`` and
    ``record_parse_flags`` side by side, because two green halves with nothing joining
    them is exactly the "every test passes and the admin sees nothing" shape
    rules.md §8.5 exists for.

    RED when the ``_record_parse_flags`` call is removed from the activity.
    """
    import asyncio
    import uuid

    from services.api._kb_db import kb_connection
    from services.api.app import get_store
    from services.runtime.activities import kb_ingest
    from services.runtime.knowledge.doc_quality import IMAGE_PAGES_UNREAD_FLAG

    content = _pdf(["text", "shot", "text", "shot"])
    object_key = f"kb/{TENANT}/{uuid.uuid4().hex[:12]}/huong-dan.pdf"
    originals[object_key] = content
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) "
                "VALUES (%s, NULL, %s) ON CONFLICT "
                "(coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id", (TENANT, "FPTShop"))
            scope_id = int(cur.fetchone()["id"])
        conn.commit()

    result = asyncio.run(kb_ingest.kb_ingest_document({"store": get_store()}, params={
        "tenant_id": TENANT, "object_key": object_key, "filename": "huong-dan.pdf",
        "title": "huong-dan.pdf", "collection_name": "policy",
        "content_type": PDF_MIME, "mime_type": PDF_MIME,
        "scope_ids": [scope_id], "audience": [{"kind": "all"}]}))

    with kb_connection() as conn:
        status, flags = _flags(conn, int(result["document_id"]))

    # IN SERVICE — not `ocr_review` (which the pre-correction rule produced) and not
    # `incomplete` — AND carrying the pages the ingest could not read.
    assert result["status"] == "ready" and status == "ready"
    assert flags[IMAGE_PAGES_UNREAD_FLAG] == [2, 4]
    assert flags["hollow"] is False          # the content gate is unaffected


def _bucket() -> str:
    from services.api.config import get_s3_bucket

    return get_s3_bucket()
