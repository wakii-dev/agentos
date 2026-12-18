"""Text primitives of the expression language — regex extract/match/findall, Excel-faithful cell
text, clock-range hours, ``text_replace`` and ``join_text``. Split out of ``expr_engine`` (size budget); the engine still
owns registration (``SAFE_FUNCTIONS`` / call shapes / docs) so the audited surface is one list.

Pure + deterministic: no I/O, no clock, no randomness (``pick_stable`` hashes, never samples).
"""

from __future__ import annotations

import datetime as _datetime
import hashlib
import re
from typing import Any

import simpleeval

from services.runtime.text_utils import strip_accents_vi


#: Bounds for the regex helpers — re has no native timeout, so we cap the pattern AND
#: text length before searching to keep the worst case bounded (a real đối-soát BRD pulls
#: a short code out of a free-text cell; nothing legitimate needs more).
_MAX_REGEX_PATTERN = 200
_MAX_REGEX_TEXT = 10_000


def _regex_extract(text: Any, pattern: Any, group: Any = 0) -> str:
    """Extract the first match of ``pattern`` in ``text`` → the matched substring (or
    capture ``group``), else ``""``. The đối-soát workhorse a reconciliation BRD needs:
    pull a code (e.g. a 23-char ``58…`` reference) out of a free-text Description column.
    Bounded against ReDoS (pattern + text length capped); a bad pattern → ``""``."""
    s, p = str(text), str(pattern)
    if len(p) > _MAX_REGEX_PATTERN or len(s) > _MAX_REGEX_TEXT:
        return ""
    try:
        m = re.search(p, s)
    except re.error:
        return ""
    if not m:
        return ""
    try:
        return m.group(int(group)) or ""
    except (IndexError, re.error, ValueError, TypeError):
        return ""


#: One clock time: ``15h``, ``15h30``, ``08H15``, ``15:30`` (hour 0–24, minute 00–59).
_CLOCK = r"(\d{1,2})\s*(?:[hH:]\s*(\d{2})?)"
_CLOCK_SPAN = re.compile(rf"^\s*{_CLOCK}\s*[-–—]\s*{_CLOCK}\s*$")


def _clock_span_hours(text: Any) -> "float | None":
    """Hours in a ``start-end`` clock-range cell (``15h-19h30`` → 4.5), else ``None``.

    Deterministic and strict: the WHOLE cell must be one range; an unreadable cell, an
    impossible time, or an end at/before the start (``19h-15h00`` — a typo a human must
    confirm) yields ``None`` rather than a guessed or negative number."""
    if text is None or len(str(text)) > 64:
        return None
    m = _CLOCK_SPAN.match(str(text))
    if not m:
        return None
    h1, m1, h2, m2 = (int(g) if g else 0 for g in m.groups())
    if h1 > 24 or h2 > 24 or m1 > 59 or m2 > 59:
        return None
    start, end = h1 * 60 + m1, h2 * 60 + m2
    if end <= start:
        return None
    return (end - start) / 60


def _cell_text(value: Any) -> str:
    """Excel ``&``-faithful stringification of one cell — the concat-derive primitive.

    Pure + deterministic (no I/O, no clock). Mirrors how a spreadsheet renders a cell
    when joined with ``&``:

    - a blank / null cell (``None`` — the ``_cell`` NaN→None mapping for an unmatched
      outer-join row) → ``""`` (never the literal text ``"None"``, which would poison a
      MAP/key the đối-soát concat builds and make a later join silently mismatch);
    - an INTEGRAL number — including a ``float`` pandas upcast an int column to when the
      column also holds a NaN (``12`` → ``12.0``) — → its integer text (``"12"``, never
      ``"12.0"``), so the key matches the other file's plain integer key;
    - a bool → ``"True"``/``"False"`` (``bool`` is an ``int`` subclass; guarded first so
      it is NOT rendered as ``1``/``0``);
    - everything else → ``str(value)`` (strings, non-integral floats, dates already
      stringified upstream).
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        # NaN is already mapped to None by ``_cell``; guard anyway so a raw NaN that
        # reaches here renders blank rather than the literal "nan".
        if value != value:  # NaN
            return ""
        return str(int(value)) if value.is_integer() else str(value)
    return str(value)


def _regex_match(text: Any, pattern: Any) -> bool:
    """True iff ``pattern`` is found anywhere in ``text`` — a filter predicate primitive
    (``regex_match(Desc, '^58[0-9]{21}$')``). Same ReDoS bounds as :func:`_regex_extract`."""
    s, p = str(text), str(pattern)
    if len(p) > _MAX_REGEX_PATTERN or len(s) > _MAX_REGEX_TEXT:
        return False
    try:
        return re.search(p, s) is not None
    except re.error:
        return False

#: Most matches :func:`_regex_findall` returns — more fails loud (never a silent cut).
_MAX_REGEX_FINDALL = 100


def _regex_findall(text: Any, pattern: Any) -> list[str]:
    """Every DISTINCT whole match of ``pattern`` in ``text``, in order of first appearance
    (``regex_findall(col['Mô tả'], '[0-9]{20,25}')`` → every code a ticket names). Capture
    groups do not change the result (always the whole match). Null / blank text → ``[]``;
    a list or object as text fails loud. Same bounds as :func:`_regex_extract`, but a breach
    FAILS LOUD instead of answering "nothing found": a bad / too-long pattern ⇒
    :class:`ExprSyntaxError`; text over the cap or more than :data:`_MAX_REGEX_FINDALL`
    distinct matches ⇒ :class:`ExprLimitError` — a list a later step iterates must never be
    silently empty or cut."""
    ExprSyntaxError, ExprLimitError = _expr_errors()
    if text is None or (isinstance(text, float) and text != text):
        return []
    if not isinstance(text, _JOIN_SCALARS):
        raise ExprSyntaxError(f"regex_findall cannot read a {type(text).__name__} as text")
    if not isinstance(pattern, str) or not pattern or len(pattern) > _MAX_REGEX_PATTERN:
        raise ExprSyntaxError(
            f"regex_findall pattern must be non-empty text of at most {_MAX_REGEX_PATTERN} chars")
    s = _cell_text(text)
    if len(s) > _MAX_REGEX_TEXT:
        raise ExprLimitError(f"regex_findall text exceeds {_MAX_REGEX_TEXT} characters")
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        raise ExprSyntaxError(f"regex_findall pattern is not a valid regex: {exc}") from exc
    out: list[str] = []
    for m in rx.finditer(s):
        value = m.group(0)
        if value and value not in out:
            if len(out) == _MAX_REGEX_FINDALL:
                raise ExprLimitError(
                    f"regex_findall found more than {_MAX_REGEX_FINDALL} distinct matches")
            out.append(value)
    return out


def _expr_errors() -> tuple[type[Exception], type[Exception]]:
    """``(ExprSyntaxError, ExprLimitError)``, imported at call time: ``expr_engine``
    imports this module before it defines its error classes."""
    from .expr_engine import ExprLimitError, ExprSyntaxError

    return ExprSyntaxError, ExprLimitError


def _text_replace(value: Any, old: Any, new: Any, count: Any = -1) -> Any:
    """Closed-vocabulary equivalent of scalar ``str.replace``; null-safe."""
    if value is None:
        return None
    ExprSyntaxError, _limit = _expr_errors()
    if not isinstance(value, str) or not isinstance(old, str) or not isinstance(new, str):
        raise ExprSyntaxError("text_replace requires text value, old and new arguments")
    try:
        bounded_count = int(count)
    except (TypeError, ValueError) as exc:
        raise ExprSyntaxError("text_replace count must be an integer") from exc
    return value.replace(old, new, bounded_count)


def _lower_text(value: Any) -> Any:
    """Closed-vocabulary ``str.lower`` (attributes stay banned), the mirror of :func:`_upper_text`
    (spec ams-w7-pii-review-mail-title R-9: an ALL-CAPS ticket title in a mail subject).
    Null-safe; a non-text value fails loud."""
    if value is None:
        return None
    ExprSyntaxError, _limit = _expr_errors()
    if not isinstance(value, str):
        raise ExprSyntaxError("lower_text requires a text value")
    return value.lower()

def _upper_text(value: Any) -> Any:
    """Closed-vocabulary ``str.upper`` (attributes stay banned): compare codes typed in any case
    (spec ams-sr-23-ict-order-checks, Kiro P2-4). Null-safe; a non-text value fails loud."""
    if value is None:
        return None
    ExprSyntaxError, _limit = _expr_errors()
    if not isinstance(value, str):
        raise ExprSyntaxError("upper_text requires a text value")
    return value.upper()


def _fold_text(value: Any) -> Any:
    """Accent-folded lower-case key of a text (``text_utils.strip_accents_vi``, the one source):
    ``Hóa`` / ``Hoá`` / ``hoa`` / NFD all compare equal, so a pattern written once on the folded key
    matches every spelling (spec ams-sr-23-ict-order-checks, review P1-2). For MATCHING only — extract
    codes from the raw text. Null-safe; a non-text value fails loud."""
    if value is None:
        return None
    ExprSyntaxError, _limit = _expr_errors()
    if not isinstance(value, str):
        raise ExprSyntaxError("fold_text requires a text value")
    return strip_accents_vi(value).lower()


_JOIN_SCALARS = (str, int, float, _datetime.date, _datetime.time)


def _split_text(value: Any, sep: Any = ", ") -> list[str]:
    """Split a text into its non-blank, trimmed parts (`split_text(col['pl'], '\n')`).

    The closed-vocabulary form of ``value.split(sep)`` + strip (attributes stay banned),
    the mirror of :func:`_join_text` (spec ams-w1-auto-access-monitor R-25: a list carried
    as one text, one value per line). Null/blank ⇒ ``[]``; a list/tuple ⇒ each element
    split (one level); a non-text separator, or empty, fails loud."""
    ExprSyntaxError, _limit = _expr_errors()
    if not isinstance(sep, str) or sep == "":
        raise ExprSyntaxError("split_text separator must be non-empty text")
    values = value if isinstance(value, (list, tuple)) else [value]
    out: list[str] = []
    for v in values:
        for part in _cell_text(v).split(sep):
            part = part.strip()
            if part:
                out.append(part)
    return out


def _join_text(items: Any, sep: Any = ", ") -> Any:
    """Join a list of cell values into one text (`join_text([m['name'] for m in xs], ' + ')`).

    The closed-vocabulary form of ``sep.join(...)`` (attribute ``.join`` stays banned).
    ``None`` items → ``None`` (null propagates). Each element: null/NaN/"" skipped; scalars
    rendered via :func:`_cell_text` (integral ``12.0`` → ``"12"``); a nested list/tuple is
    flattened ONE level; anything else (dict, deeper nesting) fails loud. Output longer than
    ``simpleeval.MAX_STRING_LENGTH`` raises :class:`ExprLimitError` — never truncated.
    """
    if items is None:
        return None
    ExprSyntaxError, ExprLimitError = _expr_errors()
    if not isinstance(sep, str):
        raise ExprSyntaxError("join_text separator must be text")
    if not isinstance(items, (list, tuple)):
        raise ExprSyntaxError(
            f"join_text requires a list of values, got {type(items).__name__}")

    def _part(value: Any, depth: int) -> list[str]:
        if value is None or (isinstance(value, float) and value != value):
            return []
        if isinstance(value, (list, tuple)):
            if depth > 0:
                raise ExprSyntaxError("join_text flattens only one level of nested lists")
            return [p for v in value for p in _part(v, depth + 1)]
        if not isinstance(value, _JOIN_SCALARS):
            raise ExprSyntaxError(
                f"join_text cannot render a {type(value).__name__} element as text")
        text = _cell_text(value)
        return [text] if text != "" else []

    parts = [p for v in items for p in _part(v, 0)]
    limit = simpleeval.MAX_STRING_LENGTH
    if sum(len(p) for p in parts) + len(sep) * max(len(parts) - 1, 0) > limit:
        raise ExprLimitError(f"join_text result exceeds {limit} characters")
    return sep.join(parts)


def _first_text(value: Any) -> str:
    """One text from a cell that may be MULTI-VALUED (`first_text(map_value('trace_id', col,
    ''))`): a log source can send a field as a list (.NET Serilog ``TraceId`` = ``["c09…"]``,
    #1876). A scalar → :func:`_cell_text`; a list/tuple → its first non-blank element's text
    (null/NaN/"" skipped); null/NaN/empty list → ``""``. Never the Python repr of a list (which
    joins nothing and silently breaks a key). A dict, or a nested list/dict element, fails loud.
    """
    ExprSyntaxError, _limit = _expr_errors()
    items = value if isinstance(value, (list, tuple)) else [value]
    for item in items:
        if item is None or (isinstance(item, float) and item != item):
            continue
        if not isinstance(item, _JOIN_SCALARS):
            raise ExprSyntaxError(
                f"first_text cannot read a {type(item).__name__} value as text")
        text = _cell_text(item)
        if text != "":
            return text
    return ""


def _pick_stable(items: Any, seed: Any) -> Any:
    """Deterministically pick one element of ``items`` by ``sha256(str(seed))`` (never
    Python ``hash()``, which is salted per process) → same seed + same list ⇒ same element
    in every process; a changed list may change the pick. Empty / non-list → ``None``."""
    if not isinstance(items, (list, tuple)) or not items:
        return None
    digest = hashlib.sha256(str(seed).encode("utf-8")).digest()
    return items[int.from_bytes(digest[:8], "big") % len(items)]
