"""OCR is framed by its real input kind (spec ocr-core-quality, #2896, harness: Context).

The kind comes from the deterministic entry point: ``ocr_pdf_to_markdown`` ⇒
``document_page`` (the prompt of before, byte-identical); ``ocr_image_to_markdown`` ⇒
``image`` (a screenshot or a photo: every visible string, screen chrome included).

Each test is RED when its piece is reverted:

1. an image attachment is sent the image frame (system + user prompt);
2. a scanned PDF page is sent the old frame, byte-identical (KB PDF OCR does not move);
3. a tiled image: every tile is framed as tile ``ô i/n`` of an image, not a page;
4. the degenerate retry keeps the frame;
5. an unknown kind fails loud before any model call.

Doubles: object store + gateway. Images are synthetic (Pillow), no PII.
"""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest
from PIL import Image

from services.runtime import kb_settings_store as kbs
from services.runtime.ai import image_budget
from services.runtime.knowledge import ocr_page, pdf_ocr
from services.runtime.knowledge.ocr_degenerate import OCR_RETRY_HINT

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

TENANT = "long_chau"
CAP = pdf_ocr.OCR_MAX_TOKENS_PER_PAGE
BUDGET = image_budget.ImageBudget(
    image_tokens=280, image_tokens_dense=1120, dense_min_megapixels=1.0, image_tokens_retry=560
)
TEXT = "Mau tong hop. So: MOCK-0001."

#: The frame of before #2896, pinned literally: a PDF page must still get exactly this.
OLD_SYSTEM = (
    "Bạn là công cụ OCR cho văn bản nội bộ tiếng Việt (quy định, quy trình, hợp đồng).\n"
    "Nhiệm vụ: đọc ảnh một TRANG tài liệu và ghi lại nguyên văn nội dung dưới dạng Markdown.\n"
    "Quy tắc bắt buộc:\n"
    "- Giữ NGUYÊN VĂN chữ, số, ngày, mã hiệu trên ảnh. Không diễn giải, không tóm tắt, "
    "không sửa chính tả, không bổ sung thông tin không có trên ảnh.\n"
    "- Giữ cấu trúc: tiêu đề (CHƯƠNG, Mục, Điều, Khoản) thành dòng riêng; danh sách "
    "thành gạch đầu dòng; bảng thành bảng Markdown đúng số cột.\n"
    "- Không thêm lời bình, không thêm tiêu đề 'Trang N', không mô tả ảnh.\n"
    "- Chữ không đọc được: ghi [không đọc được] tại đúng vị trí đó.\n"
    "- Trang trắng hoặc không có chữ: trả về chuỗi rỗng."
)


def _old_user(i: int, n: int) -> str:
    return (
        f"Đây là ảnh trang {i}/{n} của một văn bản nội bộ. "
        "Ghi lại nguyên văn nội dung trang này dưới dạng Markdown."
    )


def _image(size: tuple[int, int] = (200, 100), fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(out, format=fmt)
    return out.getvalue()


def _scanned_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_image(pymupdf.Rect(10, 10, 290, 190), stream=_image())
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
        return SimpleNamespace(text=text, usage={"input_tokens": 10, "output_tokens": out})


class _Store:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put_object(self, *, Bucket, Key, Body, ContentType=""):
        self.objects[Key] = (Body, ContentType)
        return {"ETag": "x"}


@pytest.fixture
def env(monkeypatch):
    """Budget + layout doubles (``layout`` mutable per test), object-store double.
    Tiles are read one after another (``kb.ocr.tile_parallel`` = 1): the tests read the
    gateway double's calls in CALL order; the parallel read is ``test_ocr_2995_…``."""
    state = SimpleNamespace(layout="off", store=_Store())
    monkeypatch.setattr(image_budget, "load_budget", lambda store=None: BUDGET)
    real_effective = kbs.effective
    pinned = {"kb.ocr.tile_layout": lambda: state.layout, "kb.ocr.tile_parallel": lambda: 1}
    monkeypatch.setattr(
        kbs,
        "effective",
        lambda key, store=None: (
            pinned[key]() if key in pinned else real_effective(key, store)
        ),
    )
    monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: state.store)
    return state


def _read_image(image: bytes, gateway: _Gateway):
    return pdf_ocr.ocr_image_to_markdown(
        image, media_type="image/png", filename="anh.png", tenant_id=TENANT, service=gateway
    )


IMAGE = ocr_page.OCR_FRAMES["image"]


# ── 1. an image attachment is framed as an image ─────────────────────────────


def test_an_image_attachment_is_sent_the_image_frame(env):
    gateway = _Gateway([(TEXT, 40)])

    result = _read_image(_image(), gateway)

    [call] = gateway.calls
    assert call["system_prompt"] == ocr_page.IMAGE_SYSTEM_PROMPT != OLD_SYSTEM
    assert call["user_prompt"] == IMAGE.whole_prompt
    assert "trang" not in call["user_prompt"] and "văn bản nội bộ" not in call["user_prompt"]
    # the screen chrome a page frame let the model skip is named in the image frame
    for must in (
        "thanh trạng thái",
        "thanh tác vụ",
        "URL",
        "phiên bản",
        "logo",
        "không thêm hay bớt khoảng trắng",
        "[không đọc được]",
        "chuỗi rỗng",
        "không sửa chính tả",
        "không mô tả ảnh",
        "bảng Markdown đúng số cột",
    ):
        assert must in call["system_prompt"], must
    # the rest of the gateway call is unchanged
    assert (call["feature"], call["model_tier"], call["temperature"], call["max_tokens"]) == (
        pdf_ocr.OCR_FEATURE,
        "vision",
        0,
        CAP,
    )
    assert call["image_tokens"] == BUDGET.image_tokens
    assert TEXT in result.markdown


# ── 2. a scanned PDF page keeps the old frame, byte-identical ────────────────


def test_a_scanned_pdf_page_keeps_the_old_frame_byte_identical(env):
    gateway = _Gateway([(TEXT, 40)])

    pdf_ocr.ocr_pdf_to_markdown(
        _scanned_pdf(), filename="scan.pdf", tenant_id=TENANT, service=gateway
    )

    [call] = gateway.calls
    assert call["system_prompt"] == OLD_SYSTEM == pdf_ocr.SYSTEM_PROMPT
    assert call["user_prompt"] == _old_user(1, 1)


# ── 3. a tiled image: every tile is "ô i/n" of an image ──────────────────────


def test_every_tile_of_an_image_is_framed_as_a_tile_of_an_image(env):
    env.layout = "grid_3x2"
    gateway = _Gateway([(TEXT, 40)])

    _read_image(_image((1500, 800)), gateway)

    assert len(gateway.calls) == 6
    for i, call in enumerate(gateway.calls, start=1):
        assert call["system_prompt"] == ocr_page.IMAGE_SYSTEM_PROMPT
        assert call["user_prompt"] == IMAGE.tile_prompt.format(i=i, n=6)
        assert f"ô {i}/6" in call["user_prompt"] and "trang" not in call["user_prompt"]
        assert call["image_tokens"] == BUDGET.image_tokens_dense


def test_a_tiled_pdf_page_keeps_the_old_page_prompt_per_tile(env):
    """The document_page frame has no tile wording: tiles of a page read as before."""
    env.layout = "grid_3x2"
    gateway = _Gateway([(TEXT, 40)])

    ocr_page.read_page_image(
        gateway,
        _image((1500, 800)),
        "image/png",
        "data:image/png;base64,AA",
        page_no=1,
        total=1,
        tenant_id=TENANT,
    )

    assert [c["user_prompt"] for c in gateway.calls] == [_old_user(i, 6) for i in range(1, 7)]
    assert {c["system_prompt"] for c in gateway.calls} == {OLD_SYSTEM}


# ── 4. the degenerate retry keeps the frame ──────────────────────────────────


def test_the_retry_of_an_image_read_at_the_cap_keeps_the_image_frame(env):
    gateway = _Gateway([(TEXT + " Tong", CAP), (TEXT, 100)])

    _read_image(_image(), gateway)

    first, retry = gateway.calls
    assert first["system_prompt"] == retry["system_prompt"] == ocr_page.IMAGE_SYSTEM_PROMPT
    assert retry["user_prompt"] == IMAGE.whole_prompt + " " + OCR_RETRY_HINT


# ── 5. an unknown kind fails loud ────────────────────────────────────────────


@pytest.mark.parametrize(
    "call",
    [
        lambda gw: ocr_page.read_page_image(
            gw,
            _image(),
            "image/png",
            "data:image/png;base64,AA",
            page_no=1,
            total=1,
            tenant_id=TENANT,
            source="screenshot",
        ),
        lambda gw: ocr_page._ocr_page(
            gw, "data:image/png;base64,AA", page_no=1, total=1, tenant_id=TENANT, source=""
        ),
        lambda gw: ocr_page._complete_page(
            gw, "data:image/png;base64,AA", page_no=1, total=1, tenant_id=TENANT, source="photo"
        ),
    ],
)
def test_an_unknown_source_raises_before_any_model_call(env, call):
    gateway = _Gateway([(TEXT, 40)])

    with pytest.raises(ValueError, match="OCR source"):
        call(gateway)

    assert gateway.calls == []


def test_the_frame_table_has_exactly_the_two_entry_point_kinds():
    assert ocr_page.OCR_SOURCES == {"document_page", "image"}
    assert ocr_page.OCR_FRAMES["document_page"].system_prompt is ocr_page.SYSTEM_PROMPT
