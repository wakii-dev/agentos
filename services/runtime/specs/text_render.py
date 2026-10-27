"""Sentences a PERSON reads, filled from the run's blackboard — both engines.

Harness component (rules.md §0): **Governance** (what the approver sees) +
**Orchestration** (why a run stopped). The engines' ``${ref}`` resolver
(``workflow_resolve._resolve`` / ``executor._resolve_value``) stringifies an embedded
value with ``str()``, so a list reads ``['jira-software-users', 'tads-members']`` — fine
for a tool argument, not for an approval card or a stop reason. :func:`render_text` is
the ONE display rule: an embedded list reads ``a, b``, a missing value is empty, a
``${ref?}`` is the same ref, ``${ref || 'không yêu cầu'}`` names an empty value. Used for the ``approval`` step's ``payload`` (title / summary
/ why — display-only, never a tool argument) and the ``degrade_when_skipped`` reason
(``run_terminal``). A FULL-match value (``"${s.groups}"``) keeps its type.

Pure; module-level imports only (it runs inside the Temporal workflow sandbox).
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from ..refs import maybe_literal
from ..workflow_resolve import _lookup

_REF_RE = re.compile(r"\$\{([^}]+)\}")


def _value(ref: str, vars_: Mapping[str, Any]) -> Any:
    """The engines' own lookup (dotted path, ``a || b`` / ``a || 'text'`` fallback); an
    empty string or list counts as missing so a fallback can name it."""
    path = ref.strip().rstrip("?").strip()
    if " || " in path:
        for alt in path.split(" || "):
            is_literal, literal = maybe_literal(alt)
            value = literal if is_literal else _lookup(alt.strip(), dict(vars_))
            if value not in (None, "", []):
                return value
        return None
    return _lookup(path, dict(vars_))


def render_text(template: str, vars_: Mapping[str, Any]) -> str:
    """``template`` with every ``${ref}`` filled for a reader (module doc)."""
    def repl(match: "re.Match[str]") -> str:
        value = _value(match.group(1), vars_)
        if isinstance(value, (list, tuple)):
            return ", ".join(str(v) for v in value if v is not None)
        return "" if value is None else str(value)

    return _REF_RE.sub(repl, str(template))


def resolve_display(val: Any, vars_: Mapping[str, Any],
                    resolve: Callable[[Any, Any], Any]) -> Any:
    """``val`` (an approval payload) resolved by the engine's own ``resolve`` except that
    a string EMBEDDING refs is rendered by :func:`render_text`."""
    if isinstance(val, str) and _REF_RE.search(val) and not _REF_RE.fullmatch(val):
        return render_text(val, vars_)
    if isinstance(val, dict):
        return {k: resolve_display(v, vars_, resolve) for k, v in val.items()}
    if isinstance(val, list):
        return [resolve_display(v, vars_, resolve) for v in val]
    return resolve(val, vars_)


__all__ = ["render_text", "resolve_display"]
