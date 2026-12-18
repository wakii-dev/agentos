"""Degenerate-OCR guard for ONE page (issue #2354, spec document-image-read R-8; the
in-line phrase ceiling was raised to 16 tokens by #2696, R-18; character runs, empty-cell
runs and the ``max_tokens`` tail were added by #2823, spec ocr-core-quality R-4; line
loops — one line of any content, or a block of lines — by #2986, R-14).

A vision model that cannot read a region sometimes locks into a loop: it transcribes the
head of a table, then repeats one phrase ("[không đọc được]") until ``max_tokens`` is
spent. The lines AFTER the loop (an amount, a date) are never written, and the caller
cannot tell a short page from a cut-off one. Asking the model "to be more careful" is not
a guarantee (rules G0, inv. 2); the harness checks instead:

    detect (deterministic)  →  ONE retry of the same page  →  keep the better text
    →  CUT what still repeats (one occurrence stays; the readable text before/after stays)

A page that stopped at ``max_tokens`` WITHOUT a loop is retried once with the larger retry
budget the caller hands in; the better read is kept whole (only a repeat is ever cut).

Nothing here guesses or invents text: a repeat is only ever REMOVED, never replaced, and
every decision is counted (``OCR_SANITIZED{kind=degenerate_*}``) and logged without text.

This module is the pure half (``find_repeat_spans`` / ``cut_repeats`` are side-effect
free) plus the small orchestrator :func:`resolve_degenerate`. The model call itself stays
in ``pdf_ocr`` (the one door to the gateway); the retry is handed in as a callable.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from .metrics_extra import OCR_SANITIZED

logger = logging.getLogger("agentos.knowledge.pdf_ocr")

#: A phrase (or a whole line) repeated back to back at least this many times is a
#: degenerate loop, not content. Real documents repeat short rows ("| | |", "| 0 | 0 |")
#: but a *worded* row/phrase eight times in a row without a single different unit between
#: is not something a person writes; the measured failure repeated one phrase ~300 times.
OCR_REPEAT_MIN = 8
#: Longest repeating phrase, in whitespace-separated tokens, looked for inside a line
#: ("[không đọc được] |" is 4). A longer unit that repeats on its own lines is caught as a
#: repeated LINE. #2696 (R-18): 6 → 16, because a real read (TADS-68137) repeated an
#: 8-token phrase INSIDE one table cell until ``max_tokens`` (so no line ever repeated) and
#: the amount line after it was lost; 16 leaves room for a long product name, while the
#: phrase still has to repeat >= ``OCR_REPEAT_MIN`` times back to back and hold a letter.
OCR_REPEAT_MAX_PERIOD_TOKENS = 16
#: Appended to the user prompt of the single retry (same gateway call, same parameters).
OCR_RETRY_HINT = (
    "Lần đọc trước bị lặp. Hãy ghi lại bằng văn bản thường, mỗi dòng một lần; ô hoặc chữ "
    "không đọc được thì bỏ qua, KHÔNG ghi chú và KHÔNG lặp lại."
)

#: R-4 (#2823): one non-space character written back to back this many times is a loop
#: even though it is a single giant token without a letter (S1 baseline, ``008-1.png``:
#: 47.304 ``-`` until ``max_tokens=3000``). Starting value, kept well above a real rule
#: line / table separator / leader dots; fixed by the golden runner (spec T-6: 0 false
#: positives on the golden).
OCR_CHAR_RUN_MIN = 200
#: R-4 (#2823): this many EMPTY cells in a row inside ONE line (``| | | …``) is a loop, not
#: a table: S1 measured 39/935 ``image_ocr`` steps with >= 40 consecutive empty cells and a
#: read that wrote ``| |`` until 3.000 tokens. Empty cells across LINES (rows of a form
#: table) stay legitimate. Starting value from S1; fixed by the golden runner (spec T-6).
OCR_EMPTY_CELL_RUN_MIN = 40

#: R-14 (#2986): the SAME non-empty line (whitespace-normalised) written back to back
#: this many times is a loop whatever it holds — no letter needed, so a row of digits or
#: glyphs counts. Measured on 30 viewed reads: a real loop repeats its line >= 115 times,
#: a legitimate run of one identical letter-less line stays <= ~38.
OCR_LINE_LOOP_MIN = 50
#: R-14 (#2986): a BLOCK of 2..``OCR_BLOCK_LOOP_MAX_LINES`` non-empty lines repeated back
#: to back at least ``OCR_BLOCK_LOOP_MIN_REPEATS`` times AND covering at least
#: ``OCR_BLOCK_LOOP_MIN_LINES`` lines is a loop, when the block is not one identical line
#: (that is the rule above) and holds a letter. Same 30 reads: repeated table rows and
#: watermarks repeat their block <= 9 times, a real loop >= 115.
OCR_BLOCK_LOOP_MAX_LINES = 8
OCR_BLOCK_LOOP_MIN_REPEATS = 30
OCR_BLOCK_LOOP_MIN_LINES = 60

_TOKEN = re.compile(r"\S+")
_LETTER = re.compile(r"[^\W\d_]")
_CHAR_RUN = re.compile(r"(\S)\1{%d,}" % (OCR_CHAR_RUN_MIN - 1))
_EMPTY_CELL = re.compile(r"\|[ \t]*(?=\|)")
_EMPTY_CELL_RUN = re.compile(r"(?:\|[ \t]*){%d,}\|" % OCR_EMPTY_CELL_RUN_MIN)


@dataclass(frozen=True)
class _Unit:
    norm: str
    start: int
    end: int


def _token_units(text: str) -> list[_Unit]:
    return [_Unit(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(text)]


def _line_units(text: str) -> list[_Unit]:
    """Non-blank lines, whitespace-collapsed; blank lines between repeats are transparent."""
    units: list[_Unit] = []
    pos = 0
    for line in text.split("\n"):
        norm = " ".join(line.split())
        if norm:
            lead = len(line) - len(line.lstrip())
            units.append(_Unit(norm, pos + lead, pos + len(line.rstrip())))
        pos += len(line) + 1
    return units


def _runs(units: list[_Unit], max_period: int) -> list[tuple[int, int]]:
    """Char spans ``(first_occurrence_end, run_end)`` of every back-to-back repeat.

    A phrase counts only if it holds a letter: a table skeleton ("| | |", "|---|---|") or
    a column of digits repeats legitimately and is never a loop. A trailing half-phrase cut
    by ``max_tokens`` is swallowed with the run."""
    spans: list[tuple[int, int]] = []
    count = len(units)
    i = 0
    while i < count:
        hit: tuple[int, int] | None = None
        for period in range(1, max_period + 1):
            gram = [u.norm for u in units[i:i + period]]
            if len(gram) < period:
                break
            if not any(_LETTER.search(g) for g in gram):
                continue
            reps = 1
            while [u.norm for u in units[i + reps * period:i + (reps + 1) * period]] == gram:
                reps += 1
            if reps >= OCR_REPEAT_MIN:
                hit = (period, reps)
                break
        if hit is None:
            i += 1
            continue
        period, reps = hit
        tail = i + reps * period
        extra = 0
        while (extra < period - 1 and tail + extra < count
               and units[tail + extra].norm == units[i + extra].norm):
            extra += 1
        last = tail + extra - 1
        spans.append((units[i + period - 1].end, units[last].end))
        i = last + 1
    return spans


def _loop_min_repeats(gram: list[str]) -> int | None:
    """R-14: how many times ``gram`` (the normalised lines of one block) must be written
    back to back to be a loop; ``None`` = never. One line: the count alone decides. A
    block: the repeat count AND the covered lines, only when the block is not one
    identical line (that is the one-line rule) and holds a letter somewhere."""
    if len(gram) == 1:
        return OCR_LINE_LOOP_MIN
    if len(set(gram)) == 1 or not any(_LETTER.search(g) for g in gram):
        return None
    return max(OCR_BLOCK_LOOP_MIN_REPEATS, -(-OCR_BLOCK_LOOP_MIN_LINES // len(gram)))


def _line_loops(units: list[_Unit]) -> list[tuple[int, int]]:
    """R-14 char spans ``(first_occurrence_end, loop_end)`` of every line loop
    (:func:`_loop_min_repeats`) over the non-blank lines ``units``. The first block stays
    outside the span; a trailing part of the block cut by the stop is swallowed with it.
    A block that can never be a loop is not counted at all, so a long letter-less table
    costs one pass, not one count per line."""
    spans: list[tuple[int, int]] = []
    count = len(units)
    i = 0
    while i < count:
        hit: tuple[int, int] | None = None
        for period in range(1, OCR_BLOCK_LOOP_MAX_LINES + 1):
            gram = [u.norm for u in units[i:i + period]]
            if len(gram) < period:
                break
            need = _loop_min_repeats(gram)
            if need is None:
                continue
            reps = 1
            while [u.norm for u in units[i + reps * period:i + (reps + 1) * period]] == gram:
                reps += 1
            if reps >= need:
                hit = (period, reps)
                break
        if hit is None:
            i += 1
            continue
        period, reps = hit
        last = i + reps * period - 1
        while last + 1 < count and units[last + 1].norm == units[last + 1 - period].norm:
            last += 1
        spans.append((units[i + period - 1].end, units[last].end))
        i = last + 1
    return spans


def _absolute_runs(text: str) -> list[tuple[int, int]]:
    """R-4 spans that need no letter: a character run (one character stays) and a run of
    empty cells in one line (the first empty cell ``| |`` stays, the last border too)."""
    spans = [(m.start() + 1, m.end()) for m in _CHAR_RUN.finditer(text)]
    for m in _EMPTY_CELL_RUN.finditer(text):
        first = _EMPTY_CELL.match(text, m.start())
        spans.append((first.end() + 1, m.end()))
    return spans


def find_repeat_spans(text: str) -> list[tuple[int, int]]:
    """Merged ``(start, end)`` char spans of ``text`` that are REPEATS of an earlier
    occurrence (the first occurrence is outside every span). ``[]`` = not degenerate."""
    lines = _line_units(text)
    spans = sorted(_runs(lines, 1)
                   + _runs(_token_units(text), OCR_REPEAT_MAX_PERIOD_TOKENS)
                   + _absolute_runs(text)
                   + _line_loops(lines))
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def cut_repeats(text: str, spans: list[tuple[int, int]] | None = None) -> str:
    """``text`` with every repeat removed: one occurrence stays, text around it stays."""
    for start, end in reversed(find_repeat_spans(text) if spans is None else spans):
        text = text[:start] + text[end:]
    return text.strip()


#: What a page read (and the retry callback) returns: ``(text, tokens)`` or
#: ``(text, tokens, cap_hit)`` — ``cap_hit`` = the call stopped at ``max_tokens``.
PageRead = tuple[str, int] | tuple[str, int, bool]


def resolve_degenerate(
    text: str, tokens: int, retry: Callable[..., PageRead | None], *,
    page_no: int, total: int, cap_hit: bool = False, retry_image_tokens: int | None = None,
) -> tuple[str, int]:
    """One page's OCR ``text`` → ``(final_text, total_tokens)``.

    Not degenerate and not ``cap_hit`` ⇒ returned untouched, ``retry`` never called.
    Otherwise ``retry`` runs ONCE (``None`` = the retry failed): ``retry()`` for a loop
    below the cap (same parameters, R-8), ``retry(image_tokens=retry_image_tokens)`` when
    the first read hit ``max_tokens`` (R-4; the budget is the caller's, ``None`` with
    ``cap_hit`` raises). A non-empty retry with no repeat and no cap replaces the text;
    otherwise the better read (non-empty first, then fewer repeated chars, then off the
    cap, then more readable chars) is kept with ONLY its repeats cut — a read without a
    repeat is kept whole, never filled in. ``token_cap_hit`` is counted by the call that
    hit the cap, not here."""
    if cap_hit and retry_image_tokens is None:
        raise ValueError("resolve_degenerate: cap_hit needs the caller's retry_image_tokens")
    spans = find_repeat_spans(text)
    if not spans and not cap_hit:
        return text, tokens
    if spans:
        OCR_SANITIZED.labels(kind="degenerate_detected").inc()
    logger.warning("kb ocr page %d/%d: %s — retrying the page once", page_no, total,
                   f"degenerate repeat ({sum(e - s for s, e in spans)} chars)" if spans
                   else "hit max_tokens without a repeat")
    candidates = [(text, spans, cap_hit)]
    second = retry(image_tokens=retry_image_tokens) if cap_hit else retry()
    if second is not None:
        text2, tokens2, *rest = second
        tokens += tokens2
        spans2, cap2 = find_repeat_spans(text2), bool(rest and rest[0])
        if text2 and not spans2 and not cap2:
            if spans:
                OCR_SANITIZED.labels(kind="degenerate_recovered").inc()
            return text2, tokens
        candidates.append((text2, spans2, cap2))
    scored = [(cut_repeats(t, s) if s else t, sum(e - b for b, e in s), c)
              for t, s, c in candidates]
    best, repeated, _ = min(scored, key=lambda c: (not c[0], c[1], c[2], -len(c[0])))
    if spans:
        kind = "degenerate_truncated" if repeated else "degenerate_recovered"
        OCR_SANITIZED.labels(kind=kind).inc()
    logger.warning("kb ocr page %d/%d: after %s kept %d readable chars (%s)", page_no,
                   total, "retry" if second is not None else "a failed retry", len(best),
                   "repeat cut" if repeated else "kept whole")
    return best, tokens


__all__ = ["OCR_BLOCK_LOOP_MAX_LINES", "OCR_BLOCK_LOOP_MIN_LINES",
           "OCR_BLOCK_LOOP_MIN_REPEATS", "OCR_CHAR_RUN_MIN", "OCR_EMPTY_CELL_RUN_MIN",
           "OCR_LINE_LOOP_MIN", "OCR_REPEAT_MAX_PERIOD_TOKENS", "OCR_REPEAT_MIN",
           "OCR_RETRY_HINT", "PageRead", "cut_repeats", "find_repeat_spans",
           "resolve_degenerate"]
