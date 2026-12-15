"""Shared date helpers — the SINGLE SOURCE OF TRUTH for date format + parsing.

Spec: ``docs/specs/derive-date-format.html`` (T-1 · R-2 · R-7 · R-8).

Design rules (do NOT relax without changing the spec):

- **NO GUESSING.** Every parse takes an EXPLICIT format. There is no default format, no
  ``dayfirst`` inference, no "try a list of common formats", no ``format="mixed"``. A blank
  format is a programming error here (the caller must have blocked earlier — R-7).
- **Fail-loud signal, not a fallback.** :func:`parse_series` uses pandas ``errors="coerce"``
  (Context7-verified: unparseable → ``NaT``) and reports how many values failed so the
  CALLER can raise a precise error (an all-NaT column means the declared format is wrong).
- Pure + deterministic: no clock, no randomness, no I/O.

Used by ``specs/expr_engine.py`` (scalar coercion behind the ``dt_*`` primitives) and
``operations/_derive_dates.py`` (the boundary parse before a derive expression runs).

**MUST NOT** import from ``services.runtime.operations`` or ``services.runtime.specs``
(wrong dependency direction — this is a leaf module).
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

import pandas as pd

# ══════════════════════════════════════════════════════════════════════════════
# Format tokens (user-friendly → strftime)
# ══════════════════════════════════════════════════════════════════════════════

#: User-facing format tokens. Matched CASE-INSENSITIVELY and longest-first (``yyyy``
#: before ``yy``). The one genuinely ambiguous token is ``mm`` (month vs minute) — it is
#: resolved by POSITION (see :func:`friendly_to_strftime`), NOT by case, so a user may type
#: upper OR lower case and still get the right result (spec derive-date-format R-10).
_FIXED_TOKENS: tuple[tuple[str, str], ...] = (
    ("yyyy", "%Y"), ("yy", "%y"),
    ("dd", "%d"), ("hh", "%H"), ("ss", "%S"),
)


#: Explicit column format for ISO-8601 text (``2023-08-15T07:58:57.723201``, with or without
#: fraction / ``Z`` / ``+hh:mm``). A DECLARED format like any other — never inferred.
ISO8601_FORMAT = "ISO8601"


def is_iso8601_format(fmt: str) -> bool:
    """True when *fmt* is the declared ISO-8601 column format (case-insensitive)."""
    return (fmt or "").strip().upper() == ISO8601_FORMAT


#: An ISO-8601 date-TIME that carries its own UTC offset (``Z``, ``+07:00``, ``-0530``,
#: hours only ``+07``, optionally one space before it). The time part is required so a bare
#: date (``2026-11-04``) is never read as the offset ``-04``. Case-SENSITIVE: pandas does not
#: parse a lower-case ``z`` (such a value is unreadable, not offset-bearing). Matched on the
#: value stripped of surrounding blanks.
ISO_OFFSET_RE = re.compile(r"[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?\s?(Z|[+-]\d{2}(:?\d{2})?)$")
#: An ISO-8601 value that certainly carries NO offset: a date, or a date-time without one.
ISO_NAIVE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?)?$")


def _one_iso8601_utc(value: Any) -> Any:
    """One value parsed on its own (no neighbour to borrow an offset from)."""
    return pd.to_datetime(pd.Series([value]), format="ISO8601", errors="coerce", utc=True).iloc[0]


def parse_iso8601_utc(values: "pd.Series") -> "pd.Series":
    """ISO-8601 values → tz-aware UTC ``datetime64`` (unparseable → ``NaT``).

    A value WITH an offset is converted exactly; a value WITHOUT one is read as UTC (the
    declared ISO-8601 column convention). pandas (2.3.3, ``format="ISO8601", utc=True``)
    lets an offset-less value inherit the offset of the nearest offset-bearing value above
    it in the same column (review #2061 N1), so a value is only parsed in bulk with others
    of its own kind: certainly offset-bearing (:data:`ISO_OFFSET_RE`), certainly offset-free
    (:data:`ISO_NAIVE_RE`); anything else (``… +07:00:00``, a non-string) is parsed ALONE.
    Values are stripped of surrounding blanks. Index and order of *values* are kept."""
    if pd.api.types.is_datetime64_any_dtype(values):  # already datetimes: no text, no leak
        return pd.to_datetime(values, utc=True)
    out = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns, UTC]")
    text = values.map(lambda v: v.strip() if isinstance(v, str) else v)
    # datetime / Timestamp objects carry their own zone (naive = UTC, as before): bulk too.
    is_dt = text.map(lambda v: isinstance(v, (_dt.datetime, pd.Timestamp)) and not pd.isna(v))
    if bool(is_dt.any()):
        out[is_dt.to_numpy()] = pd.to_datetime(text[is_dt], utc=True).to_numpy()
    is_str = text.map(lambda v: isinstance(v, str))
    has_offset = is_str & text.map(lambda v: isinstance(v, str) and bool(ISO_OFFSET_RE.search(v)))
    naive = is_str & text.map(lambda v: isinstance(v, str) and bool(ISO_NAIVE_RE.match(v)))
    for mask in (has_offset, naive & ~has_offset):
        part = text[mask]
        if len(part):
            got = pd.to_datetime(part, format="ISO8601", errors="coerce", utc=True)
            if got.dt.tz is None:
                # A group where NO value is readable (e.g. ICT's "0001-01-01T00:00:00", out of
                # the ns range) comes back all-NaT WITHOUT the UTC tag. Assigned as is, it turns
                # ``out`` into ``object`` and the caller's ``.dt`` fails (#3207).
                got = got.dt.tz_localize("UTC")
            out[mask.to_numpy()] = got.array  # keeps the UTC tag; ``.to_numpy()`` drops it on all-NaT
    alone = (~(has_offset | naive | is_dt) & text.notna()).to_numpy()
    for pos in alone.nonzero()[0]:  # by position: a repeated index label stays one row
        out.iloc[pos] = _one_iso8601_utc(text.iloc[pos])
    return out


def is_friendly_format(fmt: str) -> bool:
    """True when *fmt* is user tokens (``dd/MM/yyyy``), not a strftime pattern (``%d/%m/%Y``)."""
    return "%" not in fmt


def friendly_to_strftime(fmt: str) -> str:
    """Translate a user format → strftime, case-insensitively and position-aware (R-10).

    ``dd/mm/yyyy hh:mm:ss`` and ``dd/MM/yyyy HH:mm:ss`` both yield ``%d/%m/%Y %H:%M:%S``:
    the ambiguous ``mm`` is read as MONTH in the date portion and MINUTE in the time portion,
    where the time portion starts at the first ``:`` or ``h``/``H`` in the string. A pure
    strftime pattern passes through unchanged. **No default**: a blank format raises
    :class:`ValueError` (the caller must refuse/block before reaching here — R-7).
    """
    text = (fmt or "").strip()
    if not text:
        raise ValueError("date format is required (no default is applied)")
    if not is_friendly_format(text):
        return text  # already strftime (e.g. '%d/%m/%Y')

    low = text.lower()
    # The time portion begins at the first ':' or 'h' — everything from there is time, so an
    # ``mm`` there is MINUTE; before it, ``mm`` is MONTH. A date never contains ':' or 'h'.
    time_positions = [pos for pos in (low.find(":"), low.find("h")) if pos != -1]
    time_start = min(time_positions) if time_positions else len(text)

    out: list[str] = []
    i = 0
    while i < len(text):
        for token, directive in _FIXED_TOKENS:
            if low.startswith(token, i):
                out.append(directive)
                i += len(token)
                break
        else:
            if low.startswith("mm", i):
                out.append("%M" if i >= time_start else "%m")
                i += 2
            else:
                out.append(text[i])
                i += 1
    return "".join(out)


# ══════════════════════════════════════════════════════════════════════════════
# Series parse (vectorised — the boundary parse)
# ══════════════════════════════════════════════════════════════════════════════

class ParseResult:
    """Outcome of :func:`parse_series` — parsed Series + how many values failed.

    ``all_failed`` is the deterministic "declared format is wrong" signal the caller
    turns into a loud error (R-7). ``total`` counts values that were actually attempted;
    cells that were already blank are missing input, not successful parses. ``failed`` > 0
    but not all means individual non-blank rows are unparseable (they become null in the
    derived column, like any missing input).
    """

    __slots__ = ("series", "failed", "total")

    def __init__(self, series: "pd.Series", failed: int, total: int) -> None:
        self.series = series
        self.failed = failed
        self.total = total

    @property
    def all_failed(self) -> bool:
        """True when EVERY non-blank value attempted failed to parse."""
        return self.total > 0 and self.failed == self.total


def parse_series(values: "pd.Series", fmt: str) -> ParseResult:
    """Parse a text Series → ``datetime64`` using the EXPLICIT *fmt* (friendly or strftime).

    Strips a leading Excel text apostrophe (``'17/05/2026`` — routine in VN exports) and
    surrounding blanks first; that is normalisation of the SAME value, not format guessing.
    Unparseable values become ``NaT`` (pandas ``errors="coerce"``) and are counted so the
    caller can fail loudly instead of shipping a wrong column.
    """
    cleaned = (
        values.astype("string")
        .str.replace(r"^\s*'+", "", regex=True)
        .str.strip()
    )
    if is_iso8601_format(fmt):
        # Declared ISO-8601 (API payloads): optional fraction/offset per value; offsets are
        # normalised to UTC and dropped so the column stays naive like every other format.
        # Offset-bearing and offset-less values are parsed apart (parse_iso8601_utc).
        parsed = parse_iso8601_utc(cleaned.astype(object).where(cleaned.notna(), None))
        parsed = parsed.dt.tz_convert(None)
    else:
        parsed = pd.to_datetime(cleaned, format=friendly_to_strftime(fmt), errors="coerce")
    # A value that was ALREADY empty is not a parse failure — it is just missing input.
    was_blank = cleaned.isna() | (cleaned == "")
    attempted = ~was_blank
    failed = int((parsed.isna() & attempted).sum())
    # ``total`` must use the SAME population as ``failed``. Counting blank cells in the
    # denominator makes a wrong format appear partially successful whenever the sample has
    # one empty row (all real values -> NaT, but failed < len), defeating fail-loud.
    return ParseResult(series=parsed, failed=failed, total=int(attempted.sum()))


def is_real_datetime_series(values: Any) -> bool:
    """True only when *values* unambiguously contains real date/datetime cells.

    Excel readers do not always preserve a date column as pandas ``datetime64``: a blank,
    mixed ``date``/``datetime`` cells, or engine/version differences can leave an ``object``
    Series containing genuine Python date scalars. Sampling and derive runtime must make
    the SAME decision for that representation, otherwise the UI says "real date/no format"
    while runtime refuses it (or the reverse).

    Text is deliberately never accepted, even when it looks ISO-like: strings require the
    user's explicit format. An all-missing object Series is also ambiguous and returns
    ``False``; an all-``NaT`` Series with a real datetime dtype remains a real date column.
    """
    if not isinstance(values, pd.Series):
        return False
    if pd.api.types.is_datetime64_any_dtype(values.dtype):
        return True
    try:
        present = values[~values.isna()]
    except (TypeError, ValueError):
        return False
    return bool(len(present)) and all(is_datetime_like(value) for value in present)


def column_datetime_meta(frame: Any) -> dict[str, dict[str, Any]]:
    """``{column: {"is_datetime": True}}`` for every column of ``frame`` that is a REAL date.

    The per-frame companion to :func:`is_real_datetime_series`, kept HERE so every sampling
    lane classifies identically. Two lanes read it today — the single-sheet/CSV column sampler
    and the per-sheet sampler behind post-upload sheet selection — and a divergence between
    them would show up as the derive picker demanding a format for a column that runtime
    accepts without one (or the reverse).

    Columns that are text are deliberately ABSENT rather than ``False``: a string date needs
    the user's explicit format. Best-effort — never raises, because this metadata is additive
    and must not be able to break column detection.
    """
    meta: dict[str, dict[str, Any]] = {}
    try:
        for column in frame.columns:
            if is_real_datetime_series(frame[column]):
                meta[str(column)] = {"is_datetime": True}
    except Exception:  # noqa: BLE001 - additive metadata must never break sampling
        return {}
    return meta


# ══════════════════════════════════════════════════════════════════════════════
# Scalar coercion (behind the dt_* expression primitives)
# ══════════════════════════════════════════════════════════════════════════════

def coerce_scalar(value: Any) -> "_dt.datetime | None":
    """Coerce ONE cell to a naive ``datetime``, or ``None`` when it is not a real moment.

    Accepts what the boundary parse produces: ``datetime`` / pandas ``Timestamp`` (tz is
    dropped so a naive-vs-aware comparison can never raise mid-run) and plain ``date``
    (→ midnight). Everything else — including a **string** — returns ``None`` ON PURPOSE:
    a text date must be parsed at the boundary with the user's declared format (R-8), so
    guessing here would reintroduce exactly the silent-wrong this spec removes.
    """
    # ``pd.NaT`` is (surprisingly) an instance of ``datetime.datetime``.  Reject
    # every scalar missing value before the datetime/date checks so the public
    # primitive contract does not depend on callers having passed through
    # ``operations._predicate._cell`` first.
    if value is None or (pd.api.types.is_scalar(value) and pd.isna(value)):
        return None
    # datetime BEFORE date (datetime is a subclass of date).
    if isinstance(value, _dt.datetime):
        return value.replace(tzinfo=None) if value.tzinfo is not None else value
    if isinstance(value, _dt.date):
        return _dt.datetime(value.year, value.month, value.day)
    return None


def is_datetime_like(value: Any) -> bool:
    """True when *value* is a real date/datetime/Timestamp (used by numeric guards)."""
    return isinstance(value, (_dt.date, _dt.datetime))


__all__ = [
    "is_friendly_format",
    "friendly_to_strftime",
    "ISO8601_FORMAT",
    "is_iso8601_format",
    "ISO_OFFSET_RE",
    "ISO_NAIVE_RE",
    "parse_iso8601_utc",
    "ParseResult",
    "parse_series",
    "is_real_datetime_series",
    "coerce_scalar",
    "is_datetime_like",
]
