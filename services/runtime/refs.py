"""Shared blackboard-reference primitives for BOTH execution engines.

The Temporal workflow body (``services.runtime.workflow``) and the in-process dev
executor (``services.runtime.executor``) each resolve ``${ref}`` placeholders against
the run's blackboard (``vars_``). This module holds the ONE shared exception type +
literal-detection helper so the two engines fail IDENTICALLY (MR-M / P3-3 parity) —
a required ``${ref}`` that resolves to ``None`` raises the SAME
``UnresolvedReferenceError`` on both engines, catchable by one ``isinstance`` in a
parity test.

Pure stdlib (no Temporal / no DB import) so it is safe to import from the workflow
module's top level without dragging extra dependencies into the deterministic
workflow sandbox.
"""
from __future__ import annotations

from typing import Any


class UnresolvedReferenceError(Exception):
    """MR-M / P3-3: a REQUIRED full-match ``${ref}`` resolved to ``None``.

    Raised (under the ``fail-loud-missing-ref-v1`` patch in the Temporal body / in
    the dev executor for parity) when a step input is exactly ``${ref}`` — its value
    IS a single reference — and that ref resolves to nothing, AND the ref is neither
    optional (``${ref?}``) nor carries a ``|| fallback``. Surfacing it loudly stops a
    step from silently running with a ``None`` it expected to be real data (the old
    behaviour returned ``None`` and the downstream op operated on nothing). In the
    Temporal body it is mapped to a non_retryable ``ApplicationError`` by the
    run-level except (a missing-ref is deterministic — a retry resolves identically).
    """

    def __init__(self, ref: str) -> None:
        self.ref = ref
        super().__init__(
            f"unresolved required reference ${{{ref}}} — the step input refers to a "
            f"value that is missing/None. Make it optional (${{{ref}?}}) or supply a "
            f"fallback (${{{ref} || 'default'}}) if absence is acceptable."
        )


def maybe_literal(token: str) -> tuple[bool, Any]:
    """If ``token`` is a literal (quoted string / number / bool / null), return
    ``(True, value)``; otherwise ``(False, None)`` — it's a dotted lookup path.

    Lets a ``|| 'default'`` (or ``|| 0`` / ``|| false``) fallback resolve to the
    literal instead of being looked up as a (missing) variable path."""
    t = token.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        return True, t[1:-1]
    low = t.lower()
    if low in ("true", "false"):
        return True, low == "true"
    if low in ("null", "none"):
        return True, None
    try:
        return True, int(t)
    except ValueError:
        pass
    try:
        return True, float(t)
    except ValueError:
        pass
    return False, None
