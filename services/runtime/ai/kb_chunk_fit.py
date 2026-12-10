"""Fit ONE passage into the composer prompt without losing the row that answers.

Why this exists (spec ``kb-chat-clarify-pick`` R-6, R-7). Ingest keeps a table whole
even over the chunk budget (``structure.chunk_section_text``: "half a table is
useless as citable evidence"), but the prompt used to cut every passage at
``MAX_CHUNK_CHARS`` from the head. A 3759-char table whose "Hạn mức khám" row sat at
character 2259 reached the model without that row, and the composer answered
``composer_no_answer`` for an answer the knowledge base held. Two modules, two
contracts, and the loss was silent.

The rule is therefore: a table passage is handed over WHOLE up to
``table_cap``; beyond that it is reduced by WHOLE ROWS (header kept, rows that share
the most words with the question first, shorter first on a tie), never cut mid-row,
with a line that says how many rows are not shown. A non-table passage keeps the
old head cut. Every reduction is reported to the caller (:meth:`Fit.as_trace`) so it
reaches the turn trace instead of vanishing.

Pure functions, no I/O, no model call.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import kb_scope

#: A question word must be at least this long to count when ranking rows ("là",
#: "ở" would tie every row).
MIN_TERM_CHARS = 3
#: Room kept for the "N rows not shown" line.
NOTE_RESERVE_CHARS = 80

_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{3,}")
_WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class Fit:
    """One passage as the prompt will carry it."""

    text: str
    total: int       # characters the passage has
    kept: int        # characters handed to the model
    cut: bool        # True when anything was left out

    def as_trace(self, chunk_id: int) -> dict[str, int]:
        return {"chunk_id": int(chunk_id), "kept": self.kept, "total": self.total}


def is_table(text: str) -> bool:
    """Markdown table passage (the shape ``structure`` emits, one ``|`` row per line)."""
    return (text or "").lstrip().startswith("|")


def _words(text: str) -> set[str]:
    return set(_WORD_RE.findall(kb_scope.fold(text or "")))


def _question_terms(question: str) -> set[str]:
    return {w for w in _words(question) if len(w) >= MIN_TERM_CHARS}


def _pick_rows(text: str, question: str, cap: int) -> Fit:
    lines = text.split("\n")
    head_n = 2 if len(lines) > 1 and _SEPARATOR_RE.match(lines[1]) else 1
    head, rows = lines[:head_n], lines[head_n:]
    terms = _question_terms(question)
    scores = [len(terms & _words(row)) for row in rows]
    order = sorted(range(len(rows)), key=lambda i: (-scores[i], len(rows[i]), i))
    budget = cap - sum(len(line) + 1 for line in head) - NOTE_RESERVE_CHARS
    keep: set[int] = set()
    used = 0
    for i in order:
        size = len(rows[i]) + 1
        if used + size > budget:
            continue  # one long row must not block the shorter rows behind it
        keep.add(i)
        used += size
    if not keep:  # every row alone is over the cap: nothing whole to offer
        return Fit(text[:cap], len(text), cap, True)
    out = head + [rows[i] for i in sorted(keep)]
    dropped = len(rows) - len(keep)
    if dropped:
        out.append(f"… ({dropped} dòng khác của bảng không hiển thị)")
    body = "\n".join(out)
    return Fit(body, len(text), len(body), True)


def fit_chunk(text: str, *, question: str = "", head_cap: int, table_cap: int) -> Fit:
    """``text`` as the prompt may carry it (see module docstring)."""
    text = text or ""
    total = len(text)
    if total <= head_cap:
        return Fit(text, total, total, False)
    if not is_table(text):
        return Fit(text[:head_cap], total, head_cap, True)
    if total <= table_cap:
        return Fit(text, total, total, False)
    return _pick_rows(text, question, table_cap)


__all__ = ["Fit", "MIN_TERM_CHARS", "NOTE_RESERVE_CHARS", "fit_chunk", "is_table"]
