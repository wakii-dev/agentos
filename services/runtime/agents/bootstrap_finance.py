"""Bootstrap finance agents — MA-1 Registry Binding.

Registers the 13 system agents + 1 human agent for the
finance.tax_reconciliation FPTShop domain. Idempotent: safe to call
multiple times (upsert semantics via AgentRegistry.register).
"""
from __future__ import annotations

import logging

from services.runtime.agents.registry import AgentRegistry, AgentSpec, Capability

logger = logging.getLogger("agentops.bootstrap_finance")

_FINANCE_AGENTS: list[dict] = [
    {"agent_id": "automation_cqt_browser", "display_name": "An Quang", "capabilities": ["fetch.cqt"], "owner_role": "finance.operator", "risk_level": "sensitive"},
    {"agent_id": "automation_einvoice_browser", "display_name": "An Lan", "capabilities": ["fetch.einvoice"], "owner_role": "finance.operator", "risk_level": "sensitive"},
    {"agent_id": "automation_bi_browser", "display_name": "An Phong", "capabilities": ["fetch.bi"], "owner_role": "finance.operator", "risk_level": "sensitive"},
    {"agent_id": "workflow_runtime", "display_name": "An Luồng", "capabilities": ["workflow.coordinate"], "owner_role": "platform.admin", "risk_level": "normal"},
    {"agent_id": "workflow_runtime_default", "display_name": "An Tin", "capabilities": ["workflow.coordinate"], "owner_role": "platform.admin", "risk_level": "normal"},
    {"agent_id": "transform_cqt_v1", "display_name": "An Thu", "capabilities": ["transform.cqt"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"agent_id": "transform_bi_v1", "display_name": "An Cao", "capabilities": ["transform.bi"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"agent_id": "ai_mapping_agent", "display_name": "An Linh", "capabilities": ["map.columns"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"agent_id": "heuristic_mapping_agent", "display_name": "An Tri", "capabilities": ["map.columns"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"agent_id": "detect_anomalies_v1", "display_name": "An Minh", "capabilities": ["detect.tax_anomalies"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"agent_id": "reconcile_bi_cqt_v1", "display_name": "An Hoa", "capabilities": ["reconcile.bi_cqt"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"agent_id": "report_writer_v1", "display_name": "An Vinh", "capabilities": ["report.tax_excel"], "owner_role": "finance.tax_lead", "risk_level": "normal"},
    {"agent_id": "governance_finance_v1", "display_name": "An Trung", "capabilities": ["policy.evaluate"], "owner_role": "platform.admin", "risk_level": "sensitive"},
    {"agent_id": "api_einvoice_resubmit", "display_name": "An Long", "capabilities": ["resubmit.einvoice"], "owner_role": "finance.tax_lead", "risk_level": "risky_action"},
]

_HUMAN_AGENT = {
    "agent_id": "human_approver",
    "display_name": "Người duyệt",
    "capabilities": ["approve.tax_resubmit"],
    "owner_role": "finance.approver",
    "risk_level": "normal",
}


def register_finance_agents(registry: AgentRegistry) -> int:
    """Register all finance agents. Returns count registered."""
    from services.runtime.ai.persona_registry import register_persona

    count = 0
    for defn in _FINANCE_AGENTS + [_HUMAN_AGENT]:
        spec = AgentSpec(
            agent_id=defn["agent_id"],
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
        logger.info("Registered agent %s → %s", defn["agent_id"], defn["display_name"])
    return count
