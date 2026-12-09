"""``read_ref`` (document): the image type comes from the BYTES (#2697, spec
document-image-read R-19, AD-11).

The measured failure (TADS-68137): an attachment named ``.png`` whose bytes were WEBP gave
``[image_bad]``, because the declared mime / extension was trusted, and ``pymupdf`` cannot
open WEBP anyway. The harness reads the real format from the leading bytes (png / jpeg /
webp), turns WEBP into PNG with Pillow in memory, and refuses bytes that are none of the
three, loud, naming the declared type.

Each test is RED when the sniff / WEBP code is removed. Images are built here with Pillow
(synthetic); the OCR is a recorder double of ``pdf_ocr.ocr_image_to_markdown`` that proves
the image handed to it is a PNG / JPEG of the source size (spec ocr-core-quality R-3: the
image goes to OCR as is, no PDF wrapper — the real Pillow conversion runs for a WEBP).
"""
from __future__ import annotations

import hashlib
import io

import pytest
from PIL import Image, features

from services.runtime import object_refs
from services.runtime.operations import _ref_document as rd
from services.runtime.operations import extract
from services.runtime.operations._image_meta import image_size
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

pytestmark = pytest.mark.skipif(not features.check("webp"), reason="Pillow built without webp")

SIZE = (64, 48)
OCR_TEXT = ("Chi tiet don hang (mau tong hop, khong phai chung tu that). So don: MOCK-0001. "
            "Tong cong: 184,000 d. Hinh thuc thanh toan: chuyen khoan.")


def _image(fmt: str, *, mode: str = "RGB", frames: int = 1) -> bytes:
    color = (200, 120, 40) if mode == "RGB" else (200, 120, 40, 128)
    first = Image.new(mode, SIZE, color)
    out = io.BytesIO()
    if frames > 1:
        rest = [Image.new(mode, SIZE, (10 * k, 20, 30)) for k in range(1, frames)]
        first.save(out, format=fmt, save_all=True, append_images=rest)
    else:
        first.save(out, format=fmt)
    return out.getvalue()


class _Ocr:
    """Stands in for ``pdf_ocr.ocr_image_to_markdown`` (object store + vision tier): records
    the image bytes and byte type it gets."""

    def __init__(self) -> None:
        self.images: list[tuple[bytes, str]] = []

    def read(self, image: bytes, *, media_type: str, **_kw):
        from types import SimpleNamespace

        self.images.append((image, media_type))
        return SimpleNamespace(markdown=f"<!-- page: 1 -->\n\n{OCR_TEXT}")

    def assert_one_page_image(self) -> None:
        [(image, media_type)] = self.images
        assert media_type == ("image/jpeg" if image.startswith(b"\xff\xd8") else "image/png")
        assert image.startswith((b"\x89PNG", b"\xff\xd8"))     # png / jpeg bytes, never a PDF
        assert image_size(image) == {"width": SIZE[0], "height": SIZE[1]}


@pytest.fixture
def read(monkeypatch):
    """``read(bytes, filename, mime) -> (envelope, ocr recorder)``."""
    from services.runtime.knowledge import pdf_ocr

    ocr = _Ocr()
    monkeypatch.setattr(pdf_ocr, "ocr_image_to_markdown", ocr.read)
    monkeypatch.setattr(rd, "_require_self_hosted_vision", lambda: None)

    def _read(body: bytes, name: str, mime: str):
        monkeypatch.setattr(object_refs, "read_ref_bytes", lambda *_a, **_k: body)
        ctx = OpContext(expr=ExprEngine(), extra={"run_id": "r", "tenant_id": "t"})
        doc = rd.read_document([{"ref": f"minio://b/k/{name}", "mime": mime}], {}, ctx)
        return doc, ocr

    return _read


# ── the declared type is not trusted ─────────────────────────────────────────


def test_a_webp_named_png_is_read_and_typed_webp(read):
    body = _image("WEBP")

    doc, ocr = read(body, "008-1.png", "image/png")

    assert OCR_TEXT in doc["text"]
    [attachment] = doc["metadata"]["attachments"]
    assert attachment["media_type"] == "image/webp"
    assert attachment["filename"] == "008-1.png"
    assert attachment["sha256"] == hashlib.sha256(body).hexdigest()   # the file, not the PNG
    ocr.assert_one_page_image()


def test_a_jpeg_named_png_is_read_and_typed_jpeg(read):
    doc, ocr = read(_image("JPEG"), "anh.png", "image/png")

    assert OCR_TEXT in doc["text"]
    assert doc["metadata"]["attachments"][0]["media_type"] == "image/jpeg"
    ocr.assert_one_page_image()


def test_a_png_named_jpg_is_read_and_typed_png(read):
    doc, ocr = read(_image("PNG"), "anh.jpg", "image/jpeg")

    assert OCR_TEXT in doc["text"]
    assert doc["metadata"]["attachments"][0]["media_type"] == "image/png"
    ocr.assert_one_page_image()


def test_a_webp_with_its_own_name_and_mime_is_read(read):
    doc, ocr = read(_image("WEBP"), "anh.webp", "image/webp")

    assert OCR_TEXT in doc["text"]
    assert doc["metadata"]["attachments"][0]["media_type"] == "image/webp"
    ocr.assert_one_page_image()


def test_the_webp_extension_alone_is_enough_without_a_mime(read):
    doc, _ocr = read(_image("WEBP"), "anh.webp", "")

    assert doc["metadata"]["attachments"][0]["media_type"] == "image/webp"


def test_a_webp_with_transparency_is_converted(read):
    doc, ocr = read(_image("WEBP", mode="RGBA"), "anh.png", "image/png")

    assert OCR_TEXT in doc["text"]
    ocr.assert_one_page_image()


def test_an_animated_webp_is_read_from_its_first_frame(read):
    doc, ocr = read(_image("WEBP", frames=3), "anh.png", "image/png")

    assert OCR_TEXT in doc["text"]
    ocr.assert_one_page_image()


# ── bytes that are not one of the three images fail loud ─────────────────────


def test_garbage_named_png_is_image_bad_and_names_the_declared_type(read):
    with pytest.raises(OperationError) as err:
        read(b"day khong phai anh, chi la chu", "anh.png", "image/png")

    message = str(err.value)
    assert f"[{rd.IMAGE_BAD}]" in message
    assert "png/jpeg/webp" in message and "không phải png" in message


def test_a_pdf_named_png_is_image_bad_not_silently_read_as_a_pdf(read):
    with pytest.raises(OperationError, match=r"\[image_bad\].*không phải png"):
        read(b"%PDF-1.7 not an image", "anh.png", "image/png")


def test_a_riff_file_that_is_not_webp_is_image_bad(read):
    wave = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 16

    with pytest.raises(OperationError, match=r"\[image_bad\].*không phải webp"):
        read(wave, "anh.webp", "image/webp")


def test_a_truncated_webp_is_image_bad_from_the_conversion(read):
    broken = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 6

    with pytest.raises(OperationError, match=r"\[image_bad\] không mở được ảnh"):
        read(broken, "anh.png", "image/png")


def test_an_unsupported_extension_message_lists_webp(read):
    with pytest.raises(OperationError, match="pdf, png, jpeg, webp"):
        read(_image("PNG"), "anh.gif", "image/gif")


# ── the sniff itself, and the one caller that still takes png / jpeg only ────


@pytest.mark.parametrize(("body", "real"), [
    (b"\x89PNG\r\n\x1a\n....", "png"),
    (b"\xff\xd8\xff\xe0....", "jpeg"),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
    (b"RIFF\x00\x00\x00\x00WAVEfmt ", None),
    (b"GIF89a....", None),
    (b"", None),
])
def test_the_real_format_comes_from_the_leading_bytes(body, real):
    assert rd._sniff_image(body) == real


def test_the_shared_rule_returns_png_or_jpeg_bytes_and_the_real_media_type():
    webp, jpeg, png = _image("WEBP"), _image("JPEG"), _image("PNG")

    web_out, web_media = rd.normalize_image(webp, "png")
    assert web_out.startswith(b"\x89PNG") and web_media == "image/webp"   # PNG bytes, true type
    assert rd.normalize_image(jpeg, "png") == (jpeg, "image/jpeg")
    assert rd.normalize_image(png, "jpeg") == (png, "image/png")
    with pytest.raises(OperationError, match=r"\[image_bad\].*không phải webp"):
        rd.normalize_image(b"khong phai anh", "webp")


def test_check_magic_is_now_only_the_declared_pdf_check():
    rd._check_magic(b"%PDF-1.7", "pdf")
    with pytest.raises(OperationError, match=r"\[image_bad\].*không phải pdf"):
        rd._check_magic(_image("PNG"), "pdf")


# ── ``extract`` (read on an image) takes the same rule ───────────────────────


@pytest.fixture
def extract_read(monkeypatch):
    """``extract_read(bytes, filename, mime) -> (bytes, media type)`` of ``_read_image``."""
    def _go(body: bytes, name: str, mime: str):
        monkeypatch.setattr(object_refs, "read_ref_bytes", lambda *_a, **_k: body)
        ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": "t"})
        return extract._read_image(f"minio://b/k/{name}", mime, ctx)

    return _go


@pytest.mark.parametrize(("name", "mime"), [("008-1.png", "image/png"),
                                            ("anh.webp", "image/webp")])
def test_extract_gets_a_webp_as_png_bytes_with_the_real_size(extract_read, name, mime):
    body, media = extract_read(_image("WEBP"), name, mime)

    assert body.startswith(b"\x89PNG") and media == "image/png"   # what the model is sent
    assert image_size(body) == {"width": SIZE[0], "height": SIZE[1]}


def test_extract_types_a_jpeg_named_png_by_its_bytes_and_leaves_it_untouched(extract_read):
    jpeg = _image("JPEG")

    assert extract_read(jpeg, "anh.png", "image/png") == (jpeg, "image/jpeg")


def test_extract_types_a_png_named_jpg_by_its_bytes(extract_read):
    png = _image("PNG")

    body, media = extract_read(png, "anh.jpg", "image/jpeg")

    assert (body, media) == (png, "image/png")
    assert image_size(body) == {"width": SIZE[0], "height": SIZE[1]}


@pytest.mark.parametrize("body", [b"day khong phai anh", b"%PDF-1.7 not an image"])
def test_extract_refuses_bytes_that_are_not_an_image_loud(extract_read, body):
    with pytest.raises(OperationError) as err:
        extract_read(body, "anh.png", "image/png")

    assert err.value.kind == "extract"
    assert f"[{rd.IMAGE_BAD}]" in str(err.value) and "không phải png" in str(err.value)


def test_extract_still_sends_a_pdf_to_the_read_step(extract_read):
    with pytest.raises(OperationError) as err:
        extract_read(b"%PDF-1.7", "don.pdf", "application/pdf")

    assert err.value.kind == "extract" and f"[{rd.IMAGE_BAD}]" in str(err.value)
