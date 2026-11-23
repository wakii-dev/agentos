"""The two buttons of a "Chạy lỗi" row: "Chạy lại" and "Đã xử lý tay" (spec
approvals-rejected-block-failed-runs D-3, R-5 d/e).

Harness (rules.md G0): **Orchestration** + **Governance** — a person decides what happens to a run
the platform could not finish; the platform does it through the SAME ledger and dispatch the
trigger / handoff already use, never through a second path.

* :func:`rerun` mints a NEW run of the failed run's OWN process, with the inputs it was stored with
  (``_spawn_key`` dropped), through ``spawn.mint_spawned_run`` under
  ``spawn_key(origin, tenant, source_ref, item_key, item_version, "rerun", <failure id>)``. The key
  is a function of the row, so a second click (or a retried request) reaches the SAME run. The run
  keeps the failed run's ``parent_run_id`` and ``run_spawns`` origin, so the chain still traces to
  the ticket (``run_lineage.ticket_root``) and ``auto_run_failure.on_run_finished`` closes the row it
  waits on (``resolved_rerun``) when this run goes through, or opens a new row when it fails again.
  ORDER (review P2-1): the row is CLAIMED first (``open`` → ``rerun_requested``, one winner), the
  run minted and its id written on the row, and only then started — so a rerun that finishes at
  once finds the row waiting on it, and a concurrent "Đã xử lý tay" finds it no longer ``open``.
  A mint or a start that fails puts the row back to ``open`` (the minted run is reused next time).
  It starts ``RunWorkflow`` the way ``workflows.dispatch_spawned`` does (id = run id,
  ``REJECT_DUPLICATE``; "already started" proves an earlier attempt), then ``mark_dispatched``.
  The run acts for whom the failed run acted (``acting_subject``, else the worker owner) — NOT for the
  person who clicked, so separation of duties on its approvals is unchanged. A ticket whose scan is
  BLOCKED by a person's rejection (``ticket_scan_blocks`` active) is refused
  (:class:`TicketScanBlocked`): "Cho quét lại" lifts that first (review P2-2).
* :func:`resolve_manual` closes the row as handled by hand, with the note.

Neither writes anything else: no run status, no ticket call.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from temporalio.common import WorkflowIDReusePolicy
from temporalio.exceptions import WorkflowAlreadyStartedError

from ..auto_run_failure import count
from ..migrations.approvals_ticket_guard import TABLE_FAILURES
from ..migrations.trigger_cursor import TABLE_SPAWNS
from .spawn import SPAWN_KEY_INPUT, _inputs_of, mark_dispatched, mint_spawned_run, spawn_key
from .targets import SpawnRefused, assert_target_runnable, load_target
from .ticket_scan_block import blocked_keys
from .workflows import RUN_WORKFLOW, TASK_QUEUE

logger = logging.getLogger("agentos.runtime.triggers.failed_run_rerun")

#: Audit ``event_type`` of each button.
EVENT_RERUN = "trigger.ticket.failed_run_rerun"
EVENT_RESOLVED = "trigger.ticket.failed_run_resolved"
#: Part of the spawn key that makes a rerun's key differ from the run it repeats.
RERUN_KEY_PART = "rerun"
RERUN_NOTE = "Đã yêu cầu chạy lại"

_FAILED_RUN_SQL = (
    "SELECT s.origin, s.source_ref, s.item_key, s.item_version, r.workflow_id, r.inputs_json, "
    "r.initiator, r.workspace, r.parent_run_id, r.tenant_id "
    f"FROM {TABLE_SPAWNS} s JOIN runs r ON r.run_id = s.run_id WHERE s.run_id = %s")


class FailureNotOpen(Exception):
    """The row is no longer ``open`` (another click, a newer failure, a manual close)."""


class RerunDispatchFailed(Exception):
    """The run was minted but the durable engine did not accept the start. The row is back to
    ``open``; the minted run is reused by the next click (same key)."""


class TicketScanBlocked(Exception):
    """The ticket's scan is blocked by a rejected approval (an ACTIVE ``ticket_scan_blocks`` row):
    a rerun would bypass that person's "no". Nothing is claimed or minted; the row stays ``open``."""


@dataclass(frozen=True)
class RerunOutcome:
    """``run_id`` = the rerun's run; ``changed`` = this call moved the row to ``rerun_requested``
    (False: a concurrent click already did, to this same run)."""

    run_id: str
    changed: bool


def _failed_run(store: Any, failure: dict[str, Any]) -> dict[str, Any]:
    with store._conn() as conn:
        row = store._fetchone(conn, _FAILED_RUN_SQL, (failure["run_id"],))
    if row is None:
        raise SpawnRefused(f"run {failure['run_id']!r} không có bản ghi sinh ra từ trigger / "
                           "chuyển giao nên không chạy lại được", code="RerunNotRecorded")
    failed = dict(row)
    if failed["tenant_id"] != failure["tenant_id"]:
        raise SpawnRefused("run lỗi thuộc đơn vị khác", code="TargetForbidden")
    return failed


async def _start(client: Any, store: Any, key: str, run_id: str, workflow_id: str,
                 inputs: dict[str, Any], initiator: str) -> None:
    """Start ``RunWorkflow`` for the minted run and stamp the ledger (as ``dispatch_spawned``)."""
    try:
        await client.start_workflow(
            RUN_WORKFLOW, args=[run_id, workflow_id, {**inputs, "initiator": initiator,
                                                      "run_id": run_id}],
            id=run_id, task_queue=TASK_QUEUE,
            id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE)
    except WorkflowAlreadyStartedError:
        pass  # an earlier attempt started it — exactly-once holds, just mark it
    except Exception as exc:  # noqa: BLE001 - re-raised typed; the API answers 503
        logger.warning("rerun %s not started: %s", run_id, exc)
        raise RerunDispatchFailed(type(exc).__name__) from exc
    mark_dispatched(store, [key])


def _claim(store: Any, failure: dict[str, Any], requested_by: str) -> bool:
    """``open`` → ``rerun_requested`` BEFORE anything is minted (one winner, ``rerun_run_id`` set
    by :func:`_point_at`). ``False``: a concurrent click already claimed it (it will reach the same
    run). Any other status ⇒ :class:`FailureNotOpen`."""
    with store._conn() as conn:
        won = store._fetchone(
            conn,
            f"UPDATE {TABLE_FAILURES} SET status = 'rerun_requested', rerun_run_id = NULL, "
            "closed_at = %s, closed_by = %s, close_note = %s "
            "WHERE id = %s AND status = 'open' RETURNING id",
            (store._now(), requested_by, RERUN_NOTE, failure["id"]))
        now = None if won else store._fetchone(
            conn, f"SELECT status FROM {TABLE_FAILURES} WHERE id = %s", (failure["id"],))
    if won is not None:
        return True
    if now and now["status"] == "rerun_requested":
        return False
    raise FailureNotOpen(f"failed-run row {failure['id']} is no longer open")


def _point_at(store: Any, failure: dict[str, Any], run_id: str) -> None:
    """The claimed row waits on ``run_id`` — written BEFORE the start, so the run's own end
    (``auto_run_failure._resolve``) always finds it."""
    with store._conn() as conn:
        store._exec(conn, f"UPDATE {TABLE_FAILURES} SET rerun_run_id = %s "
                          "WHERE id = %s AND status = 'rerun_requested'", (run_id, failure["id"]))


def _unclaim(store: Any, failure: dict[str, Any]) -> None:
    """Back to ``open`` after a mint / start that failed (the person may click again)."""
    with store._conn() as conn:
        store._exec(conn, f"UPDATE {TABLE_FAILURES} SET status = 'open', rerun_run_id = NULL, "
                          "closed_at = NULL, closed_by = NULL, close_note = NULL "
                          "WHERE id = %s AND status = 'rerun_requested'", (failure["id"],))


def _audit(store: Any, event_type: str, failure: dict[str, Any], actor: str, *,
           run_id: str, payload: dict[str, Any]) -> None:
    try:  # a side record: its failure must not undo what the person just did
        store.audit(event_type=event_type, actor=actor, run_id=run_id,
                    tenant_id=failure["tenant_id"],
                    payload={"failure_id": failure["id"], "item_key": failure["item_key"],
                             **payload})
    except Exception as exc:  # noqa: BLE001
        logger.warning("audit %s for failed-run row %s failed: %s", event_type,
                       failure["id"], exc)


async def rerun(store: Any, client: Any, failure: dict[str, Any], *,
                requested_by: str) -> RerunOutcome:
    """Run the failed run's process again for ``failure`` (an ``auto_run_failures`` row, ``open``).

    Raises :class:`SpawnRefused` (target not runnable now: gone, unpublished, credentials not
    ready … — the row stays ``open``), :class:`TicketScanBlocked` (a person rejected the ticket and
    its scan is still blocked — the row stays ``open``), :class:`RerunDispatchFailed` (engine
    refused / down — the row goes back to ``open``) or :class:`FailureNotOpen` (lost a race to a
    different outcome)."""
    from ..activities.handoff import _business_inputs, acting_subject

    failed = _failed_run(store, failure)
    tenant_id = failure["tenant_id"]
    if blocked_keys(store, tenant_id, [failure["item_key"]]):
        raise TicketScanBlocked(f"ticket {failure['item_key']!r} is blocked by a rejection")
    target = load_target(store, failed["workflow_id"])
    stored = _inputs_of(failed["inputs_json"])
    assert_target_runnable(store, target, tenant_id=tenant_id,
                           subject_sub=acting_subject(failed) or target.owner_sub,
                           inputs=_business_inputs(stored))
    origin, item_version = failed["origin"], failed["item_version"] or ""
    key = spawn_key(origin, tenant_id, failed["source_ref"], failed["item_key"], item_version,
                    RERUN_KEY_PART, str(failure["id"]))
    initiator = str(failed["initiator"] or origin)
    claimed = _claim(store, failure, requested_by)
    try:
        spawned = mint_spawned_run(
            store, key=key, tenant_id=tenant_id, origin=origin, source_ref=failed["source_ref"],
            item_key=failed["item_key"], item_version=item_version,
            workflow_id=failed["workflow_id"],
            inputs={**{k: v for k, v in stored.items() if k != SPAWN_KEY_INPUT},
                    "chain": tenant_id},
            initiator=initiator, workspace=str(failed["workspace"] or ""),
            parent_run_id=failed["parent_run_id"])
        if not claimed:      # the concurrent winner points the row at this run and starts it
            return RerunOutcome(spawned.run_id, False)
        _point_at(store, failure, spawned.run_id)
        if not spawned.dispatched:
            await _start(client, store, key, spawned.run_id, spawned.workflow_id,
                         spawned.inputs, initiator)
    except BaseException:
        if claimed:
            _unclaim(store, failure)
        raise
    count("rerun_requested")
    _audit(store, EVENT_RERUN, failure, requested_by, run_id=spawned.run_id,
           payload={"rerun_run_id": spawned.run_id, "failed_run_id": failure["run_id"]})
    return RerunOutcome(spawned.run_id, True)


def resolve_manual(store: Any, failure: dict[str, Any], *, closed_by: str,
                   note: str) -> dict[str, Any]:
    """``open`` → ``resolved_manual`` with who / when / the note. Raises :class:`FailureNotOpen`."""
    with store._conn() as conn:
        row = store._fetchone(
            conn,
            f"UPDATE {TABLE_FAILURES} SET status = 'resolved_manual', closed_at = %s, "
            "closed_by = %s, close_note = %s WHERE id = %s AND status = 'open' "
            "RETURNING closed_by, closed_at",
            (store._now(), closed_by, note, failure["id"]))
    if row is None:
        raise FailureNotOpen(f"failed-run row {failure['id']} is no longer open")
    count("resolved_manual")
    _audit(store, EVENT_RESOLVED, failure, closed_by, run_id=failure["run_id"],
           payload={"note": note})
    return dict(row)


__all__ = ["EVENT_RERUN", "EVENT_RESOLVED", "FailureNotOpen", "RerunDispatchFailed",
           "RerunOutcome", "TicketScanBlocked", "rerun", "resolve_manual"]
