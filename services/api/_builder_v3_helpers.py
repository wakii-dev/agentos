"""Natural language helpers and locale dictionaries for builder v3 routes."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

logger = logging.getLogger("agentos.api.builder_v3")

# ── Natural language helpers ─────────────────────────────────────────────────

_STEP_TYPE = {
    "vi": {
        "fetch": "Lấy dữ liệu",
        "transform": "Xử lý & chuẩn hóa",
        "reconcile": "Đối soát",
        "detect": "Phát hiện bất thường",
        "report": "Tạo báo cáo",
        "notify": "Thông báo",
        "approval": "Kiểm duyệt",
        "mapping": "Ghép nối dữ liệu",
        "resubmit": "Gửi lại hóa đơn",
    },
    "en": {
        "fetch": "Fetch data",
        "transform": "Process & normalize",
        "reconcile": "Reconcile",
        "detect": "Detect anomalies",
        "report": "Generate report",
        "notify": "Notify",
        "approval": "Approval gate",
        "mapping": "Map data",
        "resubmit": "Resubmit invoice",
    },
}

_CONFIG_KEY = {
    "vi": {
        "source": "Nguồn dữ liệu",
        "source_type": "Loại nguồn",
        "period": "Khoảng thời gian",
        "period_days": "Số ngày lấy",
        "columns": "Các cột cần lấy",
        "filters": "Điều kiện lọc",
        "filter": "Điều kiện lọc",
        "normalize_mst": "Chuẩn hóa mã số thuế",
        "dedup_key": "Loại trùng theo",
        "dedup": "Loại bỏ trùng lặp",
        "match_keys": "Đối soát theo",
        "tolerance": "Sai số cho phép",
        "threshold": "Ngưỡng cảnh báo",
        "template": "Mẫu báo cáo",
        "recipients": "Người nhận",
        "channel": "Kênh gửi",
        "approver_role": "Vai trò duyệt",
        "rules": "Quy tắc",
    },
    "en": {
        "source": "Data source",
        "source_type": "Source type",
        "period": "Time period",
        "period_days": "Days to fetch",
        "columns": "Columns to extract",
        "filters": "Filter conditions",
        "filter": "Filter condition",
        "normalize_mst": "Normalize tax ID",
        "dedup_key": "Deduplicate by",
        "dedup": "Remove duplicates",
        "match_keys": "Match by",
        "tolerance": "Tolerance",
        "threshold": "Alert threshold",
        "template": "Report template",
        "recipients": "Recipients",
        "channel": "Channel",
        "approver_role": "Approver role",
        "rules": "Rules",
    },
}

_BOOL = {"vi": {True: "Có", False: "Không"}, "en": {True: "Yes", False: "No"}}

_CONFIRM_WORDS = {
    "vi": ("ok", "đúng", "đúng rồi", "được", "tiếp", "ổn", "ok tiếp"),
    "en": ("ok", "yes", "correct", "next", "good", "fine", "looks good"),
}

# Localized reply templates
REPLY_TEMPLATES = {
    "vi": {
        "team_intro": "Tôi đã phân tích và tuyển {n} đồng nghiệp cho team:\n",
        "review_start": "\n---\nBắt đầu review **{name}**:",
        "review_ask": "\nBạn review OK không, hay cần sửa gì?",
        "worker_ready": "✅ **{name}** đã sẵn sàng.\n",
        "next_review": "Tiếp theo — review **{name}** ({role}):",
        "next_ask": "\nOK hay cần sửa?",
        "all_ready": "✅ Tất cả {n} đồng nghiệp đã sẵn sàng!\n\nMuốn cho team chạy thử không?",
        "updated": "Đã cập nhật team ({n} đồng nghiệp). ",
        "sources": "Tham khảo {n} nguồn. ",
        "errors": "Có {n} lỗi cần sửa.",
        "valid": "Team hợp lệ ✓",
    },
    "en": {
        "team_intro": "I've analyzed and recruited {n} colleagues for the team:\n",
        "review_start": "\n---\nReviewing **{name}**:",
        "review_ask": "\nLooks good, or need changes?",
        "worker_ready": "✅ **{name}** is ready.\n",
        "next_review": "Next — reviewing **{name}** ({role}):",
        "next_ask": "\nOK or need changes?",
        "all_ready": "✅ All {n} colleagues are ready!\n\nWant to run a trial?",
        "updated": "Team updated ({n} colleagues). ",
        "sources": "Referenced {n} sources. ",
        "errors": "{n} issues to fix.",
        "valid": "Team is valid ✓",
    },
}


def get_locale(request) -> str:
    accept = ""
    if hasattr(request, "headers"):
        accept = request.headers.get("accept-language", "")
    if accept.startswith("en"):
        return "en"
    return "vi"


def step_type_vi(step_type: str, locale: str = "vi") -> str:
    return _STEP_TYPE.get(locale, _STEP_TYPE["vi"]).get(step_type, step_type)


def config_to_natural_vi(step_type: str, config: dict, locale: str = "vi") -> list[str]:
    """Convert config dict to natural language bullet points."""
    labels = _CONFIG_KEY.get(locale, _CONFIG_KEY["vi"])
    bools = _BOOL.get(locale, _BOOL["vi"])

    if not config:
        return [f"  • {step_type_vi(step_type, locale)}"]

    lines: list[str] = []
    for key, value in list(config.items())[:7]:
        label = labels.get(key, key)
        if isinstance(value, bool):
            lines.append(f"  • {label}: {bools[value]}")
        elif isinstance(value, list):
            items = ", ".join(str(v) for v in value[:5])
            if len(value) > 5:
                items += f" (+{len(value)-5})"
            lines.append(f"  • {label}: {items}")
        else:
            lines.append(f"  • {label}: {value}")
    return lines


def is_confirm_message(msg: str, locale: str) -> bool:
    confirm_words = _CONFIRM_WORDS.get(locale, _CONFIRM_WORDS["vi"])
    return msg.strip().lower() in confirm_words


@contextmanager
def get_memory_store(tenant_id: str) -> Iterator[Any]:
    """Yield a tenant ``MemoryStore`` on a connection scoped to the ``with`` block.

    TD-0274: the old helper opened a raw connection (no session timeouts) and never
    closed it; it now uses the canonical pool, like ``retrieve_citations`` below."""
    from .app import get_store
    from ..runtime.db_pool import pooled_connection
    from ..runtime.memory.store import MemoryStore

    with pooled_connection(get_store().dsn) as conn:
        yield MemoryStore(conn, tenant_id)


def retrieve_citations(tenant_id: str, query: str) -> list[dict]:
    """Retrieve knowledge chunks as citations (returns dicts).

    TD-0274: the retriever's connection is scoped to this call via the canonical
    pool (the old ``get_retriever`` opened a raw connection that was never closed)."""
    try:
        from .app import get_store
        from ..runtime.db_pool import pooled_connection
        from ..runtime.knowledge.retrieve import KnowledgeRetriever

        with pooled_connection(get_store().dsn) as conn:
            chunks = KnowledgeRetriever(conn, tenant_id).retrieve(query, top_k=10, top_n=3)
        return [
            {
                "chunk_id": c.get("chunk_id", ""),
                "text": c.get("text", "")[:200],
                "score": c.get("rerank_score", c.get("score", 0.0)),
                "source": c.get("metadata", {}).get("source", ""),
            }
            for c in chunks
        ]
    except Exception as exc:
        logger.warning("Knowledge retrieval failed: %s", exc)
        return []
