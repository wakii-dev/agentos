"""Per-step and per-trigger offline checks of a pack workflow (loader §6.2 split).

Pure: each raises ``ValueError`` with a message naming the step/trigger; the loader
re-raises it as ``PackValidationError`` (one error type for the CLI and lint).
Knows no use case (rules §3.2).
"""
from __future__ import annotations

import re
from typing import Any

from ..specs.run_terminal import CASES_KEY as DEGRADE_CASES_KEY
from ..specs.run_terminal import DECLARE_KEY as DEGRADE_DECLARE_KEY
from ..specs.run_terminal import RECHECK_KEY as DEGRADE_RECHECK_KEY
from ..specs.run_terminal import REVIEW_KEY as DEGRADE_REVIEW_KEY, review_code_ok
from ..specs.run_terminal import UNLESS_KEY as DEGRADE_UNLESS_KEY


#: ``worker.org_unit`` — the slug of the worker's org unit (``org_units.slug``), resolved
#: to ``workers.org_unit_id`` per tenant at install (``writers._seed_worker``).
ORG_UNIT_KEY = "org_unit"


def worker_org_unit(worker: dict) -> str | None:
    """The org-unit slug a pack's worker declares (``None`` = none declared). Shape only:
    ASCII kebab-case, the ``org_units.slug`` rule itself (``org_seed``). Raises
    ``ValueError`` — whether the unit exists is the tenant's, checked at install."""
    from ..workers.org_seed import _SLUG_RE  # the ONE org_units.slug rule

    if ORG_UNIT_KEY not in worker:
        return None
    value = worker[ORG_UNIT_KEY]
    if not (isinstance(value, str) and _SLUG_RE.fullmatch(value)):
        raise ValueError(f"worker {worker.get('worker_id')!r}: {ORG_UNIT_KEY} must be an org "
                         f"unit slug (ASCII kebab-case), got {value!r}")
    return value


def check_skill_steps(steps: list) -> None:
    """A skill step's spec passes the common skill-spec gate (schema + I-op + I-tool)."""
    from ..specs.validator import validate_skill_spec

    for step in steps or []:
        spec = (step.get("config") or {}).get("skill_spec")
        if step.get("type") != "ai_generated" or not isinstance(spec, dict):
            continue
        result = validate_skill_spec(spec)
        if not result.ok:
            raise ValueError(
                f"step {step.get('id')!r}: skill_spec invalid: "
                + "; ".join(f"{e.path}: {e.message}" for e in result.errors))


def check_degrade_declaration(step: dict) -> None:
    """DATA contract of the degrade writer (specs/run_terminal.py, gap F-2): a step may
    declare that SKIPPING it means the run did not achieve its purpose. Validated at the
    seam where definitions enter the platform, because a workflow body cannot fail loud
    on a malformed definition (a non-FailureError would retry the task forever)."""
    declared = step.get(DEGRADE_DECLARE_KEY)
    if declared is None:
        return
    if not isinstance(declared, dict):
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} must be an "
            "object like {\"reason\": \"<one sentence>\"}")
    if not str(declared.get("reason") or "").strip():
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY}.reason must be "
            "a non-empty sentence — a degraded run has to say why")
    if not str(step.get("guard") or "").strip():
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} is meaningless "
            "without a `guard` — nothing would ever skip the step")
    if not (isinstance(declared.get(DEGRADE_RECHECK_KEY, False), bool)
            and review_code_ok(declared)):
        raise ValueError(f"step {step.get('id')!r}: {DEGRADE_RECHECK_KEY} must be true or "
                         f"false, {DEGRADE_REVIEW_KEY} a code [a-z0-9_]+")
    unless = declared.get(DEGRADE_UNLESS_KEY)
    if unless is not None:
        from ..specs.guard_algebra import guard_conjuncts

        if not str(unless).strip() or guard_conjuncts(str(unless)) is None:
            raise ValueError(f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY}."
                             f"{DEGRADE_UNLESS_KEY} must be a guard that parses")
    cases = declared.get(DEGRADE_CASES_KEY)
    if cases is None:
        return
    if not isinstance(cases, list) or not cases or not all(
            isinstance(c, dict) and {"when", "reason"} <= set(c)
            <= {"when", "reason", DEGRADE_RECHECK_KEY, DEGRADE_REVIEW_KEY}
            and isinstance(c.get(DEGRADE_RECHECK_KEY, False), bool) and review_code_ok(c)
            and str(c["when"]).strip() and str(c["reason"]).strip() for c in cases):
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY}.{DEGRADE_CASES_KEY} must be a "
            "non-empty list of {\"when\": \"<guard>\", \"reason\": \"<sentence>\"} "
            f"(optional \"{DEGRADE_RECHECK_KEY}\": true|false, \"{DEGRADE_REVIEW_KEY}\": code)")
    from ..specs.guard_algebra import guard_conjuncts

    bad = [c["when"] for c in cases if guard_conjuncts(c["when"]) is None]
    if bad:
        raise ValueError(f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} case "
                         f"condition(s) {bad} do not parse")


def check_result_steps(definition: dict) -> None:
    """``result_steps`` (spec ams-inc-08-1-aegis T-15): the steps whose table output the
    run result page shows as "Kết quả". Optional; when present it is a non-empty list of
    items naming distinct steps of THIS definition — a typo would silently show nothing.
    An item is a step id or ``{"step": id, "columns": [..]}`` (F-4 / AD-26: the column
    display order — non-empty, distinct, non-empty strings), optionally with the display
    metadata of spec chat-run-result-tables §1 (``labels``, ``value_labels``, and on the
    FIRST item ``headline`` + ``key_columns``): every column it names must be in the
    item's ``columns`` — rules in ``run_result_tables.metadata_problems`` (one rule set,
    the runtime drops what this refuses)."""
    from ..run_result_tables import (
        RESULT_COLUMNS_KEY,
        RESULT_ITEM_KEYS,
        RESULT_STEP_ID_KEY,
        RESULT_STEPS_KEY,
        metadata_problems,
    )

    declared = definition.get(RESULT_STEPS_KEY)
    if declared is None:
        return
    shape = (f"{RESULT_STEPS_KEY} must be a non-empty list of distinct step ids or "
             f'{{"{RESULT_STEP_ID_KEY}": id, "{RESULT_COLUMNS_KEY}": [..]}} items')
    if not isinstance(declared, list) or not declared:
        raise ValueError(shape)
    step_ids: list[str] = []
    for index, item in enumerate(declared):
        if isinstance(item, str) and item:
            step_ids.append(item)
            continue
        if (not isinstance(item, dict) or not set(item) <= RESULT_ITEM_KEYS
                or not isinstance(item.get(RESULT_STEP_ID_KEY), str)
                or not item[RESULT_STEP_ID_KEY]):
            raise ValueError(shape)
        step_ids.append(item[RESULT_STEP_ID_KEY])
        columns = item.get(RESULT_COLUMNS_KEY)
        if RESULT_COLUMNS_KEY in item and (
                not isinstance(columns, list) or not columns
                or not all(isinstance(c, str) and c.strip() for c in columns)
                or len(set(columns)) != len(columns)):
            raise ValueError(f"{RESULT_STEPS_KEY} item {item[RESULT_STEP_ID_KEY]!r}: "
                             f"{RESULT_COLUMNS_KEY} must be a non-empty list of distinct "
                             "column names")
        problems = metadata_problems(item, first=index == 0)
        if problems:
            raise ValueError(f"{RESULT_STEPS_KEY} item {item[RESULT_STEP_ID_KEY]!r}: "
                             f"{next(iter(problems.values()))}")
    if len(set(step_ids)) != len(step_ids):
        raise ValueError(shape)
    ids = {str(s.get("id")) for s in definition.get("steps") or [] if isinstance(s, dict)}
    unknown = [s for s in step_ids if s not in ids]
    if unknown:
        raise ValueError(f"{RESULT_STEPS_KEY} names step(s) {unknown} that this workflow "
                         "does not have — the result card would silently miss them")


def check_ticket_triggers(definition: dict, tools: dict[tuple[str, str], dict]) -> None:
    """A ticket trigger polls a READ tool this pack installs (the hub refuses anything
    else at run time — fail at install instead). Its target must accept the ticket:
    ``definition.inputs`` declares ``ticket`` (``ticket_poll.TICKET_INPUT``)."""
    from ..triggers.pack_triggers import definition_triggers
    from ..triggers.ticket_poll import TICKET_INPUT

    for tid, trigger in definition_triggers(definition):
        if trigger.get("kind") != "ticket":
            continue
        ref = (str(trigger.get("server") or ""), str(trigger.get("tool") or ""))
        decl: Any = tools.get(ref)
        if decl is None:
            raise ValueError(f"trigger {tid!r} polls {ref[0]}.{ref[1]} which this pack "
                             "does not declare")
        if (decl.get("effects") or "write") != "read":
            raise ValueError(f"trigger {tid!r}: {ref[0]}.{ref[1]} is not a read tool — a "
                             "ticket poll never writes")
        names = {str(i.get("name")) for i in definition.get("inputs") or []
                 if isinstance(i, dict)}
        if TICKET_INPUT not in names:
            raise ValueError(f"trigger {tid!r}: the workflow must declare input "
                             f"{TICKET_INPUT!r} (each new ticket is passed in it)")
        poll_arguments(f"trigger {tid!r}", decl, str(trigger.get("query") or ""))


# ── tenant scope of a shared tool (S2c) ─────────────────────────────────────

#: A tool ``input_schema`` property marked ``"x-agentos-tenant-scope": true`` is the
#: filter that keeps one tenant's records apart from another's in a system every tenant
#: shares (SSC ``company_code``). The tool contract says it — never the pack.
TENANT_SCOPE_KEY = "x-agentos-tenant-scope"


def scope_arguments(decl: dict | None) -> list[str]:
    """Names of the tenant-scope inputs of a tool declaration (sorted; ``[]`` = none)."""
    props = ((decl or {}).get("input_schema") or {}).get("properties") or {}
    return sorted(n for n, s in props.items()
                  if isinstance(s, dict) and s.get(TENANT_SCOPE_KEY) is True)


def poll_arguments(where: str, decl: dict, query: str) -> dict:
    """The arguments a ticket poll would send (``ticket_query``, the poller's own rule) —
    a query the tool cannot take fails at install, not at the first poll."""
    from datetime import datetime, timezone

    from ..triggers.targets import SpawnRefused
    from ..triggers.ticket_query import build_poll_arguments

    try:
        return build_poll_arguments(decl.get("input_schema") or {}, query=query,
                                    since=datetime(2000, 1, 1, tzinfo=timezone.utc))
    except SpawnRefused as exc:
        raise ValueError(f"{where}: {exc}") from exc


def tenant_scope_problem(where: str, server: str, tool: str, decl: dict | None,
                         arguments: dict) -> str | None:
    """In an HO-shared pack every tenant-scope argument of ``server.tool`` carries a
    ``${tenant.<name>}`` reference (bound per instance at install): an unscoped or literal
    value would read every tenant's records — or one tenant's — from each instance."""
    from .pack_v2 import TENANT_REF

    for name in scope_arguments(decl):
        value = arguments.get(name)
        if not (isinstance(value, str) and TENANT_REF.search(value)):
            return (f"{where}: {server}.{tool} input {name!r} is the tool's tenant scope "
                    f"({TENANT_SCOPE_KEY}) — an ho_shared pack binds it per tenant "
                    f"(${{tenant.<name>}} + deployment.tenant_params), got {value!r}")
    return None


def check_tenant_scoped_triggers(pack: dict, workflows: list[dict],
                                 tools: dict[tuple[str, str], dict]) -> None:
    """R-14 for a shared tool: the RAW (unbound) ticket triggers of an ``ho_shared`` pack
    give the tool's tenant-scope inputs a ``${tenant.*}`` value. Raises ``ValueError``."""
    from .pack_v2 import is_shared

    if not is_shared(pack):
        return
    for wf in workflows:
        for i, trigger in enumerate(wf.get("triggers") or []):
            if not (isinstance(trigger, dict) and trigger.get("kind") == "ticket"):
                continue
            server, tool = str(trigger.get("server") or ""), str(trigger.get("tool") or "")
            decl = tools.get((server, tool))
            if decl is None or not scope_arguments(decl):
                continue  # an undeclared tool is reported by check_ticket_triggers
            where = f"workflow {wf.get('id')!r} ticket trigger {i}"
            args = poll_arguments(where, decl, str(trigger.get("query") or ""))
            problem = tenant_scope_problem(where, server, tool, decl, args)
            if problem:
                raise ValueError(problem)


# ── choices from a read tool (spec leave-request-aegis R-4) ─────────────────

def _option_sources(definition: dict, tools: dict[tuple[str, str], dict]):
    """``(where, raw source, default server)`` of every ``x-agentos-options-from``:
    on a workflow input item and on a property of each tool this pack declares."""
    from ..tools.mcp_options import OPTIONS_FROM_KEY

    for item in definition.get("inputs") or []:
        if isinstance(item, dict) and OPTIONS_FROM_KEY in item:
            yield f"input {item.get('name')!r}", item[OPTIONS_FROM_KEY], None
    for (server, tool), decl in tools.items():
        props = ((decl or {}).get("input_schema") or {}).get("properties") or {}
        for name, prop in props.items():
            if isinstance(prop, dict) and OPTIONS_FROM_KEY in prop:
                yield f"{server}.{tool} input {name!r}", prop[OPTIONS_FROM_KEY], server


def check_input_flags(definition: dict) -> None:
    """``handoff_only`` on a ``definition.inputs`` item is a bool (spec
    access-request-chat-self-service R-3): chat drops only an input flagged ``true``, so a
    ``"true"`` / ``1`` would silently put a hand-off-only field back on the form. ``sample``
    (spec run-input-sample-file R-1): bool, single-file, never with ``stored``."""
    from ..intent.slots import HANDOFF_ONLY_KEY
    from ..report_delivery.template_sample import declaration_problems

    for item in definition.get("inputs") or []:
        if isinstance(item, dict) and HANDOFF_ONLY_KEY in item \
                and not isinstance(item[HANDOFF_ONLY_KEY], bool):
            raise ValueError(f"input {item.get('name')!r}: {HANDOFF_ONLY_KEY} must be true "
                             f"or false, got {item[HANDOFF_ONLY_KEY]!r}")
    problems = declaration_problems(definition.get("inputs"))
    if problems:
        raise ValueError("; ".join(problems))


def _read_source_problem(decl: dict) -> str | None:
    """Why a declared tool may NOT be read with no approval (``None`` = it may) — the
    ONE rule ``mcp_options.source_tool_problem`` applies at call time too."""
    from ..tools.mcp_catalog_levels import derived_level, is_destructive
    from ..tools.mcp_options import source_tool_problem

    effects = str(decl.get("effects") or "write")
    level = derived_level(effects, declared=decl.get("delegation_level"),
                          destructive=is_destructive(decl.get("annotations")))
    return source_tool_problem(effects, level)


def check_derive_declarations(definition: dict, tools: dict[tuple[str, str], dict]) -> None:
    """``x-agentos-derive`` on a ``definition.inputs`` item parses (``intent.slot_derive``)
    and every ``from_tool`` step is a tool THIS pack declares, a read at a no-approval
    level (spec access-request-chat-self-service, Design boundary "Đầu vào workflow ↔
    gateway": a malformed declaration refuses the pack instead of being found per turn).
    R-21: an input read from another input names an input of this workflow, one tier."""
    from ..intent.slot_derive_spec import DERIVE_KEY, DeriveSpecError, check_slot_sources, parse

    for item in definition.get("inputs") or []:
        if not isinstance(item, dict) or DERIVE_KEY not in item:
            continue
        where = f"input {item.get('name')!r}"
        try:
            derive = parse(item[DERIVE_KEY])
        except DeriveSpecError as exc:
            raise ValueError(f"{where}: {exc}") from exc
        for step in derive.all_steps:
            decl = tools.get((step.server, step.tool))
            if decl is None:
                raise ValueError(f"{where}: {DERIVE_KEY} reads {step.server}.{step.tool} "
                                 "which this pack does not declare")
            problem = _read_source_problem(decl)
            if problem:
                raise ValueError(f"{where}: {DERIVE_KEY} tool {step.server}.{step.tool} "
                                 f"{problem} — a link is read only by a no-approval read")
    try:
        check_slot_sources(definition.get("inputs") or [])
    except DeriveSpecError as exc:
        raise ValueError(str(exc)) from exc


def check_option_sources(definition: dict, tools: dict[tuple[str, str], dict]) -> None:
    """Each choices source is a tool THIS pack declares, a read whose level needs no
    approval (the ONE rule ``mcp_options.source_tool_problem`` also applies at call
    time) — a write as a source would run with no approval while a form is drawn. A
    pack-table source (R-24) is checked for SHAPE only: the table may come from another
    pack of the tenant (OQ-8), so it is read — and refused if absent — at use."""
    from ..tools.mcp_options import OptionsSourceError, parse_source
    from ..tools.table_options import is_table_source, parse_table_source

    for where, raw, default_server in _option_sources(definition, tools):
        try:
            if is_table_source(raw):
                parse_table_source(raw)
                continue
            source = parse_source(raw, default_server=default_server, definition=definition)
        except OptionsSourceError as exc:
            raise ValueError(f"{where}: {exc}") from exc
        decl = tools.get((source.server, source.tool))
        if decl is None:
            raise ValueError(f"{where}: choices from {source.server}.{source.tool} which "
                             "this pack does not declare")
        problem = _read_source_problem(decl)
        if problem:
            raise ValueError(f"{where}: choices source {source.server}.{source.tool} "
                             f"{problem} — a source must be a read at a no-approval level")


#: ``${…}`` of a step value (the template form the engine renders).
_TEMPLATE_RE = re.compile(r"\$\{([^}]*)\}")
#: Step keys whose ``${…}`` templates read the blackboard (+ the approval payload).
_TEMPLATE_KEYS = ("params", "inputs", "for_each", "payload")


def mcp_result_keys(step: dict, decl: dict | None) -> frozenset[str] | None:
    """The keys the RESULT of an MCP usage step has, as what runs produces it — ``None``
    when that cannot be told (no declaration, or a contract that declares no
    ``properties``: not judged).

    * ``for_each`` ⇒ the collected result (``step_for_each.RESULT_KEYS``) + its ``gather``
      names — the items are not flattened onto the step;
    * else the contract's top-level properties (the tool's output is flattened onto the
      step, ``activities.mcp_call._result``), its presence field (``mcp_aegis_result``,
      set by ``mcp_wire.contract_view``), the activity's envelope
      (:data:`..tools.mcp_gate.MCP_RESULT_ENVELOPE`) and, for the external zone, the
      provenance label beside the vendor data (``mcp_provenance``, R-7)."""
    from ..step_for_each import FOR_EACH_KEY, RESULT_KEYS

    each = step.get(FOR_EACH_KEY)
    if isinstance(each, dict):
        return RESULT_KEYS | frozenset(str(k) for k in (each.get("gather") or {}))
    schema = (decl or {}).get("output_schema")
    if not isinstance(schema, dict) or not isinstance(schema.get("properties"), dict):
        return None
    from ..tools.mcp_aegis_result import PRESENCE_KEY
    from ..tools.mcp_gate import MCP_RESULT_ENVELOPE
    from ..tools.mcp_provenance import PROVENANCE_KEY, VENDOR_KEY
    from .pack_tools import contract_zone

    keys = set(schema["properties"]) | MCP_RESULT_ENVELOPE
    if isinstance(schema.get(PRESENCE_KEY), str):
        keys.add(schema[PRESENCE_KEY])
    from ..tools.mcp_targets import target_servers

    if any(contract_zone(s) == "external" for s in target_servers(step.get("inputs") or {})):
        keys |= {PROVENANCE_KEY, VENDOR_KEY}  # bound: any listed server in the external zone
    from ..tools.mcp_soft_read import DEGRADED_KEYS, degrades

    if degrades(step.get("inputs") or {}):  # the result of a degraded read (activities.mcp_call)
        keys |= DEGRADED_KEYS
    return frozenset(keys)


def _step_reads(step: dict) -> list[tuple[str, str]]:
    """``(where, dotted name)`` of every name a step reads: its ``guard``, its degrade
    ``unless`` / case ``when`` / case ``reason``, and the ``${…}`` of its params, inputs,
    for_each and approval payload."""
    from ..specs.guard_algebra import referenced_names

    exprs: list[tuple[str, str]] = [("guard", str(step.get("guard") or ""))]
    declared = step.get(DEGRADE_DECLARE_KEY)
    if isinstance(declared, dict):
        exprs.append((f"{DEGRADE_DECLARE_KEY}.{DEGRADE_UNLESS_KEY}",
                      str(declared.get(DEGRADE_UNLESS_KEY) or "")))
        for i, case in enumerate(declared.get(DEGRADE_CASES_KEY) or []):
            if isinstance(case, dict):
                exprs.append((f"{DEGRADE_DECLARE_KEY}.{DEGRADE_CASES_KEY}[{i}].when",
                              str(case.get("when") or "")))
                exprs += [(f"{DEGRADE_DECLARE_KEY}.{DEGRADE_CASES_KEY}[{i}].reason", inner)
                          for inner in _TEMPLATE_RE.findall(str(case.get("reason") or ""))]
    for key in _TEMPLATE_KEYS:
        exprs += [(key, inner) for inner in _templates(step.get(key))]
    return [(where, name) for where, text in exprs for name in referenced_names(text)]


def _templates(value: Any) -> list[str]:
    if isinstance(value, str):
        return _TEMPLATE_RE.findall(value)
    if isinstance(value, dict):
        return [t for item in value.values() for t in _templates(item)]
    if isinstance(value, list):
        return [t for item in value for t in _templates(item)]
    return []


def check_result_refs(definition: dict, tools: dict[tuple[str, str], dict]) -> None:
    """Every ``<step>.<key>`` a step reads, where ``<step>`` is an MCP usage, names a key
    that step's result HAS (:func:`mcp_result_keys`) — judged on the declaration the pack
    resolves (tenant catalog row first, contract file second: exactly what runs).

    A key the contract does not declare is never in the result, so the guard is always
    false and the step is skipped SILENTLY (access-request-chat-self-service T-20: a
    catalog row older than its contract lacked the presence key ``found``). Fail loud at
    install instead, naming step, expression, key and tool. Knows no use case.

    A ``for_each`` usage: its items are results of the tool, read as
    ``<step>.items.<i>.<key>`` (judged here) or handed whole to a later step whose
    expressions cannot be traced — there the usage's declared ``outputs`` (its skill's
    output contract) stand for what is read, and each must be a key of an item (judged
    when the tool's contract declares properties; an empty one, e.g. a write answering
    nothing, is not)."""
    from ..step_for_each import FOR_EACH_KEY
    from ..tools.mcp_gate import MCP_ACTIVITY
    from ..tools.mcp_targets import call_targets

    steps = [s for s in definition.get("steps") or [] if isinstance(s, dict)]
    usages: dict[str, list[tuple]] = {}  # a bound step: one entry per allowed pair
    for step in (s for s in steps if s.get("activity") == MCP_ACTIVITY):
        for ref in call_targets(step.get("inputs") or {}):
            item = None
            if isinstance(step.get(FOR_EACH_KEY), dict):
                item = mcp_result_keys({k: v for k, v in step.items() if k != FOR_EACH_KEY},
                                       tools.get(ref))
                schema = (tools.get(ref) or {}).get("output_schema") or {}
                missing = sorted({str(o) for o in step.get("outputs") or []} - item) \
                    if item is not None and schema.get("properties") else []
                if missing:
                    raise ValueError(_missing_key(step.get("id"), "for_each outputs",
                                                  f"{step.get('id')}.items.*.{missing[0]}",
                                                  missing[0], ref, item))
            usages.setdefault(str(step.get("id")), []).append(
                (ref, mcp_result_keys(step, tools.get(ref)), item))
    for step in steps:
        for where, name in _step_reads(step):
            root, _, rest = name.partition(".")
            parts = rest.split(".")
            for ref, keys, item in usages.get(root, []) if parts[0] else []:
                key = parts[0]  # a key must be in the result of EVERY pair it may call
                if item is not None and key == "items" and len(parts) > 2 \
                        and parts[1].isdigit():
                    keys, key = item, parts[2]
                if keys is not None and key not in keys:
                    raise ValueError(_missing_key(step.get("id"), where, name, key, ref, keys))


def _missing_key(step_id: Any, where: str, read: str, key: str, ref: tuple[str, str],
                 keys: frozenset[str]) -> str:
    server, tool = ref
    return (f"step {step_id!r} {where} reads {read}, but {server}.{tool} does not declare "
            f"{key!r} in its output contract (declares {sorted(keys)}) — the expression "
            "would never see it (silent skip)")


__all__ = ["ORG_UNIT_KEY", "TENANT_SCOPE_KEY", "check_degrade_declaration",
           "check_derive_declarations", "check_input_flags", "check_result_refs",
           "check_result_steps", "mcp_result_keys", "check_option_sources", "check_skill_steps",
           "check_tenant_scoped_triggers", "check_ticket_triggers", "poll_arguments",
           "scope_arguments", "tenant_scope_problem", "worker_org_unit"]
