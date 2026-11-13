"""Generic date-range validation for run / test-run inputs.

Why this exists
---------------
A recording-fetch worker replays a taught browser recording, substituting the run's
``{{runtime.from_Date}}`` / ``{{runtime.to_Date}}`` (or ``date_from``/``date_to``,
``tu_ngay``/``den_ngay`` …) into the portal's date pickers. Portals hard-constrain
the "to" picker to dates >= "from"; when an invalid range (from > to) is injected via
``page.fill()`` (which bypasses the widget's own guard), the value never commits and the
replay HANGS at the export/download step until timeout, then fails with the opaque
"downloaded no file" error — with nothing pointing at the real cause (an inverted range).

This module is the fail-loud guard: it detects date-range pairs by NAME (generic — no
per-use-case hardcode), parses each side robustly across the formats the system emits,
and flags only a STRICT ``from > to`` violation (``from == to`` — a single-day range — is
allowed). It is FAIL-OPEN on anything it cannot confidently parse/pair, so it never blocks
a legitimate run over an unrecognized value.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any

logger = logging.getLogger(__name__)

# Date string formats the platform emits/accepts. Vietnamese portals use dd/mm/yyyy;
# recording/mission params and native <input type=date> use ISO yyyy-mm-dd. Ordered
# by precedence — the first that parses wins. Both sides of a pair are parsed with the
# SAME ordered list, so a pair is compared consistently.
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d")

# Tokens (matched on word boundaries — see `_tokenize`) that mark the START vs END of a
# range. Kept small + intentional; a token only pairs when the REMAINING tokens (the
# "base", e.g. "date"/"ngay") match between a start-key and an end-key.
_FROM_MARKERS = frozenset({"from", "start", "begin", "tu", "dau"})
_TO_MARKERS = frozenset({"to", "end", "den", "cuoi"})


class DateRangeError(ValueError):
    """A run input carries a date range whose start is after its end (from > to)."""


def parse_date(value: Any) -> date | None:
    """Parse a date string across the platform's known formats.

    Returns a ``date`` on success, or ``None`` for a non-string / empty / unrecognized
    value (the caller treats ``None`` as "cannot compare" and fails open)."""
    if not isinstance(value, str):
        return None
    v = value.strip()
    if not v:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    return None


def _tokenize(key: str) -> list[str]:
    """Split a field name into lowercase word tokens, across ``_``/``-``/space AND
    camelCase boundaries. ``from_Date`` → [from, date]; ``dateFrom`` → [date, from];
    ``tu_ngay`` → [tu, ngay]."""
    # Insert a boundary at lower→Upper camelCase transitions, then split on non-alnum.
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", key)
    return [t for t in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if t]


def _classify(key: str) -> tuple[str, str] | None:
    """Classify a field name as a range endpoint.

    Returns ``(role, base)`` where ``role`` is ``"from"`` or ``"to"`` and ``base`` is the
    remaining tokens joined (the pairing key, e.g. ``"date"`` / ``"ngay"``). Returns
    ``None`` when the name carries no single unambiguous range marker."""
    tokens = _tokenize(key)
    from_hits = [t for t in tokens if t in _FROM_MARKERS]
    to_hits = [t for t in tokens if t in _TO_MARKERS]
    # Ambiguous (both a start AND an end marker, or a repeated marker) → don't classify.
    if len(from_hits) + len(to_hits) != 1:
        return None
    role = "from" if from_hits else "to"
    marker = (from_hits or to_hits)[0]
    base = "".join(t for t in tokens if t != marker)
    return role, base


def find_date_range_pairs(keys: list[str]) -> list[tuple[str, str]]:
    """Return unambiguous start/end parameter pairs, preserving declaration order."""
    buckets: dict[str, dict[str, list[str]]] = {}
    for key in keys:
        if not isinstance(key, str):
            continue
        classified = _classify(key)
        if classified is None:
            continue
        role, base = classified
        buckets.setdefault(base, {"from": [], "to": []})[role].append(key)
    return [
        (sides["from"][0], sides["to"][0])
        for sides in buckets.values()
        if len(sides["from"]) == 1 and len(sides["to"]) == 1
    ]


def find_date_range_violations(inputs: dict[str, Any]) -> list[dict[str, str]]:
    """Detect inverted date ranges (from > to) among run inputs, generically by name.

    Groups inputs into (from, to) pairs sharing the same base token (``date_from`` ↔
    ``date_to``, ``from_Date`` ↔ ``to_Date``, ``tu_ngay`` ↔ ``den_ngay``), parses both
    sides, and reports each pair whose start is STRICTLY after its end. Fail-open: a pair
    is skipped when either side is missing, empty, or unparseable — so a legitimate run is
    never blocked over a value this guard doesn't understand.

    Returns a list of ``{from_key, to_key, from_value, to_value}`` violation records
    (empty when the inputs are valid or carry no recognizable range)."""
    if not isinstance(inputs, dict) or not inputs:
        return []
    # Bucket keys by pairing base → {"from": [(key, date)], "to": [(key, date)]}.
    buckets: dict[str, dict[str, list[tuple[str, date]]]] = {}
    for key, raw in inputs.items():
        if not isinstance(key, str):
            continue
        cls = _classify(key)
        if cls is None:
            continue
        role, base = cls
        parsed = parse_date(raw)
        if parsed is None:
            continue  # fail-open: unparseable / empty side is not comparable
        buckets.setdefault(base, {"from": [], "to": []})[role].append((key, parsed))

    violations: list[dict[str, str]] = []
    for base, sides in buckets.items():
        for from_key, from_dt in sides["from"]:
            for to_key, to_dt in sides["to"]:
                # STRICT: only from > to is invalid; from == to (single day) is allowed.
                if from_dt > to_dt:
                    violations.append({
                        "from_key": from_key,
                        "to_key": to_key,
                        "from_value": from_dt.isoformat(),
                        "to_value": to_dt.isoformat(),
                    })
    return violations


def assert_valid_date_ranges(inputs: dict[str, Any]) -> None:
    """Raise :class:`DateRangeError` if any run input is an inverted date range.

    The message names the offending fields + values so the caller can surface an
    actionable error (and the API can map it to a 422). No-op when inputs are valid."""
    violations = find_date_range_violations(inputs)
    if not violations:
        return
    v = violations[0]
    logger.info(
        "date-range validation rejected inputs: from_key=%s to_key=%s from=%s to=%s "
        "(total_violations=%d)",
        v["from_key"], v["to_key"], v["from_value"], v["to_value"], len(violations),
    )
    raise DateRangeError(
        f"Ngày bắt đầu ({v['from_key']} = {v['from_value']}) không được lớn hơn "
        f"ngày kết thúc ({v['to_key']} = {v['to_value']})."
    )
