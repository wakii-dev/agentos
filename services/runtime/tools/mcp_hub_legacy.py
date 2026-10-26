"""The ``legacy_http`` transport of :mod:`mcp_client_hub` (split for the size budget).

``POST {base_url}/tools/{tool}`` through the ONE SSRF-pinned HTTP gateway — used only in
the migration window (spec mcp-enablement R-3) and never for a ``transport='aegis'``
server. Harness component: **Tool**. :func:`mcp_client_hub._dial` is the only caller.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from .mcp_policy import McpToolPolicy


def tool_url(base_url: str, tool_name: str) -> str:
    """``{base_url}/tools/{tool}`` with exactly one separating slash.

    ``tool_name`` is NOT url-quoted on purpose: it has already been matched
    against a row in ``mcp_server_tools``, so it is a known identifier rather
    than free input, and quoting here would silently rewrite a name the registry
    accepted into one the server never published.
    """
    return f"{base_url.rstrip('/')}/tools/{tool_name}"


def _host_of(url: str) -> str:
    host = urlparse(url).hostname
    if not host:
        raise _hub.McpCallError(
            f"Địa chỉ máy chủ công cụ không hợp lệ: {url!r}", reason="policy")
    return host


async def _post_tool_call(
    url: str, *, payload: dict, token: str, timeout_s: int,
    idempotency_key: str | None, extra_headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    """ONE bounded, SSRF-pinned POST through the shared gateway. The only outbound
    network call in this module — swap this body to speak MCP ``tools/call`` when
    the transport slice lands (AD-1)."""
    import httpx

    from .http_gateway import HttpFetchPolicy, fetch

    host = _host_of(url)
    headers = {
        **(extra_headers or {}),  # allow-listed names; transport keys below win
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    policy = HttpFetchPolicy(
        redirect="reject",
        allowed_hosts=frozenset({host}),
        trusted_hosts=frozenset({host}),
    )
    try:
        async with httpx.AsyncClient(
            timeout=timeout_s, follow_redirects=False) as client:
            result = await fetch(
                client, "POST", url, cap=_hub.MCP_RESPONSE_MAX_BYTES, policy=policy,
                headers=headers, json_body=payload,
            )
    except Exception as exc:  # noqa: BLE001 - re-raised as a bounded McpCallError
        from ..activities.api_fetch import ApiFetchError

        if isinstance(exc, ApiFetchError):
            raise _hub._map_fetch_error(exc) from exc
        raise
    return result.status_code, result.body


def _parse_output(body: bytes, policy: McpToolPolicy) -> dict[str, Any]:
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise _hub.McpCallError(
            f"{policy.server_key}.{policy.tool_name} trả về dữ liệu không phải "
            "JSON hợp lệ.", reason="schema") from exc
    if not isinstance(parsed, dict):
        raise _hub.McpCallError(
            f"{policy.server_key}.{policy.tool_name} phải trả về một đối tượng JSON.",
            reason="schema")
    return parsed


async def _dial_legacy(
    policy: McpToolPolicy, arguments: dict[str, Any], *, token: str,
    idempotency_key: str | None, extra_headers: dict[str, str] | None = None,
) -> tuple[dict[str, Any], int]:
    """``legacy_http``: ``POST {base_url}/tools/{tool}`` (migration window only, R-3)."""
    url = tool_url(policy.base_url, policy.tool_name)
    status, body = await _post_tool_call(
        url, payload=arguments, token=token, timeout_s=policy.timeout_s,
        idempotency_key=idempotency_key, extra_headers=extra_headers,
    )
    if status >= 400:
        raise _hub.McpCallError(
            f"{policy.server_key}.{policy.tool_name} trả mã lỗi {status}.", reason="http")
    return _parse_output(body, policy), status


# The hub imports this module back (re-export); module access keeps the cycle safe.
from . import mcp_client_hub as _hub  # noqa: E402 - after the defs (import cycle)

__all__ = ["tool_url"]
