"""Compare embedded op chains with published library definitions."""
from __future__ import annotations

import re
from typing import Any

from services.runtime.workforce_seed.skill_library import _TOKEN_RE


def _matches(template: Any, value: Any, names: set[str], bound: dict[str, Any]) -> bool:
    if isinstance(template, dict):
        return isinstance(value, dict) and template.keys() == value.keys() and all(
            _matches(v, value[k], names, bound) for k, v in template.items())
    if isinstance(template, list):
        return isinstance(value, list) and len(template) == len(value) and all(
            _matches(a, b, names, bound) for a, b in zip(template, value))
    if not isinstance(template, str):
        return type(template) is type(value) and template == value
    token = _TOKEN_RE.fullmatch(template)
    if token and (name := token[1]) in names:
        previous = bound.setdefault(name, value)
        return type(previous) is type(value) and previous == value
    if not isinstance(value, str):
        return False
    parts = []
    groups: dict[str, str] = {}
    end = 0
    for token in _TOKEN_RE.finditer(template):
        name = token[1]
        if name not in names:
            continue
        parts.append(re.escape(template[end:token.start()]))
        if name in bound:
            parts.append(re.escape(str(bound[name])))
        elif name in groups:
            parts.append(f"(?P={groups[name]})")
        else:
            groups[name] = f"p{len(groups)}"
            parts.append(f"(?P<{groups[name]}>.*?)")
        end = token.end()
    if not parts:
        return template == value
    parts.append(re.escape(template[end:]))
    match = re.fullmatch("".join(parts), value, flags=re.DOTALL)
    if match is None:
        return False
    bound.update({name: match[group] for name, group in groups.items()})
    return True


def matches_filled_chain(library: dict, embedded: dict) -> bool:
    operations = library.get("operations") or []
    copied = embedded.get("operations") or []
    if not operations or len(operations) != len(copied):
        return False
    names = {entry["name"] for entry in library.get("inputs") or []
             if isinstance(entry, dict) and isinstance(entry.get("name"), str)}
    if not names:
        return False
    bound: dict[str, Any] = {}
    for left, right in zip(operations, copied):
        if not isinstance(left, dict) or not isinstance(right, dict):
            return False
        if left.keys() != right.keys() or any(left[k] != right[k] for k in left if k != "params"):
            return False
        if not _matches(left.get("params"), right.get("params"), names, bound):
            return False
    return bool(bound)
