"""``vendor_mcp`` relay: the adapter as an MCP client of a vendor's own MCP server.

When a vendor ships an MCP server that runs without a human session (profile
``kind: "vendor_mcp"``), the adapter still sits in between, so there is still ONE place
that places the per-call token, checks the host allow-list, goes through the egress proxy,
enforces idempotency + rate limits and maps errors: only the request/answer shape differs
from ``vendor_rest``, and that difference is these two functions.

Wire: stateless MCP 2026-07-28 (no ``initialize``, no session) — the same as the platform
hub (``services/runtime/tools/mcp_wire.py``). A vendor MCP that needs a session is not
supported by this relay (integration request in the T-5 handoff), never half-supported.
"""
from __future__ import annotations

import itertools
import json
from typing import Any

from agentos_mcp_sdk.contract import ERROR_CODES, ToolFailure

PROTOCOL_VERSION = "2026-07-28"
_ERROR_META_KEY = "io.agentos/error"
_IDEMPOTENCY_META_KEY = "io.agentos/idempotency-key"
_ids = itertools.count(1)


def relay_request(tool: str, args: dict[str, Any], *,
                  idempotency_key: str | None) -> tuple[dict[str, Any], dict[str, str]]:
    """JSON-RPC ``tools/call`` body + MCP headers for the vendor's server (the catalog
    tool name IS the vendor's tool name)."""
    name = tool
    params: dict[str, Any] = {"name": name, "arguments": args,
                              "_meta": {"io.modelcontextprotocol/protocolVersion":
                                        PROTOCOL_VERSION}}
    if idempotency_key:
        params["_meta"][_IDEMPOTENCY_META_KEY] = idempotency_key
    body = {"jsonrpc": "2.0", "id": next(_ids), "method": "tools/call", "params": params}
    headers = {"MCP-Protocol-Version": PROTOCOL_VERSION, "Mcp-Method": "tools/call",
               "Mcp-Name": name}
    return body, headers


def relay_output(data: Any) -> dict[str, Any]:
    """The tool's object from the vendor's JSON-RPC answer, or the mapped tool error.

    The vendor's error TEXT is never forwarded (it is untrusted and may echo input);
    only its contract code, when it uses one."""
    if not isinstance(data, dict):
        raise ToolFailure("upstream_bad_response", "Máy chủ MCP của hãng trả dữ liệu lạ.")
    if "error" in data:
        raise ToolFailure("upstream_bad_response", "Máy chủ MCP của hãng báo lỗi giao thức.")
    result = data.get("result")
    if not isinstance(result, dict):
        raise ToolFailure("upstream_bad_response", "Máy chủ MCP của hãng không trả kết quả.")
    if result.get("isError"):
        meta = result.get("_meta") if isinstance(result.get("_meta"), dict) else {}
        code = str((meta.get(_ERROR_META_KEY) or {}).get("code") or "")
        raise ToolFailure(code if code in ERROR_CODES else "upstream_bad_response",
                          "Máy chủ MCP của hãng báo lỗi khi chạy công cụ.")
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            try:
                parsed = json.loads(block.get("text") or "")
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    raise ToolFailure("upstream_bad_response", "Máy chủ MCP của hãng không trả đối tượng JSON.")


__all__ = ["PROTOCOL_VERSION", "relay_output", "relay_request"]
