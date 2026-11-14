"""A read whose failure must not stop the run — declared on the op, degraded at the activity.

Harness (rules §0): **Orchestration** + fail-loud-or-degrade-to-resolvable. Some reads only add
detail to an answer the run already has: the error message of a failed request next to its log
line (spec ams-log-trace-worker, #1879). Their outage must not cost the answer. The read op
DECLARES it (``params.on_tool_error = "degrade"``, data in the library definition):

* every refusal or tool error stays what it was on the ledger, the audit, the metrics and the
  log (``tool.call.failed``); only the step ends with :func:`degraded_output` instead of failing,
  before any person wait (a missing person PAT does not park the run for a detail);
* a transient failure (:data:`TRANSIENT_REASONS`) first takes the activity's own retries, so one
  502 does not lose the detail; it degrades on the last attempt (:func:`degrade_now`);
* the step reads ``${<step>.tool_error}`` (the bounded reason), never an empty answer that could
  pass for "the system has nothing": the workflow says the detail could not be read;
* such a usage does not block publish or a run on a missing owner credential (the readiness doors,
  ``mcp_credentials_resolve.missing_credentials``), because no credential means the call is
  refused and degrades. The status view still lists it, so the gap stays visible and fixable.
  Nor does it refuse a run whose requester signed in by password (``mcp_requester_identity``,
  #2094): the hub still refuses that call (``sso_required``, nothing sent) and it degrades.

A write never gets this: a failed write is never "nothing to do". No I/O.
"""
from __future__ import annotations

from typing import Any

#: ``params`` key of an MCP read op (``operation_kinds.schema.json`` ``params_fetch``) and input
#: key of the compiled ``mcp_call`` step (``ai/mcp_step``).
ON_ERROR_KEY = "on_tool_error"
DEGRADE = "degrade"
#: The step output naming the failure reason (``mcp_client_hub.CALL_REASONS``).
TOOL_ERROR_FIELD = "tool_error"
#: Failures a repeat can cure; every other reason degrades at once (a repeat would only wait).
TRANSIENT_REASONS = frozenset({"http", "timeout"})


def problem(value: Any) -> str | None:
    """Why a declared value cannot run, or ``None``."""
    return None if value == DEGRADE else f"{ON_ERROR_KEY} must be {DEGRADE!r}"


def degrades(inputs: dict[str, Any]) -> bool:
    """The compiled step is a read that declared degrade."""
    return inputs.get(ON_ERROR_KEY) == DEGRADE and inputs.get("compiled_effects") == "read"


def _last_attempt() -> bool:
    """Temporal has no attempt left for this activity; outside an activity there is one try."""
    from temporalio import activity

    from ..workflow_step_policy import _retry_policy_for
    from .mcp_gate import MCP_ACTIVITY

    try:
        attempt = activity.info().attempt
    except RuntimeError:
        return True
    return attempt >= _retry_policy_for(MCP_ACTIVITY).maximum_attempts


def degrade_now(inputs: dict[str, Any], reason: Any) -> bool:
    """This failure ends the step as degraded now (else it raises, Temporal may repeat it)."""
    return degrades(inputs) and (reason not in TRANSIENT_REASONS or _last_attempt())


def degraded_output(reason: Any) -> dict[str, str]:
    """The step output of a degraded read."""
    return {TOOL_ERROR_FIELD: str(reason or "unknown")}


__all__ = ["DEGRADE", "ON_ERROR_KEY", "TOOL_ERROR_FIELD", "TRANSIENT_REASONS", "degrade_now",
           "degraded_output", "degrades", "problem"]
