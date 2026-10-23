"""The MCP part of a team Dạy việc composes from an analysis (spec mcp-enablement R-4).

Harness mapping (rules §0): **Context** (a step names a tool from the tenant's slice of
the ONE catalog), **Validation** (``mcp_tool_choice.check_tool_choice``: a tool outside
the tenant's allowed set refuses the whole proposal, it is never dropped silently),
**Governance** (every write sits behind a human approval — :func:`compose_tail` places it,
``tools/mcp_gate`` proves it on build, activate and publish), **Orchestration** (each tool
step is an ordinary skill through ``_skill_factory.op_to_skill``; ``mcp_step`` compiles it).

Two analysis shapes feed it, both written by the analyzer / refine tools against the
catalog they were shown (``_job_analyzer_schema_parts``):

* a READ — a ``data_sources[]`` item with ``access_method: "mcp"`` and ``tool`` →
  a ``fetch`` skill, op ``{kind: fetch, params: {source: mcp, server, tool, arguments}}``;
* a WRITE — a ``system_actions[]`` item ``{tool, description, arguments}`` →
  an ``action`` skill, op ``{kind: tool_call, params: {server, tool, arguments}}``;
* a WRITE through a web form recorded on the person's machine (R-8) — a
  ``system_actions[]`` item ``{access_method: "device_recording", name, description,
  target_url?, fixed_params?}`` → an ``action`` skill, op ``{kind: tool_call, params:
  {source: recording, access_method: device_recording, recording_id: rec_pending_…}}``.
  Both writes sit in the same governance tail behind an approval.

A tool read returns a structured object, not a table, so it never enters the tabular
transform chain: it runs ahead of the governance tail (approvals → writes → notify).
Pure and deterministic once ``allowed`` is known; it is loaded lazily (one DB read) only
when the analysis names a tool at all, so an analysis without MCP is composed exactly as
before.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from ._device_source import build_device_action_skill, is_device_action
from ._intake_build_parts import slugify
from ._skill_factory import op_to_skill
from .mcp_tool_choice import (
    CATALOG_PREFIX,
    McpToolView,
    ToolChoiceError,
    bind_arguments,
    check_tool_choice,
    load_tenant_mcp_tools,
)
from .skill_labels import resolve_persona

logger = logging.getLogger("agentos.runtime.ai._mcp_compose")

#: The approval the composer adds when the analysis writes into a company system but
#: names no human gate — a write without an approval ancestor cannot activate (R-5), so
#: the proposal carries one the user can re-assign instead of a team that never runs.
DEFAULT_WRITE_GATE = {"role": "quản lý",
                      "required_action": "duyệt trước khi ghi vào hệ thống"}

#: The notify step's spec (spec teach-recorded-workflow-e2e R-2 / R-15, D-12): sent over
#: FPT Chat to the run owner. Recipients are DATA (``notify_recipients``, owner by
#: default + extras the person adds on the activation card); ``"owner"`` here only states
#: the default the ``notify_send`` executor applies. A notify node never ships without
#: it (a spec-less ``notify_0`` was TD-0662's noop).
NOTIFY_CONFIG = {"channel": "fptchat", "recipients": ["owner"]}


@dataclass
class McpPart:
    """Tool steps of one proposal. ``issues`` non-empty ⇒ the proposal is refused."""

    read_specs: list[dict[str, Any]] = field(default_factory=list)
    read_nodes: list[dict[str, Any]] = field(default_factory=list)
    read_sources: dict[str, str] = field(default_factory=dict)   # node id → source name
    write_specs: list[dict[str, Any]] = field(default_factory=list)
    write_nodes: list[dict[str, Any]] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    # Writes that name NO tool and no recorded form: asked back (R-9 card vocabulary),
    # never composed and never rewritten into another step (review CMP-1).
    questions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def present(self) -> bool:
        return bool(self.read_specs or self.write_specs)


def is_mcp_source(ds: Any) -> bool:
    """An analysis data source that is read through a catalog tool."""
    if not isinstance(ds, dict) or ds.get("role") == "output":
        return False
    method = str(ds.get("access_method") or "").strip().lower()
    return method == "mcp" or str(ds.get("tool") or "").startswith(CATALOG_PREFIX)


def _actions(analysis: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [a for a in (analysis.get("system_actions") or []) if isinstance(a, dict)]


def has_mcp_refs(analysis: Mapping[str, Any]) -> bool:
    return any(is_mcp_source(ds) for ds in (analysis.get("data_sources") or [])) \
        or bool(_actions(analysis))


def _tool_op(view: McpToolView, op_id: str, kind: str, supplied: Any) -> dict[str, Any]:
    params: dict[str, Any] = {"server": view.server, "tool": view.tool,
                              "arguments": bind_arguments(view, supplied if isinstance(
                                  supplied, Mapping) else None)}
    if kind == "fetch":
        params = {"source": "mcp", **params}
    return {"id": op_id, "kind": kind, "params": params}


def build_mcp_read_skill(index: int, ds: Mapping[str, Any],
                         view: McpToolView) -> tuple[dict[str, Any], dict[str, Any]]:
    """A READ source → a ``fetch`` skill whose only op reads ``view``."""
    name = str(ds.get("name") or view.tool)
    skill_id = f"read_{slugify(name, fallback=f'mcp_{index}')}"
    mission = str(ds.get("description") or "") or f"Đọc dữ liệu từ hệ thống qua {view.name}."
    return op_to_skill(
        skill_id, _tool_op(view, f"op_read_{index}", "fetch", ds.get("arguments")),
        skill_type="fetch", op_label="fetch", mission=mission, node_desc=name[:120],
        input_refs=[], out_name=f"{skill_id}_data", node_type="fetch")


def build_mcp_write_skill(index: int, action: Mapping[str, Any],
                          view: McpToolView) -> tuple[dict[str, Any], dict[str, Any]]:
    """A WRITE action → an ``action`` skill whose only op is ``tool_call`` on ``view``."""
    desc = str(action.get("description") or "") or f"Ghi vào hệ thống qua {view.name}."
    skill_id = f"write_{slugify(view.tool, fallback='tool')}_{index}"
    return op_to_skill(
        skill_id, _tool_op(view, f"op_write_{index}", "tool_call", action.get("arguments")),
        skill_type="action", op_label="tool_call", mission=desc, node_desc=desc[:120],
        input_refs=[], out_name=f"{skill_id}_result", node_type="action")


def compose_mcp_part(
    analysis: Mapping[str, Any], *, tenant_id: str,
    allowed: Mapping[str, McpToolView] | None = None,
    loader: Callable[[str], Mapping[str, McpToolView]] | None = None,
) -> McpPart:
    """Build the tool steps, or refuse with issues naming each tool that is not allowed."""
    part = McpPart()
    if not has_mcp_refs(analysis):
        return part
    sources = [ds for ds in (analysis.get("data_sources") or []) if is_mcp_source(ds)]
    actions = []
    for action in _actions(analysis):
        if is_device_action(action) or str(action.get("tool") or "").strip():
            actions.append(action)
            continue
        # A write naming no tool and no form cannot be built, and what it writes is the
        # person's to say — a question, the rest of the team still composes.
        what = " ".join(str(action.get("description") or action.get("name") or "").split())
        part.questions.append({
            "op_index": None, "kind": "write_target", "reason": "tool_missing",
            "rule": what[:300],
            "question": (f"Bước ghi “{what[:120]}” ghi vào hệ thống nào (công cụ hoặc trang "
                         "web nào)? Nếu chỉ là gửi kết quả qua tin nhắn, anh chị nói giúp "
                         "em.")[:300]})
    # R-8: a form submitted through a recording needs no catalog — only tools do.
    if allowed is None and not (sources or any(not is_device_action(a) for a in actions)):
        allowed = {}
    if allowed is None:
        try:
            allowed = (loader or load_tenant_mcp_tools)(tenant_id)
        except Exception as exc:  # noqa: BLE001 - fail-CLOSED: an unread catalog proposes nothing
            logger.warning("mcp compose: tool catalog unreadable for tenant=%s: %s",
                           tenant_id, type(exc).__name__)
            part.issues.append("Không đọc được danh mục công cụ hệ thống — chưa dựng được "
                               "các bước đọc/ghi hệ thống, hãy thử lại sau.")
            return part
    for i, ds in enumerate(sources):
        try:
            view = check_tool_choice(ds.get("tool"), allowed, side="read")
        except ToolChoiceError as exc:
            part.issues.append(f"Nguồn '{ds.get('name') or ds.get('tool')}': {exc}")
            continue
        spec, node = build_mcp_read_skill(i, ds, view)
        part.read_specs.append(spec)
        part.read_nodes.append(node)
        part.read_sources[node["id"]] = str(ds.get("name") or "")
    for i, action in enumerate(actions):
        if is_device_action(action):  # R-8: a recorded web form, not a catalog tool
            spec, node = build_device_action_skill(i, action)
            part.write_specs.append(spec)
            part.write_nodes.append(node)
            continue
        try:
            view = check_tool_choice(action.get("tool"), allowed, side="write")
        except ToolChoiceError as exc:
            part.issues.append(f"Bước ghi '{action.get('description') or action.get('tool')}'"
                               f": {exc}")
            continue
        spec, node = build_mcp_write_skill(i, action, view)
        part.write_specs.append(spec)
        part.write_nodes.append(node)
    return part


def compose_tail(
    human_gates: list, after_nodes: list[str], write_nodes: list[dict[str, Any]] = (),
    notify: Mapping[str, Any] | None = None,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Governance tail: approval per gate → each write → the notify, in control-flow order.

    Returns ``(cards, nodes, edges)`` for the NON-op cards (approval, notify — no
    skill_spec). Write skills carry their own spec, so only their EDGES are produced
    here. Every node in ``after_nodes`` feeds the first tail step. Only steps the
    analysis asks for are composed (``_analysis_grounding``): ``human_gates`` is already
    the requested set, and the notify exists only when ``notify`` is given — its
    ``extras`` (addresses the person wrote) are a PROPOSAL on the card, saved as
    recipients only when the person confirms them, and sent only behind an enforced
    approval (``activities/notify_send.extras_approved``, R-15 L3).
    """
    gates = list(human_gates or [])
    if write_nodes and not gates:
        gates = [dict(DEFAULT_WRITE_GATE)]
    cards: list[dict] = []
    nodes: list[dict] = []
    edges: list[dict] = []
    prev = [n for n in after_nodes if n]

    def link(target: str) -> None:
        edges.extend({"source": p, "target": target} for p in prev)

    for i, gate in enumerate(gates):
        role = str((gate or {}).get("role") or "quản lý") if isinstance(gate, dict) else "quản lý"
        action = (str((gate or {}).get("required_action") or "phê duyệt")
                  if isinstance(gate, dict) else "phê duyệt")
        aid = f"gate_{i}_approval"
        name = resolve_persona("approval", context=role)
        cards.append({"id": aid, "name": name, "skill_type": "approval",
                      "mission": f"{role}: {action} kết quả.", "config_draft": {},
                      "is_new_type": False})
        nodes.append({"id": aid, "type": "approval", "data": {"label": name, "desc": role}})
        link(aid)
        prev = [aid]
    for node in write_nodes:
        link(node["id"])
        prev = [node["id"]]

    if notify is None:
        return cards, nodes, edges
    notify_id = "notify_0"
    notify_name = resolve_persona("notify")
    config_draft: dict[str, Any] = dict(NOTIFY_CONFIG)
    extras = [str(e) for e in (notify.get("extras") or []) if e]
    if extras:
        config_draft["extra_recipients_proposed"] = extras
    cards.append({"id": notify_id, "name": notify_name, "skill_type": "notify",
                  "mission": "Gửi tóm tắt kết quả qua FPT Chat cho người chạy quy trình.",
                  "config_draft": config_draft, "is_new_type": False})
    nodes.append({"id": notify_id, "type": "notify",
                  "data": {"label": notify_name, "desc": "Thông báo qua FPT Chat",
                           "config": dict(NOTIFY_CONFIG)}})
    link(notify_id)
    return cards, nodes, edges


def mcp_card_config(spec: Mapping[str, Any]) -> dict[str, str]:
    """Business fields of a tool step for the Dạy việc card: which system tool, which side.

    ``config_draft.tool`` is the catalog name, ``config_draft.tool_effects`` read/write —
    what the person sees and changes by talking ("đổi sang công cụ …"), never an op editor.
    """
    from .mcp_step import is_mcp_op

    for op in spec.get("operations") or []:
        if is_mcp_op(op):
            params = op.get("params") or {}
            return {"tool": f"{CATALOG_PREFIX}{params.get('server')}.{params.get('tool')}",
                    "tool_effects": "write" if op.get("kind") == "tool_call" else "read"}
    return {}


__all__ = [
    "DEFAULT_WRITE_GATE", "McpPart", "NOTIFY_CONFIG", "build_mcp_read_skill", "build_mcp_write_skill",
    "compose_mcp_part", "compose_tail", "has_mcp_refs", "is_mcp_source", "mcp_card_config",
]
