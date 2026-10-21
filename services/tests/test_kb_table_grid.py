"""T-10 of ``docs/specs/kb-harness-wave-3.html`` — the table GRID layer (R-1).

Red-when-removed map (each class fails if its half of T-10 is reverted):

* ``TestRawGrid`` — put ``fill_empty`` back and the fixture's rate row reads
  ``|4|4|60.000|70.000|``: the employee's LEVEL served as a rate. That is defect #33,
  reproduced here on a drawn table, and ``value_num == 4`` is the exact assertion the
  spec's verification table asks for.
* ``TestWatermarkStripping`` — drop the furniture filter from the grid layer and the
  same cells arrive as ``150.000 Retail`` / ``4 FPT``, which the T-5 gate quarantines.
  This is the half T-5 proved the flip alone could not do: 286 findings survived it on
  the real corpus and 5 of doc 227's 6 tables still failed.
* ``TestMergeResolution`` — a value spreads only where the document drew the cell:
  DOWN a vertical merge (so the rate is readable on every level) and never SIDEWAYS
  (which is the whole difference from ``fill_empty``).
* ``TestHeader`` — tiers are counted from the grid, not from ``Table.header.external``
  (PyMuPDF reports ``external`` for this fixture and for both doc-227 annex grids);
  a measure column is declared only when every value in it reads as a number.
* ``TestExplode`` — one row per coordinate, list cells exploded by bullet shape only,
  and a page-break row inheriting the coordinate left behind on the previous page.
* ``TestMarkdown`` — the rendered block stays byte-compatible with
  ``Table.to_markdown()``'s shape (``|a|b|``, ``|---|---|``), so no already-ingested
  table moves, and an empty header cell is NOT filled with the library's ``Col3``.
* ``TestSheetLane`` — the workbook lane produces the SAME grid shape, so one pipeline
  serves both and ``None`` means "empty" on both sides.
* ``TestStore`` (real PG) — the end-to-end acceptance in test form: the pipeline's
  rows reach ``kb_table_row`` with ``status='published'`` and the merged rate's
  ``value_num`` is the rate, not the level.

The fixture is a REAL PDF drawn here (``_pdf``), because every rule in
:mod:`~services.runtime.knowledge.table_grid` reads geometry: a merged cell is a
missing grid line, and the stamp is a rotated text run repeated at one spot. Text is
ASCII: PyMuPDF's base-14 fonts cannot draw Vietnamese diacritics (``pymupdf_fonts`` is
not a dependency), and no rule in this layer reads meaning, so the language of the
fixture is irrelevant to what it pins.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import (
    pdf_text, sheet_markdown, table_explode, table_grid, table_header,
    table_verify as tv)

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

TENANT = "fptshop"

#: The portal's download stamp: rotated, grey, at the same point on every page — and
#: drawn right across the table, which is how its fragments end up inside cells.
STAMP = "FPT Retail khoipd 2026-10-19 08:04:13"

#: Column / row grid lines of the rate table. Four columns, two header tiers, two
#: data rows — the shape of doc 227's annex, scaled down.
XS = (72.0, 172.0, 272.0, 372.0, 472.0)
YS = (300.0, 330.0, 360.0, 390.0, 420.0)

#: A list cell, written the way the real annex writes one: tick-separated entries,
#: each a label and a comma list. ``5,000,000`` is in there on purpose — a comma
#: split must never shred a number.
LIST_CELL = ("Gom cac Phuong thuoc cac Thanh pho "
             "✓ Ha Noi: Phuong A, Phuong B, Phuong C "
             "✓ Hai Phong: Phuong D, Phuong E")


def _hline(page, y: float, spans: tuple[tuple[float, float], ...]) -> None:
    for x0, x1 in spans:
        page.draw_line(pymupdf.Point(x0, y), pymupdf.Point(x1, y), width=0.8)


def _vline(page, x: float, spans: tuple[tuple[float, float], ...]) -> None:
    for y0, y1 in spans:
        page.draw_line(pymupdf.Point(x, y0), pymupdf.Point(x, y1), width=0.8)


def _rate_table(page) -> None:
    """A bordered rate grid with THREE merges, each a deliberately missing line.

    * the stub ``Cap can bo`` spans both header tiers (no line at ``YS[1]`` under it);
    * the tier-1 label spans columns 1–3 (no verticals above ``YS[1]``);
    * the ``Nhom 1`` rate spans both data rows (no line at ``YS[3]`` across it) —
      which is how doc 227 states one rate for every level, and what ``fill_empty``
      turned into the level repeated four times.
    """
    _hline(page, YS[0], ((XS[0], XS[4]),))
    _hline(page, YS[1], ((XS[1], XS[4]),))
    _hline(page, YS[2], ((XS[0], XS[4]),))
    _hline(page, YS[3], ((XS[0], XS[1]), (XS[2], XS[4])))
    _hline(page, YS[4], ((XS[0], XS[4]),))
    _vline(page, XS[0], ((YS[0], YS[4]),))
    _vline(page, XS[1], ((YS[0], YS[4]),))
    _vline(page, XS[2], ((YS[1], YS[4]),))
    _vline(page, XS[3], ((YS[1], YS[4]),))
    _vline(page, XS[4], ((YS[0], YS[4]),))
    for x, y, text in (
        (XS[0], YS[0], "Cap can bo"), (XS[1], YS[0], "Phu cap (VND/ngay)"),
        (XS[1], YS[1], "Nhom 1"), (XS[2], YS[1], "Nhom 2"), (XS[3], YS[1], "Nhom 3"),
        (XS[0], YS[2], "7 tro len"), (XS[1], YS[2], "150.000"),
        (XS[2], YS[2], "160.000"), (XS[3], YS[2], "170.000"),
        (XS[0], YS[3], "4"), (XS[2], YS[3], "60.000"), (XS[3], YS[3], "70.000"),
    ):
        page.insert_text((x + 4, y + 20), text, fontsize=9)


def _list_table(page, *, header: bool) -> None:
    """A 3-column list grid at fixed x positions.

    ``header=False`` is the CONTINUATION page: same columns, no column names and no
    key cells — the coordinate stayed behind on the previous page, which is exactly
    how doc 227 carries its group list from page 6 to page 7.
    """
    xs = (XS[0], XS[0] + 40, XS[0] + 120, XS[4])
    ys = (500.0, 530.0, 570.0)
    for y in ys:
        _hline(page, y, ((xs[0], xs[-1]),))
    for x in xs:
        _vline(page, x, ((ys[0], ys[-1]),))
    if header:
        for index, text in enumerate(("STT", "Nhom", "Dia ban")):
            page.insert_text((xs[index] + 4, ys[0] + 20), text, fontsize=9)
        page.insert_text((xs[0] + 4, ys[1] + 20), "1", fontsize=9)
        page.insert_text((xs[1] + 4, ys[1] + 20), "Nhom 1", fontsize=9)
        page.insert_text((xs[2] + 4, ys[1] + 20), LIST_CELL, fontsize=7)
        return
    page.insert_text((xs[2] + 4, ys[0] + 20), LIST_CELL, fontsize=7)


def _pdf(*, pages: int = 4, rate_page: int = 2, list_pages: tuple[int, ...] = (),
         stamp: bool = True) -> bytes:
    """A real multi-page PDF. ``rate_page`` / ``list_pages`` are 1-based."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 120), f"## Dieu {number}. Pham vi ap dung", fontsize=11)
        page.insert_text((72, 150), "Quy dinh nay ap dung cho nhan vien cong ty.",
                         fontsize=11)
        if number == rate_page:
            _rate_table(page)
        if number in list_pages:
            # The CONTINUATION page leaves the key cells empty — the coordinate
            # stayed behind on the previous page.
            _list_table(page, header=number == list_pages[0])
        if stamp:
            writer = pymupdf.TextWriter(page.rect)
            writer.append(pymupdf.Point(150, 420), STAMP, fontsize=16)
            writer.write_text(page, morph=(pymupdf.Point(150, 420),
                                           pymupdf.Matrix(45)),
                              color=(0.8, 0.8, 0.8))
    content = bytes(doc.tobytes())
    doc.close()
    return content


def _sources(content: bytes) -> dict[int, str]:
    doc = pymupdf.open(stream=content, filetype="pdf")
    try:
        return {n + 1: (doc.load_page(n).get_text("text") or "")
                for n in range(doc.page_count)}
    finally:
        doc.close()


def _rate_grid(content: bytes | None = None) -> table_grid.GridTable:
    tables = table_grid.document_tables(content or _pdf(), "fixture.pdf")
    return next(t for t in tables if t.col_count == 4)


def _unfiltered(content: bytes, page: int = 2) -> table_grid.GridTable:
    """The same table read WITHOUT the furniture filter (the reverted state)."""
    doc = pymupdf.open(stream=content, filetype="pdf")
    try:
        return table_grid.page_tables(doc.load_page(page - 1), number=page)[0]
    finally:
        doc.close()


def _filled(grid) -> list[list[str | None]]:
    """``fill_empty=True``, reproduced: copy left→right, then top→bottom.

    Verbatim from ``pymupdf.table.Table.to_markdown`` (1.28.2) — the behaviour this
    task removes, kept here so the test can show what it did.
    """
    out = [list(row) for row in grid]
    rows, cols = len(out), max((len(r) for r in out), default=0)
    for row in out:
        for i in range(len(row) - 1):
            if row[i + 1] is None:
                row[i + 1] = row[i]
    for i in range(cols):
        for j in range(rows - 1):
            if i < len(out[j + 1]) and out[j + 1][i] is None and i < len(out[j]):
                out[j + 1][i] = out[j][i]
    return out


# ── the grid itself ──────────────────────────────────────────────────────────


class TestRawGrid:
    """``None`` stays ``None``: an empty cell is data, not an invitation to invent."""

    def test_an_unmerged_position_keeps_none_instead_of_the_cell_to_its_left(self):
        table = _rate_grid()

        assert table.grid[3][0] == "4", "the level is in its own cell"
        assert table.grid[3][1] is None, "the merged rate has no cell on this row"
        assert table.grid[0][2] is None and table.grid[0][3] is None, "tier-1 colspan"

    def test_fill_empty_would_serve_the_level_as_the_rate(self):
        """Defect #33 on this fixture — and the spec's own red-when-removed line.

        ``gỡ fill_empty=False ⇒ value_num == 4``: with the old rendering the level
        ``4`` lands in the rate column and the verifier reads it as a number.
        """
        table = _rate_grid()

        broken = _filled(table.grid)

        assert broken[3][1] == "4", "left→right copy puts the LEVEL in the rate column"
        assert tv.verify_grid(
            broken, source_text="4", grid_source=tv.GRID_SOURCE_RAW,
            measure_columns=(1,), measure_kind="money", header_rows=2,
        ).reasons, "the T-5 gate catches it — but only because T-10 kept None as None"
        assert table.resolved[3][1] == "150.000", "the document's own rate instead"

    def test_the_hand_assembled_cell_is_the_librarys_cell(self):
        """Parity with ``extract_cells`` — the deltas are named, not accidental.

        Re-measured on doc 227 with the filter OFF: 92 of 94 cells are byte-identical
        to ``extract_cells``; the two that differ each pick up ONE more stamp glyph
        at a cell border, because :data:`table_grid.CHAR_IN_CELL_BY_MIDPOINT` is the
        more inclusive of the library's two rules — and both are removed again by the
        furniture filter on the real path. Pinned here on a stamp-free fixture so a
        future edit to the assembler cannot drift from PyMuPDF silently.
        """
        from pymupdf.table import extract_cells

        content = _pdf(stamp=False)
        doc = pymupdf.open(stream=content, filetype="pdf")
        try:
            page = doc.load_page(1)
            table = page.find_tables().tables[0]
            library = [[None if cell is None
                        else extract_cells(table.textpage, cell, markdown=False)
                        for cell in row.cells] for row in table.rows]
            mine = table_grid.page_tables(page, number=2)[0]
        finally:
            doc.close()
        flat_library = sorted(tv.fold(c) for row in library for c in row if c)
        flat_mine = sorted(tv.fold(c) for row in mine.grid for c in row if c)
        assert flat_mine == flat_library

    def test_a_ruled_but_empty_layout_box_is_not_reported_as_a_table(self):
        assert table_grid.document_tables(_pdf(rate_page=0), "empty.pdf") == ()


class TestWatermarkStripping:
    """The half T-5 proved the flip alone could not do (handoff §6)."""

    def test_the_stamp_fragment_never_reaches_the_cell(self):
        content = _pdf()

        table = _rate_grid(content)

        assert table.stripped_lines > 0, "the stamp crossed the table"
        assert table.grid[2][1] == "150.000"
        assert table.grid[3][0] == "4"
        assert not any("Retail" in (cell or "") for row in table.grid for cell in row)

    def test_without_the_filter_the_same_table_is_quarantined(self):
        """RED when the grid-layer filter is reverted."""
        content = _pdf()

        damaged = _unfiltered(content)

        debris = [cell for row in damaged.grid for cell in row
                  if cell and ("Retail" in cell or "FPT" in cell)]
        assert debris, "the stamp lands in cells when the filter is gone"
        verdict = tv.verify_grid(damaged.grid, source_text=_sources(content)[2],
                                 grid_source=tv.GRID_SOURCE_RAW, header_rows=2)
        assert verdict.status() == tv.STATUS_QUARANTINED
        assert tv.REASON_CELL_NOT_IN_SOURCE in verdict.reasons

    def test_the_filter_asks_pdf_texts_own_rule_what_furniture_is(self):
        """One rule, one owner: the key is :func:`pdf_text.line_key`, and the stamp
        is identified by the SAME set that removes it from body text."""
        content = _pdf()

        keys = pdf_text.furniture_keys(content, "fixture.pdf")

        assert any(key[0] == STAMP for key in keys)
        assert pdf_text.line_key(STAMP, (150.0, 420.0)) == (
            STAMP, round(150.0 / pdf_text.POSITION_TOLERANCE_PT),
            round(420.0 / pdf_text.POSITION_TOLERANCE_PT))

    def test_a_document_pymupdf_cannot_read_strips_nothing_instead_of_failing(self):
        assert pdf_text.furniture_keys(b"not a pdf", "broken.pdf") == frozenset()


class TestMergeResolution:
    """A value spreads where the document drew the cell — nowhere else."""

    def test_a_vertical_merge_is_readable_on_every_row_it_covers(self):
        table = _rate_grid()

        assert table.resolved[3][1] == "150.000", "the rate applies to level 4 too"
        assert table.resolved[1][0] == "Cap can bo", "the stub spans both tiers"

    def test_a_key_is_never_copied_into_the_column_beside_it(self):
        table = _rate_grid()

        assert table.resolved[3][0] == "4"
        assert table.resolved[3][1] != "4", "this is the fill_empty bug"
        assert table.resolved[3][2] == "60.000" and table.resolved[3][3] == "70.000"

    def test_a_long_merged_cell_is_rendered_once_and_resolved_everywhere(self):
        """:data:`table_grid.MARKDOWN_SPAN_MAX_CHARS` — measured on doc 227, whose
        three merged notes multiplied the stored chunk 2.1×."""
        note = "x" * (table_grid.MARKDOWN_SPAN_MAX_CHARS + 1)
        grid = (("k", "v"), (None, None))
        resolved = (("k", note), ("k", note))
        built = table_grid.GridTable(
            page=1, bbox=(0.0, 0.0, 1.0, 1.0), grid=grid, resolved=resolved,
            origins=((None, None), (None, None)), pymupdf_header_rows=1)

        assert built.display[1][1] == "", "a paragraph is drawn once"
        assert built.resolved[1][1] == note, "the DATA layer still sees it"

    def test_no_cell_has_to_be_folded_on_a_well_ruled_table(self):
        assert _rate_grid().folded_cells == 0


class TestHeader:
    """Tiers, coordinates and the measure declaration — all from the grid."""

    def test_the_tier_count_comes_from_the_grid_not_from_pymupdf(self):
        table = _rate_grid()

        assert table.pymupdf_header_rows == 0, "PyMuPDF calls this header external"
        assert table_header.header_rows_of(table) == 2, "the stub cell spans two tiers"

    def test_the_stub_column_is_the_coordinate_and_the_rest_are_measured(self):
        spec = table_header.describe(_rate_grid())

        assert spec.key_columns == (0,)
        assert spec.value_columns == (1, 2, 3)
        assert spec.tier_rows == (1,), "tier 0 is one label ⇒ it is the measure"

    def test_the_axes_carry_the_name_the_slug_and_the_values(self):
        spec = table_header.describe(_rate_grid())

        key_axis, tier_axis = spec.axes
        assert (key_axis["name"], key_axis["key"]) == ("Cap can bo", "cap_can_bo")
        assert key_axis["values"] == ["7 tro len", "4"]
        assert tier_axis["values"] == ["Nhom 1", "Nhom 2", "Nhom 3"]
        assert tier_axis["key"] == "tang_2", "a tier the document does not name"

    def test_the_measure_and_its_unit_are_read_off_the_header(self):
        spec = table_header.describe(_rate_grid())

        assert spec.measure == "Phu cap (VND/ngay)"
        assert spec.unit == "VND/ngay"

    def test_a_column_is_declared_measured_only_when_every_value_is_a_number(self):
        """Doc 227 page 5 holds a merged prose note inside a ``(VNĐ/tháng)`` column;
        declaring that column would quarantine the table this task must publish."""
        grid = (("k", "Phu cap (VND)", "Phu cap (VND)"),
                ("7", "150.000", "Ap dung dinh muc theo ngay"))
        built = table_grid.GridTable(
            page=1, bbox=(0.0, 0.0, 1.0, 1.0), grid=grid, resolved=grid,
            origins=((None,) * 3, (None,) * 3), pymupdf_header_rows=1)

        spec = table_header.describe(built)

        assert spec.measure_columns == (1,), "the prose column is NOT declared"
        assert spec.measure_kind == "money"

    def test_a_slug_survives_accents_and_punctuation(self):
        assert table_header.slug("Cấp cán bộ") == "cap_can_bo"
        assert table_header.slug("Phụ cấp (VNĐ/ngày)") == "phu_cap_vnd_ngay"


class TestExplode:
    """One row per coordinate — the layer ``kb_table_row`` was created for."""

    def test_every_coordinate_of_the_grid_becomes_one_row(self):
        table = _rate_grid()

        rows, truncated = table_explode.explode([table])

        assert not truncated
        assert {(r.keys["cap_can_bo"], r.keys["tang_2"], r.value_text) for r in rows} == {
            ("7 tro len", "Nhom 1", "150.000"), ("7 tro len", "Nhom 2", "160.000"),
            ("7 tro len", "Nhom 3", "170.000"), ("4", "Nhom 1", "150.000"),
            ("4", "Nhom 2", "60.000"), ("4", "Nhom 3", "70.000")}

    def test_the_level_four_row_carries_the_rate_and_not_the_level(self):
        rows, _ = table_explode.explode([_rate_grid()])

        row = next(r for r in rows
                   if r.keys["cap_can_bo"] == "4" and r.keys["tang_2"] == "Nhom 1")
        assert row.value_text == "150.000"
        assert row.value_text != "4", "the defect this task closes"

    def test_a_bullet_list_cell_explodes_and_a_number_is_never_shredded(self):
        items = table_explode.split_items(LIST_CELL)

        assert "Ha Noi: Phuong A" in items, "the label stays on its first item"
        assert "Phuong B" in items and "Phuong E" in items
        assert all("✓" not in item for item in items)
        assert table_explode.split_items("5,000,000") == ("5,000,000",)
        assert table_explode.split_items("1.000; 2.000; 3.000") == (
            "1.000", "2.000", "3.000"), "a semicolon is never a thousands separator"

    def test_one_separator_is_punctuation_and_not_a_list(self):
        """Conservative on purpose: the cost of splitting a sentence into rows is
        invented structure, the cost of not splitting is one row instead of two."""
        assert table_explode.split_items("Nhom 1; Nhom 2") == ("Nhom 1; Nhom 2",)
        assert table_explode.split_items(
            f"{table_explode.MIN_LIST_MARKERS} markers needed") == (
            "2 markers needed",)

    def test_an_in_cell_line_break_is_wrapping_and_never_splits_a_row(self):
        assert table_explode.split_items("150.000\n160.000") == ("150.000 160.000",)
        assert table_explode.split_items("a<br>b<br>c") == ("a b c",)

    def test_a_page_break_row_inherits_the_coordinate_left_behind(self):
        content = _pdf(pages=3, rate_page=0, list_pages=(2, 3))
        tables = table_grid.document_tables(content, "fixture.pdf")

        groups = table_grid.continuation_parts(tables)

        assert len(groups) == 1 and len(groups[0]) == 2, "one table, two pages"
        rows, _ = table_explode.explode(groups[0])
        carried = [r for r in rows if r.page == 3]
        assert carried, "the continuation page produced rows"
        assert {r.keys["nhom"] for r in carried} == {"Nhom 1"}
        assert {r.keys["stt"] for r in carried} == {"1"}

    def test_two_unrelated_tables_are_never_stitched(self):
        content = _pdf(pages=3, rate_page=2, list_pages=(3,))

        groups = table_grid.continuation_parts(
            table_grid.document_tables(content, "fixture.pdf"))

        assert [len(group) for group in groups] == [1, 1]

    def test_the_evidence_span_is_a_bounded_verbatim_prefix_of_the_cell(self):
        long_cell = "a " * 400
        grid = (("k", "v"), ("row", long_cell))
        built = table_grid.GridTable(
            page=1, bbox=(0.0, 0.0, 1.0, 1.0), grid=grid, resolved=grid,
            origins=((None, None), (None, None)), pymupdf_header_rows=1)

        rows, _ = table_explode.explode([built])

        assert len(rows[0].evidence_span) <= table_explode.EVIDENCE_MAX_CHARS
        assert long_cell.strip().startswith(rows[0].evidence_span[:20])

    def test_the_table_key_satisfies_the_columns_own_check(self):
        assert table_explode.make_table_key("227", page=5, index=0) == "tbl-227-p5-0"
        assert table_explode.make_table_key("Quy định 227", page=5, index=1) == (
            "tbl-quy_dinh_227-p5-1")


class TestArmedGate:
    """``payload`` is the ONE place the grid provenance is declared ``raw_grid``."""

    def test_a_clean_grid_from_this_layer_auto_publishes(self):
        content = _pdf()

        out = table_explode.payload([_rate_grid(content)], sources=_sources(content))

        assert out.verdict.grid_source == tv.GRID_SOURCE_RAW
        assert out.verdict.report_only is False, "the gate is armed, not reporting"
        assert out.status == tv.STATUS_PUBLISHED and not out.verdict.reasons

    def test_each_part_is_verified_against_its_own_page(self):
        content = _pdf(pages=3, rate_page=0, list_pages=(2, 3))
        groups = table_grid.continuation_parts(
            table_grid.document_tables(content, "fixture.pdf"))

        out = table_explode.payload(groups[0], sources=_sources(content))

        assert out.pages == (2, 3)
        assert out.status == tv.STATUS_PUBLISHED, (
            "a page-2 cell must not be compared with page 3's text")

    def test_a_stitched_tables_axis_lists_every_coordinate_it_has(self):
        content = _pdf(pages=3, rate_page=0, list_pages=(2, 3))
        groups = table_grid.continuation_parts(
            table_grid.document_tables(content, "fixture.pdf"))

        out = table_explode.payload(groups[0], sources=_sources(content))

        axis = next(a for a in out.axes if a["key"] == "stt")
        assert axis["values"] == ["1"], "page 3 carries no new coordinate of its own"

    def test_payload_refuses_an_empty_part_list_loudly(self):
        with pytest.raises(ValueError):
            table_explode.payload([], sources={})


class TestMarkdown:
    """The rendered block: same shape as before, different VALUES."""

    def test_the_block_keeps_the_github_shape_the_splitter_already_reads(self):
        out = table_explode.payload([_rate_grid()], sources={})

        lines = out.markdown.splitlines()
        assert lines[0] == "|Cap can bo|Phu cap (VND/ngay)|Phu cap (VND/ngay)|Phu cap (VND/ngay)|"
        assert lines[1] == "|---|---|---|---|"
        assert "|4|150.000|60.000|70.000|" in lines, "the rate, on the level's row"
        assert "|4|4|60.000|70.000|" not in lines, "what fill_empty rendered"

    def test_an_empty_header_cell_is_not_filled_with_a_library_name(self):
        rendered = table_grid.render_markdown((("", "b"), ("1", "2")))

        assert rendered.splitlines()[0] == "||b|"
        assert "Col1" not in rendered and "Col2" not in rendered

    def test_a_pipe_inside_a_cell_cannot_forge_a_column(self):
        rendered = table_grid.render_markdown((("a|b", None),))

        assert rendered == r"|a\|b||" + "\n|---|---|"

    def test_a_continuation_part_gets_no_alignment_row_of_its_own(self):
        assert "---" not in table_grid.render_markdown((("1", "2"),), header_rows=0)


class TestSheetLane:
    """One pipeline for both lanes (§Design 1.1: "cùng shape grid")."""

    def test_an_empty_spreadsheet_cell_becomes_none_and_rows_are_padded(self):
        grid = sheet_markdown.sheet_grid([["Chuc danh", "Muc"], ["Nhan vien", ""], ["x"]])

        assert grid == (("Chuc danh", "Muc"), ("Nhan vien", None), ("x", None))

    def test_the_same_gate_and_header_read_a_sheet_grid(self):
        rows = [["Chuc danh", "Phu cap (VND)"], ["Nhan vien", "30.000"],
                ["Truong nhom", ""]]

        grid = sheet_markdown.sheet_grid(rows)
        verdict = tv.verify_grid(
            grid, source_text="Chuc danh Phu cap (VND) Nhan vien 30.000 Truong nhom",
            grid_source=tv.GRID_SOURCE_RAW, header_rows=1)

        assert verdict.status() == tv.STATUS_PUBLISHED
        built = table_grid.GridTable(
            page=1, bbox=(0.0, 0.0, 1.0, 1.0), grid=grid, resolved=grid,
            origins=tuple((None,) * 2 for _ in grid), pymupdf_header_rows=1)
        spec = table_header.describe(built)
        assert spec.measure == "Phu cap (VND)" and spec.unit == "VND"


# ── real PG: the acceptance, end to end ──────────────────────────────────────


def _collection(conn, tenant: str = TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'policy') "
            "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
            "RETURNING id", (tenant,))
        return int(cur.fetchone()["id"])


def _section(conn, text: str, tenant: str = TENANT) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_document (collection_id, content, title) "
            "VALUES (%s, %s, 'Quy dinh di cong tac') RETURNING id",
            (_collection(conn, tenant), text))
        document_id = int(cur.fetchone()["id"])
        cur.execute(
            "INSERT INTO kb_section (document_id, tenant_id, section_path, "
            "content_hash, ord) VALUES (%s, %s, 'Phụ lục 02', %s, 0) RETURNING id",
            (document_id, tenant, f"h{document_id}"))
        return int(cur.fetchone()["id"])


class TestStore:
    """The pipeline's rows in ``kb_table_row`` — the "SQL in ra" acceptance."""

    def test_the_merged_rate_is_stored_as_the_rate_and_the_table_is_published(self):
        content = _pdf()
        table = _rate_grid(content)
        out = table_explode.payload([table], sources=_sources(content))

        with kb_connection() as conn:
            table_id = tv.upsert_table(
                conn, TENANT,
                table_key=table_explode.make_table_key("t10probe", page=2, index=0),
                title="Phu cap cong tac", verdict=out.verdict,
                section_id=_section(conn, _sources(content)[2]),
                measure=out.header.measure, unit=out.header.unit,
                axes=out.axes, rows=[r.as_row() for r in out.rows],
                source_hash="t10")
            with conn.cursor() as cur:
                cur.execute("SELECT status, quarantine_reason, row_count, unit "
                            "FROM kb_table WHERE id = %s", (table_id,))
                stored = dict(cur.fetchone())
                cur.execute(
                    "SELECT value_text, value_num, keys, keys_folded FROM kb_table_row "
                    "WHERE table_id = %s AND keys->>'cap_can_bo' = '4' "
                    "  AND keys->>'tang_2' = 'Nhom 1'", (table_id,))
                row = dict(cur.fetchone())

        assert (stored["status"], stored["quarantine_reason"]) == ("published", None)
        assert stored["row_count"] == 6 and stored["unit"] == "VND/ngay"
        assert row["value_text"] == "150.000"
        assert int(row["value_num"]) == 150000, "the rate, NOT the level 4"
        assert int(row["value_num"]) != 4
        assert row["keys_folded"]["tang_2"] == "nhom 1", "accent-folded for lookup"
