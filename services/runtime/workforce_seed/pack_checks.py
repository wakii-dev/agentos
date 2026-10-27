"""Per-step and per-trigger offline checks of a pack workflow (loader §6.2 split).

Pure: each raises ``ValueError`` with a message naming the step/trigger; the loader
re-raises it as ``PackValidationError`` (one error type for the CLI and lint).
Knows no use case (rules §3.2).
"""
from __future__ import annotations

from typing import Any

from ..specs.run_terminal import CASES_KEY as DEGRADE_CASES_KEY
from ..specs.run_terminal import DECLARE_KEY as DEGRADE_DECLARE_KEY
from ..specs.run_terminal import UNLESS_KEY as DEGRADE_UNLESS_KEY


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
            isinstance(c, dict) and set(c) == {"when", "reason"}
            and str(c["when"]).strip() and str(c["reason"]).strip() for c in cases):
        raise ValueError(
            f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY}.{DEGRADE_CASES_KEY} must be a "
            "non-empty list of {\"when\": \"<guard>\", \"reason\": \"<sentence>\"}")
    from ..specs.guard_algebra import guard_conjuncts

    bad = [c["when"] for c in cases if guard_conjuncts(c["when"]) is None]
    if bad:
        raise ValueError(f"step {step.get('id')!r}: {DEGRADE_DECLARE_KEY} case "
                         f"condition(s) {bad} do not parse")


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


def check_option_sources(definition: dict, tools: dict[tuple[str, str], dict]) -> None:
    """Each choices source is a tool THIS pack declares, a read whose level needs no
    approval (the ONE rule ``mcp_options.source_tool_problem`` also applies at call
    time) — a write as a source would run with no approval while a form is drawn."""
    from ..tools.mcp_catalog_levels import derived_level, is_destructive
    from ..tools.mcp_options import OptionsSourceError, parse_source, source_tool_problem

    for where, raw, default_server in _option_sources(definition, tools):
        try:
            source = parse_source(raw, default_server=default_server)
        except OptionsSourceError as exc:
            raise ValueError(f"{where}: {exc}") from exc
        decl = tools.get((source.server, source.tool))
        if decl is None:
            raise ValueError(f"{where}: choices from {source.server}.{source.tool} which "
                             "this pack does not declare")
        effects = str(decl.get("effects") or "write")
        level = derived_level(effects, declared=decl.get("delegation_level"),
                              destructive=is_destructive(decl.get("annotations")))
        problem = source_tool_problem(effects, level)
        if problem:
            raise ValueError(f"{where}: choices source {source.server}.{source.tool} "
                             f"{problem} — a source must be a read at a no-approval level")


__all__ = ["TENANT_SCOPE_KEY", "check_degrade_declaration", "check_option_sources",
           "check_skill_steps", "check_tenant_scoped_triggers", "check_ticket_triggers",
           "poll_arguments", "scope_arguments", "tenant_scope_problem"]
