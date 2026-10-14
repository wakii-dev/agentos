"""Pure renderers from one canonical report model to requested deliveries."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Callable
from xml.sax.saxutils import escape

from .capabilities import CAPABILITIES, DeliveryRequest
from .contracts import CanonicalReport, RenderedDelivery
from .presentation import render_extraction_text, render_markdown


_ASSET_DIR = Path(__file__).with_name("assets")
_FONT_LOCK = Lock()
_FONTS_REGISTERED = False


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


# OWASP CSV-injection triggers: a spreadsheet (Excel/Sheets/LibreOffice) executes any
# cell whose text starts with one of these as a formula/DDE. Leading tab/CR can also be
# interpreted as a formula lead-in by some parsers, so they are neutralized too.
_FORMULA_TRIGGERS = frozenset("=+-@\t\r")


def _neutralize_csv_injection(frame):
    """Make a tabular frame safe to open in a spreadsheet (OWASP CSV Injection / DDE).

    The report source (document/URL) is UNTRUSTED and a "verified" value only means it
    was grounded in the source — not that it is safe active content. A STRING cell whose
    first character is a formula trigger (``= + - @`` or a leading tab/CR) is prefixed with
    a single quote so the spreadsheet renders it as LITERAL TEXT instead of executing it.
    Numeric/other cells are not a vector and are left untouched. Applies to every tabular
    export (extraction verified values AND table/json cells)."""
    # Map every column and gate on ``isinstance(cell, str)`` INSIDE the callable — do
    # NOT pre-filter by ``dtype == object``: newer pandas infers a dedicated ``str``
    # (and ``string``/pyarrow) dtype for text columns, so an object-only gate would skip
    # exactly the string cells that are the injection vector. Non-string cells fail the
    # isinstance check and pass through unchanged (numeric dtype preserved).
    def _neutralize_cell(cell):
        if isinstance(cell, str) and cell[:1] in _FORMULA_TRIGGERS:
            return f"'{cell}"
        return cell

    safe = frame.copy()
    for column in safe.columns:
        safe[column] = safe[column].map(_neutralize_cell)
    return safe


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


def _pdf_bytes(report: CanonicalReport, language: str) -> bytes:
    from reportlab.lib.pagesizes import A4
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
    document = SimpleDocTemplate(output, pagesize=A4)
    styles = getSampleStyleSheet()
    styles["BodyText"].fontName = "ReportNoto"
    styles["Heading1"].fontName = "ReportNotoBold"
    story = []
    if report.kind == "extraction":
        for index, line in enumerate(_plain_text(report, language).splitlines()):
            story.append(Paragraph(escape(line) or " ", styles["Heading1"] if index == 0 else styles["BodyText"]))
            story.append(Spacer(1, 6))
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


def _template_bytes(
    report: CanonicalReport, template: dict[str, str], language: str,
    loader: "Callable[[dict[str, str]], bytes] | None", warnings: "list[str] | None",
) -> bytes:
    """R-9/R-13: fill the template's target sheet on a COPY of the input workbook."""
    if loader is None:
        raise ValueError("report template needs the input workbook, which this path does not provide")
    from .template_writer import fill_template_sheet

    frame = _neutralize_csv_injection(_presentation_frame(report, language))
    filled = fill_template_sheet(
        frame, loader(template), sheet=template.get("sheet"),
        sheet_pattern=template.get("sheet_pattern"), label=str(template.get("input") or "workbook mẫu"),
    )
    if warnings is not None:
        warnings.extend(filled.warnings)
    return filled.content


def render_delivery(
    report: CanonicalReport, request: DeliveryRequest, language: str, *,
    template_loader: "Callable[[dict[str, str]], bytes] | None" = None,
    warnings: "list[str] | None" = None,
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
            content = _template_bytes(report, request.template, language, template_loader, warnings)
        elif request.format in {"csv", "xlsx"}:
            content = _tabular_bytes(report, request.format, language)
        elif request.format == "docx":
            content = _docx_bytes(report, language)
        elif request.format == "pdf":
            content = _pdf_bytes(report, language)
        else:  # capability registry and renderer dispatch must never drift
            raise RuntimeError(f"no renderer registered for {request.format!r}")
        return RenderedDelivery(request.channel, request.format, request.filename,
                                capability.media_type, text=text, content=content)
    except Exception:
        REPORT_RENDER_ERRORS.labels(format=request.format).inc()
        raise
    finally:
        REPORT_RENDER_SECONDS.labels(format=request.format).observe(perf_counter() - started)
