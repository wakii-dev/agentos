"""KB ingest of PowerPoint decks + legacy Office rejection (TD-0281).

The HR document set contained 2 ``.pptx`` files and 1 ``.doc`` that could not be
loaded at all. Decks ARE a real shape of published policy (onboarding briefings,
benefit summaries), so they get a renderer; the legacy binary formats get an
actionable refusal instead (no pure-python reader exists for ``.doc`` — the image
has neither antiword nor LibreOffice, and python-docx reads OOXML only).

Every fixture here is a SYNTHETIC deck built in-test with python-pptx — no real
HR content is copied into the repo.
"""
from __future__ import annotations

import io

import pytest

from services.api import _kb_upload
from services.runtime.content_formats import classify_content
from services.runtime.knowledge.slides_markdown import (
    MAX_SLIDES,
    NOTES_HEADING,
    SlideParseError,
    pptx_to_markdown,
    slide_count,
)
from services.runtime.knowledge.source_parse import SourceParseError, to_markdown

pptx = pytest.importorskip("pptx", reason="python-pptx is a pinned dependency")

PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _deck(slides: list[dict]) -> bytes:
    """Build a synthetic .pptx.

    Each ``slides`` entry: ``{title, bullets, notes, table}`` (all optional).
    ``table`` is a list of rows (first row = header).
    """
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    title_and_body = prs.slide_layouts[1]
    blank = prs.slide_layouts[6]
    for spec in slides:
        layout = title_and_body if spec.get("title") is not None else blank
        slide = prs.slides.add_slide(layout)
        if spec.get("title") is not None:
            slide.shapes.title.text = spec["title"]
        bullets = spec.get("bullets") or []
        if bullets:
            body = slide.placeholders[1] if spec.get("title") is not None else None
            if body is None:
                body = slide.shapes.add_textbox(
                    Inches(1), Inches(1), Inches(6), Inches(3)).text_frame
            else:
                body = body.text_frame
            body.text = bullets[0]
            for line in bullets[1:]:
                body.add_paragraph().text = line
        table_rows = spec.get("table")
        if table_rows:
            shape = slide.shapes.add_table(
                len(table_rows), len(table_rows[0]),
                Inches(0.5), Inches(4), Inches(8), Inches(1.5))
            for r, row in enumerate(table_rows):
                for c, value in enumerate(row):
                    shape.table.cell(r, c).text = value
        if spec.get("notes"):
            slide.notes_slide.notes_text_frame.text = spec["notes"]
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ── Renderer ────────────────────────────────────────────────────────────────


def test_each_slide_becomes_one_section_with_title():
    content = _deck([
        {"title": "Chính sách nghỉ phép", "bullets": ["12 ngày mỗi năm",
                                                      "Đăng ký trước 3 ngày"]},
        {"title": "Phụ cấp", "bullets": ["Ăn trưa 730.000 đồng/tháng"]},
    ])
    md = pptx_to_markdown(content, "chinh-sach.pptx")

    assert "## Slide 1 · Chính sách nghỉ phép" in md
    assert "## Slide 2 · Phụ cấp" in md
    assert "- 12 ngày mỗi năm" in md
    assert "- Đăng ký trước 3 ngày" in md
    # Verbatim numbers survive (the span verifier + FAQ gate compare against this).
    assert "730.000 đồng/tháng" in md
    # The title is the heading and must not be repeated as a bullet.
    assert "- Chính sách nghỉ phép" not in md
    # Section order is slide order.
    assert md.index("## Slide 1") < md.index("## Slide 2")


def test_tables_render_as_markdown_tables():
    content = _deck([{"title": "Mức phụ cấp", "table": [
        ["Cấp bậc", "Mức/tháng"], ["Nhân viên", "500.000"], ["Quản lý", "1.200.000"]]}])
    md = pptx_to_markdown(content, "phu-cap.pptx")

    assert "| Cấp bậc | Mức/tháng |" in md
    assert "| --- | --- |" in md
    assert "| Nhân viên | 500.000 |" in md
    assert "| Quản lý | 1.200.000 |" in md


def test_speaker_notes_are_captured_under_their_own_heading():
    content = _deck([{"title": "Thử việc", "bullets": ["Tối đa 60 ngày"],
                      "notes": "Áp dụng từ 01/01/2026 theo quyết định 15."}])
    md = pptx_to_markdown(content, "thu-viec.pptx")

    assert f"### {NOTES_HEADING}" in md
    assert "Áp dụng từ 01/01/2026 theo quyết định 15." in md
    # Notes sit INSIDE the slide's section, after its body.
    assert md.index("- Tối đa 60 ngày") < md.index(f"### {NOTES_HEADING}")


def test_slides_without_text_are_dropped():
    content = _deck([
        {"title": "Mục lục"},                    # heading only → no answerable text
        {"title": "Nội dung", "bullets": ["Quy định A"]},
    ])
    md = pptx_to_markdown(content, "deck.pptx")

    assert "## Slide 1" not in md       # dropped, numbering of the rest is kept
    assert "## Slide 2 · Nội dung" in md


def test_empty_deck_renders_empty_string():
    assert pptx_to_markdown(_deck([]), "empty.pptx") == ""


def test_corrupt_deck_fails_loud_in_vietnamese():
    with pytest.raises(SlideParseError) as ei:
        pptx_to_markdown(b"not a pptx at all", "broken.pptx")
    assert ei.value.code == "parse_failed"
    assert "PowerPoint" in str(ei.value)


def test_slide_count_is_provenance_safe():
    assert slide_count(_deck([{"title": "a", "bullets": ["x"]},
                              {"title": "b", "bullets": ["y"]}])) == 2
    assert slide_count(b"garbage") == 0


def test_slide_cap_is_declared_and_sane():
    assert MAX_SLIDES >= 100  # a real policy deck must never hit the cap


# ── source_parse integration ────────────────────────────────────────────────


def test_to_markdown_accepts_pptx_and_reports_slide_count():
    content = _deck([{"title": "Nội quy", "bullets": ["Giờ làm 8h30-17h30"]},
                     {"title": "Nghỉ lễ", "bullets": ["Theo quy định nhà nước"]}])
    parsed = to_markdown(content, "noi-quy.pptx", PPTX_MIME)

    assert parsed.format_id == "pptx"
    assert parsed.page_count == 2
    assert "## Slide 1 · Nội quy" in parsed.markdown
    assert "Giờ làm 8h30-17h30" in parsed.markdown


def test_to_markdown_pptx_without_extension_uses_the_mime():
    content = _deck([{"title": "Phúc lợi", "bullets": ["Bảo hiểm sức khoẻ"]}])
    parsed = to_markdown(content, "no-extension", PPTX_MIME)
    assert parsed.format_id == "pptx"


def test_legacy_gate_is_the_only_suffix_check(monkeypatch):
    """A correctly MIME-classified upload with no extension must be ACCEPTED.

    The old per-format suffix re-check (``descriptor.id == "excel" and suffix not
    in SHEET_SUFFIXES``) misfired here and claimed "Excel cũ" for a real .xlsx
    body; the legacy-binary gate (by suffix, with the conversion advice) is now the
    single place a format is refused.
    """
    import io as _io

    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Cột", "Giá trị"])
    wb.active.append(["Phụ cấp", "500.000"])
    buf = _io.BytesIO()
    wb.save(buf)
    parsed = to_markdown(
        buf.getvalue(), "no-extension",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert parsed.format_id == "excel"


def test_to_markdown_image_only_deck_fails_loud():
    """A deck with no readable text must not become an empty "searchable" doc."""
    with pytest.raises(SourceParseError) as ei:
        to_markdown(_deck([{"title": None}]), "anh.pptx", PPTX_MIME)
    assert ei.value.code == "parse_failed"
    assert "slide" in str(ei.value).lower()


@pytest.mark.parametrize(("name", "advice"), [
    ("quy-dinh.doc", ".docx"),
    ("bai-trinh-bay.ppt", ".pptx"),
    ("bang-luong.xls", ".xlsx"),
])
def test_legacy_office_formats_are_refused_with_the_conversion(name, advice):
    with pytest.raises(SourceParseError) as ei:
        to_markdown(b"\xd0\xcf\x11\xe0legacy-ole2", name, None)
    assert ei.value.code == "unsupported_format"
    message = str(ei.value)
    assert advice in message
    assert "Office cũ" in message


def test_unsupported_format_message_lists_pptx():
    with pytest.raises(SourceParseError) as ei:
        to_markdown(b"\x00\x01binary", "thing.bin", None)
    assert "PPTX" in str(ei.value)


# ── Upload boundary (API ↔ parser contract) ─────────────────────────────────


def test_pptx_is_in_the_upload_allowlist_but_legacy_binaries_are_not():
    exts = _kb_upload.allowed_extensions()
    assert ".pptx" in exts
    assert ".ppt" not in exts
    assert ".doc" not in exts
    assert ".xls" not in exts
    assert ".xlsx" in exts


def test_validate_size_classifies_pptx_with_a_real_cap():
    """Before pptx was registered, classify_content RAISED here → HTTP 500."""
    content = _deck([{"title": "A", "bullets": ["b"]}])
    assert _kb_upload.validate_size(content, "a.pptx", PPTX_MIME) == "pptx"


def test_validate_filename_accepts_pptx_and_rejects_doc():
    assert _kb_upload.validate_filename("Quy dinh.pptx").endswith(".pptx")
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as ei:
        _kb_upload.validate_filename("Quy dinh.doc")
    assert ei.value.status_code == 422


def test_pptx_classifies_as_slides_shape_not_document():
    """Generic document consumers guard on ``shape != "document"`` and must keep
    failing loud for a deck — the KB owns the renderer, Part A does not."""
    descriptor = classify_content("a.pptx", content_type=PPTX_MIME, prefix=b"PK\x03\x04")
    assert descriptor.id == "pptx"
    assert descriptor.shape == "slides"
    assert descriptor.limits is not None and descriptor.limits.max_bytes > 0


def test_materialize_document_refuses_a_deck():
    from services.runtime.document_content import materialize_document
    from services.runtime.operation_errors import OperationError

    with pytest.raises(OperationError):
        materialize_document(_deck([{"title": "a", "bullets": ["b"]}]),
                             format_id="pptx", filename="a.pptx")
