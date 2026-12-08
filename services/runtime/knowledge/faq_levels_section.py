"""The section floor of the levels rule (#2813) — pure, no LLM; read only by ``faq_levels``.

``faq_levels`` acts on block shapes it can prove; this module answers the coarse question
behind its ``section_levels`` note: does the source SECTION list several levels at all, and
does a ``kept`` row's label carry another figure elsewhere in it.

#2816: the floor reads each SENTENCE as its own place (two sentences on one line are two),
with the same figure extraction as :func:`line_figures`, and skips the number right after
a reference word (``faq_levels._REFERENCE``: "Điều 3", "Nghị định 145") — nothing else.
"""
from __future__ import annotations

import re
from typing import Sequence

from .faq_gate_text import _LEAD_FURNITURE
from .faq_levels import (
    _DIGIT_JOIN, _KINDS, _NUMERIC, _REFERENCE, _SENTENCE_END, COUNT_MAX_DIGITS, _n, _names,
    _Row, blocks, value_kind)

_BARE = re.compile(r"\d+")


def line_figures(line: str) -> list[tuple[str, str]]:
    """``(kind, value)`` of every money / duration / percent figure of one line (dates
    consumed first: "15 tháng 5 năm 2025" is not "15 tháng" + "5 năm"), plus — on a bullet /
    numbered line, its marker stripped — every bare number ("được 3 suất") as a ``count``.
    A digit run longer than ``COUNT_MAX_DIGITS`` (a phone, an id) is not a count."""
    listed, rest = _listed(line)
    return _figures(rest, listed)


def _listed(line: str) -> tuple[bool, str]:
    text = line.strip()
    listed = not text.startswith("|") and _LEAD_FURNITURE.match(text) is not None
    return listed, (_LEAD_FURNITURE.sub("", text) if listed else text)


def _figures(rest: str, listed: bool, *, skip_refs: bool = False) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for kind, pattern in _KINDS:
        out += [(kind, _n(m)) for m in pattern.findall(rest) if kind in _NUMERIC]
        rest = pattern.sub(" ", rest)
    if skip_refs:
        rest = _REFERENCE.sub(" ", rest)
    if listed:
        out += [("count", m) for m in _BARE.findall(_DIGIT_JOIN.sub("", rest))
                if len(m) <= COUNT_MAX_DIGITS]
    return out


def section_has_levels(section_text: str) -> bool:
    """≥2 DIFFERENT figures of one kind in ≥2 sentences (a place = line + sentence index),
    plus every bare number in a table / list cell of EVERY column (a number its header gives
    a unit takes that kind; a leading 1..n / STT column is not read)."""
    seen: dict[str, tuple[set[str], set[tuple[int, int]]]] = {}

    def add(kind: str, value: str, place: tuple[int, int]) -> None:
        values, places = seen.setdefault(kind, (set(), set()))
        values.add(_n(value))
        places.add(place)

    raws = (section_text or "").splitlines()
    first: dict[str, int] = {}
    for i, raw in enumerate(raws):
        first.setdefault(_n(raw), i)
        listed, rest = _listed(raw)
        parts = [rest] if rest.startswith("|") else _SENTENCE_END.split(rest)
        for j, sentence in enumerate(parts):
            for kind, value in _figures(sentence, listed, skip_refs=True):
                add(kind, value, (i, j))
    for block in blocks(section_text):
        for row in block.rows:
            cells = ((row.label, value_kind(row.label)), *zip(row.values, row.kinds))
            for value, kind in cells:      # bare numbers only — the line pass read the rest
                if (kind in _NUMERIC and not any(p.search(value) for _, p in _KINDS)
                        and not _REFERENCE.search(value)):          # "| Điều 3 |"
                    add(kind, value, (first.get(_n(row.line), -1), 0))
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
