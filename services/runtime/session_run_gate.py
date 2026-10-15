"""The ONE session gate every dispatch lane runs before it commits work.

Harness component: **Validation** (verify) + **Governance** (route the repair).

Before MR !394 package 2B each lane had its own rule: the interactive run gate ran a
metadata "dead list" and then a fail-open portal probe (so ``unknown`` dispatched), the
scheduled lane ran no liveness check at all, and the trial lane silently degraded a dead
session to a "simulated" worker. This module removes the choice: every lane resolves the
SAME keyed producer (``session_outcome.probe_session_outcomes``) and refuses on the SAME
rule — ``dead`` AND ``unknown`` block, because absence of proof is never proof of life.

The verdict it returns is transport-free on purpose (no HTTP, no Temporal), so:

* ``services.api._run_session_gate``  turns it into the canonical 409 problem+json;
* ``services.runtime.workflow``       turns it into a non-retryable activity failure;
* ``services.api._teams_trial_session_gate`` reuses the same 409 for a Mode-B trial.

Ordering guarantee: a lane MUST call :func:`evaluate_session_gate` (and act on
``verdict.blocked``) BEFORE creating a run row, starting a Temporal workflow or
dispatching an in-process DAG. The gate itself performs no mutation other than the
probe's own dead→``expired`` status convergence.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .session_probe_metrics import record_gate
from .session_probe_types import ProbeOutcome, ProbeStatus
from .session_remediation_ref import pending_remediation_id
from .session_run_outcome import RunSessionOutcome, action_for_reason, run_session_outcome

logger = logging.getLogger("agentos.runtime.session_run_gate")

#: Canonical refusal codes. ``SESSION_EXPIRED`` whenever ANY required row is positively
#: dead (including a mixed dead+unknown set); ``SESSION_NOT_READY`` when every blocking
#: row is merely unverifiable.
SESSION_EXPIRED = "SESSION_EXPIRED"
SESSION_NOT_READY = "SESSION_NOT_READY"


class GateLane(StrEnum):
    """Which dispatch lane asked. Observability + log correlation only — the rule is
    identical for every lane."""

    INTERACTIVE = "interactive"
    SCHEDULED = "scheduled"
    TRIAL = "trial"
    WORKER = "worker"


@dataclass(frozen=True)
class SessionGateVerdict:
    """Result of one gate evaluation.

    ``outcomes`` holds EVERY probed key (alive included) for audit/trace; ``blocking``
    holds one typed row per non-alive key, ordered by session key so the rejection body
    is deterministic. ``code`` is ``None`` exactly when nothing blocks.
    """

    lane: GateLane
    outcomes: dict[str, ProbeOutcome]
    blocking: tuple[RunSessionOutcome, ...]
    code: str | None

    @property
    def blocked(self) -> bool:
        return bool(self.blocking)

    def payload(self) -> list[dict[str, Any]]:
        """The wire value of the required ``session_outcomes`` extension."""
        return [row.model_dump(mode="json") for row in self.blocking]


def required_session_keys(
    store: Any, inputs: dict | None, defn: Any, *, tenant_id: str | None
) -> set[str]:
    """Every login session a submission needs — the ONE derivation all lanes share.

    Union of (a) the keys referenced by the submitted inputs/definition and (b) the
    keys a recording-replay step binds on its recording (those never appear as a
    ``*_session_key`` input, so a lane that only scanned inputs would skip them).
    """
    from .session_binding_resolver import collect_recording_session_keys
    from .session_requirements import collect_session_keys

    keys = set(collect_session_keys(inputs or {}, defn))
    keys |= set(collect_recording_session_keys(defn, store, tenant_id))
    return {k for k in keys if k}


def build_blocking_rows(
    outcomes: dict[str, ProbeOutcome], *, tenant_id: str | None
) -> tuple[RunSessionOutcome, ...]:
    """Typed rejection rows for every non-alive outcome, ordered by session key.

    The remediation descriptor is resolved through the ONE seam
    (``session_remediation_ref.pending_remediation_id``) — operation 4 of package 2B
    fills it from ``session_remediations``; until then every row carries ``null``.
    """
    rows: list[RunSessionOutcome] = []
    for key in sorted(outcomes):
        outcome = outcomes[key]
        if not outcome.blocks_run:
            continue
        action = action_for_reason(outcome.reason)
        rows.append(
            run_session_outcome(
                outcome,
                remediation_id=pending_remediation_id(
                    tenant_id=tenant_id, session_key=key, action=action
                ),
            )
        )
    return tuple(rows)


def gate_code(rows: tuple[RunSessionOutcome, ...]) -> str | None:
    """``SESSION_EXPIRED`` if any row is positively dead (mixed dead+unknown included),
    ``SESSION_NOT_READY`` when every row is unknown, ``None`` when nothing blocks."""
    if not rows:
        return None
    if any(row.status is ProbeStatus.DEAD for row in rows):
        return SESSION_EXPIRED
    return SESSION_NOT_READY


def _operator_remedy(infra_rows: list) -> str:
    """The remedy line for an INFRASTRUCTURE refusal, keyed to what actually failed.

    All four RETRY reasons used to print "check the browser pool and network path". That
    is right for three of them and actively misleading for the fourth: a
    ``SETTLE_CAP_EXHAUSTED`` probe means the pool WORKED — a context was acquired, the
    page navigated, and it settled on a page that is neither login-shaped nor matched by
    the success pattern. Measured 2026-07-28 on CI, that message sent the operator to
    inspect a perfectly healthy browser pool while the real fault was a portal_catalog
    pattern that could never match an authenticated URL. Pointing at the wrong subsystem
    costs more than printing nothing, so the reason now picks its own remedy.
    """
    from .session_probe_types import ProbeReason

    reasons = {row.reason for row in infra_rows}
    if reasons == {ProbeReason.SETTLE_CAP_EXHAUSTED}:
        return (
            "the browser pool is NOT implicated (the page loaded and settled) — the probe "
            "could not classify the settled page. See the preceding 'could not classify' "
            "warning for the final URL, then curate portal_catalog so success_pattern "
            "matches it"
        )
    if ProbeReason.SETTLE_CAP_EXHAUSTED in reasons:
        return (
            "mixed causes — check the browser pool and network path for the "
            "pool/navigation/timeout rows, and portal_catalog's success_pattern for the "
            "settle-cap rows (see the preceding 'could not classify' warning)"
        )
    return "check the browser pool and network path"


async def evaluate_session_gate(
    vault: Any,
    keys: Any,
    *,
    tenant_id: str | None,
    lane: GateLane,
    browser: Any = None,
) -> SessionGateVerdict:
    """Probe every key through the one keyed producer and classify the refusal.

    An empty key set is a PASS with no probe (a generic workflow needs no login), never
    an implicit block.
    """
    unique = sorted({k for k in (keys or []) if k})
    if not unique:
        return SessionGateVerdict(lane=lane, outcomes={}, blocking=(), code=None)
    from .session_reconcile import probe_outcomes

    outcomes = await probe_outcomes(vault, unique, tenant_id=tenant_id, browser=browser)
    rows = build_blocking_rows(outcomes, tenant_id=tenant_id)
    code = gate_code(rows)
    record_gate(lane.value, code or "pass")
    if code is not None:
        logger.warning(
            "%s dispatch refused (%s): %s",
            lane.value, code,
            ", ".join(
                f"{r.session_key}={r.status.value}/{r.reason.value}→{r.recommended_action.value}"
                for r in rows
            ),
        )
        # TD-0131: separate "the platform cannot verify sessions" from "this session needs
        # its owner". Fail-closed is UNCHANGED — an unverifiable session still blocks — but
        # an infrastructure cause (pool acquisition, navigation, settle cap, probe
        # unavailable) is an OPERATOR event: the owner has nothing to fix and is deliberately
        # not alerted, so without this signal a browser-pool outage refuses every
        # session-bound run while looking, from the outside, like ordinary user error.
        from .session_probe_metrics import record_infra_refusal
        from .session_run_outcome import RecommendedAction

        infra_rows = [r for r in rows if r.recommended_action is RecommendedAction.RETRY]
        if infra_rows:
            for row in infra_rows:
                record_infra_refusal(lane.value, row.reason.value)
            logger.error(
                "%s dispatch refused by INFRASTRUCTURE, not by the session owner (%s): %s — "
                "the owner cannot fix this; %s",
                lane.value,
                code,
                ", ".join(f"{r.session_key}={r.reason.value}" for r in infra_rows),
                _operator_remedy(infra_rows),
            )
    return SessionGateVerdict(lane=lane, outcomes=outcomes, blocking=rows, code=code)


__all__ = [
    "SESSION_EXPIRED",
    "SESSION_NOT_READY",
    "GateLane",
    "SessionGateVerdict",
    "build_blocking_rows",
    "evaluate_session_gate",
    "gate_code",
    "required_session_keys",
]
