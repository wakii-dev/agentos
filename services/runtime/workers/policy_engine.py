"""PolicyEngine — evaluates policy files and returns PolicyDecision.

Per plan §5 MA-4: finance_resubmit_v1 unconditionally returns effect='escalate'
with required_human_role='finance.tax_lead'. No auto-allow ever.

Policy resolution order (SoT-migration B6):
  1. ``policies/*.json`` files under ``policies_dir`` (the MA-4 starter policies).
  2. The in-memory ``policy_registry`` (``STARTER_POLICIES``) as a fallback when
     the ``policies/`` directory is absent (e.g. the API container runs from a
     different working directory) — so a missing dir degrades gracefully instead
     of raising a noisy ``FileNotFoundError``.

TODO(governance-SoT phase): a durable ``worker_policies`` DB table is NOT yet
defined (the old ``phase4_worker_tables.sql`` stub — never wired into the migration
runner — was removed). Policy source-of-truth migration to the DB is deferred to the
governance-SoT phase (P1). This module intentionally still reads files +
in-memory registry only; do NOT migrate ``STARTER_POLICIES`` to the DB here.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

logger = logging.getLogger(__name__)


class PolicyNotFoundError(LookupError):
    """No policy (file or in-memory registry) matched the requested action."""


# The in-memory DSL registry uses a richer effect vocabulary (e.g.
# ``require_human``) than the file-policy PolicyDecision Literal
# (allow/deny/escalate). Map the extras onto the closest gate when surfacing a
# registry policy through the legacy file-shaped path. Any human-in-the-loop
# effect collapses to ``escalate`` (fail-toward-human, never auto-allow).
_EFFECT_MAP = {
    "allow": "allow",
    "deny": "deny",
    "escalate": "escalate",
    "require_human": "escalate",
    "require_review": "escalate",
    "block": "deny",
}


def _normalize_effect(effect: str) -> Literal["allow", "deny", "escalate"]:
    return _EFFECT_MAP.get(effect, "escalate")  # type: ignore[return-value]


class PolicyDecision(BaseModel):
    """Immutable policy evaluation result."""

    effect: Literal["allow", "deny", "escalate"]
    reason: str
    accountable_role: str
    policy_name: str
    policy_version: str
    input_hash: str
    decision_hash: str


class PolicyEngine:
    """Loads policy JSON files and evaluates them against an action + context."""

    def __init__(self, policies_dir: str | Path = "policies"):
        self.policies_dir = Path(policies_dir)

    def evaluate(self, action: str, context: dict[str, Any] | None = None) -> PolicyDecision:
        """Evaluate the policy matching `action`. Returns PolicyDecision."""
        policy_data = self._load_policy_for_action(action)
        input_hash = hashlib.sha256(
            json.dumps({"action": action, "context": context or {}}, sort_keys=True).encode()
        ).hexdigest()[:16]

        effect = policy_data["effect"]
        policy_name = policy_data["name"]
        policy_version = policy_data["version"]
        accountable_role = policy_data.get("required_human_role", "")
        reason = policy_data.get("description", "")

        decision_hash = hashlib.sha256(
            f"{effect}|{policy_name}|{policy_version}|{input_hash}".encode()
        ).hexdigest()[:16]

        return PolicyDecision(
            effect=effect,
            reason=reason,
            accountable_role=accountable_role,
            policy_name=policy_name,
            policy_version=policy_version,
            input_hash=input_hash,
            decision_hash=decision_hash,
        )

    def _load_policy_for_action(self, action: str) -> dict[str, Any]:
        """Resolve the policy matching ``action``.

        Order: ``policies/*.json`` files, then the in-memory registry fallback.
        A missing ``policies/`` directory is NOT an error — it simply means we
        skip straight to the registry fallback (B6: previously the scan raised a
        ``FileNotFoundError`` when the dir was absent / empty).
        """
        if self.policies_dir.is_dir():
            for path in self.policies_dir.glob("*.json"):
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("action") == action:
                    return data
        else:
            logger.debug(
                "PolicyEngine: policies dir %s absent; falling back to in-memory registry",
                self.policies_dir,
            )

        registry_policy = self._load_from_registry(action)
        if registry_policy is not None:
            return registry_policy

        raise PolicyNotFoundError(
            f"No policy found for action '{action}' (searched files in "
            f"{self.policies_dir} and the in-memory policy registry)"
        )

    @staticmethod
    def _load_from_registry(action: str) -> dict[str, Any] | None:
        """Look the action up in the in-memory ``policy_registry`` and adapt the
        DSL dict to the file-policy shape ``evaluate`` consumes. Returns ``None``
        if no registered policy matches (matched by policy ``name``)."""
        try:
            # Import via policy_dsl (the canonical re-export) — importing
            # policy_registry directly can trip the policy_registry↔policy_dsl
            # circular import depending on which module loads first.
            from services.runtime.policy_dsl import default_registry
        except ImportError:  # pragma: no cover - registry is always importable in prod
            return None
        for raw in default_registry().list_raw():
            if raw.get("name") == action or raw.get("action") == action:
                return {
                    "name": raw.get("name", action),
                    "version": raw.get("version", "1.0"),
                    "effect": _normalize_effect(raw.get("effect", "escalate")),
                    "required_human_role": raw.get("accountable_role",
                                                   raw.get("required_human_role", "")),
                    "description": raw.get("description", ""),
                }
        return None


def vertical_profile_gate(
    workflow_metadata: dict[str, Any] | None = None,
    tenant_config: dict[str, Any] | None = None,
    template_name: str = "",
    delegation_level: str = "L0",
) -> PolicyDecision:
    """Check NIST profile compliance gate for a workflow's detected vertical.

    Returns allow if compliant, deny if delegation exceeds vertical max.
    Backwards-compatible: workflows without metadata.vertical use 'general' fallback.
    """
    from services.runtime.governance.nist_profile_loader import get_delegation_max, load_profile
    from services.runtime.governance.vertical_detector import detect_vertical

    vertical = detect_vertical(workflow_metadata, tenant_config, template_name)
    profile = load_profile(vertical)
    max_level = get_delegation_max(vertical)

    # Compare delegation levels
    level_order = ["L0", "L1", "L2", "L3", "L4", "L5"]
    current_idx = level_order.index(delegation_level) if delegation_level in level_order else 0
    max_idx = level_order.index(max_level) if max_level in level_order else 5

    if current_idx > max_idx:
        effect: Literal["allow", "deny", "escalate"] = "deny"
        reason = (
            f"NIST profile '{vertical}' limits delegation to {max_level}; "
            f"requested {delegation_level}"
        )
    else:
        effect = "allow"
        reason = f"NIST profile '{vertical}' gate passed (delegation {delegation_level} ≤ {max_level})"

    input_hash = hashlib.sha256(
        json.dumps({"vertical": vertical, "delegation": delegation_level}, sort_keys=True).encode()
    ).hexdigest()[:16]
    decision_hash = hashlib.sha256(
        f"{effect}|nist_profile_gate|{vertical}|{input_hash}".encode()
    ).hexdigest()[:16]

    return PolicyDecision(
        effect=effect,
        reason=reason,
        accountable_role=f"{vertical}.domain_owner",
        policy_name=f"nist_profile_{vertical}",
        policy_version=profile["version"],
        input_hash=input_hash,
        decision_hash=decision_hash,
    )
