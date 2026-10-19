"""GovernanceWorker — evaluates policy and persists PolicyDecision durably.

Two parallel evaluation paths
-----------------------------

1. **Legacy** (MA-4): file-based policies in ``policies/*.json`` evaluated via
   :class:`services.runtime.workers.policy_engine.PolicyEngine`. Used by the
   long-standing ``finance_resubmit_v1`` flow + the v2 ``governance_gate``
   step kind in the executor. Effects: ``allow | deny | escalate``.

2. **DSL** (T8 / Phase 4C): policies compiled from the
   ``templates/_schema/policy-dsl.v1.json`` schema, evaluated via
   :mod:`services.runtime.policy_dsl`. Used by :meth:`GovernanceWorker.decide`
   when a caller passes an *invocation* dict (the runtime invocation context,
   shape: ``{invocation: {input: ...}, worker: {risk_level: ...}, ...}``).
   Effects: ``allow | deny | require_human``.

The two paths share the underlying ``policy_decisions`` table; the new
:func:`services.api.repos.policy_decisions.insert_decision` persists every DSL
decision with the full evaluation trace + context snapshot for audit. Legacy
rows continue to use the inline INSERT for backward compatibility with the 8
MA-4 contract tests.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Mapping

from services.runtime.workers.policy_engine import PolicyDecision as LegacyPolicyDecision
from services.runtime.workers.policy_engine import PolicyEngine
from services.runtime.workers.registry import Worker
from services.runtime.workers.runtime import WorkerContext, WorkerResult
from services.runtime.policy_dsl import (
    PolicyDecision as DSLPolicyDecision,
    PolicyRegistry,
    default_registry,
)
from services.runtime.store import Store

logger = logging.getLogger("agentos.governance")


# ── Effect → WorkerResult status mapping ─────────────────────────────────────


def _effect_to_status(effect: str) -> str:
    """Map a policy effect to an WorkerResult.status.

    Accepts both legacy (escalate) + DSL (require_human) names.
    """
    if effect == "allow":
        return "succeeded"
    if effect in ("escalate", "require_human"):
        return "waiting"
    return "blocked"  # 'deny' or any unknown effect


class GovernanceWorker:
    """Handler for governance_gate steps. Evaluates policy + persists decision.

    Parameters
    ----------
    store
        Optional runtime Store; required for durable persistence.
    policies_dir
        File-system path used by the legacy :class:`PolicyEngine` to discover
        policies. Defaults to ``"policies"`` for backward compat.
    policy_registry
        In-memory DSL :class:`PolicyRegistry`. Defaults to
        :func:`services.runtime.policy_dsl.default_registry`, which is seeded
        with the 2 starter policies (high_value_approval_v1,
        risky_worker_human_review_v1).
    """

    def __init__(
        self,
        store: Store | None = None,
        policies_dir: str = "policies",
        policy_registry: PolicyRegistry | None = None,
    ):
        self.store = store
        self.engine = PolicyEngine(policies_dir=policies_dir)
        self.policy_registry = policy_registry or default_registry()

    # ── Legacy entrypoint (used by executor governance_gate step) ───────────

    async def execute(
        self, spec: Worker, ctx: WorkerContext, inputs: dict[str, Any]
    ) -> WorkerResult:
        policy_name = inputs.get("policy", "")
        action = inputs.get("action", "")

        decision = self.engine.evaluate(action, context=ctx.policy_context)

        # Persist policy_decisions row BEFORE returning (durable)
        decision_id = self._persist_legacy_decision(ctx, decision)

        policy_file = f"policies/{policy_name}.json"

        return WorkerResult(
            status=_effect_to_status(decision.effect),
            outputs={
                "policy_decision_id": decision_id,
                "effect": decision.effect,
                "reason": decision.reason,
                "accountable_role": decision.accountable_role,
                "policy_name": decision.policy_name,
                "policy_version": decision.policy_version,
            },
            evidence_refs=[policy_file],
            handoff_message=f"An Trung: policy {policy_name} → {decision.effect}",
        )

    # ── DSL entrypoint (Phase 4C) ───────────────────────────────────────────

    def decide(
        self,
        invocation: Mapping[str, Any],
        *,
        run_id: str | None = None,
        task_id: str | None = None,
        attempt: int = 1,
    ) -> dict[str, Any]:
        """Evaluate every registered DSL policy against ``invocation``.

        ``invocation`` is the policy evaluation context — typically::

            {
              "invocation": {"input": {"amount": 200_000_000, ...}, ...},
              "worker": {"risk_level": "high", "kind": "...", ...},
              "tenant": {"id": "..."},
              "task": {"id": "..."},
            }

        Strategy: evaluate every policy in priority order; the **first**
        decision whose ``matched`` is True and ``effect != "allow"`` wins.
        If every policy clears, returns a synthetic "auto_allow" decision
        but still persists it for audit (single row per ``decide`` call so
        traffic patterns stay observable).

        Returns the decision dict (same shape as
        :meth:`PolicyDecision.to_dict`) plus the inserted ``policy_decision_id``
        when a store is configured.
        """
        invocation_id = self._invocation_id(invocation, run_id, task_id, attempt)

        # Pick the winning decision (first non-allow that matched) or build
        # the synthetic auto-allow row.
        winner: DSLPolicyDecision | None = None
        all_decisions: list[DSLPolicyDecision] = []
        for policy in self.policy_registry.list_active():
            from services.runtime.policy_dsl import evaluate as _evaluate
            decision = _evaluate(policy, invocation)
            all_decisions.append(decision)
            if decision.matched and decision.effect != "allow":
                winner = decision
                break

        if winner is None:
            # Auto-allow synthetic decision; matched=False; reason captures
            # how many policies were checked.
            winner = self._auto_allow_decision(invocation, all_decisions)

        decision_id = self._persist_dsl_decision(
            winner, invocation, invocation_id,
        )
        payload = winner.to_dict()
        payload["invocation_id"] = invocation_id
        payload["policy_decision_id"] = decision_id
        payload["policies_evaluated"] = len(all_decisions)
        return payload

    # ── Persistence helpers ─────────────────────────────────────────────────

    def _persist_legacy_decision(
        self, ctx: WorkerContext, decision: LegacyPolicyDecision,
    ) -> str:
        """Insert policy_decisions row for the legacy path. Returns invocation_id."""
        invocation_id = ctx.invocation_id or hashlib.sha256(
            f"{ctx.run_id}:{ctx.task_id}:{ctx.attempt}".encode()
        ).hexdigest()[:32]

        if self.store:
            try:
                with self.store._conn() as c:
                    self.store._exec(
                        c,
                        "INSERT INTO policy_decisions "
                        "(invocation_id, policy_name, version, effect, reason, "
                        " accountable_role, decision_hash, input_hash) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            invocation_id,
                            decision.policy_name,
                            decision.policy_version,
                            decision.effect,
                            decision.reason,
                            decision.accountable_role,
                            decision.decision_hash,
                            decision.input_hash,
                        ),
                    )
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Legacy policy_decisions insert failed: %s", exc)
        return invocation_id

    def _persist_dsl_decision(
        self,
        decision: DSLPolicyDecision,
        invocation: Mapping[str, Any],
        invocation_id: str,
    ) -> str | None:
        """Insert a Phase 4C policy_decisions row via the repo.

        Returns the inserted row id, or None when no store is attached.
        """
        if self.store is None:
            return None
        try:
            from services.api.repos.policy_decisions import insert_decision

            return insert_decision(
                self.store,
                {
                    "invocation_id": invocation_id,
                    "policy_name": decision.policy_name,
                    "policy_version": decision.policy_version,
                    "effect": decision.effect,
                    "reason": decision.reason,
                    "accountable_role": decision.accountable_role,
                    "decision_hash": decision.decision_hash,
                    "input_hash": decision.input_hash,
                    "context_snapshot": dict(invocation),
                    "evaluation_trace": [
                        dict(s) for s in decision.evaluation_trace
                    ],
                },
            )
        except Exception as exc:
            logger.warning("DSL policy_decisions insert failed: %s", exc)
            return None

    # ── Internals ──────────────────────────────────────────────────────────

    @staticmethod
    def _invocation_id(
        invocation: Mapping[str, Any],
        run_id: str | None,
        task_id: str | None,
        attempt: int,
    ) -> str:
        """Build a deterministic invocation_id for the DSL path."""
        inv_block = invocation.get("invocation") if isinstance(invocation, Mapping) else None
        inv_id: str | None = None
        if isinstance(inv_block, Mapping):
            cand = inv_block.get("id") or inv_block.get("invocation_id")
            if isinstance(cand, str):
                inv_id = cand
        if inv_id:
            return inv_id
        raw = f"{run_id or ''}:{task_id or ''}:{attempt}:{hash(repr(invocation))}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    @staticmethod
    def _auto_allow_decision(
        invocation: Mapping[str, Any],
        all_decisions: list[DSLPolicyDecision],
    ) -> DSLPolicyDecision:
        """Build a synthetic 'auto_allow' decision when no policy matched."""
        import hashlib as _hashlib
        import json as _json
        payload = _json.dumps(dict(invocation), sort_keys=True, default=str)
        input_hash = _hashlib.sha256(payload.encode()).hexdigest()[:16]
        decision_payload = _json.dumps(
            {"effect": "allow", "auto_allow": True, "input_hash": input_hash},
            sort_keys=True,
        )
        decision_hash = _hashlib.sha256(
            decision_payload.encode()
        ).hexdigest()[:32]
        return DSLPolicyDecision(
            effect="allow",
            policy_name="auto_allow",
            policy_version="1.0",
            accountable_role="",
            matched=False,
            matched_rules=(),
            evaluation_trace=tuple(
                {"policy": d.policy_name, "matched": d.matched, "effect": d.effect}
                for d in all_decisions
            ),
            reason=f"No policy matched ({len(all_decisions)} evaluated)",
            requires_review=False,
            input_hash=input_hash,
            decision_hash=decision_hash,
        )


__all__ = ["GovernanceWorker"]
