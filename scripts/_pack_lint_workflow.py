"""Workflow-level governance checks of ``scripts/pack_lint.py`` (factory T-3).

Input is the COMPILED definition (``loader.published_definition`` over the resolved
usages), i.e. exactly what the seed would publish, judged against the MCP catalog
(``dwf_catalog``) and the tool contracts (mock fixtures) — not against the pack's own
declarations, which the author controls.
"""
from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from _pack_lint_checks import TODO_MARKERS, Finding, is_v2

from services.runtime.ai.responsible_ai_check import validate_checklist
from services.runtime.tools.mcp_gate import MCP_ACTIVITY
from services.runtime.tools.mcp_policy import assert_approval_ancestor

#: Authored intent minimum per workflow (factory R-7; M proposed, B may raise it).
MIN_INTENT_EXAMPLES = 8
MIN_INTENT_NEGATIVES = 3

#: Delegation level from which a worker needs a completed RAI checklist (rules §11).
RAI_FLOOR = 3

_TEMPLATE_RE = re.compile(r"\$\{|\{\{")


def _level(value: Any) -> int:
    """``3`` / ``"L3"`` / ``"L3 (PII)"`` → 3; unknown → 0."""
    match = re.match(r"L?(\d)", str(value if value is not None else "").strip())
    return int(match.group(1)) if match else 0


def mcp_calls(definition: dict) -> list[dict]:
    return [s for s in definition.get("steps") or []
            if isinstance(s, dict) and s.get("activity") == MCP_ACTIVITY]


def pack_tool_index(pack: dict) -> tuple[dict[tuple[str, str], dict], list[Finding]]:
    """The tools the pack may call, resolved by the LOADER's own function
    (``workforce_seed.pack_tools.tool_index``) in offline mode — v2 from the contract
    files (``tools/mcp_mock/fixtures``), v1 from the pack's inline declarations — so the
    lint and the loader cannot drift."""
    from services.runtime.workforce_seed.pack_tools import PackToolsError, tool_index

    try:
        return tool_index(pack), []
    except PackToolsError as exc:
        return {}, [Finding("mcp_tools", "$.mcp_servers", str(exc))]


def check_tools(pack: dict, workflow: dict, definition: dict, tools: dict, ctx,
                where: str) -> list[Finding]:
    """(4, R-4) every tool a step calls resolves through ``pack_tools`` with the effect the
    op compiled to; arguments fit its ``input_schema``; person-only tools (R-11) are
    never called; a ticket trigger polls a read tool of its server's contract."""
    import jsonschema

    out = []
    for step in mcp_calls(definition):
        inputs = step.get("inputs") or {}
        server, tool = str(inputs.get("server")), str(inputs.get("tool"))
        at = f"{where}.step[{step.get('id')}]"
        if server in ctx.human_only_servers:
            out.append(Finding("human_only", at, f"{server}.{tool} is done by a person — "
                               "an agent step must not call it (R-11)"))
        decl = tools.get((server, tool))
        if decl is None:
            out.append(Finding("mcp_tools", at, f"{server}.{tool} is not a tool this pack "
                               "may call (server_key + allow_tools → contract)"))
            continue
        compiled = inputs.get("compiled_effects")
        if compiled and decl.get("effects") and compiled != decl["effects"]:
            out.append(Finding("mcp_tools", at, f"op is a {compiled} but {server}.{tool} is "
                               f"a {decl['effects']}"))
        schema = decl.get("input_schema") or {}
        props = schema.get("properties") or {}
        args = inputs.get("arguments") if isinstance(inputs.get("arguments"), dict) else {}
        if props or schema.get("additionalProperties") is False:
            for name in sorted(set(args) - set(props)):
                out.append(Finding("mcp_tools", at, f"argument {name!r} is not an input of "
                                   f"{server}.{tool} ({sorted(props)})"))
        for name in sorted(set(schema.get("required") or []) - set(args)):
            out.append(Finding("mcp_tools", at, f"required argument {name!r} of "
                               f"{server}.{tool} is missing"))
        for name, value in args.items():
            if name in props and not _TEMPLATE_RE.search(json.dumps(value, ensure_ascii=False)):
                try:
                    jsonschema.validate(value, props[name])
                except jsonschema.ValidationError as exc:
                    out.append(Finding("mcp_tools", at, f"argument {name!r}: {exc.message}"))
    out += _ticket_triggers(workflow, where)
    return out


def _handoff_params(step: dict) -> dict | None:
    """The handoff params of a resolved step (stored ``handoff`` or a ``workflow_call`` op)."""
    from services.runtime.activities.handoff_compile import OP_KIND, STEP_TYPE

    if step.get("type") == STEP_TYPE:
        return dict(step.get("inputs") or {})
    spec = (step.get("config") or {}).get("skill_spec")
    ops = [op for op in (spec or {}).get("operations") or [] if isinstance(op, dict)]
    return next((dict(op.get("params") or {}) for op in ops if op.get("kind") == OP_KIND), None)


def check_handoffs(pack: dict, steps: list, where: str) -> list[Finding]:
    """(OQ-S1a-1) a handoff whose target is a run-time binding declares
    ``allowed_targets`` (no default), and every allowed target is one of THIS worker's
    workflows (the pack's own) — an author marker is left to the ``todo`` check."""
    from services.runtime.activities.handoff_compile import ALLOWED, is_dynamic_target
    from services.runtime.workforce_seed import pack_v2

    own = {str(wf.get("id")) for wf in pack_v2.pack_workflows(pack)}
    out = []
    for step in steps or []:
        params = _handoff_params(step) if isinstance(step, dict) else None
        if params is None:
            continue
        at = f"{where}.step[{step.get('id')}]"
        allowed = params.get(ALLOWED)
        text = json.dumps([params.get("target_workflow"), allowed], ensure_ascii=False)
        if any(marker in text for marker in TODO_MARKERS):
            continue  # the author still fills it (the ``todo`` check reports it)
        if is_dynamic_target(params.get("target_workflow")) and not (
                isinstance(allowed, list) and allowed):
            out.append(Finding("handoff", at, f"target {params.get('target_workflow')} is a "
                               f"binding — declare '{ALLOWED}' (the worker's own workflows "
                               "it may hand to)"))
        elif isinstance(allowed, list):
            for name in sorted({str(a) for a in allowed} - own):
                out.append(Finding("handoff", at, f"allowed target {name!r} is not a workflow "
                                   f"of this worker ({sorted(own)})"))
    return out


def check_tool_levels(tools: dict, ctx) -> list[Finding]:
    """A resolved declaration (v1 inline, v2 contract) never sits below the catalog level
    of the same tool — a declaration cannot weaken the approval gate."""
    out = []
    for (server, tool), decl in sorted(tools.items()):
        known = ctx.catalog_tool(server, tool)
        level = decl.get("delegation_level")
        if known and level and _level(level) < _level(known[1]):
            out.append(Finding("mcp_tools", f"$.mcp_servers[{server}].{tool}",
                               f"declared {level} is below the catalog level {known[1]}"))
    return out


def _ticket_triggers(workflow: dict, where: str) -> list[Finding]:
    from services.runtime.workforce_seed.pack_tools import PackToolsError, contract_tools

    out = []
    for trigger in workflow.get("triggers") or []:
        if not (isinstance(trigger, dict) and trigger.get("kind") == "ticket"):
            continue
        server, tool = str(trigger.get("server")), str(trigger.get("tool"))
        try:
            decl = contract_tools(server).get(tool)
        except PackToolsError as exc:
            decl, detail = None, f" ({exc})"
        else:
            detail = ""
        if decl is None or decl.get("effects") != "read":
            out.append(Finding("mcp_tools", f"{where}.triggers[ticket]",
                               f"ticket trigger polls {server}.{tool}, which is not a read "
                               f"tool of the {server} contract{detail}"))
    return out


def check_approvals(definition: dict, ctx, where: str) -> list[Finding]:
    """(3, R-9) every call the CATALOG marks as an L3/L4 write (``dwf_catalog.gated_writes``,
    the rule of ``check_approvals``) has an ``approval`` step as an ancestor
    (``mcp_policy.assert_approval_ancestor``, the seed gate's own check)."""
    levels: dict[str, str] = {}
    unknown: list[Finding] = []
    for step in mcp_calls(definition):
        inputs = step.get("inputs") or {}
        server, tool = str(inputs.get("server")), str(inputs.get("tool"))
        if ctx.catalog_tool(server, tool) is None:
            unknown.append(Finding("approval", f"{where}.step[{step.get('id')}]",
                                   f"{server}.{tool} is not in the MCP catalog — its "
                                   "approval level is unknown (add it to dwf_catalog)"))
        elif ctx.catalog.gated_writes({server: [tool]}):
            levels[str(step.get("id"))] = ctx.catalog_tool(server, tool)[1]
    out = unknown
    for step_id, level in levels.items():
        try:
            assert_approval_ancestor(definition, levels={step_id: level})
        except ValueError as exc:
            out.append(Finding("approval", f"{where}.step[{step_id}]", str(exc)))
    return out


def check_guards(definition: dict, ctx, where: str) -> list[Finding]:
    """(5) every guard parses with the activate-time static check."""
    from services.runtime.ai.activate_flow import _invalid_guards

    return [Finding("guard", f"{where}.step[{sid}]", f"guard does not parse: {detail}")
            for sid, detail in _invalid_guards(definition)]


def check_intent(pack: dict, workflow: dict, ctx, where: str) -> list[Finding]:
    """(6, R-7) v2: ≥8 positive and ≥3 negative authored examples per workflow."""
    if not is_v2(pack):
        return []
    intent = workflow.get("intent") or {}
    pos = {" ".join(str(t).split()) for t in intent.get("examples") or []}
    neg = {" ".join(str(t).split()) for t in intent.get("negative_examples") or []}
    out = []
    if len(pos) < MIN_INTENT_EXAMPLES:
        out.append(Finding("intent", f"{where}.intent.examples", f"{len(pos)} distinct "
                           f"positive examples, need ≥ {MIN_INTENT_EXAMPLES}"))
    if len(neg) < MIN_INTENT_NEGATIVES:
        out.append(Finding("intent", f"{where}.intent.negative_examples", f"{len(neg)} "
                           f"distinct negative examples, need ≥ {MIN_INTENT_NEGATIVES}"))
    return out


def check_golden(pack: dict, workflow: dict, ctx, where: str) -> list[Finding]:
    """(7, R-8) v2: each workflow names a golden ``.jsonl`` that exists in the repo."""
    if not is_v2(pack):
        return []
    golden = workflow.get("golden")
    if not golden:
        return [Finding("golden", f"{where}.golden", "no golden set declared (R-8)")]
    rel = PurePosixPath(str(golden))
    if rel.is_absolute() or ".." in rel.parts or rel.suffix != ".jsonl":
        return [Finding("golden", f"{where}.golden", f"{golden!r} must be a repo-relative "
                        "*.jsonl path")]
    if not (Path(ctx.repo_root) / rel).is_file():
        return [Finding("golden", f"{where}.golden", f"{golden} does not exist")]
    return []


def effective_level(pack: dict, definitions: list[dict], ctx) -> int:
    """R-10: max(worker level, highest catalog level of a WRITE tool the worker calls)."""
    level = _level((pack.get("worker") or {}).get("delegation_level"))
    for definition in definitions:
        for step in mcp_calls(definition):
            inputs = step.get("inputs") or {}
            known = ctx.catalog_tool(str(inputs.get("server")), str(inputs.get("tool")))
            if known and known[0] == "write":
                level = max(level, _level(known[1]))
    return level


def check_rai(pack: dict, definitions: list[dict], ctx) -> list[Finding]:
    """(9, R-10) v2: an effective L3+ worker needs a passing RAI checklist
    (``validate_checklist``) or a B waiver recorded in an existing ADR."""
    if not is_v2(pack) or "worker" not in pack:
        return []
    level = effective_level(pack, definitions, ctx)
    if level < RAI_FLOOR:
        return []
    checklist = ctx.rai_checklist
    where = "$.worker"
    if not checklist:
        return [Finding("rai", where, f"effective level L{level} needs a Responsible AI "
                        "checklist (--rai-checklist) or an ADR waiver")]
    adr = checklist.get("waiver_adr")
    if adr:
        rel = PurePosixPath(str(adr))
        ok = (not rel.is_absolute() and ".." not in rel.parts
              and rel.parts[:2] == ("docs", "adr") and (Path(ctx.repo_root) / rel).is_file())
        return [] if ok else [Finding("rai", where, f"waiver ADR {adr!r} is not a file "
                                      "under docs/adr/")]
    passed, errors = validate_checklist(checklist)
    return [] if passed else [Finding("rai", where, e) for e in errors]


__all__ = [
    "MIN_INTENT_EXAMPLES", "MIN_INTENT_NEGATIVES", "check_approvals", "check_golden",
    "check_handoffs",
    "check_guards", "check_intent", "check_rai", "check_tool_levels", "check_tools",
    "effective_level", "pack_tool_index",
]
