"""BOT-TRANSCRIPT — native session chain + parse transcript claude
(owner hotfixes 27/12, tách khỏi bot_detail cho đúng 500-LOC cap)."""

from __future__ import annotations

import json
from typing import Any
from pathlib import Path


def native_session_ids(orca_session_id: str) -> list[str]:
    """providerHandleChain từ session-domain db của orca — mọi native id đã resume."""
    from services.api.bot_detail import _ro_rows, _session_domain_db  # noqa: PLC0415 — tránh cycle

    rows = _ro_rows(_session_domain_db(),
        "SELECT record_json FROM agent_session_records WHERE session_id=? LIMIT 1",  # naming-ignore: tên bảng db của orca
        (orca_session_id,), min_version=None)
    if not rows:
        return []
    try:
        chain = json.loads(rows[0]["record_json"]).get("providerHandleChain") or []
    except (json.JSONDecodeError, TypeError):
        return []
    ids: list[str] = []
    for link in chain:
        sid = ((link.get("handle") or {}).get("sessionId")) or ""
        if sid and sid not in ids:
            ids.append(sid)
    return ids


def parse_transcript(path: Path, limit: int) -> list[dict[str, Any]]:
    # 1 turn transcript có thể là cả system prompt/context (vài trăm KB) —
    # cắt mỗi tin để panel render nhẹ; đủ đọc ngữ cảnh.
    MAX_MSG_CHARS = 4000
    out: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("type") not in ("user", "assistant"):
                    continue
                if row.get("isMeta"):
                    continue
                msg = row.get("message") or {}
                content = msg.get("content")
                if isinstance(content, list):
                    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                        continue
                    text = "\n".join(
                        b.get("text", "")
                        for b in content
                        if isinstance(b, dict) and b.get("type") == "text"
                    ).strip()
                else:
                    text = str(content or "").strip()
                if len(text) > MAX_MSG_CHARS:
                    text = text[:MAX_MSG_CHARS] + "…[cắt]"
                if not text:
                    continue
                out.append(
                    {
                        "who": "me" if row.get("type") == "user" else "worker",
                        "text": text,
                        "ts": row.get("timestamp"),
                    }
                )
    except OSError:
        return []
    return out[-limit:]
