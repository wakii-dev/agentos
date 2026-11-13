"""Bootstrap enterprise + bank_reconciliation workers — cross-domain spec (R-01, D5).

Registers two persona sets that the single-domain ``bootstrap_finance`` does not
cover, so a tax × bank cross-domain flow has real named workers on BOTH sides and
a dedicated enterprise orchestrator persona:

* **Enterprise orchestrator** (the ``enterprise_orchestrator`` role (skill_type "")): the
  McKinsey "enterprise worker" that coordinates functional workers across ≥2
  domain packs on one objective. Distinct from ``WORKFLOW_RUNTIME`` (An Tin),
  which orchestrates WITHIN one workflow. Spec named it "An Tâm"; the registry's
  display-name validator only accepts ASCII ``An <Name>`` and bans "An Tam", so
  the ASCII persona is **An Khang** (documented substitution, R-01).
* **bank_reconciliation personas** (D5): a MINIMAL but real set mirroring the
  structure of ``bootstrap_finance._FINANCE_WORKERS`` (display_name, kind,
  capability, owner_role, risk_level) — bank_reconciliation had no bootstrap.

Idempotent: safe to call multiple times (``WorkerRegistry.register`` upserts).
"""
from __future__ import annotations

import logging

from services.runtime.workers.registry import WorkerRegistry, Worker, Capability

logger = logging.getLogger("agentos.bootstrap_enterprise")

# Enterprise orchestrator capability — resolved by the cross-domain route + the
# enterprise orchestrator service (router.resolve / find_by_capability).
ENTERPRISE_ORCHESTRATE_CAPABILITY = "orchestrate.cross_domain"

_ENTERPRISE_WORKERS: list[dict] = [
    {
        "worker_id": "enterprise_orchestrator_default",
        "display_name": "An Khang",
        "capabilities": [ENTERPRISE_ORCHESTRATE_CAPABILITY],
        "owner_role": "platform.admin",
        "risk_level": "sensitive",
    },
]

# D5 — minimal bank_reconciliation personas. owner_role mirrors the cross-domain
# RBAC expectation for the bank domain ("finance.bank_ops" — see
# test_cross_domain_orchestrator domain registration).
_BANK_WORKERS: list[dict] = [
    {
        "worker_id": "automation_bank_statement_browser",
        "display_name": "An Ngan",
        "capabilities": ["fetch.bank_statement"],
        "owner_role": "finance.bank_ops",
        "risk_level": "sensitive",
    },
    {
        "worker_id": "reconcile_bank_txn_v1",
        "display_name": "An Binh",
        "capabilities": ["reconcile.bank_txn"],
        "owner_role": "finance.bank_ops",
        "risk_level": "normal",
    },
    {
        "worker_id": "governance_bank_v1",
        "display_name": "An Thanh",
        "capabilities": ["policy.evaluate.bank"],
        "owner_role": "platform.admin",
        "risk_level": "sensitive",
    },
]


def register_enterprise_workers(registry: WorkerRegistry) -> int:
    """Register enterprise orchestrator + bank_reconciliation personas.

    Returns the count registered. Idempotent (upsert semantics).
    """
    count = 0
    for defn in _ENTERPRISE_WORKERS + _BANK_WORKERS:
        spec = Worker(
            worker_id=defn["worker_id"],
            display_name=defn["display_name"],
            capabilities=[Capability(name=c) for c in defn["capabilities"]],
            owner_role=defn["owner_role"],
            version="1.0.0",
            risk_level=defn["risk_level"],
        )
        registry.register(spec)
        from services.runtime.ai.skill_labels import register_persona
        for _cap in defn["capabilities"]:
            register_persona(_cap, defn["display_name"])  # T-1: one persona resolver
        count += 1
        logger.info("Registered worker %s → %s", defn["worker_id"], defn["display_name"])
    return count


# Dedicated enterprise/cross-domain registry — a SEPARATE process-singleton from
# the per-domain finance ``worker_registry`` so cross-domain kinds
# (ENTERPRISE_ORCHESTRATOR, bank personas) never pollute the finance bootstrap
# singleton (the "singleton covers exactly the 7 DOMAIN-LEVEL kinds" invariant,
# see services.runtime.workers.DOMAIN_LEVEL_KINDS). A cross-domain run resolves
# workers by capability across BOTH the tax (finance) and bank/enterprise sides,
# so this registry is seeded with finance + enterprise + bank personas.
enterprise_worker_registry = WorkerRegistry()


def bootstrap_enterprise_registry() -> WorkerRegistry:
    """Return the cross-domain registry, lazily seeding it once (idempotent).

    Seeds finance personas (tax side) + enterprise orchestrator + bank personas
    so capability→worker resolution succeeds for every step of a tax × bank flow,
    WITHOUT touching the per-domain finance singleton.
    """
    reg = enterprise_worker_registry
    if reg.lookup("enterprise_orchestrator_default") is None:
        # Finance personas first (tax side), then enterprise + bank.
        from services.runtime.workers.bootstrap_finance import register_finance_workers
        register_finance_workers(reg)
        register_enterprise_workers(reg)
    return reg
