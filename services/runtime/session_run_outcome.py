"""``RunSessionOutcome`` — one blocking session row of a run rejection.

Harness component: **Validation** (+ **Governance** for the remediation routing).

A run/trial/schedule refusal must tell the caller three things per session, and never
more than one of them per row:

* WHAT the harness observed — the six required :class:`ProbeOutcome` fields (inherited
  verbatim, so producer and consumer read the same closed enums);
* WHAT the user should do — ``recommended_action``, derived from ``reason`` through the
  ONE table below (a producer cannot pick a different action for the same reason);
* WHETHER the server already holds a repair descriptor — ``remediation_id``, which is
  non-null ONLY for a remediable action (``rebind``/``relogin``) that has a complete
  server-side snapshot. Every non-remediable reason carries ``null``: an infra-degraded
  or unconfigurable session has nothing to "apply".

``RunSessionOutcome`` deliberately subclasses :class:`ProbeOutcome`, so it inherits the
frozen/extra-forbid config AND the status↔reason↔evidence coherence validator: a row of
a rejection can never carry a triple the producer could not have observed.

An ``alive`` outcome is NOT a valid row — an alive session is not part of a refusal, and
``ProbeReason.VERIFIED`` deliberately has no action mapping.
"""
from __future__ import annotations

from enum import StrEnum

from pydantic import model_validator

from .session_probe_types import ProbeOutcome, ProbeReason, ProbeStatus


class RecommendedAction(StrEnum):
    """Closed action set the UI/CTA may route on."""

    REBIND = "rebind"
    RELOGIN = "relogin"
    RETRY = "retry"
    CONFIGURE = "configure"


# reason → the ONE action. Exhaustive over every BLOCKING reason (VERIFIED is excluded
# on purpose: an alive session is never a rejection row). The assertion below fails the
# import if a new blocking reason is added without an action, so the mapping can never
# silently fall back to a default.
_ACTION_BY_REASON: dict[ProbeReason, RecommendedAction] = {
    # A revoked session's credential is gone for good — the owner must bind a NEW
    # session to the same owners (rebind), not merely log in again.
    ProbeReason.REVOKED: RecommendedAction.REBIND,
    # Positive death with the same session identity still usable → re-login.
    ProbeReason.EXPIRED: RecommendedAction.RELOGIN,
    ProbeReason.AUTH_REQUIRED: RecommendedAction.RELOGIN,
    # Infra/timing degradation: nothing about the session is known to be wrong.
    ProbeReason.TIMEOUT: RecommendedAction.RETRY,
    ProbeReason.PROBE_UNAVAILABLE: RecommendedAction.RETRY,
    ProbeReason.NAVIGATION_ERROR: RecommendedAction.RETRY,
    ProbeReason.SETTLE_CAP_EXHAUSTED: RecommendedAction.RETRY,
    # The harness cannot verify this session until configuration/capture is fixed.
    ProbeReason.INVALID_POLICY: RecommendedAction.CONFIGURE,
    ProbeReason.UNPROBEABLE: RecommendedAction.CONFIGURE,
    # Differential fallback: target is not auth-gated, so URL/redirect signal cannot
    # distinguish alive from dead. Deterministic (retry won't help) → the user must
    # fix the probe target/policy so it becomes verifiable.
    ProbeReason.NOT_AUTH_GATED: RecommendedAction.CONFIGURE,
}
assert set(_ACTION_BY_REASON) | {ProbeReason.VERIFIED} == set(ProbeReason), (
    "every blocking ProbeReason needs exactly one recommended action"
)

# Only these two actions can carry a server-side repair descriptor.
REMEDIABLE_ACTIONS: frozenset[RecommendedAction] = frozenset(
    {RecommendedAction.REBIND, RecommendedAction.RELOGIN}
)


def action_for_reason(reason: ProbeReason) -> RecommendedAction:
    """The single mapping reason → action. Raises for ``VERIFIED`` (not a rejection)."""
    try:
        return _ACTION_BY_REASON[reason]
    except KeyError:  # pragma: no cover - guarded by the exhaustiveness assertion
        raise ValueError(f"{reason} is not a run-blocking reason") from None


class RunSessionOutcome(ProbeOutcome):
    """One blocking session row of a run rejection: ``ProbeOutcome`` + routing."""

    remediation_id: str | None = None
    recommended_action: RecommendedAction

    @model_validator(mode="after")
    def _routing_is_coherent(self) -> RunSessionOutcome:
        if self.status is ProbeStatus.ALIVE:
            raise ValueError("an alive outcome is never a run-rejection row")
        expected = action_for_reason(self.reason)
        if self.recommended_action is not expected:
            raise ValueError(
                f"reason {self.reason} requires action {expected}, "
                f"got {self.recommended_action}"
            )
        if self.remediation_id is not None:
            if self.recommended_action not in REMEDIABLE_ACTIONS:
                raise ValueError(
                    f"action {self.recommended_action} cannot carry a remediation_id"
                )
            if not self.remediation_id.strip():
                raise ValueError("remediation_id must be a non-blank string or null")
        return self


def run_session_outcome(
    outcome: ProbeOutcome, *, remediation_id: str | None = None
) -> RunSessionOutcome:
    """Build the rejection row for a blocking :class:`ProbeOutcome`.

    ``recommended_action`` is derived (never passed in). ``remediation_id`` is dropped to
    ``None`` for a non-remediable action so a caller cannot attach a descriptor to a
    retry/configure row.
    """
    action = action_for_reason(outcome.reason)
    return RunSessionOutcome(
        **outcome.model_dump(),
        remediation_id=remediation_id if action in REMEDIABLE_ACTIONS else None,
        recommended_action=action,
    )


__all__ = [
    "REMEDIABLE_ACTIONS",
    "RecommendedAction",
    "RunSessionOutcome",
    "action_for_reason",
    "run_session_outcome",
]
