"""Scan a wrapped external tool output with the Guard Plane and, in enforce, mark the envelope."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .mcp_provenance import DATA_KEY, wrap_output

logger = logging.getLogger("agentos.runtime.tools.mcp_guard_scan")

MAX_SCAN_BYTES = 4 * 1024 * 1024


def string_leaves(value: Any):
    """Yield string leaves in document order without recursing."""
    stack = [iter([value])]
    while stack:
        for item in stack[-1]:
            if isinstance(item, str):
                yield item
            elif isinstance(item, dict):
                stack.append(iter(item.values()))
                break
            elif isinstance(item, (list, tuple)):
                stack.append(iter(item))
                break
        else:
            stack.pop()


async def scan_envelope(
    envelope: dict[str, Any], *, server_key: str, tool_name: str, run_id: Any
) -> dict[str, Any]:
    from services.api.config import settings
    from services.runtime.ai.guard import guard_plane_data
    from services.runtime.ai.guard.guard_plane_client import DataSegment

    mode = settings.guard_plane_data_mode
    if mode == "off":
        return envelope
    guard = {"action": "flag", "category": "indirect_injection", "detector_version": "",
             "scan_state": "unscanned"}
    try:
        text = "\n".join(string_leaves(envelope[DATA_KEY]))
        if len(text.encode("utf-8")) <= MAX_SCAN_BYTES:
            segment = DataSegment(
                guard_plane_data.segment_id(f"{run_id}:{tool_name}"), text,
                f"mcp:{server_key}/{tool_name}")
            verdict = await asyncio.to_thread(
                guard_plane_data.scan, "tool_result", "mcp_tool", [segment], False)
            if verdict is not None and verdict.segments:
                guard = {"action": verdict.segments[0].action, "category": verdict.category,
                         "detector_version": verdict.detector_version,
                         "scan_state": verdict.segments[0].scan_state}
    except Exception as exc:
        logger.warning("guard plane tool scan failed: %s", type(exc).__name__)
    return {**envelope, "guard": guard} if mode == "enforce" else envelope


async def wrap_and_scan(policy: Any, output: Any, run_id: Any) -> dict[str, Any]:
    """Wrap an external tool output as untrusted data, then scan it once."""
    envelope = wrap_output(policy.server_key, output)
    return await scan_envelope(
        envelope, server_key=policy.server_key, tool_name=policy.tool_name, run_id=run_id)
