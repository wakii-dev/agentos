"""Failure description + per-activity routing/retry policy of ``RunWorkflow``.

Extracted verbatim from ``workflow.py`` (stage-0c-wire, §6.2 size ceiling) — no
behaviour change; ``workflow.py`` re-exports every name (callers and tests import them
from there). PURE and deterministic (no I/O, env or clock): safe in the workflow
sandbox, imported plainly like ``workflow_frontier``.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError, CancelledError, ChildWorkflowError


def _describe_failure(exc: BaseException) -> str:
    """Build a SPECIFIC, human-readable failure reason from a Temporal exception.

    R-4 (spec spec-and-run-fixes-2026-06-09 §R-4): the workflow ``except`` branch
    used to record ``str(exc)`` where ``exc`` is the Temporal ``ActivityError``
    WRAPPER, whose ``str()`` is the opaque ``"Activity task failed"`` — the run
    table then lost the inner cause and the UI had nothing actionable to show.

    Temporal nests the real cause on ``.cause`` (verified via Context7 against
    temporalio python SDK 1.27.2): an activity that raises is surfaced as an
    ``ActivityError`` whose ``.cause`` is the inner ``ApplicationError``; that
    ``ApplicationError`` carries ``.type`` (the worker's ``error_code`` —
    ``ValueError`` / ``PermissionError`` / ``SESSION_EXPIRED`` / ``WorkerFailed`` …)
    and ``.message``. A guard raised directly in the workflow body (the R-2
    ``NOT_RUNNABLE`` guard) is itself an ``ApplicationError`` with its own
    ``.type`` / ``.message`` and no ``.cause``.

    This walks the ``.cause`` chain defensively (some links have no ``.cause``;
    ``ActivityError`` / ``FailureError`` expose ``.message`` but NOT ``.type`` in
    1.27.2) to find the deepest ``ApplicationError`` carrying a ``.type``, then
    returns ``"TYPE: message"`` so the FE can map ``error -> {message, CTA}``
    (e.g. ``"ValueError: session sess_x has no bound fetch worker"`` or
    ``"NOT_RUNNABLE: workflow has no executable worker steps …"``). It NEVER raises
    — the error-capture path must stay non-fatal — and falls back to the best
    available string if no typed cause is found.
    """
    try:
        best_typed: ApplicationError | None = None
        best_msg: str | None = None
        cur: BaseException | None = exc
        seen: set[int] = set()
        # Defensive bound: cause chains are short; guard against cycles too.
        for _ in range(16):
            if cur is None or id(cur) in seen:
                break
            seen.add(id(cur))
            # An ApplicationError with a non-empty .type is the richest signal —
            # prefer the FIRST (outermost) typed one we meet so a workflow-body
            # guard (NOT_RUNNABLE) wins over a deeper generic wrapper, and the
            # innermost worker ApplicationError wins when the wrapper is untyped.
            if isinstance(cur, ApplicationError) and getattr(cur, "type", None):
                if best_typed is None:
                    best_typed = cur
            # Track the best human-readable message seen (prefer a FailureError's
            # .message over a bare str(); skip the opaque wrapper string).
            msg = getattr(cur, "message", None)
            if not msg:
                msg = str(cur) or None
            if msg and msg.strip() and msg.strip() != "Activity task failed":
                if best_msg is None:
                    best_msg = msg.strip()
            cur = getattr(cur, "cause", None)

        if best_typed is not None:
            typed_msg = (getattr(best_typed, "message", None) or "").strip()
            if not typed_msg:
                typed_msg = best_msg or ""
            etype = best_typed.type or ""
            # If the message already leads with the type (str(ApplicationError)
            # renders "TYPE: message"), don't double-prefix.
            if typed_msg and not typed_msg.startswith(f"{etype}:"):
                return f"{etype}: {typed_msg}" if typed_msg else etype
            return typed_msg or etype
        if best_msg:
            return best_msg
        # Last resort: the raw string (may be the wrapper). Never empty/raise.
        return str(exc) or type(exc).__name__
    except Exception:  # noqa: BLE001 - error-capture must NEVER throw.
        try:
            return str(exc) or type(exc).__name__
        except Exception:  # noqa: BLE001
            return "unknown error"


#: ``tools.mcp_client_hub.CALL_REASONS`` (named, not imported: sandbox; a test pins equality).
MCP_CALL_REASONS = ("policy", "schema", "http", "ssrf", "timeout", "auth", "not_permitted",
                    "sso_required", "sso_relogin")
#: Every ``McpCallError.code`` the hub sets (named, not imported: sandbox; a test pins it):
#: the tool-contract codes (``mcp_wire.TOOL_ERROR_REASONS``) + the gateway's 401/403
#: (``mcp_gateway_deny``) + session/PAT waits, egress block, outcome unknown.
MCP_CALL_CODES = ("invalid_arguments", "not_found", "conflict", "upstream_unauthorized",
                  "upstream_forbidden", "upstream_rate_limited", "upstream_unavailable",
                  "upstream_timeout", "upstream_bad_response", "internal", "unauthenticated",
                  "forbidden", "session_expired", "pat_missing", "egress_blocked",
                  "outcome_unknown")
#: #2302 F-101: the ONLY shape of an upstream BUSINESS error code kept beside a refusal
#: (``McpCallError.upstream_code`` → ``report[].upstream_code``), e.g. ``PISCoreAPI:00404``:
#: letters, ``:``, five digits — never the upstream message / details / validation errors.
#: The aegis parser (``tools.mcp_aegis_result.upstream_code``) imports it: one definition.
UPSTREAM_CODE_RE = re.compile(r"^[A-Za-z]{1,32}:[0-9]{5}$")
#: ``activities.mcp_call.McpCallActivityError`` — its ``type``; its details carry these keys.
_MCP_ERROR_TYPE, _BOUNDED = "McpCallActivityError", {"reason": MCP_CALL_REASONS,
                                                     "code": MCP_CALL_CODES,
                                                     "upstream_code": UPSTREAM_CODE_RE}


def _allowed(value: Any, allowed: Any) -> bool:
    """``value`` inside its bound: a member of the tuple, or a whole match of the pattern."""
    if isinstance(allowed, re.Pattern):
        return isinstance(value, str) and allowed.fullmatch(value) is not None
    return value in allowed


def item_error_fields(exc: BaseException) -> dict[str, str]:
    """The bounded MCP ``reason`` / ``code`` (+ ``upstream_code`` when the system named a
    business error code of :data:`UPSTREAM_CODE_RE`'s shape, #2302 F-101) of a for_each item's
    failure (``step_for_each`` ``report[]``, #2082); ``{}`` when the cause is not an MCP call.
    Walks the cause chain (``.cause`` on Temporal, ``__cause__``): a Temporal ``ApplicationError`` of type
    ``McpCallActivityError`` carries them in its details; an in-process ``McpCallError`` /
    ``McpCallActivityError`` (dev executor) as attributes. A value outside its bounded set
    (or empty) is dropped — never text, never a guess."""
    cur: BaseException | None = exc
    for _ in range(16):  # cause chains are short; bounded against a cycle
        if cur is None:
            return {}
        raw: Any = None
        if {k.__name__ for k in type(cur).__mro__} & {"McpCallError", _MCP_ERROR_TYPE}:
            raw = {key: getattr(cur, key, None) for key in _BOUNDED}
        elif getattr(cur, "type", None) == _MCP_ERROR_TYPE:
            details = getattr(cur, "details", None) or ()
            raw = details[0] if len(details) and isinstance(details[0], dict) else None
        if raw is not None and raw.get("reason") is not None:
            return {k: raw[k] for k, allowed in _BOUNDED.items()
                    if _allowed(raw.get(k), allowed)}
        cur = getattr(cur, "cause", None) or cur.__cause__
    return {}


# Activities that talk to external portals — retry on transient failures.
_FETCH_ACTIVITIES = {
    "fetch_tax_sources",
    "fetch_cqt_sources",
    "fetch_bi_source",
    "fetch_einvoice_sources",
}
_BI_FETCH_ACTIVITIES = {"fetch_bi_source"}
_CQT_FETCH_ACTIVITIES = {"fetch_tax_sources", "fetch_cqt_sources"}
# Price-intelligence crawl (W5 T-5.1). A long / rate-limited EXTERNAL crawl on its
# OWN dedicated task-queue (``agentos-price-crawler``) — kept SEPARATE from the
# finance ``_FETCH_ACTIVITIES`` so a slow competitor crawl never blocks finance
# fetches. Retries transient HTTP failures; a ToS-allowlist rejection raises a
# ValueError (TargetNotAllowedError) → non-retryable.
_PRICE_CRAWLER_ACTIVITIES = {"fetch_competitor_prices"}
#: ``tools.mcp_gate.FOLDER_TRANSFER_ACTIVITY`` (a literal: workflow sandbox; pinned by a test).
FOLDER_TRANSFER_ACTIVITY = "folder_transfer"
#: A step on the person's own machine (``activities/edge_dispatch``; pinned by a test).
MACHINE_STEP_ACTIVITY = "edge_dispatch"
#: ``edge_dispatch.DEFAULT_JOB_TIMEOUT_SECONDS`` (pinned by the same test).
_MACHINE_STEP_SECONDS = 12 * 3600
_MACHINE_STEP_GRACE = 3 * 3600
#: What another attempt at a machine step cannot change. Temporal compares class NAMES, so a
#: subclass is not covered by its base: the wait itself, ``EdgeStepWaiting``, IS an
#: ``EdgeDispatchError`` and is retried because its own name is not here (#3349, #3298).
_MACHINE_STEP_PERMANENT = ("EdgeDispatchError", "EdgeStepGrantMissing", "DeviceJobError",
                           "TypeError", "KeyError", "AttributeError")


def _is_fetch_step(step: dict, activity_name: str = "") -> bool:
    """Classify a step as a FETCH step for task-queue routing (MR-N / P1-9).

    PURE (no I/O, no env, no clock) — safe to call from the deterministic workflow
    body. A step is a fetch step when ANY of:
      * its dispatched ``activity_name`` is a registered long-fetch activity
        (``_FETCH_ACTIVITIES``), OR
      * it carries a ``config.fetch`` block (an ``ai_generated`` spec's fetch op /
        a generic step's fetch config), OR
      * its canonical designer type is ``fetch`` (``step.type`` / ``step.stepType``
        / ``step.data.stepType``).
    """
    name = activity_name or step.get("activity") or ""
    if name in _FETCH_ACTIVITIES:
        return True
    cfg = step.get("config") or {}
    if isinstance(cfg, dict) and cfg.get("fetch"):
        return True
    if step.get("fetch"):
        return True
    data = step.get("data") or {}
    declared = step.get("stepType") or (data.get("stepType") if isinstance(data, dict) else None)
    # ``step.type`` is the EXECUTABLE type (ai_generated/noop/…) post-compile, so we
    # do NOT key on it for "fetch" — only on an explicit canonical designer stepType.
    if declared == "fetch":
        return True
    return False


#: ``AwaitingLoginError`` (Temporal sees the class NAME): the run is already parked on a person
#: and ``frontier_with_login_waits`` owns the wait. Another attempt would only park it again,
#: and a ``folder_transfer``, which retries without end, would never reach that wait (#3310).
_PERSON_WAIT = "AwaitingLoginError"


def _retry_policy_for(activity_name: str, worker_retry: dict | None = None) -> RetryPolicy:
    """Build retry policy. Worker-level config takes precedence over defaults."""
    if activity_name == MACHINE_STEP_ACTIVITY:
        # It waits for a person, up to the deadline on its job (#3349). An attempt ends after
        # 25 minutes or with the worker that ran it (every deploy): neither is a failure, so
        # attempts are not counted unless the step says so.
        declared = worker_retry or {}
        first = declared.get("initial_interval_s", 5)
        return RetryPolicy(
            initial_interval=timedelta(seconds=first),
            maximum_interval=timedelta(seconds=declared.get("max_interval_s", max(first, 60))),
            maximum_attempts=declared.get("max_attempts", 0),
            backoff_coefficient=declared.get("backoff_coefficient", 2.0),
            non_retryable_error_types=["PermissionError", "ValueError", _PERSON_WAIT,
                                       *_MACHINE_STEP_PERMANENT])
    if worker_retry:
        return RetryPolicy(
            initial_interval=timedelta(seconds=worker_retry.get("initial_interval_s", 60)),
            maximum_interval=timedelta(seconds=worker_retry.get("max_interval_s", 900)),
            maximum_attempts=worker_retry.get("max_attempts", 3),
            backoff_coefficient=worker_retry.get("backoff_coefficient", 2.0),
        )
    if activity_name in _FETCH_ACTIVITIES:
        return RetryPolicy(
            initial_interval=timedelta(minutes=2),
            maximum_interval=timedelta(minutes=15),
            maximum_attempts=3,
            non_retryable_error_types=[
                "PermissionError",
                "ValueError",
                # D1c (harness-hardening): a missing workflow/def is permanent —
                # belt-and-suspenders with the non_retryable=True flag on the raise.
                "WorkflowNotFound",
                "WorkflowDefNotFound",
                # A missing login-session binding is DETERMINISTIC: no retry can bind a
                # session the user never created → fail fast (was a 30+ min retry storm).
                "SessionNotBoundError",
                _PERSON_WAIT,
            ],
        )
    if activity_name in _PRICE_CRAWLER_ACTIVITIES:
        # Price crawl: the connector already does in-activity retry+backoff+jitter
        # per request, so the Temporal-level policy is lighter. A ToS-allowlist
        # rejection is non-retryable — and it must be listed by its CONCRETE class
        # name: Temporal matches ``non_retryable_error_types`` against the
        # ApplicationError's type string (the raising class's name), NOT Python
        # subclassing, so "ValueError" alone would NOT cover TargetNotAllowedError.
        return RetryPolicy(
            initial_interval=timedelta(seconds=30),
            maximum_interval=timedelta(minutes=5),
            maximum_attempts=3,
            non_retryable_error_types=["PermissionError", "ValueError", "TargetNotAllowedError"],
        )
    if activity_name == FOLDER_TRANSFER_ACTIVITY:
        # Its memory is a ledger and its limit is its own deadline (spec
        # cowork-folder-transfer D-9): a worker that restarts or a tool that is down for an
        # hour must not end a folder half sent. Permanent refusals are raised non-retryable.
        return RetryPolicy(
            initial_interval=timedelta(seconds=15), maximum_interval=timedelta(minutes=5),
            maximum_attempts=0,
            non_retryable_error_types=["PermissionError", "ValueError", _PERSON_WAIT,
                                       "EdgeDispatchError"])
    # D1c (harness-hardening): even the DEFAULT policy marks a missing workflow/def
    # non-retryable so a permanent "not found" never storms the worker (the live
    # cluster saw create_scheduled_run/load_workflow_def retried 3000+ times).
    return RetryPolicy(
        maximum_attempts=3,
        non_retryable_error_types=[
            "PermissionError",
            "ValueError",
            "WorkflowNotFound",
            "WorkflowDefNotFound",
            # Missing login-session binding is permanent → fail fast, never retry-storm.
            "SessionNotBoundError",
            _PERSON_WAIT,
        ],
    )


def _whole_step_limit(activity_name: str, inputs: dict) -> timedelta | None:
    """The end of a machine step over ALL its attempts; ``None`` = no such limit. Its job ends
    at its own deadline, with a reason for the person: this comes three hours later (a worker
    with a backlog starts late), for a step that cannot even read its job and would otherwise
    be tried again without end."""
    if activity_name != MACHINE_STEP_ACTIVITY:
        return None
    try:
        seconds = int(inputs.get("timeout_s") or _MACHINE_STEP_SECONDS)
        return timedelta(seconds=max(seconds, 0) + _MACHINE_STEP_GRACE)
    except (TypeError, ValueError, OverflowError):  # the activity refuses it, by name
        return timedelta(seconds=_MACHINE_STEP_SECONDS + _MACHINE_STEP_GRACE)


def is_cancellation(exc: BaseException | None) -> bool:
    """A Temporal cancellation, raw or wrapped: ``CancelledError`` itself, or an activity /
    child workflow whose cause chain is one (a cancel delivered while an activity is in flight
    surfaces as ``ActivityError(cause=CancelledError)``). The ONE test (#2517): the on_reject
    dispatcher re-raises on it, the run body skips the ``on_no_handback`` tail on it."""
    seen = 0
    while exc is not None and seen < 16:
        if isinstance(exc, CancelledError):
            return True
        if not isinstance(exc, (ActivityError, ChildWorkflowError)):
            return False
        exc, seen = exc.cause, seen + 1
    return False


def step_error_text(exc: BaseException) -> str:
    """The text a failed step's row shows: the exception's ``user_message`` when it carries
    one, else ``str(exc)``.

    #2327 H-27: ``AwaitingLoginError`` keeps ``str(exc)`` (what Temporal logs) name-free and
    the person's own words in ``user_message``; the step row is DB data the run page reads,
    so it keeps the name exactly as before. Pure — safe beside ``_describe_failure``.
    """
    text = getattr(exc, "user_message", None)
    return text if isinstance(text, str) and text else str(exc)


__all__ = ["is_cancellation", "MCP_CALL_CODES", "MCP_CALL_REASONS", "_BI_FETCH_ACTIVITIES", "_CQT_FETCH_ACTIVITIES",
           "_FETCH_ACTIVITIES", "_PRICE_CRAWLER_ACTIVITIES", "_describe_failure",
           "_is_fetch_step", "_retry_policy_for", "_whole_step_limit", "item_error_fields", "step_error_text"]
