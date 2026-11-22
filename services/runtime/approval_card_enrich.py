"""The in-process engine's ticket-card enrichment (spec ams-approval-card-ticket-info D-3 a).

Parity with the Temporal activity, whose ``approval_payload`` calls
:func:`services.runtime.approval_ticket.enrich_card`; here the executor's own step and
definition are handed over. Lives apart so ``executor_governance`` and
``approval_amendments`` (re-opened card) share ONE call and stay within their size budget.
"""
from __future__ import annotations

from typing import Any


def _dump(obj: Any) -> dict | None:
    fn = getattr(obj, "model_dump", None)
    try:
        return fn(exclude_none=True) if callable(fn) else None
    except Exception:  # noqa: BLE001 - enrichment is advisory, never blocks an approval
        return None


async def enrich_card_for(executor: Any, wf: Any, step: Any, ctx: Any, payload: dict) -> dict:
    """``payload`` + ``title`` / ``ticket_view`` for this step. Never raises; a step or
    definition that cannot be dumped is simply not passed (``enrich_card`` copes)."""
    from .approval_ticket import enrich_card

    return await enrich_card(executor.store, ctx.run_id, payload, step=_dump(step),
                             step_id=getattr(step, "id", None), definition=_dump(wf))


__all__ = ["enrich_card_for"]
