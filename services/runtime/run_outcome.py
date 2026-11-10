"""The business outcome of a finished run (AD-S5-4, OQ-G3).

Harness component (rules.md §0): **Governance** (a person's "no" at an approval is a
recorded decision, not a failure) + **Observability** (the run row says what happened
and why, without reading the step rows).

A run that stops at a rejected approval ends ``status='succeeded'`` — the engine's
contract (``workflow.py``: a rejection ``break``s to the terminal ``set_run_status``;
the governance / pre-action paths write ``{"rejected_step": …}``). This module adds the
answer to "did it complete, or did someone reject it?":

* ``outcome='rejected'`` + ``outcome_detail = {approval_id, step_id, decided_by,
  reason, decided_at}`` when an approval of the run was rejected, or the outputs carry
  the engine's ``rejected_step`` marker (governance / pre-action block);
* ``outcome='completed'`` otherwise.

Written ONLY for ``succeeded`` (``Store.set_run_status``, the one run-status writer of
both engines), in the same transaction as the status.
"""
from __future__ import annotations

import json
from typing import Any

from .approval_decider import decider_name

OUTCOME_COMPLETED = "completed"
OUTCOME_REJECTED = "rejected"

_REJECTED_SQL = (
    "SELECT approval_id, step_id, decided_by, comment, decided_at, signatures_json "
    "FROM approvals "
    "WHERE run_id = %s AND status = 'rejected' ORDER BY decided_at NULLS LAST, created_at "
    "LIMIT 1")


def _signatures(row: dict) -> list:
    """``signatures_json`` as a list (JSONB may arrive decoded or as text)."""
    raw = row.get("signatures_json", row.get("signatures"))
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    return raw if isinstance(raw, list) else []


def derive_outcome(rejected: dict | None, outputs: Any) -> tuple[str, dict | None]:
    """Pure rule: ``(outcome, detail)`` from the first rejected approval row (or None)
    and the run outputs."""
    if rejected:
        decided_at = rejected.get("decided_at")
        return OUTCOME_REJECTED, {
            "approval_id": rejected.get("approval_id"),
            "step_id": rejected.get("step_id"),
            "decided_by": rejected.get("decided_by"),
            "decided_by_name": decider_name(_signatures(rejected), rejected.get("decided_by")),
            "reason": rejected.get("comment") or None,
            "decided_at": decided_at.isoformat() if hasattr(decided_at, "isoformat")
            else decided_at,
        }
    marker = outputs.get("rejected_step") if isinstance(outputs, dict) else None
    if marker:
        return OUTCOME_REJECTED, {"approval_id": None, "step_id": marker,
                                  "decided_by": None,
                                  "reason": outputs.get("reason") or None,
                                  "decided_at": None}
    return OUTCOME_COMPLETED, None


def record_outcome(store: Any, con: Any, run_id: str, outputs: Any) -> str:
    """Write the outcome of a ``succeeded`` run on ``con`` (caller's transaction)."""
    row = store._fetchone(con, _REJECTED_SQL, (run_id,))
    outcome, detail = derive_outcome(dict(row) if row else None, outputs)
    store._exec(con, "UPDATE runs SET outcome = %s, outcome_detail = %s::jsonb "
                "WHERE run_id = %s",
                (outcome, json.dumps(detail, default=str) if detail else None, run_id))
    return outcome


__all__ = ["OUTCOME_COMPLETED", "OUTCOME_REJECTED", "derive_outcome", "record_outcome"]
