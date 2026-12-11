"""Remembered ``extract`` answers (spec ams-w1-stable-rule-detect D-1, #3082).

The self-hosted model can answer the same document differently on two calls even at
``temperature=0``; a workflow that re-reads an unchanged ticket then flips its decision
(TADS-68686: "thiếu rule lấy data", then passed three minutes later). An ``extract``
operation with ``memo: true`` therefore serves the answer it already gave for a
byte-identical model input instead of asking again.

Key = sha256 of (schema version, provider, model, system prompt, tool schema, user
prompt). The user prompt carries the REDACTED document, so the stored ``tool_input``
holds redaction tokens only — never the original PII (R-4). A hit goes through the
same validation and PII restore as a live answer.

Best-effort: a read or write fault is counted (``outcome="error"``) and the operation
calls the model as before — the memo never blocks an extraction.
"""
from __future__ import annotations

import hashlib
import json
import logging

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.operations.extract_memo")

#: Bump when the meaning of a stored ``tool_input`` changes, so older rows are never read.
MEMO_SCHEMA_VERSION = 1
_DEFAULT_TTL_DAYS = 30

EXTRACT_MEMO = Counter(
    "agentos_extract_memo_total",
    "Remembered extract answers (a hit avoids a model call)",
    ["outcome"],  # hit | miss | store | error
)


def enabled(params: dict) -> bool:
    """``memo: true`` on the operation (data, default off — OQ-1)."""
    return params.get("memo") is True


def ttl_days() -> int:
    """Memo lifetime in days from Settings; ``0`` disables (OQ-2: 30 days)."""
    try:
        from services.api.config import settings

        return int(getattr(settings, "extract_memo_ttl_days", _DEFAULT_TTL_DAYS))
    except Exception:  # noqa: BLE001 - config unavailable → safe default
        return _DEFAULT_TTL_DAYS


def memo_key(*, provider: str, model: str, system_prompt: str, tool: dict,
             user_prompt: str) -> str:
    """sha256 hex of the EXACT model input (+ schema version)."""
    raw = json.dumps(
        [MEMO_SCHEMA_VERSION, provider, model, system_prompt, tool, user_prompt],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _connection():
    from services.api.config import get_db_url
    from services.runtime.db_pool import pooled_connection

    return pooled_connection(get_db_url())


def load(tenant_id: str, key: str, days: int) -> dict | None:
    """The remembered ``tool_input`` or ``None`` (miss, expired, fault)."""
    if not tenant_id or days <= 0:
        return None
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT tool_input FROM extract_memo WHERE tenant_id = %s AND memo_key = %s "
                "AND created_at > NOW() - make_interval(days => %s)",
                (tenant_id, key, int(days)))
            row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001 - memo read fault → call the model (degrade)
        EXTRACT_MEMO.labels(outcome="error").inc()
        logger.warning("extract memo: read failed, calling the model: %s", exc)
        return None
    value = (row.get("tool_input") if isinstance(row, dict) else row[0]) if row else None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = None
    if isinstance(value, dict):
        EXTRACT_MEMO.labels(outcome="hit").inc()
        return value
    EXTRACT_MEMO.labels(outcome="miss").inc()
    return None


def store(tenant_id: str, key: str, tool_input: dict, model: str, days: int) -> None:
    """Remember a VALID answer (upsert: an expired row is replaced)."""
    if not tenant_id or days <= 0 or not isinstance(tool_input, dict):
        return
    try:
        with _connection() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO extract_memo (tenant_id, memo_key, tool_input, model) "
                "VALUES (%s, %s, %s::jsonb, %s) ON CONFLICT (tenant_id, memo_key) DO UPDATE "
                "SET tool_input = EXCLUDED.tool_input, model = EXCLUDED.model, "
                "created_at = NOW()",
                (tenant_id, key, json.dumps(tool_input, ensure_ascii=False), model or ""))
        EXTRACT_MEMO.labels(outcome="store").inc()
    except Exception as exc:  # noqa: BLE001 - memo write fault → the answer still stands
        EXTRACT_MEMO.labels(outcome="error").inc()
        logger.warning("extract memo: write failed: %s", exc)


__all__ = ["EXTRACT_MEMO", "MEMO_SCHEMA_VERSION", "enabled", "load", "memo_key", "store",
           "ttl_days"]
