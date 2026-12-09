"""OCR of an image attachment goes straight to the page call; every page call carries the
vision budget; a page that hit ``max_tokens`` is retried once with the retry budget
(spec ocr-core-quality R-3, R-2, R-4; T-3).

Each group is RED when its change is reverted:

1. R-3 — an image is read from the ``normalize_image`` bytes: 0 PyMuPDF opens / renders,
   the bytes stored and the bytes sent are those bytes, 1 page, same envelope shape and
   the same gate / key / audit as a PDF page; a scanned PDF still renders.
2. R-2 — the page call carries ``image_tokens`` chosen from the image's pixel size.
3. R-4 — a read at the cap ⇒ exactly ONE retry with ``kb.ocr.image_tokens_retry``; on the
   wire (real ``LLMService`` → openai_compat body) that is 2 POSTs, the 2nd with the budget.

Doubles: object store, gateway (or the HTTP client under the real gateway). Images are
synthetic (Pillow), no PII.
"""
from __future__ import annotations

import base64
import hashlib
import io
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from PIL import Image, features

from services.runtime import object_refs, workflow_ocr
from services.runtime.ai import image_budget
from services.runtime.knowledge import pdf_ocr
from services.runtime.knowledge.ocr_degenerate import OCR_RETRY_HINT
from services.runtime.operations import _ref_document as rd
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

TENANT = "long_chau"
OCR_TEXT = ("Chi tiet don hang (mau tong hop). So don: MOCK-0001. Tong cong: 184,000 d. "
            "Hinh thuc thanh toan: chuyen khoan.")
BUDGET = image_budget.ImageBudget(image_tokens=140, image_tokens_dense=560,
                                  dense_min_megapixels=0.01, image_tokens_retry=1120)


def _image(fmt: str, size: tuple[int, int] = (200, 100)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(out, format=fmt)
    return out.getvalue()


def _scanned_pdf() -> bytes:
    """One page, no text layer, one picture (what ``thin_text_pages`` sends to OCR)."""
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_image(pymupdf.Rect(10, 10, 290, 190), stream=_image("PNG"))
    data = bytes(doc.tobytes())
    doc.close()
    return data


class _Gateway:
    """``LLMService`` double: canned ``(text, output_tokens)`` per call, records kwargs."""

    def __init__(self, reads: list[tuple[str, int]]) -> None:
        self.reads, self.calls = reads, []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        text, out = self.reads[min(len(self.calls), len(self.reads)) - 1]
        return SimpleNamespace(text=text, usage={"input_tokens": 100, "output_tokens": out})


class _Store:
    """Page-image store (``pdf_ocr._s3_client``) + the run store's ``audit``."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.audits: list[dict] = []

    def put_object(self, *, Bucket, Key, Body, ContentType=""):
        self.objects[Key] = (Body, ContentType)
        return {"ETag": "x"}

    def audit(self, **kwargs):
        self.audits.append(kwargs)


@pytest.fixture
def env(monkeypatch):
    """Self-hosted vision tier, gateway + store doubles, spies on every PDF/render door."""
    from services.runtime.ai import llm_service

    monkeypatch.setenv("LLM_PROVIDER_VISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_VISION", "http://vision.test/v1")
    monkeypatch.setattr(image_budget, "load_budget", lambda store=None: BUDGET)
    store = _Store()
    monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: store)
    gateway = _Gateway([(OCR_TEXT, 60)])
    monkeypatch.setattr(llm_service, "LLMService", lambda *a, **k: gateway)
    spied = {"pymupdf.open": 0, "render": 0}
    real_open, real_render = pymupdf.open, pdf_ocr._render_page_jpeg

    def _open(*a, **k):
        spied["pymupdf.open"] += 1
        return real_open(*a, **k)

    def _render(*a, **k):
        spied["render"] += 1
        return real_render(*a, **k)

    monkeypatch.setattr(pymupdf, "open", _open)
    monkeypatch.setattr(pdf_ocr, "_render_page_jpeg", _render)

    def read(body: bytes, name: str, mime: str, **extra):
        monkeypatch.setattr(object_refs, "read_ref_bytes", lambda *_a, **_k: body)
        ctx = OpContext(expr=ExprEngine(), extra={"run_id": "r", "tenant_id": TENANT,
                                                  "store": store, **extra})
        return rd.read_document([{"ref": f"minio://b/k/{name}", "mime": mime}], {}, ctx), ctx

    return SimpleNamespace(read=read, store=store, gateway=gateway, spied=spied)


def _sent_bytes(call: dict) -> tuple[str, bytes]:
    [url] = call["images"]
    head, payload = url.split(",", 1)
    return head, base64.b64decode(payload)


# ── 1. R-3: an image goes straight to OCR ────────────────────────────────────


_FORMATS = [("PNG", "anh.png", "image/png", "image/png"),
            ("JPEG", "anh.jpg", "image/jpeg", "image/jpeg"),
            pytest.param("WEBP", "anh.png", "image/png", "image/png",
                         marks=pytest.mark.skipif(not features.check("webp"),
                                                  reason="Pillow built without webp"))]


@pytest.mark.parametrize(("fmt", "name", "mime", "sent_type"), _FORMATS)
def test_an_image_is_ocrd_from_its_own_bytes_without_any_pdf(env, fmt, name, mime, sent_type):
    body = _image(fmt)
    normalized, real = rd.normalize_image(body, mime.split("/")[1])

    doc, _ = env.read(body, name, mime)

    assert env.spied == {"pymupdf.open": 0, "render": 0}      # no PDF wrapper, no render
    [call] = env.gateway.calls
    head, sent = _sent_bytes(call)
    assert sent == normalized and head == f"data:{sent_type};base64"
    digest = hashlib.sha256(normalized).hexdigest()[:pdf_ocr.OCR_HASH_LEN]
    key = workflow_ocr.page_key(TENANT, "r", digest, 1)
    assert env.store.objects == {key: (normalized, sent_type)}  # stored = sent = normalized
    [attachment] = doc["metadata"]["attachments"]
    assert attachment == {"index": 1, "filename": name, "media_type": real, "pages": 1,
                          "sha256": hashlib.sha256(body).hexdigest(), "ocr_pages": [1]}
    [anchor] = doc["metadata"]["anchors"]
    assert (anchor["page"], anchor["source"]) == (1, "ocr")
    assert doc["text"][anchor["start"]:anchor["end"]] == OCR_TEXT
    assert doc["text"].startswith("<!-- attachment: 1 -->\n<!-- page: 1 -->\n")
    assert [a["payload"] for a in env.store.audits] == [{"action": "ocr", "pages": 1}]
    assert env.store.audits[0]["event_type"] == workflow_ocr.AUDIT_EVENT


def test_a_scanned_pdf_still_goes_through_the_render(env):
    doc, _ = env.read(_scanned_pdf(), "scan.pdf", "application/pdf")

    assert env.spied["render"] == 1
    [call] = env.gateway.calls
    head, sent = _sent_bytes(call)
    assert head == "data:image/jpeg;base64" and sent.startswith(b"\xff\xd8")
    [anchor] = doc["metadata"]["anchors"]
    assert (anchor["page"], anchor["source"]) == (1, "ocr")
    assert doc["metadata"]["attachments"][0]["ocr_pages"] == [1]


def test_an_image_obeys_the_self_hosted_gate_before_anything_is_written(env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_VISION", "anthropic")
    with pytest.raises(rd.OperationError, match="vision_not_self_hosted"):
        env.read(_image("PNG"), "anh.png", "image/png")
    assert env.gateway.calls == [] and env.store.objects == {}


def test_an_undeliverable_image_is_the_service_code_with_no_model_call(env, monkeypatch):
    from services.runtime.ai import image_fetch

    monkeypatch.setattr(image_fetch, "can_deliver_image", lambda *_a, **_k: False)
    with pytest.raises(rd.OperationError,
                       match=rf"\[{rd.OCR_SERVICE_FAILED}:image_undelivered\]"):
        env.read(_image("PNG"), "anh.png", "image/png")
    assert env.gateway.calls == []


def test_a_trial_image_is_simulated_without_a_model_call(env):
    doc, ctx = env.read(_image("PNG"), "anh.png", "image/png", trial=True,
                        _current_op_id="read_text")
    assert env.gateway.calls == [] and env.store.objects == {}
    assert ctx.extra["_llm_simulated"] == ["read_text"]
    assert doc["metadata"]["anchors"][0]["source"] == "simulated"


def test_the_image_entry_point_refuses_a_type_it_cannot_send_as_is():
    with pytest.raises(ValueError, match="media_type"):
        pdf_ocr.ocr_image_to_markdown(b"RIFF", media_type="image/webp", filename="a",
                                      tenant_id=TENANT, service=_Gateway([("", 1)]))


# ── 2. R-2: the budget follows the pixel size ────────────────────────────────


@pytest.mark.parametrize(("size", "budget"), [((200, 100), 560), ((50, 40), 140)])
def test_the_image_page_call_carries_the_budget_of_its_pixels(env, size, budget):
    env.read(_image("PNG", size), "anh.png", "image/png")    # 0.02 MP dense / 0.002 MP not

    [call] = env.gateway.calls
    assert call["image_tokens"] == budget


def test_the_pdf_page_call_carries_the_budget_of_the_rendered_page(env):
    env.read(_scanned_pdf(), "scan.pdf", "application/pdf")  # rendered page > 0.01 MP

    [call] = env.gateway.calls
    assert call["image_tokens"] == BUDGET.image_tokens_dense


def test_unknown_pixels_get_the_regular_budget():
    from services.runtime.knowledge import ocr_page

    assert ocr_page.pixel_size(b"not an image") is None
    assert ocr_page.pixel_size(_image("PNG", (30, 20))) == (30, 20)
    assert image_budget.choose_image_tokens(None, BUDGET) == BUDGET.image_tokens


# ── 3. R-4: a read at the cap gets exactly one retry with the retry budget ───


CAP = pdf_ocr.OCR_MAX_TOKENS_PER_PAGE
_PNG_URL = "data:image/png;base64," + base64.b64encode(_image("PNG", (50, 40))).decode()


def _page(gateway, monkeypatch) -> tuple[str, int]:
    monkeypatch.setattr(image_budget, "load_budget", lambda store=None: BUDGET)
    return pdf_ocr._ocr_page(gateway, _PNG_URL, page_no=1, total=1, tenant_id=TENANT,
                             image_size=(50, 40))


def test_a_read_at_the_cap_is_retried_once_with_the_retry_budget(monkeypatch):
    gateway = _Gateway([(OCR_TEXT + " Tong", CAP), (OCR_TEXT, 500)])

    text, tokens = _page(gateway, monkeypatch)

    assert [c["image_tokens"] for c in gateway.calls] == [140, 1120]
    assert gateway.calls[1]["user_prompt"].endswith(OCR_RETRY_HINT)
    assert text == OCR_TEXT and tokens == (100 + CAP) + (100 + 500)


def test_still_at_the_cap_without_a_loop_keeps_the_longer_read_whole(monkeypatch):
    longer = OCR_TEXT + " Ghi chu: giao hang buoi sang."
    gateway = _Gateway([(OCR_TEXT, CAP), (longer, CAP)])

    text, _ = _page(gateway, monkeypatch)

    assert len(gateway.calls) == 2                      # one retry, never more
    assert text == longer                               # nothing that does not repeat is cut


def test_a_read_below_the_cap_costs_one_call(monkeypatch):
    gateway = _Gateway([(OCR_TEXT, CAP - 1)])

    _page(gateway, monkeypatch)

    assert len(gateway.calls) == 1


def test_a_loop_below_the_cap_retries_with_the_read_budget(monkeypatch):
    loop = "| Ma don | 1 |\n" + "[khong doc duoc]\n" * 300
    gateway = _Gateway([(loop, 900), (OCR_TEXT, 200)])

    text, _ = _page(gateway, monkeypatch)

    assert [c["image_tokens"] for c in gateway.calls] == [140, 140]
    assert text == OCR_TEXT


def test_on_the_wire_a_cap_hit_page_is_two_posts_the_second_with_the_retry_budget(monkeypatch):
    """Real ``LLMService`` → openai_compat body: the gateway is where the budget lands."""
    from services.runtime.ai import llm_openai_compat as oai
    from services.runtime.ai import llm_service as mod

    sent: list[dict] = []
    answers = [(OCR_TEXT + " Tong", CAP), (OCR_TEXT, 500)]

    class _Client:
        def __init__(self, *a, **k) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a) -> bool:
            return False

        def post(self, url, json=None, headers=None):  # noqa: A002 — httpx's own name
            sent.append(json)
            text, out = answers[len(sent) - 1]
            body = {"choices": [{"message": {"content": text}, "finish_reason": "length"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": out}}
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    monkeypatch.setattr(oai.httpx, "Client", _Client)
    cfg = {"model": "m", "provider": mod._LLM_PROVIDER_OPENAI_COMPAT,
           "base_url": "http://vllm.test/v1"}
    monkeypatch.setattr(mod, "_resolve_tier_config", lambda *a, **k: ("vision", dict(cfg)))
    monkeypatch.setattr(mod, "_check_opt_in_route", lambda *a, **k: None)
    monkeypatch.setattr(mod, "llm_slot", lambda *_: nullcontext())
    monkeypatch.setattr(mod.LLMService, "_audit", lambda self, **k: None)

    text, _ = _page(mod.LLMService(api_key="test-key"), monkeypatch)

    assert len(sent) == 2
    assert [b["mm_processor_kwargs"]["max_soft_tokens"] for b in sent] == [140, 1120]
    assert text == OCR_TEXT
