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
from _pack_lint_rai import record_problems

from services.runtime.ai.responsible_ai_check import validate_checklist
from services.runtime.data_classes import PERSONAL_CATEGORIES, category_of, personal_classes
from services.runtime.tools.mcp_gate import MCP_ACTIVITY, enforced_approval_upstream
from services.runtime.tools.mcp_policy import assert_approval_ancestor
from services.runtime.tools.mcp_targets import call_targets
from services.runtime.workforce_seed.pack_checks import scope_arguments, tenant_scope_problem
from services.runtime.workforce_seed.pack_v2 import is_shared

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


def mcp_targets(definition: dict) -> list[tuple[dict, str, str]]:
    """``(step, server, tool)`` per tool a call step may reach: its literal pair, or —
    server/tool chosen at run time — each pair of its ``allowed_targets``."""
    return [(step, server, tool) for step in mcp_calls(definition)
            for server, tool in call_targets(step.get("inputs") or {})]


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
                where: str, scope_values: dict | None = None) -> list[Finding]:
    """(4, R-4) every tool a step calls resolves through ``pack_tools`` with the effect the
    op compiled to; arguments fit its ``input_schema``; person-only tools (R-11) are
    never called; a ticket trigger polls a read tool of its server's contract.
    ``scope_values`` (ONE tenant's bound definition, hr-12-fptshop-tenant R-2): the shared
    tool's tenant-scope values are collected there for :func:`tenant_scope_findings`
    instead of being judged here (bound, they are literals by construction)."""
    import jsonschema

    out = []
    for step, server, tool in mcp_targets(definition):
        inputs = step.get("inputs") or {}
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
        if is_shared(pack) and scope_values is not None:
            for name in scope_arguments(decl):
                scope_values[(at, f"{server}.{tool}", name)] = args.get(name)
            continue
        problem = is_shared(pack) and tenant_scope_problem(at, server, tool, decl, args)
        if problem:  # S2c: a shared tool's tenant scope, bound per tenant
            out.append(Finding("tenants", at, problem))
    out += _ticket_triggers(workflow, where)
    return out


def tenant_scope_findings(by_tenant: dict[str, dict], params: dict) -> list[Finding]:
    """S2c on the tenant-bound definitions: each instance of a shared pack scopes a shared
    tool to ITS OWN value — one of its ``deployment.tenant_params`` (so it came from a
    ``${tenant.<name>}``) and different per tenant, the rule ``pack_v2.check_tenant_scoping``
    applies to ticket queries. A literal or a missing value is refused."""
    pairs: dict[tuple, list] = {}
    for tenant, found in by_tenant.items():
        for key, value in found.items():
            pairs.setdefault(key, []).append((tenant, value))
    out = []
    for (at, call, name), got in pairs.items():
        values = [v for _, v in got]
        if any(v not in (params.get(t) or {}).values() for t, v in got) or \
                len(set(map(str, values))) != len(values):
            out.append(Finding("tenants", at, f"{at}: {call} input {name!r} is the tool's "
                               "tenant scope — an ho_shared pack binds it per tenant "
                               "(${tenant.<name>} + deployment.tenant_params), got "
                               f"{values} across its tenants"))
    return out


def _handoff_params(step: dict) -> dict | None:
    """The handoff params of a resolved step (stored ``handoff`` or a ``workflow_call`` op)."""
    from services.runtime.activities.handoff_compile import OP_KIND, STEP_TYPE

    if step.get("type") == STEP_TYPE:
        return dict(step.get("inputs") or {})
    spec = (step.get("config") or {}).get("skill_spec")
    ops = [op for op in (spec or {}).get("operations") or [] if isinstance(op, dict)]
    return next((dict(op.get("params") or {}) for op in ops if op.get("kind") == OP_KIND), None)


def check_handoffs(pack: dict, steps: list, where: str, ctx=None) -> list[Finding]:
    """(OQ-S1a-1, S1c-route, S1d) a handoff whose target is a run-time binding declares
    ``allowed_targets`` (no default); every allowed target is a workflow of THIS worker or
    of another known worker pack (``ctx.workflows``, cross-worker handoff) that shares a
    tenant with the caller (a per-workflow tenant scope may leave a tenant without that
    target: the run there is refused at hand-off, never routed elsewhere); and the
    handoff hands every target its input contract — the passed keys cover the target's
    REQUIRED inputs (no default) and are all DECLARED by it (``triggers.targets.
    check_declared_inputs`` refuses an undeclared key at run time). An author marker is
    left to the ``todo`` check."""
    from services.runtime.activities.handoff_compile import ALLOWED, is_dynamic_target
    from services.runtime.workforce_seed import pack_v2

    try:
        own = {str(wf.get("id")): wf for wf in pack_v2.pack_workflows(pack)}
        scope = {i: frozenset(pack_v2.workflow_scope(pack, i)) for i in own}
        tenants = frozenset(pack_v2.deployment_tenants(pack, None))
    except pack_v2.PackShapeError:
        return []  # the tenants / loader checks report it
    known = {**dict(getattr(ctx, "workflows", None) or {}), **scope}
    contracts = {**dict(getattr(ctx, "workflow_inputs", None) or {}),
                 **{i: list((wf.get("definition") or {}).get("inputs") or [])
                    for i, wf in own.items()}}
    out = []
    for step in steps or []:
        params = _handoff_params(step) if isinstance(step, dict) else None
        if params is None:
            continue
        at = f"{where}.step[{step.get('id')}]"
        target, allowed = params.get("target_workflow"), params.get(ALLOWED)
        text = json.dumps([target, allowed, params.get("inputs")], ensure_ascii=False)
        if any(marker in text for marker in TODO_MARKERS):
            continue  # the author still fills it (the ``todo`` check reports it)
        if is_dynamic_target(target) and not (isinstance(allowed, list) and allowed):
            out.append(Finding("handoff", at, f"target {target} is a binding — declare "
                               f"'{ALLOWED}' (the workflows it may hand to)"))
            continue
        targets = [str(a) for a in allowed] if isinstance(allowed, list) else [str(target)]
        passed = set((params.get("inputs") or {}) if isinstance(params.get("inputs"), dict)
                     else ())
        for name in sorted(set(targets)):
            if name not in known:
                out.append(Finding("handoff", at, f"allowed target {name!r} is not a "
                                   "workflow of this worker nor of any known worker pack"))
                continue
            if not tenants & known[name]:
                out.append(Finding("handoff", at, f"allowed target {name!r} is installed in "
                                   f"no tenant of this pack {sorted(tenants)} — the "
                                   "hand-off would find no instance"))
            declared = {str(i.get("name")): i for i in contracts.get(name) or []}
            required = sorted(n for n, i in declared.items()
                              if i.get("required") and i.get("default") is None)
            if missing := [n for n in required if n not in passed]:
                out.append(Finding("handoff", at, f"hand-off to {name!r} does not pass its "
                                   f"required input(s) {missing}"))
            if extra := sorted(passed - set(declared)):
                out.append(Finding("handoff", at, f"hand-off to {name!r} passes input(s) "
                                   f"{extra} it does not declare (refused at run time)"))
    return out


def check_tables(pack: dict, ctx) -> list[Finding]:
    """(S1c-data) the pack's ``tables[]``: shape, types, size and NO person-like value
    (``workforce_seed.pack_tables``, the loader's own rule)."""
    from services.runtime.workforce_seed.pack_tables import table_problems

    found = [Finding("tables", "$.tables", p) for p in table_problems(pack)]
    return found + _table_name_clashes(pack, ctx)


def _table_name_clashes(pack: dict, ctx) -> list[Finding]:
    """A table name another pack on disk also ships into a shared tenant: the loader keeps
    a name for ONE pack per tenant, so the second install is refused."""
    from services.runtime.workforce_seed import pack_v2

    try:
        mine = frozenset(pack_v2.deployment_tenants(pack, None))
    except pack_v2.PackShapeError:
        mine = frozenset({"*"})
    out = []
    for i, table in enumerate(pack.get("tables") or []):
        name = str((table or {}).get("name") or "") if isinstance(table, dict) else ""
        for other, tenants in sorted((getattr(ctx, "table_owners", {}) or {}).get(name, {})
                                     .items()):
            shared = mine & tenants if "*" not in mine | tenants else mine | tenants
            if other != str(pack.get("pack_id")) and shared:
                out.append(Finding("tables", f"$.tables[{i}]",
                                   f"table {name!r} is also shipped by pack {other!r} into "
                                   f"{sorted(shared)} — a table name belongs to one pack "
                                   "per tenant (the second install is refused)"))
    return out


def check_data_flow(pack: dict, workflow: dict, steps: list, where: str,
                    ctx=None) -> list[Finding]:
    """(S1c-data) every usage's run-time ``inputs`` and ``for_each`` against the
    definitions (``workforce_seed.data_flow.check_workflow``). Unlike install, a required
    run-time input left unbound is reported on EVERY step: the run would fail on it.
    A ``${table.X}`` may name a table ANOTHER pack ships into every tenant of this one:
    install binds by name (``skill_library._bind_step_tables``; issue #2275, AD-2)."""
    from services.runtime.workforce_seed import pack_v2
    from services.runtime.workforce_seed.data_flow import check_workflow
    from services.runtime.workforce_seed.pack_tables import pack_tables

    names = {str(t.get("name")) for t in pack_tables(pack) if isinstance(t, dict)}
    try:
        mine = frozenset(pack_v2.deployment_tenants(pack, None))
    except pack_v2.PackShapeError:
        mine = frozenset()
    for name, owners in ((getattr(ctx, "table_owners", None) or {}).items()):
        if mine and any(other != str(pack.get("pack_id")) and "*" not in tenants
                        and mine <= tenants for other, tenants in owners.items()):
            names.add(name)
    inputs = (workflow.get("definition") or {}).get("inputs") or []
    return [Finding("data_flow", where, p)
            for p in check_workflow(inputs, steps, tables=names, strict_unbound=True)]


_TABLE_REF = re.compile(r"^\$\{table\.([A-Za-z_][A-Za-z0-9_]*)\}$")


def check_rule_tables(pack: dict, steps: list, where: str) -> list[Finding]:
    """(S2c, H4 P3) a pack table bound to a definition input that an op reads as a RULE
    table (``detect`` ``checks_table``) must fold into checks offline — the run's own rule
    (``operations._rule_rows.fold_rule_rows``: missing check_id/column/op, a condition the
    engines cannot evaluate, conflicting reason/severity, unknown severity) — and its check
    ids must not clash with the usage's const ``checks``. Install would accept the table and
    the FIRST RUN would fail; lint says so before."""
    from services.runtime.operations._rule_rows import RuleRowsError, fold_rule_rows
    from services.runtime.workforce_seed.pack_tables import pack_tables

    tables = {str(t.get("name")): t for t in pack_tables(pack) if isinstance(t, dict)}
    out = []
    for step in steps:
        spec = (step.get("config") or {}).get("skill_spec") if isinstance(step, dict) else None
        if not isinstance(spec, dict):
            continue
        for op in spec.get("operations") or []:
            params = op.get("params") if isinstance(op, dict) else None
            name = (params or {}).get("checks_table")
            ref = _TABLE_REF.match(str((step.get("inputs") or {}).get(name) or "")) \
                if name else None
            if ref is None or ref.group(1) not in tables:
                continue  # unbound optional input / unknown table: data_flow reports it
            at = f"{where}.step[{step.get('id')}].inputs.{name}"
            try:
                folded = fold_rule_rows(tables[ref.group(1)].get("rows"))
            except RuleRowsError as exc:
                out.append(Finding("rule_table", at, f"table {ref.group(1)!r}: {exc}"))
                continue
            const = {str(c.get("id")) for c in params.get("checks") or []
                     if isinstance(c, dict)}
            clash = sorted({c["id"] for c in folded} & const)
            if clash:
                out.append(Finding("rule_table", at, f"table {ref.group(1)!r}: check_id "
                                   f"{clash} also in the usage's checks"))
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


def check_approvals(definition: dict, ctx, where: str,
                    data_classes: list | None = None) -> list[Finding]:
    """(3, R-9) every call the CATALOG marks as an L3/L4 write (``dwf_catalog.gated_writes``,
    the rule of ``check_approvals``; an external-zone write is floored at L3 by
    ``dwf_catalog.gate_level``; a tool known only to an external-zone contract resolves
    through ``dwf_catalog.tool_row``) has an ``approval`` step as an ancestor
    (``mcp_policy.assert_approval_ancestor``, the seed gate's own check). In a workflow
    whose ``data_classes`` are personal / sensitive (``runtime.data_classes``), every L2
    notice write also needs an ENFORCED approval ancestor (``mcp_gate``'s own rule) —
    Changelog 2026-10-24 "có PII thì workflow phải có duyệt" (TD-2035)."""
    personal = category_of(data_classes) in PERSONAL_CATEGORIES
    levels: dict[str, str] = {}
    notices: list[dict] = []
    unknown: list[Finding] = []
    for step, server, tool in mcp_targets(definition):
        if ctx.catalog_tool(server, tool) is None:
            unknown.append(Finding("approval", f"{where}.step[{step.get('id')}]",
                                   f"{server}.{tool} is not in the MCP catalog nor an "
                                   "external-zone tool contract — its approval level is "
                                   "unknown (add it to dwf_catalog)"))
        elif ctx.catalog.gated_writes({server: [tool]}):  # highest pair of a step
            sid, level = str(step.get("id")), ctx.catalog.gate_level(server, tool)
            levels[sid] = max(levels.get(sid, level), level, key=_level)
        elif ctx.catalog.gated_writes({server: [tool]}, personal=personal) \
                and step not in notices:
            notices.append(step)
    from services.runtime.approval_prefill import prefill_problems
    from services.runtime.approval_repeat import repeat_problems

    # #2648: a card field that repeats per list element (approval_repeat) is declared right
    out = unknown + [Finding("approval", where, problem)
                     for problem in repeat_problems(definition) + prefill_problems(definition)]
    for step_id, level in levels.items():
        try:
            assert_approval_ancestor(definition, levels={step_id: level})
        except ValueError as exc:
            out.append(Finding("approval", f"{where}.step[{step_id}]", str(exc)))
    steps = list(definition.get("steps") or [])
    for step in notices:
        if not enforced_approval_upstream(steps, step):
            inputs = step.get("inputs") or {}
            out.append(Finding(
                "approval", f"{where}.step[{step.get('id')}]",
                f"{inputs.get('server')}.{inputs.get('tool')} sends a templated notice in a "
                f"workflow declaring personal data {personal_classes(data_classes)} but no "
                "enforced approval is upstream of it (Changelog 2026-10-24: có PII thì "
                "workflow phải có duyệt)"))
    return out


def check_guards(definition: dict, ctx, where: str) -> list[Finding]:
    """(5) every guard parses with the activate-time static check; an approval's
    ``amend_recheck_guard`` (``approval_amendments.RECHECK_KEY``) is a bool and only on an
    approval whose approver can amend inputs (``editable_inputs``) and no write below the
    card may lose the card's guard by it (``_pack_lint_amend``)."""
    from _pack_lint_amend import check_amend_recheck
    from services.runtime.ai.activate_flow import _invalid_guards
    from services.runtime.approval_amendments import EDITABLE_KEY, RECHECK_KEY

    out = [Finding("guard", f"{where}.step[{sid}]", f"guard does not parse: {detail}")
           for sid, detail in _invalid_guards(definition)]
    for step in definition.get("steps") or []:
        if not isinstance(step, dict) or RECHECK_KEY not in step:
            continue
        if not isinstance(step[RECHECK_KEY], bool):
            detail = f"{RECHECK_KEY} must be true or false, got {step[RECHECK_KEY]!r}"
        elif step.get("type") != "approval" or not step.get(EDITABLE_KEY):
            detail = f"{RECHECK_KEY} only means something on an approval with {EDITABLE_KEY}"
        else:
            continue
        out.append(Finding("guard", f"{where}.step[{step.get('id')}]", detail))
    return out + check_amend_recheck(definition, ctx, where)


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
        for _, server, tool in mcp_targets(definition):
            known = ctx.catalog_tool(server, tool)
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
    checklist = ctx.rai_checklist  # --rai-checklist override, else the signed record
    where = "$.worker"
    if not checklist:
        record = (getattr(ctx, "rai_records", None) or {}).get(pack.get("pack_id"))
        if record is not None:
            return [Finding("rai", where, p) for p in record_problems(record, pack, level)]
        return [Finding("rai", where, f"effective level L{level} needs a signed Responsible AI "
                        f"record docs/governance/rai/{pack.get('pack_id')}.json "
                        "(or --rai-checklist / an ADR waiver)")]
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
    "MIN_INTENT_EXAMPLES", "MIN_INTENT_NEGATIVES", "check_approvals", "check_data_flow",
    "check_golden", "check_tables",
    "check_handoffs",
    "check_guards", "check_intent", "check_rai", "check_tool_levels", "check_tools",
    "effective_level", "pack_tool_index",
]
