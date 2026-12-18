"""What agentos_api.py shows of an answer: secret-like values and tokens masked, cut or whole.

Split from agentos_api.py (file-size budget); agentos_api re-exports these names.
"""
from __future__ import annotations

import json
import re

MASK = "***"
_SECRET_SUFFIX = re.compile(r"(token|secret|password|passwd|authorization|cookie"
                            r"|(api|private|access)[_-]?key)$", re.IGNORECASE)
_SECRET_ANYWHERE = re.compile(r"secret|password|passwd", re.IGNORECASE)
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+")
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}")


def _is_secret_key(key: str) -> bool:
    return bool(_SECRET_SUFFIX.search(key) or _SECRET_ANYWHERE.search(key))


def mask(value, key: str = ""):
    """Hide the value of every secret-like key; numbers, booleans and null stay."""
    if key and _is_secret_key(key) and value not in (None, "", [], {}) \
            and not isinstance(value, (bool, int, float)):
        return MASK
    if isinstance(value, dict):
        return {k: mask(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v) for v in value]
    return value


def _parse(raw: bytes):
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def shown(data) -> str:
    """The answer as printed or written: JSON with secret-like values and tokens masked."""
    text = data if isinstance(data, str) else json.dumps(mask(data), ensure_ascii=False, indent=1)
    return _BEARER.sub(f"Bearer {MASK}", _JWT.sub(MASK, text))


def render(data, max_bytes: int) -> str:
    text = shown(data)
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    cut = raw[:max_bytes].decode("utf-8", errors="ignore")
    return (f"{cut}\n... [cut: {max_bytes} of {len(raw)} bytes shown; narrow the request, "
            "raise --max-bytes, or write it whole with --out FILE]")


def error_view(status: int, raw: bytes) -> dict:
    body = _parse(raw)
    view: dict = {"http_status": status}
    if isinstance(body, dict):
        keys = ("code", "title", "detail", "resolution", "location", "errors", "trace_id",
                # what a refused publish of a draft says to do next (review #3320)
                "reason", "next", "version_id", "test_runs")
        picked = {k: body[k] for k in keys if body.get(k) is not None}
        view.update(picked or {"body": body})
    else:
        view["body"] = body
    return view


def _masked_paths(value, path: str = "") -> list[str]:
    """Paths whose value is exactly the mask :func:`mask` prints."""
    if value == MASK:
        return [path or "(body)"]
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _masked_paths(v, f"{path}.{k}" if path else str(k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _masked_paths(v, f"{path}[{i}]")]
    return []
