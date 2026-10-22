"""Persist a document's tables into ``kb_table`` during ingest (R-1/R-6, T-14).

**This module closes the DAG hole the Stage-2 handoff recorded.** T-10 built the
producer (:mod:`.table_grid` → :mod:`.table_explode`) and T-5 built the store
(:func:`.table_verify.upsert_table`), but *nothing on the ingest path ever called
them*: ``grep upsert_table`` found a definition and no caller, so ``kb_table`` was
永 empty and the whole table feature (R-1 rows, R-6 tool lookups) was dead code.
One call site is the difference between three finished halves and a working chain:

    grid (table_grid) → explode (table_explode) → upsert (table_verify)
                      → served_rows → tbl_lookup

Two functions, split along the transaction boundary that
:meth:`~.ingest.KnowledgeIngestor.ingest_document` already observes:

* :func:`read_tables` is **pure CPU** (PyMuPDF ``find_tables`` over the bytes) and
  runs *before* the write window, next to the embed step — for the reason stated
  there: holding ``kb_section``/``kb_chunk`` locks across minutes of CPU is what
  stalled a live chat turn.
* :func:`persist_tables` is **only SQL** and runs *inside* the same transaction as
  ``write_sections``, because ``kb_table.section_id`` points at a row that
  transaction just created — a table may not outlive, or precede, its section.

Nothing about a table is re-decided here: the verdict, the status, the folding, the
``table_key`` convention and the row shape all come from the modules that own them.
This is wiring, not a third table implementation.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Mapping, Sequence

from .structure import Section

logger = logging.getLogger(__name__)

#: Tables read from one document. A pathological layout can make ``find_tables``
#: return hundreds of fragments; past this the document is parked as-is rather than
#: writing an unbounded number of rows, and the cut is LOUD (warning + ``truncated``).
MAX_TABLES_PER_DOC = 200

#: A PDF's first bytes. The grid lane is chosen by CONTENT, not by a file name: the
#: ingest path accepts ``.md`` / ``.docx`` / ``.html`` / ``.xlsx`` too, and for those
#: ``find_tables`` has nothing to read. Deciding by magic bytes is also what PyMuPDF
#: itself needs, so the check cannot disagree with the parser it guards.
PDF_MAGIC = b"%PDF-"


def page_sources(content: bytes, filename: str = "") -> dict[int, str]:
    """``{page number: page text}`` — what the substring gate verifies a cell against.

    Opened through :func:`.pdf_ocr.open_pdf` (this repo's ONE PDF door) and read with
    ``get_text("text")``, which is the text ``table_verify.verify_grid`` was measured
    against in T-10's acceptance run.
    """
    from .pdf_ocr import open_pdf

    doc = open_pdf(content, filename)
    try:
        return {n + 1: (doc.load_page(n).get_text("text") or "")
                for n in range(int(getattr(doc, "page_count", 0) or 0))}
    finally:
        doc.close()


def read_tables(content: bytes, filename: str = "") -> tuple[Any, ...]:
    """Every stitched table of a PDF, exploded + verified. Pure CPU, no DB.

    Returns :class:`.table_explode.ExplodedTable` values in document order — the
    verdict inside each one is already ARMED (``grid_source=raw_grid``), so the
    caller never decides a status.

    Returns ``()`` for a source that HAS no grid (a ``.md`` / ``.docx`` / ``.html``
    upload, or an ``.xlsx`` — whose lane goes through ``sheet_markdown.sheet_grids``
    and has no caller yet). That is not an error: those documents simply carry no
    table geometry.

    **A table failure may not fail the document.** Tables are an enrichment on top of
    text that already parsed; a PyMuPDF fault on one layout must leave the upload
    ``ready`` with no tables (loudly logged, recoverable by a re-ingest) instead of
    dropping the whole document. Only the parse family is absorbed — anything else
    re-raises, so a real defect in this code still surfaces.
    """
    from . import table_explode, table_grid
    from .pdf_ocr import OcrUnavailable

    if not content or not content.startswith(PDF_MAGIC):
        if content:
            logger.debug("kb ingest read no tables from %s: not a PDF (no grid lane)",
                         filename or "<document>")
        return ()
    try:
        tables = table_grid.document_tables(content, filename)
        if not tables:
            return ()
        sources = page_sources(content, filename)
    except (OcrUnavailable, RuntimeError, ValueError, KeyError, IndexError):
        logger.exception(
            "kb ingest could not read the tables of %s — the document is stored "
            "WITHOUT them (re-ingest to retry)", filename or "<document>")
        return ()
    groups = table_grid.continuation_parts(tables)
    if len(groups) > MAX_TABLES_PER_DOC:
        logger.warning(
            "kb ingest found %d tables in %s — only the first %d are stored",
            len(groups), filename or "<document>", MAX_TABLES_PER_DOC)
        groups = groups[:MAX_TABLES_PER_DOC]
    out: list[Any] = []
    for parts in groups:
        try:
            out.append(table_explode.payload(parts, sources=sources))
        except ValueError:
            logger.warning("kb ingest skipped an unreadable table group on page %s",
                           parts[0].page if parts else "?", exc_info=True)
    return tuple(out)


def _section_for(page: int, sections: Sequence[Section]) -> int | None:
    """``section.ord`` of the section a table on ``page`` belongs to.

    The LAST section whose ``page_from`` is at or before the table's first page —
    the same "nearest heading above" rule the chunk writer applies, so a table and
    the prose around it cite the same breadcrumb (R-1: an annex rate must cite
    "Phụ lục 02", not the article that mentions it).
    """
    best: int | None = None
    for section in sections:
        start = section.page_from
        if start is None or int(start) > int(page):
            continue
        best = section.ord
    return best


def _title(table: Any, sections: Sequence[Section], doc_title: str) -> str:
    """A table's human label: its section breadcrumb, else the document title."""
    ord_ = _section_for(table.pages[0] if table.pages else 0, sections)
    for section in sections:
        if section.ord == ord_ and (section.section_path or "").strip():
            return section.section_path.strip()
    return str(doc_title or "")


def _source_hash(table: Any) -> str:
    """Hash of the table's rendered Markdown — changes iff the table's text changed."""
    return hashlib.sha256((table.markdown or "").encode("utf-8")).hexdigest()


def persist_tables(
    conn: Any, tenant_id: str, *, document_id: int, tables: Sequence[Any],
    sections: Sequence[Section] = (), section_ids: Mapping[int, int] | None = None,
    scope_ids: Sequence[int] = (), doc_title: str = "",
) -> dict[str, Any]:
    """Write ``tables`` into ``kb_table`` + ``kb_table_row``. Caller commits.

    Returns ``{"tables": n, "published": n, "quarantined": n, "rows": n}``. The
    status of each table is :func:`.table_verify.terminal_status` of its own verdict —
    this function cannot publish a table the gate held, nor quarantine one it passed.
    ``document_id`` names the ``table_key`` (``tbl-<doc>-p<page>-<index>``), so a
    re-ingest of the same document UPDATES its tables instead of duplicating them.
    """
    from . import table_explode, table_verify

    if not tables:
        return {"tables": 0, "published": 0, "quarantined": 0, "rows": 0}
    ids = dict(section_ids or {})
    counts = {"tables": 0, "published": 0, "quarantined": 0, "rows": 0}
    for index, table in enumerate(tables):
        page = table.pages[0] if table.pages else 0
        section_ord = _section_for(page, sections)
        rows = [row.as_row() for row in table.rows]
        table_verify.upsert_table(
            conn, tenant_id,
            table_key=table_explode.make_table_key(str(document_id), page=page, index=index),
            title=_title(table, sections, doc_title), verdict=table.verdict,
            section_id=ids.get(section_ord) if section_ord is not None else None,
            measure=table.header.measure, unit=table.header.unit, axes=list(table.axes),
            rows=rows, source_hash=_source_hash(table), scope_ids=scope_ids)
        counts["tables"] += 1
        counts["rows"] += len(rows)
        key = ("quarantined" if table.status == table_verify.STATUS_QUARANTINED
               else "published")
        counts[key] += 1
    logger.info(
        "kb ingest stored %d table(s) for document %s: %d published, %d quarantined, "
        "%d row(s)", counts["tables"], document_id, counts["published"],
        counts["quarantined"], counts["rows"])
    return counts


def clear_document_tables(cur: Any, document_id: int) -> None:
    """Drop this document's ``kb_table`` rows. Called BEFORE its sections are deleted.

    ``kb_table.section_id`` is ``ON DELETE NO ACTION``, so once ingest actually writes
    tables (this module) a re-ingest that deletes ``kb_section`` dies on
    ``kb_table_section_id_fkey`` — reproduced before this existed. Matched two ways: by
    the sections about to go, and by the ``tbl-<doc>-…`` key convention
    (:func:`.table_explode.make_table_key`) so a table parked with ``section_id`` NULL
    is cleared too. ``kb_table_row`` cascades. Fixed statement, no interpolation.
    """
    cur.execute("DELETE FROM kb_table WHERE section_id IN (SELECT id FROM kb_section "
                "WHERE document_id = %s) OR table_key LIKE 'tbl-' || %s || '-%%'",
                (document_id, document_id))


def verdicts_of(tables: Sequence[Any]) -> list[Any]:
    """The verdicts, for :func:`.doc_quality.record_table_flags` (one worklist)."""
    return [table.verdict for table in tables]


__all__ = ["MAX_TABLES_PER_DOC", "PDF_MAGIC", "clear_document_tables", "page_sources",
           "persist_tables", "read_tables", "verdicts_of"]
