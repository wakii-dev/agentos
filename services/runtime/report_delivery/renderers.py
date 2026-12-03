"""Pure renderers from one canonical report model to requested deliveries."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from math import isfinite
from numbers import Integral, Real
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Any, Callable
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from numpy import bool_, floating
from pandas import isna
from pandas.api.types import is_scalar

from .image_info import info_lines, info_table, local_times, source_line
from .capabilities import CAPABILITIES, DeliveryRequest
from .cell_safety import neutralize_formula_cells
from .contracts import CanonicalReport, RenderedDelivery
from .presentation import render_extraction_text, render_markdown


_ASSET_DIR = Path(__file__).with_name("assets")
_FONT_LOCK = Lock()
_FONTS_REGISTERED = False
#: Largest image a png deliverable may produce: the ceiling of the file-attachment tools it
#: is handed to (spec ams-inc-08-1-aegis R-13). Over it the render fails, never truncates.
PNG_MAX_BYTES = 5 * 1024 * 1024
#: Pages one image may stitch: a raster page (A3, the png tile) is ~16 MB in memory at PNG_DPI,
#: so this bounds the worker's memory before PNG_MAX_BYTES can be measured.
PNG_MAX_PAGES = 10
PNG_DPI = 150
#: White space kept above and under the printed part of a page (PDF points).
_PNG_PAGE_EDGE_PT = 12
#: Page of a png's PDF (#2047): an image is never printed, so the 1-inch print margin only took
#: room from the table, and the tile is A3 portrait — the width of landscape A4, twice its
#: height — so a 16-row window is not cut under a repeated header.
_PNG_MARGIN_PT = 24
#: What an empty cell and an empty info value say, vi and en alike (#2361).
ABSENT = "—"
#: A table cell's left + right padding (reportlab's ``Table`` default, 6 pt each side), plus 1 pt
#: so a word measured to the exact width of its column still fits.
_CELL_PADDING_PT = 13
#: The narrowest column: reportlab refuses a cell narrower than its padding. More columns than
#: this lets the page hold fail with a reason.
_MIN_COLUMN_PT = _CELL_PADDING_PT + 1
#: One word in parts, each ending at a separator a reader expects a line break after.
_WORD_PARTS = re.compile(r"[^-_/.,:+]*[-_/.,:+]+|[^-_/.,:+]+")


def _plain_text(report: CanonicalReport, language: str) -> str:
    if report.kind == "extraction":
        return render_extraction_text(report, language)
    return report.frame.to_string(index=False)


def _presentation_frame(report: CanonicalReport, language: str):
    """Project extraction states without ever serializing an unverified value."""
    if report.kind != "extraction":
        return report.frame
    empty = "No suitable value was found" if language == "en" else "Chưa tìm thấy giá trị phù hợp"
    values = {}
    for field in report.fields:
        state = report.validation.get(field.name)
        status = state if isinstance(state, str) else state.get("status") if isinstance(state, dict) else None
        if status == "verified":
            values[field.label] = report.data.get(field.name)
        elif status == "empty":
            values[field.label] = empty
        elif status == "unverified":
            values[field.label] = None
        else:
            raise ValueError(f"field {field.name!r} has unsupported validation status {status!r}")
    return report.frame.__class__([values])


# OWASP CSV-injection / DDE: the ONE shared neutralizer (also used by the artifact
# streamer). Kept under the historical private name for existing callers.
_neutralize_csv_injection = neutralize_formula_cells


def _tabular_bytes(report: CanonicalReport, fmt: str, language: str) -> bytes:
    output = BytesIO()
    frame = _neutralize_csv_injection(_presentation_frame(report, language))
    if fmt == "xlsx":
        frame.to_excel(output, index=False, engine="openpyxl")
    else:
        output.write(frame.to_csv(index=False).encode("utf-8-sig"))
    return output.getvalue()


def _docx_bytes(report: CanonicalReport, language: str) -> bytes:
    from docx import Document

    document = Document()
    if report.kind == "extraction":
        for index, line in enumerate(_plain_text(report, language).splitlines()):
            document.add_heading(line, level=1) if index == 0 else document.add_paragraph(line)
    else:
        table = document.add_table(rows=1, cols=len(report.frame.columns))
        for index, name in enumerate(report.frame.columns):
            table.rows[0].cells[index].text = str(name)
        for row in report.frame.itertuples(index=False, name=None):
            cells = table.add_row().cells
            for index, value in enumerate(row):
                cells[index].text = "" if value is None else str(value)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _grouped_number(value: Any, language: str) -> str | None:
    """A number with its thousands marked, every digit kept (no rounding); ``None`` = not a
    number. A whole number pandas widened to float (a column with a gap) stays whole."""
    if isinstance(value, (bool, bool_)) or not isinstance(value, Real):
        return None
    if isinstance(value, Integral):
        digits = str(abs(int(value)))
    elif not isfinite(value):
        return None
    else:
        digits = str(abs(int(value))) if float(value).is_integer() \
            else f"{abs(Decimal(repr(float(value)))):f}"
    whole, _, fraction = digits.partition(".")
    thousands, decimal = (",", ".") if language == "en" else (".", ",")
    grouped = f"{int(whole):,}".replace(",", thousands)
    return ("-" if value < 0 else "") + grouped + (decimal + fraction if fraction else "")


def _cell_text(value: Any, absent: str, language: str = "vi", *, quantity: bool = False) -> str:
    """One table cell for a reader: a missing value says so (never blank, ``nan`` or 0), a whole
    number pandas widened to float stays whole, and a column declared a quantity reads with its
    thousands marked. Undeclared numbers keep their plain digits: they may be codes."""
    if value is None or (is_scalar(value) and isna(value)):
        return absent
    number = _grouped_number(value, language) if quantity else None
    if number is not None:
        return number
    if isinstance(value, (float, floating)) and value.is_integer():
        return str(int(value))
    return local_times(str(value).strip()) or absent


def _grant(widths: list[float], wanted: list[float], room: float) -> float:
    """Share ``room`` towards ``wanted``, the columns needing least first, so they are met in
    full and only the widest fall short. What no column wants is returned."""
    order = sorted(range(len(widths)), key=lambda i: wanted[i] - widths[i])
    for left, i in zip(range(len(order), 0, -1), order):
        grant = min(wanted[i] - widths[i], room / left)
        widths[i] += grant
        room -= grant
    return room


def _column_widths(lines: list[list[str]], measure: Callable[[str], float], total: float,
                   head: int = 0) -> list[float]:
    """Column widths by content, summing to ``total``. Each column first gets its longest
    unbreakable word, so a code stays whole whenever the page can hold it; the room left goes
    to the columns needing least first, so a short label stays on one line and only the longest
    text wraps. Words that together exceed the page: the shortest stay whole, the longest wrap
    (see :func:`_soft_broken`). The first ``head`` texts of a column are its header: with more
    body rows than header rows, room goes to the body cells first (#2047) — a wrapped header
    costs one line, a wrapped body column one line on every row."""
    if len(lines) * _MIN_COLUMN_PT > total:
        raise ValueError(f"report image has {len(lines)} columns, the page holds "
                         f"{int(total // _MIN_COLUMN_PT)}; reduce the columns")
    words = [max(_MIN_COLUMN_PT, _CELL_PADDING_PT + max(
        (measure(word) for text in col for word in text.split()), default=0)) for col in lines]
    def full(texts: list[str], floor: list[float]) -> list[float]:
        return [max(low, _CELL_PADDING_PT + max((measure(text) for text in col), default=0))
                for col, low in zip(texts, floor)]

    body = full([col[head:] if len(col) > 2 * head else col for col in lines], words)
    widths = [float(_MIN_COLUMN_PT)] * len(lines)
    room = _grant(widths, words, total - sum(widths))
    room = _grant(widths, body, room)
    room = _grant(widths, full(lines, body), room)
    share = room / len(lines)  # everything fits on one line: the spare room goes evenly
    return [width + share for width in widths]


def _soft_broken(text: str, measure: Callable[[str], float], width: float) -> str:
    """Escaped cell markup: a word wider than its column breaks after a separator of its own
    (``-``, ``/`` …) rather than at the last letter that fits. No separator ⇒ left to the
    paragraph, which wraps it anyway: a value is never cut."""
    words = []
    for word in text.split(" "):
        pieces, line = [], ""
        for part in _WORD_PARTS.findall(word):
            if line and measure(line + part) > width:
                pieces.append(line)
                line = ""
            line += part
        words.append("<br/>".join(escape(piece) for piece in [*pieces, line]))
    return " ".join(words)


def _highlighted(report: CanonicalReport, records: list[tuple], highlight: dict[str, Any] | None,
                 language: str) -> list[int]:
    """Indexes of the records whose ``highlight.column`` reads ``highlight.equals`` (R-11):
    the cell text with plain digits (a quantity column's thousands marks are not compared,
    so ``equals: -1000`` matches a cell shown ``-1.000``); a missing value never matches. A column the table does not
    have fails loud — a flag that can never match would silently highlight nothing."""
    if not highlight:
        return []
    names = [str(name) for name in report.frame.columns]
    if highlight["column"] not in names:
        raise ValueError(f"report image highlight column {highlight['column']!r} is not a "
                         f"column of the image ({', '.join(names)})")
    at = names.index(highlight["column"])
    return [i for i, row in enumerate(records)
            if _cell_text(row[at], "", language) == highlight["equals"]]


def _fitted_table(report: CanonicalReport, language: str, styles: Any, width: float,
                  highlight: dict[str, Any] | None = None) -> Any:
    """The table across the page width, columns by content and wrapped: a wide table can not
    run off the page. Cells go through ``Paragraph``, so their text is escaped. No rows ⇒ one
    row of the absent label: a reader never takes an empty grid for a checked result.
    ``highlight`` (R-11) draws the matching rows on its fill, bold when asked; columns are
    already measured in the bold face, so a bold row wraps like a plain one."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Paragraph, Table

    absent = ABSENT
    body = styles["BodyText"]
    head = ParagraphStyle("TableHead", parent=body, fontName="ReportNotoBold")
    columns = report.frame.columns
    if not len(columns):
        raise ValueError("report image needs at least one column")
    names = [str(name) for name in columns]
    data = list(report.frame.itertuples(index=False, name=None))
    marked = set(_highlighted(report, data, highlight, language))
    records = data or [(None,) * len(columns)]
    quantity = [name in report.number_columns for name in columns]
    cells = [[_cell_text(value, absent, language, quantity=quantity[i])
              for i, value in enumerate(row)] for row in records]

    def bold(text: str) -> float:  # the header is the wider face: measured as drawn
        return stringWidth(text, head.fontName, head.fontSize)

    def plain(text: str) -> float:
        return stringWidth(text, body.fontName, body.fontSize)

    widths = _column_widths([[name, *(row[i] for row in cells)] for i, name in enumerate(names)],
                            lambda text: max(bold(text), plain(text)), width, head=1)
    room = [w - _CELL_PADDING_PT for w in widths]
    rows = [[Paragraph(_soft_broken(name, bold, room[i]), head) for i, name in enumerate(names)]]
    strong = bool(highlight and highlight.get("bold"))
    rows.extend([Paragraph(_soft_broken(text, bold, room[i]), head)
                 if strong and r in marked else Paragraph(_soft_broken(text, plain, room[i]), body)
                 for i, text in enumerate(row)] for r, row in enumerate(cells))
    table = Table(rows, colWidths=widths, repeatRows=1)
    if marked:
        from reportlab.lib import colors
        from reportlab.platypus import TableStyle

        fill = colors.HexColor(highlight["fill"])
        table.setStyle(TableStyle([("BACKGROUND", (0, r + 1), (-1, r + 1), fill)
                                   for r in sorted(marked)]))
    return table


def _drawn_at(language: str) -> str:
    """When a png is fetched, to the minute in the tenant's own time, no zone named (AD-33, #2361):
    the image outlives the run on a ticket; nothing inside it would say which moment it describes."""
    from services.api.config_tunables import tenant_timezone

    moment = datetime.now(ZoneInfo(tenant_timezone())).strftime("%d/%m/%Y %H:%M")
    return (f"System checked at {moment}" if language == "en"
            else f"Thời gian kiểm tra hệ thống {moment}")  # #2661


def _pdf_bytes(
    report: CanonicalReport, language: str, *, image: DeliveryRequest | None = None,
    header: dict[str, Any] | None = None,
) -> bytes:
    """``image`` is the png deliverable this PDF is rasterized for: an A3 tile, its heading
    lines (title, info block, source line) and the moment it is drawn above a table fitted
    to the page. ``header`` is the record the info lines' ``from`` fields read."""
    from reportlab.lib.pagesizes import A3, A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib import colors

    regular = _ASSET_DIR / "NotoSans-Regular.ttf"
    bold = _ASSET_DIR / "NotoSans-Bold.ttf"
    if not regular.is_file() or not bold.is_file():
        raise RuntimeError("PDF renderer requires bundled NotoSans-Regular.ttf and NotoSans-Bold.ttf")
    global _FONTS_REGISTERED
    with _FONT_LOCK:
        if not _FONTS_REGISTERED:
            pdfmetrics.registerFont(TTFont("ReportNoto", str(regular)))
            pdfmetrics.registerFont(TTFont("ReportNotoBold", str(bold)))
            _FONTS_REGISTERED = True
    output = BytesIO()
    margins = {f"{side}Margin": _PNG_MARGIN_PT for side in ("left", "right", "top", "bottom")}
    document = SimpleDocTemplate(output, pagesize=A3 if image else A4,
                                 **(margins if image else {}))
    styles = getSampleStyleSheet()
    styles["BodyText"].fontName = "ReportNoto"
    styles["Heading1"].fontName = "ReportNotoBold"
    story = []
    if image and image.title:
        story.append(Paragraph(escape(image.title), styles["Heading1"]))
    if image and image.info:
        story.append(info_table(info_lines(image, header, language), styles, document.width))
        story.append(Spacer(1, 6))
    if image and image.show_source_line:
        story.append(Paragraph(escape(source_line(image, _drawn_at(language))), styles["BodyText"]))
        story.append(Spacer(1, 6))
    if report.kind == "extraction":
        for index, line in enumerate(_plain_text(report, language).splitlines()):
            story.append(Paragraph(escape(line) or " ", styles["Heading1"] if index == 0 else styles["BodyText"]))
            story.append(Spacer(1, 6))
    elif image:
        table = _fitted_table(report, language, styles, document.width, image.highlight)
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)
    else:
        rows = [[str(column) for column in report.frame.columns]]
        rows.extend([["" if value is None else str(value) for value in row]
                    for row in report.frame.itertuples(index=False, name=None)])
        table = Table(rows, repeatRows=1)
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "ReportNotoBold"),
            ("FONTNAME", (0, 1), (-1, -1), "ReportNoto"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ]))
        story.append(table)
    document.build(story)
    return output.getvalue()


def _png_bytes(report: CanonicalReport, request: DeliveryRequest, language: str,
               header: dict[str, Any] | None = None) -> bytes:
    """The PDF render as ONE image, so the bundled Vietnamese font applies unchanged.

    Pages are cropped to their printed part and stacked: every row stays at reading size and
    each page repeats the header row. Scaling them onto one page would shrink the digits past
    reading, and a split into several files would break the one-file hand-on."""
    import pymupdf

    document = pymupdf.open(stream=_pdf_bytes(report, language, image=request, header=header),
                            filetype="pdf")
    try:
        if document.page_count > PNG_MAX_PAGES:
            raise ValueError(
                f"report image would span {document.page_count} pages "
                f"(limit {PNG_MAX_PAGES}); reduce the rows")
        strips = []
        for index in range(document.page_count):
            page = document.load_page(index)
            printed = [rect for _, rect in page.get_bboxlog()]
            top = min((rect[1] for rect in printed), default=0) - _PNG_PAGE_EDGE_PT
            bottom = max((rect[3] for rect in printed), default=page.rect.height)
            clip = pymupdf.Rect(0, max(top, 0), page.rect.width,
                                min(bottom + _PNG_PAGE_EDGE_PT, page.rect.height))
            strips.append(page.get_pixmap(dpi=PNG_DPI, clip=clip, alpha=False))
    finally:
        document.close()
    canvas = pymupdf.Pixmap(
        pymupdf.csRGB,
        pymupdf.IRect(0, 0, max(s.width for s in strips), sum(s.height for s in strips)),
        False,
    )
    canvas.clear_with(255)
    offset = 0
    for strip in strips:
        strip.set_origin(0, offset)
        canvas.copy(strip, strip.irect)
        offset += strip.height
    content = bytes(canvas.tobytes("png"))
    if len(content) > PNG_MAX_BYTES:
        raise ValueError(
            f"report image is {len(content)} bytes, over the {PNG_MAX_BYTES}-byte limit; "
            "reduce the rows")
    return content


def _template_bytes(
    report: CanonicalReport, template: dict[str, Any], language: str,
    loader: "Callable[[dict[str, Any]], bytes] | None", warnings: "list[str] | None",
    diff: "list[dict[str, Any]] | None" = None,
) -> bytes:
    """Write the report into a COPY of the input workbook.

    ``mode = "fill"`` (default, R-9/R-13) replaces the target sheet's data block;
    ``mode = "update_by_key"`` (cowork-sheet-row-enrich H7) updates the cells of the rows the
    frame names and reports every row × field it considered into ``diff``; ``mode = "marker"``
    (hr-12-bhxh-decrease-resigned R-6) writes at the template's ``{{field}}`` row, patching
    only that sheet's XML."""
    if loader is None:
        raise ValueError("report template needs the input workbook, which this path does not provide")
    frame = _neutralize_csv_injection(_presentation_frame(report, language))
    label = str(template.get("input") or "workbook mẫu")
    if template.get("mode") == "update_by_key":
        from .template_update import update_cells_by_key

        filled = update_cells_by_key(
            frame, loader(template), sheet=template.get("sheet"), key=template["key"],
            set=template["set"], stamp=template.get("stamp"), note=template.get("note"),
            label=label,
        )
        if diff is not None:
            diff.extend(filled.diff)
    elif template.get("mode") == "marker":
        from .template_marker import fill_marker_template

        filled = fill_marker_template(
            frame, loader(template), sheet=template.get("sheet"),
            sheet_pattern=template.get("sheet_pattern"), label=label,
            optional=tuple(template.get("optional_columns") or ()),
        )
    else:
        from .template_writer import fill_template_sheet

        filled = fill_template_sheet(
            frame, loader(template), sheet=template.get("sheet"),
            sheet_pattern=template.get("sheet_pattern"), label=label,
        )
    if warnings is not None:
        warnings.extend(filled.warnings)
    return filled.content


def _docx_template_bytes(
    report: CanonicalReport, template: dict[str, Any], language: str,
    loader: "Callable[[dict[str, Any]], bytes] | None", warnings: "list[str] | None",
) -> bytes:
    """Fill the Word template's ``{{field}}`` markers (spec hr-16 G-1); no CSV-injection
    prefixing (that guards spreadsheet formulas, not Word text)."""
    if loader is None:
        raise ValueError("report template needs the input document, which this path does not provide")
    from .template_docx_marker import fill_docx_marker

    filled = fill_docx_marker(_presentation_frame(report, language), loader(template),
                              label=str(template.get("input") or "tệp Word mẫu"))
    if warnings is not None:
        warnings.extend(filled.warnings)
    return filled.content


def render_delivery(
    report: CanonicalReport, request: DeliveryRequest, language: str, *,
    template_loader: "Callable[[dict[str, Any]], bytes] | None" = None,
    warnings: "list[str] | None" = None,
    diff: "list[dict[str, Any]] | None" = None,
    header: dict[str, Any] | None = None,
) -> RenderedDelivery:
    from .metrics import REPORT_RENDER_ERRORS, REPORT_RENDER_SECONDS

    started = perf_counter()
    capability = CAPABILITIES[request.format]
    try:
        text = None
        content = None
        if request.format == "text":
            text = _plain_text(report, language)
        elif request.format == "md":
            rendered = render_markdown(report, language)
            text = rendered if request.channel == "inline" else None
            content = None if request.channel == "inline" else rendered.encode("utf-8")
        elif request.format == "txt":
            content = _plain_text(report, language).encode("utf-8")
        elif request.format == "xlsx" and request.template:
            content = _template_bytes(
                report, request.template, language, template_loader, warnings, diff)
        elif request.format == "docx" and request.template:
            content = _docx_template_bytes(
                report, request.template, language, template_loader, warnings)
        elif request.format in {"csv", "xlsx"}:
            content = _tabular_bytes(report, request.format, language)
        elif request.format == "docx":
            content = _docx_bytes(report, language)
        elif request.format == "pdf":
            content = _pdf_bytes(report, language)
        elif request.format == "png":
            content = _png_bytes(report, request, language, header)
        else:  # capability registry and renderer dispatch must never drift
            raise RuntimeError(f"no renderer registered for {request.format!r}")
        return RenderedDelivery(request.channel, request.format, request.filename,
                                capability.media_type, text=text, content=content)
    except Exception:
        REPORT_RENDER_ERRORS.labels(format=request.format).inc()
        raise
    finally:
        REPORT_RENDER_SECONDS.labels(format=request.format).observe(perf_counter() - started)
