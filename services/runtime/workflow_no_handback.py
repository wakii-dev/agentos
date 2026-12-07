"""The terminal write of ``RunWorkflow`` + the #2517 ``on_no_handback`` tail before it.

``finish_run`` is the ONE place the run body writes its terminal status: the end of the steps
(succeeded / degraded / partially_failed), both failure branches, the pre-action block and the
governance reject (``succeeded`` + ``rejected_step``). A cancelled run is never written here
(the cancel route owns ``cancelled``); a cancellation that surfaced as a failure
(``workflow_step_policy.is_cancellation``) is written with ``vars_=None`` ⇒ no tail, and
``start_handoff`` refuses a ``_no_handback`` hand whose run is already ``cancelled`` (any engine,
any path — e.g. a ``for_each`` item that turned the cancel into an item error). Before that write, a run that carries ``_handoff.on_no_handback``
(stamped by ``start_handoff``) and handed nothing to the contract's targets makes the fallback
hand through the ordinary hand-off path (``triggers.workflows.run_handoff_step``: same activity,
same exactly-once ledger, detached child). Decision: ``specs.no_handback.tail_handoff`` (pure).

Determinism: ``workflow.patched(PATCH)`` is asked only when the contract is present, so a history
recorded before this change (no contract on any run) replays byte-identically; the terminal
``set_run_status`` command is unchanged. Rollback caveat: a run that recorded the patch marker
must not be replayed by a worker WITHOUT this code (Temporal fails the task on an unknown marker)
— roll back only after such runs ended, or keep the patch-aware code. A refused or failed tail is logged and the run status is
written as decided — the tail can never change how the run ended.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Mapping, Sequence

from temporalio import workflow
from temporalio.exceptions import CancelledError

from .specs.no_handback import PATCH, REVIEW_PATCH, contract_of, reviewed_stop, tail_handoff
from .triggers.workflows import run_handoff_step
from .workflow_step_policy import is_cancellation


async def no_handback_tail(run_id: str, decided: Sequence[Any],
                           vars_: Mapping[str, Any] | None,
                           steps: Sequence[Any] | None = None) -> dict[str, Any] | None:
    """Run the fallback hand when due; ``None`` when not due or when it failed (logged)."""
    contract = contract_of(vars_)
    if not contract or not workflow.patched(PATCH):
        return None
    status, error = str(decided[0]), decided[2] if len(decided) > 2 else None
    # #2533: a degraded stop that opened a «Cần xử lý» row was handed to a person (new patch,
    # asked only here, so an older history replays unchanged)
    reviewed = (status == "degraded" and steps is not None and workflow.patched(REVIEW_PATCH)
                and reviewed_stop(steps, decided[1] if len(decided) > 1 else None, vars_))
    try:
        tail = tail_handoff(contract, status=status, error=error, results=vars_,
                            reviewed=reviewed)
        return await run_handoff_step(tail[0], tail[1], run_id=run_id) if tail else None
    except CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - the tail never changes the run's terminal status
        if is_cancellation(exc):  # a cancel delivered during the hand (ActivityError cause)
            raise
        workflow.logger.warning("no_handback tail of run %s not handed: %s", run_id,
                                type(exc).__name__)
        return None


async def finish_run(run_id: str, decided: Sequence[Any],
                     vars_: Mapping[str, Any] | None,
                     steps: Sequence[Any] | None = None) -> None:
    """The #2517 tail, then the terminal ``set_run_status`` (``decided`` = status, outputs,
    error — the args the run body always wrote)."""
    await no_handback_tail(run_id, decided, vars_, steps)
    await workflow.execute_activity(
        "set_run_status", args=[run_id, *decided],
        start_to_close_timeout=timedelta(seconds=30))


__all__ = ["finish_run", "no_handback_tail"]
