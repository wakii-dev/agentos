"""Factory S2b — an attachment REF (PDF / image chứng từ) → text with page/region anchors →
fields with the 0.95 per-field threshold → a person when unsure (spec R-8, S2a P1 debt).

The gap: OCR existed only in KB ingest; ``ssc.get_ticket.attachments[].ref`` reached the
field step as a ref, so WF-HR-08's "OCR ≥ 0.95" could not be measured on an image. Fix
(generic): ``read_ref`` (document) + definition ``document_text_extract`` reusing the KB path
(``pdf_pages`` per-page text layer, ``pdf_ocr.ocr_pdf_to_markdown`` → ``LLMService`` vision
tier, tenant-scoped page image, deliverability guard), then the EXISTING
``document_ocr_fields`` (extract op: redaction fail-closed, quote grounding, threshold).

Everything outside the unit is a double (no model, no GPU, no network, no MinIO): the vision
gateway (``_GatewayDouble``), the page-image store (``_PageStore``), the extraction model
(``ModelDouble`` — a value only when it is verbatim in the prompt). Files are built in-test
with PyMuPDF; nothing is a real document.
"""
from __future__ import annotations

import asyncio
import base64
from types import SimpleNamespace

import pytest

from services.runtime.operation_errors import OperationError
from services.runtime.operations.base import OpContext
from services.runtime.operations.read_ref import execute
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import seed_worker_pack
from services.tests.test_s1c_data_support import MockMcp, ModelDouble
from services.tests.test_s2b_support import (  # noqa: F401 — fixtures
    draft_workflow, library_db, object_store, outputs, put, run_definition,
)

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

TENANT = "long_chau"
PNG_REF = f"minio://mock/tenants/{TENANT}/mcp/ssc/SSC-MOCK-0001/chung-tu.png"
PDF_REF = f"minio://mock/tenants/{TENANT}/mcp/ssc/SSC-MOCK-0001/don.pdf"
TEXT = ["Don xin nghi viec (mau tong hop, khong phai chung tu that) cua nguoi lao dong.",
        "Ma nhan vien: NV-MOCK-0001. Ngay nghi viec mong muon: 2026-11-15. Ly do: ca nhan."]
#: what the vision tier "reads" off the scanned certificate (synthetic)
OCR_TEXT = ("Giay chung nhan nghi viec huong BHXH (mau). Ma nhan vien: NV-MOCK-0001. "
            "Loai nghi: nghi om. Nghi tu ngay 2026-10-05 den ngay 2026-10-09.")


def _png() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 300))
    pix.set_rect(pix.irect, (210, 210, 210))
    return bytes(pix.tobytes("png"))


def _pdf(text: list[str] | None = TEXT, *, scanned_pages: int = 0) -> bytes:
    doc = pymupdf.open()
    if text:
        doc.new_page().insert_text((72, 740), text, fontsize=10)
    for _ in range(scanned_pages):
        page = doc.new_page()
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 200))
        pix.set_rect(pix.irect, (200, 200, 200))
        page.insert_image(pymupdf.Rect(60, 200, 520, 545), pixmap=pix)
    data = bytes(doc.tobytes())
    doc.close()
    return data


class _GatewayDouble:
    """Stands in for ``LLMService`` (vision) — keyword-only, like the real gateway."""

    def __init__(self, texts: list[str]):
        self.texts, self.calls = texts, []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        text = self.texts[min(len(self.calls), len(self.texts)) - 1]
        return SimpleNamespace(text=text, model="vision-double", provider="openai_compat",
                               usage={"input_tokens": 300, "output_tokens": 60},
                               latency_ms=1.0, cost_usd=0.0)


class _PageStore:
    """The KB page-image write seam. No presign: since 04d69a39 (#1120) OCR hands the model
    the rendered bytes as a data URI, so ``pdf_ocr`` has no presign client to patch."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_object(self, *, Bucket, Key, Body, ContentType=""):
        self.objects[Key] = Body
        return {"ETag": "x"}


@pytest.fixture
def vision(monkeypatch):
    """Self-hosted vision tier + gateway double + page-image store double."""
    from services.runtime.ai import llm_service
    from services.runtime.knowledge import pdf_ocr

    monkeypatch.setenv("LLM_PROVIDER_VISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_VISION", "http://vision.test/v1")
    pages = _PageStore()
    monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: pages)
    state = {"pages": pages}

    def install(texts: list[str]) -> _GatewayDouble:
        double = _GatewayDouble(texts)
        monkeypatch.setattr(llm_service, "LLMService", lambda *a, **k: double)
        state["gateway"] = double
        return double

    state["install"] = install
    return state


def _read(data, **extra):
    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": TENANT, "run_id": "r",
                                              "step_id": "s", **extra})
    return asyncio.run(execute({"content_kind": "document"}, data, ctx)), ctx


# ── text layer first: no model call ──────────────────────────────────────────


def test_a_pdf_with_a_text_layer_is_read_without_any_model_call(object_store, vision):
    gateway = vision["install"](["must not be used"])
    put(object_store, PDF_REF, _pdf())
    doc, _ = _read({"ref": PDF_REF, "mime": "application/pdf"})
    assert gateway.calls == []
    text = doc["text"]
    assert text.startswith("<!-- attachment: 1 -->\n<!-- page: 1 -->\n")
    [anchor] = doc["metadata"]["anchors"]
    assert anchor["source"] == "text_layer" and "NV-MOCK-0001" in text[anchor["start"]:anchor["end"]]
    assert doc["metadata"]["attachments"][0]["ocr_pages"] == []


# ── OCR for pages without text (the KB path, vision tier, doubled) ───────────


def test_a_scanned_image_is_ocrd_through_the_kb_path_with_anchors(object_store, vision):
    gateway = vision["install"]([OCR_TEXT])
    put(object_store, PNG_REF, _png())
    doc, _ = _read([{"ref": PNG_REF, "mime": "image/png"}])
    [call] = gateway.calls
    [key] = vision["pages"].objects  # page image under the tenant's WORKFLOW area (S2b)
    assert key.startswith(f"tenants/{TENANT}/workflow-ocr/r/") and key.endswith("/page-0001.jpg")
    # #1120: the model gets the STORED page's own bytes as a data URI (no presigned url);
    # R-3 (ocr-core-quality): those bytes ARE the attachment's PNG, not a rendered JPEG
    assert vision["pages"].objects[key] == _png()
    page = base64.b64encode(vision["pages"].objects[key]).decode()
    assert call["model_tier"] == "vision"
    assert call["images"] == [f"data:image/png;base64,{page}"]
    [anchor] = doc["metadata"]["anchors"]
    assert anchor["source"] == "ocr" and doc["text"][anchor["start"]:anchor["end"]] == OCR_TEXT
    assert doc["metadata"]["attachments"][0]["ocr_pages"] == [1]


def test_only_the_pages_without_text_are_ocrd_and_page_numbers_stay_aligned(object_store,
                                                                            vision):
    gateway = vision["install"]([OCR_TEXT])
    put(object_store, PDF_REF, _pdf(scanned_pages=1))
    doc, _ = _read(PDF_REF)
    assert len(gateway.calls) == 1
    assert [(a["page"], a["source"]) for a in doc["metadata"]["anchors"]] == [
        (1, "text_layer"), (2, "ocr")]
    assert doc["text"].index("<!-- page: 2 -->") > doc["text"].index("NV-MOCK-0001")


def test_several_attachments_are_read_in_order_one_anchor_per_page(object_store, vision):
    vision["install"]([OCR_TEXT])
    put(object_store, PDF_REF, _pdf())
    put(object_store, PNG_REF, _png())
    frame_like = __import__("pandas").DataFrame([{"ref": PDF_REF, "mime": "application/pdf"},
                                                 {"ref": PNG_REF, "mime": "image/png"}])
    doc, _ = _read(frame_like)  # a records list reaches the op as a frame (interpreter seam)
    assert [(a["attachment"], a["source"]) for a in doc["metadata"]["anchors"]] == [
        (1, "text_layer"), (2, "ocr")]


def test_a_short_ocr_page_is_kept_and_flagged_for_the_person(object_store, vision):
    vision["install"](["Ma NV-MOCK-0001"])
    put(object_store, PNG_REF, _png())
    doc, _ = _read(PNG_REF)
    assert doc["metadata"]["ocr_low_text_pages"] == [{"attachment": 1, "page": 1}]


# ── fail closed ──────────────────────────────────────────────────────────────


def test_ocr_never_runs_on_a_vision_tier_that_is_not_self_hosted(object_store, vision,
                                                                 monkeypatch):
    gateway = vision["install"]([OCR_TEXT])
    monkeypatch.setenv("LLM_PROVIDER_VISION", "anthropic")
    put(object_store, PNG_REF, _png())
    with pytest.raises(OperationError, match="tự host"):
        _read(PNG_REF)
    assert gateway.calls == [] and vision["pages"].objects == {}


def test_ocr_without_a_tenant_is_refused_before_any_page_image_is_written(object_store,
                                                                          vision):
    vision["install"]([OCR_TEXT])
    put(object_store, PNG_REF, _png())
    with pytest.raises(OperationError, match="tenant"):
        _read(PNG_REF, tenant_id="")
    assert vision["pages"].objects == {}


@pytest.mark.parametrize("ref,mime,body,match", [
    (f"minio://mock/tenants/{TENANT}/mcp/a/x.exe", "", b"MZ", "không hỗ trợ"),
    (PNG_REF, "image/png", b"%PDF-1.7 not an image", "không phải png"),
    (PDF_REF, "application/pdf", b"\x89PNG not a pdf", "không phải pdf"),
])
def test_an_unsupported_or_disguised_file_is_refused(object_store, vision, ref, mime, body,
                                                     match):
    put(object_store, ref, body)
    with pytest.raises(OperationError, match=match):
        _read({"ref": ref, "mime": mime})


TXT_REF = f"minio://mock/tenants/{TENANT}/mail/replies/MOCK-REPLY-0001/reply.txt"

def test_a_plain_text_reply_is_read_as_utf8_without_any_model_call(object_store, vision):
    gateway = vision["install"](["must not be used"])
    put(object_store, TXT_REF, "\ufeffDạ em đồng ý xuất dữ liệu (thư mẫu).\n".encode("utf-8"))
    for mime in ("text/plain", "text/plain; charset=utf-8", ""):  # "" ⇒ by the .txt name
        doc, _ = _read({"ref": TXT_REF, "mime": mime})
        assert doc["text"] == ("<!-- attachment: 1 -->\n<!-- page: 1 -->\n"
                               "Dạ em đồng ý xuất dữ liệu (thư mẫu).")
        [att] = doc["metadata"]["attachments"]
        assert (att["media_type"], att["pages"], att["ocr_pages"]) == ("text/plain", 1, [])
    assert gateway.calls == []

@pytest.mark.parametrize("body,match", [
    (b"\xff\xfe not utf-8", "không phải chữ UTF-8"),
    (b"   \n", "không đọc được chữ nào"),
])
def test_a_plain_text_that_is_not_utf8_or_empty_fails_loud(object_store, vision, body, match):
    put(object_store, TXT_REF, body)
    with pytest.raises(OperationError, match=match):
        _read({"ref": TXT_REF, "mime": "text/plain"})

def test_a_plain_text_over_the_ref_cap_is_refused(object_store, vision, monkeypatch):
    from services.runtime.operations import read_ref

    monkeypatch.setattr(read_ref, "MAX_REF_BYTES", 8)
    put(object_store, TXT_REF, b"0123456789 qua gioi han")
    with pytest.raises(OperationError):
        _read({"ref": TXT_REF, "mime": "text/plain"})

def test_too_many_attachments_and_a_bad_shape_are_refused(object_store):
    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": TENANT})
    with pytest.raises(OperationError, match="vượt giới hạn 1"):
        asyncio.run(execute({"content_kind": "document", "max_files": 1},
                            [PDF_REF, PNG_REF], ctx))
    with pytest.raises(OperationError, match="chuỗi tham chiếu"):
        asyncio.run(execute({"content_kind": "document"}, [{"id": 1}], ctx))


def test_a_trial_never_calls_the_model_and_records_the_simulated_ocr(vision):
    gateway = vision["install"]([OCR_TEXT])
    ref = "minio://mock/tenants/trial/mcp/ssc/x/chung-tu.png"
    doc, ctx = _read(ref, trial=True, tenant_id="", _current_op_id="read_text",
                     ref_objects={ref: _png()})
    assert gateway.calls == [] and ctx.extra["_llm_simulated"] == ["read_text"]
    assert doc["metadata"]["anchors"][0]["source"] == "simulated"


# ── exit gate: an SSC attachment → OCR → fields → threshold routing (executor, PG) ──


FIELDS = [{"name": "ma_nv", "type": "string", "instruction": "Mã nhân viên trên chứng từ"},
          {"name": "loai_nghi", "type": "string", "instruction": "Loại nghỉ"},
          {"name": "ngay_nghi", "type": "date", "instruction": "Ngày bắt đầu nghỉ"}]
TICKET = {"fields": {"loai": "BHXH ốm đau"},
          "attachments": [{"ref": PNG_REF, "mime": "image/png"}]}


def _hr08_pack() -> dict:
    """The generated WF-HR-08 reading (s01b → s02a document_text_extract → s02b fields)."""
    return draft_workflow("hr-h6-social-insurance", "wf_hr_08", {
        "s01b_get_ticket": {"params": {"ticket_id": "${ticket_id}"}},
        "s02a_read_text": {"params": {}},
        "s02b_extractor": {"params": {"fields": FIELDS,
                                      "required_fields": ["ma_nv", "loai_nghi", "ngay_nghi"]}},
    }, inputs=[{"name": "ticket_id", "type": "string", "required": True}])


@pytest.fixture
def engine(monkeypatch):
    from services.runtime import activities

    monkeypatch.setitem(activities.REGISTRY, "mcp_call",
                        MockMcp(outputs={"ssc.get_ticket": TICKET}))
    return ModelDouble({"ma_nv": "NV-MOCK-0001", "loai_nghi": "nghi om",
                        "ngay_nghi": "2026-10-05"})


@pytest.mark.parametrize("ocr,route,below", [
    (OCR_TEXT, "auto", []),
    ("Giay chung nhan (mau). Ma nhan vien: NV-MOCK-0001. Loai nghi: nghi om.", "human",
     ["ngay_nghi"]),
])
def test_an_ssc_attachment_goes_ocr_fields_threshold(library_db, object_store, vision, engine,
                                                     tmp_path, monkeypatch, ocr, route, below):
    from services.runtime.ai import llm_service

    put(object_store, PNG_REF, _png())
    gateway = _GatewayDouble([ocr])

    class _Gateway:  # ONE gateway: vision OCR (KB path) + the field tool call (extract op)
        def __init__(self, *_a, **_k):
            pass

        complete = staticmethod(gateway.complete)
        complete_with_tool = staticmethod(lambda *a, **k: engine.complete_with_tool(*a, **k))

    monkeypatch.setattr(llm_service, "LLMService", _Gateway)
    seed_worker_pack(library_db, _hr08_pack(), tenant_id=TENANT)
    run, steps = run_definition(library_db, tmp_path, f"wf_hr_08.{TENANT}",
                                {"ticket_id": "SSC-MOCK-0001"}, TENANT)
    assert run["status"] == "succeeded", run.get("error")
    assert len(gateway.calls) == 1  # one OCR page, the vision tier
    document = outputs(steps["s02a_read_text"])["document"]
    assert document["metadata"]["anchors"][0]["source"] == "ocr"
    extraction = outputs(steps["s02b_extractor"])["extraction"]
    assert extraction["review"]["route"] == route and extraction["review"]["below"] == below
    assert extraction["review"]["min_confidence"] == 0.95
    assert extraction["data"]["ma_nv"] == "NV-MOCK-0001"
