"""Deterministic normalisation for the OCR golden (spec ocr-core-quality R-1).

The ONE place the OCR golden compares a value read by the pipeline with a label: the
scorer (:mod:`.ocr_golden_score`) and the review applier (:mod:`.ocr_golden_data`) both
normalise through :func:`norm`, so a label and a read are always compared in the same
shape. The rules are the S1 baseline's (``tmp/ocr-core/baseline.md`` §2: "mã chỉ giữ chữ và
số; tiền là số nguyên VND; ngày giờ ISO"), so a run re-scored here reproduces S1's numbers:

* code — letters and digits only, upper-cased (``"DH-12 34"`` → ``"DH1234"``);
* amount — an integer number of VND (``"1.250.000đ"`` → ``1250000``; a trailing ``,00`` /
  ``.5`` decimal part is dropped first; a million unit ``tr`` / ``triệu`` scales the number it
  follows, its ``.`` / ``,`` + 1–2 digits read as a decimal: ``"4.5tr"`` → ``4500000``);
* date / time — ``YYYY-MM-DD``, ``HH:MM`` or ``YYYY-MM-DDTHH:MM`` read by the pipeline's
  ``datetime`` reader (``grounding.datetime_parts``; seconds dropped: not every screen shows
  them; ``dd/mm/yyyy`` is read day-first unless the second part cannot be a month (> 12):
  then the date is month-first ``m/d/yyyy``, a US taskbar; ``PM``/``CH`` add 12 h);
* enum — the stripped string; anything else — NFC case-folded words.

Pure: no I/O, no model, no clock.
"""
from __future__ import annotations

import html
import re
import unicodedata
from typing import Any

from .grounding import datetime_parts

#: Label kinds compared as identifiers (letters + digits only).
CODE_KINDS = frozenset({"order_code", "order_number", "transaction_ref", "invoice_no",
                        "other_code", "account_or_card", "phone"})
#: The code kinds that are an ORDER / PAYMENT identifier — the K2 "mã định danh" class and
#: the ``code`` group of the recall breakdown (a phone / account number is personal data,
#: not an identifier the workflow decides on).
IDENTIFIER_KINDS = CODE_KINDS - {"phone", "account_or_card"}
DATE_KINDS = frozenset({"datetime", "date", "time"})
_NULL_WORDS = frozenset({"null", "none", "n/a"})

_DECIMAL_TAIL = re.compile(r"[.,]\d{1,2}\s*(đ|VND|vnd|₫)?\s*$")
#: Amount units written after a number (``4.99Tr``, ``2 triệu``) → multiplier. Only units the
#: golden's amounts use (a ``K`` in the OCR texts is a follower count, never an amount).
_AMOUNT_UNITS = {"tr": 1_000_000, "triệu": 1_000_000}
_UNIT_SUFFIX = re.compile(
    r"^(?P<num>.*?\d)[ \t]*(?P<unit>triệu|tr)\.?\s*(?:đồng|đ|vnd|₫)?\s*$", re.I)
#: One amount written in a text: digit groups joined by ONE ``.`` / ``,`` (thousands or
#: decimal mark), optionally a unit. Never across a space, a line break or a table pipe —
#: ``"399000, 184000"`` is two amounts; a space between digit groups is not read as a
#: thousands separator (no golden amount is written that way).
_AMOUNT_TOKEN = re.compile(r"\d+(?:[.,]\d+)*(?:[ \t]?(?:triệu|tr)(?!\w))?", re.I)
#: A list of amounts ``"a, b"`` (comma + one space) — the shape a list-valued amount label
#: is normalised from (:func:`norm_amount` reads it as one value), so a text that writes
#: the same list matches it; each member still matches on its own.
_AMOUNT_LIST = re.compile(r"\d+(?:[.,]\d+)*(?:, \d+(?:[.,]\d+)*)+")
#: ``m/d/yyyy`` with a day > 12 in the middle — read month-first.
_MONTH_FIRST = re.compile(r"\b(\d{1,2})([/-])(\d{1,2})\2(\d{4})\b")
#: A time of day in a text; the AM/PM marker must be a whole word on the same line (``09:13``
#: then ``Chi tiết`` on the next line is not ``09:13 CH``).
_TEXT_TIME = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?(?:[ \t]*(?:AM|PM|SA|CH)(?!\w))?", re.I)
_BR = re.compile(r"<br\s*/?>", re.I)


def norm_code(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(value)).upper()


def _unit_amount(number: str, multiplier: int) -> int | None:
    """``"4.99"`` × 1e6: the last ``.``/``,`` + 1–2 digits is the decimal mark, any other
    separator a thousands mark."""
    whole, sep, frac = number, "", ""
    tail = re.search(r"[.,](\d{1,2})$", number)
    if tail:
        whole, sep, frac = number[: tail.start()], ".", tail.group(1)
    digits = re.sub(r"\D", "", whole)
    if not digits:
        return None
    return round(float(f"{digits}{sep}{frac}") * multiplier)


def norm_amount(value: Any) -> int | None:
    text = str(value)
    unit = _UNIT_SUFFIX.match(text.strip())
    if unit:
        return _unit_amount(unit.group("num").strip(), _AMOUNT_UNITS[unit.group("unit").lower()])
    if _DECIMAL_TAIL.search(text):
        text = re.sub(r"[.,]\d{1,2}(?!\d)\s*$", "",
                      text.strip().rstrip("đdĐDVNDvnd₫ ").strip())
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None


def _day_first(match: re.Match[str]) -> str:
    first, sep, second, year = match.groups()
    if int(first) <= 12 < int(second):  # the middle part cannot be a month: m/d/yyyy
        return f"{second}{sep}{first}{sep}{year}"
    return match.group(0)


def norm_datetime(value: Any) -> str | None:
    """``YYYY-MM-DD``, ``HH:MM`` or ``YYYY-MM-DDTHH:MM`` — read by the pipeline's own
    ``datetime`` reader (:func:`.grounding.datetime_parts`, spec ocr-core-quality T-13), so a
    label and a read value are parsed by ONE rule; seconds dropped (not every screen shows
    them). ``None`` when the text is not one date and / or one time of day."""
    parts = datetime_parts(_MONTH_FIRST.sub(_day_first, str(value)))
    if parts is None:
        return None
    day, clock = parts[0], parts[1]
    hhmm = clock.strftime("%H:%M") if clock else None
    if day and hhmm:
        return f"{day.isoformat()}T{hhmm}"
    return day.isoformat() if day else hhmm


def norm_text(value: Any) -> str:
    text = unicodedata.normalize("NFC", str(value)).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", text)).strip()


def norm(kind: str, value: Any) -> Any:
    """The comparable form of ``value`` read as ``kind`` — ``None`` for an empty value."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str) and value.strip().lower() in _NULL_WORDS:
        return None
    if kind in CODE_KINDS:
        return norm_code(value) or None
    if kind == "amount":
        return norm_amount(value)
    if kind in DATE_KINDS:
        return norm_datetime(value)
    if kind == "enum":
        return str(value).strip()
    return norm_text(value) or None


def strip_markdown(text: str | None) -> str:
    """OCR markdown → plain text (table pipes, bold, LaTeX arrows, page markers, HTML
    entities, ``<br>`` line breaks inside a table cell)."""
    out = re.sub(r"<!--.*?-->", " ", text or "")
    out = _BR.sub(" ", html.unescape(out))
    out = re.sub(r"\$\\?[a-zA-Z]+\$|\\[a-zA-Z]+(\{[^}]*\})*", " ", out)
    out = re.sub(r"\|\s*:?-{3,}:?\s*", " ", out)
    out = out.replace("|", " ").replace("**", "").replace("__", "").replace("#", " ")
    return re.sub(r"\s+", " ", out).strip()


def levenshtein(a: str, b: str) -> int:
    """Unit-cost edit distance (Myers / Hyyrö bit-parallel: a 47k-char page stays fast)."""
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) > len(b):
        a, b = b, a
    peq: dict[str, int] = {}
    for i, ch in enumerate(a):
        peq[ch] = peq.get(ch, 0) | (1 << i)
    mask = (1 << len(a)) - 1
    high = 1 << (len(a) - 1)
    pv, mv, score = mask, 0, len(a)
    for ch in b:
        eq = peq.get(ch, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph = mv | (~(xh | pv) & mask)
        mh = pv & xh
        if ph & high:
            score += 1
        elif mh & high:
            score -= 1
        ph = ((ph << 1) | 1) & mask
        mh = (mh << 1) & mask
        pv = mh | (~(xv | ph) & mask)
        mv = ph & xv
    return score


def cer(pred: str | None, gold: str) -> float:
    """Character error rate of an OCR text against the label's ``full_text``."""
    g, p = strip_markdown(gold), strip_markdown(pred)
    return levenshtein(p, g) / max(1, len(g))


def in_text(kind: str, value_norm: Any, text: str | None) -> bool:
    """Is the normalised label value readable in an OCR text (K4 recall)?"""
    if value_norm is None or not text:
        return False
    plain = strip_markdown(text)
    if kind in CODE_KINDS:
        return value_norm in norm_code(plain)
    if kind == "amount":
        tokens = _AMOUNT_TOKEN.findall(plain) + _AMOUNT_LIST.findall(plain)
        return value_norm in {norm_amount(x) for x in tokens}
    if kind in DATE_KINDS:
        dates = {norm_datetime(x) for x in re.findall(r"\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}", plain)}
        times = {norm_datetime(x) for x in _TEXT_TIME.findall(plain)}
        return all(part in dates or part in times for part in str(value_norm).split("T"))
    return str(value_norm) in norm_text(plain)


__all__ = ["CODE_KINDS", "DATE_KINDS", "IDENTIFIER_KINDS", "cer", "in_text", "levenshtein",
           "norm", "norm_amount", "norm_code", "norm_datetime", "norm_text", "strip_markdown"]
