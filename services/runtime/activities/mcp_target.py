"""Run-time half of ``allowed_targets`` for ``mcp_call`` (spec ams-log-trace-multi-chain R-6).

Harness mapping (rules §0): **Validation** — a server/tool the engine resolved from data
(``${item.server}``) is checked against the step's declared list BEFORE the ledger, the
credential lookup or any outbound call. Outside the list ⇒ :class:`McpTargetNotAllowed`,
NON-retryable (the same resolved inputs would be refused again), like
``HandoffTargetNotAllowed`` of a ``workflow_call`` step. The rule itself lives in
``tools/mcp_targets.target_refusal`` (shared with the build gate).
"""
from __future__ import annotations

from typing import Any

from temporalio.exceptions import ApplicationError

from ..tools.mcp_targets import target_refusal


class McpTargetNotAllowed(ApplicationError):
    """The resolved ``(server, tool)`` is not in the step's ``allowed_targets``; no call made.
    ``reason`` mirrors ``McpCallActivityError.reason`` (bounded category for UI/retry)."""

    def __init__(self, message: str) -> None:
        self.reason = "not_permitted"
        super().__init__(message, type="McpTargetNotAllowed", non_retryable=True)


def check_target(inputs: dict[str, Any], server: str, tool: str) -> None:
    """Raise :class:`McpTargetNotAllowed` unless ``(server, tool)`` may be called."""
    refusal = target_refusal(inputs, server, tool)
    if refusal is not None:
        raise McpTargetNotAllowed(refusal)


__all__ = ["McpTargetNotAllowed", "check_target"]
