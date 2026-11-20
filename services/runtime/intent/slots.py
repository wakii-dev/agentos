"""S4 slot filling — deterministic first, never a guess (spec capability-registry R-9, T-11).

Harness components: **Context** (a workflow input is grounded in the words of the turn)
and **Validation** (every value is checked against the target's own typed schema).

Order, for each REQUIRED-or-optional input the caller did not already supply:

1. **Deterministic** (:mod:`.slot_values`): a value is filled only when exactly ONE
   candidate of the slot's type is stated in the turn — a date (computed by code from
   the tenant's today), a ``YYYY-MM`` period, a code that ``re.fullmatch``-es the
   slot's ``pattern``, the one ``values``/``enum`` member named, one number, or one
   quoted text for a free string. Two candidates ⇒ the slot is AMBIGUOUS. A pair of
   date inputs is filled from an explicit ``từ A đến B`` range, in schema order.
   A "pattern list" slot (an ``array`` input whose ``items`` declare a ``pattern``, spec
   ams-inc-08-1-aegis AD-51) takes EVERY distinct token that ``re.fullmatch``-es that
   pattern, in order of appearance — never ambiguous by count. A value it takes is no
   longer a reading of any single-value slot (one stated value fills one slot; the list is
   the slot made for every value of that shape); a value two list slots read leaves both
   asked (ambiguous).
   A code named by the words right before it (``đơn 3128…``, ``giao dịch TXN-1``) belongs
   to the one slot whose label starts with those words (:mod:`.slot_cues`, #2076); a code
   the caller gave one input is no longer a reading of another.
2. **IR-7** (:mod:`.slot_model`, light tier, tenant switch ``intent.slot_model_fill``,
   default off): only for string / enum / number slots that step 1 left EMPTY (never an
   ambiguous one, never a date), and every value it returns is re-validated and must
   appear in the turn.
3. Whatever is still missing stays in ``plan.missing`` ⇒ the turn asks (form card) — and
   so does an AMBIGUOUS slot the turn states a value for (:attr:`SlotFill.ask`), required
   or not: a stated value is never dropped in silence (#2076).

Runs only AFTER the label is chosen (R-0 exception: this is not routing). Values from
the caller (form / clarify answer) always win and are never re-read from the text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any, Mapping, Sequence

from services.runtime.tools.mcp_options import OPTIONS_FROM_KEY

from . import slot_cues
from .slot_values import Candidates, extract, fold

KIND_DATE = "date"
KIND_PATTERN = "pattern"
KIND_ENUM = "enum"
KIND_NUMBER = "number"
KIND_TEXT = "text"  # a free string: only an explicitly quoted value
KIND_PATTERN_LIST = "pattern_list"  # an array whose items declare a pattern (AD-51)
KIND_NONE = "none"  # tables, arrays without item pattern, files, booleans …: asked, never read

SOURCE_CALLER = "caller"
SOURCE_TEXT = "text"
SOURCE_MODEL = "model"

_MONTH_FORMATS = ("month", "year-month", "yyyy-mm")

#: ``definition.inputs`` item flag ``handoff_only: true`` (spec
#: access-request-chat-self-service R-3): the input exists only so a dispatcher hand-off
#: can pass it (the generator's ``widen_contracts`` sets it). Chat never asks for it,
#: never reads it from a turn, never shows it on a form card ⇒ no slot. The ONE name —
#: the generator and ``workforce_seed.pack_checks`` import it from here.
HANDOFF_ONLY_KEY = "handoff_only"
#: Input / JSON-Schema property keyword: the sentence a person reads when a typed value
#: does not match the input's ``pattern`` (spec access-request-chat-self-service R-20/G1)
#: — data of the target, so no surface writes its own refusal per input.
PATTERN_REASON_KEY = "x-agentos-pattern-reason"
#: Input keyword (#2074): a chat surface asks this OPTIONAL input like a required one (its
#: plan counts it missing, the form marks it required) — the run door and a hand-off keep
#: it optional, so an automatic hand-off that lacks it still runs (the run says what is
#: missing). For a value a person can give in chat but a dispatcher may not have.
CHAT_REQUIRED_KEY = "x-agentos-chat-required"


def chat_required(item: Any) -> bool:
    """The input asks to be required on a chat surface (:data:`CHAT_REQUIRED_KEY`)."""
    return isinstance(item, Mapping) and item.get(CHAT_REQUIRED_KEY) is True


@dataclass(frozen=True)
class SlotSpec:
    """One typed input, read from the target's own contract."""

    name: str
    type: str = "string"
    required: bool = True
    pattern: str = ""
    choices: tuple[str, ...] = ()
    fmt: str = ""
    max_length: int | None = None
    description: str = ""
    #: ``x-agentos-options-from`` as declared (spec leave-request-aegis R-4): the choices
    #: come from a read tool at turn time (:mod:`.slot_options`), never from the text.
    options_from: Mapping[str, Any] | None = field(default=None, compare=False)
    #: Display label of each ``choices`` member (same order); ``()`` = the value is shown.
    labels: tuple[str, ...] = ()
    #: :data:`PATTERN_REASON_KEY` as declared ("" = the generic "chưa đúng định dạng").
    pattern_reason: str = field(default="", compare=False)
    #: ``items.pattern`` of an ``array`` input — each element's own shape (AD-51).
    item_pattern: str = ""

    @property
    def kind(self) -> str:
        t, f = self.type.lower(), self.fmt.lower()
        if t == "date" or f == "date":
            return KIND_DATE
        if self.choices:
            return KIND_ENUM
        if self.options_from is not None:
            return KIND_NONE  # its choices were not loaded: asked, never read nor taken
        if t == "array":
            return KIND_PATTERN_LIST if self.item_pattern else KIND_NONE
        if t in ("month",) or f in _MONTH_FORMATS:
            return KIND_PATTERN
        if t in ("integer", "number"):
            return KIND_NUMBER
        if t in ("string", "text", "str"):
            return KIND_PATTERN if self.pattern else KIND_TEXT
        return KIND_NONE

    @property
    def effective_pattern(self) -> str:
        if self.pattern:
            return self.pattern
        if self.type.lower() == "month" or self.fmt.lower() in _MONTH_FORMATS:
            return r"^[0-9]{4}-(0[1-9]|1[0-2])$"
        return ""

    def with_options(self, pairs: Sequence[tuple[str, str]]) -> "SlotSpec":
        """This slot with loaded ``(value, label)`` choices (an enum from now on)."""
        return replace(self, choices=tuple(v for v, _ in pairs),
                       labels=tuple(lbl for _, lbl in pairs))

    def choice_for(self, given: Any) -> str | None:
        """The VALUE a caller's answer names — a value as is, or a label (accent- and
        case-insensitive) — or ``None`` when it names no loaded choice."""
        text = str(given).strip()
        if text in self.choices:
            return text
        folded = fold(text)
        return next((c for c, lbl in zip(self.choices, self.labels)
                     if fold(lbl) == folded), None)


def _options_from(raw: Mapping[str, Any]) -> Mapping[str, Any] | None:
    value = raw.get(OPTIONS_FROM_KEY)
    return dict(value) if isinstance(value, Mapping) else None


def _item_pattern(raw: Mapping[str, Any]) -> str:
    items = raw.get("items")
    pattern = items.get("pattern") if isinstance(items, Mapping) else None
    return pattern if isinstance(pattern, str) else ""


def spec_from_input(item: Any) -> SlotSpec | None:
    """A workflow ``definition.inputs`` item (string or object) as a :class:`SlotSpec`;
    ``None`` = no slot (no name, or a :data:`HANDOFF_ONLY_KEY` input)."""
    if isinstance(item, str):
        return SlotSpec(name=item) if item.strip() else None
    if not isinstance(item, Mapping) or item.get(HANDOFF_ONLY_KEY) is True:
        return None
    name = str(item.get("name") or item.get("key") or "").strip()
    if not name:
        return None
    choices = item.get("values") or item.get("enum") or ()
    required = not (item.get("required") is False or item.get("optional") is True)
    max_length = item.get("max_length")
    return SlotSpec(
        name=name, type=str(item.get("type") or "string"), required=required,
        pattern=str(item.get("pattern") or ""),
        choices=tuple(str(c) for c in choices if isinstance(c, (str, int, float))),
        fmt=str(item.get("format") or ""),
        max_length=int(max_length) if isinstance(max_length, int) else None,
        description=str(item.get("label") or item.get("description") or ""),
        options_from=_options_from(item),
        pattern_reason=str(item.get(PATTERN_REASON_KEY) or ""), item_pattern=_item_pattern(item))


def spec_from_property(name: str, prop: Any, *, required: bool) -> SlotSpec:
    """A JSON-Schema property (tool / skill-type config) as a :class:`SlotSpec`."""
    prop = prop if isinstance(prop, Mapping) else {}
    kind = prop.get("type")
    kind = next((k for k in kind if k != "null"), "string") if isinstance(kind, list) else kind
    return SlotSpec(
        name=str(name), type=str(kind or "string"), required=required,
        pattern=str(prop.get("pattern") or ""),
        choices=tuple(str(c) for c in prop.get("enum") or () if c is not None),
        fmt=str(prop.get("format") or ""),
        max_length=prop.get("maxLength") if isinstance(prop.get("maxLength"), int) else None,
        description=str(prop.get("title") or prop.get("description") or ""),
        options_from=_options_from(prop),
        pattern_reason=str(prop.get(PATTERN_REASON_KEY) or ""), item_pattern=_item_pattern(prop))


@dataclass(frozen=True)
class SlotFill:
    """Result of slot filling. ``params`` feeds :func:`.plan.compile_plan`."""

    params: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    ambiguous: tuple[str, ...] = ()
    refused: tuple[str, ...] = ()
    #: Ambiguous slots whose readings include a value the person STATED (not only plain
    #: words a loose pattern accepts): asked even when optional (#2076, ``compile_plan``).
    ask: tuple[str, ...] = ()

    def context_refs(self) -> dict[str, Any]:
        refs: dict[str, Any] = {"slot_sources": dict(self.sources)}
        if self.ambiguous:
            refs["slot_ambiguous"] = list(self.ambiguous)
        if self.refused:
            refs["slot_refused"] = list(self.refused)
        return refs


def _pattern_ok(spec: SlotSpec, value: str) -> bool:
    if spec.max_length is not None and len(value) > spec.max_length:
        return False
    try:
        return re.fullmatch(spec.effective_pattern, value) is not None
    except re.error:
        return False


def item_ok(spec: SlotSpec, value: str) -> bool:
    """``value`` is one element a pattern-list slot takes (``items.pattern`` full match)."""
    try:
        return bool(spec.item_pattern) and re.fullmatch(spec.item_pattern, value) is not None
    except re.error:
        return False


def list_values(value: Any) -> list[str]:
    """A caller's value for a pattern-list slot as its elements: a list as is (each element
    as text), a text (a form box) split on commas, semicolons and white space; blanks and
    repeats dropped, order kept. Elements are NOT checked here (``item_ok`` is)."""
    raw = value if isinstance(value, (list, tuple)) else re.split(r"[\s,;]+", str(value))
    out: list[str] = []
    for item in raw:
        text = "" if item is None else str(item).strip()
        if text and text not in out:
            out.append(text)
    return out


def _mentions(folded: str, choice: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(fold(choice))}(?!\w)", folded) is not None


def candidate_values(spec: SlotSpec, found: Candidates) -> list[Any]:
    """Distinct values of ``spec``'s type the turn states (order of appearance)."""
    kind = spec.kind
    if kind == KIND_DATE:
        values: list[Any] = [f.value for f in found.dates]
    elif kind == KIND_PATTERN:
        raw = [f.value for f in (*found.months, *found.dates, *found.tokens, *found.quoted)]
        values = [v for v in raw if _pattern_ok(spec, str(v))]
    elif kind == KIND_PATTERN_LIST:
        raw = [f.value for f in (*found.tokens, *found.quoted)]
        values = [str(v) for v in raw if item_ok(spec, str(v))]
    elif kind == KIND_ENUM:  # named by its value or (loaded choices) by its label
        labels = spec.labels or ("",) * len(spec.choices)
        values = [c for c, lbl in zip(spec.choices, labels)
                  if _mentions(found.folded, c) or (lbl and _mentions(found.folded, lbl))]
    elif kind == KIND_NUMBER:
        values = [f.value for f in found.numbers]
    elif kind == KIND_TEXT:
        values = [f.value for f in found.quoted
                  if spec.max_length is None or len(str(f.value)) <= spec.max_length]
    else:
        values = []
    out: list[Any] = []
    for value in values:
        if value not in out:
            out.append(value)
    if out and _names_another_time(spec, found):
        out.append(VAGUE)  # one precise time + one vague time = two readings
    return out


#: Marker for "the turn also names a time that is not a value" (never filled).
VAGUE = object()


def _names_another_time(spec: SlotSpec, found: Candidates) -> bool:
    if spec.kind == KIND_DATE:
        return found.vague_dates > 0
    if spec.kind == KIND_PATTERN and _pattern_ok(spec, "2000-01"):  # a period slot
        return found.vague_months > 0
    return False


def _exclusive(picks: dict[str, list[Any]]) -> dict[str, list[Any]]:
    """One stated value fills at most one slot: a value that is the ONLY reading of
    exactly one slot belongs to that slot, so it is no longer a reading of the others
    (``đơn 3143…, ticket FADS-9202``: the ticket key fits only the ticket slot, so the
    order slot is left with the order code). Repeated until nothing changes. A value
    that is the only reading of two slots stays with both (ambiguous, asked)."""
    picks = {name: list(values) for name, values in picks.items()}
    changed = True
    while changed:
        changed = False
        sole: dict[Any, list[str]] = {}
        for name, values in picks.items():
            if len(values) == 1 and values[0] is not VAGUE:
                sole.setdefault(values[0], []).append(name)
        for value, owners in sole.items():
            if len(owners) != 1:
                continue
            for name, values in picks.items():
                if name != owners[0] and len(values) > 1 and value in values \
                        and VAGUE not in values:  # a vague time keeps the slot asked
                    values.remove(value)
                    changed = True
    return picks


def _fill_lists(specs: Sequence[SlotSpec], found: Candidates, params: dict[str, Any],
                sources: dict[str, str], ambiguous: list[str], *,
                given: Mapping[str, Any]) -> set[Any]:
    """Fill each pattern-list slot the caller did not give with every value it reads;
    returns every value of a list slot's shape in the turn (taken from the single-value
    slots — also when the caller gave the list). A value two list slots read leaves the
    open ones asked."""
    reads = {s.name: candidate_values(s, found) for s in specs}
    seen: dict[Any, int] = {}
    for values in reads.values():
        for value in values:
            seen[value] = seen.get(value, 0) + 1
    for name, values in reads.items():
        if name in given:
            continue
        if any(seen[v] > 1 for v in values):
            ambiguous.append(name)
        elif values:
            params[name], sources[name] = list(values), SOURCE_TEXT
    return set(seen)


def fill_deterministic(specs: Sequence[SlotSpec], text: str, *, today: date,
                       given: Mapping[str, Any] | None = None) -> SlotFill:
    """Step 1 (pure). ``given`` = caller values: kept as they are, never re-read."""
    given = {k: v for k, v in dict(given or {}).items() if v is not None}
    params = dict(given)
    for spec in specs:  # a list slot's caller value (a form box) as its elements
        if spec.kind == KIND_PATTERN_LIST and spec.name in params:
            params[spec.name] = list_values(params[spec.name])
            if not params[spec.name]:
                del params[spec.name]  # a blank box gives nothing (asked when required)
    sources = {k: SOURCE_CALLER for k in params}
    found = extract(text, today=today)
    open_specs = [s for s in specs if s.name not in given and s.kind != KIND_NONE]
    ambiguous: list[str] = []
    lists = [s for s in specs if s.kind == KIND_PATTERN_LIST]
    open_specs = [s for s in open_specs if s.kind != KIND_PATTERN_LIST]
    taken = _fill_lists(lists, found, params, sources, ambiguous, given=given)
    ask = [s.name for s in lists if s.name in ambiguous
           and slot_cues.stated(candidate_values(s, found))]
    # one stated code fills one slot: a code the caller gave one input is not another's
    codes = {v for k, v in given.items() if isinstance(v, str)
             and any(s.name == k and s.kind == KIND_PATTERN for s in specs)}

    dates = [s for s in open_specs if s.kind == KIND_DATE]
    if len(dates) == 2 and found.date_range is not None:
        for spec, value in zip(dates, found.date_range):
            params[spec.name], sources[spec.name] = value, SOURCE_TEXT
        open_specs = [s for s in open_specs if s not in dates]
    elif len(dates) > 1:
        ambiguous += [s.name for s in dates if candidate_values(s, found)]
        ask += [s.name for s in dates if candidate_values(s, found)]
        open_specs = [s for s in open_specs if s not in dates]

    readings = {s.name: [v for v in candidate_values(s, found) if v not in taken
                         and not (s.kind == KIND_PATTERN and v in codes)] for s in open_specs}
    readings, named = slot_cues.resolve([s for s in open_specs if s.kind == KIND_PATTERN],
                                        readings, found, vague=VAGUE)
    picks = _exclusive(readings)
    claimed: dict[Any, list[str]] = {}
    for name, values in picks.items():
        if len(values) == 1:
            claimed.setdefault(values[0], []).append(name)
    for spec in open_specs:
        values = picks[spec.name]
        if len(values) > 1 or (len(values) == 1 and len(claimed[values[0]]) > 1):
            ambiguous.append(spec.name)  # two readings, or one value two slots could take
            if spec.kind != KIND_PATTERN or slot_cues.stated(
                    values, named.get(spec.name, ()), vague=VAGUE):
                ask.append(spec.name)  # a stated value: asked, never dropped (#2076)
        elif len(values) == 1:
            params[spec.name], sources[spec.name] = values[0], SOURCE_TEXT
    return SlotFill(params, sources, tuple(ambiguous), ask=tuple(ask))


def tenant_today(tenant_id: str | None, *, now: datetime | None = None) -> date:
    """Today in the tenant's timezone (``config_tunables.tenant_timezone``)."""
    from zoneinfo import ZoneInfo

    from services.api.config_tunables import tenant_timezone

    tz = ZoneInfo(tenant_timezone(tenant_id))
    return (now.astimezone(tz) if now else datetime.now(tz)).date()


def fill(specs: Sequence[SlotSpec], text: str, *, tenant_id: str,
         given: Mapping[str, Any] | None = None, model_fill: bool = False,
         today: date | None = None, llm: Any = None, conn: Any = None,
         surface: str | None = None, turn_id: str | None = None) -> SlotFill:
    """Steps 1–2 (see module docstring). Never raises into the turn: a model fault is
    metered by :mod:`.slot_model` and the slot is simply asked. ``conn`` / ``surface`` /
    ``turn_id`` are the turn's guard context for the output guard on model values (R-4)."""
    from .metrics import INTENT_SLOT_FILL, count

    result = fill_deterministic(specs, text, today=today or tenant_today(tenant_id),
                                given=given)
    for source in result.sources.values():
        if source == SOURCE_TEXT:
            count(INTENT_SLOT_FILL, source=SOURCE_TEXT, outcome="filled")
    for _ in result.ambiguous:
        count(INTENT_SLOT_FILL, source=SOURCE_TEXT, outcome="ambiguous")
    if not model_fill:
        return result
    open_specs = [s for s in specs if s.name not in result.params
                  and s.name not in result.ambiguous
                  and s.kind in (KIND_PATTERN, KIND_ENUM, KIND_NUMBER, KIND_TEXT)]
    if not open_specs:
        return result
    from .slot_model import model_fill as ask_model

    values, refused = ask_model(open_specs, text, tenant_id=tenant_id, llm=llm, conn=conn,
                                surface=surface, turn_id=turn_id)
    params, sources = dict(result.params), dict(result.sources)
    for name, value in values.items():
        params[name], sources[name] = value, SOURCE_MODEL
    return replace(result, params=params, sources=sources, refused=tuple(refused))


__all__ = [
    "CHAT_REQUIRED_KEY", "HANDOFF_ONLY_KEY", "KIND_DATE", "KIND_ENUM", "KIND_NONE",
    "KIND_NUMBER", "KIND_PATTERN", "KIND_PATTERN_LIST", "KIND_TEXT",
    "SOURCE_CALLER", "SOURCE_MODEL", "SOURCE_TEXT", "SlotFill", "SlotSpec",
    "candidate_values", "chat_required", "fill", "fill_deterministic", "item_ok",
    "list_values",
    "spec_from_input",
    "spec_from_property", "tenant_today",
]
