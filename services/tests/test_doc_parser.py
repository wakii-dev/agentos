"""Tests for document parser (G1 — AI-native workflow creation)."""
import os
import tempfile
import time
from io import BytesIO
from pathlib import Path

import pytest

from services.runtime.onboarding.doc_parser import (
    MAX_FILE_SIZE,
    parse_document,
    parse_document_bytes,
)

# Fixture paths — Long Châu docx files
_LONG_CHAU_DIR = Path("docs/requirements/af/long-chau")
_DOCX_FILES = sorted(_LONG_CHAU_DIR.glob("*.docx")) if _LONG_CHAU_DIR.exists() else []


class TestDocxParse:
    @pytest.mark.skipif(not _DOCX_FILES, reason="No Long Châu fixtures found")
    def test_parse_vietnamese_docx(self):
        """Parse a real Long Châu docx — must succeed with Vietnamese content."""
        result = parse_document(_DOCX_FILES[0])
        assert result["ok"] is True
        assert len(result["content"]["text"]) > 0
        assert result["metadata"]["format"] == "docx"
        assert result["metadata"]["size_bytes"] > 0

    @pytest.mark.skipif(not _DOCX_FILES, reason="No Long Châu fixtures found")
    def test_vietnamese_chars_preserved(self):
        """Vietnamese characters must not be garbled."""
        result = parse_document(_DOCX_FILES[0])
        text = result["content"]["text"]
        # These Vietnamese chars should appear in finance docs
        vn_chars = "ạảãàáăắằẳẵặâấầẩẫậ"
        has_vn = any(c in text for c in vn_chars)
        assert has_vn, "No Vietnamese diacritics found — possible encoding issue"

    @pytest.mark.skipif(not _DOCX_FILES, reason="No Long Châu fixtures found")
    def test_latency_under_5s(self):
        """Normal-size docx must parse in <5s."""
        start = time.perf_counter()
        result = parse_document(_DOCX_FILES[0])
        elapsed = time.perf_counter() - start
        assert result["ok"] is True
        assert elapsed < 5.0, f"Parsing took {elapsed:.2f}s (limit 5s)"

    @pytest.mark.skipif(len(_DOCX_FILES) < 2, reason="Need multiple fixtures")
    def test_tables_extraction(self):
        """At least one Long Châu doc should have tables."""
        for f in _DOCX_FILES[:5]:
            result = parse_document(f)
            if result["ok"] and result["content"]["tables"]:
                assert isinstance(result["content"]["tables"][0], list)
                assert isinstance(result["content"]["tables"][0][0], list)
                return
        pytest.skip("No tables found in available fixtures")


class TestPdfParse:
    def test_pdf_smoke(self):
        """Generate a tiny PDF in-memory and parse it."""
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
        except ImportError:
            pytest.skip("reportlab not installed — cannot generate test PDF")

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            c = canvas.Canvas(f.name, pagesize=A4)
            c.drawString(100, 700, "Xin chào Việt Nam")
            c.save()
            pdf_path = f.name

        try:
            result = parse_document(pdf_path)
            assert result["ok"] is True
            assert "Việt Nam" in result["content"]["text"] or "Vi" in result["content"]["text"]
            assert result["metadata"]["format"] == "pdf"
        finally:
            os.unlink(pdf_path)


class TestErrorCases:
    def test_file_too_large(self):
        """Files >10MB should return FILE_TOO_LARGE."""
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as f:
            f.write(b"x" * (MAX_FILE_SIZE + 1))
            f.flush()
            path = f.name

        try:
            result = parse_document(path)
            assert result["ok"] is False
            assert result["error"] == "FILE_TOO_LARGE"
        finally:
            os.unlink(path)

    def test_unsupported_format(self):
        """Unsupported formats (e.g. .rtf) should return UNSUPPORTED_FORMAT."""
        with tempfile.NamedTemporaryFile(suffix=".rtf", delete=False) as f:
            f.write(b"hello")
            f.flush()
            path = f.name

        try:
            result = parse_document(path)
            assert result["ok"] is False
            assert result["error"] == "UNSUPPORTED_FORMAT"
        finally:
            os.unlink(path)

    def test_file_not_found(self):
        result = parse_document("/nonexistent/file.docx")
        assert result["ok"] is False
        assert result["error"] == "PARSE_FAILED"


class TestMultipleFixtures:
    """Spike: parse_document succeeds on at least 4 of 5 Long Châu .docx files."""

    @pytest.mark.skipif(len(_DOCX_FILES) < 4, reason="Need ≥4 fixtures")
    def test_spike_4_of_5_succeed(self):
        successes = 0
        for f in _DOCX_FILES[:5]:
            result = parse_document(f)
            if result["ok"]:
                successes += 1
        assert successes >= 4, f"Only {successes}/5 parsed successfully"


class TestTextParse:
    """.txt / .md requirement docs — read as UTF-8 text, no extracted tables."""

    def test_parse_txt(self, tmp_path):
        p = tmp_path / "req.txt"
        p.write_text("Đối soát ví điện tử\nTính chênh lệch", encoding="utf-8")
        result = parse_document(p)
        assert result["ok"] is True
        assert result["metadata"]["format"] == "txt"
        assert "chênh lệch" in result["content"]["text"]
        assert result["content"]["tables"] == []

    def test_parse_md_keeps_inline_table(self, tmp_path):
        p = tmp_path / "req.md"
        p.write_text("# BRD\n\n| A | B |\n| - | - |\n| lọc | đối chiếu |\n", encoding="utf-8")
        result = parse_document(p)
        assert result["ok"] is True
        assert result["metadata"]["format"] == "md"
        assert "BRD" in result["content"]["text"]
        assert "đối chiếu" in result["content"]["text"]  # pipe-table stays inline

    def test_txt_bom_stripped(self, tmp_path):
        p = tmp_path / "bom.txt"
        p.write_bytes(b"\xef\xbb\xbf" + "Họ và tên".encode("utf-8"))
        result = parse_document(p)
        assert result["ok"] is True
        assert result["content"]["text"].startswith("Họ và tên")  # BOM not leaked

    def test_empty_txt_parses_ok_with_empty_text(self, tmp_path):
        p = tmp_path / "empty.txt"
        p.write_text("", encoding="utf-8")
        result = parse_document(p)
        assert result["ok"] is True
        assert result["content"]["text"] == ""

    def test_non_utf8_degrades_gracefully(self, tmp_path):
        p = tmp_path / "latin.txt"
        p.write_bytes(b"\xff\xfe invalid bytes")  # not valid UTF-8
        result = parse_document(p)
        assert result["ok"] is True  # never raises — replacement decode


class TestParseDocumentBytes:
    """Durable-storage bytes have parity with the established path entry point."""

    def test_docx_parity_preserves_vietnamese_text_and_tables(self, tmp_path):
        from docx import Document

        doc = Document()
        doc.add_paragraph("Mô tả sắp ca")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Cột"
        table.cell(0, 1).text = "Công thức"
        table.cell(1, 0).text = "Giờ vào"
        table.cell(1, 1).text = "(L - K) × 24"
        buf = BytesIO()
        doc.save(buf)
        raw = buf.getvalue()
        path = tmp_path / "Mô tả sắp ca.docx"
        path.write_bytes(raw)

        assert parse_document_bytes(raw, path.name) == parse_document(path)

    def test_pdf_parity_and_max_pages(self, tmp_path):
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
        except ImportError:
            pytest.skip("reportlab not installed — cannot generate test PDF")

        path = tmp_path / "requirement.pdf"
        pdf = canvas.Canvas(str(path), pagesize=A4)
        pdf.drawString(100, 700, "first page")
        pdf.showPage()
        pdf.drawString(100, 700, "second page")
        pdf.save()
        raw = path.read_bytes()

        # Within the cap: both entry points read every page's text, identically.
        from_path = parse_document(path, max_pages=2)
        from_bytes = parse_document_bytes(raw, path.name, max_pages=2)
        assert from_bytes == from_path
        assert from_bytes["ok"] is True
        assert "first page" in from_bytes["content"]["text"]
        assert "second page" in from_bytes["content"]["text"]
        assert from_bytes["metadata"]["pages"] == 2

        # Over the cap: fail loud with the same typed error — never a silent truncation to
        # the first page (F5b, test_document_hardening). #1611: this test still pinned the
        # old truncating behaviour and so was red on every run.
        over_path = parse_document(path, max_pages=1)
        over_bytes = parse_document_bytes(raw, path.name, max_pages=1)
        assert over_bytes == over_path
        assert over_bytes["ok"] is False and over_bytes["error"] == "PAGE_LIMIT_EXCEEDED"
        assert over_bytes["content"]["text"] == ""

    @pytest.mark.parametrize(
        ("filename", "raw"),
        [
            ("yêu cầu.txt", b"\xef\xbb\xbf" + "Đối soát ví".encode()),
            ("quy-trinh.md", "# BRD\n\n| Cột | Công thức |".encode()),
        ],
    )
    def test_text_and_markdown_parity(self, tmp_path, filename, raw):
        path = tmp_path / filename
        path.write_bytes(raw)
        assert parse_document_bytes(raw, filename) == parse_document(path)

    def test_non_utf8_bytes_degrade_with_replacement(self):
        result = parse_document_bytes(b"\xff invalid", "legacy.txt")
        assert result["ok"] is True
        assert "\ufffd" in result["content"]["text"]

    def test_file_too_large(self):
        result = parse_document_bytes(b"x" * (MAX_FILE_SIZE + 1), "large.docx")
        assert result["ok"] is False
        assert result["error"] == "FILE_TOO_LARGE"

    def test_unsupported_format(self):
        result = parse_document_bytes(b"hello", "requirement.rtf")
        assert result["ok"] is False
        assert result["error"] == "UNSUPPORTED_FORMAT"

    @pytest.mark.parametrize("filename", ["broken.docx", "broken.pdf"])
    def test_corrupt_structured_document(self, filename):
        result = parse_document_bytes(b"not a valid document", filename)
        assert result["ok"] is False
        assert result["error"] == "PARSE_FAILED"

    def test_non_bytes_content_is_parse_failed(self):
        result = parse_document_bytes("not bytes", "requirement.txt")  # type: ignore[arg-type]
        assert result["ok"] is False
        assert result["error"] == "PARSE_FAILED"
