"""Validate pack contracts that are only enforced after install."""
from __future__ import annotations

import ast
import json
import re
from typing import Any

from _pack_lint_checks import Finding, walk
from services.runtime.ai.chat_card_run_result import CHAT_RESULT_MAX_COLUMNS
from services.runtime.run_result_tables import declared_result_entries
from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN
from services.runtime.workforce_seed.data_flow import table_refs


def check_regex(value: Any, where: str) -> list[Finding]:
    """Check table regex fields and literal pattern arguments in expressions."""
    found = []
    for at, key, node in walk(value, where):
        if at.startswith("$.tables[") and ".rows[" in at:
            patterns = node if key in ("all_of", "none_of") and isinstance(node, list) else [node]
            if key in ("pattern", "all_of", "none_of"):
                found.extend(_regex_length(pattern, at) for pattern in patterns
                             if isinstance(pattern, str) and len(pattern) > _MAX_REGEX_PATTERN)
        if not isinstance(node, str) or not re.search(r"\bregex_(match|extract)\s*\(", node):
            continue
        try:
            tree = ast.parse(node.strip(), mode="eval")
        except SyntaxError:
            continue
        for call in ast.walk(tree):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id in ("regex_match", "regex_extract") and len(call.args) >= 2
                    and isinstance(pattern := call.args[1], ast.Constant)
                    and isinstance(pattern.value, str) and len(pattern.value) > _MAX_REGEX_PATTERN):
                found.append(_regex_length(pattern.value, at))
    return found


def _regex_length(pattern: str, at: str) -> Finding:
    return Finding("regex_length", at, f"regex has {len(pattern)} characters, "
                   f"limit is {_MAX_REGEX_PATTERN}")


def check_table_install_order(pack: dict, steps: list, ctx, where: str) -> list[Finding]:
    """A cross-pack table must already be installed by the time auto-sync binds it."""
    from services.runtime.workforce_seed.pack_tables import pack_tables

    order = ctx.sync_order
    pack_id = pack.get("pack_id")
    if pack_id not in order:
        return []
    own = {t["name"] for t in pack_tables(pack) if isinstance(t, dict) and "name" in t}
    found = []
    from services.runtime.workforce_seed.pack_v2 import PackShapeError, deployment_tenants

    try:
        tenants = set(deployment_tenants(pack, None))
    except PackShapeError:
        return []
    for name in table_refs([step.get("inputs") for step in steps if isinstance(step, dict)]):
        owners = (ctx.table_owners or {}).get(name, {})
        eligible = [owner for owner, scope in owners.items() if tenants <= scope]
        if name in own or not eligible:
            continue
        if not any(owner in order and order[owner] < order[pack_id] for owner in eligible):
            found.append(Finding("table_install_order", where, f"table {name!r} from "
                                 f"{', '.join(sorted(eligible))} must be installed before {pack_id} "
                                 "in the pack sync manifest"))
    return found


def check_first_result_width(definition: dict, where: str) -> list[Finding]:
    """The first declared column list is the minimum rendered width."""
    entries = declared_result_entries(definition)
    if entries and len(entries[0].columns or []) > CHAT_RESULT_MAX_COLUMNS:
        return [Finding("result_width", f"{where}.definition.result_steps[0]",
                        f"step {entries[0].step_id!r} declares {len(entries[0].columns)} "
                        f"columns, the chat limit is {CHAT_RESULT_MAX_COLUMNS}")]
    return []


def tool_argument_problems(schema: dict, args: dict, tool: str) -> list[str]:
    """Check known values and validate combined schema constraints on literal calls."""
    import jsonschema

    props = schema.get("properties") or {}
    out = []
    if props or schema.get("additionalProperties") is False:
        out.extend(f"argument {name!r} is not an input of {tool} ({sorted(props)})"
                   for name in sorted(set(args) - set(props)))
    out.extend(f"required argument {name!r} of {tool} is missing"
               for name in sorted(set(schema.get("required") or []) - set(args)))
    templated = {name for name, value in args.items()
                 if re.search(r"\$\{|\{\{", json.dumps(value, ensure_ascii=False))}
    validator = jsonschema.Draft202012Validator(schema)
    for name, value in args.items():
        if name in props and name not in templated:
            error = next(validator.descend(value, props[name]), None)
            if error is not None:
                out.append(f"argument {name!r}: {error.message}")
    if not templated:
        out.extend(f"{tool}: {error.message}"
                   for error in validator.iter_errors(args)
                   if list(error.schema_path) not in (["required"], ["additionalProperties"])
                   and (not error.schema_path or error.schema_path[0] != "properties"))
    return out
