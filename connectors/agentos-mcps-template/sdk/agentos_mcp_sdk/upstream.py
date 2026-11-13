"""The ONE outbound HTTP door of an MCP server: to its own upstream system.

Every call a tool handler makes to system X goes through :class:`Upstream`:

* the caller's identity is forwarded as-is (``Authorization: Bearer <token>`` — the
  token agentgateway passed through, or the RFC 8693-exchanged one); it is never
  logged, cached or swapped for a service identity;
* timeout on every request, no redirects followed (an upstream that redirects is a
  misconfiguration, not something to chase), response size capped;
* bounded retry with exponential backoff + full jitter, ONLY for idempotent methods
  (GET/HEAD) on transport faults / 502-504 — a write is never repeated here;
* latency histogram + outcome counter per (system, operation);
* HTTP status → contract error code (:data:`contract.ERROR_CODES`), raised as
  :class:`contract.ToolFailure` so the server answers the standard error shape.

Uses ``httpx2`` because the ``mcp`` SDK already ships it: one HTTP stack per image.
"""
from __future__ import annotations

import asyncio
import random
import time
from typing import Any

import httpx2
from prometheus_client import Counter, Histogram

from .contract import ToolFailure

UPSTREAM_SECONDS = Histogram(
    "agentos_mcp_upstream_seconds", "Latency of one upstream HTTP request",
    ["system", "operation"], buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30])
UPSTREAM_REQUESTS = Counter(
    "agentos_mcp_upstream_requests_total", "Upstream HTTP requests by outcome",
    ["system", "operation", "outcome"])

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_RETRIES = 2
_BACKOFF_BASE_S, _BACKOFF_CAP_S = 0.25, 2.0
_RETRYABLE_STATUS = frozenset({502, 503, 504})
_IDEMPOTENT_METHODS = frozenset({"GET", "HEAD"})

#: Upstream HTTP status → contract error code.
STATUS_CODES: dict[int, str] = {
    400: "invalid_arguments", 401: "upstream_unauthorized", 403: "upstream_forbidden",
    404: "not_found", 409: "conflict", 422: "invalid_arguments", 429: "upstream_rate_limited",
}


def code_for_status(status: int) -> str:
    if status in STATUS_CODES:
        return STATUS_CODES[status]
    return "upstream_unavailable" if status >= 500 else "upstream_bad_response"


def _backoff(attempt: int) -> float:
    return random.uniform(0, min(_BACKOFF_CAP_S, _BACKOFF_BASE_S * (2 ** attempt)))  # noqa: S311


class Upstream:
    """Client for ONE upstream system. Create one per process; share it across calls."""

    def __init__(self, system: str, base_url: str, *, timeout_s: float = 10.0,
                 transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self.system = system
        self._client = httpx2.AsyncClient(
            base_url=base_url, timeout=timeout_s, follow_redirects=False, transport=transport,
            trust_env=False)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(self, operation: str, method: str, path: str, *, token: str,
                      json_body: Any = None, params: dict[str, Any] | None = None,
                      headers: dict[str, str] | None = None,
                      files: dict[str, tuple[str, bytes, str]] | None = None) -> Any:
        """JSON in, JSON out. Raises :class:`ToolFailure` on every non-2xx outcome.

        ``files`` sends a multipart body instead of JSON (e.g. an attachment upload)."""
        resp = await self._send(operation, method, path, token=token, json_body=json_body,
                                params=params, headers=headers, files=files,
                                accept="application/json", max_bytes=MAX_RESPONSE_BYTES)
        try:
            return resp.json() if resp.content else None
        except ValueError as exc:
            UPSTREAM_REQUESTS.labels(self.system, operation, "bad_json").inc()
            raise ToolFailure("upstream_bad_response",
                              f"Hệ thống {self.system} trả dữ liệu không phải JSON.") from exc

    async def request_bytes(self, operation: str, method: str, path: str, *,
                            token: str | None, params: dict[str, Any] | None = None,
                            headers: dict[str, str] | None = None,
                            max_bytes: int = MAX_RESPONSE_BYTES) -> tuple[bytes, str]:
        """Raw body + ``Content-Type`` (a file download). Same door, same rules.

        ``token=None`` sends NO ``Authorization`` — only for a URL that carries its own
        short-lived grant (a presigned object-store GET); never to the system itself."""
        resp = await self._send(operation, method, path, token=token, params=params,
                                headers=headers, accept="*/*", max_bytes=max_bytes)
        return resp.content, resp.headers.get("content-type", "")

    async def _send(self, operation: str, method: str, path: str, *, token: str | None,
                    accept: str, max_bytes: int, json_body: Any = None,
                    params: dict[str, Any] | None = None, headers: dict[str, str] | None = None,
                    files: dict[str, tuple[str, bytes, str]] | None = None) -> httpx2.Response:
        method = method.upper()
        hdrs = {"Accept": accept, **(headers or {})}
        hdrs.pop("Authorization", None)  # identity comes ONLY from ``token``
        if token is not None:
            hdrs["Authorization"] = f"Bearer {token}"
        attempts = 1 + (MAX_RETRIES if method in _IDEMPOTENT_METHODS else 0)
        started, outcome = time.monotonic(), "error"
        try:
            for attempt in range(attempts):
                last = attempt == attempts - 1
                try:
                    resp = await self._client.request(
                        method, path, json=json_body if files is None else None,
                        files=files, params=params, headers=hdrs)
                except httpx2.TimeoutException as exc:
                    if not last:
                        await asyncio.sleep(_backoff(attempt))
                        continue
                    outcome = "timeout"
                    raise ToolFailure("upstream_timeout",
                                      f"Hệ thống {self.system} không phản hồi kịp.") from exc
                except httpx2.TransportError as exc:
                    if not last:
                        await asyncio.sleep(_backoff(attempt))
                        continue
                    outcome = "unavailable"
                    raise ToolFailure("upstream_unavailable",
                                      f"Không kết nối được hệ thống {self.system}.") from exc
                if resp.status_code in _RETRYABLE_STATUS and not last:
                    await asyncio.sleep(_backoff(attempt))
                    continue
                if resp.status_code >= 300:
                    code = code_for_status(resp.status_code)
                    outcome = code
                    raise ToolFailure(code, f"Hệ thống {self.system} trả mã {resp.status_code}.")
                if len(resp.content) > max_bytes:
                    outcome = "oversize"
                    raise ToolFailure("upstream_bad_response",
                                      f"Hệ thống {self.system} trả dữ liệu quá lớn.")
                outcome = "ok"
                return resp
            raise ToolFailure("upstream_unavailable", f"Hệ thống {self.system} không phản hồi.")
        finally:
            UPSTREAM_REQUESTS.labels(self.system, operation, outcome).inc()
            UPSTREAM_SECONDS.labels(self.system, operation).observe(time.monotonic() - started)


__all__ = ["STATUS_CODES", "UPSTREAM_REQUESTS", "UPSTREAM_SECONDS", "Upstream", "code_for_status"]
