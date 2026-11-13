"""The parse step a fixture pack stands in for (R-12 — `text_repair`).

A pack seeds straight into ``KnowledgeIngestor.ingest_document``
(:func:`~.kb_golden_synth_pack.seed`), so its markdown never passes
``knowledge/source_parse.to_markdown`` — the single point where a real PDF's
split syllables are rejoined before anything is stored. Until this module
existed the pack therefore modelled a corpus that cannot exist: broken text that
no parse step had ever touched. After R-12 the publish gate HELD that fixture
(``incomplete`` / ``incomplete_broken_text``), which is the gate working — the
pack's expectation was the stale part (handoff ``…-stage-2-2E.md`` §7.3).

:func:`parsed_markdown` makes the pack model the post-R-12 corpus by calling the
ONE canonical repair (``text_repair.repair_spacing``). No rule is re-implemented
here: the vocabularies, the forward-before-backward order and the single-space
guard all stay in ``knowledge/text_repair``.

**Deliberately NOT mirrored: the PDF-branch refusal.**
``source_parse._repaired_pdf_text`` raises ``SourceParseError(code="broken_text")``
when ``joins / word_tokens`` exceeds ``BROKEN_RATIO_MAX``. That branch is keyed on
the SOURCE FORMAT of a real file, and a pack has no file — its YAML markdown
stands for text a parser already returned. A refusal is also unrepresentable
here: a refused upload leaves **no document**, so modelling it would mean
deleting a fixture rather than holding one. The ratio would mislead anyway,
because it measures DENSITY: the pack's broken fixture is 33 word tokens long, so
its 5 repairable splits read as 15 %, while the same 5 splits in a real
2 000-token PDF read as 0,25 % — the live documents the repair actually mended
measured 1,2–4,9 % (handoff ``…-2E.md`` §2).

**What is NOT bypassed:** the write-time gate. ``doc_ingest.mark_ready`` →
``doc_quality`` re-measures the STORED text on every terminal path, so a document
the repair cannot mend, or one that delegates its substance to an appendix that
was never ingested (R-8), is still held ``incomplete`` and still excluded from
retrieval. The pack proves that from both sides: one fixture goes ``ready``
because the repair fixed it, one stays held because nothing can.
"""
from __future__ import annotations

import functools
import hashlib
import re
from pathlib import Path
from typing import Any


def parsed_markdown(markdown: object) -> str:
    """``markdown`` as the production parse path would have returned it.

    Idempotent (``text_repair`` is), so loading a pack twice — or a pack whose
    YAML is already clean — is byte-for-byte stable. 34 of the 35 benchmark
    documents are returned unchanged; see
    ``test_kb_retrieval_bench.py::test_the_pack_passes_the_same_text_repair_as_a_real_pdf``,
    which pins exactly which one moves so a corrupted cell or author text in a
    future fixture cannot slip through as "the repair did it".
    """
    from services.runtime.knowledge.text_repair import repair_spacing

    return repair_spacing(str(markdown)).text


#: A Markdown pipe-table row: ``| cell | cell |``.
_PIPE_ROW = re.compile(r"^\s*\|(?P<cells>.+)\|\s*$")
#: The ``|---|:--:|`` separator under a pipe-table header.
_PIPE_RULE = re.compile(r"^[\s|:-]+$")
#: Trailer ``/ID`` of a freshly written PDF — PyMuPDF derives it from the clock,
#: so it is pinned to keep :func:`source_file` byte-stable.
_PDF_ID = re.compile(rb"/ID\s*\[\s*<[0-9A-Fa-f]*>\s*<[0-9A-Fa-f]*>\s*\]")
#: The repo's own Vietnamese-capable font (already tracked for report rendering,
#: SIL OFL — see the ``OFL.txt`` beside it). The PyMuPDF base-14 fonts have no
#: Vietnamese glyphs, and a fixture table whose keys read ``H·ng m·c`` instead of
#: ``Hạng mục`` would feed ``kb_table`` corrupted row keys — a worse corpus
#: defect than the missing table it is meant to fix.
_FONT = (Path(__file__).resolve().parents[2]
         / "report_delivery" / "assets" / "NotoSans-Regular.ttf")


def markdown_grid(markdown: str) -> list[list[str]]:
    """The first Markdown pipe table of ``markdown`` as rows of cells, or ``[]``.

    The authored Markdown is the ONE place a fixture's table is written, so the
    grid is read back out of it rather than declared a second time in YAML: a
    document cannot then disagree with its own table.
    """
    grid: list[list[str]] = []
    for line in (markdown or "").splitlines():
        match = _PIPE_ROW.match(line)
        if match is None:
            if grid:
                break                       # the table ended
            continue
        if _PIPE_RULE.match(line):
            continue                        # header rule carries no cells
        grid.append([cell.strip() for cell in match.group("cells").split("|")])
    return grid


def source_file(key: str, title: str, markdown: str) -> dict[str, Any]:
    """``ingest_document`` kwargs for the SOURCE FILE a table document needs.

    ``{}`` for a document with no table — nothing changes for it. For one that
    has a table, a one-page PDF whose cells are ruled, plus the object key and
    mime type the reader dispatches on (TD-0540).

    Why a file at all: ``ingest_document`` fills ``kb_table`` only when given
    ``source_bytes``, because a grid exists in the source file and not in the
    Markdown, and ``table_ingest.read_tables`` reads a grid out of a PDF only.
    This pack had no file to give — see the module docstring above, "a pack has
    no file" — so every golden table arrived as flattened prose, ``kb_table``
    stayed empty across the whole golden lane, and two
    ``kb_feedback_regression`` rows sat on ``blocked_on_corpus`` waiting for a
    table row that could never appear. R-31 needs the same rows to measure
    ``tool_grounded`` at all.

    So the pack draws the file it was missing, and the bytes then travel the SAME
    production path as a real upload: ruling lines are the geometry
    ``find_tables`` detects, nothing is mocked and no second ingest path is
    opened. Deterministic — metadata is cleared and the trailer id pinned, so the
    same Markdown yields the same bytes and a re-seed cannot move a hash.
    """
    import pymupdf

    grid = markdown_grid(markdown)
    if not grid:
        return {}
    columns = max(len(row) for row in grid)
    left, top, cell_w, cell_h = 14.0, 60.0, 150.0, 26.0
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=28.0 + cell_w * columns,
                            height=2 * top + cell_h * len(grid))
        write = functools.partial(page.insert_text, fontname="noto",
                                  fontfile=str(_FONT))
        write((left, 40), title or key, fontsize=12)
        for r, row in enumerate(grid):
            for c, cell in enumerate(row):
                write((left + c * cell_w + 4, top + r * cell_h + 17), cell,
                      fontsize=9)
        for r in range(len(grid) + 1):      # ruling lines = the grid geometry
            page.draw_line((left, top + r * cell_h),
                           (left + cell_w * columns, top + r * cell_h))
        for c in range(columns + 1):
            page.draw_line((left + c * cell_w, top),
                           (left + c * cell_w, top + cell_h * len(grid)))
        doc.set_metadata({})                # no creation date in the bytes
        pinned = hashlib.sha256(key.encode()).hexdigest()[:32].upper().encode()
        return {"source_bytes": _PDF_ID.sub(b"/ID[<" + pinned + b"><" + pinned
                                            + b">]", bytes(doc.tobytes())),
                "object_key": f"{key}.pdf", "mime_type": "application/pdf"}
    finally:
        doc.close()


__all__ = ["markdown_grid", "parsed_markdown", "source_file"]
