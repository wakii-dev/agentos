"""Run-form inputs derived at run start (spec run-form-inputs-image-preview R-3).

Harness components: **Context** (a run-form input declared ``x-agentos-derive`` and left
blank is read from the system of record AS THE PERSON starting the run — their bearer,
no-approval reads only) and **Validation** (every derived value passes the input's own
typed contract; a required input still blank afterwards is a 422 on THAT field, with the
source named — the run never starts with a hole in it).

ONE derive path: this module only adapts the run form to the chat path's deriver
(``services/runtime/intent/slot_derive``: the link pass ``prepare`` then the
other-input pass ``prepare_from_slots``, one tier, same read door, same per-request
cache). Order = the declaration's: a ``from_slot`` / ``{slot.x}`` input reads a typed or
link-derived one. A typed value always wins (only blank inputs are offered to the
deriver); links are read from the text the person typed in the form's fields.

Generic for every workflow; knows no use case.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable, Mapping, Sequence

from fastapi import HTTPException
from prometheus_client import Counter

#: ``reason`` of the 422 item a blank required input gets when it could not be derived.
DERIVE_FAILED = "derive_failed"

RUN_FORM_DERIVE = Counter("agentos_run_form_derive_total",
                          "Run-form inputs derived at run start (spec run-form-inputs-image-"
                          "preview R-3), by outcome", ["outcome"])


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def _declared(inputs: Any) -> list[Mapping[str, Any]]:
    """The input items that declare ``x-agentos-derive``, in declaration order — never a
    ``handoff_only`` one (the run form never sends it; it is not the person's to fill)."""
    from services.runtime.intent.slot_derive import DERIVE_KEY
    from services.runtime.intent.slots import HANDOFF_ONLY_KEY

    return [i for i in inputs or () if isinstance(i, Mapping) and DERIVE_KEY in i
            and i.get(HANDOFF_ONLY_KEY) is not True
            and str(i.get("name") or i.get("key") or "").strip()]


def _required(item: Mapping[str, Any]) -> bool:
    """The RUN path's rule (``run_param_check``: ``required`` truthy) — the same the run form
    marks; an input that does not say ``required`` is optional, so it is never a 422 here."""
    return bool(item.get("required")) and item.get("optional") is not True


def needs_derive(inputs: Any, given: Mapping[str, Any] | None) -> bool:
    """Some declared-derivable input was left blank (else nothing is read at all)."""
    given = given or {}
    return any(_blank(given.get(str(i.get("name") or i.get("key")))) for i in _declared(inputs))


def _title(item: Mapping[str, Any]) -> str:
    return str(item.get("label") or item.get("description") or item.get("name") or "")


def _source_words(raw: Any, titles: Mapping[str, str]) -> str:
    """Where a value is read from, in the person's words (the inputs it reads + the tool)."""
    from services.runtime.intent.slot_derive import DeriveSpecError, parse

    try:
        derive = parse(raw)
    except DeriveSpecError:
        return "khai báo tự điền của ô (sai)"
    names = [f"«{titles.get(n, n)}»" for n in derive.sources]
    where = ", ".join(names) or "link anh chị dán vào form"
    tools = list(dict.fromkeys(s.tool for s in derive.all_steps))
    return f"{where} qua {', '.join(tools)}" if tools else where


def _field_error(name: str, msg: str) -> dict[str, Any]:
    """One ``CodedFieldError`` item — the shape the run form reads (``serverFieldErrors``)."""
    return {"loc": ["body", "inputs", name], "msg": msg, "type": "param_missing",
            "key": name, "reason": DERIVE_FAILED}


def derive_blank_inputs(
    conn: Any, inputs: Sequence[Any], given: Mapping[str, Any] | None, *, wf_id: str,
    tenant_id: str, token: str | None, sub: str | None,
    hosts_of: Callable[[str | None, str], frozenset[str]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """``(values, errors)`` — ``given`` with each blank derivable input filled where the
    deriver could, and one 422 item per REQUIRED derivable input still blank (declaration
    order). Never raises for a read fault: the deriver turns it into that input's reason."""
    from services.runtime.intent import slot_derive
    from services.runtime.intent.slot_derive import DERIVE_KEY
    from services.runtime.intent.slots import SOURCE_CALLER, SlotFill, spec_from_input

    values = dict(given or {})
    items = _declared(inputs)
    typed = {k: v for k, v in values.items() if not _blank(v)}
    specs = [s for s in (spec_from_input(i) for i in inputs or ()) if s is not None]
    declarations = {str(i.get("name") or i.get("key")): i[DERIVE_KEY] for i in items}
    text = " ".join(v for v in typed.values() if isinstance(v, str))
    derived = slot_derive.prepare(
        conn, specs, label=f"workflow:{wf_id}", tenant_id=tenant_id, text=text, given=typed,
        principal_token=token, principal_sub=sub, declarations=declarations, hosts_of=hosts_of)
    filled = derived.settle(SlotFill(dict(derived.given), {k: SOURCE_CALLER for k in typed}))
    from_slots = slot_derive.prepare_from_slots(specs, filled, reads=derived.reads)
    filled = from_slots.settle(filled)
    reasons = {**derived.reasons, **from_slots.reasons}
    titles = {str(i.get("name") or i.get("key")): _title(i)
              for i in inputs or () if isinstance(i, Mapping)}
    errors: list[dict[str, Any]] = []
    for item in items:
        name = str(item.get("name") or item.get("key"))
        if not _blank(values.get(name)):
            continue  # typed: wins, never re-read
        if not _blank(filled.params.get(name)):
            values[name] = filled.params[name]
            RUN_FORM_DERIVE.labels(outcome="derived").inc()
            continue
        required = _required(item)
        RUN_FORM_DERIVE.labels(outcome="failed" if required else "left_blank").inc()
        if required:
            why = reasons.get(name) or "chưa có giá trị nguồn để đọc — anh chị nhập giúp em."
            errors.append(_field_error(name, f"Không tự lấy được «{titles[name]}» từ "
                                             f"{_source_words(item[DERIVE_KEY], titles)}: {why}"))
    return values, errors


async def derive_run_inputs(get_store: Callable[[], Any], workflow: Mapping[str, Any],
                            given: Mapping[str, Any] | None, *, wf_id: str, principal: Any,
                            token: str | None) -> dict[str, Any]:
    """The run's inputs after R-3, or ``HTTPException(422, [CodedFieldError…])``. Nothing
    is read (no store, no tenant lookup) when no derivable input is blank. The reads are
    sync (``slot_derive`` runs its own loop per read), so they run off the event loop."""
    from .auth import tenant_of

    inputs = list(workflow.get("inputs") or [])
    if not needs_derive(inputs, given):
        return dict(given or {})
    store, tenant_id, sub = get_store(), tenant_of(principal), str(principal.username)

    def _work() -> tuple[dict[str, Any], list[dict[str, Any]]]:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            return derive_blank_inputs(conn, inputs, given, wf_id=wf_id, tenant_id=tenant_id,
                                       token=token, sub=sub)

    values, errors = await asyncio.to_thread(_work)
    if errors:
        raise HTTPException(422, errors)
    return values


__all__ = ["DERIVE_FAILED", "RUN_FORM_DERIVE", "derive_blank_inputs", "derive_run_inputs",
           "needs_derive"]
