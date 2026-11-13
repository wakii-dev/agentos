"""api → worker hand-off of the external-zone steps (spec mcp-external-gateway AD-ORCH-1).

R-4 admits only worker pods at the external MCP gateway, so the api never calls it: a
vendor "Kết nối" step and the external catalog refresh run as ONE worker activity
(``VendorOAuthOpWorkflow``) that this module starts and AWAITS (bounded). The route keeps
its own request/response shape; only where the gateway call happens moved.

Failures come back as the exception the route already handles: a flow refusal as
:class:`~services.runtime.tools.vendor_oauth.VendorOAuthRefused` (same code + message),
a gateway refusal of the refresh as ``McpCallError`` (same reason). Temporal down or the
step timing out ⇒ ``gateway_not_wired`` (503-class), never a call from the api.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from uuid import uuid4

logger = logging.getLogger("agentos.api.vendor_oauth_dispatch")

#: The api waits at most this long for the worker (the activity itself caps at 45 s).
EXECUTION_TIMEOUT = timedelta(seconds=60)
_UNAVAILABLE = ("Hàng đợi xử lý của cổng vùng ngoài không khả dụng — thử lại sau; nếu vẫn "
                "lỗi, nhờ quản trị nền tảng kiểm tra worker.")


async def _temporal_client():
    """Monkeypatchable Temporal accessor (same seam as ``routes_kb_sources``)."""
    from .app import _get_temporal_client as app_client

    return await app_client()


def _refusal(exc: BaseException) -> Exception | None:
    """The route-level exception carried by a failed workflow, or ``None``."""
    from temporalio.exceptions import ApplicationError

    from ..runtime.tools.mcp_client_hub import McpCallError
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused
    from ..runtime.tools.vendor_oauth_worker import MCP_ERROR_TYPE
    from ..runtime.vendor_oauth_workflow import REFUSED_TYPE

    seen = 0
    cause: BaseException | None = exc
    while cause is not None and seen < 8:
        if isinstance(cause, ApplicationError) and cause.type in (REFUSED_TYPE, MCP_ERROR_TYPE):
            details = list(cause.details or ())
            code = str(details[0]) if details else "invalid"
            message = str(details[1]) if len(details) > 1 else cause.message
            if cause.type == REFUSED_TYPE:
                return VendorOAuthRefused(code, message)
            return McpCallError(message, reason=code)
        cause = getattr(cause, "cause", None) or cause.__cause__
        seen += 1
    return None


async def run_op(op: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Run ``op`` in the worker and return its (metadata-only) result."""
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused
    from ..runtime.vendor_oauth_workflow import OP_WORKFLOW, TASK_QUEUE

    client = await _temporal_client()
    if client is None:
        raise VendorOAuthRefused("gateway_not_wired", _UNAVAILABLE)
    try:
        return await client.execute_workflow(
            OP_WORKFLOW, {**payload, "op": op}, id=f"vendor-oauth:{uuid4().hex}",
            task_queue=TASK_QUEUE, execution_timeout=EXECUTION_TIMEOUT)
    except Exception as exc:  # guardrail-ignore: mapped to the route's refusal or 503-class
        mapped = _refusal(exc)
        if mapped is not None:
            raise mapped from None
        logger.error("vendor oauth op %s failed in the worker: %s", op, type(exc).__name__)
        raise VendorOAuthRefused("gateway_not_wired", _UNAVAILABLE) from exc


__all__ = ["EXECUTION_TIMEOUT", "run_op"]
