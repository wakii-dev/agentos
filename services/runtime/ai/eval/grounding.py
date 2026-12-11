"""Atomic-claim extraction and fact-pack grounding verification (FinGround-style)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from .grounding_datetime import (  # noqa: F401 — the one grounding API re-exports them
    _DATE_PATTERN,
    _date_from_quote,
    _datetime_relation,
    datetime_iso,
    datetime_parts,
    document_date,
    document_datetime,
)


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


#: #2835 — Vietnamese number WORDS a policy writes instead of a digit ("cộng thêm
#: một ngày"). Deliberately absent: "năm" (also "year": "5 năm", "mỗi năm") and
#: "tư" (also "private"/"fourth") — an ambiguous word is never read as a figure.
_WORD_NUMBERS: dict[str, int] = {
    "một": 1, "hai": 2, "ba": 3, "bốn": 4, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
    "mười": 10,
}
#: Words after "một"/… that make it a determiner, not a count ("một số", "một vài").
_WORD_NUMBER_NOT_COUNT = frozenset({"số", "vài", "cách", "trong", "khi", "lúc", "phần",
                                    "chút", "mình", "người"})
_WORD_NUMBER_PATTERN = re.compile(
    r"(?<![\w])(" + "|".join(_WORD_NUMBERS) + r")\s+(\w+)", re.IGNORECASE | re.UNICODE)


def word_number_claims(text: str) -> list[Claim]:
    """Number WORDS followed by a counted noun, as numeric claims ("một ngày" ⇒ 1).

    Separate from :func:`extract_atomic_claims` on purpose (#2835): that extractor
    decides what an ANSWER must ground, and widening it would turn every "một" in
    prose into a figure the verifier demands a source for. This one is read only
    where code must check that a quoted span states a given operand value.
    """
    claims: list[Claim] = []
    for m in _WORD_NUMBER_PATTERN.finditer(text or ""):
        if m.group(2).lower() in _WORD_NUMBER_NOT_COUNT:
            continue
        claims.append(Claim(kind="numeric", value=str(_WORD_NUMBERS[m.group(1).lower()]),
                            span=(m.start(1), m.end(1))))
    return claims


#: A figure right after one of these is a document-structure index ("Điều 5",
#: "Khoản 2"), not a quantity.
_STRUCTURE_INDEX = re.compile(r"(?:điều|khoản|mục|chương|phụ lục)\s*$", re.IGNORECASE)
#: A digit run joined to another by one of these is a FRAGMENT of a larger token —
#: the "5" of "1,5", the "07" of "01/07/2026", the "30" of "8:30" — never a figure
#: of its own. (Grouped thousands "1.000.000" are one match, so they are whole.)
_GLUE_BEFORE = re.compile(r"\d[.,/:]$")
_GLUE_AFTER = re.compile(r"[.,/:]\d")


def _is_fragment(text: str, start: int, end: int) -> bool:
    return bool(_GLUE_BEFORE.search(text[max(0, start - 2):start])
                or _GLUE_AFTER.match(text[end:end + 2]))


def numeric_claim_occurrences(text: str) -> list[Claim]:
    """EVERY numeric occurrence in ``text`` (same patterns as
    :func:`extract_atomic_claims`, plus :func:`word_number_claims`), in order.

    :func:`extract_atomic_claims` keeps one claim per VALUE, which is right for
    "which figures does an answer state" but loses the second "5" in "Điều 5 …
    mỗi 5 năm". #2835 needs each occurrence with its own position, to cut the span a
    ``kb_calc`` operand quotes. Document-structure indexes ("Điều 5") are skipped, and
    so is a FRAGMENT of a decimal / date / time ("1,5" must never yield 1 or 5): an
    operand is a figure the text states whole, or it is not offered (fail-closed).
    """
    text = text or ""
    claims = [Claim(kind="numeric", value=m.group("num"), span=(m.start(), m.end()))
              for m in _NUM_PATTERN.finditer(text)
              if not _is_fragment(text, m.start("num"), m.end("num"))]
    claims += [Claim(kind="numeric", value=m.group(1) + "%", span=(m.start(), m.end()))
               for m in _PERCENT_PATTERN.finditer(text)
               if not _is_fragment(text, m.start(1), m.end(1))]
    claims += word_number_claims(text)
    keep = [c for c in claims if not _STRUCTURE_INDEX.search(text[:c.span[0]])]
    return sorted(keep, key=lambda c: c.span)


#: #2867 — the unit of a pure number (a percent, a count of times).
UNIT_COUNT = ""
#: The ONE closed vocabulary of units a figure may carry (folded: every spelling of
#: the currency is one unit). A word NOT listed here is no unit — "ở bậc 1 khi vào"
#: does not measure in "khi" — so the reader answers "unknown", never a guess.
_UNITS: dict[str, str] = {
    "ngày": "ngày", "tuần": "tuần", "tháng": "tháng", "năm": "năm", "giờ": "giờ",
    "đ": "đ", "đồng": "đ", "vnd": "đ", "vnđ": "đ",
    "%": UNIT_COUNT, "phần trăm": UNIT_COUNT, "lần": UNIT_COUNT,
}
#: The unit right after a figure; a parenthetical in between is skipped
#: ("12 (mười hai) ngày").
_UNIT_AFTER = re.compile(r"\s*(?:\([^)]*\)\s*)?(phần\s+trăm|[^\W\d_]+)",
                         re.IGNORECASE | re.UNICODE)
_LEADING_DIGITS = re.compile(r"\d[\d.]*(?<!\.)")
#: "… đồng mỗi ngày", "… đồng một ngày", "… đồng trên giờ", "… giờ/ngày": the unit
#: is a RATE, written ``<unit>/<per>`` (``đ/ngày``), so rate × days is an amount.
_UNIT_PER = re.compile(r"(?:\s*/\s*|\s+(?:mỗi|một|trên)\s+)([^\W\d_]+)",
                       re.IGNORECASE | re.UNICODE)


def claim_unit(text: str, claim: Claim) -> str | None:
    """The unit ``text`` writes for one :func:`numeric_claim_occurrences` claim:
    a :data:`_UNITS` value, a rate ``<unit>/<per>`` of two of them, or ``None``
    when no listed unit follows the figure."""
    if str(claim.value).endswith("%"):
        return UNIT_COUNT
    # A digit claim may already span a glued currency mark ("30.000đ" — and the "đ"
    # of "30 được"), so the unit is read from the end of the DIGITS, whole word.
    digits = _LEADING_DIGITS.match(text, claim.span[0])
    found = _UNIT_AFTER.match(text, digits.end() if digits else claim.span[1])
    unit = _UNITS.get(" ".join(found.group(1).lower().split())) if found else None
    per = _UNIT_PER.match(text, found.end()) if unit else None
    per_unit = _UNITS.get(per.group(1).lower()) if per else None
    return f"{unit}/{per_unit}" if per_unit else unit


def _normalize_number(val: str) -> str:
    """Normalize Vietnamese-format number: 1.500.000 -> 1500000."""
    # Remove dots used as thousands separator
    if re.match(r"^\d{1,3}(\.\d{3})+$", val):
        return val.replace(".", "")
    return val


_WS_PATTERN = re.compile(r"\s+", re.UNICODE)
_CURRENCY_SUFFIX = re.compile(r"\s*(?:đ|đồng|vnd)\s*$", re.IGNORECASE)
_SIGNED_DIGITS = r"[+-]?\d+"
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


#: ₫ (U+20AB) is written đ (U+0111) by another read of the same image (#3089): one glyph.
_DONG_SIGN = str.maketrans("\u20ab", "\u0111")


def _fold_string(value: str) -> str:
    return _normalize_whitespace(value).casefold().translate(_DONG_SIGN)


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


def _type_relation(quote: str, value: Any, field_type: str) -> bool:
    if field_type == "string":
        needle = _fold_string(value) if isinstance(value, str) else ""
        return bool(needle) and needle in _fold_string(quote)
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
