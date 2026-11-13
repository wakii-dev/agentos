"""Approver ↔ executor on a tool call's audit row — spec approver-executor-split D-4 (R-4).

Harness component (rules.md §0): **Observability** (who APPROVED vs whose credential ACTED)
over **Governance** (the approval that gates the step).

A step gated by an approved approval records ``approval_id`` + ``approved_by`` (the human
decider; an auto-approve rule's ``system:auto`` decision names its person through
``payload_json.on_behalf_of``) beside the existing ``requester`` / ``acting_as``. The ONE
lookup is ``mcp_person_pat.approver_of`` (the gating approvals of the run's own definition,
newest human decision) — the same door ``approver_pat`` uses to pick whose PAT acts — so the
audit never names a different person than the one the call ran for. The external-zone egress
guard's hash-matched approval (``mcp_egress_guard.enforce_egress``) wins for ``approval_id``
when present: it is the decision proven to cover THIS content.
"""
from __future__ import annotations

from typing import Any, Mapping

from .mcp_person_pat import AUTO_DECIDER, approver_of


def gating_approval(conn, *, run_id: str | None, step_id: str | None) -> dict[str, Any]:
    """``{approval_id, decided_by}`` of the newest human approval gating ``step_id`` (a
    ``for_each`` item keeps its usage id), else ``{}``. Read BEFORE the dial: a fault here
    fails the step before any side effect, never after a vendor write."""
    return approver_of(conn, run_id=run_id, step_id=step_id) or {}


def approval_audit_fields(gate: Mapping[str, Any],
                          egress: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """``{"approval_id", "approved_by"}`` for ``tool.call.succeeded`` / ``tool.call.failed``.

    ``None`` both when no approved human decision gates the step (an ungated read, a policy
    auto-approval that names nobody)."""
    egress = egress or {}
    approval_id = egress.get("approval_id") or gate.get("approval_id")
    if gate.get("approval_id") and gate.get("approval_id") == approval_id:
        approved_by = gate.get("decided_by")
    else:
        approved_by = egress.get("approved_by")
    if approved_by == AUTO_DECIDER:  # never record the rule as the person (R-4)
        approved_by = None
    return {"approval_id": approval_id, "approved_by": approved_by}


__all__ = ["approval_audit_fields", "gating_approval"]
