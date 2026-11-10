"""Who a scheduled firing acts for (spec v3-teach-byot O-3 + O-5).

``workflow.create_scheduled_run`` sits at its size ceiling, so the two identity
rules for a cron firing live here and that activity calls ONE function:

1. **Assignment gate (O-3)** — the schedule creator must still be allowed to run
   the workflow (``workers.membership.may_run_as_subject``, the same rule every
   other door uses). Not allowed ⇒ non-retryable ``WorkerNotAssigned``.
2. **BYOT stamp (O-5)** — the creator is written into the run inputs as the run's
   identity, so every session/token read acts for that person only
   (``session_runner_gate.stamp_schedule_actor``).
3. **Owner credentials (mcp-enabler T-6)** — see :func:`_assert_credentials_ready`.

A **pack schedule trigger** (factory R-18, stage-0c-wire) acts as the WORKER OWNER, not
``workflows.created_by`` (``'seed'``): the subject of rules 1–2 is
``triggers.targets.worker_owner`` (the ONE owner rule ticket/handoff use; an HO-shared
instance's own worker row). Which schedule fired is read from the server-side action id
(``triggers.arming.pack_schedule_firing``), never from run inputs. No owner ⇒
non-retryable ``OwnerMissing``.
"""
from __future__ import annotations

from typing import Any


def apply_schedule_identity(store: Any, workflow_def_id: str, workflow_row: dict,
                            run_inputs: dict) -> dict:
    from temporalio.exceptions import ApplicationError

    from services.runtime.session_runner_gate import RUN_ACTOR_INPUT_KEY, stamp_schedule_actor
    from services.runtime.triggers.arming import pack_schedule_firing
    from services.runtime.triggers.targets import worker_owner
    from services.runtime.workers.membership import may_run_as_subject

    owner = worker_owner(store, workflow_def_id) if pack_schedule_firing(
        store, workflow_def_id) else None
    if owner == "":
        raise ApplicationError(
            f"scheduled workflow {workflow_def_id}: the worker has no owner to act for "
            "(pack schedule trigger, R-18)", type="OwnerMissing", non_retryable=True)
    decision = may_run_as_subject(
        store, subject_sub=owner or str(workflow_row.get("created_by") or ""),
        subject_roles=() if owner else (str(workflow_row.get("owner_role") or ""),),
        workflow_id=workflow_def_id)
    if not decision.allowed:
        raise ApplicationError(
            f"scheduled workflow {workflow_def_id}: {decision.reason}",
            type="WorkerNotAssigned", non_retryable=True)
    _assert_credentials_ready(store, workflow_def_id, workflow_row)
    # A scheduled run is the worker's run, like one started at a door or spawned by a
    # ticket (``triggers.spawn``): person-PAT steps read the vault AS this worker
    # (``mcp_person_pat._read_person_pat``). Server-authoritative, like ``chain``.
    worker_id = str(workflow_row.get("worker_id") or "")
    if worker_id:
        run_inputs["worker_id"] = worker_id
    if owner:
        run_inputs[RUN_ACTOR_INPUT_KEY] = owner
        return run_inputs
    return stamp_schedule_actor(store, workflow_def_id, run_inputs)


def _assert_credentials_ready(store: Any, workflow_def_id: str, workflow_row: dict) -> None:
    """3. **Owner credentials (mcp-enabler R-7 / T-6)** — a firing never creates a run
    while a ``skill_owner_secret`` usage lacks a live binding. Non-retryable: a retry
    cannot bind a credential; the next firing re-checks."""
    from temporalio.exceptions import ApplicationError

    from services.runtime.factory_metrics import record_run
    from services.runtime.tools.mcp_credential_gate import CredentialNotReady, assert_run_ready

    try:
        assert_run_ready(store, tenant_id=str(workflow_row.get("tenant_id") or ""),
                         workflow_id=workflow_def_id,
                         definition=workflow_row.get("definition_json"))
    except CredentialNotReady as exc:
        record_run(worker=workflow_row.get("worker_id"), workflow=workflow_def_id,
                   trigger="schedule", outcome="refused")
        raise ApplicationError(f"scheduled workflow {workflow_def_id}: {exc}",
                               type="CredentialNotReady", non_retryable=True) from exc
    record_run(worker=workflow_row.get("worker_id"), workflow=workflow_def_id,
               trigger="schedule", outcome="started")
