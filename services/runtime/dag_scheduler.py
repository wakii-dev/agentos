"""DAG-aware parallel workflow scheduler.

Builds dependency graph from steps[].depends_on, performs topological sort
(Kahn's algorithm with cycle detection), dispatches ready nodes concurrently
via asyncio.gather, propagates blocked status downstream on failure, and
allows independent branches to continue.

v1 backward-compat: steps without depends_on depend on the immediately
preceding step in JSON order (linear chain).
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any, Callable, Awaitable

from .dsl import WorkflowDefinition, WorkflowStep
from .executor_governance import _ApprovalRejected, GovernanceDenied
from .map_step import MAP_COLLECT_KIND, MAP_KIND
from .reject_steps import reject_step_ids, skip_record

logger = logging.getLogger("agentos.dag_scheduler")

# MR-H (Hazard-3): governance/approval CONTROL exceptions that must NOT be
# treated as a per-node FAILURE inside the scheduler. They are terminal-run
# signals — re-raised out of ``DAGScheduler.run`` so ``_run_dag``'s dedicated
# handlers record the SAME terminal status as the linear-dev and Temporal
# engines (parity). ``_ApprovalRejected`` (escalate/approval reject) →
# succeeded-with-rejected_step; ``GovernanceDenied`` (deny) → failed-with-reason.
_ControlSignal = (_ApprovalRejected, GovernanceDenied)


class NodeStatus:
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    WAITING = "waiting"  # human approval pause
    SKIPPED = "skipped"


class DAGNode:
    __slots__ = ("step", "status", "result", "error", "start_time", "end_time")

    def __init__(self, step: WorkflowStep):
        self.step = step
        self.status = NodeStatus.PENDING
        self.result: Any = None
        self.error: str | None = None
        self.start_time: float | None = None
        self.end_time: float | None = None


class DAGScheduler:
    """Parallel DAG scheduler for workflow execution."""

    def __init__(
        self,
        wf: WorkflowDefinition,
        step_executor: Callable[[WorkflowStep], Awaitable[dict | None]],
    ):
        self.wf = wf
        self._step_executor = step_executor
        self.nodes: dict[str, DAGNode] = {}
        #: ``(approval step id, reason)`` of a rejected approval that declared
        #: ``on_reject_steps`` (#2149): the run ends rejected once its reject steps finish.
        self.rejected: tuple[str, str] | None = None
        self.graph: dict[str, list[str]] = defaultdict(list)  # parent -> children
        self.reverse_graph: dict[str, list[str]] = defaultdict(list)  # child -> parents
        self._build_graph()

    def _build_graph(self) -> None:
        """Build DAG from steps. v1 compat: no depends_on → linear chain."""
        steps = self.wf.steps
        # teach-recorded R-7: a map (fan-out) step is expanded from DATA (its param set)
        # when the Temporal run loads its definition, and its collect step is bound by
        # the frontier (``workflow_frontier``). This in-process engine has neither, so a
        # map here would run as a silent no-op — refuse it by name instead.
        for step in steps:
            kind = (getattr(step, "model_extra", None) or {}).get("kind")
            if kind in (MAP_KIND, MAP_COLLECT_KIND):
                raise ValueError(
                    f"step {step.id!r} is a {kind!r} step — map (fan-out) steps run on the "
                    "Temporal engine only (their rows are expanded at run start)")
        has_any_depends_on = any(s.depends_on is not None for s in steps)

        for step in steps:
            self.nodes[step.id] = DAGNode(step)

        for i, step in enumerate(steps):
            if step.depends_on is not None:
                # v2: explicit depends_on
                for dep in step.depends_on:
                    self.graph[dep].append(step.id)
                    self.reverse_graph[step.id].append(dep)
            elif has_any_depends_on:
                # v2 template but this step has no depends_on → root node (no deps)
                pass
            else:
                # v1: no depends_on anywhere → linear chain
                if i > 0:
                    prev_id = steps[i - 1].id
                    self.graph[prev_id].append(step.id)
                    self.reverse_graph[step.id].append(prev_id)

    def _get_ready_set(self) -> list[str]:
        """Return node IDs whose all deps are succeeded and node is pending."""
        ready = []
        for node_id, node in self.nodes.items():
            if node.status != NodeStatus.PENDING:
                continue
            deps = self.reverse_graph[node_id]
            if not deps:
                ready.append(node_id)
            elif all(self.nodes[d].status == NodeStatus.SUCCEEDED for d in deps):
                ready.append(node_id)
        return ready

    def _propagate_blocked(self, failed_id: str) -> None:
        """Mark all transitive downstream of failed_id as blocked if they
        cannot run (all paths go through the failed node)."""
        # BFS downstream
        queue = list(self.graph[failed_id])
        while queue:
            child_id = queue.pop(0)
            child = self.nodes[child_id]
            if child.status not in (NodeStatus.PENDING,):
                continue
            # A child is blocked if ANY of its deps is failed/blocked
            deps = self.reverse_graph[child_id]
            if any(self.nodes[d].status in (NodeStatus.FAILED, NodeStatus.BLOCKED) for d in deps):
                child.status = NodeStatus.BLOCKED
                child.error = f"blocked by upstream failure: {failed_id}"
                queue.extend(self.graph[child_id])

    def _settle_approval(self, node: DAGNode) -> None:
        """#2149: an approval with ``on_reject_steps`` finished. Rejected ⇒ every pending
        step except its reject steps is skipped (the reject steps then run on the normal
        ready-set); otherwise its reject steps are skipped. Same rule as the Temporal
        frontier (``reject_steps.settle_frontier``)."""
        ids = set(reject_step_ids(node.step))
        if not ids:
            return
        res = node.result if isinstance(node.result, dict) else {}
        rejected = res.get("status") == "rejected"
        if rejected:
            self.rejected = (node.step.id, str(res.get("comment") or "rejected"))
        for nid, other in self.nodes.items():
            if other.status != NodeStatus.PENDING or nid == node.step.id:
                continue
            if (rejected and nid not in ids) or (not rejected and nid in ids):
                other.status = NodeStatus.SKIPPED
                other.error = skip_record(node.step.id, rejected)["reason"]

    async def run(self) -> str:
        """Execute the DAG. Returns final run status."""
        running_tasks: dict[str, asyncio.Task] = {}

        while True:
            ready = self._get_ready_set()

            # Dispatch all ready nodes
            for node_id in ready:
                node = self.nodes[node_id]
                node.status = NodeStatus.RUNNING
                node.start_time = time.time()
                task = asyncio.create_task(self._execute_node(node_id))
                running_tasks[node_id] = task

            if not running_tasks:
                break

            # Wait for at least one to finish
            done, _ = await asyncio.wait(
                running_tasks.values(), return_when=asyncio.FIRST_COMPLETED
            )

            # Process finished tasks
            for finished_task in done:
                # Find which node this task belongs to
                finished_id = None
                for nid, t in running_tasks.items():
                    if t is finished_task:
                        finished_id = nid
                        break
                if finished_id is None:
                    continue

                del running_tasks[finished_id]
                node = self.nodes[finished_id]
                node.end_time = time.time()

                try:
                    result = finished_task.result()
                    node.result = result
                    if node.status == NodeStatus.WAITING:
                        # Approval step — stays waiting, will be re-dispatched
                        pass
                    elif node.status != NodeStatus.SUCCEEDED:
                        node.status = NodeStatus.SUCCEEDED
                        self._settle_approval(node)
                except _ControlSignal:
                    # MR-H (Hazard-3) parity: a governance/approval CONTROL
                    # exception (``_ApprovalRejected`` / ``GovernanceDenied``) is
                    # NOT a node failure — it is a terminal-run signal that must
                    # propagate OUT of the scheduler so ``_run_dag``'s dedicated
                    # handlers record the SAME terminal status the linear-dev and
                    # Temporal engines record (escalate/approval reject →
                    # succeeded-with-rejected_step; deny → failed-with-reason).
                    # The generic ``except Exception`` below would otherwise
                    # swallow it into a node FAILED status, making a DAG run's
                    # reject/deny terminal label diverge from the other two
                    # engines. Cancel any still-running sibling tasks first so we
                    # do not leak orphaned coroutines on the early exit.
                    node.status = NodeStatus.FAILED
                    node.error = str(finished_task.exception())
                    for nid, t in list(running_tasks.items()):
                        if not t.done():
                            t.cancel()
                    for t in list(running_tasks.values()):
                        try:
                            await t
                        except (asyncio.CancelledError, Exception):
                            pass
                    raise
                except Exception as exc:
                    node.status = NodeStatus.FAILED
                    node.error = str(exc)
                    self._propagate_blocked(finished_id)

        # Determine final status
        statuses = [n.status for n in self.nodes.values()]
        if self.rejected and not any(
                s in (NodeStatus.FAILED, NodeStatus.BLOCKED) for s in statuses):
            # #2149: the reject steps ran; the run still ends rejected (like a plain reject).
            raise _ApprovalRejected(step_id=self.rejected[0], reason=self.rejected[1])
        if all(s in (NodeStatus.SUCCEEDED, NodeStatus.SKIPPED) for s in statuses):
            return "succeeded"
        if all(s in (NodeStatus.FAILED, NodeStatus.BLOCKED) for s in statuses):
            return "failed"
        if NodeStatus.WAITING in statuses:
            return "waiting"
        return "partial_failure"

    async def _execute_node(self, node_id: str) -> dict | None:
        """Execute a single node via the step_executor callback."""
        node = self.nodes[node_id]
        return await self._step_executor(node.step)
