"""Table figures: read a cited table chunk by ROW and COLUMN, not as a bag of digits.

Spec ``kb-learning-loop`` R-10 · harness component 3 (**Validation**).

The verifier's check 3 compares the answer's figures with the claim tokens of the
cited passages' RAW text. A table chunk breaks that reading in two ways the composer
cannot avoid: the PDF→Markdown path writes ``<br>`` where a cell wraps (a figure
wrapped as ``1.500.<br>000`` is two tokens), and a workbook may print thousands with
commas (``1,500,000`` → ``1`` · ``500`` · ``000``). Historically 14 of 54
``verify_failed`` turns of one tenant were "several figures not in the cited chunk"
(``claim_not_in_cited_chunk``, more than one offence ⇒ unsalvageable).

This module re-reads ONLY the figures check 3 left ungrounded, and grounds one only
when ALL of these hold for EVERY sentence that states it:

1. the sentence (or its line) cites a chunk whose text holds a table — a Markdown
   pipe table, or a workbook row block (``knowledge/sheet_markdown``);
2. the figure EQUALS the value of one cell of that table, the cell's own characters
   with the wrap marks removed (:func:`cell_claims`) — never a sum, never a near
   value, never a neighbouring cell;
3. the sentence NAMES that cell's row (another labelled cell of the same row, or the
   row heading of a workbook block; a label recurring in several rows names none),
   word for word after folding — and, when the row
   holds more than one figure, ALSO the cell's column header. A figure lifted from the
   wrong row, or the wrong column of the right row, stays rejected.

It never accepts a figure the plain check accepted or rejected for any other reason:
a fabricated number is in no cell and is returned as ungrounded, exactly as before.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from . import kb_number_grounding as numbers
from .kb_verify_text import content_lines, parse_markers, split_sentences, strip_markers

#: A wrap mark between two parts of ONE figure ("1.500.<br>000") — joined.
_WRAPPED_FIGURE_RE = re.compile(r"(?<=[\d.,])\s*<br\s*/?>\s*(?=[\d.,])", re.IGNORECASE)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
#: Comma or space thousands grouping with at least TWO groups — unambiguous (a single
#: ``1,500`` may be the Vietnamese decimal 1.5, so it is left alone: fail-closed).
_COMMA_GROUPS_RE = re.compile(r"(?<![\d,.])\d{1,3}(?:,\d{3}){2,}(?![\d,])")
_SPACE_GROUPS_RE = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3}){2,}(?![\d.,])")
_SEPARATOR_CELL_RE = re.compile(r"^:?-{2,}:?$")
_LETTERS_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
_NON_WORD_RE = re.compile(r"[^0-9a-z]+")


@dataclass(frozen=True)
class Cell:
    """One cell with what names it: the other labelled cells of its row + its header."""

    value: str
    row_labels: tuple[str, ...]
    header: str
    #: How many cells of this row carry a figure (>1 ⇒ the column must be named too).
    row_figures: int = 1


def _norm(text: str) -> str:
    from . import kb_scope

    return " ".join(_NON_WORD_RE.sub(" ", kb_scope.fold(text or "")).split())


def cell_text(raw: str) -> str:
    """A cell's own characters, wrap marks removed and grouping made canonical."""
    text = _WRAPPED_FIGURE_RE.sub("", raw or "")
    text = _BR_RE.sub(" ", text)
    text = _COMMA_GROUPS_RE.sub(lambda m: m.group(0).replace(",", "."), text)
    text = _SPACE_GROUPS_RE.sub(lambda m: m.group(0).replace(" ", "."), text)
    return " ".join(text.split())


def cell_claims(raw: str) -> set[str]:
    """Normalised figure tokens of ONE cell (the verifier's own claim vocabulary)."""
    return numbers.claim_set(cell_text(raw))


def _labelled(text: str) -> bool:
    return bool(_LETTERS_RE.search(text or ""))


def _pipe_rows(lines: Sequence[str]) -> list[list[str]]:
    """Cells of one pipe table, header row first, the ``|---|`` separator dropped."""
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    return [r for r in rows if not all(_SEPARATOR_CELL_RE.match(c) or not c for c in r)]


def _pipe_runs(text: str) -> list[tuple[str, list[str]]]:
    """``(intro, lines)`` of every pipe table in ``text``, in order. ``intro`` is the
    paragraph right above the table (the sentence that says what the table lists)."""
    runs: list[tuple[str, list[str]]] = []
    run: list[str] = []
    para: list[str] = []
    intro, gap = "", False
    for line in (text or "").splitlines() + [""]:
        if line.lstrip().startswith("|"):
            if not run:
                intro, para = " ".join(para), []
            run.append(line)
            continue
        if run:
            runs.append((intro, run))
            run = []
        if not line.strip():
            gap = True  # a blank line ends the paragraph once more prose follows
            continue
        para = [line.strip()] if gap else [*para, line.strip()]
        gap = False
    return runs


@dataclass(frozen=True)
class KeyedTable:
    """One pipe table read by ROW KEY: the first-column cell names the row ("CBQL",
    "Cấp 4") — the same reading :func:`_pipe_cells` applies. Cells are as written,
    wrap marks removed."""

    intro: str
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(row[0] for row in self.rows)


def keyed_tables(hit: dict[str, Any]) -> list[KeyedTable]:
    """Every pipe table of one chunk with a keyed body row (``[]`` for prose)."""
    out: list[KeyedTable] = []
    for intro, run in _pipe_runs(str(hit.get("text") or "")):
        rows = [tuple(cell_text(c) for c in row) for row in _pipe_rows(run)]
        body = tuple(row for row in rows[1:] if row and row[0])
        if body:
            out.append(KeyedTable(intro, rows[0], body))
    return out


def _pipe_cells(lines: Sequence[str]) -> list[Cell]:
    rows = _pipe_rows(lines)
    if len(rows) < 2:
        return []
    header, out = rows[0], []
    # A label that recurs in several rows ("VNĐ", "Nhân viên") names no row.
    seen: dict[str, int] = {}
    for row in rows[1:]:
        for folded in {_norm(c) for c in row if _labelled(c)}:
            seen[folded] = seen.get(folded, 0) + 1
    for row in rows[1:]:
        # The first column is the row's key ("Cấp 4"), not one of its figures.
        figures = sum(1 for c in row[1:] if cell_claims(c))
        for j, value in enumerate(row):
            labels = tuple(c for k, c in enumerate(row)
                           if k != j and _labelled(c) and seen.get(_norm(c), 0) == 1)
            out.append(Cell(value, labels, header[j] if j < len(header) else "", figures))
    return out


def _sheet_cells(block: str, row_key: str) -> list[Cell]:
    from services.runtime.knowledge import sheet_markdown

    fields = sheet_markdown.parse_row_block(block)
    figures = sum(1 for _c, v in fields if cell_claims(v))
    out: list[Cell] = []
    for j, (column, value) in enumerate(fields):
        # The row heading is unique by construction (``unique_row_heading``); a
        # sibling value may recur in every row, so it does not name the row.
        labels = (row_key,) if _labelled(row_key) else ()
        out.append(Cell(value, labels, column, figures))
    return out


def table_cells(hit: dict[str, Any]) -> list[Cell]:
    """Every cell of every table in one chunk (``[]`` for a prose chunk)."""
    text = str(hit.get("text") or "")
    out: list[Cell] = [cell for _i, run in _pipe_runs(text) for cell in _pipe_cells(run)]
    path_key = str(hit.get("section_path") or "").rsplit(" · ", 1)
    default_key = path_key[1] if len(path_key) == 2 else ""
    blocks = re.split(r"(?m)^###\s+", text)
    for i, block in enumerate(blocks):
        heading, _nl, body = block.partition("\n")
        key = heading.rsplit(" · ", 1)[-1] if i else default_key
        out.extend(_sheet_cells(body if i else block, key.strip()))
    return out


def said(sentence: str, name: str) -> bool:
    """Does ``sentence`` say ``name`` word for word after folding? (rule 3; also how
    :mod:`kb_branch_rows` decides that a question names a row.)"""
    folded = _norm(name)
    return bool(folded) and _labelled(name) and f" {folded} " in f" {_norm(sentence)} "


_said = said


def _names(sentence: str, cell: Cell) -> bool:
    """Rule 3: the sentence names the cell's row — and its column when the row holds
    several figures — word for word after folding."""
    if not any(_said(sentence, label) for label in cell.row_labels):
        return False
    return cell.row_figures <= 1 or _said(sentence, cell.header)


def _grounded_at(token: str, sentence: str, ids: set[int],
                 by_id: dict[int, dict[str, Any]]) -> bool:
    for cid in ids & set(by_id):
        for cell in table_cells(by_id[cid]):
            if token in cell_claims(cell.value) and _names(sentence, cell):
                return True
    return False


def _statements(answer: str, token: str) -> list[tuple[str, set[int]]]:
    """``(sentence, cited ids)`` of every sentence that states ``token``; the ids are
    the sentence's own markers, else its line's (the trailing-marker convention)."""
    out: list[tuple[str, set[int]]] = []
    for line in content_lines(answer):
        line_ids = set(parse_markers(line))
        for sentence in split_sentences(line):
            plain = numbers.strip_list_ordinals(strip_markers(sentence))
            if token in numbers.claim_set(plain):
                out.append((sentence, set(parse_markers(sentence)) or line_ids))
    return out


def still_ungrounded(answer: str, ungrounded: Sequence[str],
                     by_id: dict[int, dict[str, Any]]) -> tuple[str, ...]:
    """The subset of ``ungrounded`` the table reading does NOT ground (order kept).

    A token is grounded only if it is stated at least once and EVERY statement of it
    passes rules 1–3 against the chunks that statement cites."""
    left: list[str] = []
    for token in ungrounded:
        statements = _statements(answer, token)
        if not statements or not all(
                ids and _grounded_at(token, sentence, ids, by_id)
                for sentence, ids in statements):
            left.append(token)
    return tuple(left)


__all__ = ["Cell", "KeyedTable", "cell_claims", "cell_text", "keyed_tables", "said",
           "still_ungrounded", "table_cells"]
