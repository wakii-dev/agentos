"""A chat command that calls an MCP tool — through the confirmation card (spec
mcp-enablement R-7).

Harness mapping (rules §0):

* **Governance** — the tool never runs from the turn itself. The gateway's plan for an
  ``action:mcp:<server>.<tool>`` label is parked behind ``plan_hash``
  (``surface_cowork.park_confirmation`` → ``chat_confirm``), exactly like a workflow; a
  WRITE at an effective L3+ additionally runs behind a human approval step, which
  ``tools/mcp_gate`` proves when the definition is built (no approval ⇒ no definition).
  An L2 non-destructive write (ADR-0096) runs on the requester's confirmation alone —
  the same rule, resolved from the tenant's views (``views_tool_lookup``).
* **Orchestration** — ONE executor. The plan compiles to an ephemeral workflow through the
  same builders Dạy việc uses (``_skill_factory.op_to_skill`` → ``spec_workflow.
  build_workflow_definition`` → ``mcp_step`` → the ``mcp_call`` activity) and is started by
  ``intent/dispatch.start_run`` on Temporal. There is no "call the tool from the API" path.
* **Validation** — the tool must be in the tenant's allowed set
  (``mcp_tool_choice.check_tool_choice``), re-checked when the workflow is compiled.
* **Context** — the reply quoting the result is templated from the run's own step
  output (the system's answer, not model prose) and still passes the output guard.

The plan's parameters travel as RUN INPUTS (``start_run`` copies ``plan.params``), and
the tool step binds them as ``{{runtime.<arg>}}`` → ``${<arg>}``: the value a person typed
is substituted once by the engine and never re-read as a template.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from typing import Any, Callable, Iterable, Mapping

from ._skill_factory import op_to_skill
from .mcp_tool_choice import (
    CATALOG_PREFIX,
    ERR_TOOL_ROLE,
    McpToolView,
    bind_arguments,
    check_tool_choice,
    tenant_mcp_tools,
    views_tool_lookup,
)

logger = logging.getLogger("agentos.runtime.ai.mcp_chat_plan")

#: Step ids of a compiled tool plan (also the skill ids). Stable so the reply can find
#: the tool's output without guessing which step called it.
STEP_READ = "tool_read"
STEP_WRITE = "tool_write"
STEP_APPROVAL = "tool_approval"
_TOOL_STEPS = (STEP_READ, STEP_WRITE)
_SUCCEEDED = ("succeeded", "success")
#: How many output fields the reply quotes, and how long a value may be.
MAX_REPLY_FIELDS = 8
MAX_VALUE_CHARS = 200
#: The activity envelope around a tool output (``activities/mcp_call._result``).
_ENVELOPE = frozenset({"ok", "output", "idempotency_key", "server", "tool", "latency_ms",
                       "delegation_level", "reused"})


class ToolPlanError(RuntimeError):
    """A tool plan that cannot become a run (fail-loud; the surface shows a held card)."""


def tool_ref(kind: str, target: str) -> str | None:
    """``mcp:<server>.<tool>`` when the plan calls a catalog MCP tool, else ``None``."""
    if kind != "action" or not str(target or "").startswith(f"action:{CATALOG_PREFIX}"):
        return None
    return str(target).split(":", 1)[1]


def is_tool_plan(kind: str, target: str) -> bool:
    return tool_ref(kind, target) is not None


def _tool_op(view: McpToolView, kind: str, arguments: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"server": view.server, "tool": view.tool,
                              "arguments": arguments}
    if kind == "fetch":
        params = {"source": "mcp", **params}
    return {"id": f"op_{kind}", "kind": kind, "params": params}


def tool_graph(view: McpToolView, param_keys: Iterable[str]) -> tuple[dict, list[dict]]:
    """``(graph, specs)`` of a tool plan: a read is one ``fetch`` skill; a write is one
    ``action`` skill, behind an approval only when ``mcp_gate``'s rule demands one
    (``view.needs_approval``: effective L3+, ADR-0096). An L2 non-destructive write has
    no approval step — the requester's own ``plan_hash`` confirmation is its HITL."""
    arguments = bind_arguments(view, None, runtime_keys=param_keys)
    title = (view.description or view.tool)[:120]
    if view.effects == "read":
        spec, node = op_to_skill(
            STEP_READ, _tool_op(view, "fetch", arguments), skill_type="fetch",
            op_label="fetch", mission=title, node_desc=title, input_refs=[],
            out_name="result", node_type="fetch")
        return {"nodes": [node], "edges": []}, [spec]
    spec, node = op_to_skill(
        STEP_WRITE, _tool_op(view, "tool_call", arguments), skill_type="action",
        op_label="tool_call", mission=title, node_desc=title, input_refs=[],
        out_name="result", node_type="action")
    if not view.needs_approval:
        return {"nodes": [node], "edges": []}, [spec]
    approval = {"id": STEP_APPROVAL, "type": "approval",
                "data": {"label": "Duyệt trước khi ghi vào hệ thống", "desc": title}}
    return ({"nodes": [approval, node],
             "edges": [{"source": STEP_APPROVAL, "target": STEP_WRITE}]}, [spec])


def compile_tool_plan(conn: Any, *, plan: Any, principal: Any, tenant_id: str,
                      allowed: Mapping[str, McpToolView] | None = None) -> dict[str, Any]:
    """Compile + persist the plan's ephemeral workflow. Returns the confirmation context
    ``{workflow_id, name, worker_id, definition}`` (the shape ``definition_of`` returns)."""
    from services.runtime.ai.spec_workflow import build_workflow_definition
    from services.runtime.intent.dispatch import insert_ephemeral_workflow

    ref = tool_ref(str(getattr(plan, "kind", "")), str(getattr(plan, "target", "")))
    if ref is None:
        raise ToolPlanError(f"plan {getattr(plan, 'target', '')!r} does not call an MCP tool")
    if allowed is None:
        allowed = tenant_mcp_tools(conn, tenant_id)
    # ToolChoiceError ⇒ not this tenant's tool, or its server is limited to roles the
    # person does not hold (kb-chat-intent-access R-11, ``mcp_access.tool_allowed``).
    view = check_tool_choice(ref, allowed, principal=principal)
    graph, specs = tool_graph(view, dict(getattr(plan, "params", {}) or {}))
    workflow_id = "wf_eph_" + secrets.token_hex(5)
    name = (view.description or f"{view.server} · {view.tool}")[:80]
    try:  # the gate resolves the write's level from THIS tenant's views (ADR-0096)
        definition = build_workflow_definition(
            graph, specs, workflow_id=workflow_id, name=name,
            domain=str(getattr(principal, "domain", "") or ""),
            tool_lookup=views_tool_lookup(allowed))
    except ValueError as exc:  # incl. McpGateError: a write the gate refuses never runs
        raise ToolPlanError(f"tool plan cannot be compiled: {exc}") from exc
    _carry_reply_schema(definition, view)
    insert_ephemeral_workflow(conn, principal=principal, workflow_id=workflow_id,
                              name=name, definition=definition)
    return {"workflow_id": workflow_id, "name": name, "worker_id": None,
            "definition": definition}


def recheck_tool_plan(conn: Any, *, kind: str, target: str, principal: Any,
                      tenant_id: str) -> None:
    """R-11 AGAIN when the person confirms (spec kb-chat-intent-access Rev 3, #3038).

    :func:`compile_tool_plan` judged the tool when the card was parked; a confirmation
    lives up to its TTL, so a role removed (or a tool withdrawn from the tenant) in
    between must not still run. Same gate, same data: ``check_tool_choice`` over THIS
    tenant's allowed set with the person → ``mcp_access.principal_may_use``. Raises
    ``ToolChoiceError`` (fail-closed); a plan that is not a tool plan passes untouched."""
    ref = tool_ref(kind, target)
    if ref is not None:
        check_tool_choice(ref, tenant_mcp_tools(conn, tenant_id), principal=principal)


def tool_refusal_text(exc: Exception) -> str:
    """The held-card copy for a refused tool plan — its REAL reason (#3038): a role the
    person does not hold names the roles to ask for; anything else is "not open here"."""
    if getattr(exc, "code", "") != ERR_TOOL_ROLE:
        return "Công cụ này chưa được mở cho đơn vị — em chưa làm được."
    roles = ", ".join(f"«{r}»" for r in getattr(exc, "roles", ()) or ())
    needed = f"người giữ vai {roles}" if roles else "một số vai trò anh chị chưa có"
    return (f"Công cụ này chỉ mở cho {needed}. Anh chị nhờ quản trị hệ thống gán vai "
            "rồi hỏi lại giúp em nhé.")


#: Step input carrying the reply's field labels (read back by :func:`tool_reply` from the
#: step's recorded inputs; ``mcp_call`` reads only its own keys, so it never reaches the
#: tool). Only titles + the ``properties``/``items`` shape: the engine substitutes
#: ``${…}`` in every step input, so free upstream text is not carried.
REPLY_SCHEMA_KEY = "output_schema"
MAX_TITLE_CHARS = 120
_TEMPLATE_MARKERS = ("${", "{{")


def _reply_labels(schema: Any, depth: int = 0) -> dict[str, Any]:
    if not isinstance(schema, Mapping) or depth > 4:  # object → list → item fields
        return {}
    out: dict[str, Any] = {}
    title = schema.get("title")
    if isinstance(title, str) and title.strip() and not any(
            m in title for m in _TEMPLATE_MARKERS):
        out["title"] = title.strip()[:MAX_TITLE_CHARS]
    props = schema.get("properties")
    if isinstance(props, Mapping):
        labelled = {str(k): sub for k, v in props.items() if (sub := _reply_labels(v, depth + 1))}
        if labelled:
            out["properties"] = labelled
    items = _reply_labels(schema.get("items"), depth + 1)
    if items:
        out["items"] = items
    return out


def _carry_reply_schema(definition: dict[str, Any], view: McpToolView) -> None:
    """Put the catalog output schema's labels on the tool step, IN PLACE (stage-1 T-2)."""
    labels = _reply_labels(view.output_schema)
    for step in definition.get("steps") or []:
        if labels and isinstance(step, dict) and str(step.get("id")) in _TOOL_STEPS:
            step.setdefault("inputs", {})[REPLY_SCHEMA_KEY] = labels


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return {}
    return dict(value) if isinstance(value, Mapping) else {}


def tool_output(steps: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The tool's own output on a finished tool step, or ``None``."""
    for row in steps or ():
        if str(row.get("step_id") or "") not in _TOOL_STEPS:
            continue
        if str(row.get("status") or "") not in _SUCCEEDED:
            return None
        out = _as_dict(row.get("outputs") if row.get("outputs") is not None
                       else row.get("outputs_json"))
        inner = out.get("output")
        if isinstance(inner, Mapping):
            return dict(inner)
        return {k: v for k, v in out.items() if k not in _ENVELOPE}
    return None


MAX_REPLY_ROWS = 10
MAX_REPLY_CHARS = 4000
_REPLY_SCALARS = (str, int, float, bool)


def _reply_label(key: str, properties: Mapping[str, Any]) -> str:
    field = properties.get(key)
    title = field.get("title") if isinstance(field, Mapping) else None
    return title if isinstance(title, str) and title.strip() else str(key)


def _reply_list(value: list, schema: Mapping[str, Any]) -> list[str]:
    if not value:
        return [" (không có)"]
    if not any(isinstance(item, Mapping) for item in value):
        parts = []
        size = 0
        for item in value:
            if isinstance(item, _REPLY_SCALARS):
                shown = str(item)[:MAX_VALUE_CHARS]
                parts.append(shown)
                size += len(shown) + 2
                if size >= MAX_VALUE_CHARS:
                    break
        return [" " + ", ".join(parts)[:MAX_VALUE_CHARS]]
    items = schema.get("items")
    properties = _as_dict(items.get("properties")) if isinstance(items, Mapping) else {}
    lines = [""]
    for item in value[:MAX_REPLY_ROWS]:
        if isinstance(item, Mapping):
            fields = [f"{_reply_label(k, properties)}: {str(v)[:MAX_VALUE_CHARS]}"
                      for k, v in item.items() if isinstance(v, _REPLY_SCALARS)]
            lines.append("  " + " · ".join(fields))
        elif isinstance(item, _REPLY_SCALARS):
            lines.append("  " + str(item)[:MAX_VALUE_CHARS])
    if len(value) > MAX_REPLY_ROWS:
        lines.append(f"  … và {len(value) - MAX_REPLY_ROWS} mục nữa")
    return lines


def _bound_reply(text: str) -> str:
    return text if len(text) <= MAX_REPLY_CHARS else text[:MAX_REPLY_CHARS - 1] + "…"


def reply_text(output: Mapping[str, Any], *, tool: str,
               output_schema: Mapping[str, Any] | None = None) -> str:
    """Templated reply quoting the system's answer, field by field (no model prose)."""
    if not output:
        return _bound_reply(
            f"Dạ, hệ thống đã thực hiện xong ({tool}) và không trả thêm thông tin.")
    properties = _as_dict((output_schema or {}).get("properties"))
    lines = []
    count = 0
    for key, value in output.items():
        if value is None:
            continue
        if count >= MAX_REPLY_FIELDS:
            break
        count += 1
        label = _reply_label(key, properties)
        if isinstance(value, list):
            shown = _reply_list(value, _as_dict(properties.get(key)))
            lines.append(f"• {label}:" + "\n".join(shown))
        else:
            shown = value if isinstance(value, _REPLY_SCALARS) else json.dumps(
                value, ensure_ascii=False, default=str)
            lines.append(f"• {label}: {str(shown)[:MAX_VALUE_CHARS]}")
    return _bound_reply(f"Dạ, kết quả từ hệ thống ({tool}):\n" + "\n".join(lines))


def tool_reply(steps: Iterable[Mapping[str, Any]], *, run: Mapping[str, Any] | None,
               guard: Callable[[str], str | None]) -> str | None:
    """The reply for a finished tool run, after the output guard; ``None`` when the run
    has no tool result to quote (failed, parked on approval, still running)."""
    rows = list(steps or ())
    output = tool_output(rows)
    if output is None:
        return None
    step = next((r for r in rows if str(r.get("step_id") or "") in _TOOL_STEPS), {})
    inputs = _as_dict(step.get("inputs") if step.get("inputs") is not None
                      else step.get("inputs_json"))
    tool = ".".join(str(inputs.get(k) or "") for k in ("server", "tool")).strip(".") \
        or str((run or {}).get("workflow_id") or "")
    schema = inputs.get(REPLY_SCHEMA_KEY)
    text = reply_text(output, tool=tool,
                      output_schema=schema if isinstance(schema, Mapping) else None)
    refusal = guard(text)
    return refusal or text


async def await_tool_reply(
    *, read_run: Callable[[], Mapping[str, Any] | None],
    read_steps: Callable[[], Iterable[Mapping[str, Any]]],
    guard: Callable[[str], str | None], max_seconds: float = 20.0, poll_seconds: float = 0.5,
) -> str | None:
    """Wait (bounded) for a started tool run to finish, then :func:`tool_reply`.

    For a door that answers once (Portal ``POST /kb/chat/confirm``). A run that parks
    on a person (a write awaiting approval) or outlives ``max_seconds`` returns ``None``
    — the run card already says where it stands; nothing is invented."""
    from .chat_card_schema import PARKED_RUN_PHASES, TERMINAL_RUN_PHASES

    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(0.0, float(max_seconds))
    while True:
        run = await asyncio.to_thread(read_run)
        phase = str((run or {}).get("status") or "")
        if run is None or phase in PARKED_RUN_PHASES:
            return None
        if phase in TERMINAL_RUN_PHASES:
            steps = await asyncio.to_thread(read_steps)
            return await asyncio.to_thread(tool_reply, steps, run=run, guard=guard)
        if loop.time() >= deadline:
            return None
        await asyncio.sleep(poll_seconds)


__all__ = [
    "MAX_REPLY_FIELDS", "STEP_APPROVAL", "STEP_READ", "STEP_WRITE", "ToolPlanError",
    "await_tool_reply", "compile_tool_plan", "is_tool_plan", "recheck_tool_plan",
    "reply_text", "tool_graph", "tool_output", "tool_ref", "tool_refusal_text", "tool_reply",
]
