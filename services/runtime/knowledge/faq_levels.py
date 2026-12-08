"""One FAQ answer, every level of the block it quotes (#2789, HR feedback 4.2) — pure, no LLM.

A policy pays 10 / 5 / 2 triệu to "Phó phòng/ASM trở lên" / "CBQL" / "CBNV văn phòng", one
table row or ``label: value`` line each. A generated FAQ "Mức hỗ trợ sinh con là bao nhiêu?"
that quotes ONE of those rows hands every reader one level that may not be theirs.

Harness component **Validation**, decided by STRUCTURE only (B 2026-12-08). Three earlier
attempts inferred which column lists "audiences" (a word list, header names, row shapes) and
produced false blocks and nonsense relabels ("Đối với Tổng cộng, …"); nothing here reads a
word list, nothing rewrites a question and nothing blocks:

* a **block** is one markdown table (header line + ``|---|`` + rows; a second ``|---|`` in
  the same run starts the next table) or a run of short ``label: value`` lines (the gate's
  own lead-in furniture ``faq_gate_text._LEAD_FURNITURE`` stripped), inside the answer's
  source section. Cell positions are kept (an empty cell is a cell); a leading row-number
  column (header ``STT``/``TT``/``#``, or 1..n) is not the row's label;
* it is a **levels block** when every value column holds ONE kind (money / duration /
  percent / count / date / text, empty cells ignored; a bare number takes the unit its
  header names) and at least one numeric column DIFFERS between rows;
* **act only when certain**: only a WELL-FORMED block is expanded (a table with header +
  ``|---|`` + ≥2 body rows, every row as wide as the header, every label filled, no escaped
  ``\\|``; or a run of exact ``label: value`` lines), and only an answer whose span lines
  ARE whole row lines. It is kept when the LONGEST block label the question names (whole
  tokens, whitespace/case only) is the quoted row's; otherwise the whole block is copied
  VERBATIM in document order (header, ``|---|`` and totals included) in place of the row
  line, any other text of that span kept as its own span — each line is a span of the
  section, so condition 1 of the gate (``verify_spans``) still proves it;
* anything else that quotes some rows of a block whose numeric values differ is NEVER
  silent: a block over :data:`MAX_BLOCK_ROWS`, levels written as prose, or a block that is
  not a clean levels block carry a visible note for HR (:data:`REVIEW_STATES`);
* an answer that already quotes every row of a well-formed table gets the table's header
  line + ``|---|`` (verbatim) so the chat draws the column names (``full_block``);
* **section floor (#2813, B 2026-12-08)**: the block rules above read shapes; a shape they
  do not parse (merged label cell, a second ``|---|``, figure in the first column, blank-line
  or long-value lists, numbered lists without a colon …) must not be silent either. When the
  SECTION holds ≥2 different figures of one kind (``faq_levels_section``), every
  generated FAQ the block rules leave unmarked — or ``kept`` without every row the question
  names quoted — carries the ``section_levels`` note. Coarse on purpose: a note, never a
  block, never a text change.

ONE function (:func:`verdict`) feeds the publish path (:func:`complete`, called by
``faq_publish._gate_one_faq`` and by every ``faq_revise`` retry), the FAQ golden
(:func:`missing`) and the review screen (:func:`review_state`, ``_kb_faq_db.detail``).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field, replace
from typing import Any, Sequence

from .faq_gate_text import _LEAD_FURNITURE

logger = logging.getLogger(__name__)

#: Most data rows an answer is expanded to. A longer block (a whole rate card) would bury
#: the reader's own row; it keeps its one row and the review screen says so (``over_cap``).
MAX_BLOCK_ROWS = 12
#: A ``label: value`` line's label is at most this long — longer, the colon is prose.
LABEL_MAX_CHARS = 80
#: A ``label: value`` line is a level row only when its value is the figure: at most this
#: many words beside the number and its unit ("5 triệu đồng mỗi tháng"); "Lưu ý: tối đa 3
#: lần …" is a sentence. A value without a figure may hold at most :data:`TEXT_VALUE_WORDS`.
FIGURE_EXTRA_WORDS = 2
TEXT_VALUE_WORDS = 3
#: Longest digit run a ``count`` may have — longer is a phone number / an id, not a level.
COUNT_MAX_DIGITS = 8

STATE_NONE = ""
STATE_KEPT = "kept"              # the question names the quoted row(s)
STATE_EXPANDED = "expanded"      # one row, expanded to the whole block (``spans``)
STATE_FULL_BLOCK = "full_block"  # the answer already quotes every row of the block
STATE_OVER_CAP = "over_cap"      # one row of a block over MAX_BLOCK_ROWS — note only
STATE_PROSE = "prose"            # one level out of a sentence that lists several — note only
STATE_PARTIAL = "partial"        # some rows of a block whose values differ, not clean levels
STATE_SECTION_LEVELS = "section_levels"   # the section lists several levels — note only
#: Internal: ``kept`` whose question names a row the answer does not quote (two labels
#: named, one row quoted) — reported as ``kept`` unless the section floor applies.
_KEPT_UNPROVEN = "_kept_unproven"
#: ``answer_levels`` of the review screen (the FE labels each through ``t()``). A stored row
#: the rule WOULD expand (an older / imported / hand-written FAQ) reads ``single_row``.
REVIEW_SINGLE_ROW = "single_row"
REVIEW_STATES = (STATE_FULL_BLOCK, REVIEW_SINGLE_ROW, STATE_OVER_CAP, STATE_PROSE,
                 STATE_PARTIAL, STATE_SECTION_LEVELS)
_REVIEW_OF = {STATE_EXPANDED: REVIEW_SINGLE_ROW, STATE_FULL_BLOCK: STATE_FULL_BLOCK,
              STATE_OVER_CAP: STATE_OVER_CAP, STATE_PROSE: STATE_PROSE,
              STATE_PARTIAL: STATE_PARTIAL, STATE_SECTION_LEVELS: STATE_SECTION_LEVELS}

_NUM = r"\d+(?:[.,]\d+)*"
_MONEY_UNITS = r"triệu|nghìn|ngàn|tỷ|đồng|vnđ|vnd|usd|tr|đ"
_DURATION_UNITS = r"năm|tháng|tuần|ngày|giờ|phút"
_UNIT_WORDS = re.compile(rf"(?<!\w)(?:{_MONEY_UNITS}|{_DURATION_UNITS})(?!\w)|%", re.IGNORECASE)
#: Value kinds in priority order; the names follow ``table_verify.MEASURE_NUMERIC_KINDS``.
#: A date is read before a duration so "15 tháng 5 năm 2025" is not "15 tháng".
_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("percent", re.compile(rf"{_NUM}\s*%")),
    ("date", re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}\s+tháng\s+\d{1,2}\b"
                        r"|\btháng\s+\d{1,2}\s+năm\s+\d{4}\b|\bnăm\s+\d{4}\b", re.IGNORECASE)),
    ("money", re.compile(rf"{_NUM}\s*(?:{_MONEY_UNITS})(?!\w)|\b\d{{1,3}}(?:[.,]\d{{3}}){{2,}}\b",
                         re.IGNORECASE)),
    ("duration", re.compile(rf"{_NUM}\s*(?:{_DURATION_UNITS})(?!\w)", re.IGNORECASE)),
)
_NUMERIC = frozenset({"percent", "money", "duration", "count"})
#: Prose levels are read for these kinds only: a bare count in a sentence is as often an
#: article number ("Điều 3") as a level.
_PROSE_KINDS = ("percent", "money", "duration")
#: #2816: the number right after a reference word ("Điều 3", "Nghị định 145") names a text,
#: never a level — skipped by the SECTION FLOOR only (``faq_levels_section``).
_REFERENCE = re.compile(
    r"(?<!\w)(?:điều|khoản|mục|chương|phụ lục|nghị định|thông tư|quyết định|công văn)"
    r"\s+(?:số\s+)?\d+[a-zđ]?(?!\w)", re.IGNORECASE)
_HEADER_UNIT = (("percent", re.compile(r"%")),
                ("money", re.compile(rf"(?<!\w)(?:{_MONEY_UNITS})(?!\w)", re.IGNORECASE)),
                ("duration", re.compile(rf"(?<!\w)(?:{_DURATION_UNITS})(?!\w)", re.IGNORECASE)))
_DIGIT_JOIN = re.compile(r"(?<=\d)[ .\-](?=\d)")
_SEPARATOR_CELL = re.compile(r"^:?-{2,}:?$")
_ROW_NUMBER_HEADS = frozenset({"stt", "tt", "#", "no", "no.", "số tt", "số thứ tự"})
_ROW_NUMBER = re.compile(r"^(\d{1,3})[.)]?$")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_SENTENCE_PUNCT = re.compile(r"[.!?;](?!\d)")
_EDGE = " \t.:;,!?()[]\"'“”"


@dataclass(frozen=True)
class _Row:
    line: str                  # the source line, stripped — what an expansion copies
    label: str
    values: tuple[str, ...]    # by position — an empty cell stays ``""``
    kinds: tuple[str, ...]


@dataclass
class _Block:
    lines: list[str] = field(default_factory=list)   # every line to copy, in order
    rows: list[_Row] = field(default_factory=list)   # data rows (below the |---|)
    #: Certain enough to EXPAND (:func:`_table_block`, :func:`blocks`); otherwise a block
    #: only ever earns a note — the rule acts on shapes it can prove, never on a guess.
    well_formed: bool = True


@dataclass(frozen=True)
class LevelsVerdict:
    state: str = STATE_NONE
    spans: tuple[str, ...] = ()   # the answer to serve (the expansion when ``expanded``)
    label: str = ""               # the quoted row's label


def _n(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def value_kind(text: str, header: str = "") -> str:
    """``percent`` / ``date`` / ``money`` / ``duration`` / ``count`` / ``text`` / ``empty``.

    A bare number (``count``) under a header that names a unit ("Mức (triệu đồng)") takes
    that unit's kind; a digit run longer than :data:`COUNT_MAX_DIGITS` is not a count."""
    text = str(text or "").strip()
    if not text:
        return "empty"
    for kind, pattern in _KINDS:
        if pattern.search(text):
            return kind
    joined = _DIGIT_JOIN.sub("", text)
    if not re.search(r"\d", joined) or re.search(rf"\d{{{COUNT_MAX_DIGITS + 1},}}", joined):
        return "text"
    for kind, pattern in _HEADER_UNIT:
        if header and pattern.search(header):
            return kind
    return "count"


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_separator(line: str) -> bool:
    cells = _cells(line)
    return any(cells) and all(_SEPARATOR_CELL.match(c) or not c for c in cells)


def _row_number_column(header: Sequence[str], data: Sequence[Sequence[str]]) -> bool:
    if header and _n(header[0]).strip(_EDGE) in _ROW_NUMBER_HEADS:
        return True
    numbers = [_ROW_NUMBER.match(r[0]) for r in data if r and r[0]]
    return (len(numbers) >= 2 and all(numbers)
            and [int(m.group(1)) for m in numbers if m] == list(range(1, len(numbers) + 1)))


def _table_block(lines: list[str], header_at: int | None) -> _Block:
    """One table: ``lines[header_at]`` is its header (the line above ``|---|``)."""
    header = _cells(lines[header_at]) if header_at is not None else []
    first = header_at + 2 if header_at is not None else 0
    data = [(ln, _cells(ln)) for ln in lines[first:] if not _is_separator(ln)]
    skip = 1 if _row_number_column(header, [c for _, c in data]) else 0
    heads = header[skip:]
    # Well-formed = header + |---| + ≥2 body rows, every row as wide as the header, every
    # label filled, no escaped pipe. A continuation row, a merged cell or ``\|`` is not.
    block = _Block(lines=list(lines), well_formed=(
        header_at is not None and len(data) >= 2 and not any("\\|" in ln for ln in lines)
        and all(len(c) == len(header) and len(c) > skip and c[skip] for _, c in data)))
    for line, cells in data:
        cells = cells[skip:]
        if len(cells) < 2 or not cells[0]:
            continue
        values = tuple(cells[1:])
        kinds = tuple(value_kind(v, heads[j + 1] if j + 1 < len(heads) else "")
                      for j, v in enumerate(values))
        block.rows.append(_Row(line, cells[0], values, kinds))
    return block


def _tables(run: list[str]) -> list[_Block]:
    """A run of ``|`` lines → ONE table; only its first line can be the header (``|---|``
    right below it). #2813, same rule as the chat (``kbAnswerTable.ts``): a ``|---|`` anywhere
    else (a rule before a total, two tables glued) makes the run NOT well-formed — the row
    above it is never taken for a header, nothing is expanded, only a note is possible."""
    seps = {i for i, ln in enumerate(run) if _is_separator(ln)}
    block = _table_block(run, 0 if 1 in seps else None)
    if seps - {1}:
        block.well_formed = False
    return [block]


def _list_row(line: str) -> _Row | None:
    body = _LEAD_FURNITURE.sub("", line).strip()
    head, sep, value = body.partition(":")
    if not sep:
        head, sep, value = body.partition("：")
    head, value = head.strip(), value.strip().rstrip(".").strip()
    if (not sep or not head or not value or "|" in head or len(head) > LABEL_MAX_CHARS
            or _SENTENCE_PUNCT.search(head) or _SENTENCE_PUNCT.search(value)):
        return None
    kind = value_kind(value)
    words = re.findall(r"[^\W\d_]+", _UNIT_WORDS.sub(" ", value))
    if len(words) > (FIGURE_EXTRA_WORDS if kind in _NUMERIC else TEXT_VALUE_WORDS):
        return None
    return _Row(line, head, (value,), (kind,))


def blocks(section_text: str) -> list[_Block]:
    """Every table / ``label: value`` run of the section, in order (two rows or more)."""
    out: list[_Block] = []
    table: list[str] = []
    listed = _Block()

    def flush() -> None:
        nonlocal table, listed
        if table:
            out.extend(_tables(table))
        if listed.rows:
            out.append(listed)
        table, listed = [], _Block()

    for raw in (section_text or "").splitlines():
        line = raw.strip()
        if line.startswith("|"):
            if listed.rows:
                flush()
            table.append(line)
            continue
        if table:
            flush()
        row = _list_row(line) if line else None
        if row is None:
            flush()
            continue
        listed.lines.append(line)
        listed.rows.append(row)
    flush()
    return [b for b in out if len(b.rows) >= 2]


def _numeric_columns(block: _Block) -> list[int] | None:
    """Value columns of ONE numeric kind each, or ``None`` when a column mixes kinds."""
    width = {len(r.values) for r in block.rows}
    if len(width) != 1:
        return None
    numeric: list[int] = []
    for j in range(width.pop()):
        kinds = {r.kinds[j] for r in block.rows} - {"empty"}
        if len(kinds) > 1:
            return None
        if kinds & _NUMERIC:
            numeric.append(j)
    return numeric


def _differ(block: _Block, columns: Sequence[int]) -> bool:
    return any(len({_n(r.values[j]) for r in block.rows if r.values[j]}) >= 2 for j in columns)


def _is_levels(block: _Block) -> bool:
    columns = _numeric_columns(block) if block.well_formed else None
    return bool(columns) and _differ(block, columns or ())


def _values_differ(block: _Block) -> bool:
    """≥2 rows carry a figure and the figures differ — the condition for a visible note."""
    figures = [tuple(_n(v) for v, k in zip(r.values, r.kinds) if k in _NUMERIC)
               for r in block.rows]
    figures = [f for f in figures if f]
    return len(figures) >= 2 and len(set(figures)) >= 2


def _lines(spans: Sequence[str]) -> list[str]:
    return [_n(ln) for span in spans for ln in str(span).splitlines() if ln.strip()]


def _exact(spans: Sequence[str], row: _Row) -> bool:
    """A span line IS the row line (trimmed, whitespace/case only)."""
    return _n(row.line) in _lines(spans)


def _touches(spans: Sequence[str], row: _Row) -> bool:
    """The answer quotes the row exactly, part of it with a figure, or embeds it in text."""
    line = _n(row.line)
    for span in spans:
        s = _n(span)
        if s and (line in s or (s in line and re.search(r"\d", s))):
            return True
    return _exact(spans, row)


def _names(question: str, label: str) -> bool:
    """The question contains ``label`` as whole tokens (whitespace/case only)."""
    wanted = _n(label).strip(_EDGE)
    return bool(wanted) and re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)",
                                      _n(question)) is not None


def _kept(question: str, block: _Block, quoted: Sequence[_Row]) -> bool:
    """Every quoted row is named, and the LONGEST label the question names is a quoted
    row's — "CBQL cấp cao" named while the answer quotes "CBQL" is the wrong row."""
    named = [r for r in block.rows if _names(question, r.label)]
    if not named or not all(r in named for r in quoted):
        return False
    return max(named, key=lambda r: len(_n(r.label))) in quoted


def _all_named_quoted(question: str, block: _Block, quoted: Sequence[_Row]) -> bool:
    """Every row the question names is quoted — a label inside a longer named label
    ("CBQL" in "CBQL cấp cao") does not count. "Phó phòng và CBNV" + one row is not."""
    named = [r for r in block.rows if _names(question, r.label)]
    outer = [r for r in named
             if not any(o is not r and _n(o.label) != _n(r.label) and _names(o.label, r.label)
                        for o in named)]
    return all(r in quoted for r in outer)


def _expanded(spans: Sequence[str], block: _Block) -> tuple[str, ...]:
    """``spans`` with every whole block line replaced by the block, once; any other text of
    a span is kept verbatim as its own span (a contiguous run of that span's lines)."""
    own = {_n(ln) for ln in block.lines}
    out: list[str] = []
    placed = False
    for span in spans:
        text: list[str] = []
        for line in str(span).split("\n"):
            if _n(line) not in own:
                text.append(line)
                continue
            if "\n".join(text).strip():
                out.append("\n".join(text).strip())
            text = []
            if not placed:
                out.extend(block.lines)
                placed = True
        if "\n".join(text).strip():
            out.append("\n".join(text).strip())
    return tuple(out)


def _prose(spans: Sequence[str], section_text: str) -> bool:
    """A span quoting part of ONE sentence — or of one line of several sentences (#2816:
    "A được 10 triệu đồng. B được 2 triệu đồng.") — that lists several levels of one kind."""
    lines = [ln.strip() for ln in (section_text or "").splitlines() if ln.strip()]
    sentences = [s for ln in lines for s in _SENTENCE_END.split(ln) if s.strip()] + lines
    for span in spans:
        s = _n(span)
        for sentence in sentences:
            whole = _n(sentence)
            if not s or s not in whole or s == whole:
                continue
            for kind, pattern in _KINDS:
                if kind not in _PROSE_KINDS:
                    continue
                listed = {_n(m) for m in pattern.findall(sentence)}
                quoted = {_n(m) for m in pattern.findall(span)}
                if len(listed) >= 2 and quoted and quoted < listed:
                    return True
    return False


def verdict(question: str, spans: Sequence[str], section_text: str, *,
            generated: bool = True) -> LevelsVerdict:
    """What the levels rule says about one answer (see module docstring).

    Acts only when certain: an answer that quotes WHOLE lines of a well-formed levels block
    is kept or expanded; any other answer touching some rows of a block whose figures
    differ (a truncated value, a row inside a sentence, a malformed table) is a ``partial``
    note and is never modified. A ``generated`` FAQ the block rules leave unmarked in a
    section that lists several levels reads ``section_levels`` (the section floor)."""
    from .faq_levels_section import section_has_levels

    result = _block_verdict(question, spans, section_text)
    if (generated and result.state in (STATE_NONE, _KEPT_UNPROVEN)
            and section_has_levels(section_text)):
        return replace(result, state=STATE_SECTION_LEVELS)
    if result.state == _KEPT_UNPROVEN:
        return replace(result, state=STATE_KEPT)
    return result


def _block_verdict(question: str, spans: Sequence[str], section_text: str) -> LevelsVerdict:
    spans = tuple(str(s).strip() for s in spans or () if str(s).strip())
    for block in blocks(section_text):
        touched = [r for r in block.rows if _touches(spans, r)]
        if not touched:
            continue
        quoted = [r for r in touched if _exact(spans, r)]
        levels = _is_levels(block)
        if len(quoted) == len(block.rows):
            if not levels:
                return LevelsVerdict(STATE_NONE, spans)
            # Every body row quoted: add what is missing of the header + |---| (verbatim,
            # document order) so the chat draws the column names.
            have = set(_lines(spans))
            whole = any(_n(ln) not in have for ln in block.lines)
            return LevelsVerdict(STATE_FULL_BLOCK, _expanded(spans, block) if whole else spans)
        label = touched[0].label
        if len(quoted) == len(touched) and _kept(question, block, quoted):
            from .faq_levels_section import label_elsewhere

            # Proven only on a well-formed block (a dropped continuation row may hold the
            # named label's other level), every named row quoted, no figure of it elsewhere.
            proven = (block.well_formed and _all_named_quoted(question, block, quoted)
                      and not label_elsewhere(section_text, quoted))
            return LevelsVerdict(STATE_KEPT if proven else _KEPT_UNPROVEN, spans, label)
        if levels and len(quoted) == len(touched) == 1:
            if len(block.rows) > MAX_BLOCK_ROWS:
                return LevelsVerdict(STATE_OVER_CAP, spans, label)
            return LevelsVerdict(STATE_EXPANDED, _expanded(spans, block), label)
        if _values_differ(block):
            return LevelsVerdict(STATE_PARTIAL, spans, label)
        return LevelsVerdict(STATE_NONE, spans)
    if _prose(spans, section_text):
        return LevelsVerdict(STATE_PROSE, spans)
    return LevelsVerdict(STATE_NONE, spans)


def complete(proposal: Any, section_text: str | None) -> Any:
    """``proposal`` with its answer expanded to the whole levels block, else unchanged."""
    from .metrics_extra import FAQ_LEVELS_TOTAL

    if not section_text:
        return proposal
    result = verdict(str(getattr(proposal, "question", "")),
                     tuple(getattr(proposal, "answer_spans", ()) or ()), section_text)
    if result.state not in (STATE_NONE, STATE_FULL_BLOCK):
        FAQ_LEVELS_TOTAL.labels(state=result.state).inc()
    spans = tuple(str(s).strip() for s in getattr(proposal, "answer_spans", ()) or ()
                  if str(s).strip())
    if result.state not in (STATE_EXPANDED, STATE_FULL_BLOCK) or result.spans == spans:
        return proposal
    logger.info("kb_faq levels: %s of “%s” → %d lines", result.state, result.label[:60],
                len(result.spans))
    return replace(proposal, answer_spans=result.spans)


def review_state(question: str, spans: Sequence[str], section_text: str, *,
                 generated: bool = True) -> str | None:
    """The review screen's marker / note (one of :data:`REVIEW_STATES`), else ``None``."""
    return _REVIEW_OF.get(verdict(question, spans, section_text, generated=generated).state)


def missing(question: str, spans: Sequence[str], section_text: str) -> list[str]:
    """Golden: the row label of an answer the rule WOULD expand (not self-contained)."""
    result = verdict(question, spans, section_text)
    return [f"dòng “{result.label}”"] if result.state == STATE_EXPANDED else []


__all__ = ["COUNT_MAX_DIGITS", "LABEL_MAX_CHARS", "MAX_BLOCK_ROWS", "REVIEW_SINGLE_ROW",
           "REVIEW_STATES", "STATE_SECTION_LEVELS", "LevelsVerdict", "blocks", "complete",
           "missing", "review_state", "value_kind", "verdict"]
