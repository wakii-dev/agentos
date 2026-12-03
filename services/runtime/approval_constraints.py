"""The write constraints an approval's amended values must still meet (#2167 R-4).

Split out of ``approval_amendments`` (size budget): behaviour unchanged. The decide route
reaches it through ``approval_amendments.required_missing``. Stdlib + the one constraint
resolver ``tools.option_exclusions.validate_constraints``.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from .approval_amendments import _before, multi_items

#: A param that is exactly one input reference (``${group}``) — no expression, no path.
_SINGLE_REF_RE = re.compile(r"^\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}$")


def _certain_input(step: Mapping[str, Any], argument: str, rule: Any,
                   values: Mapping[str, Any]) -> str | None:
    """The run input a declared write constraint reads when that is CERTAIN before the
    write: ``value_from`` naming an input, or the argument's param being exactly
    ``${<input>}``. Anything else (an expression, a step output) → ``None``: the hub
    write guard (``option_exclusions.guard_write``) checks the rendered argument."""
    if not isinstance(rule, Mapping):
        return None
    if "value_from" in rule:
        path = rule.get("value_from")
        return path if isinstance(path, str) and path in values else None
    param: Any = step.get("params") or {}
    for part in argument.split("."):
        param = param.get(part) if isinstance(param, Mapping) else None
    match = _SINGLE_REF_RE.match(param) if isinstance(param, str) else None
    return match.group(1) if match and match.group(1) in values else None


def constraint_problems(definition: Mapping[str, Any] | None, step_id: str,
                        values: Mapping[str, Any]) -> dict[str, str]:
    """``{input: reason}`` for each write after approval ``step_id`` whose declared
    ``config.input_constraints`` refuses the EFFECTIVE value of the input it certainly
    reads (#2167 R-4: the workflow precheck — a carried, un-amended system group is
    refused before consent is recorded, not by a failed write after it). The ONE
    resolver ``option_exclusions.validate_constraints``; blank values are left to the
    step's guard."""
    from .tools.option_exclusions import ExclusionError, validate_constraints

    steps = [s for s in (definition or {}).get("steps") or () if isinstance(s, Mapping)]
    skip = {s.get("id") for s in _before(steps, step_id)} | {step_id}
    out: dict[str, str] = {}
    for step in steps:
        config = step.get("config")
        constraints = config.get("input_constraints") if isinstance(config, Mapping) else None
        if step.get("id") in skip or not isinstance(constraints, Mapping):
            continue
        for argument, rule in constraints.items():
            name = _certain_input(step, str(argument), rule, values)
            for item in multi_items(values.get(name)) if name else ():
                try:
                    validate_constraints(definition or {}, {argument: {
                        "exclude_policy": rule.get("exclude_policy"), "value_from": "v"}},
                        {}, values={"v": item})
                except ExclusionError as exc:
                    out.setdefault(name, f"Không được dùng «{item}»: {exc}")
    return out
