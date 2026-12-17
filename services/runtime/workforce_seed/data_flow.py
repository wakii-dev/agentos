"""Data flow of a v2 workflow — step ``inputs`` bindings and ``for_each``, checked
against the definitions' declared inputs/outputs (factory S1c-data).

Harness: **Context** (a library skill's ``source: skill`` input — the facts of a rule
table, the rows of a lookup, the text of an extraction — is grounded in a NAMED value of
the run: a workflow input, an earlier step's declared output, an item of a list, or a
pack table) and **Validation** (fail loud at install / lint, not "unresolved input_ref"
at run time).

A usage step::

    {"id": "s04_lookup", "skill_ref": {...}, "params": {"left_on": [...]},
     "inputs": {"rows": "${s03_detect.decisions}", "reference": "${table.pl_labels}"},
     "for_each": {"over": "${s01_search.issues}"}}                  # optional

* ``params`` fill the definition's PARAMETERS (``source: const``) — unchanged;
* ``inputs`` bind its RUN-TIME inputs (``source`` in :data:`BINDABLE_SOURCES`). A value is
  a ``${ref}`` (the engines' own binding syntax, resolved at run time by
  ``workflow_resolve._resolve`` / ``executor._resolve_value``), a template string with
  embedded refs, or a literal (objects / arrays may nest refs, e.g. a one-row table
  ``[{"project_key": "${project_key}", "pl": "${pl}"}]``). ``${table.<name>}`` is bound
  at INSTALL to the tenant's installed rows (``pack_tables``) — never at run time.

Rules (each a problem string; install raises, lint reports):
unknown input · a parameter bound as an input (use ``params``) · an MCP tool usage with
``inputs`` (its arguments are ``params``) · a ref whose root is no workflow input, no
ANCESTOR step (``depends_on`` closure, or array order for a linear workflow), no pack
table and not the step's ``for_each`` item · a step field that is not a declared output ·
a type the input does not accept · a required run-time input left unbound (only for a
step that declares ``inputs`` at install; lint reports every step, so a pack written
before this contract is flagged without breaking its install) · a malformed
``for_each`` (``step_for_each.config_problems``) or ``${item…}`` outside one.
"""
from __future__ import annotations

import re
from typing import Any

from ..approval_amendments import AMENDED_INPUTS_VAR
from ..step_for_each import FOR_EACH_KEY, config_problems, item_var
from ..refs import PROJECT_SEGMENT
from ..session_runner_gate import INITIATOR_EMPLOYEE_CODE_INPUT_KEY, TRIGGER_INPUT_KEY
from .pack_tables import TABLE_REF_ROOT

#: ``source`` values a usage binds through ``inputs`` (``const`` / unset ⇒ ``params``).
BINDABLE_SOURCES = ("skill", "user", "upload", "fetch")
#: Run variables every engine puts on the blackboard (``executor._run``, workflow body).
#: ``_handoff`` exists only on a handed-off run (activities/handoff.py): read it with ``|| null``.
#: ``_trigger`` (#2201) is the server-owned door stamp (ticket poll ``kind=ticket``, chat start
#: ``kind=chat``); a Portal / golden run has none: read it optional (``${_trigger.kind?}``).
#: ``_initiator_employee_code`` (hr-07-fptshop AD-22): the runner's SSO employee code, absent
#: without one — read it optional (``${_initiator_employee_code?}``) and fail loud on empty.
#: ``amended_inputs`` (#3246, R-6): the inputs an approver changed on a card, set only after
#: an amendment (``approval_amendments.AMENDED_INPUTS_VAR``) — read it optional.
RUN_VARS = ("run_id", "initiator", "chain", "_skip_reasons",  # specs/run_terminal.SKIP_REASONS_VAR
            "_handoff", TRIGGER_INPUT_KEY, INITIATOR_EMPLOYEE_CODE_INPUT_KEY, AMENDED_INPUTS_VAR)
#: What an ``mcp_call`` result carries besides the tool's declared outputs (flattened).
MCP_RESULT_KEYS = ("ok", "output", "idempotency_key", "server", "tool", "latency_ms",
                   "delegation_level", "reused")
#: The ``for_each`` step result (``step_for_each.collect``), besides its ``gather`` names.
FOR_EACH_OUTPUTS = {"items": "array", "report": "array", "count": "number",
                    "succeeded": "number", "failed": "number", "skipped": "number",
                    "degraded": "number"}

_REF_RE = re.compile(r"\$\{([^}]+)\}")
_FULL_RE = re.compile(r"^\$\{([^}]+)\}$")

_FAMILY = {
    "table": "table", "dataframe": "table", "frame": "table", "file[]": "table",
    "array": "array", "list": "array",
    "object": "object", "dict": "object",
    "string": "string", "text": "string", "enum": "string", "date": "string",
    "datetime": "string",
    "document": "document",
    "number": "number", "integer": "number", "int": "number", "float": "number",
    "boolean": "boolean", "bool": "boolean",
}
#: input family → value kinds it accepts (``any`` = not statically known: accepted).
_ACCEPTS = {
    "table": {"table", "array", "rows"},
    "array": {"array", "rows", "table"},
    "object": {"object"},
    "string": {"string"},
    "document": {"string", "object", "document"},  # S2b: a reader's document output
    "number": {"number"},
    "boolean": {"boolean"},
}


def family(declared: Any) -> str:
    return _FAMILY.get(str(declared or "").strip().lower(), "any")


def _spec(step: dict) -> dict | None:
    spec = (step.get("config") or {}).get("skill_spec")
    return spec if isinstance(spec, dict) else None


def _is_mcp(spec: dict) -> bool:
    from ..ai.mcp_step import is_mcp_op

    return any(is_mcp_op(op) for op in spec.get("operations") or [])


def usage_problems(spec: dict, step: dict) -> list[str]:
    """Context-free problems of ONE usage's ``inputs`` (``resolve_step`` raises them)."""
    inputs = step.get("inputs")
    if inputs is None:
        return []
    where = f"step {step.get('id')!r}"
    if not isinstance(inputs, dict):
        return [f"{where}: inputs must be an object {{input: binding}}"]
    if _is_mcp(spec):
        return [f"{where}: an MCP tool usage takes its arguments through params, not inputs"]
    declared = {str(i.get("name")): i for i in spec.get("inputs") or [] if isinstance(i, dict)}
    out = []
    for name in sorted(inputs):
        decl = declared.get(name)
        if decl is None:
            out.append(f"{where}: input {name!r} is not declared by "
                       f"{spec.get('skill_id')} ({sorted(declared)})")
        elif decl.get("source") not in BINDABLE_SOURCES:
            out.append(f"{where}: {name!r} is a parameter of {spec.get('skill_id')} — "
                       "set it in params, inputs bind run-time data")
    both = sorted(set(inputs) & set(step.get("params") or {}))
    if both:
        out.append(f"{where}: {both} given in both params and inputs")
    return out


class _Scope:
    def __init__(self, workflow_inputs: list, steps: list[dict], tables: set[str] | None):
        self.inputs = {str(i.get("name")): family(i.get("type"))
                       for i in workflow_inputs or [] if isinstance(i, dict) and i.get("name")}
        self.steps = {str(s.get("id")): s for s in steps if isinstance(s, dict)}
        self.order = [str(s.get("id")) for s in steps if isinstance(s, dict)]
        self.dag = any(isinstance(s, dict) and s.get("depends_on") is not None for s in steps)
        self.tables = tables

    def ancestors(self, step_id: str) -> set[str]:
        if not self.dag:
            return set(self.order[:self.order.index(step_id)]) if step_id in self.order else set()
        seen: set[str] = set()
        todo = list(self.steps.get(step_id, {}).get("depends_on") or [])
        while todo:
            sid = str(todo.pop())
            if sid not in seen:
                seen.add(sid)
                todo += list(self.steps.get(sid, {}).get("depends_on") or [])
        return seen

    def outputs(self, step: dict) -> dict[str, str] | None:
        """Declared fields of a step's result, or ``None`` (not statically known)."""
        if step.get(FOR_EACH_KEY):
            each = step[FOR_EACH_KEY]
            named = each.get("gather") if isinstance(each, dict) else None
            named = named if isinstance(named, dict) else {}  # ``config_problems`` says the rest
            return {**FOR_EACH_OUTPUTS, **{str(k): "array" for k in named}}  # flat lists
        spec = _spec(step)
        if spec is None:
            return None
        out = {str(o.get("name")): family(o.get("type"))
               for o in spec.get("outputs") or [] if isinstance(o, dict)}
        if _is_mcp(spec):
            out.update({k: "any" for k in MCP_RESULT_KEYS})
            from ..tools.mcp_soft_read import DEGRADED_KEYS, ON_ERROR_KEY

            if any(((op or {}).get("params") or {}).get(ON_ERROR_KEY)
                   for op in spec.get("operations") or []):
                out.update({k: "any" for k in DEGRADED_KEYS})  # a degraded read (mcp_soft_read)
        return out


def _ref_kind(ref: str, step: dict, scope: _Scope, where: str) -> tuple[str, list[str]]:
    """Kind of the value ``${ref}`` yields + the problems of the ref."""
    ref = ref.strip()
    if ref.endswith("?"):
        ref = ref[:-1]
    if "||" in ref:
        from ..refs import maybe_literal

        probs = []
        for alt in ref.split("||"):
            if not maybe_literal(alt)[0]:
                probs += _ref_kind(alt, step, scope, where)[1]
        return "any", probs
    parts = ref.split(".")
    root = parts[0]
    if root == TABLE_REF_ROOT:
        if len(parts) != 2:
            return "any", [f"{where}: ${{{ref}}} must be ${{table.<name>}}"]
        if scope.tables is None:  # install: every table ref was bound before this check
            return "any", [f"{where}: ${{{ref}}} was not bound to an installed table"]
        if parts[1] not in scope.tables:
            return "any", [f"{where}: table {parts[1]!r} is not in the pack's tables "
                           f"({sorted(scope.tables)})"]
        return "table", []
    if step.get(FOR_EACH_KEY) and root == item_var(step):
        return "any", []
    if root == "item":
        return "any", [f"{where}: ${{{ref}}} — 'item' exists only in a for_each step"]
    if root in scope.inputs:
        return (scope.inputs[root] if len(parts) == 1 else "any"), []
    if root in RUN_VARS:
        return "string", []
    source = scope.steps.get(root)
    if source is None:
        return "any", [f"{where}: ${{{ref}}} names no workflow input, step or table"]
    if root not in scope.ancestors(str(step.get("id"))):
        return "any", [f"{where}: ${{{ref}}} reads step {root!r}, which does not run "
                       "before it (add it to depends_on)"]
    if len(parts) == 1:
        return "object", []
    fields = scope.outputs(source)
    if fields is None:
        return "any", []
    if parts[1] not in fields:
        return "any", [f"{where}: {parts[1]!r} is not an output of step {root!r} "
                       f"({sorted(fields)})"]
    if len(parts) > 2 and PROJECT_SEGMENT in parts[2:]:
        return "array", []  # ``${step.rows.*.col}``: a column → list (refs.walk_path)
    return (fields[parts[1]] if len(parts) == 2 else "any"), []


def _value_kind(value: Any, step: dict, scope: _Scope, where: str) -> tuple[str, list[str]]:
    if isinstance(value, str):
        full = _FULL_RE.match(value)
        if full:
            return _ref_kind(full.group(1), step, scope, where)
        probs = []
        for inner in _REF_RE.findall(value):
            probs += _ref_kind(inner, step, scope, where)[1]
        return "string", probs
    if isinstance(value, bool):
        return "boolean", []
    if isinstance(value, (int, float)):
        return "number", []
    if isinstance(value, dict):
        probs = []
        for k, v in value.items():
            probs += _value_kind(v, step, scope, f"{where}.{k}")[1]
        return "object", probs
    if isinstance(value, list):
        probs, kinds = [], []
        for i, v in enumerate(value):
            kind, p = _value_kind(v, step, scope, f"{where}[{i}]")
            kinds.append(kind)
            probs += p
        rows = bool(kinds) and all(k in ("object", "any") for k in kinds)
        return ("rows" if rows else "array"), probs
    return "any", []


def check_workflow(workflow_inputs: list, steps: list[dict], *,
                   tables: set[str] | None = None, strict_unbound: bool = True) -> list[str]:
    """Every data-flow problem of resolved usage steps (``resolve_step`` / lint output:
    ``config.skill_spec`` embedded, ``inputs`` kept). ``tables`` = the pack's table names
    (lint), ``None`` at install (refs already bound). ``strict_unbound=False`` (install)
    checks unbound required inputs only on steps that declare ``inputs``."""
    scope = _Scope(workflow_inputs, steps, tables)
    out: list[str] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        sid = str(step.get("id"))
        out += config_problems(step)
        if step.get("activity") == "notify_send":
            from services.notifications.bots import config_problems as bot_problems

            from ..activities.notify_digest import digest_config_problems
            out += digest_config_problems(step) + bot_problems(step)
        if step.get(FOR_EACH_KEY):
            cfg = step[FOR_EACH_KEY]
            as_var = item_var(step)
            if as_var in scope.inputs or as_var in scope.steps or as_var == TABLE_REF_ROOT:
                out.append(f"step {sid!r} for_each.as {as_var!r} shadows a workflow input, "
                           "a step or the table root")
            over = cfg.get("over") if isinstance(cfg, dict) else None
            if isinstance(over, str) and _FULL_RE.match(over):
                kind, probs = _ref_kind(_FULL_RE.match(over).group(1),
                                        {**step, FOR_EACH_KEY: None}, scope,
                                        f"step {sid!r} for_each.over")
                out += probs
                if kind not in ("array", "table", "rows", "any"):
                    out.append(f"step {sid!r} for_each.over yields a {kind}, not a list")
        spec = _spec(step)
        if spec is None:
            continue
        out += usage_problems(spec, step)
        bound = step.get("inputs") if isinstance(step.get("inputs"), dict) else None
        declared = [i for i in spec.get("inputs") or []
                    if isinstance(i, dict) and i.get("source") in BINDABLE_SOURCES]
        if _is_mcp(spec):
            continue
        if bound is not None or strict_unbound:
            missing = sorted(str(i["name"]) for i in declared
                             if i.get("required") and str(i["name"]) not in (bound or {}))
            if missing:
                out.append(f"step {sid!r}: required input(s) {missing} of "
                           f"{spec.get('skill_id')} are not bound (inputs)")
        for decl in declared:
            name = str(decl["name"])
            if bound is None or name not in bound:
                continue
            kind, probs = _value_kind(bound[name], step, scope, f"step {sid!r} input {name!r}")
            out += probs
            want = family(decl.get("type"))
            if want != "any" and kind != "any" and kind not in _ACCEPTS.get(want, {kind}):
                out.append(f"step {sid!r} input {name!r}: {decl.get('type')} expected, the "
                           f"binding yields a {kind}")
    return list(dict.fromkeys(out))


def assert_installable(workflow: dict, steps: list[dict], error: type[Exception]) -> None:
    """Install door (loader ``_seed_workflow``): raise ``error`` with every problem of the
    RESOLVED steps (tables bound, unbound-required only where ``inputs`` is declared)."""
    problems = check_workflow((workflow.get("definition") or {}).get("inputs") or [], steps,
                              strict_unbound=False)
    if problems:
        raise error(f"workflow {workflow.get('id')!r}: " + "; ".join(problems))


def table_refs(value: Any) -> list[str]:
    """Names of every ``${table.<name>}`` in a binding (first-seen order)."""
    found: list[str] = []
    if isinstance(value, str):
        for inner in _REF_RE.findall(value):
            parts = inner.strip().rstrip("?").split(".")
            if parts[0] == TABLE_REF_ROOT and len(parts) == 2 and parts[1] not in found:
                found.append(parts[1])
    elif isinstance(value, dict):
        for v in value.values():
            found += [n for n in table_refs(v) if n not in found]
    elif isinstance(value, list):
        for v in value:
            found += [n for n in table_refs(v) if n not in found]
    return found


def bind_tables(value: Any, rows_by_name: dict[str, list]) -> Any:
    """``${table.<name>}`` (a WHOLE binding value) → that table's rows. A table ref inside
    a larger string has no meaning (a table is not text) and stays for the check."""
    if isinstance(value, str):
        full = _FULL_RE.match(value)
        if full:
            parts = full.group(1).strip().split(".")
            if parts[0] == TABLE_REF_ROOT and len(parts) == 2 and parts[1] in rows_by_name:
                return rows_by_name[parts[1]]
        return value
    if isinstance(value, dict):
        return {k: bind_tables(v, rows_by_name) for k, v in value.items()}
    if isinstance(value, list):
        return [bind_tables(v, rows_by_name) for v in value]
    return value


__all__ = [
    "BINDABLE_SOURCES", "assert_installable", "bind_tables", "check_workflow", "family", "table_refs",
    "usage_problems",
]
