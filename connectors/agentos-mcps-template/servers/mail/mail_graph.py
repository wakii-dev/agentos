"""Graph wiring of the mail server (spec mail-worker R-4, R-5, AD-1).

* :class:`HttpxTransport` — the ``m365_connector.Transport`` seam on ``httpx2`` (the
  stack the MCP SDK ships). https only, host allow-list (Graph + login), no redirects,
  streamed byte cap, bounded retry with full jitter ONLY when the connector allows it
  (``retry=False`` for create/send — a write is never repeated here).
* :class:`KubeSecretPersister` — the ``persist`` callback of ``RefreshTokenProvider``:
  merge-patches ``data.refresh_token`` of ONE Secret with the pod's service account.
  Anything but 200 raises, so the provider fails the call (never the old token).
* :func:`build_graph_connector` — ``GraphM365Connector`` + ``RefreshTokenProvider``.

No token, address or URL path (it may hold a mailbox) is logged or put in a message.
"""
from __future__ import annotations

import asyncio
import base64
import json
import random
import re
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2
from m365_connector import GraphM365Connector, M365Error, TransportResult
from m365_connector.graph_paths import GRAPH_HOST
from m365_connector.token_provider import TOKEN_HOST, RefreshTokenProvider
from prometheus_client import Counter

TOKEN_PERSIST = Counter("agentos_mcp_mail_token_persist_total",
                        "Writes of the rotated refresh token to its Secret", ["outcome"])
ALLOWED_HOSTS = frozenset({GRAPH_HOST, TOKEN_HOST})
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
_BACKOFF_BASE_S, _BACKOFF_CAP_S = 0.5, 8.0
SA_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
KUBE_API = "https://kubernetes.default.svc"
_SECRET_NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9.]{0,251}[a-z0-9])?$")


def _jitter(attempt: int) -> float:
    return random.uniform(0, min(_BACKOFF_CAP_S, _BACKOFF_BASE_S * (2 ** attempt)))  # noqa: S311


class HttpxTransport:
    def __init__(self, *, timeout_s: float = 30.0, attempts: int = 3,
                 transport: httpx2.AsyncBaseTransport | None = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._client = httpx2.AsyncClient(timeout=timeout_s, follow_redirects=False,
                                          trust_env=False, transport=transport)
        self._attempts = max(1, attempts)
        self._sleep = sleep

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _once(self, method: str, url: str, headers: Mapping[str, str],
                    params: Any, json_body: Any, data: str | None, cap: int) -> TransportResult:
        content = data.encode("utf-8") if data is not None else None
        async with self._client.stream(method, url, headers=dict(headers), params=params,
                                       json=json_body if content is None else None,
                                       content=content) as resp:
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body += chunk
                if len(body) > cap:
                    raise M365Error("response is larger than the allowed size",
                                    reason="oversize")
            return TransportResult(status_code=resp.status_code, body=bytes(body),
                                   headers=dict(resp.headers))

    async def request(self, method: str, url: str, *, headers: Mapping[str, str],
                      params: Mapping[str, Any] | None = None, json: Any = None,
                      cap: int, retry: bool, data: str | None = None) -> TransportResult:
        parts = urlsplit(url)
        if parts.scheme != "https" or (parts.hostname or "").lower() not in ALLOWED_HOSTS:
            raise M365Error("host or scheme is not allowed", reason="config")
        attempts = self._attempts if retry else 1
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                result = await self._once(method, url, headers, params, json, data, cap)
            except httpx2.TransportError:
                if last:
                    raise M365Error("network failure calling Microsoft",
                                    reason="transient") from None
            else:
                if result.status_code not in RETRY_STATUS or last:
                    return result
            await self._sleep(_jitter(attempt))
        raise AssertionError("unreachable")  # pragma: no cover


class KubeSecretPersister:
    """``persist(new_refresh_token)`` → merge-patch ``data.refresh_token`` of the Secret."""

    def __init__(self, secret_name: str, *, api_url: str = KUBE_API, sa_dir: Path = SA_DIR,
                 transport: httpx2.AsyncBaseTransport | None = None,
                 timeout_s: float = 10.0) -> None:
        if not _SECRET_NAME_RE.match(secret_name or ""):
            raise SystemExit("--token-secret must be a Kubernetes Secret name")
        self._name, self._api, self._sa = secret_name, api_url.rstrip("/"), Path(sa_dir)
        self._transport, self._timeout = transport, timeout_s

    async def __call__(self, new_refresh_token: str) -> None:
        outcome = "error"
        try:
            # Re-read each time: the projected service-account token rotates.
            token = (self._sa / "token").read_text(encoding="utf-8").strip()
            namespace = (self._sa / "namespace").read_text(encoding="utf-8").strip()
            verify: Any = True if self._transport is not None else str(self._sa / "ca.crt")
            body = {"data": {"refresh_token": base64.b64encode(
                new_refresh_token.encode("utf-8")).decode("ascii")}}
            async with httpx2.AsyncClient(verify=verify, transport=self._transport,
                                          timeout=self._timeout, follow_redirects=False,
                                          trust_env=False) as client:
                resp = await client.patch(
                    f"{self._api}/api/v1/namespaces/{namespace}/secrets/{self._name}",
                    content=json.dumps(body).encode("utf-8"),
                    headers={"Authorization": f"Bearer {token}",
                             "Content-Type": "application/merge-patch+json",
                             "Accept": "application/json"})
            if resp.status_code != 200:
                outcome = "rejected"
                raise RuntimeError(f"secret patch answered {resp.status_code}")
            outcome = "ok"
        finally:
            TOKEN_PERSIST.labels(outcome).inc()


def build_graph_connector(*, transport: Any, tenant: str, client_id: str, client_secret: str,
                          refresh_token: str, persist: Callable[[str], Any]) -> Any:
    tokens = RefreshTokenProvider(transport=transport, tenant=tenant, client_id=client_id,
                                  client_secret=client_secret, refresh_token=refresh_token,
                                  persist=persist)
    return GraphM365Connector(transport=transport, tokens=tokens)


__all__ = ["ALLOWED_HOSTS", "HttpxTransport", "KubeSecretPersister", "TOKEN_PERSIST",
           "build_graph_connector"]
