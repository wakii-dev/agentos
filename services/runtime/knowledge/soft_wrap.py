"""Soft line breaks — the ONE definition of "a line wrapped mid-sentence" (#3051).

A PDF keeps the page's line breaks, so one sentence of a policy is often split over
several lines ("… là căn cứ duy nhất để\\nghi nhận ngày công."). Treating every newline
as a sentence boundary cut generated FAQ answers mid-sentence (spec
``kb-chat-answer-integrity`` R-1/R-2). Two layers use this module:

* :func:`faq_gen.expand_to_sentence` widens a span across a SOFT break (the span stays a
  verbatim substring of the section, newlines kept);
* the served answer (``faq_store.answer_from_spans`` / ``kb_answer_router._answer_text``)
  joins soft breaks with one space via :func:`unwrap`.

Conservative by design: a break is soft only when the previous line ends with a lowercase
letter or ``,`` AND the next line starts with a lowercase letter, and neither line is a
table row, the previous one is no markdown heading, nor the next one a list item. Missing a join leaves a line break; joining a
table or list wrongly would merge two facts.
"""
from __future__ import annotations

import re

#: A line that opens a list item: bullet (``-``, ``*``, ``•``, ``+``) or numbering
#: (``1.``, ``1)``, ``a)``, ``b.``, ``ii)``) followed by whitespace or end of line.
_LIST_ITEM = re.compile(r"^(?:[-*•+]|\d+[.)]|(?:[ivx]+|[^\W\d_])[.)])(?:\s|$)")


def _is_table_row(line: str) -> bool:
    return "|" in line


def is_soft_break(prev_line: str, next_line: str) -> bool:
    """``True`` when the newline between ``prev_line`` and ``next_line`` wraps one sentence.

    The previous line may itself be a list item ("- EHO chỉ … muộn nhất" wraps onto
    "là 30 phút …"); only the NEXT line opening a list item makes the break hard.
    """
    prev, nxt = prev_line.rstrip(), next_line.lstrip()
    if not prev or not nxt:
        return False
    if _is_table_row(prev) or _is_table_row(nxt) or _LIST_ITEM.match(nxt):
        return False
    if prev.lstrip().startswith("#"):  # a markdown heading never runs into its body
        return False
    last = prev[-1]
    return (last.islower() or last == ",") and nxt[0].islower()


def unwrap(text: str) -> str:
    """``text`` with every soft break joined by one space; every other newline kept."""
    lines = text.split("\n")
    out = [lines[0]]
    for prev, nxt in zip(lines, lines[1:]):
        if is_soft_break(prev, nxt):
            out[-1] = out[-1].rstrip() + " " + nxt.lstrip()
        else:
            out.append(nxt)
    return "\n".join(out)
