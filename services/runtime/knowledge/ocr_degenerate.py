"""Degenerate-OCR guard for ONE page (issue #2354, spec document-image-read R-8; the
in-line phrase ceiling was raised to 16 tokens by #2696, R-18).

A vision model that cannot read a region sometimes locks into a loop: it transcribes the
head of a table, then repeats one phrase ("[không đọc được]") until ``max_tokens`` is
spent. The lines AFTER the loop (an amount, a date) are never written, and the caller
cannot tell a short page from a cut-off one. Asking the model "to be more careful" is not
a guarantee (rules G0, inv. 2); the harness checks instead:

    detect (deterministic)  →  ONE retry of the same page  →  keep the better text
    →  CUT what still repeats (one occurrence stays; the readable text before/after stays)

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

_TOKEN = re.compile(r"\S+")
_LETTER = re.compile(r"[^\W\d_]")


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


def find_repeat_spans(text: str) -> list[tuple[int, int]]:
    """Merged ``(start, end)`` char spans of ``text`` that are REPEATS of an earlier
    occurrence (the first occurrence is outside every span). ``[]`` = not degenerate."""
    spans = sorted(_runs(_line_units(text), 1)
                   + _runs(_token_units(text), OCR_REPEAT_MAX_PERIOD_TOKENS))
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


def resolve_degenerate(
    text: str, tokens: int, retry: Callable[[], tuple[str, int] | None], *,
    page_no: int, total: int,
) -> tuple[str, int]:
    """One page's OCR ``text`` → ``(final_text, total_tokens)``.

    Not degenerate ⇒ returned untouched, ``retry`` never called. Degenerate ⇒ ``retry()``
    ONCE (``None`` = the retry failed). A clean, non-empty retry replaces the text;
    otherwise the better of the two (non-empty first, then fewer repeated chars, then more
    readable chars) is CUT — never kept with the loop, never filled in."""
    spans = find_repeat_spans(text)
    if not spans:
        return text, tokens
    OCR_SANITIZED.labels(kind="degenerate_detected").inc()
    logger.warning("kb ocr page %d/%d: degenerate repeat (>=%d back-to-back, %d chars) — "
                   "retrying the page once", page_no, total, OCR_REPEAT_MIN,
                   sum(e - s for s, e in spans))
    candidates = [(text, spans)]
    second = retry()
    if second is not None:
        tokens += second[1]
        spans2 = find_repeat_spans(second[0])
        if second[0] and not spans2:
            OCR_SANITIZED.labels(kind="degenerate_recovered").inc()
            return second[0], tokens
        candidates.append((second[0], spans2))
    scored = [(cut_repeats(t, s), sum(e - b for b, e in s)) for t, s in candidates]
    best = min(scored, key=lambda c: (not c[0], c[1], -len(c[0])))[0]
    OCR_SANITIZED.labels(kind="degenerate_truncated").inc()
    logger.warning("kb ocr page %d/%d: still degenerate after %s — cut the repeat, kept "
                   "%d readable chars", page_no, total,
                   "retry" if second is not None else "a failed retry", len(best))
    return best, tokens


__all__ = ["OCR_REPEAT_MAX_PERIOD_TOKENS", "OCR_REPEAT_MIN", "OCR_RETRY_HINT",
           "cut_repeats", "find_repeat_spans", "resolve_degenerate"]
