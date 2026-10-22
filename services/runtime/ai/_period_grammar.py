"""The run period named in the person's words → ``relative_date`` tokens (spec
``teach-recorded-workflow-e2e`` R-5 / R-17, Q2; review CMP-6).

Harness mapping (rules §0): **Context** (the device steps' date fields default to the period
the person NAMED — "tháng trước", "tuần trước nữa", "hôm qua") + **Validation** (a phrase
that cannot be read as exactly ONE period is no default at all: the date stays a run-time
field the person fills — degrade-to-resolvable, never a guessed range).

A small grammar, not a phrase table: ``[count] <unit> <direction> [nữa]`` read on word
boundaries, in TEXT order —

* unit — ``ngày / tuần / tháng / năm`` (``day / week / month / year``);
* direction — "trước", "vừa rồi", "vừa qua", "ngoái" (year only), English "last <unit>";
  "trước khi" is a conjunction ("before doing"), never a period;
* ``nữa`` after the direction counts one more back ("tuần trước nữa" = two weeks back);
* a COUNT or a plural marker before the unit ("3 tháng trước", "các tháng trước", "last 3
  months") says "N back" or "the last N" — ambiguous, so the reading is refused;
* "hôm qua" / "ngày hôm trước" / "yesterday" are the day before.

The result is ONE period when every phrase in the text reads the same; two different
periods, or an ambiguous phrase, ⇒ ``None`` + ``ambiguous``. Pure + deterministic.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable

_UNIT = {"ngày": "D", "tuần": "W", "tháng": "M", "năm": "Y",
         "day": "D", "week": "W", "month": "M", "year": "Y"}
_ANCHORS = {"D": ("", ""), "W": (":SOW", ":EOW"), "M": (":SOM", ":EOM"), "Y": (":SOY", ":EOY")}
#: Closed class of words that put a quantity before a unit (numerals + plural markers).
_COUNT_WORDS = frozenset({
    "một", "hai", "ba", "bốn", "tư", "năm", "sáu", "bảy", "tám", "chín", "mười", "mươi",
    "mấy", "vài", "các", "những", "nhiều", "few", "several", "two", "three", "four", "five",
    "six", "the"})
_W = r"(?<![\w])"
_E = r"(?![\w])"
_VI_RE = re.compile(
    _W + r"(?:(?P<count>\d+|[^\W\d]+)\s+)?(?P<unit>tuần|tháng|năm)\s+"
    r"(?P<dir>trước(?!\s+khi" + _E + r")|vừa\s+rồi|vừa\s+qua|ngoái)(?P<more>\s+nữa)?" + _E)
_EN_RE = re.compile(_W + r"last\s+(?:(?P<count>\d+|[a-z]+)\s+)?(?P<unit>days?|weeks?|months?"
                    r"|years?)" + _E)
_EN_AGO_RE = re.compile(_W + r"(?P<count>\d+|[a-z]+)\s+(?:days?|weeks?|months?|years?)\s+ago" + _E)
_DAY_RE = re.compile(_W + r"(?:hôm\s+qua|ngày\s+hôm\s+trước|yesterday)" + _E)


def _fold(text: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text or "")).casefold().split())


def _token(unit: str, back: int) -> tuple[str, str]:
    start, end = _ANCHORS[unit]
    return f"{unit}-{back}{start}", f"{unit}-{back}{end}"


def readings(text: Any) -> list[tuple[int, dict[str, str] | None]]:
    """Every period phrase of ``text`` as ``(position, period | None)`` in text order;
    ``None`` = an ambiguous phrase (a count / plural before the unit)."""
    folded = _fold(text)
    out: list[tuple[int, dict[str, str] | None]] = []
    for m in _VI_RE.finditer(folded):
        count = m.group("count") or ""
        unit = _UNIT[m.group("unit")]
        if m.group("dir") == "ngoái" and unit != "Y":
            continue
        if count and (count.isdigit() or count in _COUNT_WORDS):
            out.append((m.start(), None))
            continue
        start = m.start("unit")
        back = 2 if m.group("more") else 1
        token = _token(unit, back)
        out.append((start, {"phrase": folded[start:m.end()], "start": token[0],
                            "end": token[1]}))
    for m in _EN_RE.finditer(folded):
        if m.group("count"):
            out.append((m.start(), None))
            continue
        token = _token(_UNIT[m.group("unit").rstrip("s")], 1)
        out.append((m.start(), {"phrase": m.group(0), "start": token[0], "end": token[1]}))
    out += [(m.start(), None) for m in _EN_AGO_RE.finditer(folded)]
    for m in _DAY_RE.finditer(folded):
        out.append((m.start(), {"phrase": m.group(0), "start": "D-1", "end": "D-1"}))
    return sorted(out, key=lambda r: r[0])


def read_period(texts: Iterable[Any]) -> tuple[dict[str, str] | None, bool]:
    """``(period, ambiguous)`` of ``texts``: the ONE period they name, else ``None``;
    ``ambiguous`` when a phrase was found but no single period could be read from it."""
    found: list[dict[str, str] | None] = []
    for text in texts:
        found += [r for _, r in readings(text)]
    if not found:
        return None, False
    if any(r is None for r in found) or len({(r["start"], r["end"]) for r in found}) > 1:
        return None, True
    return dict(found[0]), False


__all__ = ["read_period", "readings"]
