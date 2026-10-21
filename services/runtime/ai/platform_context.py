"""Platform catalog context + chat toolbox — teams/new conversational skill (T-1.2a).

Spec: docs/specs/teams-new-ai-native-redesign.html — R-03 (grounding), D-2.3.

* :func:`build_platform_context` — compact Vietnamese snapshot of the REAL
  platform catalog (skill_types, capabilities, persona roster, MCP tools,
  portals) for the chat system prompt. Sources read DB-first with registry
  fallback (pattern of ``services.api.capabilities_catalog``) and degrade PER
  SOURCE: a failing source renders ``(không tải được)``, never kills the rest.
* :data:`CHAT_TOOLS` / :data:`TOOL_EXECUTORS` — Anthropic tool definitions
  (``{"name", "description", "input_schema"}`` envelope, same as
  ``team_composer.TEAM_TOOL_SCHEMA``) + executor registry for the server-side
  tool-use loop. Read-only executors are implemented here; the mutating /
  turn-ending tools (``apply_draft_operations``, ``ask_user``) are stubs the
  chat_worker stage (T-1.2b) wires through ``directive_engine.apply_operations``
  + ``validate_graph`` fail-closed.

``cache_control: {"type": "ephemeral"}`` (AC-3.3) is applied by the CALLER on
system blocks / the last tool definition — these stay plain dicts.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from .chat_worker_contract import APPLY_REQUIREMENT_CHANGE_TOOL
from .platform_draft_tools import (
    exec_apply_draft_operations, exec_ask_user, exec_edit_skill_operations,
    exec_get_current_draft,
)

logger = logging.getLogger("agentos.runtime.ai.platform_context")

# Rendered in place of a catalog section whose source failed (per-source
# degradation — the chat must keep working with a partial catalog).
UNAVAILABLE_VI = "(không tải được)"


def _db_error_types() -> tuple[type[BaseException], ...]:
    """psycopg's exception root, when the driver is installed (soft import so
    pure-unit environments can still load this module)."""
    try:
        import psycopg
        return (psycopg.Error,)
    except ImportError:
        return ()


# Failure modes a catalog source can realistically hit: missing module/attr
# (partial deployment), None store singleton (AttributeError), bad rows
# (LookupError/TypeError/ValueError), no-DB-configured (RuntimeError from
# SessionVault), connection trouble (OSError, psycopg.Error). SystemExit is
# included DELIBERATELY: SessionVault raises it when AGENTOPS_VAULT_KEY is
# missing — a chat request must degrade, never kill the API process. Anything
# outside this tuple is an unknown fault and propagates.
_SOURCE_ERRORS: tuple[type[BaseException], ...] = (
    SystemExit, ImportError, AttributeError, LookupError,
    OSError, RuntimeError, TypeError, ValueError,
) + _db_error_types()


# ── Catalog loaders (shared by the context renderer AND the tool executors) ──


def _load_skill_types() -> list[dict[str, Any]]:
    """The 13 platform skill_types from the in-code registry (the same source
    team_composer/directive_parser already ground on). Compact projection —
    full config_schema is omitted (token cost), only its field names are kept."""
    from ..skill_types import list_skill_types
    return [{
        "type_id": t["type_id"],
        "display_name": t["display_name"],
        "description": t["description"],
        "delegation_level": int(t["delegation_level"]),
        "default_tools": list(t.get("default_tools") or []),
        "config_fields": sorted((t.get("config_schema") or {}).get("properties", {})),
    } for t in list_skill_types()]


def _load_capabilities() -> list[dict[str, Any]]:
    """Capability catalog — the ONE shared read (DB-first, registry fallback)."""
    from services.api.capabilities_catalog import list_capabilities
    return list_capabilities()


def _load_workers() -> list[dict[str, Any]]:
    """Persona roster ("An …") — DB ``workers`` table first (joined with
    ``worker_capabilities``), live worker registry as fallback, mirroring how
    ``capabilities_catalog.list_capabilities`` reads its catalog."""
    try:
        from services.api.app import get_store
        store = get_store()
        with store._conn() as c:  # noqa: SLF001 - read-only catalog query
            rows = store._fetchall(  # noqa: SLF001
                c,
                # ``workers`` carries NO skill-type column (OQ-22 / ADR-0058 §6 /
                # SDD 2.3: it comes from ``job_roles.default_skill_types``). The
                # LLM-facing ``kind`` below is therefore DERIVED from the capability
                # list this query already joins, through the one canonical derivation
                # (``workers.registry.skill_type_for_worker``) — the same value the
                # registry fallback would emit, so both paths stay shape-identical.
                "SELECT a.worker_id, a.display_name, a.description, "
                "a.risk_level, ac.capability "
                "FROM workers a "
                "LEFT JOIN worker_capabilities ac ON ac.worker_id = a.worker_id "
                "WHERE a.status != 'archived' "
                "ORDER BY a.display_name, ac.priority")
        grouped: dict[str, dict[str, Any]] = {}
        for r in rows:
            d = store._row(r) or {}  # noqa: SLF001
            aid = d.get("worker_id")
            if not aid:
                continue
            entry = grouped.setdefault(aid, {
                "worker_id": aid,
                "display_name": d.get("display_name") or "",
                # Keep the LLM-facing output key `kind` so this DB-first path and the
                # registry fallback (spec.skill_type) emit an identical shape. Filled
                # after the capability rows are grouped (derived, see above).
                "kind": "",
                "description": d.get("description") or "",
                "risk_level": d.get("risk_level") or "normal",
                "capabilities": [],
            })
            cap = d.get("capability")
            if cap and cap not in entry["capabilities"]:
                entry["capabilities"].append(cap)
        if grouped:
            # Derive ``kind`` once the capability rows are grouped — same helper the
            # registry fallback below resolves ``spec.skill_type`` with, so the two
            # paths cannot drift.
            from ..workers.registry import skill_type_for_worker

            for entry in grouped.values():
                entry["kind"] = skill_type_for_worker(entry["capabilities"])
            return list(grouped.values())
    except _SOURCE_ERRORS as exc:
        logger.warning("workers table read failed (%s) — deriving from registry", exc)
    # Fallback: the live in-process registry (bootstrap + finance/enterprise
    # rosters — includes the "An …" personas like An Quang/fetch.cqt).
    from ..workers.registry import worker_registry
    return [{
        "worker_id": spec.worker_id,
        "display_name": spec.display_name or "",
        "kind": spec.skill_type,  # `kind` field removed; skill_type is the taxonomy
        "description": "",
        "risk_level": getattr(spec, "risk_level", "normal"),
        "capabilities": [c.name for c in getattr(spec, "capabilities", []) or []],
    } for spec in worker_registry.list_all()
        if getattr(spec, "status", "active") == "active"]


def _load_tools(tenant_id: str) -> list[dict[str, Any]]:
    """The ONE catalog as this tenant sees it: built-ins + the MCP tools it may use, with
    side and arguments (mcp-enablement R-4 grounding — ``ai/mcp_tool_choice``)."""
    from .mcp_tool_choice import tool_catalog_for_tenant
    return tool_catalog_for_tenant(tenant_id)


def _load_portals(tenant_id: str) -> list[dict[str, Any]]:
    """Portal catalog incl. entities — the NON-SECRET part of SessionVault
    (``portal_catalog`` table: display_name, login_url, entities; no session
    blobs, no credentials)."""
    from ..session_vault import SessionVault
    return SessionVault().list_portals(tenant_id=tenant_id)


# ── Context rendering (compact Vietnamese) ───────────────────────────────────


def _skill_type_lines() -> list[str]:
    return [
        f"- {t['type_id']} · {t['display_name']} — {t['description']}"
        f" (uỷ quyền L{t['delegation_level']})"
        for t in _load_skill_types()
    ]


def _capability_lines() -> list[str]:
    return [
        f"- {cap['name']}" + (f": {d}" if (d := (cap.get('description') or '').strip()) else "")
        for cap in _load_capabilities()
    ]


def _worker_lines() -> list[str]:
    return [
        f"- {a['display_name'] or a['worker_id']} ({a['worker_id']})"
        f" — năng lực: {', '.join(a['capabilities']) or '—'}"
        for a in sorted(_load_workers(), key=lambda x: (x["display_name"] or x["worker_id"]))
    ]


def _tool_lines(tenant_id: str) -> list[str]:
    return [
        f"- {t['name']} · {t.get('display_name') or t['name']} — {t.get('description', '')}"
        f" (rủi ro: {t.get('risk_level', '?')}, uỷ quyền {t.get('delegation_level', '?')})"
        for t in _load_tools(tenant_id)
    ]


def _portal_lines(tenant_id: str) -> list[str]:
    portals = _load_portals(tenant_id)
    if not portals:
        # Empty catalog is a VALID state (fresh install) — distinct from a failed read.
        return ["- (chưa có cổng nào trong danh mục)"]
    return [
        f"- {p['display_name']} ({p['source_system']})"
        f" — thực thể: {', '.join(p.get('entities') or []) or '—'}"
        for p in portals
    ]


# (section title VI, loader) — order mirrors D-2.3's toolbox table.
# All loaders accept ``tenant_id: str`` for uniform dispatch; tenant-agnostic
# loaders ignore the argument (global catalog today, per-tenant override later).
_SECTIONS: list[tuple[str, Callable[[str], list[str]]]] = [
    ("Loại kỹ năng (skill_type)", lambda _tid: _skill_type_lines()),
    ("Năng lực đã đăng ký (capability)", lambda _tid: _capability_lines()),
    ("Đội ngũ nhân viên số có sẵn (persona)", lambda _tid: _worker_lines()),
    ("Công cụ MCP", _tool_lines),
    ("Cổng dữ liệu (portal) và thực thể", _portal_lines),
]


def build_platform_context(tenant_id: str) -> str:
    """Render the platform catalog as a compact Vietnamese context block.

    Per-source fault tolerance (R-03): a failing source renders ``(không tải
    được)`` and the rest still builds. ``tenant_id`` is passed to every loader
    so per-tenant catalog overrides work uniformly."""
    logger.debug("building platform context (tenant=%s)", tenant_id)
    parts = [
        "## Danh mục nền tảng AgentOS",
        "Chỉ dùng dữ liệu dưới đây khi trả lời về năng lực hệ thống — không suy đoán. "
        "Nhu cầu ngoài danh mục: gợi ý đề xuất loại kỹ năng mới (cơ chế duyệt có sẵn).",
    ]
    for title, loader in _SECTIONS:
        try:
            lines = loader(tenant_id)
        except _SOURCE_ERRORS as exc:
            logger.warning(
                "platform context source %r unavailable (tenant=%s): %s",
                title, tenant_id, exc,
            )
            lines = [UNAVAILABLE_VI]
        parts.append(f"\n### {title}")
        parts.extend(lines or [UNAVAILABLE_VI])
    return "\n".join(parts)


# ── Chat toolbox — Anthropic tool definitions (D-2.3) ────────────────────────

# Operation vocabulary mirrors directive_parser._SUBMIT_CHANGES_TOOL — the
# SAME shape directive_engine.apply_operations consumes, so the chat skill and
# the DirectivePanel speak one operation language.
_DRAFT_OPERATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["type"],
    "properties": {
        "type": {
            "type": "string",
            "enum": ["reorder", "add_skill", "remove_skill", "update_config",
                     "add_branch", "update_schedule"],
        },
        "skill_id": {"type": "string"},
        "new_position_after": {"type": "string"},
        "skill": {
            "type": "object",
            "required": ["name", "skill_type"],
            "properties": {
                "name": {"type": "string",
                         "description": "Tên persona tiếng Việt, bắt đầu bằng 'An ' (vd An Kiểm)"},
                "skill_type": {"type": "string"},
                "mission": {"type": "string"},
                "config": {"type": "object"},
                "operation": {
                    "type": "object",
                    "required": ["id", "kind", "params"],
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {"type": "string"},
                        "params": {"type": "object"},
                        "input_ref": {},
                        "source_br": {"type": "array", "items": {"type": "string"}},
                    },
                    "description": "Executable op đã ground; không được bịa khi thiếu params.",
                },
                "input_refs": {"type": "array", "items": {"type": "string"}},
            },
        },
        "insert_after": {"type": "string"},
        "reconnect": {"type": "boolean"},
        "path": {"type": "string"},
        "value": {},
        "from_skill_id": {"type": "string"},
        "condition": {"type": "string"},
        "true_target": {"type": "string"},
        "false_target": {"type": "string"},
        "cron": {"type": "string"},
    },
}

CHAT_TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_skill_types",
        "description": (
            "Liệt kê các loại kỹ năng (skill_type) của nền tảng: type_id, tên hiển thị "
            "tiếng Việt, mô tả, mức uỷ quyền CASAN (L0–L5) và công cụ mặc định. "
            "Dùng khi cần biết hệ thống tạo được những loại kỹ năng nào."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_capabilities",
        "description": (
            "Liệt kê danh mục năng lực (capability) đã đăng ký — tên dạng verb.noun "
            "(vd fetch.cqt, map.columns) kèm mô tả và mức rủi ro. "
            "Dùng để trả lời 'hệ thống làm được việc X không?'."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_workers",
        "description": (
            "Liệt kê các nhân viên số persona 'An …' đang hoạt động (vd An Quang — fetch.cqt) "
            "kèm năng lực của từng nhân viên số. Có thể lọc theo một capability cụ thể."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "capability": {
                    "type": "string",
                    "description": "Lọc theo tên capability (vd 'fetch.cqt'); bỏ trống để lấy tất cả",
                },
            },
        },
    },
    {
        "name": "list_tools",
        "description": (
            "Liệt kê các công cụ MCP của nền tảng (vd http_fetch, db_query, redact_text) "
            "kèm mô tả, mức rủi ro và mức uỷ quyền yêu cầu."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_portals",
        "description": (
            "Liệt kê các cổng dữ liệu (portal) trong danh mục — tên hiển thị, mã hệ thống "
            "(vd cqt_portal) và các thực thể (entity) có sẵn. Chỉ là metadata công khai, "
            "không chứa thông tin đăng nhập."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_current_draft",
        "description": (
            "Đọc bản nháp đội hiện tại của phiên: phân tích nghiệp vụ, structured intake "
            "(công thức thực thi trước build), operations của kỹ năng và đồ thị phối hợp. LUÔN gọi "
            "trước khi nhận xét hoặc đề xuất thay đổi về đội."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "apply_draft_operations",
        "description": (
            "Áp thay đổi lên bản nháp đội bằng các operation có cấu trúc (thêm/xoá kỹ năng, "
            "đổi thứ tự, sửa cấu hình, thêm nhánh điều kiện, đổi lịch chạy). Mọi thay đổi "
            "đi qua directive engine và được kiểm tra đồ thị fail-closed trước khi lưu."
        ),
        "input_schema": {
            "type": "object",
            "required": ["operations"],
            "properties": {
                "operations": {"type": "array", "items": _DRAFT_OPERATION_SCHEMA},
                "summary_vi": {
                    "type": "string",
                    "description": "Tóm tắt tiếng Việt ngắn gọn về thay đổi sẽ áp (hiển thị cho người dùng)",
                },
            },
        },
    },
    {
        "name": "edit_skill_operations",
        "description": (
            "Sửa operations/op-chain của MỘT kỹ năng đã có. Phải gọi get_current_draft trước, "
            "giữ nguyên mọi operation/param không được user yêu cầu đổi, rồi gửi TOÀN BỘ "
            "mảng operations mới. Công cụ validate cùng canonical path với form Đặc tả."
        ),
        "input_schema": {
            "type": "object",
            "required": ["skill_id", "operations"],
            "properties": {
                "skill_id": {"type": "string"},
                "operations": {"type": "array", "items": {"type": "object"}},
                "summary_vi": {"type": "string"},
            },
        },
    },
    APPLY_REQUIREMENT_CHANGE_TOOL,
    {
        "name": "ask_user",
        "description": (
            "Hỏi người dùng khi thiếu thông tin bắt buộc — kết thúc lượt hiện tại và chờ "
            "trả lời. Hỏi TRƯỚC khi đoán. Kèm các gợi ý trả lời nhanh (chips) nếu phù hợp."
        ),
        "input_schema": {
            "type": "object",
            "required": ["question"],
            "properties": {
                "question": {"type": "string", "description": "Câu hỏi làm rõ, tiếng Việt"},
                "suggested_replies": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Tối đa 4 gợi ý trả lời nhanh để hiển thị thành chips",
                },
            },
        },
    },
]


# ── Tool executors ───────────────────────────────────────────────────────────
# Uniform signature: executor(tool_input, *, session_id, tenant_id) -> dict.
# Read-only executors NEVER raise on a failed catalog source — they return an
# ``unavailable`` envelope, keeping the tool-use loop alive on partial outages.


def _unavailable(key: str, message_vi: str, exc: BaseException) -> dict[str, Any]:
    logger.warning("chat tool source %r unavailable: %s", key, exc)
    return {key: [], "unavailable": True, "message_vi": message_vi}


def exec_list_skill_types(tool_input: dict[str, Any], *, session_id: str,
                          tenant_id: str) -> dict[str, Any]:
    try:
        types = _load_skill_types()
    except _SOURCE_ERRORS as exc:
        return _unavailable("skill_types", "Danh mục loại kỹ năng hiện không tải được.", exc)
    return {"skill_types": types, "count": len(types)}


def exec_list_capabilities(tool_input: dict[str, Any], *, session_id: str,
                           tenant_id: str) -> dict[str, Any]:
    try:
        caps = _load_capabilities()
    except _SOURCE_ERRORS as exc:
        return _unavailable("capabilities", "Danh mục năng lực hiện không tải được.", exc)
    return {"capabilities": caps, "count": len(caps)}


def exec_list_workers(tool_input: dict[str, Any], *, session_id: str,
                      tenant_id: str) -> dict[str, Any]:
    try:
        workers = _load_workers()
    except _SOURCE_ERRORS as exc:
        return _unavailable("workers", "Danh sách nhân viên số hiện không tải được.", exc)
    capability = (tool_input or {}).get("capability")
    if capability:
        workers = [a for a in workers if capability in a.get("capabilities", [])]
    return {"workers": workers, "count": len(workers)}


def exec_list_tools(tool_input: dict[str, Any], *, session_id: str,
                    tenant_id: str) -> dict[str, Any]:
    try:
        tools = _load_tools(tenant_id)
    except _SOURCE_ERRORS as exc:
        return _unavailable("tools", "Danh mục công cụ hiện không tải được.", exc)
    return {"tools": tools, "count": len(tools)}


def exec_list_portals(tool_input: dict[str, Any], *, session_id: str,
                      tenant_id: str) -> dict[str, Any]:
    try:
        portals = _load_portals(tenant_id)
    except _SOURCE_ERRORS as exc:
        return _unavailable("portals", "Danh mục cổng dữ liệu hiện không tải được.", exc)
    return {"portals": portals, "count": len(portals)}


TOOL_EXECUTORS: dict[str, Callable[..., dict[str, Any]]] = {
    "list_skill_types": exec_list_skill_types,
    "list_capabilities": exec_list_capabilities,
    "list_workers": exec_list_workers,
    "list_tools": exec_list_tools,
    "list_portals": exec_list_portals,
    "get_current_draft": exec_get_current_draft,
    "apply_draft_operations": exec_apply_draft_operations,
    "edit_skill_operations": exec_edit_skill_operations,
    "ask_user": exec_ask_user,
}


__all__ = [
    "CHAT_TOOLS",
    "TOOL_EXECUTORS",
    "UNAVAILABLE_VI",
    "build_platform_context",
]
