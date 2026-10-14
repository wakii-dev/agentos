"""Cross-domain orchestrator engine — executes v2 workflows across domains.

Reads v2 workflow definitions, runs domain steps via dependency resolver,
aggregates outputs via cross_domain_aggregate steps, emits unified audit trail.
"""
from __future__ import annotations

import uuid
from typing import Any, Callable

from services.runtime.cross_domain.audit_aggregator import AuditAggregator
from services.runtime.cross_domain.contracts import CrossDomainResult, EntityRef
from services.runtime.cross_domain.dependency_resolver import DependencyResolver
from services.runtime.cross_domain.entity_resolver import EntityResolver
from services.runtime.cross_domain.rbac import enforce_cross_domain_access


class CrossDomainOrchestrator:
    """Orchestrates cross-domain workflow execution.

    Reads v2 workflow JSON, resolves dependencies, executes steps in order,
    aggregates results, and produces audit trail.
    """

    def __init__(
        self,
        *,
        step_executor: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self._audit = AuditAggregator()
        self._entity_resolver = EntityResolver()
        self._step_executor = step_executor or self._default_executor

    def execute(
        self,
        workflow: dict[str, Any],
        *,
        user_roles: set[str] | None = None,
        tenant_id: str = "",
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute a v2 cross-domain workflow end-to-end.

        Args:
            workflow: Parsed v2 workflow JSON.
            user_roles: User's roles for RBAC check.
            tenant_id: Tenant scope for isolation.
            context: Additional runtime context.

        Returns:
            Execution result with outputs, audit trail, and status.
        """
        run_id = str(uuid.uuid4())
        workflow_name = workflow.get("metadata", {}).get("name", "unnamed")
        domains = workflow.get("domains", [])
        domain_ids = [d["id"] for d in domains]

        # RBAC check
        if user_roles is not None:
            enforce_cross_domain_access(domain_ids, user_roles, tenant_id=tenant_id)

        # Start audit trail
        self._audit.start_trail(run_id, workflow_name=workflow_name, tenant_id=tenant_id)

        # Build steps from nodes
        nodes = workflow.get("nodes", [])
        steps = self._build_steps(nodes, workflow.get("edges", []))

        # Resolve execution order
        resolver = DependencyResolver(steps)
        execution_plan = resolver.get_execution_plan()

        # Execute phases
        step_outputs: dict[str, Any] = {}
        ctx = dict(context or {})
        ctx["tenant_id"] = tenant_id
        ctx["domains"] = {d["id"]: d for d in domains}

        for phase in execution_plan:
            for step in phase["steps"]:
                step_id = step["id"]
                step_type = step.get("type", "")
                domain = step.get("domain", "")

                # Register entity hints
                for hint in step.get("entity_hints", []):
                    ref = EntityRef(
                        entity_type=hint.get("type", "unknown"),
                        entity_id=hint.get("id", ""),
                        source_domain=domain,
                        tenant_id=tenant_id,
                    )
                    self._entity_resolver.register(ref)

                # Execute step
                step_input = {
                    "step": step,
                    "previous_outputs": step_outputs,
                    "context": ctx,
                }

                if step_type == "cross_domain_aggregate":
                    output = self._aggregate(step, step_outputs)
                else:
                    output = self._step_executor(step, step_input)

                step_outputs[step_id] = output

                # Record audit
                self._audit.record(
                    run_id,
                    step_id=step_id,
                    domain=domain,
                    action=step_type or "execute",
                    details={"output_keys": list(output.keys()) if isinstance(output, dict) else []},
                )

        # Finish
        self._audit.finish_trail(run_id, status="completed")
        trail = self._audit.get_trail(run_id)

        return {
            "run_id": run_id,
            "status": "completed",
            "outputs": step_outputs,
            "audit_trail": trail.model_dump() if trail else {},
            "domains_executed": domain_ids,
            "entity_stats": self._entity_resolver.stats(),
        }

    def _build_steps(
        self, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Convert workflow nodes + edges into step dicts with depends_on."""
        # Build adjacency from edges
        deps: dict[str, list[str]] = {}
        for edge in edges:
            target = edge["target"]
            source = edge["source"]
            if target not in deps:
                deps[target] = []
            deps[target].append(source)

        steps = []
        for node in nodes:
            step = dict(node)
            data = node.get("data", {})
            step["type"] = data.get("stepType", node.get("type", ""))
            step["domain"] = data.get("domain", "")
            step["entity_hints"] = data.get("entity_hints", [])
            step["depends_on"] = deps.get(node["id"], [])
            steps.append(step)
        return steps

    def _aggregate(
        self, step: dict[str, Any], step_outputs: dict[str, Any]
    ) -> dict[str, Any]:
        """Execute a cross_domain_aggregate step — merge outputs from source steps."""
        sources = step.get("data", {}).get("sources", [])
        records: list[dict[str, Any]] = []
        source_domains: list[str] = []

        for source_id in sources:
            output = step_outputs.get(source_id, {})
            if isinstance(output, dict):
                records.append(output)
                domain = output.get("domain", "")
                if domain and domain not in source_domains:
                    source_domains.append(domain)

        result = CrossDomainResult(
            source_domains=source_domains,
            records=records,
            total_records=len(records),
        )
        return result.model_dump()

    @staticmethod
    def _default_executor(step: dict[str, Any], step_input: dict[str, Any]) -> dict[str, Any]:
        """Default step executor — returns step data as output (for testing)."""
        return {
            "step_id": step["id"],
            "domain": step.get("domain", ""),
            "type": step.get("type", ""),
            "status": "completed",
            "data": step.get("data", {}),
        }
