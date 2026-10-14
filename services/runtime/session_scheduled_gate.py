"""Scheduled (Autopilot) session gate — the same keyed producer, before the run row.

MR !394 package 2B (operation 3). A scheduled firing had NO liveness gate at all: it
resolved a pre-authorized service session, inserted the ``runs`` row and started the DAG,
so a dead portal login produced a run that failed deep inside a fetch/replay activity
(and, at cron cadence, produced one such failed run per firing).

This module runs the SAME gate the interactive and Mode-B trial lanes run
(``session_run_gate.evaluate_session_gate``) BEFORE ``store.create_run``, and converts a
refusal into a **non-retryable** ``ApplicationError`` typed with the canonical code
(``SESSION_EXPIRED`` / ``SESSION_NOT_READY``). Non-retryable is deliberate: a dead login
does not heal by retrying an activity, and the previous behaviour (a retry storm on an
undispatchable run) is exactly what the orphan-schedule guard above it exists to prevent.
The keyed ``session_outcomes`` rows travel as the error's first detail so the failure
record carries the same typed rows the HTTP lanes put in their problem body.

Bounded module (not inlined in ``workflow.py``) so the already-oversized workflow owner
does not grow, and so the scheduled lane cannot drift from the shared gate.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

logger = logging.getLogger("agentops.runtime.session_scheduled_gate")

# Alert suppression window — senior review 2026-07-27. The interactive lane is paced by a
# HUMAN pressing Run; this lane is paced by CRON. An unbounded mirror of the interactive
# alert turns one dead login on a 5-minute schedule into ~288 identical FPTChat messages a
# day, and a channel people mute is not an alert any more — the same reasoning that already
# excludes ``retry`` rows to avoid a browser-pool outage becoming a storm. So a given
# (workflow, session, reason) alerts at most once per window; the refusal itself is still
# raised, logged and counted on EVERY firing, so nothing becomes invisible. Per-process and
# best-effort by design (a worker restart may re-alert once); the cap keeps it bounded.
_ALERT_SUPPRESSION_SECONDS = 3600.0
_ALERT_TRACKING_CAP = 512
_alerted_at: dict[tuple[str, str, str], float] = {}


def _outside_suppression_window(fingerprint: tuple[str, str, str], *, now: float) -> bool:
    last = _alerted_at.get(fingerprint)
    return last is None or (now - last) >= _ALERT_SUPPRESSION_SECONDS


def _remember_alerts(fingerprints: list[tuple[str, str, str]], *, now: float) -> None:
    """Stamp dispatched alerts. Called only AFTER a successful send, so a failed alert
    retries on the next firing instead of being suppressed for a whole window."""
    for fingerprint in fingerprints:
        _alerted_at[fingerprint] = now
    overflow = len(_alerted_at) - _ALERT_TRACKING_CAP
    if overflow > 0:
        for fingerprint, _ in sorted(_alerted_at.items(), key=lambda kv: kv[1])[:overflow]:
            _alerted_at.pop(fingerprint, None)


def _alert_label(definition: Any, workflow_def_id: str) -> str:
    """Human workflow name for the alert, falling back to the definition id.

    The interactive lane passes ``workflows.name``; this activity only loads
    ``definition_json``, which carries the same human name for wizard-built workflows (the
    ones that actually get schedules). Without this the owner received an alert naming
    ``wf_951b733d8617`` instead of the workflow they recognise.
    """
    if isinstance(definition, dict):
        name = str(definition.get("name") or "").strip()
        if name:
            return name
    return workflow_def_id


async def assert_scheduled_sessions_live(
    store: Any,
    definition: Any,
    run_inputs: dict,
    *,
    tenant_id: str,
    workflow_def_id: str,
    extra_keys: Any = (),
    vault: Any = None,
) -> None:
    """Refuse a scheduled firing whose required login sessions are dead/unverifiable.

    ``extra_keys`` carries the resolved tenant-level service-session keys (they are not
    referenced as ``*_session_key`` inputs, so the structural derivation cannot see them).
    Raises ``ApplicationError(non_retryable=True)`` — the caller must not have created the
    run row yet.
    """
    from temporalio.exceptions import ApplicationError

    from .session_run_gate import GateLane, evaluate_session_gate, required_session_keys

    keys = required_session_keys(store, run_inputs, definition, tenant_id=tenant_id)
    keys |= {k for k in (extra_keys or ()) if k}
    if not keys:
        return
    if vault is None:
        from .session_vault import SessionVault

        vault = SessionVault()
    verdict = await evaluate_session_gate(
        vault, keys, tenant_id=tenant_id, lane=GateLane.SCHEDULED
    )
    if not verdict.blocked:
        return
    summary = ", ".join(
        f"{row.session_key}={row.status.value}/{row.reason.value}" for row in verdict.blocking
    )
    logger.warning(
        "scheduled firing of %s refused before the run row (%s): %s",
        workflow_def_id, verdict.code, summary,
    )
    # Owner alert — 2026-07-27 audit finding. This lane refuses BEFORE ``store.create_run``,
    # so there is no run row for anyone to notice: before this gate existed a dead login
    # produced a visible failed run, and afterwards autopilot went silent. Only
    # OWNER-ACTIONABLE rows are alerted (a ``retry`` row is infra degradation the owner
    # cannot fix, and would turn a browser-pool outage into an alert storm), each row alerts
    # at most once per suppression window because this lane fires on CRON, and the alert is
    # best-effort so it can never mask the refusal.
    from .session_gate import resolve_and_alert_dead_sessions
    from .session_run_outcome import RecommendedAction

    now = time.monotonic()
    owner_rows = [
        row for row in verdict.blocking
        if row.recommended_action is not RecommendedAction.RETRY
    ]
    fingerprints = {
        row.session_key: (workflow_def_id, row.session_key, row.reason.value)
        for row in owner_rows
    }
    fresh_rows = [
        row for row in owner_rows
        if _outside_suppression_window(fingerprints[row.session_key], now=now)
    ]
    if fresh_rows:
        try:
            # TD-0124: resolve owners (blocking vault read) + alert INSIDE the thread
            # via the shared helper — the sync ``session_owner`` read no longer runs on
            # the event loop (it used to, in the list-comprehension building the arg).
            await asyncio.to_thread(
                resolve_and_alert_dead_sessions,
                vault, fresh_rows, tenant_id=tenant_id,
                workflow_name=_alert_label(definition, workflow_def_id),
            )
            _remember_alerts([fingerprints[row.session_key] for row in fresh_rows], now=now)
        except Exception as exc:  # noqa: BLE001 - the refusal below is what matters
            logger.warning("scheduled-lane owner alert failed: %s", exc)
    raise ApplicationError(
        f"{verdict.code}: scheduled run of {workflow_def_id} refused — {summary}",
        verdict.payload(),
        type=verdict.code,
        non_retryable=True,
    )


__all__ = ["assert_scheduled_sessions_live"]
