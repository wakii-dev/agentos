"""The ``knowledge.search`` MCP tool (spec T-4, R-11; ADR-0047 §7).

ONE function is both the chatbot's retrieval call and the future MCP
``tools/call`` target, so the ACL/lifecycle guarantees cannot diverge between the
two surfaces.

Security contract (D-6, rules.md §0): **tenant, groups and roles come
from the server-side principal only.** The tool INPUT carries just
``{query, scope_ids?, top_n?}``; if a caller (or an LLM filling a tool call)
smuggles ``tenant_id``/``groups``/``roles`` into the payload they are dropped and
logged — never honoured. That is why the handler takes ``principal`` as a
keyword-only argument supplied by the *invoker*, not by the model.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Sequence

logger = logging.getLogger(__name__)

TOOL_NAME = "knowledge.search"
TOOL_VERSION = "1.0.0"
DEFAULT_TOP_N = 5
MAX_TOP_N = 20
TOP_K = 20

# Keys an untrusted caller must never be able to set — identity is server-side.
FORBIDDEN_INPUT_KEYS = ("tenant_id", "tenant", "groups", "roles", "principal", "conn")


@dataclass(frozen=True)
class KbPrincipal:
    """Server-side identity for a KB search (from the verified JWT, not input)."""

    tenant_id: str
    groups: tuple[str, ...] = field(default=())
    roles: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        if not self.tenant_id:
            raise ValueError("KbPrincipal requires a non-empty tenant_id (fail-closed)")


INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["query"],
    "properties": {
        "query": {
            "type": "string", "minLength": 1,
            "description": "Câu hỏi hoặc từ khoá cần tìm trong kho văn bản.",
        },
        "scope_ids": {
            "type": "array", "items": {"type": "integer"},
            "description": "Giới hạn theo phạm vi áp dụng (kb_scope.id). Bỏ trống = "
                           "không lọc theo phạm vi.",
        },
        "top_n": {
            "type": "integer", "minimum": 1, "maximum": MAX_TOP_N, "default": DEFAULT_TOP_N,
            "description": "Số đoạn trích trả về sau khi gộp RRF.",
        },
    },
    "additionalProperties": False,
}

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "array",
    "description": "Danh sách đoạn trích khớp, đã lọc quyền xem + hiệu lực, xếp hạng RRF.",
    "items": {
        "type": "object",
        "required": ["chunk_id", "document_id", "text", "section_path", "score"],
        "properties": {
            "chunk_id": {"type": "integer"},
            "document_id": {"type": "integer"},
            "text": {"type": "string"},
            "section_path": {"type": "string", "description": "VD: Chương II › Điều 5 › Khoản 2"},
            "page_from": {"type": ["integer", "null"]},
            "doc_code": {"type": ["string", "null"]},
            "title": {"type": "string"},
            "effective_from": {"type": ["string", "null"], "format": "date"},
            "effective_to": {"type": ["string", "null"], "format": "date"},
            "score": {"type": "number", "description": "Điểm RRF (k=60)"},
            "vector_rank": {"type": ["integer", "null"]},
            "fts_rank": {
                "type": ["integer", "null"],
                "description": "Hạng trong nhánh toàn văn, hoặc top_k+1 khi đoạn "
                               "trích đạt điều kiện khớp từ khoá nhưng không nằm "
                               "trong top_k dày đặc nhất của nhánh; null = không "
                               "khớp đủ từ khoá của câu hỏi.",
            },
            "vector_score": {"type": ["number", "null"]},
            "fts_score": {"type": ["number", "null"]},
            "scope_ids": {"type": "array", "items": {"type": "integer"}},
        },
    },
}

DESCRIPTION = (
    "Search the internal policy/procedure knowledge base and return verbatim "
    "passages with their document code and section path (Chương/Điều/Khoản). "
    "Read-only. Results are already filtered by the caller's tenant, audience "
    "(group/role) and the document's effective window — the tool cannot be asked "
    "to search another tenant or to include expired/superseded documents."
)


def _clean_top_n(value: Any) -> int:
    try:
        top_n = int(value) if value is not None else DEFAULT_TOP_N
    except (TypeError, ValueError):
        return DEFAULT_TOP_N
    return max(1, min(MAX_TOP_N, top_n))


def _clean_scope_ids(value: Any) -> list[int] | None:
    if not value:
        return None
    if not isinstance(value, (list, tuple)):
        raise ValueError("scope_ids phải là danh sách số nguyên.")
    out: list[int] = []
    for raw in value:
        try:
            out.append(int(raw))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"scope_id không hợp lệ: {raw!r}") from exc
    return out or None


def knowledge_search(
    *,
    principal: KbPrincipal,
    conn: Any,
    query: str = "",
    scope_ids: Sequence[int] | None = None,
    top_n: int | None = None,
    collection_name: str | None = None,
    **ignored: Any,
) -> list[dict[str, Any]]:
    """Execute ``knowledge.search``. Identity comes from ``principal`` only.

    Any ``tenant_id``/``groups``/``roles`` present in ``ignored`` (i.e. in the tool
    input) is dropped with a warning — a model or a remote MCP client must not be
    able to widen its own visibility.
    """
    if not isinstance(principal, KbPrincipal):
        raise TypeError("knowledge.search requires a KbPrincipal (server-side identity)")
    smuggled = sorted(k for k in ignored if k in FORBIDDEN_INPUT_KEYS)
    if smuggled:
        logger.warning(
            "knowledge.search ignored caller-supplied identity keys %s — identity is "
            "taken from the verified principal only (D-6)", smuggled,
        )
    from .retrieve import KnowledgeRetriever

    retriever = KnowledgeRetriever(conn, principal.tenant_id)
    return retriever.search(
        str(query or ""), groups=list(principal.groups), roles=list(principal.roles),
        scope_ids=_clean_scope_ids(scope_ids), collection_name=collection_name,
        top_k=TOP_K, top_n=_clean_top_n(top_n),
    )


def _search_for_tool(**kwargs: Any) -> list[dict[str, Any]]:
    """Tool callers get hits without ``metadata`` (guard_scan verdicts stay server-side)."""
    return [{k: v for k, v in h.items() if k != "metadata"} for h in knowledge_search(**kwargs)]


def knowledge_search_descriptor() -> Any:
    """Build the MCP descriptor for ``knowledge.search`` (handler bound)."""
    from services.runtime.tools.registry import ToolDescriptor

    return ToolDescriptor(
        name=TOOL_NAME,
        description=DESCRIPTION,
        display_name="Tìm trong kho văn bản",
        category="knowledge",
        version=TOOL_VERSION,
        input_schema=INPUT_SCHEMA,
        output_schema=OUTPUT_SCHEMA,
        risk_level="low",
        delegation_level="L0",
        handler=_search_for_tool,
    )


__all__ = [
    "DEFAULT_TOP_N", "FORBIDDEN_INPUT_KEYS", "INPUT_SCHEMA", "KbPrincipal",
    "MAX_TOP_N", "OUTPUT_SCHEMA", "TOOL_NAME", "TOOL_VERSION",
    "knowledge_search", "knowledge_search_descriptor",
]
