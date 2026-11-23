"""Bootstrap finance workers — MA-1 Registry Binding.

Registers the 13 system workers + 1 huma worker for the
finance.tax_reconciliation FPTShop domain. Idempotent: safe to call
multiple times (upsert semantics via WorkerRegistry.register).
"""
from __future__ import annotations

import logging

from services.runtime.workers.registry import WorkerRegistry, Worker, Capability

logger = logging.getLogger("agentos.bootstrap_finance")

_FINANCE_WORKERS: list[dict] = [
    {"worker_id": "automation_cqt_browser", "display_name": "An Quang", "capabilities": ["fetch.cqt"], "owner_role": "finance.operator", "risk_level": "sensitive"},
    {"worker_id": "automation_einvoice_browser", "display_name": "An Lan", "capabilities": ["fetch.einvoice"], "owner_role": "finance.operator", "risk_level": "sensitive"},
    {"worker_id": "automation_bi_browser", "display_name": "An Phong", "capabilities": ["fetch.bi"], "owner_role": "finance.operator", "risk_level": "sensitive"},
    # HR-07b AD-7: the generic portal-API reader (live capability ``session_role``) —
    # reads a portal's own API with the RUNNER's session; any portal, not a finance one.
    {"worker_id": "automation_portal_api", "display_name": "An Cổng", "capabilities": ["fetch.portal_api"], "owner_role": "platform.admin", "risk_level": "sensitive"},
    {"worker_id": "workflow_runtime", "display_name": "An Luồng", "capabilities": ["workflow.coordinate"], "owner_role": "platform.admin", "risk_level": "normal"},
    {"worker_id": "workflow_runtime_default", "display_name": "An Tin", "capabilities": ["workflow.coordinate"], "owner_role": "platform.admin", "risk_level": "normal"},
    {"worker_id": "transform_cqt_v1", "display_name": "An Thu", "capabilities": ["transform.cqt"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"worker_id": "transform_bi_v1", "display_name": "An Cao", "capabilities": ["transform.bi"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"worker_id": "ai_mapping_worker", "display_name": "An Linh", "capabilities": ["map.columns"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"worker_id": "heuristic_mapping_worker", "display_name": "An Tri", "capabilities": ["map.columns"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"worker_id": "detect_anomalies_v1", "display_name": "An Minh", "capabilities": ["detect.tax_anomalies"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"worker_id": "reconcile_bi_cqt_v1", "display_name": "An Hoa", "capabilities": ["reconcile.bi_cqt"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"worker_id": "report_writer_v1", "display_name": "An Vinh", "capabilities": ["report.tax_excel"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"worker_id": "governance_finance_v1", "display_name": "An Trung", "capabilities": ["policy.evaluate"], "owner_role": "platform.admin", "risk_level": "sensitive"},
    {"worker_id": "api_einvoice_resubmit", "display_name": "An Long", "capabilities": ["resubmit.einvoice"], "owner_role": "finance.tax_lead", "risk_level": "risky_action"},
]

_HUMAN_WORKER = {
    "worker_id": "human_approver",
    "display_name": "Người duyệt",
    "capabilities": ["approve.tax_resubmit"],
    "owner_role": "finance.approver",
    "risk_level": "normal",
}


def register_finance_workers(registry: WorkerRegistry) -> int:
    """Register all finance workers. Returns count registered."""
    from services.runtime.ai.skill_labels import register_persona

    count = 0
    for defn in _FINANCE_WORKERS + [_HUMAN_WORKER]:
        spec = Worker(
            worker_id=defn["worker_id"],
            display_name=defn["display_name"],
            capabilities=[Capability(name=c) for c in defn["capabilities"]],
            owner_role=defn["owner_role"],
            version="1.0.0",
            risk_level=defn["risk_level"],
        )
        registry.register(spec)
        # Publish capability→persona to the unified registry (T-1) so the intake
        # builder resolves the SAME teammate (e.g. reconcile.bi_cqt → "An Hoa").
        for _cap in defn["capabilities"]:
            register_persona(_cap, defn["display_name"])
        count += 1
        logger.info("Registered worker %s → %s", defn["worker_id"], defn["display_name"])
    return count
