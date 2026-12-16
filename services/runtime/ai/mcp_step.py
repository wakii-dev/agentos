"""Compile a skill's MCP op into an ``mcp_call`` activity step (spec mcp-enablement R-1).

Harness mapping (rules §0): **Orchestration** — the build seam that turns "this skill
reads from / writes to a company system through an MCP tool" into the existing
``mcp_call`` activity (``activities/mcp_call.py``). No second caller: the activity, its
policy intersection, idempotency ledger, redaction and audit stay exactly as they are.

The two sides (ADR-0073, op-family stays 1:1)
---------------------------------------------
* read  — a ``fetch`` skill whose op is ``{"kind": "fetch", "params": {"source": "mcp",
  "server", "tool", "arguments"?, "idempotency"?, "keep_items"?, "on_tool_error"?}}``
  (OQ-6: L0; ``keep_items`` = the answer items the read may keep, ``tools/mcp_keep_items``;
  ``on_tool_error`` = a failure degrades, ``tools/mcp_soft_read``; ``redact_items`` = item
  fields masked at the hub, ``tools/mcp_redact_items``);
* write — an ``action`` skill whose op is ``{"kind": "tool_call", "params": {"server",
  "tool", "arguments"?}}`` (effective level ``max(tool, L3)``, approval required —
  ``tools/mcp_gate`` proves it on every activate path).

Why the skill step is REPLACED, not preceded (unlike ``ai/device_step``)
------------------------------------------------------------------------
A device recording downloads a FILE that the skill's own transform ops then clean, so
the skill keeps running in the interpreter after its machine step. An MCP tool returns a
JSON object that IS the step's result, and an MCP skill has nothing else to run: its
op-family holds one kind (``fetch`` / ``tool_call``). So the ``ai_generated`` step whose
only op is the MCP op becomes the ``mcp_call`` step under the SAME id — downstream
``${<step>.<field>}`` references, guards and approvals keep pointing at it. A skill that
mixes an MCP op with other ops fails the build (split it into two skills).

Bindings
--------
``arguments`` values are bound by the engine's ``${ref}`` substitution (run inputs,
``${initiator}``, upstream ``${step.field}``). A ``{{runtime.<key>}}`` placeholder — the
spelling a recording uses for "the run input named <key>" (``activities/
recording_fetch.py`` forwards each run input under its own name) — is rewritten to
``${<key>}`` so it binds to the SAME run input, through the ONE substitution the engine
already performs. Each such ``<key>`` — and every input the skill step was wired with
(its declared skill inputs) — is kept as a top-level ``${<key>}`` input of the compiled
step, so ``spec_workflow.derive_run_inputs`` surfaces it on the run form exactly as it
does for an interpreter skill (``mcp_call`` reads only its own keys; the rest are
inert). ``run_id`` is NOT emitted: every activity context carries it
(``workflow.py`` stamps ``_run_id``; ``executor.py`` ctx), and a ``${run_id}`` input
would be mis-surfaced as a value the user must type.

``server`` / ``tool`` of a READ may each be ONE ``${…}`` (e.g. ``${item.server}`` of a
step ``for_each`` over a table of sources) that the engine resolves at run time, only
with a literal ``allowed_targets: [{server, tool}]`` (``tools/mcp_targets``; spec
ams-log-trace-multi-chain R-6). The binding stays a ``${…}`` in the compiled inputs and
the list is copied beside it; ``mcp_call`` refuses a resolved pair outside it. A usage
(workflow step ``params``) fills a binding or the list only through a slot the
definition declares (``${<input>}``, ``workforce_seed.skill_library.apply_params``) —
never by overriding a literal.
"""
from __future__ import annotations

import re
from typing import Any

from ..skill_types import skill_type_for_op
from ..tools.mcp_gate import MCP_ACTIVITY, MCP_OP_EFFECTS, MCP_ORIGIN_KEY
from ..tools.mcp_absent_on import ABSENT_ON_KEY
from ..tools.mcp_absent_on import problem as absent_on_problem
from ..tools.mcp_keep_items import KEEP_ITEMS_KEY
from ..tools.mcp_keep_items import problems as keep_items_problems
from ..tools.mcp_redact_items import REDACT_ITEMS_KEY
from ..tools.mcp_redact_items import problems as redact_items_problems
from ..tools.mcp_soft_read import ON_ERROR_KEY
from ..tools.mcp_soft_read import problem as on_error_problem
from ..tools.mcp_targets import ALLOWED_TARGETS_KEY, target_problems

#: Default ledger class per side: a read is ledgered per call, a write de-duplicated
#: per (run, step) — the ``mcp_server_tools`` CHECK forbids a write without it.
_DEFAULT_IDEMPOTENCY = {"read": "none", "write": "run_step"}

_RUNTIME_REF = re.compile(r"\{\{\s*runtime\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")

#: Every input ``activities/mcp_call.py`` reads. A wired skill input may not carry
#: one: the compiler owns the call's own keys, and identity/tenant/level keys
#: (``tenant_id``, ``principal_token``, ``worker_id``, ``delegation_level``, ``run_id``)
#: must never become values a run form — i.e. a user — can supply.
_MCP_INPUT_KEYS = ("step_id", "server", "tool", "idempotency", "arguments", "run_id",
                   "tenant_id", "_tenant_id", "worker_id", "principal_token",
                   "delegation_level", "usage_id", "keep_items", "_item_actor_sub", "_item_actor_fallback",
                   ON_ERROR_KEY, ABSENT_ON_KEY,
                   REDACT_ITEMS_KEY, ALLOWED_TARGETS_KEY)


class McpStepError(ValueError):
    """A skill whose MCP op cannot become a runnable step (build → GRAPH_INVALID)."""


def is_mcp_op(op: Any) -> bool:
    """True for the read side (``fetch`` + ``source="mcp"``) or the write side
    (``tool_call``) of an MCP tool. A ``tool_call`` with ``source="recording"`` is the
    OTHER write shape — a form submitted through a recording (R-8, ``ai/device_step``)."""
    if not isinstance(op, dict):
        return False
    source = (op.get("params") or {}).get("source")
    if op.get("kind") == "tool_call":
        return source != "recording"
    return op.get("kind") == "fetch" and source == "mcp"


def bind_runtime_refs(value: Any) -> Any:
    """``{{runtime.<key>}}`` → ``${<key>}`` in every string of ``value`` (pure)."""
    if isinstance(value, str):
        return _RUNTIME_REF.sub(lambda m: "${" + m.group(1) + "}", value)
    if isinstance(value, dict):
        return {k: bind_runtime_refs(v) for k, v in value.items()}
    if isinstance(value, list):
        return [bind_runtime_refs(v) for v in value]
    return value


def runtime_ref_keys(value: Any) -> list[str]:
    """Every ``<key>`` of a ``{{runtime.<key>}}`` in ``value``, first-seen order."""
    seen: list[str] = []

    def _walk(v: Any) -> None:
        if isinstance(v, str):
            seen.extend(k for k in _RUNTIME_REF.findall(v) if k not in seen)
        elif isinstance(v, dict):
            for item in v.values():
                _walk(item)
        elif isinstance(v, list):
            for item in v:
                _walk(item)

    _walk(value)
    return seen


def _carried_inputs(step: dict, arguments: dict, where: str) -> dict[str, Any]:
    carried = dict(step.get("inputs") or {}) if isinstance(step.get("inputs"), dict) else {}
    for key in runtime_ref_keys(arguments):
        carried.setdefault(key, "${" + key + "}")
    clash = sorted(set(carried) & set(_MCP_INPUT_KEYS))
    if clash:
        raise McpStepError(f"{where}: skill input(s) {clash} are reserved by the tool call")
    return carried


def _required_name(params: dict, key: str, where: str) -> str:
    value = params.get(key)
    if not isinstance(value, str) or not value.strip():
        raise McpStepError(f"{where}: MCP op needs a non-empty {key!r}")
    return value.strip()


def _keep_items(params: dict, effects: str, where: str) -> dict | None:
    """The read op's declared ``keep_items`` (``tools/mcp_keep_items``), checked here so a
    bad one fails the build, never the call. A write keeps what the system answered."""
    keep = params.get(KEEP_ITEMS_KEY)
    if keep is None:
        return None
    if effects != "read":
        raise McpStepError(f"{where}: keep_items applies to a READ tool op only")
    issues = keep_items_problems(keep)
    if issues:
        raise McpStepError(f"{where}: " + "; ".join(issues))
    return keep


def _on_error(params: dict, effects: str, where: str) -> str | None:
    """The read op's declared ``on_tool_error`` (``tools/mcp_soft_read``), checked at build."""
    value = params.get(ON_ERROR_KEY)
    if value is None:
        return None
    if effects != "read":
        raise McpStepError(f"{where}: {ON_ERROR_KEY} applies to a READ tool op only")
    issue = on_error_problem(value)
    if issue:
        raise McpStepError(f"{where}: {issue}")
    return value


def _absent_on(params: dict, effects: str, where: str) -> list[str] | None:
    """The read op's declared ``absent_on`` (``tools/mcp_absent_on``), checked at build."""
    value = params.get(ABSENT_ON_KEY)
    if value is None:
        return None
    if effects != "read":
        raise McpStepError(f"{where}: {ABSENT_ON_KEY} applies to a READ tool op only")
    issue = absent_on_problem(value)
    if issue:
        raise McpStepError(f"{where}: {issue}")
    return value


def _redact_items(params: dict, effects: str, where: str) -> dict | None:
    """The read op's declared ``redact_items`` (``tools/mcp_redact_items``), checked at build."""
    declared = params.get(REDACT_ITEMS_KEY)
    if declared is None:
        return None
    if effects != "read":
        raise McpStepError(f"{where}: {REDACT_ITEMS_KEY} applies to a READ tool op only")
    issues = redact_items_problems(declared)
    if issues:
        raise McpStepError(f"{where}: " + "; ".join(issues))
    return declared


def compile_mcp_step(step: dict) -> dict:
    """The ``mcp_call`` step for an ``ai_generated`` step whose skill runs an MCP op;
    any other step is returned unchanged (same object)."""
    spec = (step.get("config") or {}).get("skill_spec")
    if step.get("type") != "ai_generated" or not isinstance(spec, dict):
        return step
    ops = [op for op in (spec.get("operations") or []) if isinstance(op, dict)]
    mcp_ops = [op for op in ops if is_mcp_op(op)]
    if not mcp_ops:
        return step
    step_id = str(step.get("id"))
    where = f"step {step_id!r}"
    if len(ops) != 1:
        raise McpStepError(
            f"{where}: an MCP tool op must be its skill's only operation "
            f"({len(ops)} found) — split it into separate skills")
    op = mcp_ops[0]
    op_kind = str(op.get("kind"))
    skill_type = str(spec.get("skill_type") or "")
    owner = skill_type_for_op(op_kind)
    if owner != skill_type:
        raise McpStepError(
            f"{where}: op {op_kind!r} belongs to skill_type {owner!r}, not {skill_type!r}")
    params = op.get("params") or {}
    effects = MCP_OP_EFFECTS[op_kind]
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise McpStepError(f"{where}: MCP op 'arguments' must be an object")
    idempotency = params.get("idempotency") or _DEFAULT_IDEMPOTENCY[effects]
    if effects == "write" and idempotency != "run_step":
        raise McpStepError(f"{where}: a write tool call must use idempotency 'run_step'")
    keep = _keep_items(params, effects, where)
    on_error = _on_error(params, effects, where)
    absent_on = _absent_on(params, effects, where)
    redact = _redact_items(params, effects, where)
    target_issues = target_problems(params, effects=effects)
    if target_issues:
        raise McpStepError(f"{where}: " + "; ".join(target_issues))
    allowed = params.get(ALLOWED_TARGETS_KEY)
    # #2167 R-4: the usage's declared argument constraints stay on the compiled step's
    # config, where the precheck and the hub write guard read them (tools/option_exclusions)
    constraints = (step.get("config") or {}).get("input_constraints")
    compiled = {k: v for k, v in step.items() if k not in ("type", "config", "inputs")}
    if constraints is not None:
        compiled["config"] = {"input_constraints": constraints}
    compiled.update({
        "type": "activity",
        "activity": MCP_ACTIVITY,
        "inputs": {
            **_carried_inputs(step, arguments, where),
            "step_id": step_id,
            "server": _required_name(params, "server", where),
            "tool": _required_name(params, "tool", where),
            "idempotency": idempotency,
            # What the R-5 gate proved this step to be; mcp_call refuses a "read" whose
            # tool has since become a write (review Pass 2).
            "compiled_effects": effects,
            "arguments": bind_runtime_refs(arguments),
            # Items of the answer the read keeps (data minimisation, applied AT THE HUB
            # before the ledger/audit/step output — tools/mcp_keep_items).
            **({KEEP_ITEMS_KEY: keep} if keep is not None else {}),
            # A failure of this read degrades instead of failing the run (tools/mcp_soft_read).
            **({ON_ERROR_KEY: on_error} if on_error is not None else {}),
            # Refusals of the system that mean "nothing found" for this read (tools/mcp_absent_on).
            **({ABSENT_ON_KEY: absent_on} if absent_on is not None else {}),
            # Free-text item fields masked AT THE HUB (tools/mcp_redact_items).
            **({REDACT_ITEMS_KEY: redact} if redact is not None else {}),
            # The pairs a run-time ``${…}`` server/tool may resolve to (tools/mcp_targets).
            **({ALLOWED_TARGETS_KEY: allowed} if allowed is not None else {}),
        },
        "outputs": [str(o["name"]) for o in (spec.get("outputs") or [])
                    if isinstance(o, dict) and o.get("name")],
        MCP_ORIGIN_KEY: {"skill_id": str(spec.get("skill_id") or step_id),
                         "skill_type": skill_type, "op_id": str(op.get("id") or ""),
                         "op_kind": op_kind},
    })
    return compiled


def compile_mcp_steps(steps: list[dict]) -> list[dict]:
    """:func:`compile_mcp_step` over a step list (order and ids preserved)."""
    return [compile_mcp_step(s) if isinstance(s, dict) else s for s in steps]


__all__ = ["McpStepError", "bind_runtime_refs", "compile_mcp_step",
           "compile_mcp_steps", "is_mcp_op", "runtime_ref_keys"]
