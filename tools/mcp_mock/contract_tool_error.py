"""The canned TOOL-ERROR answer of a fixture — shape, code and contract check (spec mcp-enabler R-2/R-3, #2352).

Split out of ``contract.py`` (kept ≤ 500 LOC); ``contract.py`` re-exports every public name here, so
``from tools.mcp_mock.contract import TOOL_ERROR_KEY, tool_error_code, …`` is unchanged. This module is a
leaf: it never imports ``contract.py`` at import time (``check_tool_errors`` imports
``FixtureContractError`` when it has to raise).
"""
from __future__ import annotations

from typing import Any

#: A canned answer that is a TOOL ERROR, not data: ``{"$tool_error": "<text>"}``. aegis
#: forwards an upstream failure as ``isError: true`` + text (probe 2026-10-27, e.g.
#: ``call failed, status: 404, response: …`` for an unknown user), with no ``_meta`` code.
TOOL_ERROR_KEY = "$tool_error"
#: Optional contract CODE of a tool-error answer (#2352): ``{"$tool_error": "<text>",
#: "$tool_error_code": "<code>"}``. The wire then carries it as ``_meta["io.agentos/error"]
#: .code`` (the SDK's tool-error shape), so the hub records ``McpCallError.code`` exactly as it
#: does for the real refusal — e.g. ``forbidden``, what ``mcp_gateway_deny.gateway_refusal``
#: records for an aegis 403 «… not allowed on tools …» (Console grant missing). Without it the
#: answer is the bare aegis text (no ``_meta``, the hub records ``code=""``), as before.
TOOL_ERROR_CODE_KEY = "$tool_error_code"
#: The codes a tool-error answer may carry = ``services.runtime.workflow_step_policy
#: .MCP_CALL_CODES`` (every ``McpCallError.code`` the hub sets). Restated, not imported (this
#: container does not import the platform); ``test_mcp_mock_fixtures`` pins the two equal.
TOOL_ERROR_CODES = frozenset({
    "invalid_arguments", "not_found", "conflict", "upstream_unauthorized",
    "upstream_forbidden", "upstream_rate_limited", "upstream_unavailable", "upstream_timeout",
    "upstream_bad_response", "internal", "unauthenticated", "forbidden", "session_expired",
    "pat_missing", "egress_blocked", "outcome_unknown"})
_TOOL_ERROR_KEYS = frozenset({TOOL_ERROR_KEY, TOOL_ERROR_CODE_KEY})


def _is_tool_error(output: Any) -> bool:
    return (isinstance(output, dict) and TOOL_ERROR_KEY in output
            and set(output) <= _TOOL_ERROR_KEYS)


def tool_error_text(output: Any) -> str | None:
    """The text of a :data:`TOOL_ERROR_KEY` answer, else ``None`` (a data answer)."""
    return str(output[TOOL_ERROR_KEY]) if _is_tool_error(output) else None


def tool_error_code(output: Any) -> str | None:
    """The declared :data:`TOOL_ERROR_CODE_KEY` of a tool-error answer, else ``None``."""
    if not _is_tool_error(output) or output.get(TOOL_ERROR_CODE_KEY) is None:
        return None
    return str(output[TOOL_ERROR_CODE_KEY])


def check_tool_errors(tool: dict[str, Any], where: str) -> None:
    """Fixture contract of every canned tool-error answer (``validate_fixture``): a dict that
    names :data:`TOOL_ERROR_CODE_KEY` must be a tool error (text present, no other key) and its
    code one of :data:`TOOL_ERROR_CODES` — a code the hub never sets would be classified by a
    rule nobody wrote (``run_faults``: unknown ⇒ system)."""
    from .contract import FixtureContractError  # lazy: contract.py imports this module

    answers = [(f"fixtures.{k}", v) for k, v in (tool.get("fixtures") or {}).items()]
    answers += [(f"fixture_overrides.{k}", v)
                for k, v in (tool.get("fixture_overrides") or {}).items()]
    for label, value in answers:
        if not (isinstance(value, dict) and TOOL_ERROR_CODE_KEY in value):
            continue
        at = f"{where}: {label}"
        if not _is_tool_error(value) or not str(value[TOOL_ERROR_KEY]).strip():
            raise FixtureContractError(f"{at}: {TOOL_ERROR_CODE_KEY} needs a non-empty "
                                       f"{TOOL_ERROR_KEY} and no other key")
        if value[TOOL_ERROR_CODE_KEY] not in TOOL_ERROR_CODES:
            raise FixtureContractError(f"{at}: {TOOL_ERROR_CODE_KEY} "
                                       f"{value[TOOL_ERROR_CODE_KEY]!r} must be one of "
                                       f"{sorted(TOOL_ERROR_CODES)}")
