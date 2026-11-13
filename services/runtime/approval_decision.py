"""The ONE branch decision after an ``approval`` step's terminal decision.

Both engines ask it — the dev ``Executor`` (``executor_governance.handle_approval``) and
the Temporal governed path (``RunWorkflow._execute_step``) — so they cannot disagree:

* approved + an ``on_approve`` activity ⇒ :data:`APPROVAL_DISPATCH` (run it, then go on);
* approved, nothing to dispatch        ⇒ :data:`APPROVAL_PROCEED` (the run goes on);
* anything else (rejected, missing)    ⇒ :data:`APPROVAL_REJECT` (``on_reject``; stop).

Pure (no I/O, no Temporal import) so the workflow sandbox can use it deterministically.
S1c-fix F-1: the dev engine used to treat "approved without ``on_approve``" as a reject.
"""
from __future__ import annotations

from typing import Any

APPROVAL_DISPATCH = "dispatch_on_approve"
APPROVAL_PROCEED = "proceed"
APPROVAL_REJECT = "reject"


def approval_branch(decision: Any, *, has_on_approve: bool) -> str:
    """Which way the run goes after ``decision`` (fail-closed: only ``approved`` passes)."""
    approved = isinstance(decision, dict) and decision.get("status") == "approved"
    if not approved:
        return APPROVAL_REJECT
    return APPROVAL_DISPATCH if has_on_approve else APPROVAL_PROCEED


__all__ = ["APPROVAL_DISPATCH", "APPROVAL_PROCEED", "APPROVAL_REJECT", "approval_branch"]
