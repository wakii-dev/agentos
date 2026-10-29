"""Keep only the declared items of a tool answer — AT THE HUB, before anything is stored.

Harness (rules §0): **Security** (data minimisation, NĐ 13/2023) at the **Tool** door. A
READ tool may answer more than the step is allowed to keep: Jira's ``jira_get_project_role``
lists every person AND group in a role, while a step that suggests groups before a grant
may keep the groups only (spec access-request-chat-self-service R-6, OQ-13). The answer
goes, in this order, into the ``tool_invocations`` ledger (``response_redacted``), the
``tool.call.succeeded`` audit payload, the activity result (Temporal history) and the step
output (``activities/mcp_call``) — so a later table step cannot drop it "before it is
stored". The read op therefore DECLARES what it keeps (``params.keep_items``, data in the
library definition) and the hub applies it right after the output contract check
(``mcp_client_hub.call_tool``); the offline golden engine applies the same function.

Shape (``op.params.keep_items``)::

    {"field": "actors",                                  # the array of the answer
     "where": {"type": ["atlassian-group-role-actor"]},  # REQUIRED allow-list: an item is
                                                         #   kept only when EVERY key's
                                                         #   value is one of its values
     "drop": {"name": "${exclude_groups}"},              # optional: then drop an item
                                                         #   when ANY key's value is listed
     "select": {"group": "name", "role": "/name"}}       # optional: the kept item becomes
                                                         #   exactly these keys — an item
                                                         #   key, or "/<key>" of the answer

Values compare as text, case-insensitively (Jira names are). ``where`` is an allow-list on
purpose: an item of a kind nobody declared (a new actor type) is dropped, never kept by
default. A value list may be ONE ``${ref}`` while it is still a definition (a usage
parameter fills it; ``skill_library.apply_params``); at call time it must be a list.
Fail loud (:class:`KeepItemsError`): a bad declaration, or an answer whose ``field`` is
neither absent/``null`` nor a list. Pure (no I/O).
"""
from __future__ import annotations

import re
from typing import Any

#: ``params`` key of an MCP read op (``operation_kinds.schema.json`` ``params_fetch``) and
#: input key of the compiled ``mcp_call`` step (``ai/mcp_step``).
KEEP_ITEMS_KEY = "keep_items"
_KEYS = {"field", "where", "drop", "select"}
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_REF_RE = re.compile(r"^\$\{[^}]+\}$")


class KeepItemsError(ValueError):
    """A ``keep_items`` declaration that cannot run, or an answer it cannot be applied to."""


def _values_problem(values: Any, where: str, *, bound: bool) -> str | None:
    if not bound and isinstance(values, str) and _REF_RE.match(values):
        return None  # a usage parameter fills it
    if not isinstance(values, list) or not all(
            isinstance(v, (str, int)) and not isinstance(v, bool) for v in values):
        return f"{where} must be a list of texts"
    return None


def _match_problems(match: Any, where: str, *, required: bool, bound: bool) -> list[str]:
    if match is None and not required:
        return []
    if not isinstance(match, dict) or not match:
        return [f"{where} must be a non-empty object {{item key: [values]}}"]
    out = []
    for key, values in match.items():
        if not _NAME_RE.match(str(key)):
            out.append(f"{where}: {key!r} is not an item key")
        problem = _values_problem(values, f"{where}.{key}", bound=bound)
        if problem:
            out.append(problem)
        elif required and values == []:
            out.append(f"{where}.{key} is empty — the allow-list would keep nothing")
    return out


def problems(spec: Any, *, bound: bool = False) -> list[str]:
    """Static problems of a ``keep_items`` declaration (empty = valid). ``bound`` = the
    values must be lists now (call time), not a ``${ref}`` still to be filled."""
    if not isinstance(spec, dict):
        return ["keep_items must be an object {field, where, drop?, select?}"]
    out = [f"keep_items: unknown key(s) {sorted(set(spec) - _KEYS)}"] if set(spec) - _KEYS else []
    if not _NAME_RE.match(str(spec.get("field") or "")):
        out.append("keep_items.field must name the answer's array")
    out += _match_problems(spec.get("where"), "keep_items.where", required=True, bound=bound)
    out += _match_problems(spec.get("drop"), "keep_items.drop", required=False, bound=bound)
    select = spec.get("select")
    if select is not None:
        if not isinstance(select, dict) or not select:
            out.append("keep_items.select must be a non-empty object {out key: source}")
        else:
            for name, source in select.items():
                src = str(source or "")
                if not _NAME_RE.match(str(name)) or not _NAME_RE.match(src.removeprefix("/")):
                    out.append(f"keep_items.select: {name!r} ← {source!r} is not "
                               "'<item key>' or '/<answer key>'")
    return out


def _text(value: Any) -> str:
    return str(value).casefold() if value is not None else ""


def _hits(item: dict, match: dict, *, every: bool) -> bool:
    tests = (_text(item.get(k)) in {_text(v) for v in values} for k, values in match.items())
    return all(tests) if every else any(tests)


def apply(answer: Any, spec: Any) -> Any:
    """``answer`` with only the declared items of ``spec['field']`` (module doc). ``spec``
    ``None`` ⇒ the answer unchanged; anything else is checked (bound) first."""
    if spec is None:
        return answer
    issues = problems(spec, bound=True)
    if issues:
        raise KeepItemsError("; ".join(issues))
    if not isinstance(answer, dict):
        raise KeepItemsError("keep_items applies to an object answer")
    field = spec["field"]
    items = answer.get(field)
    if items is None:
        items = []
    if not isinstance(items, list):
        raise KeepItemsError(f"keep_items: the answer's {field!r} is not a list")
    where, drop, select = spec["where"], spec.get("drop") or {}, spec.get("select")
    kept = [i for i in items if isinstance(i, dict) and _hits(i, where, every=True)
            and not (drop and _hits(i, drop, every=False))]
    if select:
        kept = [{name: (answer.get(src[1:]) if src.startswith("/") else item.get(src))
                 for name, src in select.items()} for item in kept]
    return {**answer, field: kept}


def keep_at_hub(answer: Any, spec: Any) -> Any:
    """:func:`apply` for ``mcp_client_hub.call_tool``: a failure is the call's schema error
    (counted and audited like a broken output contract), never a raw answer let through."""
    if spec is None:
        return answer
    from .mcp_client_hub import McpCallError

    try:
        return apply(answer, spec)
    except KeepItemsError as exc:
        raise McpCallError(f"Kết quả trả về: {exc}", reason="schema") from exc


__all__ = ["KEEP_ITEMS_KEY", "KeepItemsError", "apply", "keep_at_hub", "problems"]
