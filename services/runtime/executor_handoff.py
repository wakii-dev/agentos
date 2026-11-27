"""``handoff`` steps on the in-process (dev) :class:`~services.runtime.executor.Executor`.

Parity with the Temporal engine (``triggers.workflows.run_handoff_step``, ADR-0093,
factory T-6), reusing the SAME decision body so the two engines cannot drift:

1. ``activities.handoff.start_handoff`` — parent run, loop/depth, target permission,
   credential readiness, input contract, and the exactly-once spawn ledger
   (``spawn_key("handoff", parent_run, step, item_key)``). A refusal raises
   ``targets.SpawnRefused`` ⇒ the step fails loud with the refusal code; nothing runs;
2. the minted child run is started DETACHED on the same executor (Temporal: a child
   workflow with ``ParentClosePolicy.ABANDON``) from the target's stored definition
   (the dev lane's source, ``_run_dispatch_service.start_in_process_run``), then the
   ledger row is marked dispatched — a replayed step returns the same run and starts
   nothing twice;
3. the step result binds as ``${<step>.run_id}`` — ``{run_id, target_workflow,
   handoff: True, reused, reuse_reason?, child_status?}``, the Temporal shape
   (``triggers.workflows.handoff_step_result``, #2239).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.executor_handoff")

#: Detached child runs still in flight (a bare ``create_task`` may be collected).
_CHILDREN: set[asyncio.Task] = set()


def _start_child(executor: Any, spawned: dict[str, Any]) -> asyncio.Task:
    from . import parse_workflow
    from .activities.handoff import INITIATOR
    from .triggers.spawn import mark_dispatched
    from .triggers.targets import load_target

    target = load_target(executor.store, spawned["workflow_id"])
    # The row is the identity (``id``/``name`` may be absent from a stored body).
    wf = parse_workflow({"name": target.id, **target.definition, "id": target.id})
    run_id = str(spawned["run_id"])
    workspace = executor.workspace_root / run_id
    workspace.mkdir(parents=True, exist_ok=True)
    inputs = {**(spawned.get("inputs") or {}), "initiator": INITIATOR, "run_id": run_id}
    task = asyncio.create_task(executor._run(wf, inputs, run_id, workspace, INITIATOR))
    _CHILDREN.add(task)
    task.add_done_callback(_CHILDREN.discard)
    mark_dispatched(executor.store, [str(spawned["spawn_key"])])
    return task


async def run_handoff_step(executor: Any, step: Any, ctx: Any) -> dict[str, Any]:
    """Run one ``handoff`` step of a run on the in-process executor (see module doc)."""
    from .activities.handoff import start_handoff

    from .triggers.workflows import handoff_payload, handoff_step_result

    raw = dict(step.inputs or {})
    resolved = executor._resolve_value(raw, ctx.vars, fail_loud=True)
    # the SAME payload as the Temporal body: allowed_targets + target binding included
    spawned = start_handoff(executor.store, handoff_payload(
        {"id": str(step.id), "inputs": raw}, resolved, run_id=ctx.run_id))
    if not spawned.get("dispatched"):
        _start_child(executor, spawned)
    logger.info("handoff %s/%s → %s run %s", ctx.run_id, step.id, spawned["workflow_id"],
                spawned["run_id"])
    return handoff_step_result(spawned)


async def run_no_handback_tail(executor: Any, run_id: str, vars_: dict[str, Any] | None, *,
                               status: str, error: Any = None, outputs: Any = None,
                               steps: Any = None) -> dict[str, Any] | None:
    """#2517 parity with ``workflow_no_handback.no_handback_tail``: the same decision
    (``specs.no_handback.tail_handoff``) and the same ``start_handoff`` (which refuses the hand
    of a run already ``cancelled``). Never raises: a refusal is logged, the status stands."""
    from .activities.handoff import start_handoff
    from .specs.no_handback import contract_of, reviewed_stop, tail_handoff
    from .triggers.workflows import handoff_payload, handoff_step_result

    contract = contract_of(vars_)
    if not contract:
        return None
    try:
        reviewed = (status == "degraded" and steps is not None   # #2533: same rule as Temporal
                    and reviewed_stop(steps, outputs, vars_))
        tail = tail_handoff(contract, status=status, error=error, results=vars_,
                            reviewed=reviewed)
        if not tail:
            return None
        spawned = start_handoff(executor.store, handoff_payload(tail[0], tail[1], run_id=run_id))
        if not spawned.get("dispatched"):
            _start_child(executor, spawned)
        return handoff_step_result(spawned)
    except Exception as exc:  # noqa: BLE001 - the tail never changes the run's terminal status
        logger.warning("no_handback tail of run %s not handed: %s", run_id, exc)
        return None


async def finish_run_dev(executor: Any, run_id: str, vars_: dict[str, Any] | None, status: str,
                         *, outputs: Any = None, error: Any = None, steps: Any = None) -> None:
    """The dev executor's terminal write, in the Temporal order (``finish_run``): the #2517
    tail first, then ``set_run_status``."""
    await run_no_handback_tail(executor, run_id, vars_, status=status, error=error,
                               outputs=outputs, steps=steps)
    executor.store.set_run_status(run_id, status, outputs=outputs, error=error)


__all__ = ["finish_run_dev", "run_handoff_step", "run_no_handback_tail"]
