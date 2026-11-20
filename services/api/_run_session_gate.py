"""Run/trial session gate at the HTTP boundary — the frozen 409 refusal envelope.

Split out of ``_run_start_service`` (MR !394 package 2B, operation 3) so the semantic
change lands in a bounded module and the run-start service stays inside its LOC budget.

One shape for every lane (``POST /runs``, the Mode-B trial, and — through
``session_run_gate`` — the scheduled activity):

* HTTP **409** ``application/problem+json`` (produced by the canonical handler in
  ``error_handlers``), with **no** ``{ok,data}`` wrapper;
* the canonical ProblemDetails members stay top-level (``type`` · ``title`` · ``status``
  · ``detail`` · ``instance`` · ``code`` · ``category`` · ``location`` · ``context`` ·
  ``resolution`` · ``retryable`` · ``trace_id`` · ``errors``);
* plus the REQUIRED top-level extension ``session_outcomes`` — an array of
  ``RunSessionOutcome`` (``ProbeOutcome`` + ``remediation_id`` + ``recommended_action``),
  one row per blocking session, ordered by session key;
* ``code`` is ``SESSION_EXPIRED`` when ANY required row is positively dead (a mixed
  dead+unknown set included) and ``SESSION_NOT_READY`` when every blocking row is merely
  unverifiable.

The refusal is raised BEFORE the caller creates a run row, starts a Temporal workflow or
dispatches an in-process DAG: ``routes_runs.start_run`` awaits this gate while ``run_id``
does not exist yet, and the trial route awaits it before ``run_real_trial``.
"""
from __future__ import annotations

import asyncio
import logging

from .errors import AppException, workflow_problem
from ..runtime.session_run_gate import SESSION_EXPIRED, SESSION_NOT_READY

logger = logging.getLogger("agentos.api.routes_runs")

# vi/en refusal copy per code. The SESSION_EXPIRED wording is the one the run gate has
# always emitted (unchanged for the FE); SESSION_NOT_READY is its unknown-only sibling.
_COPY: dict[str, dict[str, str]] = {
    SESSION_EXPIRED: {
        "detail": "Một hoặc nhiều phiên đăng nhập chưa sẵn sàng cho lượt chạy này.",
        "detail_en": "One or more login sessions are not ready for this run.",
        "resolution": "Xem danh sách phiên bên dưới để xử lý từng phiên theo lý do cụ thể.",
        "resolution_en": (
            "Review the session list below and resolve each one "
            "according to its specific reason."
        ),
    },
    SESSION_NOT_READY: {
        "detail": (
            "Chưa xác minh được một hoặc nhiều phiên đăng nhập cho lượt chạy này."
        ),
        "detail_en": (
            "One or more login sessions could not be verified for this run."
        ),
        "resolution": (
            "Xem danh sách phiên bên dưới: thử lại sau ít phút, hoặc kiểm tra cấu hình "
            "cổng nếu phiên chưa thể kiểm tra được."
        ),
        "resolution_en": (
            "Review the session list below: retry in a few minutes, or check the portal "
            "configuration for sessions that cannot be probed."
        ),
    },
}
assert set(_COPY) == {SESSION_EXPIRED, SESSION_NOT_READY}, (
    "every refusal code the gate can emit needs user-safe copy"
)


def session_gate_problem(verdict, *, resource_id: str, scope: str = "run") -> AppException:
    """Canonical refusal for a blocked :class:`SessionGateVerdict`.

    Caller must have checked ``verdict.blocked``; the required ``session_outcomes``
    extension is always non-empty for a refusal.
    """
    if not verdict.blocked or verdict.code is None:  # pragma: no cover - caller contract
        raise ValueError("session_gate_problem called for a passing verdict")
    copy = _COPY[verdict.code]
    return workflow_problem(
        verdict.code,
        detail=copy["detail"],
        detail_en=copy["detail_en"],
        resolution=copy["resolution"],
        resolution_en=copy["resolution_en"],
        scope=scope, phase="start",
        phase_label="Khởi chạy", phase_label_en="Run start",
        step_name="Kiểm tra phiên", step_name_en="Session check",
        step_task="Xác minh phiên đăng nhập cổng còn hiệu lực.",
        step_task_en="Verify the portal login sessions are still valid.",
        resource_id=resource_id,
        extensions={"session_outcomes": verdict.payload()},
    )


async def evaluate_run_session_gate(vault, keys, *, tenant_id: str, lane):
    """Probe ``keys`` through the ONE keyed producer and return the verdict."""
    from ..runtime.session_run_gate import evaluate_session_gate

    return await evaluate_session_gate(vault, keys, tenant_id=tenant_id, lane=lane)


async def assert_sessions_live(
    vault,
    store,
    inputs: dict,
    defn,
    *,
    tenant_id: str,
    workflow_id: str,
    workflow_name: str,
    initiator: str | None = None,
) -> None:
    """Interactive (``POST /runs``) session gate — refuse a doomed run before dispatch.

    Stage 3H: tenant (resolved fail-closed by the caller) is the hard isolation boundary
    for the session preflight/binding too — chain-scoped rows written by
    ``/sessions/start`` must match this scope.

    Package 2B: the metadata "dead list" plus fail-open portal probe are replaced by the
    ONE keyed typed producer, so ``unknown`` (pool outage, navigation error, settle cap,
    invalid policy, nothing captured) now BLOCKS with an actionable reason instead of
    dispatching a run onto an unverified session.

    HR-07b R-5: a portal read as the runner adds ``initiator``'s OWN session of it to the
    probed keys; none ⇒ 409 ``SESSION_REQUIRED`` naming the portal, before any probe.
    """
    from ..runtime.session_gate import resolve_and_alert_dead_sessions
    from ..runtime.session_run_gate import GateLane, required_session_keys
    from ..runtime.session_run_outcome import RecommendedAction
    from ._run_portal_sessions import portal_gate_keys

    keys = required_session_keys(store, inputs, defn, tenant_id=tenant_id)
    keys |= portal_gate_keys(store, defn, inputs, tenant_id=tenant_id, initiator=initiator,
                             workflow_id=workflow_id)
    if not keys:
        return
    verdict = await evaluate_run_session_gate(
        vault, keys, tenant_id=tenant_id, lane=GateLane.INTERACTIVE
    )
    if not verdict.blocked:
        return
    # Owner alert (R-09): tell the session owner which login to fix, in the historical
    # reason vocabulary. Only OWNER-ACTIONABLE rows are alerted — a ``retry`` row is
    # infra degradation (pool/navigation/timeout/cap), which the owner cannot fix and
    # which would turn a browser-pool outage into an FPTChat storm; it is still refused,
    # logged and counted (``agentos_session_gate_decisions_total``) for the operator.
    # Best-effort — a failed alert must never mask the refusal.
    owner_rows = [
        row for row in verdict.blocking
        if row.recommended_action is not RecommendedAction.RETRY
    ]
    if owner_rows:
        # TD-0124: the whole resolve-owner (blocking vault read) + alert runs INSIDE
        # the thread — the sync ``session_owner`` read no longer executes on the event
        # loop (it used to, inside the list-comprehension that built the to_thread arg).
        await asyncio.to_thread(
            resolve_and_alert_dead_sessions,
            vault, owner_rows, tenant_id=tenant_id, workflow_name=workflow_name,
        )
    raise session_gate_problem(verdict, resource_id=workflow_id)


__all__ = [
    "assert_sessions_live",
    "evaluate_run_session_gate",
    "session_gate_problem",
]
