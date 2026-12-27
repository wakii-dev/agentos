"""D1-P2 (tk_37e0947a30) thành phần 5 — Audit Log Schema chuẩn + Secret Redaction.

Redact trước khi ghi (tái dùng ý tưởng pii-redaction G7). Bảng
audit_pipeline_events — migration idempotent services/runtime/migrations/."""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from services.api.orgs import _exec

_SECRET_MARKS = ("key", "token", "password", "secret", "api_key")


def actor_hash(actor: str) -> str:
    """SHA-256 hex — không lưu identity thô trong audit."""
    return hashlib.sha256(actor.encode()).hexdigest()


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("<redacted>" if any(s in k.lower() for s in _SECRET_MARKS) else _redact(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    if isinstance(value, str) and any(s in value.lower() for s in _SECRET_MARKS):
        return "<redacted>"
    return value


def log_pipeline_event(*, flow_id: str, client_id: str, actor: str,
                       mcp_tools_called: list[str] | None = None,
                       files_read: list[str] | None = None,
                       diff_stats: dict[str, int] | None = None,
                       token_cost_usd: float = 0.0,
                       outcome: str = "ok") -> None:
    """Ghi 1 dòng audit chuẩn — redact trước, actor hash sau."""
    payload = _redact({
        "mcp_tools_called": mcp_tools_called or [], "files_read": files_read or [],
        "diff_stats": diff_stats or {}, "token_cost_usd": token_cost_usd,
    })
    _exec(
        "INSERT INTO audit_pipeline_events (flow_id, client_id, actor_hash, "
        "payload, outcome, created_at) VALUES (%s,%s,%s,%s,%s,%s)",
        (flow_id, client_id, actor_hash(actor), json.dumps(payload, ensure_ascii=False),
         outcome, int(time.time() * 1000)),
    )
