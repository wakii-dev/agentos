"""S4 inputs read out of a pasted link, or out of another input's value (spec
access-request-chat-self-service R-4, R-5, R-21).

Harness components: **Context** (a slot is grounded in the link the person pasted, and,
where declared, in the system of record read as THAT person) and **Validation** (every
derived value is checked against the slot's own typed contract; a link that does not
give exactly one value leaves the slot to be asked, with the reason — never a guess).

The contract (DATA on a workflow ``definition.inputs`` item, code knows no use case) and
its grammar live in :mod:`.slot_derive_spec`.

Nothing here reads the person's login: no placeholder can name the principal, so an
account input is filled only by what the person typed (QĐ-1); ``{slot.x}`` names an
input of the same workflow, never the principal.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import parse_qs, unquote, urlsplit

from .slot_derive_spec import (
    _PLACEHOLDER, DERIVE_KEY, NO_VALUE, READ_LATER, READ_LOOKUP, READ_MISSING, SLOT_PREFIX,
    Derive, DeriveSpecError, FromSlot, ToolStep, ask_reason, decode_url, failure_kind,
    not_derived, note_fault, parse, slot_based, step_values, taken,
)
from .slot_derive_into import fill_into
from .slot_options import REASONS_KEY, _run, workflow_worker
from .slot_values import extract
from .slots import (
    KIND_ENUM, KIND_NUMBER, KIND_PATTERN, KIND_PATTERN_LIST, KIND_TEXT, SOURCE_CALLER,
    SOURCE_MODEL, SOURCE_TEXT, SlotFill, SlotSpec, _pattern_ok, item_ok, tenant_today,
)

logger = logging.getLogger("agentos.runtime.intent.slot_derive")

#: ``plan.context_refs["slot_sources"]`` value of an input read out of a link.
SOURCE_LINK = "link"
#: ``slot_sources`` value of an input read from ANOTHER input's value (R-21).
SOURCE_SLOT = "slot"
#: ``plan.context_refs`` key: ``{input: the input it was read from}`` (confirm card, R-21).
DERIVED_FROM_KEY = "slot_derived_from"
#: Most allowed-host links one turn is read for. More ⇒ nothing is derived (asked).
MAX_LINKS = 5
#: Slot kinds a link may fill (a date / table / file is never read from a link).
_KINDS = (KIND_PATTERN, KIND_ENUM, KIND_NUMBER, KIND_TEXT)
#: The second pass also fills an array input whose items declare a pattern (#2074).
_SLOT_KINDS = (*_KINDS, KIND_PATTERN_LIST)
#: How the link pass names its source in a reason (the link itself is long).
_LINK_SOURCE = "link anh chị gửi"


def _blank(value: Any) -> bool:
    """``None`` or an empty string: no value (a form field left blank — R-21)."""
    return value is None or (isinstance(value, str) and not value.strip())


def _has_userinfo(link: str, parts: Any) -> bool:
    """A link naming a user (``user@host``) or holding a ``\\`` is never on a declared
    host: parsers disagree on where its host is (``https://a\\@b/`` — a browser goes to
    ``a``, :func:`urlsplit` says ``b``), so it is not read (review Pass 1)."""
    return "@" in parts.netloc or "\\" in link


def link_bindings(link: str, derive: Derive, hosts: frozenset[str]) -> dict[str, str] | None:
    """What ``link`` binds (``value``, path names, ``query.<param>``) — ``None`` when its
    host is not allowed. Pure."""
    try:
        parts = urlsplit(link)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host or _has_userinfo(link, parts):
        return None
    if host not in hosts and f"{host}:{port}" not in hosts:
        return None
    bound = {f"query.{k}": v[0] for k, v in parse_qs(parts.query).items() if v and v[0]}
    for rx in derive.paths:
        match = rx.match(parts.path)
        if match:
            bound.update({k: unquote(v) for k, v in match.groupdict().items()})
            break
    bound = decode_url(parts, derive, bound)  # first: /x/<code> binds query.pageId (#3103)
    if bound and "value" not in bound and derive.query and bound.get(f"query.{derive.query}"):
        bound["value"] = bound[f"query.{derive.query}"]
    return bound


async def call_read_tool(conn: Any, step: ToolStep, args: dict[str, str], *,
                         tenant_id: str, principal_token: str | None,
                         principal_sub: str | None, worker_id: str | None = None) -> Any:
    """One no-approval READ through the one pre-run read door
    (``mcp_options.call_read`` — policy, runtime vault, worker), as the requester
    (``McpCallError`` / ``OptionsSourceError`` on refusal or failure)."""
    from services.runtime.tools.mcp_options import call_read

    outcome = await call_read(
        conn, tenant_id=tenant_id, server=step.server, tool=step.tool, arguments=args,
        principal_token=principal_token, principal_sub=principal_sub, worker_id=worker_id)
    return outcome.output


def _fill(template: str, bound: Mapping[str, str]) -> str | None:
    names = _PLACEHOLDER.findall(template)
    if any(n not in bound for n in names):
        return None
    return _PLACEHOLDER.sub(lambda m: bound[m.group(1)], template)


def run_steps(steps: Sequence[ToolStep], bound: dict[str, str],
              call: Callable[[ToolStep, dict[str, str]], Any], *, many: bool = False,
              ) -> tuple[Any, str | None]:
    """Run ``steps`` in order on ``bound`` (``value`` updated by each): ``(value, None)`` or
    ``(None, reason)``. A step whose placeholders are not all bound is skipped; a read
    fault propagates (``McpCallError`` / ``OptionsSourceError``). Shared by both passes.
    ``many`` (a list input): the LAST step's values are all kept, as a list (#2074)."""
    for i, step in enumerate(steps):
        args = {k: _fill(t, bound) for k, t in step.args}
        if any(v is None for v in args.values()):
            continue  # this turn does not carry what the step needs
        values = step_values(step, call(step, args))  # may raise
        current = bound.get("value")
        if many and i == len(steps) - 1 and values and not step.verify:
            return values, None
        if step.verify:
            same = [v for v in values if current and v.casefold() == current.casefold()]
            if not same:
                return None, f"không thấy «{current}» trên hệ thống"
            bound["value"] = same[0]
        elif len(values) != 1:
            return None, (NO_VALUE if not values else "hệ thống trả về nhiều giá trị")
        else:
            bound["value"] = values[0]
    return bound.get("value"), None


def derive_from_link(link: str, derive: Derive, hosts: frozenset[str],
                     call: Callable[[ToolStep, dict[str, str]], Any],
                     ) -> tuple[str | None, str | None]:
    """``(value, None)``, ``(None, reason)`` or ``(None, None)`` (link says nothing)."""
    bound = link_bindings(link, derive, hosts)
    if bound is None:
        return None, None
    return run_steps(derive.steps, bound, call)


def _checked(spec: SlotSpec, value: Any) -> Any:
    """``value`` as the slot takes it, or ``None`` when its contract refuses it."""
    if spec.kind == KIND_PATTERN_LIST:  # every element must fit (#2074)
        values = value if isinstance(value, list) else [value]
        return values if values and all(item_ok(spec, str(v)) for v in values) else None
    if spec.max_length is not None and len(value) > spec.max_length:
        return None
    if spec.kind == KIND_ENUM:
        return spec.choice_for(value)
    if spec.kind == KIND_NUMBER:
        return int(value) if value.isdigit() else None
    return value if not spec.effective_pattern or _pattern_ok(spec, value) else None


class TurnReads:
    """One turn's pre-run reads as the requester: one call per (tool, arguments), the
    workflow's worker (vault binding) and its ``x-agentos-derive`` declarations looked up
    at most once — shared by the link pass and the slot pass (R-21)."""

    def __init__(self, conn: Any, label: str, *, tenant_id: str, principal_token: str | None,
                 principal_sub: str | None = None,
                 declarations: Mapping[str, Any] | None = None) -> None:
        self.conn, self.label, self.tenant_id = conn, label, tenant_id
        self.principal_token, self.principal_sub = principal_token, principal_sub
        self._declarations = declarations
        self._cache: dict[Any, Any] = {}
        #: Inputs whose malformed declaration the link pass already metered (no twice).
        self.refused: set[str] = set()
        self.read_errors: dict[str, str] = {}  # {input: worst FAULT_*}; only note_fault

    def declarations(self) -> Mapping[str, Any]:
        if self._declarations is None:
            self._declarations = declared(self.conn, self.label, tenant_id=self.tenant_id)
        return self._declarations

    def __call__(self, step: ToolStep, args: dict[str, str]) -> Any:
        key = (step.server, step.tool, tuple(sorted(args.items())))
        if key not in self._cache:  # one call per (tool, arguments) per turn
            if "worker" not in self._cache:  # the worker the read is made for (vault)
                self._cache["worker"] = workflow_worker(self.conn, self.label,
                                                        tenant_id=self.tenant_id)
            self._cache[key] = _run(call_read_tool(
                self.conn, step, args, tenant_id=self.tenant_id,
                principal_token=self.principal_token, principal_sub=self.principal_sub,
                worker_id=self._cache["worker"]))
        return self._cache[key]


@dataclass(frozen=True)
class Derived:
    """What the links of one turn gave. ``given`` feeds :func:`.slots.fill`."""

    given: dict[str, Any] = field(default_factory=dict)
    derived: tuple[str, ...] = ()
    reasons: dict[str, str] = field(default_factory=dict)
    #: The turn's reads, reused by the second pass (R-21: one call per tool+args per turn).
    reads: TurnReads | None = field(default=None, compare=False, repr=False)

    def settle(self, filled: SlotFill) -> SlotFill:
        """``filled`` with each derived slot sourced :data:`SOURCE_LINK`; a slot whose
        link could not be read (it has a reason) is never taken from a word of the
        text instead — it is asked, with that reason."""
        params, sources = dict(filled.params), dict(filled.sources)
        for name in self.reasons:
            if sources.get(name) in (SOURCE_TEXT, SOURCE_MODEL):
                params.pop(name, None)
                sources.pop(name, None)
        sources.update({n: SOURCE_LINK for n in self.derived if n in params})
        return replace(filled, params=params, sources=sources)

    def context_refs(self, filled: SlotFill, option_refs: Mapping[str, Any]
                     ) -> dict[str, Any]:
        """The plan's refs: slot fill + options + link reasons (one reasons map)."""
        refs = {**filled.context_refs(), **option_refs}
        reasons = {**dict(option_refs.get(REASONS_KEY) or {}), **self.reasons}
        if reasons:
            refs[REASONS_KEY] = reasons
        return refs


def declared(conn: Any, label: str, *, tenant_id: str) -> dict[str, Any]:
    """``{input name: raw declaration}`` of a workflow target (``{}`` otherwise)."""
    from .labels import ref_of, split

    if conn is None or split(label)[0] != "run_workflow":
        return {}
    with conn.cursor() as cur:
        cur.execute("SELECT definition_json FROM workflows WHERE id = %s AND tenant_id = %s",
                    (ref_of(label), tenant_id))
        row = cur.fetchone()
    definition = (row or {}).get("definition_json") or {}
    items = definition.get("inputs") if isinstance(definition, Mapping) else None
    return {str(i.get("name") or i.get("key")): i[DERIVE_KEY] for i in items or ()
            if isinstance(i, Mapping) and DERIVE_KEY in i}


def _one_slot(spec: SlotSpec, raw: Any, links: Sequence[str], *, tenant_id: str,
              call: Callable[[ToolStep, dict[str, str]], Any],
              hosts_of: Callable[[str | None, str], frozenset[str]],
              reads: TurnReads) -> tuple[Any, str | None]:
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError

    from .metrics import INTENT_SLOT_FILL, count

    title = spec.description or spec.name
    try:
        derive = parse(raw)
    except DeriveSpecError as exc:
        logger.error("slot derive: %s has a malformed declaration (%s)", spec.name, exc)
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="bad_declaration")
        reads.refused.add(spec.name)
        return None, None
    if not derive.hosts_config:
        return None, None  # no ``from_url``: read from another input (R-21), not a link
    hosts = hosts_of(tenant_id, derive.hosts_config)
    mine = [link for link in links if link_bindings(link, derive, hosts) is not None]
    if not mine:
        return None, None
    if len(mine) > MAX_LINKS:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="too_many_links")
        return None, f"Câu có quá nhiều link, anh chị cho em biết «{title}» giúp em."
    values: list[Any] = []
    failures: list[str] = []  # full sentences, the first one is the reason
    outcome = "not_derived"
    for link in mine:
        try:
            value, why = derive_from_link(link, derive, hosts, call)
        except (McpCallError, OptionsSourceError) as exc:  # raw text: the log only
            logger.warning("slot derive: %s not read from a link (%s: %s)", spec.name,
                           getattr(exc, "reason", type(exc).__name__), exc)
            note_fault(reads.read_errors, spec.name, exc)
            failures.append(ask_reason(failure_kind(exc), source=_LINK_SOURCE, title=title))
            continue
        except Exception as exc:  # vault / worker / DB fault: never into the turn (metered)
            logger.exception("slot derive: %s — the link read failed", spec.name)
            outcome = "error"
            note_fault(reads.read_errors, spec.name, exc)
            failures.append(ask_reason(READ_LATER, source=_LINK_SOURCE, title=title))
            continue
        if why:
            failures.append(not_derived(title=title, source="link", why=why))
        elif value is not None:
            checked = _checked(spec, value)
            if checked is None:
                failures.append(not_derived(title=title, source="link",
                                            why=f"«{value}» không đúng định dạng"))
            elif checked not in values:
                values.append(checked)
    if len(values) == 1:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="filled")
        return values[0], None
    if len(values) > 1:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="ambiguous")
        return None, f"Các link nêu nhiều «{title}» khác nhau, anh chị chọn giúp em."
    if failures:
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome=outcome)
        return None, failures[0]
    return None, None


def prepare(
    conn: Any, specs: Sequence[SlotSpec], *, label: str, tenant_id: str, text: str,
    given: Mapping[str, Any] | None, principal_token: str | None,
    principal_sub: str | None = None, declarations: Mapping[str, Any] | None = None,
    hosts_of: Callable[[str | None, str], frozenset[str]] | None = None,
    worker_id: str | None = None,
) -> Derived:
    """Fill the slots declared :data:`DERIVE_KEY` from the turn's links. Never raises
    into the turn: a fault becomes the slot's reason (metered); caller values win."""
    values = {k: v for k, v in dict(given or {}).items() if not _blank(v)}
    reads = TurnReads(conn, label, tenant_id=tenant_id, principal_token=principal_token,
                      principal_sub=principal_sub, declarations=declarations)
    if worker_id is not None:
        reads._cache["worker"] = worker_id
    links = ([str(f.value) for f in extract(text, today=tenant_today(tenant_id)).urls]
             if "://" in (text or "") else [])
    if not links and not any(isinstance(v, Mapping) for v in values.values()):
        return Derived(values, reads=reads)  # no link, no object (#2201): no read, no DB call
    try:
        declarations = reads.declarations()
    except Exception:  # a DB fault: nothing is derived, the turn goes on (metered)
        from .metrics import INTENT_SLOT_FILL, count

        logger.exception("slot derive: the declarations of %s were not read", label)
        count(INTENT_SLOT_FILL, source=SOURCE_LINK, outcome="error")
        return Derived(values, reads=reads)
    if hosts_of is None:
        from .config import derive_hosts as hosts_of
    call = reads
    derived, reasons = fill_into(specs, declarations, values, links, reads=reads,  # #2201
                                 tenant_id=tenant_id, one_slot=_one_slot, hosts_of=hosts_of)
    for spec in specs:
        raw = declarations.get(spec.name)
        if raw is None or spec.name in values or spec.kind not in _KINDS:
            continue
        value, reason = _one_slot(spec, raw, links, tenant_id=tenant_id, call=call,
                                  hosts_of=hosts_of, reads=reads)
        if reason:
            reasons[spec.name] = reason
        if value is not None:
            values[spec.name] = value
            derived.append(spec.name)
    return Derived(values, tuple(derived), reasons, reads)


@dataclass(frozen=True)
class FromSlots:
    """What the second pass gave (R-21): values read from another input's value."""

    values: dict[str, Any] = field(default_factory=dict)
    derived_from: dict[str, str] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)

    def settle(self, filled: SlotFill) -> SlotFill:
        """``filled`` with each value sourced :data:`SOURCE_SLOT`. A model value (a guess)
        gives way to a derived value, and is dropped for a slot that has a reason — it is
        asked, with that reason; a caller / link / text value is never touched (it was
        not offered to this pass)."""
        params, sources = dict(filled.params), dict(filled.sources)
        for name in self.reasons:
            if sources.get(name) == SOURCE_MODEL:
                params.pop(name, None)
                sources.pop(name, None)
        params.update(self.values)
        sources.update({n: SOURCE_SLOT for n in self.values})
        return replace(filled, params=params, sources=sources,
                       ambiguous=tuple(n for n in filled.ambiguous if n not in self.values),
                       ask=tuple(n for n in filled.ask if n not in self.values))

    def context_refs(self, refs: Mapping[str, Any]) -> dict[str, Any]:
        """``refs`` (the first pass's) + this pass's reasons (one reasons map) + where
        each value came from."""
        out = dict(refs)
        reasons = {**dict(refs.get(REASONS_KEY) or {}), **self.reasons}
        if reasons:
            out[REASONS_KEY] = reasons
        if self.derived_from:
            out[DERIVED_FROM_KEY] = dict(self.derived_from)
        return out


#: Sources the slot pass may read from: what the person typed / gave / linked — never a
#: model guess (nor a value this pass derived: one tier).
_TRUSTED_SOURCES = frozenset({SOURCE_CALLER, SOURCE_TEXT, SOURCE_LINK})


def _from_slot_value(derive: Derive, params: Mapping[str, Any],
                     call: Callable[[ToolStep, dict[str, str]], Any], *, many: bool = False,
                     ) -> tuple[Any, str | None]:
    """``(value, None)``, ``(None, why)`` or ``(None, None)`` (the source says nothing).
    ``params`` = the trusted sources only."""
    bound = {SLOT_PREFIX + k: str(v) for k, v in params.items() if not _blank(v)}
    if derive.from_slot is not None:
        source = bound.get(SLOT_PREFIX + derive.from_slot.slot)
        if source is None:
            return None, None  # nothing to read from yet: no read
        match = derive.from_slot.pattern.search(source)
        if not match or not match.group("value"):
            return None, "pattern"  # the source has not the declared shape: no read
        bound["value"] = match.group("value")
    return run_steps(derive.slot_steps, bound, call, many=many)


def prepare_from_slots(specs: Sequence[SlotSpec], filled: SlotFill, *,
                       reads: TurnReads) -> FromSlots:
    """R-21 — the SECOND pass, after :func:`.slots.fill`: each input declared to read
    another input's value (``from_slot`` / ``{slot.<name>}``) and still open (no value, or
    only a model guess) is read from the values the turn has — through the same read door
    and per-turn cache (``reads``) as the link pass, checked by the slot's own contract.
    One tier: a source that is itself read from an input is refused. Never raises into
    the turn: a fault becomes the slot's reason (metered)."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError

    from .metrics import INTENT_SLOT_FILL, count

    open_specs = [s for s in specs if s.kind in _SLOT_KINDS and (
        s.name not in filled.params or filled.sources.get(s.name) == SOURCE_MODEL)]
    if not open_specs:
        return FromSlots()  # nothing open: no DB call
    try:
        declarations = reads.declarations()
    except Exception:  # a DB fault: nothing is derived, the turn goes on (metered)
        logger.exception("slot derive: the declarations of %s were not read", reads.label)
        count(INTENT_SLOT_FILL, source=SOURCE_SLOT, outcome="error")
        return FromSlots()
    titles = {s.name: s.description or s.name for s in specs}
    parsed: dict[str, Derive] = {}
    for spec in open_specs:
        raw = declarations.get(spec.name)
        try:
            derive = parse(raw) if raw is not None else None
        except DeriveSpecError as exc:  # refused at seed time; metered once per turn
            if spec.name not in reads.refused:
                logger.error("slot derive: %s has a malformed declaration (%s)", spec.name, exc)
                count(INTENT_SLOT_FILL, source=SOURCE_SLOT, outcome="bad_declaration")
            continue
        if derive is not None and slot_based(derive):
            parsed[spec.name] = derive
    trusted = {k: v for k, v in filled.params.items()
               if filled.sources.get(k) in _TRUSTED_SOURCES and not _blank(v)}
    chained = {n for n, raw in declarations.items() if _reads_a_slot(raw)}
    values: dict[str, Any] = {}
    derived_from: dict[str, str] = {}
    reasons: dict[str, str] = {}
    for name, derive in parsed.items():
        spec, sources = next(s for s in open_specs if s.name == name), derive.sources
        if any(s in chained for s in sources):
            logger.error("slot derive: %s reads an input read from another one", name)
            count(INTENT_SLOT_FILL, source=SOURCE_SLOT, outcome="bad_declaration")
            continue
        outcome = "not_derived"
        try:
            value, why = _from_slot_value(derive, trusted, reads,
                                          many=spec.kind == KIND_PATTERN_LIST)
            # Read, but no usable value ≠ "could not look it up" (#2113); any other answer
            # (several values, not on the system, refused) is said in its own words.
            kind = {"pattern": READ_LOOKUP, NO_VALUE: READ_MISSING}.get(str(why))
        except (McpCallError, OptionsSourceError) as exc:  # raw text: the log only
            logger.warning("slot derive: %s not read from %s (%s: %s)", name, sources[0],
                           getattr(exc, "reason", type(exc).__name__), exc)
            value, why, kind = None, "read", failure_kind(exc)
            note_fault(reads.read_errors, name, exc)
        except Exception as exc:  # vault / worker / DB fault: never into the turn (metered)
            logger.exception("slot derive: %s — the read from %s failed", name, sources[0])
            value, why, kind, outcome = None, "error", READ_LATER, "error"
            note_fault(reads.read_errors, name, exc)
        checked = _checked(spec, value) if value is not None else None
        if checked is not None:
            count(INTENT_SLOT_FILL, source=SOURCE_SLOT, outcome="filled")
            values[name], derived_from[name] = checked, sources[0]
        elif why or value is not None:  # a fault, no usable answer, or a refused value
            count(INTENT_SLOT_FILL, source=SOURCE_SLOT, outcome=outcome)
            shown = trusted.get(sources[0], titles.get(sources[0], sources[0]))
            reasons[name] = (ask_reason(kind, source=f"«{shown}»", title=titles[name]) if kind
                             else not_derived(title=titles[name], source=f"«{shown}»",
                                              why=why or f"«{value}» không đúng định dạng"))
    return FromSlots(values, derived_from, reasons)


def _reads_a_slot(raw: Any) -> bool:
    try:
        return slot_based(parse(raw))
    except DeriveSpecError:
        return False

__all__ = ["DERIVED_FROM_KEY", "DERIVE_KEY", "MAX_LINKS", "SLOT_PREFIX", "SOURCE_LINK",
           "SOURCE_SLOT", "Derive", "DeriveSpecError", "Derived", "FromSlot", "FromSlots",
           "ToolStep", "TurnReads", "call_read_tool", "declared", "derive_from_link",
           "link_bindings", "parse", "prepare", "prepare_from_slots", "run_steps", "taken"]
