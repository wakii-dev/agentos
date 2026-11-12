"""Info lines of a report image (spec ams-inc-15-1-aegis R-11): label | value pairs printed as
a two-column block under the image's title, like the header rows of a sheet. Part of the png
renderer (``renderers._pdf_bytes``), split out for the file-size budget."""

from __future__ import annotations

from typing import Any
from xml.sax.saxutils import escape

from .capabilities import DeliveryRequest


def info_lines(request: DeliveryRequest, header: dict[str, Any] | None, language: str
               ) -> list[tuple[str, str]]:
    """``(label, text)`` of the image's info lines (R-11): a literal ``value`` or the ``from``
    field of the header record; a field the record lacks fails loud."""
    from .renderers import _cell_text

    absent = "not available" if language == "en" else "chưa có"
    lines = []
    for entry in request.info or ():
        if "from" in entry:
            if entry["from"] not in (header or {}):
                raise ValueError(f"report image info line {entry['label']!r}: the header "
                                 f"record has no field {entry['from']!r}")
            value = (header or {})[entry["from"]]
        else:
            value = entry["value"]
        lines.append((entry["label"], _cell_text(value, absent, language)))
    return lines


def info_table(lines: list[tuple[str, str]], styles: Any, width: float) -> Any:
    """The info lines as a two-column block (label | value), like a sheet's header rows."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Paragraph, Table, TableStyle

    from .renderers import _CELL_PADDING_PT, _soft_broken

    body = styles["BodyText"]
    head = ParagraphStyle("InfoLabel", parent=body, fontName="ReportNotoBold")
    label_width = min(width * 0.4, _CELL_PADDING_PT + max(
        stringWidth(label, head.fontName, head.fontSize) for label, _ in lines))
    room = width - label_width - _CELL_PADDING_PT

    def plain(text: str) -> float:
        return stringWidth(text, body.fontName, body.fontSize)

    table = Table([[Paragraph(escape(label), head), Paragraph(_soft_broken(text, plain, room), body)]
                   for label, text in lines], colWidths=[label_width, width - label_width],
                  hAlign="LEFT")
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return table


__all__ = ["info_lines", "info_table"]
