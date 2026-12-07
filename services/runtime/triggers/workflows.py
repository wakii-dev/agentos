"""Workflow side of spawned runs: ``TicketPollWorkflow`` + the shared dispatcher.

Determinism: no clock, no randomness, no I/O. Activities and the child are named by
STRING (same rule as ``kb_sync_workflow``) so the sandbox never imports the activity
modules; ``test_dwf_trigger_*`` pins the literals to the registered names.

Exactly-once dispatch (with ``spawn.mint_spawned_run`` = exactly-once run row): the
child id IS the ``run_id`` and the reuse policy is ``REJECT_DUPLICATE``, so a second
start of the same run — a re-polled batch after a crash, a retried handoff — raises
``WorkflowAlreadyStartedError``, which proves the first start happened; only then is
the ledger row marked dispatched.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy, WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

from .handoff_options import OPTION_KEYS

#: Registered names (asserted in tests against the real registrations).
POLL_ACTIVITY = "poll_ticket_trigger"
MARK_ACTIVITY = "mark_spawns_dispatched"
HANDOFF_ACTIVITY = "start_handoff_run"
RUN_WORKFLOW = "RunWorkflow"
TASK_QUEUE = "agentos-default"

#: Refusals that never heal by retrying (``targets.SpawnRefused.code`` values).
NON_RETRYABLE = [
    "TargetNotFound", "TargetForbidden", "TargetNotReady",
    "CredentialNotReady", "HandoffInputInvalid", "HandoffLoop", "HandoffDepthExceeded",
    "HandoffParentNotFound", "HandoffParentCancelled", "HandoffTargetNotAllowed", "TicketToolUnsupported",
    "TicketOutputUnsupported", "TicketPollNoUsage", "TicketPollForbidden", "TicketPollRefused",
    "SystemFaultHeld",   # ``run_faults.HELD_CODE`` (literal: workflow sandbox; a test pins it)
]


def _retry() -> RetryPolicy:
    return RetryPolicy(maximum_attempts=3, non_retryable_error_types=list(NON_RETRYABLE))


async def dispatch_spawned(items: list[dict[str, Any]], *, initiator: str) -> list[str]:
    """Start each spawned run as a detached ``RunWorkflow``; mark the ledger. Returns run ids."""
    from temporalio.workflow import ParentClosePolicy

    keys: list[str] = []
    run_ids: list[str] = []
    for item in items or []:
        run_id = str(item["run_id"])
        inputs = {**(item.get("inputs") or {}), "initiator": initiator, "run_id": run_id}
        try:
            await workflow.start_child_workflow(
                RUN_WORKFLOW, args=[run_id, item["workflow_id"], inputs], id=run_id,
                task_queue=TASK_QUEUE, parent_close_policy=ParentClosePolicy.ABANDON,
                id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE)
        except WorkflowAlreadyStartedError:
            pass  # an earlier attempt started it — exactly-once holds, just mark it
        keys.append(str(item["spawn_key"]))
        run_ids.append(run_id)
    if keys:
        await workflow.execute_activity(
            MARK_ACTIVITY, keys, start_to_close_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(maximum_attempts=5))
    return run_ids


@workflow.defn(name="TicketPollWorkflow")
class TicketPollWorkflow:
    """One poll of one ticket trigger, fired by its Schedule (``ticket_schedule``)."""

    @workflow.run
    async def run(self, tenant_id: str, trigger_key: str) -> dict:
        batch = await workflow.execute_activity(
            POLL_ACTIVITY, args=[tenant_id, trigger_key],
            start_to_close_timeout=timedelta(minutes=2), retry_policy=_retry())
        run_ids = await dispatch_spawned(batch.get("items") or [], initiator="ticket_poll")
        return {"trigger_key": trigger_key, "dispatched": run_ids,
                "watermark": batch.get("watermark"), "skipped": batch.get("skipped")}


def handoff_payload(step: dict[str, Any], resolved: dict[str, Any], *,
                    run_id: str) -> dict[str, Any]:
    """The ``start_handoff_run`` payload of one ``handoff`` step — the ONE builder of both
    engines (this body and the in-process ``executor_handoff``), so neither can drop the
    allowlist. ``resolved`` = ``step["inputs"]`` after ``${ref}`` substitution."""
    payload = {"parent_run_id": run_id, "step_id": str(step["id"]),
               "target_workflow": resolved.get("target_workflow"),
               "inputs": resolved.get("inputs") or {}, "item_key": resolved.get("item_key") or ""}
    # Dynamic target (handoff_compile): the allowlist + the binding it came from travel
    # with the call; the activity refuses a value outside the list.
    raw_target = str((step.get("inputs") or {}).get("target_workflow") or "").strip()
    if raw_target.startswith("${"):
        payload["target_binding"] = raw_target
    if "allowed_targets" in resolved:
        payload["allowed_targets"] = resolved["allowed_targets"]
    # Every per-step switch the compile emits (single_card, business_keys #2259,
    # allow_reentry #2373, rerun_on_target_upgrade #2379, rerun_limit_per_day #2375) — one
    # list, so none is dropped (#2376).
    for key in OPTION_KEYS:
        if resolved.get(key) is not None:
            payload[key] = resolved[key]
    # #2190: only when the step names one — a payload without a version keeps its shape.
    version = resolved.get("item_version")
    if version:
        payload["item_version"] = version  # a non-string fails loud in start_handoff
    return payload


def handoff_step_result(spawned: dict[str, Any]) -> dict[str, Any]:
    """The result of one ``handoff`` step from the ``start_handoff_run`` result — the ONE
    shape of both engines. ``reused`` (#2239): the hand was folded into an existing run of
    the same item (``reuse_reason``, ``child_status`` say why / how it stands). Replay-safe:
    the activity result is recorded in the history, so a result written before #2239 lacks
    the keys ⇒ ``reused`` False and no reason / status (no ``workflow.patched`` needed)."""
    out = {"run_id": spawned["run_id"], "target_workflow": spawned["workflow_id"],
           "handoff": True, "reused": bool(spawned.get("reused"))}
    for key in ("reuse_reason", "child_status"):
        if key in spawned:
            out[key] = spawned[key]
    return out


async def run_handoff_step(step: dict[str, Any], resolved: dict[str, Any], *,
                           run_id: str) -> dict[str, Any]:
    """The ``handoff`` step of ``RunWorkflow``: mint (activity) → dispatch → result.

    ``resolved`` is ``step["inputs"]`` after ``${ref}`` substitution: ``{target_workflow,
    inputs, item_key?}``. The result binds as ``${<step>.run_id}``.
    """
    payload = handoff_payload(step, resolved, run_id=run_id)
    spawned = await workflow.execute_activity(
        HANDOFF_ACTIVITY, payload,
        start_to_close_timeout=timedelta(seconds=60), retry_policy=_retry())
    if not spawned.get("dispatched"):
        await dispatch_spawned([spawned], initiator="handoff")
    return handoff_step_result(spawned)


#: ``triggers.daily_jobs`` names (asserted equal in tests).
CREDENTIAL_EXPIRY_ACTIVITY = "run_credential_expiry_daily"
JOB_TIME_ZONE = "Asia/Ho_Chi_Minh"
#: UTC offset of ``JOB_TIME_ZONE`` (fixed: no DST since 1975; pinned equal to the tz
#: database in ``test_dwf_daily_job_sandbox``). Inside the workflow sandbox ``ZoneInfo``
#: is a restricted proxy that ``astimezone`` refuses (TypeError: every daily tick failed
#: its workflow task on kind, E2E-4), so the day is plain UTC arithmetic.
JOB_UTC_OFFSET = timedelta(hours=7)


def job_day() -> str:
    """The calendar day of a daily job tick: ``workflow.now()`` in the job zone (ONE rule
    for every daily job workflow; deterministic, sandbox-safe)."""
    return (workflow.now() + JOB_UTC_OFFSET).date().isoformat()


@workflow.defn(name="CredentialExpiryWorkflow")
class CredentialExpiryWorkflow:
    """One daily tick of the owner-credential expiry/reminder job (``daily_jobs``).

    The DAY is computed here from ``workflow.now()`` (deterministic) in the job zone;
    the activity claims ``(job, day)`` so a double firing runs the job once."""

    @workflow.run
    async def run(self) -> dict:
        return await workflow.execute_activity(
            CREDENTIAL_EXPIRY_ACTIVITY, job_day(), start_to_close_timeout=timedelta(minutes=10),
            retry_policy=RetryPolicy(maximum_attempts=1))


#: ``triggers.daily_jobs.OCR_EXPIRY_ACTIVITY`` (factory S2b, asserted equal in tests).
OCR_EXPIRY_ACTIVITY = "run_workflow_ocr_expiry_daily"


@workflow.defn(name="WorkflowOcrExpiryWorkflow")
class WorkflowOcrExpiryWorkflow:
    """One daily tick of the workflow OCR page-image expiry (``daily_jobs``), same shape as
    :class:`CredentialExpiryWorkflow`: the DAY from ``workflow.now()``, one activity."""

    @workflow.run
    async def run(self) -> dict:
        return await workflow.execute_activity(
            OCR_EXPIRY_ACTIVITY, job_day(), start_to_close_timeout=timedelta(minutes=30),
            retry_policy=RetryPolicy(maximum_attempts=1))


TRIGGER_WORKFLOWS = [TicketPollWorkflow, CredentialExpiryWorkflow, WorkflowOcrExpiryWorkflow]

__all__ = ["CredentialExpiryWorkflow", "WorkflowOcrExpiryWorkflow", "HANDOFF_ACTIVITY", "MARK_ACTIVITY", "NON_RETRYABLE", "POLL_ACTIVITY",
           "RUN_WORKFLOW", "TRIGGER_WORKFLOWS", "TicketPollWorkflow", "dispatch_spawned",
           "handoff_payload", "handoff_step_result", "run_handoff_step"]
