"""Phase 4D — Worker observability helpers.

Single source of truth for worker-scoped span attributes emitted by the
workflow executor and WorkerRouter. All public helpers are best-effort:
they swallow exceptions so a missing WorkerRegistry entry or a malformed
span never breaks workflow execution.

Attribute glossary (also documented in
``docs/devops-deployment/observability-stack.md``):

- ``worker.id``               Bootstrap or domain-registered worker_id
                             (e.g. ``automation_cqt_browser``).
- ``worker.family``           One of {human, ai, system, governance}
                             — derived from the skill_type (skill_type_to_family).
- ``worker.version``          Spec version string (e.g. ``1.0.0``).
- ``worker.risk_level``       One of {normal, sensitive, risky_action}.
- ``worker.kind``             The worker's skill_type string (the `kind` attr name is
                             kept for back-compat; AgentKind removed).
- ``worker.owner_role``       Role accountable for the worker
                             (e.g. ``finance.tax_lead``).
- ``tool.name``              Activity / capability name when available
                             (e.g. ``fetch.cqt``).
- ``policy.decision.effect`` allow | deny | escalate (PolicyEngine output).
- ``policy.decision.policy_name``  Versioned policy identifier.
- ``policy.decision.policy_version`` Integer version.
- ``policy.decision.accountable_role`` Role bearing accountability when
                             escalation/deny is enforced.
- ``task.id``                Phase 4B task identifier when present.
- ``tenant.id``              Multi-tenant correlation key when present.
"""
from __future__ import annotations

import logging
from typing import Any

from .workers import skill_type_to_family
from .dsl import WorkflowStep

logger = logging.getLogger("agentos.worker_observability")


# ── Public helpers ──────────────────────────────────────────────────────────


def enrich_step_span(
    otel_span: Any,
    *,
    step: WorkflowStep,
    run_id: str,
    workflow_id: str | None = None,
    vars_: dict[str, Any] | None = None,
    skill_type: str | None = None,
) -> None:
    """Populate Phase 4D span attributes from a workflow step.

    Looks up the WorkerRegistry to enrich with worker-scoped attrs.
    Best-effort: never raises.
    """
    if otel_span is None:
        return
    try:
        _set(otel_span, "run_id", run_id)
        if workflow_id:
            _set(otel_span, "workflow.id", workflow_id)
        _set(otel_span, "step.id", step.id)
        _set(otel_span, "step.kind", step.type or "")
        if skill_type:
            _set(otel_span, "worker.kind", skill_type)
            _fam = skill_type_to_family(skill_type)
            if _fam is not None:
                _set(otel_span, "worker.family", _fam.value)

        # tool.name = activity or capability (whichever resolves first)
        tool_name = step.activity or step.capability
        if tool_name:
            _set(otel_span, "tool.name", tool_name)

        # tenant + task from vars (set by API layer when available)
        if vars_:
            tenant = _tenant_from_vars(vars_)
            if tenant:
                _set(otel_span, "tenant.id", tenant)
            task_id = vars_.get("task_id") or vars_.get("task", {}).get("id") if isinstance(vars_.get("task"), dict) else vars_.get("task_id")
            if task_id:
                _set(otel_span, "task.id", task_id)

        # Look up registry by step.activity or step.capability for full spec
        spec = _lookup_skill_spec(step)
        if spec is not None:
            _set(otel_span, "worker.id", spec.worker_id)
            _set(otel_span, "worker.version", spec.version)
            _set(otel_span, "worker.risk_level", spec.risk_level)
            if spec.owner_role:
                _set(otel_span, "worker.owner_role", spec.owner_role)
            # Override worker.kind/family with the registry value. The skill_type is
            # the SoT (AgentKind removed); worker.kind now carries the skill_type string
            # and worker.family is derived from it.
            _skill_type = getattr(spec, "skill_type", "") or ""
            _set(otel_span, "worker.kind", _skill_type)
            _fam = skill_type_to_family(_skill_type)
            if _fam is not None:
                _set(otel_span, "worker.family", _fam.value)
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("enrich_step_span swallowed: %s", exc)


def enrich_governance_span(otel_span: Any, *, decision: dict[str, Any]) -> None:
    """Populate Phase 4D policy.* span attributes from a PolicyDecision dict.

    ``decision`` is the ``outputs`` dict returned by GovernanceWorker (keys:
    ``effect``, ``policy_name``, ``policy_version``, ``accountable_role``,
    ``reason``). Best-effort: never raises.
    """
    if otel_span is None or not decision:
        return
    try:
        effect = decision.get("effect")
        if effect:
            _set(otel_span, "policy.decision.effect", str(effect))
        name = decision.get("policy_name")
        if name:
            _set(otel_span, "policy.decision.policy_name", str(name))
        version = decision.get("policy_version")
        if version is not None:
            # Accept both int and str — coerce to str for cardinality safety.
            _set(otel_span, "policy.decision.policy_version", str(version))
        role = decision.get("accountable_role")
        if role:
            _set(otel_span, "policy.decision.accountable_role", str(role))
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("enrich_governance_span swallowed: %s", exc)


# ── Internals ───────────────────────────────────────────────────────────────


def _set(otel_span: Any, key: str, value: Any) -> None:
    """Safely call set_attribute, skipping None / unsupported types."""
    if value is None:
        return
    # OTel set_attribute accepts str/bool/int/float and sequences thereof.
    if isinstance(value, (str, bool, int, float)):
        otel_span.set_attribute(key, value)
        return
    try:
        otel_span.set_attribute(key, str(value))
    except Exception:  # pragma: no cover - defensive
        pass


def _lookup_skill_spec(step: WorkflowStep) -> Any:
    """Best-effort WorkerRegistry lookup; returns None on any failure."""
    try:
        from .workers.registry import worker_registry

        # 1) prefer explicit candidate_workers[0] when present (v2 DSL)
        if step.candidate_workers:
            for aid in step.candidate_workers:
                spec = worker_registry.lookup(aid)
                if spec is not None:
                    return spec

        # 2) lookup by capability (registered via Capability.name)
        if step.capability:
            matches = worker_registry.find_by_capability(step.capability)
            if matches:
                return matches[0]

        # 3) lookup by activity name (back-compat)
        if step.activity:
            spec = worker_registry.find_by_activity(step.activity)
            if spec is not None:
                return spec

        # 4) lookup by step.id (last resort — handles governance_gate etc.)
        return worker_registry.lookup(step.id)
    except Exception as exc:
        logger.debug("worker_registry lookup failed for step %s: %s", step.id, exc)
        return None


def _tenant_from_vars(vars_: dict[str, Any]) -> str | None:
    """Extract a tenant id from the run vars context.

    Looks at common keys without enforcing a particular shape so the helper
    keeps working as multi-tenancy lands (see Phase 4B+).
    """
    for key in ("tenant_id", "tenant", "org_id", "organization_id"):
        value = vars_.get(key)
        if isinstance(value, str) and value:
            return value
        if isinstance(value, dict):
            inner = value.get("id") or value.get("tenant_id")
            if isinstance(inner, str) and inner:
                return inner
    return None
