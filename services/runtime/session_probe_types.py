"""``ProbeOutcome`` — the ONE typed record every session-liveness producer returns.

Harness component: **Validation**. Before this record the platform had two producers
with two lossy shapes — a bare ``bool`` (``probe_session_alive``) and a "dead list"
(``check_liveness`` / ``probe_liveness``) — so *absence of evidence* was
indistinguishable from *evidence of life*: an unknown/degraded probe read as alive and
a run dispatched into a portal that was already logged out.

The record closes that hole:

* **six required, non-null fields** — ``session_key``, ``status``, ``reason``,
  ``checked_at``, ``target_source``, ``evidence_kind``;
* **closed enums** for the four classification fields, so a consumer can exhaustively
  switch and a new value can never leak through untyped;
* **closed ``none`` sentinels** (``TargetSource.NONE`` / ``EvidenceKind.NONE``) instead
  of ``null``/``""`` — "no target was resolved" is a *value*, not a missing field;
* a **status↔reason↔evidence coherence validator** — an incoherent triple raises at
  construction instead of travelling to a gate that would misread it (fail-loud, never
  silent-wrong).

``status`` is deliberately three-valued. ``unknown`` means "the harness could not
prove either way" and MUST block a run just like ``dead`` (a different remediation:
retry/configure rather than relogin/rebind); it must never be collapsed to alive.
"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from services.time_utils import utc_now_iso as iso_now


class ProbeStatus(StrEnum):
    """Closed verdict set. ``unknown`` blocks like ``dead`` — it is never "alive"."""

    ALIVE = "alive"
    DEAD = "dead"
    UNKNOWN = "unknown"


class ProbeReason(StrEnum):
    """Closed reason set — why the verdict is what it is."""

    VERIFIED = "VERIFIED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    TIMEOUT = "TIMEOUT"
    PROBE_UNAVAILABLE = "PROBE_UNAVAILABLE"
    NAVIGATION_ERROR = "NAVIGATION_ERROR"
    SETTLE_CAP_EXHAUSTED = "SETTLE_CAP_EXHAUSTED"
    INVALID_POLICY = "INVALID_POLICY"
    UNPROBEABLE = "UNPROBEABLE"
    NOT_AUTH_GATED = "NOT_AUTH_GATED"


class TargetSource(StrEnum):
    """Where the probe target came from — persisted by the creation lane, never
    inferred at probe time. ``NONE`` is the closed sentinel for "no server-resolved
    target identity exists" (legacy row / nothing to probe)."""

    CATALOG = "catalog"
    EXPLICIT = "explicit"
    CAPTURED = "captured"
    NONE = "none"


class EvidenceKind(StrEnum):
    """What the verdict is grounded in. ``NONE`` is the closed sentinel for "no
    evidence was obtained" (cap exhausted, invalid policy, nothing probeable)."""

    SUCCESS_PATTERN = "success_pattern"
    METADATA = "metadata"
    AUTH_URL = "auth_url"
    AUTH_DOM = "auth_dom"
    INFRA = "infra"
    AUTH_DELTA = "auth_delta"
    NONE = "none"


# reason → (status it must carry, evidence kinds it may carry). This table is the
# coherence contract: a producer cannot emit "alive because TIMEOUT" or "dead with no
# evidence". Keep it exhaustive over ``ProbeReason`` — the module-level assertion below
# fails the import if a new reason is added without a rule.
_REASON_RULES: dict[ProbeReason, tuple[ProbeStatus, frozenset[EvidenceKind]]] = {
    ProbeReason.VERIFIED: (
        ProbeStatus.ALIVE,
        frozenset({EvidenceKind.SUCCESS_PATTERN, EvidenceKind.AUTH_DELTA}),
    ),
    ProbeReason.REVOKED: (ProbeStatus.DEAD, frozenset({EvidenceKind.METADATA})),
    ProbeReason.EXPIRED: (ProbeStatus.DEAD, frozenset({EvidenceKind.METADATA})),
    ProbeReason.AUTH_REQUIRED: (
        ProbeStatus.DEAD,
        frozenset({EvidenceKind.AUTH_URL, EvidenceKind.AUTH_DOM}),
    ),
    ProbeReason.TIMEOUT: (ProbeStatus.UNKNOWN, frozenset({EvidenceKind.INFRA})),
    ProbeReason.PROBE_UNAVAILABLE: (ProbeStatus.UNKNOWN, frozenset({EvidenceKind.INFRA})),
    ProbeReason.NAVIGATION_ERROR: (ProbeStatus.UNKNOWN, frozenset({EvidenceKind.INFRA})),
    ProbeReason.SETTLE_CAP_EXHAUSTED: (ProbeStatus.UNKNOWN, frozenset({EvidenceKind.NONE})),
    ProbeReason.INVALID_POLICY: (ProbeStatus.UNKNOWN, frozenset({EvidenceKind.NONE})),
    ProbeReason.UNPROBEABLE: (
        ProbeStatus.UNKNOWN,
        frozenset({EvidenceKind.NONE, EvidenceKind.METADATA}),
    ),
    # Differential fallback: the target is not auth-gated (anonymous open was NOT
    # bounced to login), so URL/redirect signal alone cannot distinguish alive from
    # dead. Resolvable-unknown, never a silent alive (R-10).
    ProbeReason.NOT_AUTH_GATED: (ProbeStatus.UNKNOWN, frozenset({EvidenceKind.NONE})),
}
assert set(_REASON_RULES) == set(ProbeReason), "every ProbeReason needs a coherence rule"


class ProbeOutcome(BaseModel):
    """One session's liveness verdict. Immutable; extra keys rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    session_key: str
    status: ProbeStatus
    reason: ProbeReason
    checked_at: str
    target_source: TargetSource
    evidence_kind: EvidenceKind

    @field_validator("session_key", "checked_at")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("must be a non-blank string")
        return value

    @field_validator("checked_at")
    @classmethod
    def _iso_utc(cls, value: str) -> str:
        """``checked_at`` must be a parseable, timezone-aware instant — an unparseable
        or naive timestamp is a silent-wrong audit trail."""
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError("checked_at must carry a UTC offset")
        return value

    @model_validator(mode="after")
    def _coherent(self) -> ProbeOutcome:
        want_status, allowed_evidence = _REASON_RULES[self.reason]
        if self.status is not want_status:
            raise ValueError(
                f"reason {self.reason} requires status {want_status}, got {self.status}"
            )
        if self.evidence_kind not in allowed_evidence:
            raise ValueError(
                f"reason {self.reason} cannot be evidenced by {self.evidence_kind}"
            )
        return self

    @property
    def is_alive(self) -> bool:
        return self.status is ProbeStatus.ALIVE

    @property
    def blocks_run(self) -> bool:
        """``dead`` AND ``unknown`` block — absence of proof is never proof of life."""
        return self.status is not ProbeStatus.ALIVE


def make_outcome(
    session_key: str,
    *,
    reason: ProbeReason,
    target_source: TargetSource,
    evidence_kind: EvidenceKind,
    checked_at: str | None = None,
) -> ProbeOutcome:
    """Build a coherent :class:`ProbeOutcome`; ``status`` is derived from ``reason``
    through the one coherence table, so a producer can never mismatch the two."""
    status, _ = _REASON_RULES[reason]
    return ProbeOutcome(
        session_key=session_key,
        status=status,
        reason=reason,
        checked_at=checked_at or iso_now(),
        target_source=target_source,
        evidence_kind=evidence_kind,
    )


__all__ = [
    "EvidenceKind",
    "ProbeOutcome",
    "ProbeReason",
    "ProbeStatus",
    "TargetSource",
    "iso_now",
    "make_outcome",
]
