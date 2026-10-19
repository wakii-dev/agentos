"""Deterministic heuristic planner for the onboarding skeleton generator.

Split out of ``skeleton_generator.py`` (Item C / R-C2, architecture-honest-gaps-closeout
§4.4) for the <500 LOC guardrail and so the heuristic FALLBACK is one test-pinned
source of truth.

The real generator (``skeleton_generator.generate_skeleton``) runs an LLM planner +
the real ``_validate_skeleton`` critic + one repair cycle. When the model is
unavailable / mocked / keyless, OR the LLM proposal still fails validation after
repair, it falls back to these ``infer_*`` heuristics — producing the same skeleton
as the pre-LLM behaviour.
"""
from __future__ import annotations

from typing import Any


def infer_templates(profile_dict: dict[str, Any], vertical: str) -> list[dict[str, Any]]:
    """Infer workflow templates from data profile."""
    templates = []
    entity_hints = profile_dict.get("entity_hints", [])

    # Base template: data ingestion
    templates.append({
        "id": f"{vertical}.data_ingestion",
        "name": "Data Ingestion",
        "description": f"Ingest and validate {vertical} data",
        "steps": ["fetch", "validate", "transform", "store"],
    })

    # Entity-specific templates
    if "invoice" in entity_hints:
        templates.append({
            "id": f"{vertical}.invoice_processing",
            "name": "Invoice Processing",
            "steps": ["fetch_invoice", "extract_fields", "validate", "reconcile"],
        })
    if "employee" in entity_hints or "payroll" in entity_hints:
        templates.append({
            "id": f"{vertical}.payroll_cycle",
            "name": "Payroll Cycle",
            "steps": ["collect_timesheet", "calculate", "approve", "disburse"],
        })
    if "order" in entity_hints:
        templates.append({
            "id": f"{vertical}.order_processing",
            "name": "Order Processing",
            "steps": ["receive_order", "validate_stock", "fulfill", "notify"],
        })

    return templates


def infer_detectors(profile_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Infer anomaly detectors from data profile."""
    detectors = []
    columns = profile_dict.get("columns", [])
    for col in columns:
        if col.get("dtype") in ("integer", "float"):
            detectors.append({
                "id": f"detect_{col['name']}_outlier",
                "column": col["name"],
                "type": "statistical_outlier",
                "description": f"Detect outliers in {col['name']}",
            })
    return detectors[:5]  # Limit to 5 detectors


def infer_transformers(profile_dict: dict[str, Any]) -> list[dict[str, Any]]:
    """Infer data transformers from data profile."""
    transformers = []
    columns = profile_dict.get("columns", [])
    for col in columns:
        if col.get("dtype") == "date":
            transformers.append({
                "id": f"normalize_{col['name']}",
                "column": col["name"],
                "type": "date_normalizer",
                "target_format": "ISO8601",
            })
        elif col.get("dtype") == "string" and col.get("pii_type"):
            transformers.append({
                "id": f"redact_{col['name']}",
                "column": col["name"],
                "type": "pii_redactor",
                "pii_type": col["pii_type"],
            })
    return transformers[:10]


def infer_rbac_roles(vertical: str) -> list[str]:
    """Infer RBAC roles for the vertical."""
    base_roles = [f"{vertical}.admin", f"{vertical}.operator", f"{vertical}.viewer"]
    vertical_roles = {
        "finance": [f"{vertical}.approver", f"{vertical}.auditor"],
        "hr": [f"{vertical}.hr_manager", f"{vertical}.employee"],
        "retail": [f"{vertical}.store_manager", f"{vertical}.warehouse"],
        "manufacturing": [f"{vertical}.qa_engineer", f"{vertical}.line_manager"],
        "cskh": [f"{vertical}.worker", f"{vertical}.supervisor"],
    }
    return base_roles + vertical_roles.get(vertical, [])


def heuristic_proposal(profile_dict: dict[str, Any], vertical: str) -> dict[str, Any]:
    """Assemble the full heuristic planner proposal (templates/detectors/transformers/rbac).

    This is the shape the LLM planner also returns, so the real path and the
    fallback path build the DomainPack from the same proposal dict.
    """
    return {
        "templates": infer_templates(profile_dict, vertical),
        "detectors": infer_detectors(profile_dict),
        "transformers": infer_transformers(profile_dict),
        "rbac_roles": infer_rbac_roles(vertical),
    }
