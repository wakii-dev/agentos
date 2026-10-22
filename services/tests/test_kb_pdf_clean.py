"""PDF text-layer clean-up at KB ingest (spec kb-harness-hardening T-8 / R-9).

What was silently wrong
-----------------------
A PDF with a text layer went straight through ``onboarding/doc_parser._parse_pdf``
(pypdf, ``extract_text`` joined by newlines, ``tables: []``), so everything the page
*carries* was ingested as if it were policy:

A. the running header and footer landed in the text once per page, so retrieval
   matched them instead of the clause and the verifier could tie a claim to a header;
B. the portal download stamp ("FPT Retail <user> <timestamp>", drawn diagonally over
   the body) did the same, on every page of every downloaded file;
C. the table of contents repeated every heading of the document, as text;
D. a table arrived as a column of loose cell values with no row structure, so
   "30.000 đồng" lost the row that gave it meaning;
E. there were no page markers at all on this path, so ``kb_chunk.page_from`` stayed
   NULL and no citation could name a page.

Groups 1–5 below pin A–E through the real ``source_parse.to_markdown`` entry point,
so each is RED when the call site is reverted. Group 6 pins the SAFETY side — the
things the cleanup must never remove (a multi-page form's repeated labels, a short
document's header, the intake lane's behaviour) — and group 7 is the rule's own truth
table plus the deterministic TOC/diacritic handling that the fixtures cannot express.

The PDFs are built in-process with PyMuPDF (1.28.2). Their text is deliberately
ASCII: the built-in base-14 fonts mangle Vietnamese diacritics (verified —
"Điều" extracts as "·i·u"), and no Vietnamese-capable font ships with the library
(``pymupdf_fonts`` is not a dependency). Diacritic handling is therefore pinned at
unit level in group 7, on real Vietnamese strings, where no font is involved.
Nothing here touches a model, the network, S3 or the OCR branch.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import pdf_ocr, pdf_text, structure
from services.runtime.knowledge.source_parse import to_markdown

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

PDF_MIME = "application/pdf"
TENANT = "fptshop"

#: Page furniture of a real downloaded policy: a running header, a running footer and
#: the portal's diagonal stamp. All three repeat verbatim at the same spot.
HEADER = "FPT RETAIL - QUY DINH NOI BO"
FOOTER = "Ban hanh ngay 01/01/2026 - Tai lieu noi bo"
STAMP = "FPT Retail khoipd 2026-10-17 10:30"
TOC_TITLE = "MUC LUC"

#: Body lines, well above ``MIN_PDF_CHARS_PER_PAGE`` per page so every fixture takes
#: the TEXT-LAYER branch (the OCR gate is slice C's subject, not this one). The first
#: line is a MARKDOWN heading on purpose: ``structure.split_sections`` tracks
#: ``page_from`` per SECTION, and its Vietnamese ladder ("Điều") needs diacritics the
#: base-14 fonts cannot draw — a heading opens a section in any language, which is
#: what group 5 needs to see a per-page citation.
def _body(n: int) -> list[str]:
    return [
        f"## Dieu {n}. Pham vi va dieu kien ap dung",
        "Quy dinh nay ap dung cho toan bo nhan vien ky hop dong lao dong",
        f"voi cong ty, tinh tu ngay 01 thang 0{n} nam 2026 tro di.",
    ]


TABLE_ROWS = [
    ["Chuc danh", "Muc phu cap"],
    ["Nhan vien", "30.000 dong/ngay"],
    ["Truong nhom", "45.000 dong/ngay"],
]
#: Labels of a one-page-per-record FORM: the same horizontal text at the same body
#: position on every page. The cleanup must keep them (group 6) — dropping them would
#: leave the values with nothing to say what they are.
FORM_LABELS = ["Ho va ten:", "Bo phan:", "So tien de nghi:"]


# ── Fixture builder ──────────────────────────────────────────────────────────


def _pdf(specs: list[dict]) -> bytes:
    """A real PDF, one A4 page per entry. Recognised keys:

    ``body``      list of body lines, one text block from y=120
    ``header``    text drawn at y=40 (inside the top band)
    ``footer``    text drawn at y=820 (inside the bottom band)
    ``stamp``     text drawn diagonally (45°) at a fixed point, over the body
    ``toc``       ``[(title, page_no), …]`` rendered with dot leaders
    ``toc_title`` the TOC heading
    ``table``     rows of a bordered table (drawn grid — what ``find_tables`` reads)
    ``labels``    form labels, at identical positions on every page that has them
    """
    doc = pymupdf.open()
    for spec in specs:
        page = doc.new_page()
        if spec.get("header"):
            page.insert_text((72, 40), spec["header"], fontsize=9)
        if spec.get("footer"):
            page.insert_text((72, 820), spec["footer"], fontsize=8)
        if spec.get("toc_title"):
            page.insert_text((230, 120), spec["toc_title"], fontsize=14)
        for index, (title, page_no) in enumerate(spec.get("toc") or ()):
            page.insert_text((72, 160 + index * 20), f"{title} {'.' * 30} {page_no}",
                             fontsize=11)
        if spec.get("body"):
            page.insert_text((72, 240), spec["body"], fontsize=11)
        for index, label in enumerate(spec.get("labels") or ()):
            page.insert_text((72, 400 + index * 20), label, fontsize=11)
        if spec.get("table"):
            _draw_table(page, spec["table"])
        if spec.get("stamp"):
            writer = pymupdf.TextWriter(page.rect)
            writer.append(pymupdf.Point(140, 600), spec["stamp"], fontsize=18)
            writer.write_text(page, morph=(pymupdf.Point(140, 600), pymupdf.Matrix(45)),
                              color=(0.85, 0.85, 0.85))
    data = doc.tobytes()
    doc.close()
    return bytes(data)


def _draw_table(page, rows: list[list[str]]) -> None:
    """A bordered table: a drawn grid plus one text run per cell.

    The grid lines are what PyMuPDF's default ``find_tables`` strategy detects — an
    HTML table inserted with ``insert_htmlbox`` leaves no vector lines and is NOT
    found (verified 2026-10-17), which is why the fixture draws its own.
    """
    xs = [72, 260, 470]
    ys = [500 + 30 * index for index in range(len(rows) + 1)]
    for y in ys:
        page.draw_line(pymupdf.Point(xs[0], y), pymupdf.Point(xs[-1], y), width=0.8)
    for x in xs:
        page.draw_line(pymupdf.Point(x, ys[0]), pymupdf.Point(x, ys[-1]), width=0.8)
    for row_index, row in enumerate(rows):
        for col_index, cell in enumerate(row):
            page.insert_text((xs[col_index] + 5, ys[row_index] + 20), cell, fontsize=10)


def _furnished(pages: int = 3, **extra) -> bytes:
    """``pages`` pages of distinct body text, all wearing the same header + footer."""
    return _pdf([{"header": HEADER, "footer": FOOTER, "body": _body(n), **extra}
                 for n in range(1, pages + 1)])


def _parse(content: bytes, filename: str = "quydinh.pdf"):
    return to_markdown(content, filename, PDF_MIME, tenant_id=TENANT)


# ── Group 1: running header / footer (A) ─────────────────────────────────────


def test_a_header_and_footer_repeated_on_every_page_are_removed() -> None:
    """The template is printed BY the page, so it is not part of the document.

    RED when the call site is reverted: the pypdf text carries the header and the
    footer once per page (asserted below as the pre-condition).
    """
    content = _furnished(3)
    parsed = _parse(content)

    assert HEADER not in parsed.markdown
    assert FOOTER not in parsed.markdown
    for n in (1, 2, 3):                      # every body line survives, in order
        for line in _body(n):
            assert line in parsed.markdown
    assert parsed.markdown.index("Dieu 1.") < parsed.markdown.index("Dieu 3.")
    assert parsed.provenance is None         # still the text layer, publishable
    assert parsed.format_id == "pdf" and parsed.page_count == 3


def test_the_extractor_alone_would_have_ingested_the_furniture() -> None:
    """The pre-condition of the test above, measured on the same bytes: without the
    cleanup the header and footer arrive three times each."""
    from services.runtime.onboarding.doc_parser import parse_document_bytes

    raw = parse_document_bytes(_furnished(3), "quydinh.pdf")["content"]["text"]

    assert raw.count(HEADER) == 3
    assert raw.count(FOOTER) == 3


# ── Group 2: the diagonal download stamp (B) ─────────────────────────────────


def test_a_diagonal_stamp_repeated_at_one_spot_is_removed() -> None:
    """The portal stamp sits in the MIDDLE of the page, so the band rule cannot see
    it; it is caught by repetition at an identical position plus a writing direction
    that is not horizontal.

    RED when the call site is reverted (the stamp is in the pypdf text), and red
    under a mutation that drops the rotation half of ``furniture_eligible``.
    """
    parsed = _parse(_furnished(3, stamp=STAMP))

    assert STAMP not in parsed.markdown
    assert "FPT Retail" not in parsed.markdown
    for line in _body(2):
        assert line in parsed.markdown


def test_a_stamp_on_only_two_pages_of_a_long_file_is_kept() -> None:
    """Repetition on fewer than ``REPEAT_MIN_PAGES`` pages is a coincidence, not a
    template: the text stays, because deleting a line that might be content is the
    one failure this module must not have."""
    specs = [{"header": HEADER, "body": _body(n), "stamp": STAMP if n <= 2 else None}
             for n in range(1, 5)]

    parsed = _parse(_pdf(specs))

    assert parsed.markdown.count(STAMP) == 2
    assert HEADER not in parsed.markdown          # the header is on all four pages


# ── Group 3: table of contents (C) ───────────────────────────────────────────


TOC_ENTRIES = [("Phu luc B. Bieu mau de nghi", 9),
               ("Phu luc C. Danh muc chung tu", 11),
               ("Phu luc D. Mau bao cao thang", 13)]


def test_a_table_of_contents_page_is_dropped_and_keeps_its_page_marker() -> None:
    """Dot leader + page number is a TOC entry by SHAPE, not by meaning. The page
    marker stays so the pages after it keep the numbers the PDF gives them.

    RED when the call site is reverted: the entries and the heading are all in the
    pypdf text and there are no markers at all.
    """
    specs = [{"header": HEADER, "toc_title": TOC_TITLE, "toc": TOC_ENTRIES}]
    specs += [{"header": HEADER, "body": _body(n)} for n in (2, 3)]

    parsed = _parse(_pdf(specs))

    assert "Phu luc B" not in parsed.markdown      # entries gone
    assert "Phu luc C" not in parsed.markdown
    assert "." * 10 not in parsed.markdown         # no dot leaders left
    assert TOC_TITLE not in parsed.markdown        # its heading went with them
    assert parsed.page_markers == (1, 2, 3)        # page 1 still exists, empty
    assert "<!-- page: 1 -->" in parsed.markdown
    for line in _body(2):
        assert line in parsed.markdown


def test_a_page_that_mixes_a_short_toc_with_real_text_keeps_the_text() -> None:
    """Below ``TOC_MIN_ENTRIES`` the page is not a TOC: only the two entries (dot
    leader shape) go, the clause stays. The whole page is never dropped."""
    specs = [{"header": HEADER, "toc": TOC_ENTRIES[:2], "body": _body(1)}]
    specs += [{"header": HEADER, "body": _body(n)} for n in (2, 3)]

    parsed = _parse(_pdf(specs))

    assert "Phu luc B" not in parsed.markdown
    assert "." * 10 not in parsed.markdown
    for line in _body(1):
        assert line in parsed.markdown


# ── Group 4: tables → Markdown (D) ───────────────────────────────────────────


def test_a_bordered_table_becomes_one_markdown_table() -> None:
    """``find_tables`` + ``Table.to_markdown`` give the row structure back, and the
    loose cell lines inside the table are dropped so no value is stored twice.

    RED when the call site is reverted: pypdf reports ``tables: []`` and the cells
    arrive as separate lines with no pipes anywhere.
    """
    specs = [{"header": HEADER, "body": _body(n),
              "table": TABLE_ROWS if n == 2 else None} for n in (1, 2, 3)]

    parsed = _parse(_pdf(specs))

    assert "|Chuc danh|Muc phu cap|" in parsed.markdown
    assert "|Nhan vien|30.000 dong/ngay|" in parsed.markdown
    assert "|---|---|" in parsed.markdown
    assert parsed.markdown.count("30.000 dong/ngay") == 1      # not duplicated
    assert parsed.markdown.count("Truong nhom") == 1


def test_the_table_survives_chunking_as_one_block() -> None:
    """The splitter must see a table, not loose lines: a half table is unusable as
    evidence, which is why ``structure`` keeps such a block atomic."""
    specs = [{"header": HEADER, "body": _body(n),
              "table": TABLE_ROWS if n == 2 else None} for n in (1, 2, 3)]

    parsed = _parse(_pdf(specs))
    _, chunks = structure.split_document(parsed.markdown)

    holding = [c for c in chunks if "|Nhan vien|30.000 dong/ngay|" in c.text]
    assert len(holding) == 1
    assert "|Chuc danh|Muc phu cap|" in holding[0].text     # header row stayed with it


# ── Group 5: page markers → page_from (E) ────────────────────────────────────


def test_every_chunk_gets_the_page_it_came_from() -> None:
    """The R-9 reason for the markers: a citation that can name a page.

    RED when the call site is reverted — without markers ``page_from`` is None for
    every chunk of every text-layer PDF, which is the state this closes.
    """
    parsed = _parse(_furnished(3))
    sections, chunks = structure.split_document(parsed.markdown)

    assert parsed.page_markers == (1, 2, 3)
    assert chunks and all(chunk.page_from is not None for chunk in chunks)
    for n in (1, 2, 3):
        pages = {c.page_from for c in chunks if f"Dieu {n}." in c.text}
        assert pages == {n}, f"Dieu {n} should be cited on page {n}, got {pages}"
    assert all(section.page_from is not None for section in sections)


def test_the_markers_are_not_part_of_the_stored_text() -> None:
    """``split_sections`` strips them, so a chunk never shows markup to a reader."""
    parsed = _parse(_furnished(3))
    _, chunks = structure.split_document(parsed.markdown)

    assert all("<!-- page:" not in chunk.text for chunk in chunks)


# ── Group 6: what the cleanup must NEVER remove ──────────────────────────────


def test_a_multi_page_form_keeps_its_repeated_labels() -> None:
    """One record per page: the SAME horizontal labels at the SAME body positions on
    every page. Repetition alone would delete them and leave the values meaningless,
    so horizontal text is only ever dropped inside the header/footer band.

    No-regress pin: green before and after. RED under a mutation that drops the
    ``furniture_eligible`` condition from ``_furniture``.
    """
    specs = [{"header": HEADER, "labels": FORM_LABELS, "body": _body(n)}
             for n in (1, 2, 3)]

    parsed = _parse(_pdf(specs), "phieu-de-nghi.pdf")

    for label in FORM_LABELS:
        assert parsed.markdown.count(label) == 3, label
    assert HEADER not in parsed.markdown        # the band rule still fires


def test_a_two_page_document_keeps_its_header() -> None:
    """``REPEAT_MIN_PAGES`` is 3: two pages are not evidence of a template, so a
    two-page file is left exactly as the extractor read it (minus nothing).

    No-regress pin for the rule's lower boundary.
    """
    parsed = _parse(_furnished(2))

    assert parsed.markdown.count(HEADER) == 2
    assert parsed.page_markers == (1, 2)        # markers are emitted regardless


def test_a_pdf_pymupdf_cannot_read_keeps_the_extractor_text(monkeypatch) -> None:
    """Degrade, never lose the document: if the positioned read fails the caller gets
    the pypdf text that is ingested today — with a warning, not an exception."""
    def _boom(content, filename):
        raise pdf_ocr.OcrUnavailable("no pymupdf", reason="pymupdf_missing")

    monkeypatch.setattr(pdf_ocr, "open_pdf", _boom)

    parsed = _parse(_furnished(3))

    for line in _body(1):
        assert line in parsed.markdown
    assert HEADER in parsed.markdown            # uncleaned — today's behaviour
    assert parsed.page_markers == ()            # and today's lack of markers
    assert parsed.provenance is None


def test_spacing_repair_still_runs_after_the_cleanup() -> None:
    """Order matters: the clean-up produces the text, ``text_repair`` mends the
    syllables the producer split (R-12 stays in force on this branch)."""
    broken = ["Nhan vien chinh th uc duoc huong phu cap an trua hang thang",
              "theo muc do cong ty cong bo cho tung chuc danh cu the."]
    specs = [{"header": HEADER, "body": broken + _body(n)} for n in (1, 2, 3)]

    parsed = _parse(_pdf(specs))

    assert "chinh thuc" in parsed.markdown
    assert "chinh th uc" not in parsed.markdown


def test_the_intake_lane_parser_is_untouched() -> None:
    """``onboarding/doc_parser`` is shared with the workflow-creation (intake) lane,
    which must keep reading a PDF exactly as before. The clean-up is a KB-only step
    the KB path calls — this is RED if it is ever moved into the shared parser."""
    from services.runtime.onboarding.doc_parser import parse_document_bytes

    result = parse_document_bytes(_furnished(3), "brd.pdf")

    assert result["ok"] and result["metadata"]["format"] == "pdf"
    assert result["content"]["tables"] == []            # unchanged shape
    assert result["content"]["text"].count(HEADER) == 3  # unchanged content
    assert "<!-- page:" not in result["content"]["text"]


# ── Group 7: the rules themselves (truth table + diacritics) ─────────────────


def _run(text: str, *, x: float = 72.0, y: float = 300.0, band: bool = False,
         horizontal: bool = True) -> pdf_text._Run:
    """One positioned line, built directly — the fixtures cannot express a 150-char
    line or Vietnamese diacritics (base-14 fonts), and the rule is worth pinning on
    its own."""
    return pdf_text._Run(
        text=text, key=(text, round(x / pdf_text.POSITION_TOLERANCE_PT),
                        round(y / pdf_text.POSITION_TOLERANCE_PT)),
        bbox=(x, y, x + 100.0, y + 12.0),
        furniture_eligible=bool(band or not horizontal),
    )


def _pages(runs_per_page: list[list[pdf_text._Run]]) -> tuple[pdf_text._Page, ...]:
    return tuple(pdf_text._Page(number=index + 1, blocks=(tuple(runs),), tables=())
                 for index, runs in enumerate(runs_per_page))


def test_the_furniture_rule_needs_repetition_position_and_brevity() -> None:
    """All four conditions, in one place (``_furniture``):

    * ``band``     — in the top/bottom band, or rotated (a stamp);
    * ``>= 3``     — on at least ``REPEAT_MIN_PAGES`` pages;
    * ``>= half``  — on at least half of the document's pages;
    * ``<= 120``   — short; a repeated paragraph is content.
    """
    long_line = "x" * (pdf_text.FURNITURE_MAX_CHARS + 1)
    pages = _pages([
        [_run(HEADER, y=20.0, band=True), _run(STAMP, horizontal=False),
         _run("Ho va ten:"), _run(long_line, y=20.0, band=True), _run("rieng trang 1")]
        for _ in range(3)
    ] + [[_run("rieng trang 4")]])
    keys = {key[0] for key in pdf_text._furniture(pages)}

    assert HEADER in keys                       # band + 3 of 4 pages + short
    assert STAMP in keys                        # rotated anywhere on the page
    assert "Ho va ten:" not in keys             # horizontal body text: never
    assert long_line not in keys                # too long to be furniture
    assert "rieng trang 1" not in keys          # not repeated at all


def test_a_line_on_too_few_pages_of_a_long_document_is_not_furniture() -> None:
    """Three pages out of ten is not a template (``>= half`` fails)."""
    pages = _pages([[_run(FOOTER, y=820.0, band=True)] if index < 3 else [_run("body")]
                    for index in range(10)])

    assert pdf_text._furniture(pages) == frozenset()


def test_the_same_text_at_a_different_position_is_not_the_same_run() -> None:
    """Position is part of the key: a heading that moves down the page between pages
    is content that recurs, not a stamp burnt at one spot."""
    pages = _pages([[_run(HEADER, y=20.0 + 50 * index, band=True)] for index in range(3)])

    assert pdf_text._furniture(pages) == frozenset()


def test_the_toc_title_is_recognised_with_vietnamese_diacritics() -> None:
    """A tab-aligned TOC leaves no dots in the text layer, so the literal title plus
    entries that end in nothing but a page number identify the page. The comparison
    is accent-folded, which is why the real heading "MỤC LỤC" matches."""
    entries = [_run("Điều 1. Phạm vi áp dụng    2"),
               _run("Điều 2. Mức phụ cấp    5"),
               _run("Điều 3. Hiệu lực thi hành    8")]

    assert pdf_text._is_toc_page([_run("MỤC LỤC"), *entries]) is True
    assert pdf_text._is_toc_page([_run("Mục lục"), *entries]) is True
    assert pdf_text._is_toc_page(entries) is False          # no title, no dots
    assert pdf_text._is_toc_page([_run("MỤC LỤC"), entries[0]]) is False  # too few


def test_dot_leader_entries_alone_identify_a_toc_page() -> None:
    """The shape carries it even with no heading at all (a TOC continued onto a
    second page), and three is the floor."""
    leaders = [_run(f"Điều {n}. Noi dung {'.' * 20} {n + 1}") for n in (1, 2, 3)]

    assert pdf_text._is_toc_page(leaders) is True
    assert pdf_text._is_toc_page(leaders[:2]) is False


def test_a_clause_that_merely_ends_in_a_number_is_not_a_toc_entry() -> None:
    """Without the TOC title the number-tail shape decides nothing — half the clauses
    in a policy end in a figure."""
    clauses = [_run("Muc phu cap toi da moi thang la 450"),
               _run("Thoi han thanh toan la 15"),
               _run("So ngay nghi phep nam la 12")]

    assert pdf_text._is_toc_page(clauses) is False


def test_a_dot_leader_toc_sharing_a_page_keeps_clauses_that_end_in_a_number() -> None:
    """The WEAK number-tail shape may only drop a line on a page identified as a TOC
    by its TITLE — never on a dot-leader page.

    A dot-leader TOC long enough to classify the page (``TOC_MIN_ENTRIES``) can sit
    above real text: an annex index, or a TOC that runs out mid-page. Its entries are
    already removed by their OWN shape. Letting the number rule fire there as well
    deletes "Muc phu cap toi da moi thang la 450" — content loss with nothing
    failing loudly, the class this spec exists to close.

    RED when ``_drop``'s number arm stops being gated on ``toc_numbers``.
    """
    leaders = [_run(f"Dieu {n}. Noi dung {'.' * 20} {n + 1}") for n in (1, 2, 3)]
    clause = _run("Muc phu cap toi da moi thang la 450")
    runs = [*leaders, clause]

    assert pdf_text._is_toc_page(runs) is True        # the page IS read as a TOC
    assert pdf_text._toc_by_title(runs) is False      # but not by its title

    kept = [r.text for r in runs
            if not pdf_text._drop(r, furniture=frozenset(), is_toc=True,
                                  toc_numbers=pdf_text._toc_by_title(runs))]

    assert kept == [clause.text]                      # entries gone, clause stays


def test_a_tab_aligned_toc_still_loses_its_numbered_entries() -> None:
    """The other half of the same rule: with the literal title present the number
    tail IS the entry shape, so those lines (and the title) go.

    RED if ``toc_numbers`` is hard-wired to ``False`` — the tab-aligned TOC would
    then survive into the chunks and repeat every heading of the document.
    """
    runs = [_run("MUC LUC"),
            _run("Dieu 1. Pham vi ap dung    2"),
            _run("Dieu 2. Muc phu cap    5"),
            _run("Dieu 3. Hieu luc thi hanh    8")]

    assert pdf_text._toc_by_title(runs) is True

    kept = [r.text for r in runs
            if not pdf_text._drop(r, furniture=frozenset(), is_toc=True,
                                  toc_numbers=True)]

    assert kept == []
