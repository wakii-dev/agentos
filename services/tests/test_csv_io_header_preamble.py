"""Header detection on DOCUMENT-STYLE sheets — prose/info rows laid out above the table.

``detect_excel_header_row`` used to pick the first 'widest' row in a 12-row window, which
missed long preambles (quốc hiệu / kính gửi / căn cứ), chose a data row when the header has
a blank cell, and chose a 2-cell ``Ghi chú:`` note above a narrow table. These cases pin the
table-region locator (``_locate_table_start``) that replaced it.
"""

import io

import openpyxl
import pytest
from openpyxl.styles import Border, Font, Side

from services.runtime import csv_io
from services.runtime.csv_io import (
    _iter_merge_refs,
    detect_excel_header_row,
    read_excel_robust,
    read_merged_ranges,
    read_row_styles,
)

HEADER = ["STT", "Số hóa đơn", "Ngày hóa đơn", "MST người bán", "Tên người bán", "Tiền hàng"]


def _data(n: int) -> "list[list]":
    return [[i + 1, f"000{i}", "01/08/2026", "0101234567", "Cty A", 1000 * i] for i in range(n)]


_THIN = Side(style="thin")


def _xlsx(
    rows: "list[list]", *, bold_rows: "set[int]" = frozenset(), border_rows: "set[int]" = frozenset()
) -> bytes:
    """Workbook bytes; ``bold_rows`` / ``border_rows`` are zero-based rows whose filled
    cells get a bold font / a thin border."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row, start=1):
            if value is not None:
                cell = ws.cell(row=r, column=c, value=value)
                if r - 1 in bold_rows:
                    cell.font = Font(bold=True)
                if r - 1 in border_rows:
                    cell.border = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_LONG_PREAMBLE = [
    ["CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"], ["Độc lập - Tự do - Hạnh phúc"], [None],
    ["CÔNG TY CỔ PHẦN BÁN LẺ KỸ THUẬT SỐ FPT"], ["BÁO CÁO TÌNH HÌNH SỬ DỤNG HÓA ĐƠN"], [None],
    ["Kính gửi: Cục Thuế TP.HCM"], ["Căn cứ Nghị định 123/2020/NĐ-CP"],
    ["Căn cứ Thông tư 78/2021/TT-BTC"], ["Công ty báo cáo như sau:"], [None],
    ["Kỳ báo cáo: Tháng 08/2026"], [None], [None],
]


@pytest.mark.parametrize(
    "rows, expected",
    [
        pytest.param(_LONG_PREAMBLE + [HEADER] + _data(5), 14, id="preamble-longer-than-12-rows"),
        pytest.param(
            [
                ["BẢNG KÊ CHI TIẾT"],
                ["Tên đơn vị:", "FRT", None, "Mã số thuế:", "0311609355", "Kỳ:", "08/2026"],
                ["Địa chỉ:", "261 Khánh Hội", None, "Người lập:", "Nguyễn A", "Ngày:", "14/09"],
                [None],
            ]
            + [HEADER] + _data(5),
            4,
            id="info-block-wider-than-table",
        ),
        pytest.param(
            [["Đơn vị:", "FRT", "Kỳ:", "08/2026", "Người lập:", "A", "Ngày:"], HEADER] + _data(4),
            1,
            id="info-row-directly-above-header",
        ),
        pytest.param(
            [["DANH SÁCH"], ["Ghi chú:", "tạm tính"], [None], ["Mã CH", "Tên CH"],
             ["CH1", "Q1"], ["CH2", "Q3"]],
            3,
            id="note-row-above-narrow-table",
        ),
        pytest.param(
            [["DANH SÁCH"], ["Ghi chú:", "tạm tính"], ["Mã CH", "Tên CH"], ["CH1", "Q1"]],
            2,
            id="note-row-adjacent-to-header",
        ),
        pytest.param(
            [["T"], [None], ["a", "b", "c", "d", "e", "f"],
             [1, None, None, 4, None, None], [2, 3, None, None, None, None]],
            2,
            id="sparse-data-rows",
        ),
        pytest.param(
            [["BÁO CÁO"], [None], HEADER, ["Chi nhánh HN"]] + _data(2) + [["Chi nhánh HCM"]]
            + _data(2),
            2,
            id="section-label-rows-inside-table",
        ),
    ],
)
def test_detect_header_below_document_preamble(rows, expected):
    assert detect_excel_header_row(_xlsx(rows)) == expected


def test_header_with_blank_cell_is_not_replaced_by_wider_data_row():
    header = ["STT", "Số hóa đơn", "Ngày", None, "Tên người bán", "Tiền hàng"]
    content = _xlsx([["BẢNG KÊ"], [None], header] + _data(5))
    assert detect_excel_header_row(content) == 2
    df = read_excel_robust(content, max_rows=3, dtype=str)
    assert list(df.columns)[:3] == ["STT", "Số hóa đơn", "Ngày"]
    assert len(df) == 3


def test_read_excel_robust_uses_header_after_long_preamble():
    df = read_excel_robust(_xlsx(_LONG_PREAMBLE + [HEADER] + _data(5)), dtype=str)
    assert list(df.columns) == HEADER
    assert len(df) == 5


# ── Info row laid out like a table, directly above the header (lookahead scoring) ──

_INFO_ROW = ["Đơn vị", "FRT", "Kỳ", "08/2026", "Người lập", "Nguyễn A"]
_TEXT_INFO_ROW = ["Đơn vị", "FRT", "Người lập", "Nguyễn A", "Bộ phận", "Kế toán"]


def test_info_row_with_values_directly_above_header_yields_to_header():
    assert detect_excel_header_row(_xlsx([["BẢNG KÊ"], _INFO_ROW, HEADER] + _data(4))) == 2


def test_text_only_info_row_yields_to_styled_header():
    rows = [["BẢNG KÊ"], _TEXT_INFO_ROW, HEADER] + _data(4)
    content = _xlsx(rows, bold_rows={2}, border_rows=set(range(2, 7)))
    assert detect_excel_header_row(content) == 2


@pytest.mark.parametrize(
    "rows, styled, expected",
    [
        pytest.param(
            [["Chỉ tiêu", 2024, 2025], ["Doanh thu", 100, 200], ["Chi phí", 50, 60]],
            {},
            0,
            id="year-header-is-not-data",
        ),
        pytest.param(
            [["Mã CH", "Tên CH"], ["CH1", "Q1"], ["CH2", "Q3"]], {}, 0,
            id="plain-text-table-keeps-first-row",
        ),
        pytest.param(
            [["Mã CH", "Tên CH"], ["CH1", "Q1"], ["CH2", "Q3"]],
            {"bold_rows": {0}, "border_rows": {0, 1, 2}},
            0,
            id="bold-header-over-bordered-text-data",
        ),
    ],
)
def test_header_lookahead_keeps_real_header(rows, styled, expected):
    assert detect_excel_header_row(_xlsx(rows, **styled)) == expected


# ── The header must never lose its slot to a DATA row or a preamble row ───────────
# Each case below turned column names into values (and dropped a row) — silent corruption.

def test_header_carrying_one_label_cell_is_not_disqualified():
    """A ``label:`` cell only marks a preamble row when the row is MOSTLY labels. One
    ``Ghi chú:`` in a real header must not push the header slot onto the first data row."""
    rows = [["STT", "Diễn giải", "Ghi chú:"]] + [
        [i, f"Nội dung {i}", f"note {i}"] for i in range(1, 7)
    ]
    content = _xlsx(rows)
    assert detect_excel_header_row(content) == 0
    df = read_excel_robust(content, dtype=str)
    assert list(df.columns) == ["STT", "Diễn giải", "Ghi chú:"]
    assert len(df) == 6


@pytest.mark.parametrize(
    "header",
    [
        pytest.param(["Chi nhánh", "01/08/2026"], id="single-date-column"),
        pytest.param(["Mã CH", "Tên CH", "01/2026", "02/2026"], id="pivot-month-columns"),
    ],
)
def test_date_like_header_over_all_text_data_keeps_its_slot(header):
    """A header may itself hold date/number cells (dated pivot columns) while the data
    below is all text. It must still win over the text data rows — a header READS
    DIFFERENTLY from the row beneath it, one data row among others does not."""
    body = [[f"CH{i}"] + ["đạt"] * (len(header) - 1) for i in range(1, 7)]
    content = _xlsx([header] + body)
    assert detect_excel_header_row(content) == 0
    assert list(read_excel_robust(content, dtype=str).columns) == header


def test_colonless_info_block_above_wider_header_is_skipped():
    """A ``label | value`` info block with NO colons (``Tên đơn vị | FPT Retail`` …) is a
    run of 2-cell rows that continue each other, so it used to qualify as a table region
    and steal the header slot from the real, wider header below it."""
    rows = [
        ["Tên đơn vị", "FPT Retail"],
        ["Mã số thuế", "0311609355"],
        ["Kỳ", "08/2026"],
        [None],
        HEADER,
    ] + _data(6)
    content = _xlsx(rows)
    assert detect_excel_header_row(content) == 4
    assert list(read_excel_robust(content, dtype=str).columns) == HEADER


def test_narrow_table_under_a_wide_info_block_is_still_openable():
    """The width bound is the SUFFIX max, not the window max — a genuinely narrow table
    below a wide info block is the widest thing from its own row down, so it still opens."""
    rows = [
        ["Tên đơn vị:", "FRT", None, "Mã số thuế:", "0311609355", "Kỳ:", "08/2026"],
        [None],
        ["Mã CH", "Tên CH"],
    ] + [[f"CH{i}", f"Quận {i}"] for i in range(1, 7)]
    assert detect_excel_header_row(_xlsx(rows)) == 2


def test_styled_data_row_does_not_outscore_an_unstyled_header():
    """A bordered/bold DATA row reads the SAME as the data around it, so its style must
    not promote it over the (unstyled) header — style only counts for a row that already
    stands out from the row beneath it."""
    rows = [["Mã CH", "Tên CH"]] + [[f"CH{i}", f"Quận {i}"] for i in range(1, 7)]
    content = _xlsx(rows, bold_rows={1}, border_rows={1})
    assert detect_excel_header_row(content) == 0


def test_sparse_note_column_does_not_turn_data_rows_into_a_sub_header():
    """Found by E2E on the kind cluster: a table whose LAST column is filled only now and
    then (an optional ``Ghi chú``) had its first data rows eaten as a multi-row header —
    columns came back as ``'STT 1 2'`` and those rows were GONE. Each such row is a proper,
    sparser subset of the header AND the next row that DOES fill the note column satisfies
    "denser below", so only "reads differently from the row below" separates them."""
    rows = [["BẢNG KÊ"], [None], HEADER + ["Ghi chú"]]
    rows += [
        r + [("kiểm tra" if i % 3 == 0 else None)]
        for i, r in enumerate(_data(12), start=1)
    ]
    content = _xlsx(rows)
    assert detect_excel_header_row(content) == 2
    df = read_excel_robust(content, dtype=str)
    assert list(df.columns) == HEADER + ["Ghi chú"]
    assert len(df) == 12
    assert df["STT"].iloc[0] == "1"  # the first data row was NOT consumed as header


def test_money_column_is_not_split_by_the_bare_year_carve_out():
    """``_is_value_like`` treats a bare year as a LABEL (pivot header), but comparing two
    rows must use raw cell SHAPE — otherwise a money column differs from itself
    (``1000`` numeric vs ``2000`` year) and every row-to-row comparison silently breaks
    (this is what defeated the sub-header gate above on real invoice amounts)."""
    assert csv_io._is_numeric_cell("2000") and csv_io._is_numeric_cell("1000")
    assert not csv_io._is_value_like("2000")  # a bare year stays a label for scoring
    rows = [["STT", "Số tiền", "Ghi chú"]]
    rows += [[i, 1000 * i, ("x" if i % 3 == 0 else None)] for i in range(1, 9)]
    content = _xlsx(rows)
    assert detect_excel_header_row(content) == 0
    assert len(read_excel_robust(content, dtype=str)) == 8


def test_read_row_styles_streams_flags_for_styled_cells():
    content = _xlsx([["t"], ["A", "B"], [1, 2]], bold_rows={1}, border_rows={2})
    styles = read_row_styles(content, 3)
    assert styles[(1, 0)] == (False, True)
    assert styles[(2, 1)] == (True, False)
    assert (0, 0) not in styles
    assert set(read_row_styles(content, 2)) == {(1, 0), (1, 1)}


def test_read_row_styles_degrades_to_none_on_non_xlsx():
    assert read_row_styles(b"not a zip", 10) is None


def test_oversized_xlsx_metadata_part_is_refused_not_inflated(monkeypatch):
    """An upload is UNTRUSTED: a metadata part that inflates past the ceiling is a zip
    bomb, not a spreadsheet. ``_parse_meta_xml`` must REFUSE it (never build an element
    tree from an unbounded read), and both xlsx-metadata readers must then degrade
    (``None`` / ``[]``) instead of failing the whole upload."""
    import zipfile

    body = b"<styleSheet>" + b"<!-- pad -->" * 500 + b"</styleSheet>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/styles.xml", body)
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as zf:
        assert csv_io._parse_meta_xml(zf, "xl/styles.xml") is not None  # under the ceiling
        # The ceiling lives with the xlsx readers (``csv_io`` only re-exports it).
        from services.runtime import _csv_io_xlsx

        monkeypatch.setattr(_csv_io_xlsx, "_XLSX_META_MAX_BYTES", 128)
        with pytest.raises(ValueError):
            csv_io._parse_meta_xml(zf, "xl/styles.xml")

    content = _xlsx([["A", "B"], [1, 2]], bold_rows={0})
    assert read_row_styles(content, 2) is None
    assert read_merged_ranges(content) == []


# ── Blank left margin (table indented to column B/C) ──

def test_leading_blank_columns_dropped_for_header_reads_but_not_raw_grid():
    rows = [[None, None, "SỔ CHI TIẾT"], [None]]
    rows += [[None, None] + HEADER] + [[None, None] + r for r in _data(3)]
    content = _xlsx(rows)
    df = read_excel_robust(content, dtype=str)
    assert list(df.columns) == HEADER
    assert len(df) == 3
    raw = read_excel_robust(content, header=None)
    assert raw.shape[1] == len(HEADER) + 2  # positional raw grid is untouched


def test_empty_spacer_columns_from_horizontal_merges_are_dropped():
    # Bank-statement shape: header AND data cells merged across blank spacer columns.
    header = ["STT", None, "Ngày GD", None, None, "Số tiền", None, "Nội dung"]
    rows = [["SAO KÊ"], [None], header]
    rows += [[i, None, f"0{i}/08/2026", None, None, 1000 * i, None, f"ND {i}"] for i in range(1, 7)]
    df = read_excel_robust(_xlsx(rows), dtype=str)
    assert list(df.columns) == ["STT", "Ngày GD", "Số tiền", "Nội dung"]
    assert len(df) == 6


def test_single_column_sheet_reads_without_read_only_mask_error():
    # Regression: under pandas copy-on-write ``notna().to_numpy()`` can be a READ-ONLY view;
    # the tidy pass must copy before writing (the intake dry-run 400'd on a 1-column sample).
    df = read_excel_robust(_xlsx([["key"], ["k1"], [" "], ["k2"]]), dtype=str)
    assert list(df.columns) == ["key"]
    assert len(df) == 3


def test_unnamed_column_holding_values_is_kept():
    rows = [["T"], [None], ["A", None, "B"]] + [[i, f"x{i}", i] for i in range(6)]
    df = read_excel_robust(_xlsx(rows), dtype=str)
    assert list(df.columns) == ["A", "Unnamed: 1", "B"]


# ── Footer below the table (totals, closing balance, signatures) ──

def test_footer_rows_below_table_are_trimmed():
    footer = [
        [None, None, None, None, "TỔNG TIỀN", 10_000],
        [None],
        ["Số dư cuối kỳ/ Closing Balance: 123"],
        ["Người lập biểu", None, None, "Kế toán trưởng"],
    ]
    df = read_excel_robust(_xlsx([["BẢNG KÊ"], [None], HEADER] + _data(8) + footer), dtype=str)
    assert df["STT"].tolist() == [str(i) for i in range(1, 9)]


def test_mid_table_subtotal_kept_and_truncated_read_not_trimmed():
    subtotal = [None, None, None, None, "Cộng nhóm", 999]
    total = [None, None, None, None, "TỔNG CỘNG", 9999]
    content = _xlsx([HEADER] + _data(4) + [subtotal] + _data(4) + [total])
    assert len(read_excel_robust(content, dtype=str)) == 9  # only the trailing total goes
    assert len(read_excel_robust(content, dtype=str, max_rows=10)) == 10  # sample: untouched


def test_signature_line_does_not_shield_the_total_row_above_it():
    """Measured by E2E on the kind cluster: a signature line spread over exactly HALF the
    core columns meets the fill bar, and a scan that stops at the first such row left the
    ``TỔNG`` row above it inside the table — a downstream sum/join then double-counts it.
    The block is scanned up to the first row that fills EVERY core column."""
    # The bar is EXACTLY half, so the shape matters: a 5th column filled only now and then
    # ("Ghi chú") keeps 4 core columns, and the signature line fills 2 of them = 50%.
    header = ["Mã NV", "Tên nhân viên", "Ngày", "Số giờ", "Ghi chú"]
    rows = [["BẢNG KÊ GIỜ TĂNG CA"], [None], header]
    rows += [
        [f"NV{i:03d}", f"Nhân viên {i}", "15/08/2026", 4 + i % 5,
         ("ca đêm" if i % 4 == 0 else None)]
        for i in range(1, 41)
    ]
    rows += [
        [None, None, None, "TỔNG", None],                 # 1 of 4 core → clearly footer
        ["Người lập biểu", None, None, "Trưởng phòng"],   # 2 of 4 core → exactly at the bar
    ]
    df = read_excel_robust(_xlsx(rows), dtype=str)
    assert len(df) == 40, "dòng TỔNG bị dòng ký tên che ⇒ footer lọt vào bảng"
    assert df["Mã NV"].iloc[-1] == "NV040"


def test_mid_table_subtotal_inside_the_trailing_half_is_not_swallowed():
    """Scanning the block must STOP at the first row that fills every core column. Without
    that stop, a mid-table ``Cộng nhóm`` sitting in the lower half of the sheet becomes the
    cut point and the REAL data rows between it and the footer are dropped."""
    header = ["Mã NV", "Tên nhân viên", "Ngày", "Số giờ", "Ghi chú"]
    body = [[f"NV{i:03d}", f"Nhân viên {i}", "15/08/2026", 4 + i % 5, None] for i in range(1, 5)]
    body += [[None, None, None, "Cộng nhóm", None]]                       # sparse, mid-table
    body += [[f"NV{i:03d}", f"Nhân viên {i}", "15/08/2026", 4, "ca đêm"] for i in range(5, 7)]
    body += [[None, None, None, "TỔNG", None]]                            # trailing footer
    df = read_excel_robust(_xlsx([["BẢNG KÊ"], [None], header] + body), dtype=str)
    assert len(df) == 7, "dòng data giữa subtotal và footer bị cắt oan"
    assert df["Mã NV"].tolist()[-1] == "NV006"


_THIN_HEADER = ["STT", "Ngày", "Diễn giải", "Số tiền", "Ghi chú"]
_THIN_BODY = [[i, f"0{i}/08/2026", f"ND {i}", 1000 * i, None] for i in range(1, 7)]


@pytest.mark.parametrize(
    "tail, expected, why",
    [
        # ── sparse but REAL data: it keeps its key cell and says nothing footer-like ──
        pytest.param([[7, None, None, None, None]], 7, "chỉ STT", id="key-only-row-stays"),
        pytest.param([[7, None, None, 9000, None]], 7, "STT + tiền", id="key-plus-amount-stays"),
        # ── footer: no key cell, or a footer marker ──
        pytest.param([[None, None, None, "TỔNG", None]], 6, "khoá trống", id="total-no-key-cut"),
        pytest.param([["Số dư cuối kỳ: 123", None, None, None, None]], 6, "marker",
                     id="closing-balance-cut"),
        pytest.param([["Người lập biểu", None, None, None, None]], 6, "marker dù CÓ khoá",
                     id="signature-with-key-cut"),
        pytest.param([[None, None, None, "TỔNG", None],
                      ["Người lập biểu", None, "Trưởng phòng", None]], 6, "ký tên che TỔNG",
                     id="signature-does-not-shield-total"),
    ],
)
def test_sparse_trailing_row_is_cut_only_with_a_reason(tail, expected, why):
    """Fill-rate alone must NOT delete a row: a thin row that still carries its key column
    and no footer marker is DATA (silently dropping it is data loss). A row without its key,
    or one opening with ``TỔNG`` / ``Số dư`` / ``Người lập``…, is footer."""
    df = read_excel_robust(_xlsx([_THIN_HEADER] + _THIN_BODY + tail), dtype=str)
    assert len(df) == expected, f"{why}: giữ/cắt sai"


def test_lone_half_filled_last_row_stays_data():
    """The other direction of the same heuristic: a real but SPARSE last data row (STT +
    amount only, no total/signature block under it) must NOT be trimmed."""
    rows = [["STT", "Ngày", "Diễn giải", "Số tiền"]]
    rows += [[i, f"0{i}/08/2026", f"ND {i}", 1000 * i] for i in range(1, 7)]
    rows += [[7, None, None, 7000]]
    df = read_excel_robust(_xlsx(rows), dtype=str)
    assert len(df) == 7 and df["STT"].iloc[-1] == "7"


def test_small_table_keeps_sparse_last_row():
    rows = [["A", "B", "C"], [1, 2, 3], [4, None, None]]
    assert len(read_excel_robust(_xlsx(rows), dtype=str)) == 2


# ── Streamed merged-range reader ──

def test_iter_merge_refs_survives_chunk_boundaries_and_prefixes():
    refs = [f"A{r}:C{r}" for r in range(1, 40)]
    xml = (
        b'<worksheet><sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData>'
        b'<x:mergeCells count="39">'
        + b"".join(f'<x:mergeCell ref="{r}"/>'.encode() for r in refs)
        + b"</x:mergeCells><pageMargins/></worksheet>"
    )
    for size in (1, 7, 64, 1 << 20):
        assert list(_iter_merge_refs(io.BytesIO(xml), size)) == refs


def test_iter_merge_refs_accepts_single_quoted_ref():
    """xml allows ``ref='A1:C1'``. A double-quote-only pattern yields NO ranges, which
    silently disables multi-row-header detection for such a writer."""
    xml = (
        b"<worksheet><sheetData/><mergeCells count=\"2\">"
        b"<mergeCell ref='A1:C1'/><mergeCell ref=\"A2:A3\"/>"
        b"</mergeCells></worksheet>"
    )
    assert list(_iter_merge_refs(io.BytesIO(xml))) == ["A1:C1", "A2:A3"]


def test_read_merged_ranges_max_row_keeps_ranges_starting_above():
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in range(1, 11):
        ws.cell(row=r, column=1, value=r)
        ws.merge_cells(f"A{r}:B{r}")
    buf = io.BytesIO()
    wb.save(buf)
    assert sorted(read_merged_ranges(buf.getvalue(), max_row=3)) == [
        (0, 0, 0, 1), (1, 0, 1, 1), (2, 0, 2, 1)
    ]
    assert len(read_merged_ranges(buf.getvalue())) == 10


# ── TD-0201: a form template's signature block must not become the header ─────
#
# The shape is the BRD import form: a title, the real header, ONE sample data row, a blank
# separator, then ``TỔNG CỘNG`` and a ``Người lập biểu / Kế toán trưởng`` block. The real
# header opened its region with ``run == 1`` (the blank row ends the run after the single data
# row) and was rejected by ``run >= min(2, multi_after)`` — ``multi_after`` counted the footer
# rows too. The SIGNATURE row, having almost nothing below it, passed the same test and became
# the header: the sheet then read back as two columns and one row, silently dropping the data.
#
# The relaxation had to be chosen carefully, which is why both cases below exist. ``run >= 1``
# alone is NOT safe: a 2-row colon-less info block also has ``run == 1`` and would steal the
# slot (``test_an_info_BLOCK_as_wide_as_the_table_below_still_opens_no_table``). What separates
# the two is WIDTH — a form footer is narrow relative to the header it sits under, while an
# info block is as wide as the table it sits above. So the second clause of the guard now
# counts only the rows below that are comparable in width (≥ half the candidate's cells):
# the footer stops counting, the info block still counts and stays closed.


def _form_template_rows(data_rows: int) -> "list[list]":
    rows: "list[list]" = [
        ["BIỂU MẪU IMPORT GIỜ CÔNG TĂNG CA", None, None, None, None],
        [None, None, None, None, None],
        ["Mã nhân viên", "Họ và tên", "Ngày", "Số giờ tăng ca", "Ghi chú"],
    ]
    for i in range(data_rows):
        rows.append([f"NV00{i}", f"Nhân viên {i}", "01/08/2026", i + 1, None])
    rows += [
        [None, None, None, None, None],
        ["TỔNG CỘNG", None, None, sum(range(1, data_rows + 1)), None],
        [None, None, None, None, None],
        ["Người lập biểu", None, None, "Kế toán trưởng", None],
        ["(Ký, ghi rõ họ tên)", None, None, "(Ký, ghi rõ họ tên)", None],
    ]
    return rows


@pytest.mark.parametrize("data_rows", [1, 2, 5])
def test_form_template_header_wins_over_its_signature_block(data_rows):
    content = _xlsx(_form_template_rows(data_rows))

    assert detect_excel_header_row(content) == 2, "the signature block became the header"
    frame = read_excel_robust(content)
    assert list(frame.columns) == [
        "Mã nhân viên", "Họ và tên", "Ngày", "Số giờ tăng ca", "Ghi chú",
    ]
    # Every data row survives — the failure mode was reading ONE row (the signature pair).
    assert [str(v) for v in frame["Mã nhân viên"].head(data_rows)] == [
        f"NV00{i}" for i in range(data_rows)
    ]


def test_a_lone_info_row_with_nothing_continuing_it_still_opens_no_table():
    """The guard this fix relaxes exists to stop a colon-less info row stealing the header
    slot. Relaxing it must not reopen that: an info row followed by a blank has ``run == 0``
    and still loses to the real header below."""
    content = _xlsx([
        ["Tên đơn vị", "FPT Retail", None, None, None, None],
        [None, None, None, None, None, None],
        HEADER,
        *_data(3),
    ])
    assert detect_excel_header_row(content) == 2
    assert list(read_excel_robust(content).columns) == HEADER


def test_an_info_BLOCK_as_wide_as_the_table_below_still_opens_no_table():
    """The counter-example that decides HOW the guard is relaxed.

    A 2-row colon-less info block (``Đơn vị | FRT`` / ``Kỳ | 08/2026``) has ``run == 1``, so
    accepting any ``run >= 1`` would hand it the header slot and turn the real column names
    into values. It is only safe to accept ``run == 1`` when the rows below that are COMPARABLE
    IN WIDTH have all been consumed — here two more 2-cell rows remain, so it stays closed.
    """
    content = _xlsx([
        ["Đơn vị", "FRT"],
        ["Kỳ", "08/2026"],
        [None, None],
        ["Mã CH", "Doanh thu"],
        ["CH001", 1000],
        ["CH002", 2000],
    ])
    assert detect_excel_header_row(content) == 3
    assert list(read_excel_robust(content).columns) == ["Mã CH", "Doanh thu"]
