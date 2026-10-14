"""Guard: every shipped workflow template must be SAFE under the Temporal frontier
scheduler (``RunWorkflow._run_frontier``).

Background (teams-unified-flow R-08/R-09 hardening, 2026-06-22): the frontier
schedules steps on their ``depends_on`` edges and runs every co-ready step
CONCURRENTLY via ``asyncio.gather``. A template that declares NO ``depends_on``
on ANY step (legacy "array order == execution order" defs) therefore has its
ENTIRE step set become co-ready in the first batch → all steps run in parallel
(transform before fetch, publish before approve) = data corruption + defeated
governance gates. Seven shipped templates were edgeless and were linearized to
their array order (byte-identical to the legacy sequential behavior).

This test fails loudly if a future template reintroduces the hole — either an
edgeless multi-step def, or a barrier (approval / governance_gate / risky_action)
that is not a ``depends_on``-ancestor of every step ordered after it (the same
invariant ``spec_workflow._assert_barriers_are_ancestors`` enforces at activate
time, checked here at the data layer so it cannot ship in a seed template).

Pure-data test — no Postgres / infra required.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"
# Barrier step *types* mirror runtime ``workflow.BARRIER_STEP_TYPES`` /
# ``spec_workflow.BARRIER_STEP_TYPES``. ``risky_action`` is also a per-step marker.
_BARRIER_TYPES = {"approval", "governance_gate", "risky_action"}


def _template_files() -> list[Path]:
    return sorted(p for p in _TEMPLATES_DIR.glob("*.json") if "_schema" not in p.parts[-1])


def _steps(doc: dict) -> list[dict]:
    return doc.get("steps") or doc.get("nodes") or []


def _is_barrier(step: dict) -> bool:
    return step.get("type") in _BARRIER_TYPES or bool(step.get("risky_action"))


def _ancestors(step_id: str, deps: dict[str, list[str]]) -> set[str]:
    seen: set[str] = set()
    stack = list(deps.get(step_id, []))
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(deps.get(cur, []))
    return seen


@pytest.mark.parametrize("path", _template_files(), ids=lambda p: p.name)
def test_template_is_frontier_safe(path: Path) -> None:
    doc = json.loads(path.read_text())
    steps = _steps(doc)
    if len(steps) < 2:
        return  # a single-step def cannot race itself

    # Ordering can be expressed two ways: per-step ``depends_on`` (``steps`` shape,
    # loaded straight into the frontier) OR a top-level ``edges`` array (``nodes``
    # shape, e.g. cross_domain — compiled to depends_on by build_workflow_definition).
    # Merge both so an edge-only def is correctly seen as ordered.
    deps = {s["id"]: list(s.get("depends_on") or []) for s in steps}
    for edge in (doc.get("edges") or []):
        src, tgt = edge.get("source"), edge.get("target")
        if src and tgt in deps:
            deps[tgt].append(src)

    # (1) NOT edgeless: at least one step must declare a depends_on, else the whole
    #     template runs all-parallel in batch 1 under the frontier.
    assert any(deps[s["id"]] for s in steps), (
        f"{path.name}: edgeless multi-step template — every step is co-ready under "
        f"the frontier and runs in parallel (data-flow corruption). Add depends_on "
        f"edges (linearize to the intended order)."
    )

    # (2) Every barrier must be a depends_on-ancestor of every step ordered AFTER it
    #     (the frontier only serializes a gate relative to steps that DECLARE the
    #     dependency — the legacy linear loop's array-order protection is gone).
    ids = [s["id"] for s in steps]
    for bi, step in enumerate(steps):
        if not _is_barrier(step):
            continue
        bid = step["id"]
        for later in ids[bi + 1:]:
            assert bid in _ancestors(later, deps), (
                f"{path.name}: barrier {bid!r} is NOT a depends_on-ancestor of "
                f"{later!r} (which is ordered after it) — under the frontier the "
                f"gated step could run concurrently with / before the gate verdict "
                f"(fail-open). Add a depends_on path {bid} → {later}."
            )
