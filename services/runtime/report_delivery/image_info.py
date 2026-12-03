"""Info lines of a report image (spec ams-inc-15-1-aegis R-11): label | value pairs printed as
a two-column block under the image's title, like the header rows of a sheet. Part of the png
renderer (``renderers._pdf_bytes``), split out for the file-size budget."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from .capabilities import DeliveryRequest


def info_lines(request: DeliveryRequest, header: dict[str, Any] | None, language: str
               ) -> list[tuple[str, str]]:
    """``(label, text)`` of the image's info lines (R-11): a literal ``value`` or the ``from``
    field of the header record; a field the record lacks fails loud."""
    from .renderers import ABSENT, _cell_text

    absent = ABSENT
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


_ISO_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:\d{2})?")


def local_times(text: str) -> str:
    """Every ISO date-time in a cell as ``dd/mm/yyyy hh:mm`` in the tenant's own time, no zone
    named (#2361): ``Z`` / an offset is shifted to the tenant zone, an offset-less one is already
    local; anything else in the cell stays as it is. Applied by ``_cell_text`` to EVERY cell of
    every image / PDF, so a text shaped like ISO but not a real time is returned untouched."""
    from services.api.config_tunables import tenant_timezone

    def one(match: re.Match) -> str:
        zone = match.group(1)
        try:
            moment = datetime.strptime(match.group(0)[:16], "%Y-%m-%dT%H:%M")
        except ValueError:  # shaped like ISO but not a time (month 13, hour 25): as sent
            return match.group(0)
        if zone:
            sign = -1 if zone[0] == "-" else 1
            shift = timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6])) if zone != "Z" else timedelta()
            moment = (moment.replace(tzinfo=timezone(sign * shift))
                      .astimezone(ZoneInfo(tenant_timezone())).replace(tzinfo=None))
        return moment.strftime("%d/%m/%Y %H:%M")

    return _ISO_TIME.sub(one, text)


def source_line(request: DeliveryRequest, drawn_at: str) -> str:
    """The image's footer, one line: its source note, then the moment it was fetched
    (``Nguồn: … · Thời gian kiểm tra hệ thống …``, #2361); the moment alone when the request names no source."""
    return " · ".join(part for part in (request.source_note, drawn_at) if part)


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


__all__ = ["info_lines", "info_table", "local_times", "source_line"]
