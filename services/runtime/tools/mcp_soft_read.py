"""A read whose failure must not stop the run — declared on the op, degraded at the activity.

Harness (rules §0): **Orchestration** + fail-loud-or-degrade-to-resolvable. Some reads only add
detail to an answer the run already has: the error message of a failed request next to its log
line (spec ams-log-trace-worker, #1879). Their outage must not cost the answer. The read op
DECLARES it (``params.on_tool_error = "degrade"``, data in the library definition):

* every refusal or tool error stays what it was on the ledger, the audit, the metrics and the
  log (``tool.call.failed``); only the step ends with :func:`degraded_output` instead of failing;
* the step reads ``${<step>.tool_error}`` (the bounded reason), never an empty answer that could
  pass for "the system has nothing": the workflow says the detail could not be read;
* such a usage does not block publish or a run on a missing owner credential (the readiness doors,
  ``mcp_credentials_resolve.missing_credentials``), because no credential means the call is
  refused and degrades. The status view still lists it, so the gap stays visible and fixable.

A write never gets this: a failed write is never "nothing to do". Pure (no I/O).
"""
from __future__ import annotations

from typing import Any

#: ``params`` key of an MCP read op (``operation_kinds.schema.json`` ``params_fetch``) and input
#: key of the compiled ``mcp_call`` step (``ai/mcp_step``).
ON_ERROR_KEY = "on_tool_error"
DEGRADE = "degrade"
#: The step output naming the failure reason (``mcp_client_hub.CALL_REASONS``).
TOOL_ERROR_FIELD = "tool_error"


def problem(value: Any) -> str | None:
    """Why a declared value cannot run, or ``None``."""
    return None if value == DEGRADE else f"{ON_ERROR_KEY} must be {DEGRADE!r}"


def degrades(inputs: dict[str, Any]) -> bool:
    """The compiled step is a read that declared degrade."""
    return inputs.get(ON_ERROR_KEY) == DEGRADE and inputs.get("compiled_effects") == "read"


def degraded_output(reason: Any) -> dict[str, str]:
    """The step output of a degraded read."""
    return {TOOL_ERROR_FIELD: str(reason or "unknown")}


__all__ = ["DEGRADE", "ON_ERROR_KEY", "TOOL_ERROR_FIELD", "degraded_output", "degrades", "problem"]
