"""Depends_on FRONTIER scheduler for the Temporal ``RunWorkflow`` (MR-N / P1-3).

Moved VERBATIM out of ``services/runtime/workflow.py`` (TD-0580, size ratchet) as a
mixin that ``RunWorkflow`` inherits — the method body, its command issue order and
therefore Temporal replay determinism are unchanged. Imports are stdlib + temporalio
+ the pure ``map_step`` only (sandbox-safe, same as ``workflow.py``); ``_execute_step`` stays on
``RunWorkflow`` and is reached through ``self``.
"""

from __future__ import annotations

import asyncio
from typing import Any

from temporalio import workflow
from temporalio.exceptions import ApplicationError

from .map_step import MAP_COLLECT_KIND, MAP_KIND, collect as _map_collect
from .map_step import run_map_item as _map_item_call  # H6 collect-mode children
from .reject_steps import settle_frontier

# R-09 / Lane F2 — REGISTRY-DRIVEN barrier classification.
#
# A "barrier" is a step that MUST run one-at-a-time (never inside a parallel
# ``asyncio.gather`` batch) because it gates the steps that depend on it: a
# governance gate or human approval can BLOCK/terminate the run, and a parallel
# batch ignores that control signal. ``_is_barrier`` (in ``_run_frontier``) keys
# off THIS set instead of a hand-maintained inline literal so a new
# gate/approval-class executable step type is recognised in ONE place — the pin
# test (``test_barrier_registry.py``) asserts every gate/approval designer kind in
# ``specs.step_vocab`` routes (via ``map_designer_kind``) to a type IN this set, so
# a future executable gate type that is not listed here makes the pin test go RED
# rather than silently lose its serialization under the frontier scheduler.
# ``risky_action`` is a per-step MARKER (``step['risky_action']``), not a step
# *type*, so it is OR-ed in by the predicate separately (see ``_is_barrier``).
BARRIER_STEP_TYPES: frozenset[str] = frozenset({"governance_gate", "approval"})


class FrontierSchedulerMixin:
    """Provides ``_run_frontier``; the host class must define ``_execute_step``."""

    async def _run_frontier(
        self,
        steps: list[dict],
        vars_: dict[str, Any],
        outputs: dict[str, Any],
        *,
        run_id: str,
        inputs: dict,
        guard: "Any",
        fail_loud_refs: bool,
        route_fetch: bool,
        fetch_task_queue: str,
        parallel_enabled: bool = True,
    ) -> str:
        """Schedule steps on the depends_on FRONTIER with true intra-run
        parallelism (MR-N / P1-3). Returns a control signal:
          * ``"break"``  — a barrier approval was rejected (caller falls through to
                           the terminal set_run_status, exactly like the legacy
                           loop's break).
          * ``"return"`` — a barrier governance gate wrote the terminal status
                           (governance reject); the caller returns ``outputs``.
          * ``"done"``   — every step ran; the caller writes the terminal success.

        Determinism rules honoured:
          * adjacency / indegree are PURE dict math (no I/O, no clock, no random).
          * a PARALLELIZABLE batch is dispatched with ``asyncio.gather`` — the SDK
            issues commands in gather START order (deterministic). Each step reads a
            SNAPSHOT of ``vars_`` taken BEFORE the batch (its predecessors are all
            done, so its inputs are stable) and writes into its OWN scratch dict;
            results are MERGED back into the shared ``vars_``/``outputs`` AFTER the
            gather in a STABLE order (original step-array index), so the
            setdefault-flatten order is replay-identical regardless of which
            coroutine finishes first.
          * BARRIER steps (approval / governance_gate / risky_action) run ONE AT A
            TIME after the current parallel batch drains, reusing ``_execute_step``
            verbatim (incl. _await_terminal + set_run_status), so their command
            stream is unchanged. Barrier *type* classification is REGISTRY-DRIVEN via
            the module-level ``BARRIER_STEP_TYPES`` (R-09 / Lane F2).
          * ``parallel_enabled`` (R-10 / R-14, Lane G2 operator KILL-SWITCH): when
            False, the parallelizable batch's coroutines are awaited ONE AT A TIME in
            array order instead of via ``asyncio.gather`` (an operator throttle). The
            flag is FROZEN onto the loaded def (recorded in history), so a REPLAY of a
            given run reads the SAME value, takes the SAME branch, and reproduces ITS
            OWN recorded command stream exactly — so NO ``workflow.patched`` gate is
            needed (a parallel run and a serialized run are different runs with
            different histories; only self-replay must match). The array-order await
            keeps the downstream scratch/merge byte-identical to the parallel path, so
            OUTPUTS match regardless of the flag.
        """
        # Stable original index per step id (for deterministic merge ordering).
        order_index: dict[str, int] = {}
        by_id: dict[str, dict] = {}
        for i, s in enumerate(steps):
            sid = s["id"]
            order_index[sid] = i
            by_id[sid] = s

        # depends_on adjacency filtered to KNOWN step ids only — a stray reference
        # to a non-step id is ignored (it would otherwise deadlock the frontier;
        # build_workflow_definition already filters edges to real nodes).
        all_ids = set(order_index)
        deps: dict[str, list[str]] = {
            s["id"]: [d for d in (s.get("depends_on") or []) if d in all_ids] for s in steps
        }

        done: set[str] = set()

        while len(done) < len(steps):
            # READY = steps whose deps are all done, not yet started. Iterate in
            # ORIGINAL array order so the ready list (and thus gather start order)
            # is deterministic.
            ready = [
                s for s in steps if s["id"] not in done and all(d in done for d in deps[s["id"]])
            ]
            if not ready:
                # No progress possible — a cycle or a dangling dep. The activate-time
                # topo-sort + validate_graph already preclude this; fail loud rather
                # than spin forever.
                remaining = [s["id"] for s in steps if s["id"] not in done]
                raise ApplicationError(
                    "FRONTIER_STUCK: no ready steps but work remains "
                    f"(unsatisfiable depends_on among {remaining})",
                    type="FRONTIER_STUCK",
                    non_retryable=True,
                )

            # teach-recorded R-7 (map / fan-out): ``load_workflow_def`` expanded every map
            # into its children + one ``map_collect`` step under the map's id. The collect
            # is pure dict work over the children's results (no Temporal command), so it
            # runs here as soon as every child is done — "the map is done when all children
            # are done". A ``map`` step that reaches the frontier was NOT expanded: fail
            # loud, never run it as a no-op (that would silently skip the whole fan-out).
            # Only ``kind``-tagged steps take this branch, so a definition without a map
            # issues the same commands in the same order as before (replay-safe).
            map_steps = [s for s in ready if s.get("kind") in (MAP_KIND, MAP_COLLECT_KIND)]
            for s in map_steps:
                if s.get("kind") == MAP_KIND:
                    raise ApplicationError(
                        f"MAP_NOT_EXPANDED: map step {s['id']!r} reached the scheduler "
                        "without its parameter list expanded (load_workflow_def)",
                        type="MAP_NOT_EXPANDED",
                        non_retryable=True,
                    )
                # Bound under the map's id only — never flattened: the collect keys
                # (``parts`` / ``total`` …) would shadow another map's; consumers read
                # ``${<map>.<output>}`` (rewritten at compile, ``map_step``).
                vars_[s["id"]] = outputs[s["id"]] = _map_collect(s, vars_)
                done.add(s["id"])
            if map_steps:
                continue

            # A barrier (approval / governance_gate / risky_action) cannot run
            # concurrently with data steps — it gates them, and (W6 / OQ-3) a
            # risky_action step's pre_action gate can RETURN/terminate the run (block
            # without approval). A parallelizable batch IGNORES the control signal
            # (it assumes "continue" only), so a risky_action step MUST be a barrier
            # — run one-at-a-time so its block "return" is honored (else the protected
            # downstream step would still run). Partition the ready set.
            def _is_barrier(s: dict) -> bool:
                # REGISTRY-DRIVEN (R-09 / Lane F2): the module-level
                # ``BARRIER_STEP_TYPES`` set is the single source for which step
                # *types* gate. ``risky_action`` is a per-step MARKER (not a type),
                # so it is OR-ed in separately.
                return s["type"] in BARRIER_STEP_TYPES or bool(s.get("risky_action"))

            barrier = [s for s in ready if _is_barrier(s)]
            parallelizable = [s for s in ready if not _is_barrier(s)]

            if parallelizable:
                # Snapshot vars_ for the batch's reads (predecessors already merged).
                # Each step writes into its OWN scratch vars/outputs so concurrent
                # mutation can't interleave; merge deterministically afterwards.
                snapshot = dict(vars_)
                batch = sorted(parallelizable, key=lambda s: order_index[s["id"]])
                scratch: list[tuple[dict, dict, dict]] = []
                coros = []
                for s in batch:
                    s_vars = dict(snapshot)
                    s_out: dict[str, Any] = {}
                    scratch.append((s, s_vars, s_out))
                    coros.append(  # H6: a collect-mode map child records its failure
                        _map_item_call(
                            self._execute_step,
                            s,
                            s_vars,
                            s_out,
                            run_id=run_id,
                            inputs=inputs,
                            guard=guard,
                            fail_loud_refs=fail_loud_refs,
                            route_fetch=route_fetch,
                            fetch_task_queue=fetch_task_queue,
                        )
                    )
                if parallel_enabled:
                    # gather start order == batch (array-index) order → deterministic
                    # command issue order. A failing step propagates its exception (the
                    # run-level except records it), exactly like the linear loop.
                    await asyncio.gather(*coros)
                else:
                    # R-10 / R-14 (Lane G2) operator KILL-SWITCH: force-serialize. Await
                    # each batch coroutine ONE AT A TIME in array (batch) order so
                    # independent steps no longer overlap (an operator throttle).
                    #
                    # DETERMINISM: the flag is FROZEN onto the loaded def
                    # (``_parallel_frontier_enabled``, recorded in history by the
                    # load_workflow_def activity), so a REPLAY of THIS run reads the
                    # SAME value and takes the SAME branch → the recorded command
                    # stream (whichever branch produced it) is reproduced exactly. No
                    # ``workflow.patched`` gate is needed: the gate's job is to stop a
                    # run from CHANGING behaviour vs its OWN history, and a frozen-input
                    # branch never does. (A serialized run and a parallel run are
                    # DIFFERENT runs with different histories — that is fine; only
                    # self-replay must match.) The array-order await also keeps the
                    # downstream scratch/merge byte-identical to the parallel path, so
                    # OUTPUTS match. A raising step propagates exactly as under gather.
                    for coro in coros:
                        await coro
                # MERGE in STABLE (array-index) order so the flatten/setdefault order
                # into the shared vars_ is replay-identical. A parallelizable step
                # only ever returns "continue" (no break/return), so we ignore the
                # signal here.
                for s, s_vars, s_out in scratch:
                    sid = s["id"]
                    # The step's own keyed result (vars_[sid]) + any flattened keys
                    # it setdefault-ed: re-apply the SAME merge the step did, but now
                    # against the SHARED vars_ in deterministic order.
                    if sid in s_vars:
                        vars_[sid] = s_vars[sid]
                    for k, v in s_vars.items():
                        if k == sid:
                            continue
                        vars_.setdefault(k, v)
                    for k, v in s_out.items():
                        outputs[k] = v
                    done.add(sid)
                # Re-loop: newly-satisfied steps (incl. barriers) may now be ready.
                continue

            # No parallelizable work ready → run ONE barrier step (lowest original
            # index for determinism), one at a time, against the SHARED vars_ (it
            # may set_run_status / await a human). It can return break/return.
            barrier_step = min(barrier, key=lambda s: order_index[s["id"]])
            ctl = await self._execute_step(
                barrier_step,
                vars_,
                outputs,
                run_id=run_id,
                inputs=inputs,
                guard=guard,
                fail_loud_refs=fail_loud_refs,
                route_fetch=route_fetch,
                fetch_task_queue=fetch_task_queue,
            )
            done.add(barrier_step["id"])
            # #2149: a rejected approval that declares ``on_reject_steps`` does NOT end the
            # frontier — the other pending steps are skipped and its reject steps run next.
            if settle_frontier(barrier_step, ctl, steps, done, vars_, outputs, workflow.patched):
                continue
            if ctl in ("break", "return"):
                return ctl
            # "continue" → proceed; the loop re-derives the ready frontier.

        return "done"
