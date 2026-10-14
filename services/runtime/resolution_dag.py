"""Pure planning helpers for ER-3 scoped re-execution.

The planner deliberately accepts the persisted workflow JSON rather than runtime
objects.  This keeps the Temporal workflow deterministic and makes the frozen
definition returned by the planning activity the sole graph authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping


class ResolutionPlanError(ValueError):
    """The persisted workflow cannot be executed safely as a scoped closure."""


@dataclass(frozen=True)
class ScopedPlan:
    steps: tuple[Mapping[str, Any], ...]
    dependencies: Mapping[str, tuple[str, ...]]

    @property
    def step_ids(self) -> tuple[str, ...]:
        return tuple(str(step["id"]) for step in self.steps)


def plan_scoped_closure(
    definition: Mapping[str, Any],
    producing_step_ids: Iterable[str],
    *,
    supported_types: frozenset[str] = frozenset({"ai_generated"}),
) -> ScopedPlan:
    """Return producing nodes plus their complete transitive downstream closure.

    Definitions with no explicit ``depends_on`` anywhere retain the canonical v1
    linear fallback used by :class:`DAGScheduler`.  A mixed v2 definition treats a
    missing/None ``depends_on`` as a root.  Unsupported executable types fail closed
    before any activity is dispatched.
    """
    raw_steps = definition.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ResolutionPlanError("workflow has no executable steps")

    ordered: list[Mapping[str, Any]] = []
    by_id: dict[str, Mapping[str, Any]] = {}
    for raw in raw_steps:
        if not isinstance(raw, Mapping):
            raise ResolutionPlanError("workflow step must be an object")
        step_id = raw.get("id")
        if not isinstance(step_id, str) or not step_id.strip():
            raise ResolutionPlanError("workflow step id is required")
        if step_id in by_id:
            raise ResolutionPlanError(f"duplicate workflow step id: {step_id}")
        by_id[step_id] = raw
        ordered.append(raw)

    explicit = any(step.get("depends_on") is not None for step in ordered)
    dependencies: dict[str, tuple[str, ...]] = {}
    children: dict[str, list[str]] = {step_id: [] for step_id in by_id}
    for index, step in enumerate(ordered):
        step_id = str(step["id"])
        raw_deps = step.get("depends_on")
        if raw_deps is None:
            deps = () if explicit or index == 0 else (str(ordered[index - 1]["id"]),)
        else:
            if not isinstance(raw_deps, list) or any(not isinstance(dep, str) for dep in raw_deps):
                raise ResolutionPlanError(f"invalid depends_on for step {step_id}")
            deps = tuple(dict.fromkeys(raw_deps))
        for dep in deps:
            if dep not in by_id:
                raise ResolutionPlanError(f"step {step_id} depends on missing step {dep}")
            if dep == step_id:
                raise ResolutionPlanError(f"cycle detected at step {step_id}")
            children[dep].append(step_id)
        dependencies[step_id] = deps

    _assert_acyclic(tuple(by_id), dependencies, children)
    roots = tuple(dict.fromkeys(producing_step_ids))
    if not roots:
        raise ResolutionPlanError("at least one producing step is required")
    missing = [step_id for step_id in roots if step_id not in by_id]
    if missing:
        raise ResolutionPlanError(f"producing step not found: {missing[0]}")

    closure = set(roots)
    frontier = list(roots)
    while frontier:
        parent = frontier.pop(0)
        for child in children[parent]:
            if child not in closure:
                closure.add(child)
                frontier.append(child)

    selected = tuple(step for step in ordered if str(step["id"]) in closure)
    for step in selected:
        step_type = step.get("type")
        if step_type not in supported_types:
            raise ResolutionPlanError(
                f"unsupported scoped re-execution step type: {step_type!r}"
            )
        if step.get("risky_action"):
            raise ResolutionPlanError("risky action cannot run in resolution closure")

    # Only dependencies inside the closure are scheduled. Dependencies outside it
    # are immutable snapshots and must be supplied/verified by the planning activity.
    selected_deps = {
        step_id: tuple(dep for dep in dependencies[step_id] if dep in closure)
        for step_id in (str(step["id"]) for step in selected)
    }
    return ScopedPlan(selected, selected_deps)


def _assert_acyclic(
    step_ids: tuple[str, ...],
    dependencies: Mapping[str, tuple[str, ...]],
    children: Mapping[str, list[str]],
) -> None:
    degree = {step_id: len(dependencies[step_id]) for step_id in step_ids}
    ready = [step_id for step_id in step_ids if degree[step_id] == 0]
    visited = 0
    while ready:
        parent = ready.pop(0)
        visited += 1
        for child in children[parent]:
            degree[child] -= 1
            if degree[child] == 0:
                ready.append(child)
    if visited != len(step_ids):
        raise ResolutionPlanError("workflow dependency graph contains a cycle")
