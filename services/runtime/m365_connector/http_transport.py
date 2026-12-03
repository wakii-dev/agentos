"""agentos binding of the connector's ``Transport`` seam (spec R-3, R-6).

The ONLY module of the package that talks to agentos infrastructure: it wraps
``tools.http_gateway.fetch`` — the canonical outbound-HTTP path (SSRF check with IP
pinning, streamed byte cap, redirects refused) — and adds what the gateway
deliberately leaves to its callers: a timeout, bounded retries with exponential
backoff + jitter, and the host allowlist.

Known limit (spec OQ): ``HttpFetchResult`` does not expose response headers, so
``Retry-After`` cannot be honoured; backoff is the only pacing. Surfacing the header is
a small additive change to the shared gateway and belongs to its own change.

Privacy: nothing is logged and no URL appears in an error message — the path contains
the mailbox (an address). Failures are described by category only.
"""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Iterable, Mapping
from urllib.parse import urlsplit

from .connector import M365Error, TransportResult
from .graph_paths import GRAPH_HOST

#: HTTP statuses worth another attempt (the far side is busy or briefly broken).
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
#: ``ApiFetchError.reason`` values that are properties of the request, not of the moment:
#: retrying them would burn the budget for nothing.
_BLOCKED_REASONS = frozenset({"ssrf", "redirect"})
_MAX_BACKOFF_S = 30.0


class HttpGatewayTransport:
    """``Transport`` implementation on top of ``tools.http_gateway.fetch``."""

    def __init__(
        self, *, timeout_s: int = 30, retry_attempts: int = 3,
        allowed_hosts: Iterable[str] = (GRAPH_HOST,),
        sleep: Callable[[float], Awaitable[None]] | None = None,
        jitter: Callable[[float], float] | None = None,
    ) -> None:
        self._timeout_s = max(1, int(timeout_s))
        self._attempts = max(1, int(retry_attempts))
        self._allowed = frozenset(h.strip().lower() for h in allowed_hosts if h.strip())
        if not self._allowed:
            raise M365Error("transport needs at least one allowed host", reason="config")
        self._sleep = sleep or asyncio.sleep
        if jitter is None:
            from services.runtime.store_boot import jittered_delay as jitter
        self._jitter = jitter

    def _check_url(self, url: str) -> None:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https":
            raise M365Error("only https URLs are allowed", reason="config")
        if host not in self._allowed:
            raise M365Error(f"host {host!r} is not in the allowlist", reason="config")

    async def request(
        self, method: str, url: str, *, headers: Mapping[str, str],
        params: Mapping[str, Any] | None = None, json: Any = None,
        cap: int, retry: bool,
    ) -> TransportResult:
        import httpx

        from services.runtime.activities.api_fetch import ApiFetchError
        from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch

        self._check_url(url)
        policy = HttpFetchPolicy(redirect="reject", allowed_hosts=self._allowed)
        attempts = self._attempts if retry else 1
        delay = 1.0
        for attempt in range(1, attempts + 1):
            last = attempt == attempts
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout_s, follow_redirects=False,
                ) as client:
                    result = await fetch(
                        client, method, url, cap=cap, policy=policy,
                        headers=dict(headers), params=params, json_body=json)
            except ApiFetchError as exc:
                reason = getattr(exc, "reason", "error")
                if reason in _BLOCKED_REASONS:
                    raise M365Error("request blocked by the outbound network policy",
                                    reason="config") from exc
                if reason == "oversize":
                    raise M365Error("response is larger than the allowed size",
                                    reason="oversize") from exc
                if last:  # a transport fault (timeout, reset, DNS...) — retries exhausted
                    raise M365Error("network failure calling Microsoft Graph",
                                    reason="transient") from exc
            else:
                if result.status_code not in RETRY_STATUS or last:
                    return TransportResult(status_code=result.status_code, body=result.body)
            await self._sleep(self._jitter(delay))
            delay = min(delay * 2, _MAX_BACKOFF_S)
        raise AssertionError("unreachable: the final attempt returns or raises")  # pragma: no cover
