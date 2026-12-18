"""MCP call targets chosen at run time from a declared list (spec ams-log-trace-multi-chain
R-6, AD-4, AD-5).

Harness mapping (rules §0): **Tool** (which registry tool a step may reach) +
**Validation** (a resolved target outside the list fails loud, before any call).

An MCP READ op (``fetch`` + ``source: "mcp"``) names ``server`` and ``tool`` as literals,
or — this module — as ONE full-match ``${…}`` binding the engine resolves at run time
(e.g. ``${item.server}`` of a step-level ``for_each`` over a table of sources). A bound
op must declare ``allowed_targets: [{server, tool}, …]`` (literal pairs); the resolved
pair must be one of them. Same shape as ``workflow_call.target_workflow`` +
``allowed_targets`` (``activities/handoff.allowed_target``).

Every reader of "which (server, tool) does this step call" goes through
:func:`call_targets`: the build gate (``mcp_gate``) and the credential readiness /
binding (``mcp_credentials_resolve.definition_usages``) treat each listed pair exactly
as a literal step would be treated. The run-time check is :func:`target_refusal`.

Rules (one place):
* a binding is a string that IS one ``${…}`` (no text around it);
* only a READ may bind (a write's target is part of what its approval approves);
* bound ⇒ ``allowed_targets`` is a non-empty list of distinct literal ``{server, tool}``;
* a literal side constrains the list: every pair must carry that literal (a pair that
  can never match is an authoring error, not dead data);
* ``allowed_targets`` beside two literals is allowed only when it holds exactly that pair.
Stdlib only.
"""
from __future__ import annotations

import json
import re
from typing import Any

#: ``params`` key of the MCP read op and input key of the compiled ``mcp_call`` step.
ALLOWED_TARGETS_KEY = "allowed_targets"
#: Mirrors ``operation_kinds.schema.json`` ``$defs/mcpServerKey`` / ``mcpToolName``.
SERVER_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
TOOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
_BINDING_RE = re.compile(r"^\$\{[^}]+\}$")

#: ``output_schema`` keyword of a tool only an activity of the platform may call, from inside
#: its own code (``folder_transfer``): its answer is a credential (an upload link), or it is the
#: other half of such an exchange. It is offered to nobody (chat, Dạy việc, examples) and
#: refused as a step of its own, because a plain call stores and shows its answer. On the
#: OUTPUT schema: the platform owns that one, a catalog refresh rewrites the input schema.
ACTIVITY_ONLY_KEY = "x-agentos-activity-only"


def is_activity_only(output_schema: Any) -> bool:
    if isinstance(output_schema, str):
        try:
            output_schema = json.loads(output_schema)
        except ValueError:
            return False
    return isinstance(output_schema, dict) and output_schema.get(ACTIVITY_ONLY_KEY) is True


def is_binding(value: Any) -> bool:
    """True for a string that is exactly ONE ``${…}`` (resolved by the engine)."""
    return isinstance(value, str) and bool(_BINDING_RE.match(value.strip()))


def is_bound(params: dict) -> bool:
    """Does this op / compiled step choose its server or tool at run time?"""
    return is_binding(params.get("server")) or is_binding(params.get("tool"))


def _pairs(allowed: Any) -> list[tuple[str, str]] | None:
    """The literal pairs of a well-formed list, else ``None``."""
    if not isinstance(allowed, list) or not allowed:
        return None
    out: list[tuple[str, str]] = []
    for entry in allowed:
        if not (isinstance(entry, dict) and set(entry) == {"server", "tool"}):
            return None
        server, tool = entry["server"], entry["tool"]
        if not (isinstance(server, str) and SERVER_RE.match(server)
                and isinstance(tool, str) and TOOL_RE.match(tool)):
            return None
        out.append((server, tool))
    return out if len(set(out)) == len(out) else None


def target_problems(params: dict, *, effects: str) -> list[str]:
    """Build-time problems of ``server`` / ``tool`` / ``allowed_targets`` (empty = valid)."""
    server, tool = params.get("server"), params.get("tool")
    allowed = params.get(ALLOWED_TARGETS_KEY)
    bound = is_bound(params)
    if bound and effects != "read":
        return ["server/tool may be a ${…} binding on a READ (fetch) op only — a write "
                "names its target literally"]
    if allowed is None:
        return ([f"server/tool chosen at run time ({server!r}, {tool!r}) need "
                 f"{ALLOWED_TARGETS_KEY}: [{{server, tool}}, …]"] if bound else [])
    pairs = _pairs(allowed)
    if pairs is None:
        return [f"{ALLOWED_TARGETS_KEY} must be a non-empty list of distinct "
                "{server, tool} literal pairs (no binding: the list is fixed when the "
                f"workflow is built), got {allowed!r}"]
    out: list[str] = []
    for side, value in (("server", server), ("tool", tool)):
        if is_binding(value):
            continue
        stray = [p for p in pairs if p[0 if side == "server" else 1] != value]
        if stray:
            out.append(f"{ALLOWED_TARGETS_KEY} pair(s) {stray} can never match the literal "
                       f"{side} {value!r}")
    return out


def call_targets(inputs: dict) -> list[tuple[str, str]]:
    """Every ``(server, tool)`` a step may call: the literal pair, or — bound — each pair
    of ``allowed_targets`` (``[]`` when bound without a valid list: the caller refuses).
    A folder transfer's ``confirm`` tool is a second literal pair on the same server."""
    if is_bound(inputs):
        return _pairs(inputs.get(ALLOWED_TARGETS_KEY)) or []
    server, confirm = str(inputs.get("server") or ""), inputs.get("confirm")
    out = [(server, str(inputs.get("tool") or ""))]
    if isinstance(confirm, dict) and confirm.get("tool"):
        out.append((server, str(confirm["tool"])))
    return out


def target_servers(inputs: dict) -> list[str]:
    """Distinct servers of :func:`call_targets`, first-seen order (credential usages)."""
    seen: list[str] = []
    for server, _ in call_targets(inputs):
        if server not in seen:
            seen.append(server)
    return seen


def target_refusal(inputs: dict, server: str, tool: str) -> str | None:
    """Run time: ``None`` when the RESOLVED pair may be called, else the reason (Vietnamese,
    person-facing). No ``allowed_targets`` ⇒ a literal step: nothing to check here."""
    allowed = inputs.get(ALLOWED_TARGETS_KEY)
    if allowed is None:
        return None
    pairs = _pairs(allowed)
    if pairs is None:
        return (f"Danh sách {ALLOWED_TARGETS_KEY} của bước gọi công cụ sai định dạng — "
                "không gọi.")
    if (server, tool) in pairs:
        return None
    listed = ", ".join(f"{s}.{t}" for s, t in pairs)
    return (f"Công cụ {server}.{tool} không nằm trong danh sách được phép của bước "
            f"({listed}) — không gọi.")


__all__ = ["ALLOWED_TARGETS_KEY", "SERVER_RE", "TOOL_RE", "call_targets", "is_binding",
           "is_bound", "target_problems", "target_refusal", "target_servers"]
