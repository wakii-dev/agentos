"""Text provenance — the person's INSTRUCTION lines vs the DATA they pasted (spec
``teach-recorded-workflow-e2e`` R-2 / R-9; golden round 4, moved out of ``_op_grounding``
in round 5 with no behaviour change).

Harness mapping (rules §0): **Context / Security** — a step, a message, an approval or a
recipient is evidenced ONLY by the person's own instruction lines; words inside pasted data
(header lines, table / sheet / CSV rows, fenced or quoted blocks) are data, never a request.
The same header-line parser feeds the written-header reading of the grounding layer
(``_analysis_grounding.written_headers``) — one parser for headers AND provenance.

Structural only (no word lists). Pure + deterministic.
"""
from __future__ import annotations

import re
from typing import Any

#: A header line as people paste it: ``<file>: a | b | c`` (an optional list marker in
#: front). ``|`` / tab separate cells for any label; ``;`` / ``,`` only when the label is a
#: file name (has an extension) — so a prose line "Bước 1: tải, lọc" is never a header.
_HEADER_LINE_RE = re.compile(r"^\s*(?:[-*•+]|\d{1,2}[.)])?\s*(?P<file>[^:\n]{1,120}?)\s*:\s*(?P<cells>.+)$")
_FILE_NAME_RE = re.compile(r"\.[A-Za-z0-9]{2,5}$")
#: A file token anywhere in a text: a name of word characters / ``-`` / ``.`` ending in an
#: extension (``may_chu.csv``, ``Sổ-cái.2026.xlsx``) — the same shape :data:`_FILE_NAME_RE`
#: requires of a header label, with a letter in the extension (``1.25`` is a number).
_FILE_TOKEN_RE = re.compile(
    r"(?<![\w.-])\w[\w.-]{0,118}\.(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{2,5}(?![\w-])")
_HEADER_CELL_MAX_WORDS = 8
_HEADER_CELL_MAX_CHARS = 80
#: Block markers of pasted content: a fence (``` / ~~~ / """), a quoted line (``>``), a
#: markdown table rule (``|---|---|``).
_FENCE_RE = re.compile(r'^\s*(```|~~~|""")')
_QUOTED_LINE_RE = re.compile(r"^\s*>")
_TABLE_RULE_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
#: A comma / semicolon separated row: ≥ this many cells, ≥ 2 of them single tokens.
_CSV_MIN_CELLS = 3
#: A TYPED cell — a number / date / code with a digit, or an e-mail address: what a pasted
#: data row has and a prose list ("Gửi cho: an, bình, chi") does not.
_TYPED_CELL_RE = re.compile(r"\d|@")


def header_cells(raw: str, *, file_like: bool) -> list[str]:
    """The cells of a header line's right-hand side (``[]`` = not a header)."""
    for sep in ("|", "\t") + ((";", ",") if file_like else ()):
        if sep in raw:
            cells = [" ".join(c.strip().strip("`\"'“”").split()) for c in raw.split(sep)]
            cells = [c for c in cells if c]
            if len(cells) >= 2 and all(len(c) <= _HEADER_CELL_MAX_CHARS
                                       and len(c.split()) <= _HEADER_CELL_MAX_WORDS
                                       for c in cells):
                return cells
            return []
    return []


def file_tokens(text: Any) -> list[str]:
    """Every file name written in ``text`` (:data:`_FILE_TOKEN_RE`), in order, casefolded —
    how a declared source and a pasted header line are matched by the FILE they name,
    whatever field (name, file name, description) the model wrote it in."""
    return list(dict.fromkeys(t.casefold() for t in _FILE_TOKEN_RE.findall(str(text or ""))))


def header_line(line: str) -> tuple[str, list[str]] | None:
    """``(file, columns)`` when ``line`` is a pasted header line, else ``None``."""
    m = _HEADER_LINE_RE.match(line)
    if not m:
        return None
    name = m.group("file").strip().strip("`\"'“”*")
    cells = header_cells(m.group("cells"), file_like=bool(_FILE_NAME_RE.search(name)))
    return (name, cells) if name and cells else None


def _table_row(line: str) -> bool:
    """A ``|`` / tab separated row of ≥ 2 cells (a pasted table / sheet row)."""
    for sep in ("|", "\t"):
        if sep in line:
            cells = [c for c in line.strip().strip("|").split(sep) if c.strip()]
            if len(cells) >= 2 or _TABLE_RULE_RE.match(line):
                return True
    return False


def _csv_cells(line: str) -> list[str]:
    sep = ";" if ";" in line else ","
    return [c.strip() for c in line.split(sep)]


def _csv_row(line: str) -> bool:
    """A comma / semicolon separated row: ≥ :data:`_CSV_MIN_CELLS` cells, ≥ 2 of them a
    single token (an id, a number, a date, an address) — prose clauses are phrases."""
    cells = _csv_cells(line)
    atoms = sum(1 for c in cells if c and len(c.split()) == 1)
    return len(cells) >= _CSV_MIN_CELLS and atoms >= 2


def _csv_block(lines: list[str]) -> bool:
    """Adjacent comma rows are a pasted table only when they have ONE cell count and at
    least one typed cell (:data:`_TYPED_CELL_RE`) — two prose lists of names are
    instructions, not data (review CMP-12)."""
    counts = {len(_csv_cells(line)) for line in lines}
    return len(counts) == 1 and any(_TYPED_CELL_RE.search(c) for line in lines
                                    for c in _csv_cells(line))


def text_provenance(text: Any) -> dict[str, Any]:
    """Split ``text`` into the person's INSTRUCTION lines and pasted DATA lines.

    Structural only: a DATA line is inside a fence, a quoted (``>``) line, a header line
    (:func:`header_line`), a table / sheet row (``|`` or tab cells, a ``|---|`` rule), or a
    comma / semicolon row (:func:`_csv_row`) right after another data line, or in a block
    of ≥ 2 such rows that reads as a table (:func:`_csv_block`). Everything else is
    instruction. A step, a message, an approval or a
    recipient is evidenced ONLY by instruction lines — words planted in pasted rows are
    data, never a request. Returns ``{"instruction", "data", "data_lines"}``."""
    lines = str(text or "").splitlines()
    data = [False] * len(lines)
    in_fence = False
    for i, line in enumerate(lines):
        if _FENCE_RE.match(line):
            data[i], in_fence = True, not in_fence
        elif in_fence or _QUOTED_LINE_RE.match(line) or header_line(line) or _table_row(line):
            data[i] = True
    csv = [not data[i] and _csv_row(line) for i, line in enumerate(lines)]
    i = 0
    while i < len(lines):
        if not csv[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(lines) and csv[j + 1]:
            j += 1                                   # lines[i..j] is one comma block
        after_data = i > 0 and data[i - 1]
        if after_data or (j > i and _csv_block(lines[i:j + 1])):
            for k in range(i, j + 1):
                data[k] = True
        i = j + 1
    return {"instruction": "\n".join(ln for ln, d in zip(lines, data) if not d),
            "data": "\n".join(ln for ln, d in zip(lines, data) if d),
            "data_lines": sum(data)}


def instruction_text(text: Any) -> str:
    """The person's own instruction lines of ``text`` (:func:`text_provenance`)."""
    return text_provenance(text)["instruction"]


def clip_on_word_boundary(text: Any, limit: int) -> str:
    """Gộp khoảng trắng; nếu dài hơn ``limit`` thì cắt theo ranh giới TỪ + '…'
    (không cắt giữa chữ, giữ nghĩa — cowork-teach-ux-3 R-A4)."""
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s
    cut = s[:limit]
    return f"{cut[: cut.rfind(' ')] if ' ' in cut else cut}…"


__all__ = ["clip_on_word_boundary", "file_tokens", "header_cells", "header_line",
           "instruction_text", "text_provenance"]
