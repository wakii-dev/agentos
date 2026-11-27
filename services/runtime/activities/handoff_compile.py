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

Dynamic target (OQ-S1a-1): ``target_workflow`` may be ONE ``${<step>.<field>}`` binding
resolved at run time (e.g. the use-case workflow a detect step chose for the ticket).
It then MUST come with ``allowed_targets`` — the explicit list of workflow ids this
step may hand to (the worker's own workflows; lint checks that) — and ``start_handoff_run``
refuses any resolved value outside it (``HandoffTargetNotAllowed``, no default). A
literal target may carry ``allowed_targets`` too; it must then be in the list.

``single_card: true`` (+ ``business_keys``, #2259) opts the step into one open card per
``(tenant, target, item_key)`` — ``handoff_single_card``. Not declared ⇒ the hand as before.
"""
from __future__ import annotations

from typing import Any

from ..skill_types import skill_type_for_op
from ..triggers.handoff_options import OPTION_KEYS
from ..workflow_resolve import _REF_RE

OP_KIND = "workflow_call"
STEP_TYPE = "handoff"
OUTPUTS = ["run_id", "target_workflow"]
_KEYS = ("target_workflow", "inputs", "item_key", "item_version", "allowed_targets",
         *OPTION_KEYS)
ALLOWED = "allowed_targets"


def business_keys_problem(keys: Any) -> str | None:
    """Why a DECLARED ``business_keys`` is malformed, else ``None`` — ONE rule for the compile
    (:func:`_single_card_inputs`), the run-time read (``handoff_single_card.options``) and the
    schema (``operation_kinds.schema.json``: ``minItems: 1``, non-blank items). Absent is not
    declared (every business input is compared); an empty list is refused, never "absent"."""
    if (not isinstance(keys, list) or not keys
            or not all(isinstance(k, str) and k.strip() for k in keys)):
        return "must be a non-empty list of input names"
    return None


def _single_card_inputs(params: dict[str, Any], item_key: str, where: str) -> dict[str, Any]:
    """#2259 (spec ams-w1-02-single-card D-1): ``single_card`` (bool) keeps ONE open card per
    ``(tenant, target, item_key)`` and ``business_keys`` (input names) say what "the same
    proposal" means — see ``handoff_single_card``. Absent ⇒ the pre-#2259 hand, unchanged."""
    out: dict[str, Any] = {}
    single = params.get("single_card")
    if "single_card" in params:
        if not isinstance(single, bool):
            raise HandoffStepError(f"{where}: handoff 'single_card' must be true or false")
        out["single_card"] = single
    if "business_keys" in params:
        keys = params.get("business_keys")
        problem = business_keys_problem(keys)
        if problem:
            raise HandoffStepError(f"{where}: handoff 'business_keys' {problem}")
        if single is not True:
            raise HandoffStepError(f"{where}: 'business_keys' needs 'single_card': true")
        out["business_keys"] = [k.strip() for k in keys]
    if single is True and not item_key.strip():
        raise HandoffStepError(f"{where}: 'single_card' needs an 'item_key' (the card's key)")
    return out


def is_dynamic_target(target: object) -> bool:
    """``True`` when ``target`` is ONE ``${ref}`` binding resolved at run time."""
    return isinstance(target, str) and _REF_RE.fullmatch(target.strip()) is not None


def _allowed_targets(params: dict[str, Any], target: str, where: str) -> list[str] | None:
    """The validated allowlist (``None`` when absent and not needed)."""
    raw = params.get(ALLOWED)
    dynamic = is_dynamic_target(target)
    if raw is None:
        if dynamic:
            raise HandoffStepError(
                f"{where}: a handoff whose target is a binding ({target}) needs "
                f"'{ALLOWED}' — the workflow ids it may hand to (no default)")
        return None
    if not isinstance(raw, list) or not raw:
        raise HandoffStepError(f"{where}: '{ALLOWED}' must be a non-empty list of workflow ids")
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip() or is_dynamic_target(item):
            raise HandoffStepError(f"{where}: '{ALLOWED}' entries are literal workflow ids, "
                                   f"got {item!r}")
        if item.strip() in out:
            raise HandoffStepError(f"{where}: '{ALLOWED}' lists {item!r} twice")
        out.append(item.strip())
    if not dynamic and target not in out:
        raise HandoffStepError(f"{where}: target {target!r} is not in '{ALLOWED}' {out}")
    return out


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
    out = {"target_workflow": target.strip(), "inputs": inputs, "item_key": item_key}
    # #2190: the item's version (an ISO-8601 moment, e.g. Jira ``updated``) — optional;
    # ``start_handoff_run`` hands an item again only when it changed after the old hand.
    if "item_version" in params:
        item_version = params.get("item_version") or ""
        if not isinstance(item_version, str):
            raise HandoffStepError(f"{where}: handoff 'item_version' must be a string")
        out["item_version"] = item_version
    # #2375 R-5: the daily cap on automatic re-hands of a fingerprinted item (handoff_rerun_limit)
    if "rerun_limit_per_day" in params:
        limit = params.get("rerun_limit_per_day")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise HandoffStepError(f"{where}: handoff 'rerun_limit_per_day' must be an "
                                   "integer ≥ 1")
        out["rerun_limit_per_day"] = limit
    out.update(_single_card_inputs(params, item_key, where))
    # #2373: explicit per-step opt-in to re-enter a workflow already in the chain (once).
    if "allow_reentry" in params:
        if not isinstance(params.get("allow_reentry"), bool):
            raise HandoffStepError(f"{where}: handoff 'allow_reentry' must be true or false")
        out["allow_reentry"] = params["allow_reentry"]
    if "rerun_on_target_upgrade" in params:   # #2379: run again when the target was upgraded
        if not isinstance(params.get("rerun_on_target_upgrade"), bool):
            raise HandoffStepError(
                f"{where}: handoff 'rerun_on_target_upgrade' must be true or false")
        out["rerun_on_target_upgrade"] = params["rerun_on_target_upgrade"]
    if "on_no_handback" in params:   # #2517: the child's fallback hand (specs/no_handback)
        from ..specs.no_handback import contract_problem

        problem = contract_problem(params["on_no_handback"])
        if problem:
            raise HandoffStepError(f"{where}: handoff 'on_no_handback' {problem}")
        out["on_no_handback"] = params["on_no_handback"]
    allowed = _allowed_targets(params, target.strip(), where)
    if allowed is not None:
        out[ALLOWED] = allowed
    return out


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


__all__ = ["ALLOWED", "HandoffStepError", "OP_KIND", "STEP_TYPE", "business_keys_problem",
           "compile_handoff_step", "compile_handoff_steps", "is_dynamic_target"]
