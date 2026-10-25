"""Generic relative-date resolver for scheduled / automatic runs.

A scheduled workflow (cron) or a record-replay job often needs a date that is
*relative to the run time* — e.g. "download yesterday's file" (``from_Date = D-1``)
or "last month's reporting period". A schedule stores its inputs ONCE in
``workflow_schedules.default_inputs``; if that held a literal date, every firing
would replay the same frozen date. This module lets a date input hold a small,
self-describing **relative descriptor** that each firing resolves against the
firing time in the schedule's timezone.

Descriptor shape (SELF-CONTAINED — carries its own ``format``)::

    {"relative": "D-2", "format": "dd/MM/yyyy"}

Why self-contained: the run form's declared date inputs (and their ``format``)
are enriched on READ in ``get_workflow`` (``correct_recording_fetch_inputs`` /
``enrich_inputs_with_recording_params``) and are NOT persisted in
``definition_json``. At cron-fire time ``create_scheduled_run`` only has the
stored definition, so the resolver must not depend on a declared-input list —
it keys off "the value IS a relative descriptor" and reads the format from the
descriptor itself.

Grammar::

    <UNIT><SIGN><N>[":"<ANCHOR>]

    UNIT   D | W | M | Y            day, week, month, year
    SIGN+N -2, -7, +1, 0           calendar offset (negative = past)
    ANCHOR SOM|EOM|SOY|EOY|SOW|EOW start/end of month | year | week (optional)

A **period** (month) format — ``yyyy-MM`` / ``MM/yyyy`` (:data:`PERIOD_FORMATS`, S2c) —
renders the month of the resolved date, so ``{"relative": "M-1", "format": "yyyy-MM"}``
is "last month's period" (``2026-06``); month arithmetic is the ``M`` unit above
(calendar months, ``relativedelta``).

Examples (today = 2026-07-09)::

    D            -> 2026-07-09   (today)
    D-1          -> 2026-07-08   (yesterday)
    D-2          -> 2026-07-07
    W-1          -> 2026-07-02   (7 days ago)
    M-1:SOM      -> 2026-06-01   (start of last month)
    M-1:EOM      -> 2026-06-30   (end of last month)
    Y-1:SOY      -> 2025-01-01   (start of last year)

Calendar-based only — no business-day or holiday skipping (owner decision
2026-07-09). Timezone-correct: the caller passes ``now`` already localized to
the schedule timezone (never the server's UTC clock).
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any

from dateutil.relativedelta import relativedelta

logger = logging.getLogger("agentos.relative_date")

# ── Grammar ──────────────────────────────────────────────────────────────────
#: ``<UNIT><±N>[:ANCHOR]`` — unit D/W/M/Y, a signed integer offset, optional anchor.
_TOKEN_RE = re.compile(r"^([DWMY])([+-]?\d+)?(?::(SOM|EOM|SOY|EOY|SOW|EOW))?$")

_UNIT_KW = {"D": "days", "W": "weeks", "M": "months", "Y": "years"}

# ── Output format whitelist (F6 — never pass an arbitrary string to a formatter) ─
#: Allowed format vocab. Values map date components deterministically (no locale,
#: no platform-specific ``%-d``). An unknown format falls back to ISO with a warning.
_ALLOWED_FORMATS = frozenset({
    "dd/MM/yyyy", "dd-MM-yyyy", "dd.MM.yyyy",
    "yyyy-MM-dd", "yyyy/MM/dd",
    "MM/dd/yyyy", "M/d/yyyy", "d/M/yyyy",
})

#: Period (month) formats: a monthly schedule's "previous period" input (S2c). Kept apart
#: from :data:`_ALLOWED_FORMATS` — a recorded ``date`` parameter types a DAY into a page
#: (``recording_param_checks`` / FE ``paramRules.DATE_FORMATS`` mirror that set only).
PERIOD_FORMATS = frozenset({"yyyy-MM", "MM/yyyy"})

_ISO = "yyyy-MM-dd"


def is_known_format(fmt: str | None) -> bool:
    """``fmt`` is a format :func:`render_date` renders as asked (not the ISO fallback)."""
    return bool(fmt) and (fmt in _ALLOWED_FORMATS or fmt in PERIOD_FORMATS)


def is_relative_descriptor(value: Any) -> bool:
    """True when ``value`` is a relative-date descriptor ``{"relative": "<token>"}``.

    Key-agnostic detection: the resolver treats ANY input whose value is such a
    descriptor as a relative date, regardless of the input's declared name/type
    (which is not available at dispatch time)."""
    return (
        isinstance(value, dict)
        and isinstance(value.get("relative"), str)
        and bool(value["relative"].strip())
    )


def _apply_anchor(d: date, anchor: str) -> date:
    """Snap ``d`` to the start/end of its month / year / week.

    Week anchors use a Monday-start week (ISO / Vietnamese convention):
    ``SOW`` = Monday of ``d``'s week, ``EOW`` = the following Sunday. Month/year
    end anchors rely on relativedelta's clamping (``day=31`` → the real last day)."""
    if anchor == "SOM":
        return d + relativedelta(day=1)
    if anchor == "EOM":
        return d + relativedelta(day=31)  # relativedelta clamps to the last real day
    if anchor == "SOY":
        return d + relativedelta(month=1, day=1)
    if anchor == "EOY":
        return d + relativedelta(month=12, day=31)
    if anchor == "SOW":
        return d - relativedelta(days=d.weekday())          # Monday
    if anchor == "EOW":
        return d - relativedelta(days=d.weekday()) + relativedelta(days=6)  # Sunday
    # _TOKEN_RE only matches known anchors, so this is unreachable; fail loud if not.
    raise ValueError(f"unknown date anchor: {anchor!r}")


def resolve_relative(token: str, now: date | datetime) -> date:
    """Resolve a relative-date ``token`` against ``now`` → a concrete ``date``.

    ``now`` may be a ``date`` or a (timezone-aware) ``datetime``; only the date
    component is used. Raises ``ValueError`` on a malformed token (fail-loud — a
    bad schedule surfaces at fire time rather than silently fetching the wrong day).
    """
    if not isinstance(token, str):
        raise ValueError(f"relative token must be a string, got {type(token).__name__}")
    m = _TOKEN_RE.match(token.strip())
    if not m:
        raise ValueError(
            f"invalid relative-date token {token!r} "
            "(expected <D|W|M|Y><±N>[:SOM|EOM|SOY|EOY|SOW|EOW], e.g. 'D-1', 'M-1:EOM')"
        )
    unit, num_s, anchor = m.group(1), m.group(2), m.group(3)
    base = now.date() if isinstance(now, datetime) else now
    d = base + relativedelta(**{_UNIT_KW[unit]: int(num_s) if num_s else 0})
    if anchor:
        d = _apply_anchor(d, anchor)
    return d


def render_date(d: date, fmt: str | None) -> str:
    """Render ``d`` to a string in ``fmt`` (whitelisted vocab) — the format the
    target portal expects, captured at record time. An empty/unknown ``fmt`` falls
    back to ISO ``yyyy-MM-dd`` (a warning is logged for an unknown one). Component
    substitution is manual (no ``strftime``) so it is locale- and platform-stable
    and never interprets an attacker-controlled format string."""
    use = fmt if is_known_format(fmt) else _ISO
    if fmt and use != fmt:
        logger.warning("relative-date: unknown format %r, falling back to ISO", fmt)
    # Longest tokens first so 'yyyy'/'MM'/'dd' are consumed before 'M'/'d'. The
    # replacements only ever inject digits, so no later token can re-match them.
    return (
        use.replace("yyyy", f"{d.year:04d}")
        .replace("MM", f"{d.month:02d}")
        .replace("dd", f"{d.day:02d}")
        .replace("M", str(d.month))
        .replace("d", str(d.day))
    )


def resolve_descriptor(descriptor: dict, now: date | datetime) -> str:
    """Resolve one ``{"relative","format"}`` descriptor → a formatted date string."""
    d = resolve_relative(descriptor["relative"], now)
    return render_date(d, descriptor.get("format"))


def resolve_run_inputs(inputs: dict[str, Any], now: date | datetime) -> dict[str, Any]:
    """Return a NEW inputs dict with every relative-date descriptor resolved to a
    concrete formatted string, against ``now``.

    Non-descriptor values (literal dates, strings, session maps, ``chain`` …) pass
    through untouched — so a legacy schedule holding literal dates, and every
    non-date input, are unaffected (backward-compatible). Never mutates ``inputs``.
    A malformed descriptor raises ``ValueError`` (fail-loud)."""
    out: dict[str, Any] = {}
    for key, value in inputs.items():
        if is_relative_descriptor(value):
            out[key] = resolve_descriptor(value, now)
        else:
            out[key] = value
    return out


__all__ = [
    "PERIOD_FORMATS",
    "is_known_format",
    "is_relative_descriptor",
    "resolve_relative",
    "render_date",
    "resolve_descriptor",
    "resolve_run_inputs",
]
