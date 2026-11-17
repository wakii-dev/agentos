"""Handoff blank-input adapter for the shared chat/form derive engine (R-3).

The pinned target declaration is the sole source of opt-in. Both passes receive
only opted-in targets; reads use the parent's acting subject and target worker.
No form dependency, parser copy, privileged bearer, or workflow-specific inference.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from . import slot_derive
from .slot_derive_spec import (
    DERIVE_KEY, FAULT_TRANSIENT, DeriveSpecError, check_slot_sources, parse,
)
from .slots import SOURCE_CALLER, SlotFill, spec_from_input


def _blank(value: Any) -> bool:
    return slot_derive._blank(value) or value == []


@dataclass(frozen=True)
class HandoffDerived:
    inputs: dict[str, Any]
    reasons: dict[str, str]
    required_unresolved: tuple[str, ...]
    #: {field: FAULT_* kind} of opted-in fields whose read RAISED (``read_fault``: a
    #: transient fault or a permanent refusal) — never an ordinary no-match (reason only).
    read_errors: dict[str, str] = field(default_factory=dict)


def opted_in(inputs: Sequence[Any]) -> dict[str, Mapping[str, Any]]:
    """Validate every declaration, default false; never opt in by truthiness."""
    result = {}
    for item in inputs:
        if not isinstance(item, Mapping) or DERIVE_KEY not in item:
            continue
        if parse(item[DERIVE_KEY]).on_handoff:
            result[str(item.get("name") or item.get("key"))] = item
    return result


def derive_blank_inputs(
    conn: Any, inputs: Sequence[Any], given: Mapping[str, Any], *, wf_id: str,
    tenant_id: str, subject: str, worker_id: str,
    hosts_of: Callable[[str | None, str], frozenset[str]] | None = None,
) -> HandoffDerived:
    """Apply the shared link pass then from-slot pass; explicit values always win.

    Only carried access_request supplies link text. reference remains click-only.
    Per-field failures include optional blanks; the caller refuses required blanks.
    """
    values = dict(given)
    items = {n: i for n, i in opted_in(inputs).items() if _blank(values.get(n))}
    if not items:
        return HandoffDerived(values, {}, ())
    check_slot_sources(inputs)
    declarations = {n: i[DERIVE_KEY] for n, i in items.items()}
    typed = {k: v for k, v in values.items() if not _blank(v)}
    specs = [s for s in (spec_from_input(i) for i in inputs) if s is not None]
    text = values.get("access_request")
    derived = slot_derive.prepare(
        conn, specs, label=f"workflow:{wf_id}", tenant_id=tenant_id,
        text=text if isinstance(text, str) else "", given=typed,
        principal_token=None, principal_sub=subject, declarations=declarations, hosts_of=hosts_of,
        worker_id=worker_id)
    filled = derived.settle(SlotFill(dict(derived.given), {k: SOURCE_CALLER for k in typed}))
    from_slots = slot_derive.prepare_from_slots(specs, filled, reads=derived.reads)
    filled = from_slots.settle(filled)
    reasons = {**derived.reasons, **from_slots.reasons}
    read_errors = {n: k for n, k in derived.reads.read_errors.items() if n in items}
    required = []
    for name, item in items.items():
        if not _blank(filled.params.get(name)):
            values[name] = filled.params[name]
            reasons.pop(name, None)
            continue
        reasons.setdefault(name, "Không suy ra được giá trị; anh chị nhập giúp em.")
        if item.get("required") and item.get("optional") is not True:
            required.append(name)
    return HandoffDerived(values, reasons, tuple(required), read_errors)


def prepare_handoff(store: Any, target: Any, given: Mapping[str, Any], *,
                    tenant_id: str, subject: str,
                    retry_read_errors: bool = False) -> HandoffDerived:
    """No connection for a no-flag workflow; all reads precede spawn/ledger claim.

    ``retry_read_errors`` (an item-keyed hand, #2167): a TRANSIENT read fault on ANY
    opted-in field, optional included, refuses RETRYABLE before the reuse check and the
    claim — an incomplete proposal never compares unequal to a rejected hand and re-asks
    it. A permanent refusal (account, policy) is today's answer: blank, with a reason."""
    from ..triggers.targets import SpawnRefused

    try:
        inputs = target.definition.get("inputs") or []
        if not any(_blank(given.get(n)) for n in opted_in(inputs)):
            return HandoffDerived(dict(given), {}, ())
        if target.tenant_id != tenant_id or not subject.strip():
            raise SpawnRefused("target tenant or acting subject refused", code="TargetForbidden")
        with store._conn() as conn:
            result = derive_blank_inputs(conn, inputs, given, wf_id=target.id,
                                         tenant_id=tenant_id, subject=subject,
                                         worker_id=target.worker_id)
    except DeriveSpecError as exc:
        raise SpawnRefused(str(exc), code="HandoffInputInvalid") from exc
    transient = sorted(n for n, k in result.read_errors.items() if k == FAULT_TRANSIENT)
    if retry_read_errors and transient:
        raise SpawnRefused(f"chưa đọc được nguồn để suy ra {', '.join(transient)} (lỗi tạm "
                           "thời); thử lại sau", code="HandoffInputReadFailed", retryable=True)
    if result.required_unresolved:
        raise SpawnRefused("; ".join(f"{n}: {result.reasons[n]}"
                                     for n in result.required_unresolved),
                           code="HandoffInputInvalid")
    return result
