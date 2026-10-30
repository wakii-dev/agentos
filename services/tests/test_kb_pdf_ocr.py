"""OCR for scanned PDFs at KB ingest (spec kb-ocr-scanned-pdf §Verification 1-4, 7).

Groups covered here (each one is RED when its guard is removed):

1. a PDF that HAS a text layer never reaches OCR (0 gateway calls)             — R-1
2. scan detected ⇒ one vision call PER PAGE, merged in page order               — R-2/R-4
3. more pages than the cap ⇒ ``scanned_pdf_too_long`` and NOT ONE model call    — R-5
4. OCR returns junk ⇒ still ``scanned_pdf`` (noise is never ingested)           — R-6
7. ``AGENTOS_KB_OCR_ENABLED=false`` ⇒ byte-identical to the pre-OCR behaviour  — R-1

Everything outside the unit under test is a double: the gateway (no model, no GPU,
no network) and the object store. The PDFs are generated in-process by reportlab —
a few characters per page, which is exactly how a real scan parses (a *completely*
text-less PDF is refused earlier, as ``parse_failed``, by the Part A materializer).
"""
from __future__ import annotations

import io
from types import SimpleNamespace

import pytest

from services.runtime.knowledge import pdf_ocr
from services.runtime.knowledge.source_parse import (
    MIN_PDF_CHARS_PER_PAGE,
    SourceParseError,
    to_markdown,
)

pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency (requirements.txt)")
reportlab = pytest.importorskip("reportlab", reason="reportlab is a pinned dependency")

TENANT = "fptshop"
PDF_MIME = "application/pdf"
#: One page of plausible OCR output — comfortably above the per-page threshold so a
#: multi-page document passes the R-6 gate on content, not on luck.
PAGE_TEXT = (
    "## Điều {n}. Thời hạn hợp đồng\n"
    "Hợp đồng lao động xác định thời hạn áp dụng cho nhân viên thử việc đạt yêu cầu, "
    "thời hạn 12 tháng kể từ ngày ký tại trang {n}."
)
#: The EXACT refusal the code produced before OCR existed (group 7 pins it verbatim:
#: the kill-switch must change nothing a caller can observe).
LEGACY_SCAN_MESSAGE = (
    "Tệp scan.pdf có vẻ là bản scan (ảnh chụp, gần như không có chữ: "
    "{chars} ký tự / {pages} trang). Hãy tải bản PDF có chữ (xuất từ Word) "
    "hoặc bản Word gốc."
)


# ── Fixtures: PDFs + doubles ─────────────────────────────────────────────────


def _pdf(page_texts: list[str]) -> bytes:
    """A real PDF with one page per entry in ``page_texts``."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    doc = canvas.Canvas(buf, pagesize=A4)
    for text in page_texts:
        doc.drawString(72, 760, text)
        doc.showPage()
    doc.save()
    return buf.getvalue()


def _scanned_pdf(pages: int = 3) -> bytes:
    """A scan-shaped PDF: real pages, a stray character or two of text each."""
    return _pdf([str(i + 1) for i in range(pages)])


def _text_pdf(pages: int = 2) -> bytes:
    """A PDF with a genuine text layer (well above MIN_PDF_CHARS_PER_PAGE)."""
    line = ("Dieu 1. Nhan vien duoc huong phu cap an trua 30.000 dong "
            "moi ngay lam viec thuc te theo quy dinh.")
    return _pdf([line] * pages)


class _GatewayDouble:
    """Stands in for ``LLMService``: records calls, returns canned page text.

    ``complete`` accepts keyword arguments ONLY — same as the real gateway — so a
    caller that drifted to positional args would fail here, not in production.
    """

    def __init__(self, texts: list[str] | None = None, *, error: Exception | None = None):
        self.texts = texts
        self.error = error
        self.calls: list[dict] = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        index = len(self.calls) - 1
        text = self.texts[index] if self.texts and index < len(self.texts) else ""
        return SimpleNamespace(
            text=text, model="vision-double",
            usage={"input_tokens": 320, "output_tokens": 670},
            latency_ms=1.0, cost_usd=0.0, provider="openai_compat",
        )


class _ObjectStoreDouble:
    """Stands in for the shared S3 gateway (write only — OCR no longer presigns, #1120)."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.content_types: dict[str, str] = {}
        self.signed: list[str] = []  # stays empty: a presign call would fail the test

    # boto3 spells these PascalCase; keep the double's contract identical.
    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str = ""):
        self.objects[Key] = Body
        self.content_types[Key] = ContentType
        return {"ETag": "x"}

    def generate_presigned_url(self, operation: str, *, Params: dict, ExpiresIn: int):
        key = Params["Key"]
        self.signed.append(key)
        return f"https://s3-sgn10.fptcloud.com/{Params['Bucket']}/{key}?op={operation}&ttl={ExpiresIn}"


@pytest.fixture
def store(monkeypatch) -> _ObjectStoreDouble:
    """The S3 write seam bound to an in-memory double (OCR has no presign seam, #1120)."""
    double = _ObjectStoreDouble()
    monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: double)
    return double


@pytest.fixture
def gateway(monkeypatch):
    """Install a gateway double as the DEFAULT service (nothing may reach a model).

    Patches the class ``LLMService`` resolves to inside ``pdf_ocr``, so a call that
    forgot to thread the injected service still cannot hit the network.
    """
    def _install(double: _GatewayDouble) -> _GatewayDouble:
        from services.runtime.ai import llm_service

        monkeypatch.setattr(llm_service, "LLMService", lambda *a, **k: double)
        return double

    return _install


# ── Group 1: the text path is untouched (R-1) ────────────────────────────────


def test_pdf_with_text_layer_never_calls_ocr(store, gateway):
    """A PDF that parses into real text must not go anywhere near the vision tier."""
    double = gateway(_GatewayDouble(["should never be used"]))

    parsed = to_markdown(_text_pdf(2), "quydinh.pdf", PDF_MIME, tenant_id=TENANT)

    assert double.calls == []            # no model call
    assert store.objects == {}           # no page image written
    assert parsed.provenance is None     # text layer, not OCR
    assert parsed.format_id == "pdf" and parsed.page_count == 2
    assert "phu cap an trua" in parsed.markdown


# ── Group 2: scan detected ⇒ OCR through the canonical gateway (R-2/R-4) ─────


def test_scanned_pdf_is_ocred_page_by_page_in_order(store, gateway):
    """Three scanned pages ⇒ three vision calls, merged in page order.

    Also traces ONE value across the whole boundary chain: the page image rendered
    by PyMuPDF → the stored object → the data URI → the ``images=[…]`` argument
    the gateway received (spec §8.5 "trace 1 giá trị đi xuyên boundary").
    """
    double = gateway(_GatewayDouble([PAGE_TEXT.format(n=n) for n in (1, 2, 3)]))

    parsed = to_markdown(_scanned_pdf(3), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    # one call per page, all on the vision tier, all attributed to kb.ocr
    assert len(double.calls) == 3
    assert {c["feature"] for c in double.calls} == {"kb.ocr"}
    assert {c["model_tier"] for c in double.calls} == {"vision"}
    assert {c["temperature"] for c in double.calls} == {0}
    assert all(c["max_tokens"] <= 3000 for c in double.calls)        # R-5 token cap
    assert all(c["timeout"] > 0 for c in double.calls)               # R-5 timeout
    assert all(c["metadata"]["tenant_id"] == TENANT for c in double.calls)

    # R-4: page images under the document's OWN tenant prefix, JPEG, page-ordered
    keys = list(store.objects)
    assert len(keys) == 3
    assert all(k.startswith(f"kb/{TENANT}/") and "/ocr/page-" in k for k in keys)
    assert [k.rsplit("/", 1)[1] for k in keys] == [
        "page-0001.jpg", "page-0002.jpg", "page-0003.jpg"]
    assert all(store.objects[k][:3] == b"\xff\xd8\xff" for k in keys)  # real JPEG
    assert set(store.content_types.values()) == {"image/jpeg"}

    # #1120: page N reaches the model as the data URI of the very bytes stored for page N
    # — never a presigned url the VL server / worker would fetch back over the public host
    import base64
    for call, key in zip(double.calls, keys):
        expected = "data:image/jpeg;base64," + base64.b64encode(store.objects[key]).decode()
        assert call["images"] == [expected]
    assert store.signed == []

    # merged document: page markers in order, text in order, provenance recorded
    assert parsed.provenance == "ocr"
    assert parsed.page_count == 3
    assert parsed.page_markers == (1, 2, 3)
    assert parsed.markdown.index("trang 1") < parsed.markdown.index("trang 2") \
        < parsed.markdown.index("trang 3")
    assert parsed.markdown.startswith("<!-- page: 1 -->")


def test_ocr_without_tenant_keeps_the_scan_refusal(store, gateway):
    """Fail-closed (R-4): no tenant ⇒ no page-image prefix ⇒ no OCR, no objects."""
    double = gateway(_GatewayDouble([PAGE_TEXT.format(n=1)]))

    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(1), "scan.pdf", PDF_MIME)

    assert err.value.code == "scanned_pdf"
    assert double.calls == [] and store.objects == {}


def test_model_failure_fails_the_whole_document_not_one_page(store, gateway):
    """A page the model could not read must never leave a hole in the document."""
    double = gateway(_GatewayDouble(error=RuntimeError("vLLM 503")))

    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(3), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"       # the pre-existing refusal, not partial text
    assert len(double.calls) == 1                # stopped at the first failure


# ── Group 3: page cap is fail-loud and PRE-model (R-5) ──────────────────────


def test_page_cap_refuses_before_any_model_call(store, gateway, monkeypatch):
    """Over the cap ⇒ ``scanned_pdf_too_long``, zero model calls, zero objects.

    The cap is driven from config (a 2-page cap against a 3-page scan keeps the
    test fast); the shipped default of 30 pages is pinned separately below.
    """
    monkeypatch.setenv("AGENTOS_KB_OCR_MAX_PAGES", "2")
    double = gateway(_GatewayDouble([PAGE_TEXT.format(n=1)]))

    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(3), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf_too_long"
    assert "3 trang" in str(err.value) and "2 trang" in str(err.value)
    assert double.calls == []     # R-5: NOT a partial OCR
    assert store.objects == {}


def test_default_page_cap_is_thirty():
    """The shipped cap (spec §Design) — a deploy may lower it, nobody may lose it."""
    from services.api.config_tunables import kb_ocr_max_pages

    assert kb_ocr_max_pages() == 30


def test_page_cap_is_rechecked_against_the_real_page_count(store, gateway, monkeypatch):
    """The cap holds even when the caller's page count is wrong/absent.

    ``to_markdown`` passes pypdf's count; this calls the module directly with
    ``page_count=None`` so only PyMuPDF's own count can stop it.
    """
    monkeypatch.setenv("AGENTOS_KB_OCR_MAX_PAGES", "2")
    double = gateway(_GatewayDouble([PAGE_TEXT.format(n=1)]))

    with pytest.raises(pdf_ocr.OcrPageCapExceeded) as err:
        pdf_ocr.ocr_pdf_to_markdown(
            _scanned_pdf(3), filename="scan.pdf", tenant_id=TENANT, page_count=None)

    assert (err.value.page_count, err.value.cap) == (3, 2)
    assert double.calls == [] and store.objects == {}


# ── Group 4: quality gate (R-6) ─────────────────────────────────────────────


def test_ocr_junk_is_refused_not_ingested(store, gateway):
    """OCR that returns noise keeps ``scanned_pdf`` — the model DID run, the gate refused."""
    double = gateway(_GatewayDouble(["x", "y", "z"]))

    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(3), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert "OCR" in str(err.value)           # wording says OCR was tried
    assert len(double.calls) == 3            # the gate refused AFTER OCR, not instead of it


def test_ocr_empty_output_is_refused(store, gateway):
    """Every page empty (e.g. every image skipped upstream) ⇒ refusal, no chunks."""
    double = gateway(_GatewayDouble(["", "", ""]))

    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(3), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert len(double.calls) == 3


def test_quality_gate_uses_the_text_threshold_not_the_page_markers(store, gateway):
    """The threshold counts OCR TEXT only — markup this code adds cannot satisfy it."""
    pages = 3
    # Just under the threshold on text, but the merged markdown (text + 3 markers) is
    # longer than the threshold — a gate measuring the merged string would pass it.
    per_page = "a" * (MIN_PDF_CHARS_PER_PAGE - 1)
    double = gateway(_GatewayDouble([per_page] * pages))

    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(pages), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert len(double.calls) == pages


def test_quality_gate_admits_text_at_the_threshold(store, gateway):
    """Exactly ``MIN_PDF_CHARS_PER_PAGE`` per page is enough (no off-by-one refusal)."""
    pages = 3
    double = gateway(_GatewayDouble(["b" * MIN_PDF_CHARS_PER_PAGE] * pages))

    parsed = to_markdown(_scanned_pdf(pages), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert parsed.provenance == "ocr"
    assert len(double.calls) == pages


# ── Group 7: kill-switch is byte-identical to the pre-OCR behaviour (R-1) ────


def test_kill_switch_restores_the_exact_previous_behaviour(store, gateway, monkeypatch):
    """``AGENTOS_KB_OCR_ENABLED=false`` ⇒ same code AND same message as before OCR."""
    monkeypatch.setenv("AGENTOS_KB_OCR_ENABLED", "false")
    double = gateway(_GatewayDouble([PAGE_TEXT.format(n=1)]))

    with pytest.raises(SourceParseError) as err:
        to_markdown(_scanned_pdf(3), "scan.pdf", PDF_MIME, tenant_id=TENANT)

    assert err.value.code == "scanned_pdf"
    assert str(err.value) == LEGACY_SCAN_MESSAGE.format(chars=7, pages=3)
    assert double.calls == []
    assert store.objects == {}


def test_kill_switch_leaves_the_text_path_alone(store, gateway, monkeypatch):
    """With OCR off a text PDF still ingests exactly as before."""
    monkeypatch.setenv("AGENTOS_KB_OCR_ENABLED", "false")
    double = gateway(_GatewayDouble())

    parsed = to_markdown(_text_pdf(2), "quydinh.pdf", PDF_MIME, tenant_id=TENANT)

    assert (parsed.provenance, parsed.page_count) == (None, 2)
    assert double.calls == []


def test_kill_switch_accepts_only_explicit_truthy_values(monkeypatch):
    """Default ON; ``false``/``0``/junk ⇒ OFF (a typo must not silently spend GPU)."""
    from services.api.config_tunables import kb_ocr_enabled

    monkeypatch.delenv("AGENTOS_KB_OCR_ENABLED", raising=False)
    assert kb_ocr_enabled() is True
    for raw, expected in (("true", True), ("1", True), ("TRUE", True), (" true ", True),
                          ("false", False), ("0", False), ("", False), ("yes", False)):
        monkeypatch.setenv("AGENTOS_KB_OCR_ENABLED", raw)
        assert kb_ocr_enabled() is expected, raw


# ── Object key shape (R-4 tenant prefix) ────────────────────────────────────


def test_page_object_key_is_tenant_scoped_and_validated():
    from services.runtime.knowledge.object_keys import ObjectKeyError, validate_kb_object_key

    key = pdf_ocr.page_object_key(TENANT, "a" * 32, 7)
    assert key == f"kb/{TENANT}/{'a' * 32}/ocr/page-0007.jpg"
    assert validate_kb_object_key(key, TENANT) == key          # belongs to the tenant
    with pytest.raises(ObjectKeyError):
        validate_kb_object_key(key, "long_chau")               # and to NO other one
    with pytest.raises(ObjectKeyError):
        pdf_ocr.page_object_key("", "a" * 32, 1)               # fail-closed, no tenant
    with pytest.raises(ObjectKeyError):
        pdf_ocr.page_object_key("../etc", "a" * 32, 1)         # traversal refused


def _bucket() -> str:
    from services.api.config import get_s3_bucket

    return get_s3_bucket()


# ── Group 8: deterministic sanitiser (real-scan regression, 2026-10-15) ──────
# Measured on the real 8-page scan "Quy định về hợp đồng sử dụng nhân lực": the
# signature stamp on page 8 came back as a markdown image pointing at a foreign
# host that is nowhere in the document, and page 4 carried a 130-char run of
# padding spaces. Both must be removed by code, for every model.

def test_sanitizer_drops_fabricated_image_embed_keeps_alt_text():
    from services.runtime.knowledge.pdf_ocr import sanitize_ocr_markdown

    raw = ("| GIÁM ĐỐC |\n| :---: |\n"
           "| ![con dấu](https://files.catbox.moe/6v7m9p.png) |\n"
           "| **NGUYỄN BẠCH ĐIỆP** |")
    text, dropped = sanitize_ocr_markdown(raw)
    assert dropped == 1
    assert "catbox" not in text and "](" not in text
    assert "[con dấu]" in text
    assert "NGUYỄN BẠCH ĐIỆP" in text


def test_sanitizer_keeps_plain_urls_printed_in_the_document():
    from services.runtime.knowledge.pdf_ocr import sanitize_ocr_markdown

    raw = "Bước 1: tạo ticket trên https://ssc.fptshop.com.vn/ rồi chọn Gửi yêu cầu."
    text, dropped = sanitize_ocr_markdown(raw)
    assert dropped == 0
    assert "https://ssc.fptshop.com.vn/" in text


def test_sanitizer_collapses_padding_runs():
    from services.runtime.knowledge.pdf_ocr import sanitize_ocr_markdown

    text, _ = sanitize_ocr_markdown("Điều 9. Hiệu lực" + " " * 130 + "4/8")
    assert text == "Điều 9. Hiệu lực 4/8"


def test_ocr_page_output_is_sanitized_before_it_reaches_the_document():
    """End of the per-page path: what the gateway returns is NOT what is stored."""
    from types import SimpleNamespace

    from services.runtime.knowledge import pdf_ocr

    class _Gw:
        def complete(self, **_kw):
            return SimpleNamespace(
                text="Chữ ký ![dấu](https://evil.example/x.png)",
                usage={"input_tokens": 1, "output_tokens": 1})

    text, _ = pdf_ocr._ocr_page(_Gw(), "https://s3-sgn10.fptcloud.com/k.jpg",
                                page_no=1, total=1, tenant_id="t")
    assert "evil.example" not in text
    assert text == "Chữ ký [dấu]"
