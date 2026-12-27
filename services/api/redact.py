"""D1-P2 (tk_37e0947a30) thành phần 5b — Secret Redaction tập trung: API keys,
.env*, PII trước khi vào log/prompt. Redact-before-send layer LLM đã có ở
config.py (pii-redaction G7, default ON); module này phủ log/audit/generic."""
from __future__ import annotations

import re
from typing import Any

_PATTERNS = [
    (re.compile(r"(api[_-]?key|apikey)\s*[=:]\s*\S+", re.IGNORECASE), r"\1=<redacted>"),
    (re.compile(r"(bearer|token)\s+[A-Za-z0-9._\-]{8,}", re.IGNORECASE), r"\1 <redacted>"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "<redacted-private-key>"),
    (re.compile(r"(password|passwd|pwd)\s*[=:]\s*\S+", re.IGNORECASE), r"\1=<redacted>"),
    (re.compile(r"\.env\b"), ".env<redacted>"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "<redacted-email>"),
]


def redact_text(text: str) -> str:
    """Redact secret/PII trong chuỗi — dùng trước log/prompt/audit."""
    out = str(text)
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    return out


def redact_value(value: Any) -> Any:
    """Đệ quy dict/list — key nhạy cảm → <redacted>."""
    if isinstance(value, dict):
        return {k: ("<redacted>" if any(s in k.lower() for s in ("key", "token", "password", "secret")) else redact_value(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
