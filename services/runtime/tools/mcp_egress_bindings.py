"""Bind an approval to the external content it lets out (spec mcp-external-gateway R-6, T-10).

Harness component (rules.md §0): **Governance**. The egress guard (``mcp_egress_guard``)
lets an external WRITE leave only when an APPROVED approval of the run, decided by a
person, carries an ``egress_bindings`` entry for that step with the SAME content hash.
This module writes those entries when the approval is CREATED, so what the approver sees
is exactly what may be sent; content changed afterwards no longer matches (blocked).

Two halves, split by the Temporal determinism rule:

* :func:`egress_candidates` — PURE (no I/O, sandbox-safe, called in the workflow body):
  every ``mcp_call`` WRITE step downstream of the approval whose arguments resolve
  against the blackboard NOW. An argument that cannot be resolved yet is not a candidate
  ⇒ that write will be blocked ``approval_missing`` at send time (fail-closed).
* :func:`bindings_for` — in the ``record_governed_approval_step`` activity: keeps the
  candidates whose server is in the external zone (the registry is the one source) and
  turns each into ``mcp_egress_guard.approval_binding`` with its ``external_content``
  flag (untrusted lineage, T-7), which the approval card shows as "nội dung từ bên ngoài".
"""
from __future__ import annotations

from typing import Any, Callable

#: The approval payload key the workflow body fills and the activity consumes (never
#: persisted: the activity replaces it with ``egress_bindings``).
CANDIDATES_KEY = "_egress_candidates"
_MCP_ACTIVITY = "mcp_call"


def _descendants(steps: list[dict], root: str) -> set[str]:
    children: dict[str, set[str]] = {}
    for s in steps:
        for parent in s.get("depends_on") or []:
            children.setdefault(str(parent), set()).add(str(s.get("id")))
    seen: set[str] = set()
    frontier = [root]
    while frontier:
        for child in children.get(frontier.pop(), set()) - seen:
            seen.add(child)
            frontier.append(child)
    return seen


def egress_candidates(steps: list[dict], approval_step_id: str, vars_: dict[str, Any],
                      resolve: Callable[..., Any]) -> list[dict[str, Any]]:
    """Downstream ``mcp_call`` writes with their arguments resolved now (pure)."""
    steps = [s for s in steps or [] if isinstance(s, dict)]
    below = _descendants(steps, str(approval_step_id))
    out: list[dict[str, Any]] = []
    for step in steps:
        inputs = step.get("inputs") or {}
        if (str(step.get("id")) not in below or step.get("activity") != _MCP_ACTIVITY
                or inputs.get("compiled_effects") == "read"):
            continue
        try:
            arguments = resolve(inputs.get("arguments") or {}, vars_, fail_loud=True)
        except Exception:  # noqa: BLE001 - unresolvable now ⇒ no binding ⇒ blocked later
            continue
        if isinstance(arguments, dict):
            out.append({"step_id": str(step["id"]), "server": str(inputs.get("server") or ""),
                        "tool": str(inputs.get("tool") or ""), "arguments": arguments})
    return out


def bindings_for(conn, *, tenant_id: str, run_id: str,
                 candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ``egress_bindings`` of an approval: one per EXTERNAL-zone candidate."""
    from .mcp_egress_guard import approval_binding
    from .mcp_external_call import run_definition, zone_lookup
    from .mcp_provenance import EXTERNAL_ZONE, untrusted_lineage

    if not candidates:
        return []
    zone_of = zone_lookup(conn, tenant_id)
    definition, _ = run_definition(conn, run_id)
    out = []
    for cand in candidates:
        if zone_of(cand["server"]) != EXTERNAL_ZONE:
            continue
        out.append(approval_binding(
            step_id=cand["step_id"], server_key=cand["server"], tool_name=cand["tool"],
            arguments=cand["arguments"],
            untrusted_sources=untrusted_lineage(definition, cand["step_id"], zone_of)))
    return out


__all__ = ["CANDIDATES_KEY", "bindings_for", "egress_candidates"]
