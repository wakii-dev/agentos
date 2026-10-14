"""Workflow draft generator — generates DSL v2 workflow from skeleton + data shapes.

Produces a valid DSL v2 workflow draft that can be loaded into the workflow builder.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentops.onboarding.workflow_draft_generator")


@dataclass
class WorkflowDraft:
    workflow_dsl: dict[str, Any] = field(default_factory=dict)
    valid: bool = False
    errors: list[str] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow_dsl": self.workflow_dsl,
            "valid": self.valid,
            "errors": self.errors,
            "summary": self.summary,
        }


def _build_nodes_from_template(template: dict[str, Any], vertical: str) -> list[dict[str, Any]]:
    """Build DSL v2 nodes from a template's step list."""
    nodes = []
    steps = template.get("steps", [])
    for i, step in enumerate(steps):
        node_id = f"{template.get('id', 'step')}_{step}"
        nodes.append({
            "id": node_id,
            "type": "action",
            "data": {
                "stepType": "action",
                "title": step.replace("_", " ").title(),
                "description": f"Auto-generated step: {step}",
                "config": {},
            },
            "position": {"x": 100, "y": 100 + i * 120},
        })
    return nodes


def _build_edges(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build sequential edges between nodes."""
    edges = []
    for i in range(1, len(nodes)):
        edges.append({
            "id": f"e_{nodes[i-1]['id']}_{nodes[i]['id']}",
            "source": nodes[i - 1]["id"],
            "target": nodes[i]["id"],
        })
    return edges


def generate_workflow_draft(
    skeleton_dict: dict[str, Any],
    profile_dict: dict[str, Any] | None = None,
) -> WorkflowDraft:
    """Generate a DSL v2 workflow draft from a domain pack skeleton.

    Args:
        skeleton_dict: DomainPack.to_dict() output (from skeleton generator)
        profile_dict: Optional DataProfile.to_dict() for data shape context

    Returns:
        WorkflowDraft with DSL v2 workflow definition
    """
    vertical = skeleton_dict.get("vertical", "custom")
    pack_name = skeleton_dict.get("name", "custom_pack")
    templates = skeleton_dict.get("templates", [])

    if not templates:
        return WorkflowDraft(
            valid=False,
            errors=["No templates in skeleton to generate workflow from"],
            summary="Cannot generate workflow: no templates available",
        )

    # Use first template as primary workflow
    primary_template = templates[0]
    nodes = _build_nodes_from_template(primary_template, vertical)
    edges = _build_edges(nodes)

    # Build DSL v2 workflow
    workflow_dsl: dict[str, Any] = {
        "version": 2,
        "template_id": primary_template.get("id", f"{vertical}.auto_generated"),
        "metadata": {
            "name": f"{pack_name} — {primary_template.get('name', 'Workflow')}",
            "description": skeleton_dict.get("description", "Auto-generated workflow"),
            "vertical": vertical,
        },
        "domains": [{"id": vertical, "version": "1.0.0"}],
        "nodes": nodes,
        "edges": edges,
    }

    # Validate basic structure
    errors = []
    if not nodes:
        errors.append("Workflow has no nodes")
    if len(nodes) > 1 and not edges:
        errors.append("Multi-node workflow has no edges")

    valid = len(errors) == 0
    summary = (
        f"Generated workflow '{workflow_dsl['metadata']['name']}' "
        f"with {len(nodes)} steps, {len(edges)} edges"
    )

    return WorkflowDraft(
        workflow_dsl=workflow_dsl,
        valid=valid,
        errors=errors,
        summary=summary,
    )
