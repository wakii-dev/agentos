"""Deterministic normalisation for the OCR golden (spec ocr-core-quality R-1).

The ONE place the OCR golden compares a value read by the pipeline with a label: the
scorer (:mod:`.ocr_golden_score`) and the review applier (:mod:`.ocr_golden_data`) both
normalise through :func:`norm`, so a label and a read are always compared in the same
shape. The rules are the S1 baseline's (``tmp/ocr-core/baseline.md`` §2: "mã chỉ giữ chữ và
số; tiền là số nguyên VND; ngày giờ ISO"), so a run re-scored here reproduces S1's numbers:

* code — letters and digits only, upper-cased (``"DH-12 34"`` → ``"DH1234"``);
* amount — an integer number of VND (``"1.250.000đ"`` → ``1250000``; a trailing ``,00`` /
  ``.5`` decimal part is dropped first);
* date / time — ``YYYY-MM-DD``, ``HH:MM`` or ``YYYY-MM-DDTHH:MM`` (seconds dropped: not every
  screen shows them; ``dd/mm/yyyy`` is read day-first, ``PM``/``CH`` add 12 h);
* enum — the stripped string; anything else — NFC case-folded words.

Pure: no I/O, no model, no clock.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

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
_DATES = (
    (re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})"), "dmy"),
    (re.compile(r"(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})"), "ymd"),
)
_TIME = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM|SA|CH)?", re.I)


def norm_code(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(value)).upper()


def norm_amount(value: Any) -> int | None:
    text = str(value)
    if _DECIMAL_TAIL.search(text):
        text = re.sub(r"[.,]\d{1,2}(?!\d)\s*$", "",
                      text.strip().rstrip("đdĐDVNDvnd₫ ").strip())
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None


def norm_datetime(value: Any) -> str | None:
    text = str(value)
    date = None
    for rx, order in _DATES:
        m = rx.search(text)
        if m:
            a, b, c = (int(x) for x in m.groups())
            y, mo, d = (c, b, a) if order == "dmy" else (a, b, c)
            date = f"{y:04d}-{mo:02d}-{d:02d}"
            text = text[:m.start()] + " " + text[m.end():]
            break
    clock = None
    m = _TIME.search(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        half = (m.group(4) or "").upper()
        if half in ("PM", "CH") and hour < 12:
            hour += 12
        if half in ("AM", "SA") and hour == 12:
            hour = 0
        clock = f"{hour:02d}:{minute:02d}"
    if date and clock:
        return f"{date}T{clock}"
    return date or clock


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
    """OCR markdown → plain text (table pipes, bold, LaTeX arrows, page markers)."""
    out = re.sub(r"<!--.*?-->", " ", text or "")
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
        return value_norm in {norm_amount(x) for x in re.findall(r"\d[\d.,\s]*\d|\d", plain)}
    if kind in DATE_KINDS:
        dates = {norm_datetime(x) for x in re.findall(r"\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}", plain)}
        times = {norm_datetime(x) for x in
                 re.findall(r"\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|SA|CH)?", plain, re.I)}
        return all(part in dates or part in times for part in str(value_norm).split("T"))
    return str(value_norm) in norm_text(plain)


__all__ = ["CODE_KINDS", "DATE_KINDS", "IDENTIFIER_KINDS", "cer", "in_text", "levenshtein",
           "norm", "norm_amount", "norm_code", "norm_datetime", "norm_text", "strip_markdown"]
