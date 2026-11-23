"""``x-agentos-derive.into`` — an OBJECT input's field read from a link or from the turn's
context, checked as the requester (#2201, spec ams-use-case-contract R-8).

S4 never fills an object input from the text (:attr:`.slots.SlotSpec.kind` is ``none``),
so a workflow whose input is an object (``ticket: {key, …}``) could not be reached from
chat. The declaration names the field (``into``); the value comes from
``given[<input>][<field>]`` (a pasted ticket key the turn's context proposed —
:mod:`.ticket_ref`) or from a link (``from_url``), runs the SAME link steps the scalar pass
runs (:func:`.slot_derive.run_steps`, ``{value}`` = the value) through the SAME per-turn
read door (:class:`.slot_derive.TurnReads` → ``call_read_tool`` → ``mcp_options.call_read``:
refused before any call unless the tenant's policy says the tool is a no-approval read),
and becomes ``{<field>: value}``. A read that does not give the value drops the input:
it is asked (``missing_params``) with the reason, never handed on unverified.

Harness components: **Context** (grounded in the system of record, read as the person)
and **Validation** (fail-loud to a resolvable question).
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Mapping, Sequence

from .slot_derive_spec import (
    READ_LATER, Derive, DeriveSpecError, ask_reason, failure_kind, not_derived, note_fault,
    parse, verify_steps,
)

logger = logging.getLogger("agentos.runtime.intent.slot_derive_into")


def declared_into(declarations: Mapping[str, Any]) -> dict[str, Derive]:
    """``{input: parsed declaration}`` of the inputs declaring ``into`` (a malformed one is
    logged and skipped — it was refused at seed time already)."""
    out: dict[str, Derive] = {}
    for name, raw in declarations.items():
        if not (isinstance(raw, Mapping) and raw.get("into")):
            continue
        try:
            out[name] = parse(raw)
        except DeriveSpecError as exc:
            logger.error("slot derive: %s has a malformed declaration (%s)", name, exc)
    return out


def _verified(spec: Any, derive: Derive, value: str, reads: Any) -> tuple[str | None, str]:
    """``(value as the system spells it, "")`` or ``(None, reason)``: the steps that need
    only ``{value}`` run as the requester; no ``verify`` step among them ⇒ refused (fail
    closed — the grammar requires one, a value is never kept unread)."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.runtime.tools.mcp_options import OptionsSourceError

    from .slot_derive import run_steps

    title, source = spec.description or spec.name, f"«{value}»"
    steps = verify_steps(derive.steps)
    if not any(s.verify for s in steps):
        logger.error("slot derive: %s has no verify step — the value is not kept", spec.name)
        return None, not_derived(title=title, source=source, why="không kiểm được")
    try:
        got, why = run_steps(steps, {"value": value}, reads)
    except (McpCallError, OptionsSourceError) as exc:  # raw text: the log only
        logger.warning("slot derive: %s not read (%s: %s)", spec.name,
                       getattr(exc, "reason", type(exc).__name__), exc)
        note_fault(reads.read_errors, spec.name, exc)
        return None, ask_reason(failure_kind(exc), source=source, title=title)
    except Exception as exc:  # vault / worker / DB fault: never into the turn (metered)
        logger.exception("slot derive: %s — the read failed", spec.name)
        note_fault(reads.read_errors, spec.name, exc)
        return None, ask_reason(READ_LATER, source=source, title=title)
    if why or not got:
        return None, not_derived(title=title, source=source, why=why or "trống")
    return str(got), ""


def fill_into(specs: Sequence[Any], declarations: Mapping[str, Any],
              values: dict[str, Any], links: Sequence[str], *, reads: Any, tenant_id: str,
              one_slot: Callable[..., tuple[Any, str | None]],
              hosts_of: Callable[[str | None, str], frozenset[str]],
              ) -> tuple[list[str], dict[str, str]]:
    """Fill each ``into`` input in ``values`` (in place): ``(derived from a link, reasons)``.

    A given object carrying the field is verified (kept, with the system's spelling) or
    dropped with the reason; otherwise the turn's links are read by ``one_slot`` (the
    scalar link pass, the SAME door — one value, several links that disagree, a fault)."""
    into = declared_into(declarations)
    derived: list[str] = []
    reasons: dict[str, str] = {}
    for spec in specs:
        derive = into.get(spec.name)
        if derive is None:
            continue
        given = values.get(spec.name)
        if isinstance(given, Mapping) and str(given.get(derive.into) or "").strip():
            value, reason = _verified(spec, derive, str(given[derive.into]).strip(), reads)
            if value is None:
                values.pop(spec.name, None)
                reasons[spec.name] = reason
            else:
                values[spec.name] = {**given, derive.into: value}
            continue
        if spec.name in values or not links:
            continue
        value, reason = one_slot(spec, declarations[spec.name], links, tenant_id=tenant_id,
                                 call=reads, hosts_of=hosts_of, reads=reads)
        if reason:
            reasons[spec.name] = reason
        if value is not None:
            values[spec.name] = {derive.into: str(value)}
            derived.append(spec.name)
    return derived, reasons


__all__ = ["declared_into", "fill_into"]
