"""Spec document-image-read T-1 (#2305): structured read of a chứng từ image + double read.

* R-1 — ``extract`` reads ONE image ``{ref, mime}`` on the self-hosted ``vision`` tier
  (``LLMService.complete_with_tool(images=[…])``, the OCR gate refuses any other tier);
  a text input is unchanged.
* R-2 — field type ``enum`` (+ ``options``): verified by membership, never by quote;
  ``code``: compared without spaces / line breaks / ``.`` / ``-``.
* R-3 — ``cross_check``: verified only when the value is in ``cross_text`` (the OCR text
  of the same image); a mismatch keeps the read value in ``evidence.read_value``. A
  ``code`` read on an IMAGE is judged by ocr-core-quality R-5 instead (two independent
  sources, test_code_crosscheck.py), so the code cases here read the same check on TEXT.
* R-4 — the result carries ``image: {width, height}`` from the PNG/JPEG header.

The model is a double; every image is synthetic (built here).
"""
from __future__ import annotations

import struct
import zlib
from types import SimpleNamespace

import pytest

from services.runtime.ai.eval.extraction_validation import validate_extraction_result
from services.runtime.ai.extraction_contract import build_tool, validate_field_config
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.operations._image_meta import image_size
from services.runtime.specs.expr_engine import ExprEngine

LIMITS = SimpleNamespace(extract_max_fields=10, extract_max_field_name_chars=64,
                         extract_max_instruction_chars=200)
REF = "minio://agentos/tenants/t1/mcp/jira-files/TADS-MOCK-0001/receipt.png"
DOC_TYPES = ["chuyển khoản", "chi tiết đơn", "khác"]


def _png(width: int, height: int) -> bytes:
    """A valid RGB PNG of ``width`` × ``height`` white pixels."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    rows = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _jpeg_header(width: int, height: int) -> bytes:
    """SOI + APP0 (JFIF) + SOF0 — the part of a JPEG that carries its size."""
    app0 = b"\xff\xe0\x00\x10" + b"JFIF\x00" + b"\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = (b"\xff\xc0\x00\x11\x08" + struct.pack(">HH", height, width)
            + b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01")
    return b"\xff\xd8" + app0 + sof0 + b"\xff\xd9"


def _fields(*raw: dict) -> list[dict]:
    return validate_field_config(list(raw), limits=LIMITS)


def _result(**values) -> dict:
    """A raw model answer: ``name=(value, quote)``."""
    return {"data": {k: v for k, (v, _q) in values.items()},
            "evidence": {k: {"source_span": {"quote": q} if q else None}
                         for k, (_v, q) in values.items()}}


# ── R-2: enum ────────────────────────────────────────────────────────────────


def test_enum_field_keeps_its_options_and_the_tool_schema_enforces_them():
    (field,) = _fields({"name": "doc_type", "type": "enum", "options": DOC_TYPES,
                        "instruction": "Loại ảnh"})
    assert field["options"] == DOC_TYPES
    schema = build_tool([field])["input_schema"]["properties"]["data"]["properties"]["doc_type"]
    assert schema["type"] == ["string", "null"]
    assert schema["enum"] == [*DOC_TYPES, None]


@pytest.mark.parametrize("raw, message", [
    ({"name": "doc_type", "type": "enum", "instruction": ""}, "cần options"),
    ({"name": "doc_type", "type": "enum", "options": [], "instruction": ""}, "cần options"),
    ({"name": "doc_type", "type": "enum", "options": ["a", " "], "instruction": ""}, "cần options"),
    ({"name": "doc_type", "type": "enum", "options": ["a", "a"], "instruction": ""}, "trùng"),
    ({"name": "x", "type": "string", "options": ["a"], "instruction": ""}, "chỉ dùng cho kiểu enum"),
    ({"name": "doc_type", "type": "enum", "options": ["a"], "cross_check": True,
      "instruction": ""}, "không đọc kép"),
    ({"name": "x", "type": "code", "cross_check": "yes", "instruction": ""}, "true/false"),
])
def test_a_wrong_enum_or_cross_check_config_fails_loud(raw, message):
    with pytest.raises(OperationError, match=message):
        _fields(raw)


def test_a_field_without_the_new_keys_is_byte_identical():
    assert _fields({"name": "x", "type": "string", "instruction": "y"}) == [
        {"name": "x", "label": "x", "type": "string", "instruction": "y"}]


@pytest.mark.parametrize("image_input", [False, True])
def test_enum_is_verified_by_membership_and_demoted_outside_its_options(image_input):
    fields = _fields({"name": "doc_type", "type": "enum", "options": DOC_TYPES,
                      "instruction": ""})
    ok = validate_extraction_result("Màn hình chi tiết giao dịch", _result(
        doc_type=("chuyển khoản", None)), fields, image_input=image_input)
    assert ok["data"] == {"doc_type": "chuyển khoản"}
    assert ok["evidence"]["doc_type"] == {"status": "verified", "source_span": None}

    out = validate_extraction_result("hóa đơn", _result(doc_type=("hóa đơn", "hóa đơn")),
                                     fields, image_input=image_input)
    assert out["data"] == {"doc_type": None}
    assert out["evidence"]["doc_type"]["status"] == "unverified"
    assert out["evidence"]["doc_type"]["reason"] == "enum"
    assert out["validation"] == {"outcome": "partial", "unverified_fields": ["doc_type"]}


# ── R-2b / R-3: code, number, string against cross_text ──────────────────────


def _cross(field_type: str, value, cross_text: str | None, *, quote=None) -> dict:
    """The double read; a ``code`` on the text path (on an image R-5 decides, not R-3)."""
    fields = _fields({"name": "f", "type": field_type, "cross_check": True, "instruction": ""})
    image_input = field_type != "code"
    return validate_extraction_result(cross_text or "", _result(f=(value, quote)), fields,
                                      cross_text=cross_text, image_input=image_input)


@pytest.mark.parametrize("value, cross_text", [
    ("99001000000000 001234567", "Nội dung CK: 99001000000000001234567"),
    ("99001000000000001234567", "Nội dung CK: 99001000000000 001234567"),
    ("99001000000000001234567", "Nội dung CK: 99001000000000\n001234567 FPT"),
    ("8020-2665.9617", "ma 802026659617"),
])
def test_a_code_matches_across_spaces_line_breaks_dots_and_dashes(value, cross_text):
    out = _cross("code", value, cross_text)
    assert out["evidence"]["f"]["status"] == "verified"
    assert out["data"] == {"f": value}


def test_a_code_inside_a_longer_code_is_not_that_code():
    out = _cross("code", "1234567", "Nội dung CK: 99001000000000001234567", quote="1234567")
    assert out["evidence"]["f"]["status"] == "unverified"


def test_a_digit_only_code_answered_as_a_number_is_read_as_its_text():
    out = _cross("code", 1234567, "Mã đơn 1234567")
    assert out["data"] == {"f": "1234567"}


@pytest.mark.parametrize("field_type", ["code", "number"])
def test_a_mismatched_double_read_is_unverified_and_keeps_the_read_value(field_type):
    """TADS-67274: vision reads 1234567, the OCR text says 123456đ."""
    value = "1234567" if field_type == "code" else 1234567
    out = _cross(field_type, value, "Mã đơn: 123456đ", quote="1234567")
    ev = out["evidence"]["f"]
    assert out["data"] == {"f": None}
    assert ev["status"] == "unverified" and ev["reason"] == "cross_check"
    assert ev["read_value"] == value and ev["source_span"] is None


def test_no_cross_text_leaves_a_cross_checked_field_unverified():
    ev = _cross("number", 1234567, None)["evidence"]["f"]
    assert (ev["status"], ev["reason"], ev["read_value"]) == ("unverified", "cross_check",
                                                              1234567)


@pytest.mark.parametrize("written", ["184,000 đ", "184.000", "184000", "184.000 VND"])
def test_an_amount_matches_by_number(written):
    out = _cross("number", 184000, f"Số tiền\n{written}\nNgân hàng mẫu")
    assert out["evidence"]["f"]["status"] == "verified"
    assert out["data"] == {"f": 184000}


def test_an_other_amount_does_not_match():
    assert _cross("number", 184000, "Số tiền 184,500 đ")["evidence"]["f"]["status"] \
        == "unverified"


def test_a_string_matches_without_case_and_with_whitespace_collapsed():
    out = _cross("string", "Nguyen Van Mau", "Người nhận: NGUYEN   VAN MAU")
    assert out["evidence"]["f"]["status"] == "verified"


def test_cross_check_reads_cross_text_not_the_document_quote():
    """Text input too: a quote in the source does not verify a cross_check field."""
    fields = _fields({"name": "f", "type": "code", "cross_check": True, "instruction": ""})
    out = validate_extraction_result("Mã đơn 1234567", _result(f=("1234567", "Mã đơn 1234567")),
                                     fields, cross_text="Mã đơn 123456đ")
    assert out["evidence"]["f"]["reason"] == "cross_check"


@pytest.mark.parametrize("cross_text, status", [("Mã GD: FT26MOCK01", "verified"),
                                                (None, "unverified")])
def test_an_image_field_without_cross_check_is_grounded_in_cross_text(cross_text, status):
    fields = _fields({"name": "transaction_ref", "type": "string", "instruction": ""})
    out = validate_extraction_result(cross_text or "", _result(
        transaction_ref=("FT26MOCK01", None)), fields, cross_text=cross_text,
        image_input=True)
    assert out["evidence"]["transaction_ref"]["status"] == status


# ── R-4: pixel size from the header ─────────────────────────────────────────


def test_png_and_jpeg_size_come_from_the_header():
    assert image_size(_png(480, 229)) == {"width": 480, "height": 229}
    assert image_size(_jpeg_header(1919, 916)) == {"width": 1919, "height": 916}


@pytest.mark.parametrize("body", [b"", b"garbage", _png(480, 229)[:20],
                                  b"\xff\xd8\xff\xe0\x00\x10JFIF", b"\x89PNG\r\n\x1a\nxxxx"])
def test_a_broken_image_has_no_size_and_no_error(body):
    assert image_size(body) == {"width": None, "height": None}


# ── R-1: the op reads the image on the self-hosted vision tier ──────────────


class _Gateway:
    """``answer`` for the whole image (the first call); ``tile_answer`` for the R-5 re-read
    of its tiles (ocr-core-quality), which only a code field with a value triggers."""
    calls: list[dict] = []
    answer: dict = {}
    tile_answer: dict = {}

    def complete_with_tool(self, **kwargs):
        _Gateway.calls.append(kwargs)
        whole = kwargs["images"] == _Gateway.calls[0]["images"] if "images" in kwargs else True
        return SimpleNamespace(tool_input=_Gateway.answer if whole else _Gateway.tile_answer)


@pytest.fixture
def vision(monkeypatch):
    from services.api import config_llm
    from services.runtime import object_refs
    from services.runtime.ai import llm_service

    reads: list[str] = []
    state = SimpleNamespace(body=_png(480, 229), reads=reads)

    def _read(ref, **_kw):
        reads.append(ref)
        return state.body

    monkeypatch.setattr(object_refs, "read_ref_bytes", _read)
    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda tier: tier == "vision")
    monkeypatch.setattr(llm_service, "_resolve_tier_config", lambda feature, tier, tenant=None: (
        tier, {"provider": "openai_compat", "model": f"{tier}-double"}))
    monkeypatch.setattr(llm_service, "LLMService", _Gateway)
    _Gateway.calls, _Gateway.answer, _Gateway.tile_answer = [], {}, {}
    return state


IMAGE_FIELDS = [
    {"name": "doc_type", "type": "enum", "options": DOC_TYPES, "instruction": "Loại ảnh"},
    {"name": "order_code", "type": "code", "cross_check": True, "instruction": "Mã đơn"},
    {"name": "amount", "type": "number", "cross_check": True, "instruction": "Số tiền"},
]


def _run(params: dict, data, extra: dict | None = None) -> dict:
    import asyncio

    from services.runtime.operations.extract import execute

    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": "t1", **(extra or {})})
    return asyncio.run(execute(params, data, ctx))


def test_an_image_is_read_on_the_vision_tier_and_double_checked(vision):
    _Gateway.answer = _result(doc_type=("chuyển khoản", None),
                              order_code=("1234567", "Mã đơn 1234567"),
                              amount=(184000, "184,000 đ"))
    _Gateway.tile_answer = _result(order_code=("123456", None))
    out = _run({"fields": IMAGE_FIELDS, "cross_text": "Mã đơn: 123456đ\nSố tiền 184.000 đ"},
               {"ref": REF, "mime": "image/png"})

    call, *tiles = _Gateway.calls
    assert len(tiles) == 3 and all(t["model_tier"] == "vision" for t in tiles)  # R-5 (b)
    assert call["model_tier"] == "vision"
    assert len(call["images"]) == 1 and call["images"][0].startswith("data:image/png;base64,")
    assert "687500" not in call["user_prompt"]  # the OCR read never reaches the vision read
    assert "không đoán" in call["system_prompt"]
    assert out["image"] == {"width": 480, "height": 229}
    assert out["data"] == {"doc_type": "chuyển khoản", "order_code": None, "amount": 184000}
    # ocr-core-quality R-5: the code is held by the tile re-read (it reads 123456)
    assert out["evidence"]["order_code"]["reason"] == "code_crosscheck"
    assert out["evidence"]["order_code"]["offered_value"] == "1234567"
    assert out["evidence"]["order_code"]["read_value"] == "123456"
    assert out["evidence"]["amount"]["source_span"]["quote"] == "Số tiền 184.000 đ"
    assert out["validation"]["unverified_fields"] == ["order_code"]


def test_a_one_item_list_is_the_same_image_input(vision):
    _Gateway.answer = _result(doc_type=(None, None), order_code=(None, None),
                              amount=(None, None))
    out = _run({"fields": IMAGE_FIELDS, "cross_text": ""}, [{"ref": REF, "mime": "image/png"}])
    assert out["image"] == {"width": 480, "height": 229} and len(_Gateway.calls) == 1


def test_a_broken_image_still_reads_with_no_size(vision):
    vision.body = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
    _Gateway.answer = _result(doc_type=(None, None), order_code=(None, None),
                              amount=(None, None))
    out = _run({"fields": IMAGE_FIELDS, "cross_text": "x"}, {"ref": REF, "mime": "image/png"})
    assert out["image"] == {"width": None, "height": None}


def test_a_vision_tier_that_is_not_self_hosted_is_refused_before_reading(vision, monkeypatch):
    from services.api import config_llm

    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda tier: False)
    with pytest.raises(OperationError, match="vision_not_self_hosted"):
        _run({"fields": IMAGE_FIELDS, "cross_text": "x"}, {"ref": REF, "mime": "image/png"})
    assert _Gateway.calls == [] and vision.reads == []


def test_a_trial_reads_no_model_and_still_measures_the_image(vision):
    out = _run({"fields": IMAGE_FIELDS, "cross_text": "x"}, {"ref": REF, "mime": "image/png"},
               {"trial": True})
    assert _Gateway.calls == []
    assert out["image"] == {"width": 480, "height": 229}
    assert out["validation"] == {"outcome": "pass", "unverified_fields": []}


def test_a_pdf_ref_is_not_an_image_read(vision):
    with pytest.raises(OperationError, match="image_bad"):
        _run({"fields": IMAGE_FIELDS}, {"ref": REF[:-4] + ".pdf", "mime": "application/pdf"})


def test_a_text_input_is_unchanged(vision, monkeypatch):
    monkeypatch.setattr(
        "services.runtime.ai.job_analyzer.apply_redaction",
        lambda text, tenant, **_: (text, {"skipped": True, "reason": "test"}, None))
    _Gateway.answer = _result(document_number=("123/QĐ", "Số 123/QĐ"),
                              issued_date=("2026-08-24", "ngày 2026-08-24"))
    source = "Văn bản Số 123/QĐ ban hành ngày 2026-08-24."
    out = _run({"fields": [{"name": "document_number", "type": "string", "instruction": ""},
                           {"name": "issued_date", "type": "date", "instruction": ""}]},
               source)
    (call,) = _Gateway.calls
    assert "images" not in call and "model_tier" not in call
    assert call["user_prompt"].startswith("<DOCUMENT>")
    assert "image" not in out
    assert out["data"] == {"document_number": "123/QĐ", "issued_date": "2026-08-24"}
    start = source.find("Số 123/QĐ")
    assert out["evidence"]["document_number"] == {
        "status": "verified",
        "source_span": {"quote": "Số 123/QĐ", "start": start, "end": start + len("Số 123/QĐ")}}
    assert out["validation"] == {"outcome": "pass", "unverified_fields": []}


# ── the image goes with the gateway's recovery retry too ─────────────────────


def test_complete_with_tool_sends_the_images_with_the_call():
    from services.runtime.ai.llm_service import LLMResponse, LLMService

    seen: list[dict] = []

    class _Svc(LLMService):
        def complete(self, **kwargs):
            seen.append(kwargs)
            return LLMResponse(text="", model="m", provider="anthropic")

    _Svc().complete_with_tool(feature="extract_fields", system_prompt="s", user_prompt="u",
                              tools=[{"name": "t", "input_schema": {"type": "object"}}],
                              model_tier="vision", images=["data:image/png;base64,AA=="])
    assert seen[0]["images"] == ["data:image/png;base64,AA=="]


def test_the_empty_tool_turn_retry_keeps_the_image():
    from services.runtime.ai.llm_structured_fallback import recover_tool_input

    seen: list[dict] = []

    class _Svc:
        def complete(self, **kwargs):
            seen.append(kwargs)
            return SimpleNamespace(text='{"data": {}, "evidence": {}}')

    got = recover_tool_input(_Svc(), feature="extract_fields", system_prompt="s",
                             user_prompt="u", tools=[{"name": "t", "input_schema": {}}],
                             model_tier="vision", cache_static=False, metadata=None,
                             max_tokens=10, first_text="", images=["data:image/png;base64,AA=="])
    assert got == {"data": {}, "evidence": {}}
    assert seen[0]["images"] == ["data:image/png;base64,AA=="]
