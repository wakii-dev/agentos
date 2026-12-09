"""Atomic-claim extraction and fact-pack grounding verification (FinGround-style)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass
class Claim:
    kind: str  # "numeric" | "categorical"
    value: str
    span: tuple[int, int] = (0, 0)


@dataclass
class ClaimVerificationResult:
    total_claims: int
    grounded_count: int
    ungrounded: list[Claim] = field(default_factory=list)

    @property
    def violation_rate(self) -> float:
        if self.total_claims == 0:
            return 0.0
        return len(self.ungrounded) / self.total_claims


# ── Vietnamese number patterns ──────────────────────────────────────────────
# Matches: 1.500.000, 1.250.000 đ, 17, 5%, top-3, #2
# Requires non-alphanumeric before the number to avoid matching
# digits inside identifiers like "Q1", "HCM-Q3", "Q10", etc.
_NUM_PATTERN = re.compile(
    r"(?<![A-Za-z0-9\-])"  # not preceded by letter, digit, or hyphen
    r"(?P<num>\d{1,3}(?:\.\d{3})+|\d+)"  # dotted thousands or plain int
    r"(?:\s*(?:đ|VND))?"  # optional currency suffix (not % — handled separately)
    r"(?![A-Za-z0-9])"  # not followed by letter or digit (unless part of dotted number)
)
_PERCENT_PATTERN = re.compile(r"(?<![A-Za-z0-9\-])(\d+(?:[.,]\d+)?)\s*%")
_RANK_PATTERN = re.compile(r"(?:top[- ]?(\d+)|#(\d+))", re.IGNORECASE)


def extract_atomic_claims(narrative: str) -> list[Claim]:
    """Parse narrative into atomic numeric and categorical claims."""
    claims: list[Claim] = []
    seen_values: set[str] = set()

    # Numeric claims
    for m in _NUM_PATTERN.finditer(narrative):
        val = m.group("num")
        if val not in seen_values:
            seen_values.add(val)
            claims.append(Claim(kind="numeric", value=val, span=(m.start(), m.end())))

    for m in _PERCENT_PATTERN.finditer(narrative):
        val = m.group(1) + "%"
        if val not in seen_values:
            seen_values.add(val)
            claims.append(Claim(kind="numeric", value=val, span=(m.start(), m.end())))

    for m in _RANK_PATTERN.finditer(narrative):
        val = m.group(1) or m.group(2)
        rank_val = f"top-{val}"
        if rank_val not in seen_values:
            seen_values.add(rank_val)
            claims.append(Claim(kind="numeric", value=rank_val, span=(m.start(), m.end())))

    return claims


def _normalize_number(val: str) -> str:
    """Normalize Vietnamese-format number: 1.500.000 -> 1500000."""
    # Remove dots used as thousands separator
    if re.match(r"^\d{1,3}(\.\d{3})+$", val):
        return val.replace(".", "")
    return val


_WS_PATTERN = re.compile(r"\s+", re.UNICODE)
_CURRENCY_SUFFIX = re.compile(r"\s*(?:đ|đồng|vnd)\s*$", re.IGNORECASE)
_SIGNED_DIGITS = r"[+-]?\d+"
_DATE_PATTERN = re.compile(
    r"(?P<iso>\b\d{4}-\d{1,2}-\d{1,2}\b)"
    r"|(?P<numeric>\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b)"
    r"|(?P<words>\bngày\s+\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{4}\b)",
    re.IGNORECASE,
)
_TRUE_LITERALS = frozenset({"true", "yes", "có", "đúng"})
_FALSE_LITERALS = frozenset({"false", "no", "không", "sai"})
_EXTRACTION_NUMBER_PATTERN = re.compile(
    r"(?<![\w-])[+-]?\d+(?:[.,]\d+)*(?:\s+\d{3})*(?:\s*(?:%|đ|đồng|vnd))?(?![\w])",
    re.IGNORECASE | re.UNICODE,
)
_BOOLEAN_LITERAL_PATTERN = re.compile(
    r"(?<!\w)(true|false|yes|no|có|không|đúng|sai)(?!\w)",
    re.IGNORECASE | re.UNICODE,
)


def _normalize_whitespace(value: str) -> str:
    return _WS_PATTERN.sub(" ", value.strip())


#: What a ``code`` value (order code, transfer reference) may be written with on a
#: document or an OCR read without being another code: spaces, line breaks, ``.`` and
#: ``-`` (spec document-image-read R-2b). Everything else is a character of the code.
_CODE_SEPARATORS = re.compile(r"[\s.\-]+", re.UNICODE)


def normalize_code(value: str) -> str:
    """``value`` with every code separator removed (``"8020 1234-5"`` → ``"802012345"``)."""
    return _CODE_SEPARATORS.sub("", value)


def _code_pattern(code: str) -> re.Pattern[str]:
    """Matches ``code`` written with any separators between its characters, as a whole
    token: an alphanumeric right before or after is a LONGER code, not this one."""
    body = r"[\s.\-]*".join(re.escape(char) for char in code)
    return re.compile(r"(?<![^\W_])" + body + r"(?![^\W_])", re.UNICODE)


def _code_match(text: str, value: Any) -> re.Match[str] | None:
    if not isinstance(value, str) or not isinstance(text, str):
        return None
    code = normalize_code(value)
    return _code_pattern(code).search(text) if code else None


def _decimal_candidates(raw_value: str) -> set[Decimal]:
    """Parse generic Vietnamese/international display numbers deterministically.

    Percent values remain percentage points (``12,5%`` -> ``12.5``).  A single
    separator may be decimal or a grouped-thousands separator, so both valid
    candidates are returned and the declared value resolves the ambiguity.
    """
    text = _CURRENCY_SUFFIX.sub("", raw_value.strip())
    if text.endswith("%"):
        text = text[:-1].strip()
    if not text:
        return set()

    # Whitespace is accepted only as a valid three-digit grouping separator.
    if re.search(r"\s", text):
        grouped = re.fullmatch(r"([+-]?\d{1,3})(?:\s+\d{3})+(?:[.,]\d+)?", text)
        if not grouped:
            return set()
        text = re.sub(r"\s+", "", text)

    if not re.fullmatch(r"[+-]?\d+(?:[.,]\d+)*", text):
        return set()

    candidates: set[Decimal] = set()

    def _add(canonical: str) -> None:
        try:
            candidates.add(Decimal(canonical))
        except InvalidOperation:
            return

    dots, commas = text.count("."), text.count(",")
    if dots and commas:
        decimal_sep = "." if text.rfind(".") > text.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
        integer_part, decimal_part = text.rsplit(decimal_sep, 1)
        unsigned_integer = integer_part.lstrip("+-")
        groups = unsigned_integer.split(thousands_sep)
        if (
            decimal_part.isdigit()
            and 1 <= len(groups[0]) <= 3
            and all(len(group) == 3 and group.isdigit() for group in groups[1:])
        ):
            sign = "-" if integer_part.startswith("-") else "+" if integer_part.startswith("+") else ""
            _add(f"{sign}{''.join(groups)}.{decimal_part}")
        return candidates

    separator = "." if dots else "," if commas else None
    if separator is None:
        if re.fullmatch(_SIGNED_DIGITS, text):
            _add(text)
        return candidates

    parts = text.lstrip("+-").split(separator)
    sign = "-" if text.startswith("-") else "+" if text.startswith("+") else ""
    # Decimal interpretation is valid only with one separator.
    if len(parts) == 2 and all(part.isdigit() for part in parts):
        _add(f"{sign}{parts[0]}.{parts[1]}")
    # Grouped-thousands interpretation supports one or many groups.
    if 1 <= len(parts[0]) <= 3 and all(
        len(group) == 3 and group.isdigit() for group in parts[1:]
    ):
        _add(f"{sign}{''.join(parts)}")
    return candidates


def _date_from_quote(quote: str) -> date | None:
    matches = list(_DATE_PATTERN.finditer(quote))
    if len(matches) != 1:
        return None
    match = matches[0]
    try:
        if match.group("iso"):
            year, month, day = map(int, match.group("iso").split("-"))
        elif match.group("numeric"):
            day, month, year = map(int, re.split(r"[/-]", match.group("numeric")))
        else:
            day, month, year = map(int, re.findall(r"\d+", match.group("words")))
        return date(year, month, day)
    except (TypeError, ValueError):
        return None


def document_date(text: str) -> date | None:
    """The ONE date written in ``text`` in a document format the platform reads (ISO,
    ``dd/mm/yyyy`` / ``dd-mm-yyyy`` — Vietnamese day-first — or ``ngày d tháng m năm y``);
    ``None`` when there is none, more than one, or it is not a calendar date."""
    return _date_from_quote(text) if isinstance(text, str) else None


#: A time of day as documents and phone screens write it: ``14:35``, ``14:35:20``, ``14h35``,
#: ``02:35 PM`` / ``02:35 CH`` (Vietnamese ``SA``/``CH`` = AM/PM). Never inside a longer
#: number or another time.
_TIME_PATTERN = re.compile(
    r"(?<![\d:])(?P<h>\d{1,2})\s*[:hH]\s*(?P<m>[0-5]\d)(?::(?P<s>[0-5]\d))?(?![\d:])"
    r"(?:\s*(?P<ap>AM|PM|SA|CH)(?!\w))?", re.IGNORECASE)
#: ``2026-10-05T14:35``: split the ISO ``T`` so the date and the time read as two tokens.
_ISO_T = re.compile(r"(?<=\d)T(?=\d)")
_ZONE_SUFFIX = re.compile(r":\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)


def _times(text: str) -> list[tuple[time, bool]]:
    """Every valid ``(time of day, written with seconds)`` in ``text``."""
    out = []
    for match in _TIME_PATTERN.finditer(_ISO_T.sub(" ", text)):
        hour, ampm = int(match.group("h")), (match.group("ap") or "").upper()
        if ampm and 1 <= hour <= 12:  # ``14:35 CH``: already 24-hour, the marker adds nothing
            hour = hour % 12 + (12 if ampm in ("PM", "CH") else 0)
        try:
            out.append((time(hour, int(match.group("m")), int(match.group("s") or 0)),
                        match.group("s") is not None))
        except ValueError:
            continue
    return out


def datetime_parts(text: Any) -> tuple[date | None, time | None, bool] | None:
    """``(date, time of day, time written with seconds)`` that ``text`` writes — at most ONE
    :func:`document_date` and at most ONE time of day, in either order (two OCR lines
    joined) or ISO (``2026-10-05T14:35[:20]``); a part not written is ``None``. ``None`` when
    neither is written, either is written twice, a date is not a calendar day, or the text
    carries a time zone (a document writes local time)."""
    if not isinstance(text, str) or _ZONE_SUFFIX.search(text.strip()):
        return None
    plain = _ISO_T.sub(" ", text.strip())
    dates, times = len(_DATE_PATTERN.findall(plain)), _times(plain)
    day = document_date(plain)
    if dates > 1 or (dates and day is None) or len(times) > 1 or not (day or times):
        return None
    return day, (times[0][0] if times else None), bool(times) and times[0][1]


def document_datetime(text: str) -> tuple[datetime, bool] | None:
    """``(the ONE date-time written in text, written with seconds)`` or ``None``: a
    :func:`datetime_parts` with both a date and a time of day."""
    parts = datetime_parts(text)
    if parts is None or parts[0] is None or parts[1] is None:
        return None
    return datetime.combine(parts[0], parts[1]), parts[2]


def datetime_iso(text: Any) -> str | None:
    """The ISO form of a ``datetime`` value (ocr-core-quality R-6/T-13): date and time
    ``YYYY-MM-DDTHH:MM[:SS]`` or a time of day alone ``HH:MM[:SS]`` (a phone screen often
    shows only the time); ``None`` for a date alone or anything else. Seconds only when
    written."""
    parts = datetime_parts(text)
    if parts is None or parts[1] is None:
        return None
    clock = parts[1].isoformat(timespec="seconds" if parts[2] else "minutes")
    return f"{parts[0].isoformat()}T{clock}" if parts[0] else clock


def _datetime_relation(quote: str, value: Any) -> bool:
    """Every part the value carries is in ``quote``: its date as the quote's ONE date (when
    the value has a date) and its time of day (to the second when the value has seconds,
    else to the minute). A date alone is not a ``datetime`` value."""
    parts = datetime_parts(value) if datetime_iso(value) is not None else None
    if parts is None:
        return False
    day, want, has_seconds = parts
    if day is not None and document_date(_ISO_T.sub(" ", quote)) != day:
        return False
    return any((t if has_seconds else t.replace(second=0)) == want for t, _s in _times(quote))


def _type_relation(quote: str, value: Any, field_type: str) -> bool:
    if field_type == "string":
        return (
            isinstance(value, str)
            and bool(_normalize_whitespace(value))
            and _normalize_whitespace(value).casefold()
            in _normalize_whitespace(quote).casefold()
        )
    if field_type == "code":
        return _code_match(quote, value) is not None
    if field_type in {"number", "integer"}:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        try:
            expected = Decimal(str(value))
        except InvalidOperation:
            return False
        candidates = {
            candidate
            for match in _EXTRACTION_NUMBER_PATTERN.finditer(quote)
            for candidate in _decimal_candidates(match.group(0))
        }
        if field_type == "integer":
            candidates = {candidate for candidate in candidates if candidate == candidate.to_integral_value()}
        return expected in candidates
    if field_type == "boolean":
        if not isinstance(value, bool):
            return False
        literals = [match.group(1).casefold() for match in _BOOLEAN_LITERAL_PATTERN.finditer(quote)]
        return len(literals) == 1 and literals[0] in (
            _TRUE_LITERALS if value else _FALSE_LITERALS
        )
    if field_type == "date":
        if not isinstance(value, str):
            return False
        try:
            expected_date = date.fromisoformat(value)
        except ValueError:
            return False
        return _date_from_quote(quote) == expected_date
    if field_type == "datetime":
        return _datetime_relation(quote, value)
    return False


def verify_span(source_text: str, value: Any, source_span: Any, field_type: str) -> dict[str, str]:
    """Ground a model-proposed quote without trusting model-generated offsets."""
    quote = source_span.get("quote") if isinstance(source_span, dict) else None
    if not isinstance(quote, str) or not quote.strip():
        return {"status": "unverified", "reason": "quote không hợp lệ"}
    if _normalize_whitespace(quote) not in _normalize_whitespace(source_text):
        return {"status": "unverified", "reason": "quote không tồn tại trong tài liệu nguồn"}
    if not _type_relation(quote, value, field_type):
        return {"status": "unverified", "reason": f"quote không tương ứng giá trị kiểu {field_type}"}
    return {"status": "verified", "reason": ""}


def ground_value_in_source(source_text: str, value: Any, field_type: str) -> dict[str, str] | None:
    """Evidence span for ``value`` taken FROM THE SOURCE, or ``None`` (spec ams-w1 R-6).

    A short labelled value (``User: 39668``) is often returned without a usable quote.
    The platform does not trust the model here: it looks for ``value`` itself as a whole
    token in the source and, if present, quotes the source line that holds it. The result
    still goes through :func:`verify_span`. Only string/number/integer/code/datetime are
    recovered — booleans and dates have no unambiguous literal form. A ``datetime`` is
    looked for as its typed parts: one line, or two adjacent non-blank lines, holding its
    date and its time (ocr-core-quality R-6). A value absent from the source
    (or only inside a longer token, ``4211`` in ``42113``) returns ``None`` and stays demoted.
    """
    if not isinstance(source_text, str) or not source_text:
        return None
    if field_type == "datetime":
        lines = [line.strip() for line in source_text.splitlines() if line.strip()]
        # one line first (a time alone needs no second line), then two adjacent lines
        for quote in [*lines, *("\n".join(pair) for pair in zip(lines, lines[1:]))]:
            if not _datetime_relation(quote, value):
                continue  # cheap typed check first: verify_span re-normalises the whole source
            span = {"quote": quote}
            if verify_span(source_text, value, span, field_type)["status"] == "verified":
                return span
        return None
    if field_type == "code":
        # A code may be written across separators, even a line break (R-2b): the quote is
        # the source text the code occupies, still checked by verify_span below.
        found = _code_match(source_text, value)
        if found is None:
            return None
        span = {"quote": found.group(0).strip()}
        return span if verify_span(source_text, value, span, field_type)["status"] == "verified" \
            else None
    if field_type == "string":
        if not isinstance(value, str) or not value.strip():
            return None
        needle = _normalize_whitespace(value)
    elif field_type in {"number", "integer"}:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if isinstance(value, float) and not value.is_integer():
            needle = str(value)
        else:
            needle = str(int(value))
    else:
        return None
    token = re.compile(r"(?<![\w])" + re.escape(needle).replace(r"\ ", r"\s+") + r"(?![\w])",
                       re.IGNORECASE if field_type == "string" else 0)
    for line in source_text.splitlines():
        if token.search(line):
            span = {"quote": line.strip()}
            if verify_span(source_text, value, span, field_type)["status"] == "verified":
                return span
    return None


def cross_check_span(cross_text: Any, value: Any, field_type: str) -> dict[str, str] | None:
    """The span of ``cross_text`` (an INDEPENDENT read of the same document, e.g. its OCR
    text) that holds ``value`` after the type's normalisation, or ``None`` (spec
    document-image-read R-3, "đọc kép").

    The same checks as a quote, no second rule: :func:`ground_value_in_source` finds the
    value as a whole token (a ``code`` across separators and line breaks), then each line
    of ``cross_text`` is tried as a quote through :func:`verify_span` — so a number is
    compared as a number (``184,000 đ`` / ``184.000`` / ``184000``), a string without case
    and with whitespace collapsed, a date as one calendar date."""
    if not isinstance(cross_text, str) or not cross_text.strip() or value is None:
        return None
    span = ground_value_in_source(cross_text, value, field_type)
    if span is not None:
        return span
    for line in cross_text.splitlines():
        if not line.strip():
            continue
        span = {"quote": line.strip()}
        if verify_span(cross_text, value, span, field_type)["status"] == "verified":
            return span
    return None


def _collect_fact_values(fact_pack: dict[str, Any]) -> set[str]:
    """Flatten fact_pack into a set of string values for matching."""
    values: set[str] = set()

    def _add(v: Any) -> None:
        if isinstance(v, (int, float)):
            values.add(str(int(v)) if v == int(v) else str(v))
        elif isinstance(v, str):
            values.add(v)

    def _walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)
        else:
            _add(obj)

    _walk(fact_pack)
    return values


def verify_against_fact_pack(claims: list[Claim], fact_pack: dict[str, Any]) -> ClaimVerificationResult:
    """Verify each claim against fact_pack values. Returns grounding result."""
    fact_values = _collect_fact_values(fact_pack)
    # Also add normalized versions
    normalized_facts: set[str] = set()
    for fv in fact_values:
        normalized_facts.add(fv)
        normalized_facts.add(_normalize_number(fv))

    grounded = 0
    ungrounded: list[Claim] = []

    for claim in claims:
        val = claim.value
        # Normalize the claim value
        norm_val = _normalize_number(val.rstrip("%"))
        # Check if value or its normalized form exists in facts
        if val in normalized_facts or norm_val in normalized_facts or val.rstrip("%") in normalized_facts:
            grounded += 1
        else:
            ungrounded.append(claim)

    return ClaimVerificationResult(
        total_claims=len(claims),
        grounded_count=grounded,
        ungrounded=ungrounded,
    )
