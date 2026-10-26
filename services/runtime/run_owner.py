"""The ONE "who owns this run" rule (spec teach-recorded-workflow-e2e R-14 / R-15 /
R-19; review NE-2).

A run started by a person belongs to that person (``runs.initiator``). A run nobody
started by hand — a scheduled firing (``initiator='scheduler'``), a system run, a
trial, a legacy row with no initiator — belongs to the workflow's owner
(``workflows.owner_sub``, else the legacy ``created_by``: the same precedence as
``_workflows_lifecycle_state.owner_of``).

Both sides read it: ``notify_send`` addresses the FPT Chat message to this person, and
the run access gate (``routes_runs_views._run_owner_access``) lets this person open the
run, its summary and its downloads — so the person the result is sent to can always
open it. Pure (no I/O): the caller supplies the workflow row.
"""
from __future__ import annotations

from typing import Any

#: Initiators that are not a person: the run then belongs to the workflow owner. The
#: factory triggers (``triggers.ticket_poll.INITIATOR``, ``activities.handoff.INITIATOR``)
#: start runs for the owner too — without them the owner could not open the run a
#: ticket poll created for them (found on the kind E2E, digital-worker-factory E2E-1).
NON_PERSON_INITIATORS = frozenset({"", "scheduler", "system", "trial", "ticket_poll",
                                   "handoff"})


def is_person_initiator(run: dict[str, Any]) -> bool:
    return str(run.get("initiator") or "").strip() not in NON_PERSON_INITIATORS


def run_owner(run: dict[str, Any], workflow: dict[str, Any] | None) -> str:
    """The username the run belongs to (``""`` when nobody can be named)."""
    if is_person_initiator(run):
        return str(run.get("initiator") or "").strip()
    wf = workflow or {}
    return str(wf.get("owner_sub") or wf.get("created_by") or "").strip()


__all__ = ["NON_PERSON_INITIATORS", "is_person_initiator", "run_owner"]
