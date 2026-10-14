"""Approval-governance policy thresholds — read/write helpers (platform-level).

The admin "Approval governance" page edits three numeric approval thresholds:

  * ``auto_approve_below``    — requests below this amount auto-approve (no human).
  * ``escalation_threshold``  — at/above this amount the approval escalates.
  * ``max_approvers``         — max number of approvers an approval may require.

SOURCE OF TRUTH (investigated 2026-06-08): the runtime executor
(``executor_governance.py``) does NOT today read any numeric ``auto_approve``/
``escalation``/``max_approver`` threshold — it gates on ``step.guard`` /
``approver_role`` instead. There was therefore no existing runtime-tunable
config to wire into. Rather than invent a brand-new table, this module reuses the
established generic key-value store (``tenant_config``) — the same store the
admin feature-flags and ROI assumptions already use — so the thresholds live in
the one config SoT and benefit from its cache + invalidation for free.

PLATFORM-LEVEL (global): the FE sends no tenant for these thresholds, so they are
stored under a single sentinel tenant id (:data:`PLATFORM_TENANT`). Per-tenant
override is a deliberate FUTURE extension: change the readers/writers below to
take a real ``tenant_id`` and fall back to the platform row when absent. The
sentinel keeps that migration additive (the platform row stays the global
default).

FAIL-SAFE: a missing/empty row yields the in-code defaults
(:data:`DEFAULT_POLICY`) so governance always has effective values, and a store
fault on read degrades to those defaults (it never raises).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from .tenant_config_store import get_value, set_value

logger = logging.getLogger("agentops.runtime.governance_policy_store")

# Sentinel tenant id for the single platform-level policy row. Not a real tenant
# (the FE sends none); a future per-tenant extension layers real slugs on top and
# falls back to this row.
PLATFORM_TENANT = "__platform__"

# tenant_config keys (namespaced so they never collide with flags / assumptions).
_KEY_AUTO_APPROVE_BELOW = "governance.auto_approve_below"
_KEY_ESCALATION_THRESHOLD = "governance.escalation_threshold"
_KEY_MAX_APPROVERS = "governance.max_approvers"

# Fail-safe code defaults. Conservative: nothing auto-approves (threshold 0),
# everything escalates at any positive amount, and approvals cap at a single
# approver. An admin widens these deliberately via the UI.
DEFAULT_POLICY: dict[str, float] = {
    "auto_approve_below": 0.0,
    "escalation_threshold": 0.0,
    "max_approvers": 1,
}


def _read_number(store: Any, key: str, default: float) -> float:
    """Read one numeric threshold from ``tenant_config``; fall back to ``default``.

    ``get_value`` already tolerates a missing table / cache fault (returns
    ``None``); a stored value that fails to parse (corrupt row) also degrades to
    the default rather than raising — governance must always have effective
    numbers (fail-safe)."""
    raw = get_value(store, PLATFORM_TENANT, key)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        logger.warning("governance_policy: unparseable %s=%r → default %s",
                       key, raw, default)
        return default


def get_policy(store: Any) -> dict[str, float]:
    """Return the EFFECTIVE platform governance policy (stored value or default).

    ``max_approvers`` is returned as an ``int`` (it is a count); the two amounts
    are returned as ``float`` (they are monetary thresholds)."""
    return {
        "auto_approve_below": _read_number(
            store, _KEY_AUTO_APPROVE_BELOW, DEFAULT_POLICY["auto_approve_below"]),
        "escalation_threshold": _read_number(
            store, _KEY_ESCALATION_THRESHOLD, DEFAULT_POLICY["escalation_threshold"]),
        "max_approvers": int(_read_number(
            store, _KEY_MAX_APPROVERS, DEFAULT_POLICY["max_approvers"])),
    }


def set_policy(store: Any, *, auto_approve_below: float,
               escalation_threshold: float, max_approvers: int) -> None:
    """Upsert the platform governance policy (idempotent, parameterised).

    Caller (the route) owns validation; values are persisted as TEXT via the
    shared ``tenant_config`` upsert and parsed back on read."""
    set_value(store, PLATFORM_TENANT, _KEY_AUTO_APPROVE_BELOW, auto_approve_below)
    set_value(store, PLATFORM_TENANT, _KEY_ESCALATION_THRESHOLD, escalation_threshold)
    set_value(store, PLATFORM_TENANT, _KEY_MAX_APPROVERS, int(max_approvers))


@dataclass(frozen=True)
class ApprovalPolicyEffect:
    """The decision the governance policy produces for one approval request.

    * ``auto_approve``       — skip the human and approve immediately (system).
    * ``escalate``           — flag the approval as escalated (still needs human).
    * ``required_approvers`` — number of DISTINCT approvers needed for quorum.
    * ``reason``             — short machine-readable tag for audit/UI.

    Invariant (enforced in :func:`evaluate`): ``auto_approve`` and ``escalate``
    are never both true — escalate always wins (a high amount must never silently
    auto-approve)."""

    auto_approve: bool
    escalate: bool
    required_approvers: int
    reason: str


# Conservative effect used whenever the policy cannot be read or computed: never
# auto-approve, never escalate, require exactly one normal human approval. This is
# the fail-safe contract from the SDD (§D-1) — a fault must degrade to a normal
# human gate, NOT to a silent auto-approve.
_CONSERVATIVE_EFFECT = ApprovalPolicyEffect(
    auto_approve=False, escalate=False, required_approvers=1,
    reason="policy_fault_conservative",
)


def evaluate(store: Any, amount: float | None) -> ApprovalPolicyEffect:
    """Evaluate the platform governance policy for one approval request.

    SINGLE shared decision used by BOTH engines (in-process + Temporal) so they
    stay identical. Rules (fail-safe, SDD §D-1):

      * ``required_approvers = max(1, int(max_approvers))`` — quorum is
        amount-independent and ALWAYS applies.
      * ``auto_approve = amount is not None and auto_approve_below > 0
        and amount < auto_approve_below``.
      * ``escalate = amount is not None and escalation_threshold > 0
        and amount >= escalation_threshold``.
      * **escalate takes precedence over auto_approve** — if both rules fire (a
        misconfigured policy where the bands overlap, or any amount that is both
        below auto and above escalation) the request escalates and never
        auto-approves (safety: a high amount must never silently auto-approve).

    Any store/policy fault (read raises, value un-coercible) → the conservative
    effect (require one human approval, never auto-approve). This function never
    raises."""
    try:
        policy = get_policy(store)
        auto_below = float(policy.get("auto_approve_below", 0.0) or 0.0)
        escalation = float(policy.get("escalation_threshold", 0.0) or 0.0)
        required = max(1, int(policy.get("max_approvers", 1) or 1))
    except Exception as exc:  # noqa: BLE001 — fail-safe: any fault → conservative.
        logger.warning("governance_policy.evaluate fault → conservative: %s", exc)
        return _CONSERVATIVE_EFFECT

    amount_known = amount is not None
    escalate = amount_known and escalation > 0 and amount >= escalation
    # escalate wins: only auto-approve when NOT escalating.
    auto_approve = (
        not escalate
        and amount_known
        and auto_below > 0
        and amount < auto_below
    )

    if auto_approve:
        reason = "auto_approved_below_threshold"
    elif escalate:
        reason = "escalated_above_threshold"
    else:
        reason = "normal_approval"

    return ApprovalPolicyEffect(
        auto_approve=auto_approve,
        escalate=escalate,
        required_approvers=required,
        reason=reason,
    )
