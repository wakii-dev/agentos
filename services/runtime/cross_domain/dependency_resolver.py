"""Domain dependency resolver — topological sort with deadlock detection.

Resolves execution order for cross-domain workflow steps based on declared
dependencies. Supports parallel execution of independent steps.
"""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any


class CyclicDependencyError(Exception):
    """Raised when domain steps form a cycle (deadlock)."""


class DependencyResolver:
    """Topological sort of domain steps with parallel grouping."""

    def __init__(self, steps: list[dict[str, Any]]) -> None:
        """Initialize with step definitions.

        Each step dict must have 'id' and optionally 'depends_on' (list of step IDs).
        """
        self._steps = {s["id"]: s for s in steps}
        self._graph: dict[str, list[str]] = defaultdict(list)
        self._in_degree: dict[str, int] = {s["id"]: 0 for s in steps}

        for step in steps:
            for dep in step.get("depends_on", []):
                if dep in self._steps:
                    self._graph[dep].append(step["id"])
                    self._in_degree[step["id"]] += 1

    def resolve(self) -> list[list[str]]:
        """Return execution groups (parallel batches) in topological order.

        Each inner list contains step IDs that can execute in parallel.
        Raises CyclicDependencyError if a cycle is detected.
        """
        in_degree = dict(self._in_degree)
        queue: deque[str] = deque()
        for node, deg in in_degree.items():
            if deg == 0:
                queue.append(node)

        groups: list[list[str]] = []
        processed = 0

        while queue:
            # All items currently in queue can run in parallel
            batch = list(queue)
            queue.clear()
            groups.append(batch)
            processed += len(batch)

            for node in batch:
                for neighbor in self._graph[node]:
                    in_degree[neighbor] -= 1
                    if in_degree[neighbor] == 0:
                        queue.append(neighbor)

        if processed != len(self._steps):
            remaining = [k for k, v in in_degree.items() if v > 0]
            raise CyclicDependencyError(
                f"Cyclic dependency detected among steps: {remaining}"
            )

        return groups

    def can_parallelize(self, step_a: str, step_b: str) -> bool:
        """Check if two steps can execute in parallel (no dependency between them)."""
        groups = self.resolve()
        for group in groups:
            if step_a in group and step_b in group:
                return True
        return False

    def get_execution_plan(self) -> list[dict[str, Any]]:
        """Return a structured execution plan with parallel/sequential info."""
        groups = self.resolve()
        plan = []
        for i, group in enumerate(groups):
            plan.append({
                "phase": i,
                "parallel": len(group) > 1,
                "steps": [self._steps[sid] for sid in group],
            })
        return plan
