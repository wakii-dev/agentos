"""Field VALUES of a chat form card, computed by CODE (Golden-2 plan §2.4) — PURE.

Split out of ``chat_cards.py`` (size budget): a Vietnamese date expression, a relative
date default and a definition type become a renderable, schema-valid field value here;
the model never fills a date. ``chat_cards`` re-exports :func:`derive_date`. Also the text of
a confirm-row value (:func:`row_value_text`, :func:`auto_filled_suffix`), re-exported the same way.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Mapping

from ..relative_date import resolve_relative
from .chat_card_schema import FIELD_TYPES

#: Vietnamese weekday words → ISO weekday (Mon=1 … Sun=7). "thứ hai" is Monday,
#: so "thứ 3" (Tuesday) is ISO 2 — that off-by-one is why this is a table.
_WEEKDAYS: dict[str, int] = {
    "2": 1, "hai": 1, "3": 2, "ba": 2, "4": 3, "tư": 3, "tu": 3, "bốn": 3,
    "5": 4, "năm": 4, "nam": 4, "6": 5, "sáu": 5, "sau": 5, "7": 6, "bảy": 6,
    "bay": 6,
}
_SUNDAY_WORDS = ("chủ nhật", "chu nhat", "cn")
_NEXT_WEEK_WORDS = ("tuần sau", "tuan sau", "tuần tới", "tuan toi", "tuần kế")
_WEEKDAY_RE = re.compile(r"th[ứu]\s*([2-7]|hai|ba|t[ưu]|b[ốo]n|n[ăa]m|s[áa]u|b[ảa]y)",
                         re.IGNORECASE)
_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY_RE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b")


def derive_date(text: str, *, today: date) -> date | None:
    """Resolve a Vietnamese date expression to a calendar date, or ``None``.

    Deterministic and tiny on purpose — the "computed by CODE" half of plan
    §2.4. Understood: an ISO date, ``d/m`` (optional year), "hôm nay" /
    "ngày mai" / "ngày mốt", "thứ N" (the next such weekday AFTER today) and
    "thứ N tuần sau|tuần tới" (that weekday in the FOLLOWING ISO week). Anything
    else returns ``None``: the field stays empty and the form asks, which is the
    degrade-to-resolvable direction (rules.md §0 invariant 4).

    ``today`` is passed in (the caller resolves the tenant timezone through
    ``services.api.config.tenant_timezone``) so one expression cannot mean two
    different days on two machines.
    """
    raw = str(text or "")
    lowered = raw.lower()
    iso = _ISO_RE.search(raw)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None
    dmy = _DMY_RE.search(raw)
    if dmy:
        day, month = int(dmy.group(1)), int(dmy.group(2))
        year_raw = dmy.group(3)
        year = today.year if year_raw is None else int(year_raw)
        if year < 100:
            year += 2000
        try:
            return date(year, month, day)
        except ValueError:
            return None
    if "hôm nay" in lowered or "hom nay" in lowered:
        return today
    if "ngày mai" in lowered or "ngay mai" in lowered or lowered.strip() == "mai":
        return today + timedelta(days=1)
    if "mốt" in lowered or "mot" in lowered.split():
        return today + timedelta(days=2)
    next_week = any(word in lowered for word in _NEXT_WEEK_WORDS)
    target = None
    if any(word in lowered for word in _SUNDAY_WORDS):
        target = 7
    else:
        match = _WEEKDAY_RE.search(lowered)
        if match:
            target = _WEEKDAYS.get(match.group(1).lower())
    if target is None:
        return today + timedelta(days=7) if next_week else None
    if next_week:
        monday_next = today - timedelta(days=today.isoweekday() - 1) + timedelta(days=7)
        return monday_next + timedelta(days=target - 1)
    ahead = (target - today.isoweekday()) % 7
    return today + timedelta(days=ahead or 7)


def _field_type(raw: Any) -> str:
    """Definition type → a renderable field type (degrade to text, never fail).

    A pack naming a type the client cannot draw must not break the whole turn:
    rendering it as text still lets the person supply the value (resolvable);
    refusing the turn is not.
    """
    name = str(raw or "text").strip().lower()
    aliases = {"string": "text", "str": "text", "float": "number",
               "int": "integer", "bool": "boolean", "select": "enum"}
    name = aliases.get(name, name)
    return name if name in FIELD_TYPES else "text"


def _coerce(value: Any, field_type: str) -> Any:
    if value is None:
        return "" if field_type not in ("integer", "number") else None
    if field_type in ("integer", "number"):
        try:
            return int(value) if field_type == "integer" else float(value)
        except (TypeError, ValueError):
            return None
    if field_type == "boolean":
        return bool(value)
    if field_type == "file":
        # The value is the uploaded file's object key (a string) once the client
        # has uploaded it, or empty before. Never a derived/default value.
        return str(value) if value else ""
    return value.isoformat() if isinstance(value, date) else str(value)  # date/datetime


def _default_of(spec: Mapping[str, Any], *, today: date) -> Any:
    """A relative-date default (``recording_params.workflow_inputs``) resolved by CODE to
    an ISO date; malformed ⇒ empty field the person fills (resolvable), never a guess."""
    default = spec.get("default")
    if not (isinstance(default, Mapping) and "relative" in default):
        return default
    try:
        return resolve_relative(str(default["relative"]), today).isoformat()
    except (TypeError, ValueError):
        return ""


#: ``plan.context_refs["slot_sources"]`` values that were read from the turn, not typed
#: into a form (spec capability-registry R-9 / T-11).
#: ``"link"`` = derived from a pasted link (``intent/slot_derive.SOURCE_LINK``, spec
#: access-request-chat-self-service R-4/R-5) — said as such, so the person checks it.
#: ``"slot"`` = derived from another input's value (``intent/slot_derive.SOURCE_SLOT``,
#: R-21) — the row names that input (``context_refs["slot_derived_from"]``).
AUTO_FILLED_SOURCES = ("text", "model", "link", "slot")
AUTO_FILLED_SUFFIX = " (em hiểu từ câu chat — anh chị kiểm lại)"
#: The suffix per source; a source without its own wording uses :data:`AUTO_FILLED_SUFFIX`.
AUTO_FILLED_SUFFIXES: dict[str, str] = {
    "link": " (em suy ra từ link — anh chị kiểm lại)",
    "slot": " (em suy ra từ ô khác — anh chị kiểm lại)",
}
#: ``"slot"`` suffix when the source input's label is known.
FROM_SLOT_SUFFIX = " (em suy ra từ «{label}» — anh chị kiểm lại)"


def auto_filled_suffix(source: str | None, from_label: str | None = None) -> str:
    """The confirm-row suffix of a value the platform filled itself, else ``""``.
    ``from_label`` = the label of the input a ``"slot"`` value was read from."""
    if source not in AUTO_FILLED_SOURCES:
        return ""
    if source == "slot" and from_label:
        return FROM_SLOT_SUFFIX.format(label=from_label)
    return AUTO_FILLED_SUFFIXES.get(str(source), AUTO_FILLED_SUFFIX)


def into_field(definition: Mapping[str, Any] | None, name: str) -> str:
    """The field an OBJECT input shows (``x-agentos-derive.into``, #2201), else ``""``."""
    for spec in ((definition or {}).get("inputs") or ()):
        if isinstance(spec, Mapping) and str(spec.get("name") or spec.get("key") or "") == name:
            raw = spec.get("x-agentos-derive")
            return str(raw.get("into") or "") if isinstance(raw, Mapping) else ""
    return ""


def row_value_text(value: Any, into: str = "") -> str:
    """A confirm-row value as a person reads it: a list (an ``array`` input, e.g. several order
    codes read from one sentence — intent/slots ``KIND_PATTERN_LIST``) is its items joined by
    ", ", never Python's ``['A', 'B']``. An object shows its ``into`` field (a derive ``into``
    input, ``{key: FADS-1}`` → ``FADS-1``, #2407); any other object reads ``a: 1, b: 2``;
    never a Python or JSON repr. Anything else is ``str(value)``."""
    if isinstance(value, (list, tuple)):
        parts = (row_value_text(v, into) for v in value if v is not None)
        return ", ".join(t for t in parts if t)
    if isinstance(value, Mapping):
        if into and value.get(into) not in (None, ""):
            return row_value_text(value[into])
        parts = ((str(k), row_value_text(v)) for k, v in value.items() if v is not None)
        return ", ".join(f"{k}: {t}" for k, t in parts if t)
    return str(value)
