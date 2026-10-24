"""Compile a skill's ``workflow_call`` op into a ``handoff`` step (T-6, ADR-0093).

Same seam and rules as ``ai/mcp_step.compile_mcp_step`` (the op is the skill's ONLY
op, its skill type must own it, the step keeps its id so downstream ``${<step>.run_id}``
refs, guards and ``depends_on`` keep pointing at it):

    {"type": "ai_generated", "config": {"skill_spec": {"skill_type": "action",
      "operations": [{"kind": "workflow_call", "params": {"target_workflow": "wf_b",
                      "inputs": {"ticket": "${ticket}"}, "item_key": "${ticket.key}"}}]}}}
    →
    {"type": "handoff", "inputs": {"target_workflow": "wf_b",
      "inputs": {"ticket": "${ticket}"}, "item_key": "${ticket.key}"},
     "outputs": ["run_id", "target_workflow"]}

Pure; activate/seed-time only. A step that is already ``type: "handoff"`` (pack data)
is validated the same way.
"""
from __future__ import annotations

from typing import Any

from ..skill_types import skill_type_for_op

OP_KIND = "workflow_call"
STEP_TYPE = "handoff"
OUTPUTS = ["run_id", "target_workflow"]
_KEYS = ("target_workflow", "inputs", "item_key")


class HandoffStepError(ValueError):
    """A ``workflow_call`` / ``handoff`` step that cannot run (build → GRAPH_INVALID)."""


def _handoff_inputs(params: dict[str, Any], where: str) -> dict[str, Any]:
    extra = sorted(set(params) - set(_KEYS))
    if extra:
        raise HandoffStepError(f"{where}: unknown handoff param(s) {extra}")
    target = params.get("target_workflow")
    if not isinstance(target, str) or not target.strip():
        raise HandoffStepError(f"{where}: handoff needs a non-empty 'target_workflow'")
    inputs = params.get("inputs") or {}
    if not isinstance(inputs, dict):
        raise HandoffStepError(f"{where}: handoff 'inputs' must be an object")
    item_key = params.get("item_key") or ""
    if not isinstance(item_key, str):
        raise HandoffStepError(f"{where}: handoff 'item_key' must be a string")
    return {"target_workflow": target.strip(), "inputs": inputs, "item_key": item_key}


def compile_handoff_step(step: dict) -> dict:
    """The ``handoff`` step for a skill step whose only op is ``workflow_call``; a
    stored ``handoff`` step is re-validated; any other step is returned unchanged."""
    where = f"step {step.get('id')!r}"
    if step.get("type") == STEP_TYPE:
        return {**step, "inputs": _handoff_inputs(dict(step.get("inputs") or {}), where),
                "outputs": list(step.get("outputs") or OUTPUTS)}
    spec = (step.get("config") or {}).get("skill_spec")
    if step.get("type") != "ai_generated" or not isinstance(spec, dict):
        return step
    ops = [op for op in (spec.get("operations") or []) if isinstance(op, dict)]
    if not any(op.get("kind") == OP_KIND for op in ops):
        return step
    if len(ops) != 1:
        raise HandoffStepError(
            f"{where}: a workflow_call op must be its skill's only operation "
            f"({len(ops)} found) — split it into separate skills")
    skill_type = str(spec.get("skill_type") or "")
    owner = skill_type_for_op(OP_KIND)
    if owner != skill_type:
        raise HandoffStepError(
            f"{where}: op {OP_KIND!r} belongs to skill_type {owner!r}, not {skill_type!r}")
    compiled = {k: v for k, v in step.items() if k not in ("type", "config", "inputs")}
    compiled.update({
        "type": STEP_TYPE,
        "inputs": _handoff_inputs(dict(ops[0].get("params") or {}), where),
        "outputs": list(OUTPUTS),
        "handoff_origin": {"skill_id": str(spec.get("skill_id") or step.get("id")),
                           "op_id": str(ops[0].get("id") or "")},
    })
    return compiled


def compile_handoff_steps(steps: list[dict]) -> list[dict]:
    """:func:`compile_handoff_step` over a step list (order and ids preserved)."""
    return [compile_handoff_step(s) if isinstance(s, dict) else s for s in steps]


__all__ = ["HandoffStepError", "OP_KIND", "STEP_TYPE", "compile_handoff_step",
           "compile_handoff_steps"]
