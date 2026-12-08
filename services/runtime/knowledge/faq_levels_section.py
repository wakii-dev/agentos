"""The section floor of the levels rule (#2813) — pure, no LLM; read only by ``faq_levels``.

``faq_levels`` acts on block shapes it can prove; this module answers the coarse question
behind its ``section_levels`` note: does the source SECTION list several levels at all, and
does a ``kept`` row's label carry another figure elsewhere in it.
"""
from __future__ import annotations

import re
from typing import Sequence

from .faq_gate_text import _LEAD_FURNITURE
from .faq_levels import (
    _DIGIT_JOIN, _KINDS, _NUMERIC, COUNT_MAX_DIGITS, _n, _names, _Row, blocks, value_kind)

_BARE = re.compile(r"\d+")


def line_figures(line: str) -> list[tuple[str, str]]:
    """``(kind, value)`` of every money / duration / percent figure of one line (dates
    consumed first: "15 tháng 5 năm 2025" is not "15 tháng" + "5 năm"), plus — on a bullet /
    numbered line, its marker stripped — every bare number ("được 3 suất") as a ``count``.
    A digit run longer than ``COUNT_MAX_DIGITS`` (a phone, an id) is not a count."""
    text = line.strip()
    listed = not text.startswith("|") and _LEAD_FURNITURE.match(text) is not None
    rest = _LEAD_FURNITURE.sub("", text) if listed else text
    out: list[tuple[str, str]] = []
    for kind, pattern in _KINDS:
        out += [(kind, _n(m)) for m in pattern.findall(rest) if kind in _NUMERIC]
        rest = pattern.sub(" ", rest)
    if listed:
        out += [("count", m) for m in _BARE.findall(_DIGIT_JOIN.sub("", rest))
                if len(m) <= COUNT_MAX_DIGITS]
    return out


def section_has_levels(section_text: str) -> bool:
    """≥2 DIFFERENT figures of one kind on ≥2 lines: :func:`line_figures` of every line,
    plus every bare number in a table / list cell of EVERY column (a number its header gives
    a unit takes that kind; a leading 1..n / STT column is not read)."""
    seen: dict[str, tuple[set[str], set[str]]] = {}

    def add(kind: str, value: str, line: str) -> None:
        values, lines = seen.setdefault(kind, (set(), set()))
        values.add(_n(value))
        lines.add(_n(line))

    for raw in (section_text or "").splitlines():
        for kind, value in line_figures(raw):
            add(kind, value, raw)
    for block in blocks(section_text):
        for row in block.rows:
            cells = ((row.label, value_kind(row.label)), *zip(row.values, row.kinds))
            for value, kind in cells:      # bare numbers only — the line pass read the rest
                if kind in _NUMERIC and not any(p.search(value) for _, p in _KINDS):
                    add(kind, value, row.line)
    return any(len(values) >= 2 and len(lines) >= 2 for values, lines in seen.values())


def label_elsewhere(section_text: str, quoted: Sequence[_Row]) -> bool:
    """A quoted row's label (whole tokens) on ANOTHER line of the section with a figure of
    a kind that row gives ("Riêng CBQL vùng sâu được 8 triệu đồng") — ``kept`` is not proven."""
    own = {_n(r.line) for r in quoted}
    for raw in (section_text or "").splitlines():
        if not raw.strip() or _n(raw) in own:
            continue
        kinds = {kind for kind, _ in line_figures(raw)}
        for row in quoted:
            if kinds & set(row.kinds) and _names(raw, row.label):
                return True
    return False


__all__ = ["label_elsewhere", "line_figures", "section_has_levels"]
