"""What a SKIPPED approval leaves behind — both engines (spec mcp-aegis-jira-confluence R-5).

Harness component (rules.md §0): **Governance** (audit). An approval whose guard is
cleanly false is not a decision: no human was asked and nobody approved anything
(``specs.guard.barrier_skip``). Until this module the engines recorded it as an
``approvals`` row ``approved`` by ``system`` (comment ``guard_false``), so the audit
trail said "approved" and every "a human approval cleared this run" query
(``status = 'approved'``, e.g. ``workers.pre_action``) counted it.

Now the record says what happened: NO approvals row (the inbox, the approver lookup
and the proof queries see nothing), the approval's step row ``skipped`` with
:data:`SKIPPED_OUTPUT`, and one ``approval.skipped`` audit event naming the step. The
run's blackboard is unchanged (``workflow.py`` still continues past the barrier), so
the command stream — and every in-flight replay — is untouched.
"""
from __future__ import annotations

from typing import Any

#: The audit event of a skipped approval (``audit_events.event_type``).
SKIPPED_EVENT = "approval.skipped"
#: The step row's outputs: why nobody was asked.
SKIPPED_OUTPUT = {"approval": "skipped", "skipped": True, "reason": "guard_false"}


def record_skipped_approval(store: Any, *, sid: Any, run_id: str, step_id: str,
                            role: str | None, guard: str | None = None) -> None:
    """Finish the approval's step row ``skipped`` + audit it (activity / dev executor;
    store I/O). A retried activity re-finishes the same row; the audit row may repeat,
    which is harmless (it records no decision). ``sid=None``: the caller finishes the step
    row itself (the dev executor's ``_run_step``)."""
    if sid is not None:
        store.step_finished(sid, "skipped", outputs=dict(SKIPPED_OUTPUT))
    payload: dict[str, Any] = {"step_id": step_id, "approver_role": role or "",
                               "reason": SKIPPED_OUTPUT["reason"]}
    if guard:
        payload["guard"] = guard
    store.audit(event_type=SKIPPED_EVENT, run_id=run_id, actor="system", payload=payload)


__all__ = ["SKIPPED_EVENT", "SKIPPED_OUTPUT", "record_skipped_approval"]
