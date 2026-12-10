"""Document parser — extracts structured text + tables from .docx / .pdf files
and plain text from .txt / .md files.

Part of the AI-native workflow creation onboarding pipeline (G1).
Supports Vietnamese content (UTF-8) without garbling.
"""
from __future__ import annotations

import logging
import os
import zipfile
import zlib
from io import BytesIO
from pathlib import Path
from typing import Any

logger = logging.getLogger("agentos.onboarding.doc_parser")

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

# A .docx (ZIP) legitimately decompresses to several× its stored size (text/XML); cap the
# decompressed total at this multiple of the COMPRESSED docx byte limit (reuses the existing
# ``doc_limit_docx_bytes`` — no new config line, keeps config.py within its size ratchet).
# 5× the 10 MB docx cap ≈ 50 MB, comfortably above real documents.
_DOCX_DECOMPRESS_RATIO = 5

# The zip-bomb guard streams each member's ACTUAL decompressed bytes in fixed-size chunks so
# the transient allocation stays ~one chunk (not the whole member) even for a lying-header bomb.
_DOCX_SCAN_CHUNK_BYTES = 1 << 20  # 1 MiB


def _docx_max_decompressed_bytes() -> int:
    """Decompressed-size ceiling for the .docx zip-bomb guard (a multiple of the compressed
    docx byte cap; 50 MB fallback if Settings is unavailable)."""
    try:
        from services.api.config import settings
        return int(settings.doc_limit_docx_bytes) * _DOCX_DECOMPRESS_RATIO
    except (ImportError, AttributeError, TypeError, ValueError):
        return 50 * 1024 * 1024


def parse_document(file_path: str | Path, max_pages: int = 50) -> dict:
    """Parse .docx / .pdf / .txt / .md into structured dict.

    Returns:
        {ok: bool, content: {text: str, tables: list[list[list[str]]]},
         metadata: {pages: int, format: str, size_bytes: int}, error?: str}
    """
    path = Path(file_path)

    if not path.exists():
        return _err("PARSE_FAILED", f"File not found: {path}")

    size = os.path.getsize(path)
    if size > MAX_FILE_SIZE:
        return _err("FILE_TOO_LARGE", f"File exceeds 10MB limit ({size} bytes)")

    try:
        content = path.read_bytes()
    except OSError as e:
        return _err("PARSE_FAILED", f"Cannot read file: {e}")

    return parse_document_bytes(content, path.name, max_pages=max_pages)


def parse_document_bytes(
    content: bytes, filename: str | Path, max_pages: int = 50,
) -> dict:
    """Parse a requirement document directly from durable-storage bytes.

    This entry point and :func:`parse_document` share the same implementations and
    result shape, allowing callers to stop depending on a pod-local filesystem.
    """
    if not isinstance(content, bytes):
        return _err("PARSE_FAILED", "Document content must be bytes")

    size = len(content)
    if size > MAX_FILE_SIZE:
        return _err("FILE_TOO_LARGE", f"File exceeds 10MB limit ({size} bytes)")

    ext = Path(filename).suffix.lower()
    if ext == ".docx":
        return _parse_docx(content, size, max_pages)
    if ext == ".pdf":
        return _parse_pdf(content, size, max_pages)
    if ext in (".txt", ".md"):
        return _parse_text(content, ext, filename=str(filename))
    return _err("UNSUPPORTED_FORMAT", f"Unsupported file format: {ext}")


def _table_rows(table: Any) -> list[list[str]]:
    """Rows of a docx table with every MERGED cell written once (spec
    ``kb-chat-clarify-pick`` R-8).

    python-docx returns a horizontally merged cell once per grid column it spans, so the
    pipe table carried every such cell twice (kb_chunk 4212: 3759 chars for 1904 of
    content, the answering row past the prompt cut). Identity (``_tc``), never text
    equality, decides, so two neighbours that merely hold the same words stay two cells.

    Widths stay uniform (the table readers downstream expect it): a grid column that
    never carries a cell of its own (in every row it is the left half of a merge, or
    empty) is dropped from ALL rows; a cell still repeated across kept columns (a
    full-width merged row) is written once and left blank after.
    """
    grid = [list(row.cells) for row in table.rows]
    width = max((len(cells) for cells in grid), default=0)
    redundant = {
        j for j in range(width)
        if all(j >= len(cells)
               or (j + 1 < len(cells) and cells[j]._tc is cells[j + 1]._tc)
               or not cells[j].text.strip() for cells in grid)
    }
    if len(redundant) == width:  # nothing carries content: keep the grid as parsed
        redundant = set()
    rows: list[list[str]] = []
    for cells in grid:
        row: list[str] = []
        previous = None
        for j, cell in enumerate(cells):
            if j in redundant:
                continue
            row.append("" if previous is not None and cell._tc is previous else cell.text.strip())
            previous = cell._tc
        rows.append(row)
    return rows


def _parse_docx(content: bytes, size: int, max_pages: int) -> dict:
    try:
        from docx import Document
    except ImportError:
        return _err("PARSE_FAILED", "python-docx not installed")

    # Zip-bomb guard (MR!423 review): a .docx is a ZIP and python-docx decompresses its parts
    # into memory (``zf.read``) BEFORE the section/page check below, so the upstream COMPRESSED
    # cap (doc_limit_docx_bytes) does NOT bound the decompressed footprint — a small, highly
    # compressed docx can expand to GBs and OOM the worker. Bound the DECOMPRESSED size at
    # ``_docx_max_decompressed_bytes()`` (≈50 MB) in two layers:
    #   1. a cheap central-directory pre-check on the DECLARED uncompressed total, then
    #   2. an authoritative streamed scan of the ACTUAL bytes, read in ~1 MiB chunks with an
    #      early abort at the cap. A lying-header bomb (declares tiny sizes, expands hugely)
    #      slips past layer 1 but is caught here: we count real decompressed bytes and stop at
    #      the cap, so transient memory stays ~one chunk regardless of the bomb's true size —
    #      the full bytes are NEVER materialized the way ``python-docx``'s ``zf.read`` would.
    # Honest files are unaffected (declared == actual). A corrupt/lying/encrypted/unsupported
    # member surfaces as a zip/zlib error while scanning → PARSE_FAILED (never an OOM handed to
    # python-docx). The double-decompress of a legit doc (scan + python-docx) is bounded by the
    # ≤50 MB cap and is an acceptable cost for the OOM bound.
    max_decompressed = _docx_max_decompressed_bytes()
    _limit_msg = (
        f"DOCX giải nén vượt giới hạn {max_decompressed} bytes — "
        "có thể là tệp nén độc hại (zip-bomb) hoặc tài liệu quá lớn; hãy tách tệp."
    )
    try:
        with zipfile.ZipFile(BytesIO(content)) as _zf:
            infos = _zf.infolist()
            if sum(info.file_size for info in infos) > max_decompressed:
                return _err("DECOMPRESSION_LIMIT_EXCEEDED", _limit_msg)
            decompressed_total = 0
            for info in infos:
                with _zf.open(info) as _member:
                    while True:
                        chunk = _member.read(_DOCX_SCAN_CHUNK_BYTES)
                        if not chunk:
                            break
                        decompressed_total += len(chunk)
                        if decompressed_total > max_decompressed:
                            return _err("DECOMPRESSION_LIMIT_EXCEEDED", _limit_msg)
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError) as exc:
        return _err(
            "PARSE_FAILED",
            f"Cannot open docx: not a valid/decodable OOXML/ZIP container ({type(exc).__name__})",
        )

    try:
        doc = Document(BytesIO(content))
    except Exception as e:
        return _err("PARSE_FAILED", f"Cannot open docx: {e}")

    # DOCX has no reliable page count without rendering; ``sections`` is a COARSE proxy
    # (a huge single-section doc reports 1). The hard DoS/memory bound is the per-format
    # BYTE cap enforced upstream (content_formats.ContentLimits.max_bytes) — this check
    # is a secondary, best-effort guard, not the primary size limit.
    section_count = len(doc.sections)
    if section_count > max_pages:
        return _err(
            "PAGE_LIMIT_EXCEEDED",
            f"Tài liệu {section_count} trang vượt giới hạn {max_pages} trang — "
            "hãy tách tệp hoặc tăng giới hạn.",
        )

    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    text = "\n".join(paragraphs)

    tables: list[list[list[str]]] = [_table_rows(table) for table in doc.tables]

    # Body-level blocks in document order (paragraphs + tables), so a consumer can keep a
    # table next to the clause that introduces it. ``text``/``tables`` above are unchanged.
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    blocks: list[dict] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para_text = Paragraph(child, doc).text
            if para_text.strip():
                blocks.append({"kind": "p", "text": para_text})
        elif tag == "tbl":
            tbl = Table(child, doc)
            blocks.append({"kind": "table", "rows": _table_rows(tbl)})

    return {
        "ok": True,
        "content": {"text": text, "tables": tables, "blocks": blocks},
        "metadata": {
            "pages": section_count,
            "format": "docx",
            "size_bytes": size,
        },
    }


def _parse_pdf(content: bytes, size: int, max_pages: int) -> dict:
    try:
        from pypdf import PdfReader
    except ImportError:
        return _err("PARSE_FAILED", "pypdf not installed")

    try:
        reader = PdfReader(BytesIO(content))
    except Exception as e:
        return _err("PARSE_FAILED", f"Cannot open pdf: {e}")

    total_pages = len(reader.pages)
    if total_pages > max_pages:
        return _err(
            "PAGE_LIMIT_EXCEEDED",
            f"Tài liệu {total_pages} trang vượt giới hạn {max_pages} trang — "
            "hãy tách tệp hoặc tăng giới hạn.",
        )
    pages = reader.pages
    text_parts = []
    for page in pages:
        t = page.extract_text()
        if t:
            text_parts.append(t)

    return {
        "ok": True,
        "content": {"text": "\n".join(text_parts), "tables": []},
        "metadata": {
            "pages": len(reader.pages),
            "format": "pdf",
            "size_bytes": size,
        },
    }


def _parse_text(content: bytes, ext: str, *, filename: str) -> dict:
    """Parse a plain-text / Markdown requirement doc (.txt / .md) into the shared shape.

    A BRD authored as .txt or .md is read as UTF-8 (BOM-tolerant). The whole body is
    the analysis ``text``; there are no extracted ``tables`` — a Markdown pipe-table
    stays inline in the text, which the downstream analyzer reads fine (it never
    needs the docx table-cell structure). Never raises: an OS read error → PARSE_FAILED,
    and a non-UTF-8 byte sequence degrades to a replacement-char decode + a warning
    (so a mis-encoded file still yields best-effort text rather than a 500). An empty
    file parses OK with ``text=""`` — the caller's EMPTY_DOCUMENT gate then handles it.
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        logger.warning(
            "doc_parser: %s is not valid UTF-8 — decoding with replacement",
            Path(filename).name,
        )
        text = content.decode("utf-8-sig", errors="replace")

    return {
        "ok": True,
        "content": {"text": text, "tables": []},
        "metadata": {
            "pages": 1,
            "format": ext.lstrip("."),
            "size_bytes": len(content),
        },
    }


def _err(code: str, message: str) -> dict:
    logger.warning("doc_parser error [%s]: %s", code, message)
    return {"ok": False, "content": {"text": "", "tables": []}, "metadata": {},
            "error": code, "error_message": message}
