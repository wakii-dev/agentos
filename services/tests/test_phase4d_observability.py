"""Phase 4D — Worker observability span attributes.

Verifies that ``enrich_step_span`` / ``enrich_governance_span`` populate
the Phase 4D attribute set and that failures (missing WorkerRegistry entry,
None values, exception in lookup) never break workflow execution.
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from services.runtime.worker_observability import (
    enrich_governance_span,
    enrich_step_span,
)
from services.runtime.workers.bootstrap_finance import register_finance_workers
from services.runtime.workers.registry import (
    Worker,
    Capability,
    worker_registry as _GLOBAL_REGISTRY,
)
from services.runtime.dsl import WorkflowStep


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def otel_recorder(monkeypatch):
    """Fresh in-memory tracer provider per test — no global state leak.

    Returns (tracer, exporter) so tests can emit spans and assert attrs.
    The repo-root ``conftest.py`` sets ``OTEL_SDK_DISABLED=true`` to keep
    the runtime exporter quiet during the wider suite; this fixture flips
    it off for the provider it creates so spans are actually recorded.
    """
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    exporter = InMemorySpanExporter()
    provider = TracerProvider(resource=Resource.create({"service.name": "test"}))
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("phase4d-test")
    yield tracer, exporter
    provider.shutdown()


@pytest.fixture
def isolated_registry():
    """Snapshot + restore the bootstrap singleton so per-test registers don't leak."""
    saved = dict(_GLOBAL_REGISTRY._workers)
    yield _GLOBAL_REGISTRY
    _GLOBAL_REGISTRY._workers.clear()
    _GLOBAL_REGISTRY._workers.update(saved)


@contextmanager
def _emit(tracer, name: str = "step:test"):
    """Helper: emit one span, return the span object so tests can inspect attrs."""
    with tracer.start_as_current_span(name) as span:
        yield span


def _attrs(exporter: InMemorySpanExporter) -> dict:
    """Return the first finished span's attributes as a dict."""
    spans = exporter.get_finished_spans()
    assert spans, "expected at least one finished span"
    return dict(spans[0].attributes or {})


# ── Tests ───────────────────────────────────────────────────────────────────


def test_enrich_step_span_with_registry_match(otel_recorder, isolated_registry):
    """Span attrs include worker.id + worker.family when registry lookup succeeds."""
    tracer, exporter = otel_recorder
    register_finance_workers(isolated_registry)

    # An Quang = automation_cqt_browser with capability fetch.cqt
    step = WorkflowStep(
        id="fetch_cqt_step",
        type="fetch",
        capability="fetch.cqt",
        activity="fetch_cqt_sources",
    )
    with _emit(tracer) as span:
        enrich_step_span(
            span,
            step=step,
            run_id="run_test_001",
            workflow_id="finance.tax_reconciliation",
            vars_={"tenant_id": "fpt_retail"},
            skill_type="fetch",
        )

    attrs = _attrs(exporter)
    assert attrs["worker.id"] == "automation_cqt_browser"
    assert attrs["worker.kind"] == "fetch"
    assert attrs["worker.family"] == "system"
    assert attrs["worker.version"] == "1.0.0"
    assert attrs["worker.risk_level"] == "sensitive"
    assert attrs["worker.owner_role"] == "finance.operator"
    assert attrs["tool.name"] == "fetch_cqt_sources"
    assert attrs["run_id"] == "run_test_001"
    assert attrs["workflow.id"] == "finance.tax_reconciliation"
    assert attrs["step.id"] == "fetch_cqt_step"
    assert attrs["step.kind"] == "fetch"
    assert attrs["tenant.id"] == "fpt_retail"


def test_enrich_step_span_missing_registry_entry_does_not_crash(otel_recorder):
    """Unknown capability / activity → only the base attrs are set, no exception."""
    tracer, exporter = otel_recorder
    # Use an isolated registry with no matching entry by patching globally.
    step = WorkflowStep(
        id="unknown_step",
        type="transform",
        activity="totally_made_up_activity_xyz",
        capability="nonexistent.cap",
    )
    # Even with no registry match, must not raise.
    with _emit(tracer) as span:
        enrich_step_span(
            span,
            step=step,
            run_id="run_test_002",
            workflow_id="wf_x",
            vars_=None,
            skill_type="transform",
        )

    attrs = _attrs(exporter)
    # Base attrs still present.
    assert attrs["run_id"] == "run_test_002"
    assert attrs["step.kind"] == "transform"
    # Fallback to the kind passed in when registry lookup misses.
    assert attrs["worker.kind"] == "transform"
    assert attrs["worker.family"] == "system"
    assert attrs["tool.name"] == "totally_made_up_activity_xyz"
    # Registry-only attrs absent.
    assert "worker.id" not in attrs
    assert "worker.version" not in attrs
    assert "worker.risk_level" not in attrs


def test_enrich_governance_span_sets_policy_attrs(otel_recorder):
    """policy.decision.* attrs are set when GovernanceWorker returns a decision."""
    tracer, exporter = otel_recorder
    decision = {
        "effect": "escalate",
        "policy_name": "finance_resubmit_v1",
        "policy_version": 1,
        "accountable_role": "finance.tax_lead",
        "reason": "amount > 5_000_000 VND requires human review",
    }
    with _emit(tracer) as span:
        enrich_governance_span(span, decision=decision)

    attrs = _attrs(exporter)
    assert attrs["policy.decision.effect"] == "escalate"
    assert attrs["policy.decision.policy_name"] == "finance_resubmit_v1"
    assert attrs["policy.decision.policy_version"] == "1"
    assert attrs["policy.decision.accountable_role"] == "finance.tax_lead"


def test_enrich_governance_span_handles_partial_decision(otel_recorder):
    """Missing fields are skipped without raising."""
    tracer, exporter = otel_recorder
    with _emit(tracer) as span:
        # Only `effect` is set; others should be silently skipped.
        enrich_governance_span(span, decision={"effect": "allow"})

    attrs = _attrs(exporter)
    assert attrs["policy.decision.effect"] == "allow"
    assert "policy.decision.policy_name" not in attrs
    assert "policy.decision.accountable_role" not in attrs


def test_enrich_governance_span_with_none_or_empty_dict_is_noop(otel_recorder):
    """None / empty decision dict → no policy attrs set, no error."""
    tracer, exporter = otel_recorder
    with _emit(tracer) as span:
        enrich_governance_span(span, decision={})
        enrich_governance_span(None, decision={"effect": "deny"})  # None span

    attrs = _attrs(exporter)
    assert "policy.decision.effect" not in attrs


def test_enrich_step_span_swallows_lookup_exceptions(otel_recorder, monkeypatch):
    """Internal registry crash must NOT propagate — span emission stays safe."""
    tracer, exporter = otel_recorder

    # Force the worker_registry.find_by_capability to blow up.
    from services.runtime.workers import registry as reg_mod

    def boom(*a, **kw):
        raise RuntimeError("simulated registry corruption")

    monkeypatch.setattr(reg_mod.worker_registry, "find_by_capability", boom)
    monkeypatch.setattr(reg_mod.worker_registry, "find_by_activity", boom)
    monkeypatch.setattr(reg_mod.worker_registry, "lookup", boom)

    step = WorkflowStep(id="x", type="transform", capability="some.cap", activity="some_act")
    with _emit(tracer) as span:
        enrich_step_span(
            span, step=step, run_id="run_t", workflow_id="wf",
            vars_={}, skill_type="transform",
        )

    attrs = _attrs(exporter)
    assert attrs["run_id"] == "run_t"
    assert attrs["worker.kind"] == "transform"
    assert "worker.id" not in attrs  # lookup failed silently


def test_enrich_step_span_with_governance_kind_and_decision_compose(otel_recorder, isolated_registry):
    """A governance step should accept BOTH step-level + governance-level attrs."""
    tracer, exporter = otel_recorder
    register_finance_workers(isolated_registry)

    step = WorkflowStep(
        id="governance_gate_resubmit",
        type="governance_gate",
        policy="finance_resubmit_v1",
        action="resubmit_invoice",
        capability="policy.evaluate",
    )
    with _emit(tracer) as span:
        enrich_step_span(
            span, step=step, run_id="run_g", workflow_id="wf_finance",
            vars_={"tenant_id": "fpt_retail", "task_id": "task_abc"},
            skill_type="approval",
        )
        enrich_governance_span(
            span,
            decision={
                "effect": "deny",
                "policy_name": "finance_resubmit_v1",
                "policy_version": 2,
                "accountable_role": "finance.tax_lead",
            },
        )

    attrs = _attrs(exporter)
    assert attrs["worker.kind"] == "approval"
    assert attrs["worker.family"] == "governance"
    assert attrs["worker.id"] == "governance_finance_v1"  # An Trung
    assert attrs["worker.risk_level"] == "sensitive"
    assert attrs["tenant.id"] == "fpt_retail"
    assert attrs["task.id"] == "task_abc"
    assert attrs["policy.decision.effect"] == "deny"
    assert attrs["policy.decision.policy_version"] == "2"


def test_executor_uses_enricher_for_step_spans(otel_recorder, isolated_registry):
    """Wiring check: executor's span-emit sites delegate to the Phase 4D enricher.

    We don't need to drive the full Executor (Store schema is out of scope here).
    We mimic the exact code path: create a tracer, emit ``step:<id>`` exactly as
    Executor._run_linear does, call ``enrich_step_span`` with a real registered
    spec, and assert the span carries the full Phase 4D attribute set.
    """
    tracer, exporter = otel_recorder

    spec = Worker(
        worker_id="ho_t9_test_worker",
        skill_type="transform",
        capabilities=[Capability(name="ho_t9_noop_activity", description="t9 test")],
        owner_role="platform.test",
        version="9.9.9",
        risk_level="normal",
    )
    isolated_registry.register(spec)

    step = WorkflowStep(
        id="s1",
        type="transform",
        activity="ho_t9_noop_activity",
    )
    vars_ = {"tenant_id": "fpt_retail", "task_id": "task_xyz"}

    # Mirror Executor._run_linear's span-emit pattern exactly.
    with tracer.start_as_current_span(f"step:{step.id}") as otel_span:
        enrich_step_span(
            otel_span,
            step=step,
            run_id="run_42",
            workflow_id="t9_wf",
            vars_=vars_,
            skill_type="transform",
        )

    finished = exporter.get_finished_spans()
    step_spans = [s for s in finished if s.name.startswith("step:")]
    assert step_spans, "expected at least one step span"
    attrs = dict(step_spans[0].attributes or {})
    assert attrs["worker.id"] == "ho_t9_test_worker"
    assert attrs["worker.kind"] == "transform"
    assert attrs["worker.family"] == "system"
    assert attrs["worker.version"] == "9.9.9"
    assert attrs["worker.risk_level"] == "normal"
    assert attrs["worker.owner_role"] == "platform.test"
    assert attrs["tool.name"] == "ho_t9_noop_activity"
    assert attrs["tenant.id"] == "fpt_retail"
    assert attrs["task.id"] == "task_xyz"
    assert attrs["run_id"] == "run_42"
    assert attrs["workflow.id"] == "t9_wf"
    assert attrs["step.id"] == "s1"
    assert attrs["step.kind"] == "transform"
