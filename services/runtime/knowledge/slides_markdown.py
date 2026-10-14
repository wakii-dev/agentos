"""PowerPoint (.pptx) → canonical Markdown for the KB (TD-0281, generic).

Policy is sometimes published as a deck (onboarding briefings, benefit summaries,
process walkthroughs). The KB ingests Markdown and its splitter keys off heading
levels, so each SLIDE becomes its own section — one retrievable unit with a
citable number:

    ## Slide 3 · <slide title>
    - <bullet / paragraph>
    - <bullet / paragraph>
    | col | col |          (one Markdown table per table shape)
    | --- | --- |
    ### Ghi chú trình bày      (speaker notes, only when present)
    <notes text>

Design mirrors :mod:`sheet_markdown` (the other KB-owned renderer for a shape
Part A has no document materializer for):

* **Verbatim text.** Values get ``str()`` + whitespace collapse and nothing else —
  the span verifier and the FAQ publish gate compare numbers against this text.
* **Reading order.** Shapes are walked in the slide's shape order; a group shape is
  walked recursively so nested text is not dropped.
* **Speaker notes are included** (they often hold the actual policy explanation the
  slide only summarises) but kept under a sub-heading so a citation can tell them
  apart from what the slide shows.
* **Hard caps fail LOUD** with a Vietnamese message instead of truncating a policy.

python-pptx is read-only here (Context7 /scanny/python-pptx): ``Presentation`` over
a file-like object, ``shape.has_text_frame`` / ``shape.has_table`` guards, and
``slide.has_notes_slide`` BEFORE ``slide.notes_slide`` (the latter CREATES a notes
part when absent — a write we must not perform while reading).
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Any, Iterator

#: A deck past this many slides is a training course, not a policy — ask for a split.
MAX_SLIDES = 500
#: Same total-character ceiling as the workbook renderer.
MAX_TOTAL_CHARS = 2_000_000
#: Heading used for speaker notes (Vietnamese: the KB's document language).
NOTES_HEADING = "Ghi chú trình bày"

_WS = re.compile(r"\s+")
# MSO_SHAPE_TYPE.GROUP == 6; compared numerically so the enum import stays optional.
_GROUP_SHAPE_TYPE = 6


class SlideParseError(ValueError):
    """The deck could not be rendered (message is user-facing Vietnamese)."""

    def __init__(self, message: str, *, code: str) -> None:
        self.code = code
        super().__init__(message)


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return _WS.sub(" ", str(value)).strip()


def _walk_shapes(shapes: Any) -> Iterator[Any]:
    """Yield every shape in reading order, descending into group shapes."""
    for shape in shapes:
        if getattr(shape, "shape_type", None) == _GROUP_SHAPE_TYPE:
            nested = getattr(shape, "shapes", None)
            if nested is not None:
                yield from _walk_shapes(nested)
                continue
        yield shape


def _table_lines(table: Any) -> list[str]:
    """Render a table shape as a Markdown table (header = first row)."""
    rows = [[_clean(cell.text) for cell in row.cells] for row in table.rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    header = rows[0]
    lines = ["| " + " | ".join(header) + " |",
             "| " + " | ".join("---" for _ in header) + " |"]
    lines.extend("| " + " | ".join(r) + " |" for r in rows[1:])
    return lines


def _slide_title(slide: Any) -> str:
    """The slide's title placeholder text, or ``""`` when the layout has none."""
    try:
        title_shape = slide.shapes.title
    except (AttributeError, ValueError):
        return ""
    if title_shape is None:
        return ""
    return _clean(getattr(title_shape, "text", ""))


def _notes_text(slide: Any) -> str:
    """Speaker notes, or ``""``. Guarded by ``has_notes_slide`` so reading a deck
    never CREATES a notes part (``slide.notes_slide`` would)."""
    if not getattr(slide, "has_notes_slide", False):
        return ""
    try:
        frame = slide.notes_slide.notes_text_frame
    except (AttributeError, ValueError):
        return ""
    return _clean(getattr(frame, "text", "")) if frame is not None else ""


def _render_slide(index: int, slide: Any) -> str:
    """One ``## Slide n`` section: title, body bullets, tables, then notes."""
    title = _slide_title(slide)
    heading = f"## Slide {index}" + (f" · {title}" if title else "")
    body: list[str] = []
    tables: list[str] = []
    for shape in _walk_shapes(slide.shapes):
        if getattr(shape, "has_table", False):
            tables.extend(_table_lines(shape.table))
            continue
        if not getattr(shape, "has_text_frame", False):
            continue
        text = _clean(getattr(shape, "text", ""))
        if not text or text == title:
            continue  # the title is already the heading — do not repeat it
        for paragraph in shape.text_frame.paragraphs:
            line = _clean("".join(run.text for run in paragraph.runs))
            if line:
                body.append(f"- {line}")

    parts = [heading]
    if body:
        parts.append("\n".join(body))
    if tables:
        parts.append("\n".join(tables))
    notes = _notes_text(slide)
    if notes:
        parts.append(f"### {NOTES_HEADING}\n{notes}")
    # Heading-only slides (a section divider, or an image-only slide) carry no
    # answerable content; the caller drops them rather than indexing empty sections.
    return "\n\n".join(parts) if (body or tables or notes) else ""


def pptx_to_markdown(content: bytes, filename: str = "") -> str:
    """Render every slide; raise :class:`SlideParseError` on failure."""
    try:
        from pptx import Presentation
        from pptx.exc import PackageNotFoundError
    except ImportError as exc:  # pragma: no cover — python-pptx is a pinned dependency
        raise SlideParseError(
            "Thiếu thư viện đọc PowerPoint (python-pptx).", code="parse_failed") from exc
    try:
        deck = Presentation(io.BytesIO(content))
    except (PackageNotFoundError, zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise SlideParseError(
            f"Không đọc được tệp PowerPoint {filename or ''}: {type(exc).__name__}.",
            code="parse_failed") from exc

    blocks: list[str] = []
    total = 0
    for index, slide in enumerate(deck.slides, start=1):
        if index > MAX_SLIDES:
            raise SlideParseError(
                f"Tệp trình chiếu có hơn {MAX_SLIDES} slide — hãy tách tệp.",
                code="oversize")
        text = _render_slide(index, slide)
        if not text:
            continue
        total += len(text)
        if total > MAX_TOTAL_CHARS:
            raise SlideParseError(
                "Tệp trình chiếu quá lớn để nạp — hãy tách tệp.", code="oversize")
        blocks.append(text)
    return "\n\n".join(blocks).strip()


def slide_count(content: bytes) -> int:
    """Number of slides in the deck (``0`` when unreadable) — provenance only."""
    try:
        from pptx import Presentation

        return len(Presentation(io.BytesIO(content)).slides)
    except Exception:  # noqa: BLE001 — a count is metadata; the parse itself fails loud
        return 0


__all__ = [
    "MAX_SLIDES", "MAX_TOTAL_CHARS", "NOTES_HEADING", "SlideParseError",
    "pptx_to_markdown", "slide_count",
]
