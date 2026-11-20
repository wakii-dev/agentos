"""Materialize supported documents to one explicit transport envelope."""
from __future__ import annotations

import hashlib
import time
from typing import Any

from services.runtime.operation_errors import OperationError
from services.api.config import settings
from services.runtime.content_formats import FORMATS
from services.runtime.document_transport import make_envelope
from services.runtime.metrics.document_metrics import DOCUMENT_BYTES, DOCUMENT_FETCH_ERRORS, DOCUMENT_FETCH_SECONDS

DOCUMENT_KIND = "document"


class DocumentHasNoText(OperationError):
    """The document parsed fine but carries NO extractable text.

    A distinct TYPE (the message is unchanged) because one caller must tell this
    apart from "the file is broken": a PDF with an empty text layer is a scan, and
    KB ingest sends it to OCR instead of refusing it as ``parse_failed`` — which is
    what held back exactly the documents OCR exists for (spec
    ``kb-harness-hardening`` R-3, TD-0450). It stays an :class:`OperationError`, so
    every existing ``except OperationError`` site (``activities/document_fetch``,
    ``specs/upload_data``, ``knowledge/source_parse``'s generic arm) behaves as
    before — the distinction is opt-in, never imposed.
    """


def _pipe_table_lines(table: list) -> list[str]:
    """Render one parsed table as pipe-table lines (header, ``---`` row, body); empty → none."""
    if not table:
        return []
    header = [str(v) for v in table[0]]
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines.extend("| " + " | ".join(str(v) for v in row) + " |" for row in table[1:])
    return lines


def materialize_document(content: bytes, *, format_id: str, filename: str = "", store: Any = None,
                         run_id: str = "unscoped", step_id: str = "fetch") -> dict[str, Any]:
    started = time.perf_counter()
    descriptor = next((f for f in FORMATS if f.id == format_id), None)
    if descriptor is None or descriptor.shape != "document" or descriptor.limits is None:
        raise OperationError(f"no document materializer for {format_id!r}", kind="fetch")
    if len(content) > descriptor.limits.max_bytes:
        DOCUMENT_FETCH_ERRORS.labels("parse", format_id, "oversize").inc()
        raise OperationError(f"Tài liệu vượt giới hạn {descriptor.limits.max_bytes} bytes.", kind="fetch")
    try:
        if format_id == "html":
            try:
                from trafilatura import extract
            except ImportError as exc:
                raise OperationError("HTML extraction requires trafilatura", kind="fetch") from exc
            text = extract(content.decode("utf-8", errors="replace"), output_format="markdown") or ""
            pages = 1
        elif format_id == "markdown":
            text = content.decode("utf-8-sig", errors="replace")
            pages = 1
        else:  # pdf/docx (all other formats were rejected above)
            from services.runtime.onboarding.doc_parser import parse_document_bytes
            result = parse_document_bytes(
                content, filename or f"document.{format_id}",
                max_pages=descriptor.limits.max_pages or settings.doc_pdf_max_pages,
            )
            if not result.get("ok"):
                reason = "page_cap" if result.get("error") == "PAGE_LIMIT_EXCEEDED" else "parse"
                DOCUMENT_FETCH_ERRORS.labels("parse", format_id, reason).inc()
                detail = result.get("error_message") or result.get("error")
                raise OperationError(f"cannot parse {format_id} document: {detail}", kind="fetch")
            parsed = result["content"]
            blocks = parsed.get("blocks")
            if blocks:
                parts = []
                for block in blocks:
                    if block.get("kind") == "table":
                        parts.append("\n".join(_pipe_table_lines(block.get("rows") or [])))
                    else:
                        parts.append(str(block.get("text") or "").strip())
            else:
                parts = [str(parsed.get("text") or "").strip()]
                for table in parsed.get("tables") or []:
                    parts.extend(_pipe_table_lines(table))
            text = "\n\n".join(p for p in parts if p)
            pages = int(result.get("metadata", {}).get("pages") or 1)
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            DOCUMENT_FETCH_ERRORS.labels("parse", format_id, "no_text").inc()
            raise DocumentHasNoText("document contains no extractable text", kind="fetch")
        metadata = {
            "format": format_id, "filename": filename, "size_bytes": len(content),
            "pages": pages, "sha256": hashlib.sha256(content).hexdigest(),
        }
        DOCUMENT_BYTES.labels(format_id).observe(len(content))
        return make_envelope(text, metadata, inline_max_bytes=settings.doc_inline_max_bytes,
                             store=store, run_id=run_id, step_id=step_id)
    finally:
        DOCUMENT_FETCH_SECONDS.labels("parse", format_id).observe(time.perf_counter() - started)


def is_document(value: Any) -> bool:
    from services.runtime.document_transport import is_document_ref
    return (isinstance(value, dict) and value.get("content_kind") == DOCUMENT_KIND
            and (isinstance(value.get("text"), str) or is_document_ref(value.get("ref"))))
