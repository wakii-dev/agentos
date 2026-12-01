"""Which failures of a run are the PLATFORM's, and what may leave after one (spec
approvals-rejected-block-failed-runs D-2, R-3).

Harness (rules.md §0): **Validation** (classify an error by its bounded ``reason`` + ``code``,
never by wording) + **Governance** (an outbound write or a handoff is held once the run saw a
system fault). One module for both engines: ``activities.mcp_call`` (every MCP write) and
``activities.handoff.start_handoff`` (the Temporal activity and the dev ``Executor`` share it)
call the same two functions, so a pack cannot decide on its own to report a tool outage.

Source of truth = the ``tool_invocations`` ledger (one row per MCP call). A WRITE (or external)
retry re-claims its own row (same run/step key), so only the final outcome stays ``failed``. A
READ (idempotency ``none``) is keyed ``once:<uuid>`` per attempt, so its re-run is a NEW row and
the failed one is never overwritten: :func:`system_faults` therefore drops a failed row once the
SAME tenant + run + step_id + server + tool has a LATER closed row that received an upstream
answer — either ``succeeded`` (#2396) or a ``BUSINESS`` failure such as ``not_permitted`` /
``not_found`` / ``upstream_forbidden`` (e.g. a read that failed ``session_expired``, parked
``awaiting_login``, then after re-login reached RSA and got 403/404 for a missing order).
A failed attempt Temporal will still repeat (:func:`retry_pending`) is closed WITHOUT
``finished_at``: the two doors skip it (``final_only``) until its last attempt writes the time,
so a read that fails once and then succeeds never holds a write of a parallel branch (review
P1-1 a). The end-of-run reader (``auto_run_failure``) counts every failed row.

CLASSES (``code`` is read first, then ``reason``; a value in none of the sets is ``system``:
fail-closed — better a held comment than a wrong one):

* ``business`` — the source system ANSWERED: ``not_found`` · ``upstream_forbidden`` ·
  ``forbidden`` · ``invalid_arguments`` · ``conflict`` · reason ``not_permitted``. A pack may
  conclude on it and comment (``order_unviewable``, …).
* ``system`` — the tool or the platform failed: ``upstream_unavailable`` · ``upstream_timeout``
  · ``upstream_bad_response`` · ``upstream_rate_limited`` · ``internal`` · ``egress_blocked`` ·
  ``outcome_unknown`` · reasons ``http`` ``timeout`` ``schema`` ``ssrf`` ``policy``.
* ``needs_person`` (a ``system`` sub-group, OQ-2) — a person must act first: ``pat_missing`` ·
  ``session_expired`` · ``unauthenticated`` · ``upstream_unauthorized`` · reasons ``auth``
  ``sso_required`` ``sso_relogin``. Held like ``system``; the failure row carries a hint.

A read the op DECLARED degrade (``tool_invocations.degraded``) is never counted (OQ-3).
``test_run_faults`` pins the sets to ``workflow_step_policy.MCP_CALL_REASONS`` / ``MCP_CALL_CODES``
so a value the hub adds cannot slip in unclassified.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.run_faults")

BUSINESS, SYSTEM, NEEDS_PERSON = "business", "system", "needs_person"
#: The refusal code of a held handoff (``SpawnRefused.code`` → ``ApplicationError.type``);
#: ``triggers.workflows.NON_RETRYABLE`` names it too (workflow sandbox: a literal there).
HELD_CODE = "SystemFaultHeld"
#: ``door`` label of :data:`HELD` → how the refusal names what it held.
DOORS = {"mcp_write": "lệnh ghi", "handoff": "chuyển giao"}

BUSINESS_CODES = frozenset({"not_found", "upstream_forbidden", "forbidden", "invalid_arguments",
                            "conflict"})
SYSTEM_CODES = frozenset({"upstream_unavailable", "upstream_timeout", "upstream_bad_response",
                          "upstream_rate_limited", "internal", "egress_blocked",
                          "outcome_unknown"})
PERSON_CODES = frozenset({"pat_missing", "session_expired", "unauthenticated",
                          "upstream_unauthorized"})
BUSINESS_REASONS = frozenset({"not_permitted"})
SYSTEM_REASONS = frozenset({"http", "timeout", "schema", "ssrf", "policy"})
PERSON_REASONS = frozenset({"auth", "sso_required", "sso_relogin"})

_PAT_CODES = frozenset({"pat_missing", "upstream_unauthorized", "unauthenticated"})
_SSO_REASONS = frozenset({"sso_required", "sso_relogin"})

HELD = Counter("agentos_system_fault_held_total",
               "Outbound writes / handoffs held after a system fault in the same run", ["door"])


def classify(reason: Any, code: Any) -> str:
    """``business`` | ``system`` | ``needs_person`` for one failed call (module docstring)."""
    code, reason = str(code or ""), str(reason or "")
    if code in BUSINESS_CODES:
        return BUSINESS
    if code in PERSON_CODES:
        return NEEDS_PERSON
    if code in SYSTEM_CODES:
        return SYSTEM
    if reason in BUSINESS_REASONS:
        return BUSINESS
    return NEEDS_PERSON if reason in PERSON_REASONS else SYSTEM


@dataclass(frozen=True)
class Fault:
    """One failed MCP call of a run that is not a business answer."""

    step_id: str
    server: str
    tool: str
    reason: str
    code: str
    kind: str                 # SYSTEM | NEEDS_PERSON
    identity_sub: str | None
    at: str | None            # ISO time the ledger row closed

    @property
    def step(self) -> str:
        """The step id without a ``for_each`` item suffix (``s03a[2]`` → ``s03a``)."""
        return self.step_id.split("[", 1)[0]

    @property
    def hint_code(self) -> str | None:
        """``pat`` (add / refresh the personal token) | ``sso`` (sign in again with the company
        account) | ``None``. Only a ``needs_person`` fault has one; the code decides first."""
        if self.kind != NEEDS_PERSON:
            return None
        if self.code in _PAT_CODES:
            return "pat"
        if self.code == "session_expired" or self.reason in _SSO_REASONS:
            return "sso"
        return "pat"          # reason ``auth`` (the only person reason left)

    def as_dict(self) -> dict[str, Any]:
        """The JSON of ``auto_run_failures.faults`` — bounded codes, never upstream text."""
        return {"step": self.step_id, "server": self.server, "tool": self.tool,
                "reason": self.reason, "code": self.code, "kind": self.kind,
                "identity_sub": self.identity_sub, "at": self.at}


def _attempt_left() -> bool:
    """Temporal will run this activity again after a retryable failure. Outside an activity
    (the dev ``Executor``) there is one try. The policy comes from the activity itself (a step
    may carry its own ``retry_policy``); an older server that reports none ⇒ the MCP default."""
    from temporalio import activity

    try:
        info = activity.info()
    except RuntimeError:
        return False
    maximum = getattr(getattr(info, "retry_policy", None), "maximum_attempts", None)
    if maximum is None:
        from .tools.mcp_gate import MCP_ACTIVITY
        from .workflow_step_policy import _retry_policy_for

        maximum = _retry_policy_for(MCP_ACTIVITY).maximum_attempts
    return maximum == 0 or info.attempt < maximum        # 0 = unlimited


def retry_pending(exc: Any, external: bool) -> bool:
    """This failed MCP attempt is NOT the call's final outcome: a transient system fault
    (``mcp_soft_read.TRANSIENT_REASONS``) that ``mcp_call`` raises retryable (not an external-zone
    call, not ``call_is_final``, not an unknown write outcome) with a Temporal attempt left.
    Anything else is final — fail-closed: when unsure, the fault counts."""
    from .tools.mcp_args_check import call_is_final
    from .tools.mcp_soft_read import TRANSIENT_REASONS

    reason, code = getattr(exc, "reason", ""), getattr(exc, "code", "") or ""
    if external or call_is_final(exc) or reason not in TRANSIENT_REASONS:
        return False
    if code == "outcome_unknown" or classify(reason, code) != SYSTEM:
        return False
    return _attempt_left()


def _answered(row: dict[str, Any]) -> bool:
    """Did this closed ledger row receive a real answer from the upstream system?

    Either ``succeeded``, or a ``failed`` call classified as ``BUSINESS`` (the session and
    platform worked; the upstream system answered with a business refusal such as
    ``not_permitted`` / ``not_found`` / ``upstream_forbidden``).
    """
    if row.get("finished_at") is None:
        return False
    status = str(row.get("status") or "")
    if status == "succeeded":
        return True
    return (status == "failed"
            and classify(row.get("error_reason"), row.get("error_code")) == BUSINESS)


def _select_faults(rows: list[dict[str, Any]], *, exclude_step: str | None = None,
                   final_only: bool = False) -> list[Fault]:
    """Filter one run's ledger rows down to unresolved non-business faults (oldest first).

    Uses :func:`classify` as the single source of truth so a later ``succeeded`` OR
    ``BUSINESS`` row for the same non-NULL ``(step_id, server_key, tool_name)`` with
    ``finished_at > COALESCE(row.finished_at, row.started_at)`` clears an earlier failure.
    """
    latest_answer: dict[tuple[str, str, str], Any] = {}
    for row in rows or []:
        step_id = row.get("step_id")
        if step_id is None or not _answered(row):
            continue
        key = (str(step_id), str(row.get("server_key") or ""), str(row.get("tool_name") or ""))
        done = row["finished_at"]
        prev = latest_answer.get(key)
        if prev is None or done > prev:
            latest_answer[key] = done

    out: list[Fault] = []
    for row in rows or []:
        if str(row.get("status") or "failed") != "failed" or row.get("degraded"):
            continue
        done = row.get("finished_at")
        if final_only and done is None:
            continue
        step_id = row.get("step_id")
        if step_id is not None:
            key = (str(step_id), str(row.get("server_key") or ""),
                   str(row.get("tool_name") or ""))
            ref_time = done if done is not None else row.get("started_at")
            cleared_at = latest_answer.get(key)
            if cleared_at is not None and ref_time is not None and cleared_at > ref_time:
                continue
        reason, code = str(row.get("error_reason") or ""), str(row.get("error_code") or "")
        kind = classify(reason, code)
        if kind == BUSINESS or step_id == exclude_step:
            continue
        out.append(Fault(
            step_id=str(step_id or ""), server=str(row.get("server_key") or ""),
            tool=str(row.get("tool_name") or ""), reason=reason, code=code, kind=kind,
            identity_sub=row.get("identity_sub") or None,
            at=done.isoformat() if isinstance(done, datetime) else None))
    return out


def system_faults(store: Any, conn: Any, run_id: str | None, *, tenant_id: str,
                  exclude_step: str | None = None, final_only: bool = False) -> list[Fault]:
    """The run's failed, non-degraded, non-business MCP calls, oldest first (``[]`` for no run).

    ``tenant_id`` is part of the query because the ledger index starts with it
    (``idx_tool_invocations_run (tenant_id, run_id)``); it is the run's own tenant.
    ``exclude_step``: a step's OWN earlier attempt is not a fault for the step itself, so a
    transient write failure still gets its Temporal retry. ``final_only`` (the doors): skip an
    attempt Temporal will still repeat (no ``finished_at``, module docstring). A failed row with a
    later ``succeeded`` or ``BUSINESS`` row of the same run/step_id/server/tool is not a fault."""
    if not run_id:
        return []
    rows = store._fetchall(
        conn,
        "SELECT step_id, server_key, tool_name, status, error_reason, error_code, "
        "identity_sub, started_at, finished_at, degraded FROM tool_invocations "
        "WHERE tenant_id = %s AND run_id = %s AND status IN ('failed', 'succeeded') "
        "ORDER BY finished_at NULLS LAST, step_id", (tenant_id, run_id))
    return _select_faults(rows, exclude_step=exclude_step, final_only=final_only)


def assert_no_system_fault(store: Any, conn: Any, run_id: str | None, *, tenant_id: str,
                           door: str, refuse: Callable[[str], Exception],
                           own_step: str | None = None,
                           held: Callable[[], Any] | None = None) -> None:
    """Raise ``refuse(message)`` when the run already has a system fault; count it.

    ``refuse`` builds the exception of the calling door (``McpCallActivityError`` /
    ``SpawnRefused``), so each door keeps its own non-retryable error type. Only FINAL faults
    count (``final_only``): an attempt Temporal still repeats may yet succeed.

    ``held`` builds the ``run_held_writes.HeldWrite`` of what this door keeps back (called only
    when it holds): recorded BEFORE the refusal, on its own connection, so the "Chạy lỗi" detail
    can show AMS the text that was not sent (#2352). Recording never blocks the refusal."""
    faults = system_faults(store, conn, run_id, tenant_id=tenant_id, exclude_step=own_step,
                           final_only=True)
    if not faults:
        return
    first = faults[0]
    HELD.labels(door).inc()
    logger.warning("run %s: %s held after a system fault at %s (%s)", run_id, door,
                   first.step_id, first.code or first.reason)
    if held is not None:
        from .run_held_writes import record

        record(store, tenant_id=tenant_id, run_id=run_id, held=held, kind=door)
    raise refuse(f"{HELD_CODE}: đã giữ lại {DOORS[door]} vì bước {first.step} "
                 f"({first.server}.{first.tool}) lỗi hệ thống ({first.code or first.reason}).")


def hold_write_after_fault(store: Any, conn: Any, *, tenant_id: str, run_id: str | None,
                           server_key: str, tool_name: str, compiled_effects: Any,
                           own_step: str | None, refuse: Callable[[str], Exception],
                           key: str | None = None, request: Any = None) -> None:
    """The ``mcp_call`` door: a call that WRITES (the policy the hub resolves says so, the same
    source ``ticket_poll`` uses) is held after a system fault of the run. A read passes; a tool
    the policy refuses passes here and is refused by the hub itself (nothing leaves either way).

    ``key`` = the call's idempotency key: a write that ALREADY succeeded under it (the worker died
    before the activity completed, Temporal runs it again) is not held — it reached the system
    once, ``_claim_or_reuse`` returns the stored outcome and nothing is sent (review P1-1 b).
    ``request`` = the arguments as the ledger stores them (redacted): kept as the held write."""
    from .tools.mcp_policy import McpPolicyDenied, resolve_tool_policy

    if not run_id or compiled_effects == "read":
        return
    if key and store._fetchone(
            conn, "SELECT 1 AS done FROM tool_invocations WHERE idempotency_key = %s "
                  "AND status = 'succeeded'", (key,)):
        return
    try:
        policy = resolve_tool_policy(conn, tenant_id=tenant_id, server_key=server_key,
                                     tool_name=tool_name)
    except McpPolicyDenied:
        return
    if policy.is_write:
        from .run_held_writes import held_write

        assert_no_system_fault(store, conn, run_id, tenant_id=tenant_id, door="mcp_write",
                               refuse=refuse, own_step=own_step, held=lambda: held_write(
                                   step_id=own_step, server=server_key, tool=tool_name,
                                   request_redacted=request))


__all__ = ["BUSINESS", "DOORS", "Fault", "HELD", "HELD_CODE", "NEEDS_PERSON", "SYSTEM",
           "assert_no_system_fault", "classify", "hold_write_after_fault", "retry_pending",
           "system_faults"]
