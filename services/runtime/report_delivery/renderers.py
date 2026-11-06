"""Pure renderers from one canonical report model to requested deliveries."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Any, Callable
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from numpy import floating
from pandas import isna
from pandas.api.types import is_scalar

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
#: Pages one image may stitch: a raster page is ~8 MB in memory at PNG_DPI, so this bounds
#: the worker's memory before PNG_MAX_BYTES can be measured.
PNG_MAX_PAGES = 20
PNG_DPI = 150
#: White space kept above and under the printed part of a page (PDF points).
_PNG_PAGE_EDGE_PT = 12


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


def _cell_text(value: Any, absent: str) -> str:
    """One table cell for a reader: a missing value says so (never blank, ``nan`` or 0) and a
    whole number that pandas widened to float (a column with a gap) stays a whole number."""
    if value is None or (is_scalar(value) and isna(value)):
        return absent
    if isinstance(value, (float, floating)) and value.is_integer():
        return str(int(value))
    return str(value).strip() or absent


def _fitted_table(report: CanonicalReport, language: str, styles: Any, width: float) -> Any:
    """The table in equal columns of the page width, wrapped: a wide table can not run off
    the page. Cells go through ``Paragraph``, so their text is escaped. No rows ⇒ one row of
    the absent label: a reader never takes an empty grid for a checked result."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, Table

    absent = "not available" if language == "en" else "chưa có"
    head = ParagraphStyle("TableHead", parent=styles["BodyText"], fontName="ReportNotoBold")
    columns = report.frame.columns
    rows = [[Paragraph(escape(str(name)), head) for name in columns]]
    records = list(report.frame.itertuples(index=False, name=None)) or [(None,) * len(columns)]
    rows.extend([Paragraph(escape(_cell_text(value, absent)), styles["BodyText"]) for value in row]
                for row in records)
    return Table(rows, colWidths=[width / len(columns)] * len(columns), repeatRows=1)


def _drawn_at(language: str) -> str:
    """The moment a png is drawn, zone named (spec ams-inc-08-1-aegis AD-33): the image outlives
    the run on a ticket and nothing inside it would say which moment its numbers describe."""
    from services.api.config_tunables import tenant_timezone

    zone = tenant_timezone()
    moment = datetime.now(ZoneInfo(zone)).strftime("%d/%m/%Y %H:%M:%S")
    return f"Drawn at {moment} ({zone})" if language == "en" else f"Ảnh tạo lúc {moment} ({zone})"


def _pdf_bytes(
    report: CanonicalReport, language: str, *, image: DeliveryRequest | None = None
) -> bytes:
    """``image`` is the png deliverable this PDF is rasterized for: landscape, its heading
    lines and the moment it is drawn above a table fitted to the page."""
    from reportlab.lib.pagesizes import A4, landscape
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
    document = SimpleDocTemplate(output, pagesize=landscape(A4) if image else A4)
    styles = getSampleStyleSheet()
    styles["BodyText"].fontName = "ReportNoto"
    styles["Heading1"].fontName = "ReportNotoBold"
    story = []
    if image and image.title:
        story.append(Paragraph(escape(image.title), styles["Heading1"]))
    if image and image.source_note:
        story.append(Paragraph(escape(image.source_note), styles["BodyText"]))
    if image:
        story.append(Paragraph(escape(_drawn_at(language)), styles["BodyText"]))
        story.append(Spacer(1, 6))
    if report.kind == "extraction":
        for index, line in enumerate(_plain_text(report, language).splitlines()):
            story.append(Paragraph(escape(line) or " ", styles["Heading1"] if index == 0 else styles["BodyText"]))
            story.append(Spacer(1, 6))
    elif image:
        table = _fitted_table(report, language, styles, document.width)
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


def _png_bytes(report: CanonicalReport, request: DeliveryRequest, language: str) -> bytes:
    """The PDF render as ONE image, so the bundled Vietnamese font applies unchanged.

    Pages are cropped to their printed part and stacked: every row stays at reading size and
    each page repeats the header row. Scaling them onto one page would shrink the digits past
    reading, and a split into several files would break the one-file hand-on."""
    import pymupdf

    document = pymupdf.open(stream=_pdf_bytes(report, language, image=request), filetype="pdf")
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


def render_delivery(
    report: CanonicalReport, request: DeliveryRequest, language: str, *,
    template_loader: "Callable[[dict[str, Any]], bytes] | None" = None,
    warnings: "list[str] | None" = None,
    diff: "list[dict[str, Any]] | None" = None,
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
        elif request.format in {"csv", "xlsx"}:
            content = _tabular_bytes(report, request.format, language)
        elif request.format == "docx":
            content = _docx_bytes(report, language)
        elif request.format == "pdf":
            content = _pdf_bytes(report, language)
        elif request.format == "png":
            content = _png_bytes(report, request, language)
        else:  # capability registry and renderer dispatch must never drift
            raise RuntimeError(f"no renderer registered for {request.format!r}")
        return RenderedDelivery(request.channel, request.format, request.filename,
                                capability.media_type, text=text, content=content)
    except Exception:
        REPORT_RENDER_ERRORS.labels(format=request.format).inc()
        raise
    finally:
        REPORT_RENDER_SECONDS.labels(format=request.format).observe(perf_counter() - started)
