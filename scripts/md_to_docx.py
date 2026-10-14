#!/usr/bin/env python3
"""Convert Markdown BRD docs → .docx (Word) for BU — python-docx only, no pandoc.

Scoped to the constructs the BRD template/samples use (NOT a general Markdown
engine): ATX headings (# .. ####), pipe tables (``| a | b |`` with a ``---``
separator row), bullet + checkbox lists (``- ``, ``- [ ]``, ``- [x]``),
blockquotes (``>``), horizontal rules (``---``), and inline ``**bold**`` / ``` `code` ```.

Why hand-rolled: the repo ships python-docx (1.2.0) but no pandoc/markdown lib; a
focused converter gives BU a clean, editable Word file without a new dependency.

Usage:
    python scripts/md_to_docx.py path/to/file.md [more.md ...]
    # writes path/to/file.docx next to each input
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt

#: Inline split: keep **bold** and `code` spans as their own tokens.
_INLINE_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")
_HR_RE = re.compile(r"-{3,}")
_HEADING_RE = re.compile(r"(#{1,6})\s+(.*)")
_BULLET_RE = re.compile(r"[-*]\s+(.*)")
_SEP_CELL_RE = re.compile(r":?-{2,}:?")


def _has_style(doc: Document, name: str) -> bool:
    try:
        doc.styles[name]
        return True
    except KeyError:
        return False


def _add_inline(paragraph, text: str) -> None:
    """Append ``text`` to ``paragraph``, rendering **bold** and `code` runs."""
    for part in _INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            paragraph.add_run(part[1:-1]).font.name = "Consolas"
        else:
            paragraph.add_run(part)


def _is_table_row(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and s.endswith("|") and len(s) > 1


def _split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_separator_row(line: str) -> bool:
    cells = [c for c in _split_row(line) if c != ""]
    return bool(cells) and all(_SEP_CELL_RE.fullmatch(c) for c in cells)


def _pick_table_style(doc: Document) -> str:
    for name in ("Light Grid Accent 1", "Light Grid", "Table Grid"):
        if _has_style(doc, name):
            return name
    return "Table Grid"


def _add_table(doc: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    ncols = max(len(r) for r in rows)
    table = doc.add_table(rows=0, cols=ncols)
    table.style = _pick_table_style(doc)
    for r_idx, row in enumerate(rows):
        cells = table.add_row().cells
        for c_idx in range(ncols):
            cell = cells[c_idx]
            cell.text = ""  # drop the default empty run
            _add_inline(cell.paragraphs[0], row[c_idx] if c_idx < len(row) else "")
            if r_idx == 0:  # bold header row
                for run in cell.paragraphs[0].runs:
                    run.bold = True


def convert(md_path: Path) -> Path:
    """Convert one Markdown file to a .docx alongside it; return the output path."""
    lines = md_path.read_text(encoding="utf-8").splitlines()
    doc = Document()
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()

        if _is_table_row(line):  # table block
            block = []
            while i < n and _is_table_row(lines[i]):
                block.append(lines[i])
                i += 1
            _add_table(doc, [_split_row(b) for b in block if not _is_separator_row(b)])
            continue

        if not stripped:
            i += 1
            continue

        if _HR_RE.fullmatch(stripped):  # horizontal rule → visual gap
            doc.add_paragraph()
            i += 1
            continue

        m = _HEADING_RE.match(stripped)
        if m:
            doc.add_heading(m.group(2).strip(), level=min(len(m.group(1)), 4))
            i += 1
            continue

        if stripped.startswith(">"):  # blockquote
            content = stripped.lstrip(">").strip()
            if _has_style(doc, "Quote"):
                para = doc.add_paragraph(style="Quote")
            else:
                para = doc.add_paragraph()
                para.paragraph_format.left_indent = Pt(18)
            _add_inline(para, content)
            for run in para.runs:
                run.italic = True
            i += 1
            continue

        mb = _BULLET_RE.match(stripped)
        if mb:  # bullet / checkbox list item
            item = re.sub(r"^\[ \]\s*", "☐ ", mb.group(1))
            item = re.sub(r"^\[[xX]\]\s*", "☑ ", item)
            _add_inline(doc.add_paragraph(style="List Bullet"), item)
            i += 1
            continue

        _add_inline(doc.add_paragraph(), stripped)  # plain paragraph
        i += 1

    out = md_path.with_suffix(".docx")
    doc.save(str(out))
    return out


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    rc = 0
    for arg in argv:
        p = Path(arg)
        if not p.exists():
            print(f"skip (not found): {p}")
            rc = 1
            continue
        print(f"{p} -> {convert(p)}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
