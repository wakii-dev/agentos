from decimal import Decimal

import pandas as pd
import pytest

from services.runtime.reconciliation.cursor import (
    InvalidCursor, RowPosition, decode_cursor, derive_cursor_secret, encode_cursor,
)
from services.runtime.reconciliation.projector import (
    ProjectionInputError, project_reconciliation, projection_requested,
)
from services.runtime.reconciliation.hook import (
    persist_reconciliation_projections, persist_step_reconciliation,
)
from services.runtime.reconciliation.provenance import (
    ATTR_KEY, aggregate_lineage, attach_source_rows, derive_lineage,
    lineage_rows, strip_lineage, union_lineage,
)


def test_finance_domain_multi_measure_summary_and_masked_provenance():
    frame = pd.DataFrame([
        {"invoice": "INV-001", "net_left": "10.10", "net_right": "10.00", "tax_left": 1, "tax_right": 1, "_match": "mismatch"},
        {"invoice": "INV-002", "net_left": 20, "net_right": 20, "tax_left": 2, "tax_right": 2, "_match": "match"},
        {"invoice": "INV-003", "net_left": 5, "net_right": None, "tax_left": 0.5, "tax_right": None, "_match": "missing_right"},
    ])
    frame = attach_source_rows(frame, source_id="src-a", source_file="C:/private/source.xlsx", sheet="Data", first_row_number=2)
    result = project_reconciliation(
        step_id="reconcile-1", frame=frame, key_fields=["invoice"],
        compare_fields=["net", "tax"], expected_periods=["2026-08", "2026-09"],
        present_periods=["2026-09"],
    )
    summary = result.reconciliations[0].summary
    assert summary.totals["net"].left == Decimal("35.10")
    assert summary.totals["net"].difference == Decimal("5.10")
    assert summary.allocated.row_count == 1
    assert summary.unallocated.left.row_count == 1
    assert summary.unexplained_diff.row_count == 1
    assert result.reconciliations[0].coverage.missing_periods == ["2026-08"]
    assert result.rows[0].key["invoice"] == "***002"
    assert result.rows[0].provenance.sources[0].source_file == "source.xlsx"


def test_inventory_domain_proves_generic_fields_and_unknown_coverage():
    frame = pd.DataFrame([
        {"sku": "A", "quantity_left": 4, "quantity_right": 4, "_match": "match"},
        {"sku": "B", "quantity_left": None, "quantity_right": 7, "_match": "missing_left"},
    ])
    result = project_reconciliation(
        step_id="stock-check", frame=frame, key_fields=["sku"], compare_fields=["quantity"]
    )
    assert result.reconciliations[0].coverage.status == "unknown"
    assert result.reconciliations[0].summary.unallocated.right.row_count == 1
    assert [row.status for row in result.rows] == ["match", "missing_left"]
    assert result.rows[0].key["sku"] == "***A"


def test_projection_fails_loud_on_invalid_structured_output():
    with pytest.raises(ProjectionInputError, match="missing columns"):
        project_reconciliation(
            step_id="r", frame=pd.DataFrame([{"id": 1, "_match": "match"}]),
            key_fields=["id"], compare_fields=["amount"],
        )


def test_provenance_filter_derive_union_aggregate_and_strip():
    left = attach_source_rows(pd.DataFrame({"id": [1, 2]}), source_id="left")
    right = attach_source_rows(pd.DataFrame({"id": [1]}), source_id="right")
    derived = derive_lineage(left, left.loc[[1]].assign(double=4))
    assert lineage_rows(derived)[0].sources[0].row_number == 2
    merged = union_lineage(lineage_rows(left)[0], lineage_rows(right)[0])
    aggregate = aggregate_lineage([merged, lineage_rows(left)[1]], max_sources=2)
    assert aggregate.matched_count == 3
    assert aggregate.truncated is True
    assert ATTR_KEY not in strip_lineage(derived).attrs


def test_cursor_is_round_trip_and_tamper_evident():
    position = RowPosition(2, '["***001"]', "row-1")
    encoded = encode_cursor(position, b"test-secret")
    assert decode_cursor(encoded, b"test-secret") == position
    with pytest.raises(InvalidCursor):
        decode_cursor(encoded[:-1] + ("A" if encoded[-1] != "A" else "B"), b"test-secret")


def test_cursor_secret_is_domain_separated_from_configured_root():
    derived = derive_cursor_secret("storage-root-secret")
    assert derived != b"storage-root-secret"
    assert derived == derive_cursor_secret("storage-root-secret")
    assert derived != derive_cursor_secret("another-root-secret")


@pytest.mark.parametrize("inputs", [None, {}, {"_execution_options": {}}, {"_execution_options": {"reconciliation_projection": False}}])
def test_projection_option_is_fail_closed(inputs):
    assert projection_requested(inputs) is False
    assert projection_requested({"_execution_options": {"reconciliation_projection": True}}) is True


def test_projection_retry_reuses_ready_snapshot_without_downgrade():
    class ReadyRepo:
        def begin(self, _key):
            return {"status": "ready", "row_count": 7}

        def mark_ready(self, *_args):
            raise AssertionError("ready retry must not rewrite the projection")

        def mark_failed(self, *_args):
            raise AssertionError("ready retry must not downgrade the projection")

    from services.runtime.reconciliation.hook import persist_reconciliation_projections

    outcome = persist_reconciliation_projections(
        repository=ReadyRepo(), tenant_id="tenant-a", run_id="run-a",
        execution_step_id="step-a",
        operations=[{"id": "reconcile-a", "kind": "reconcile", "params": {}}],
        op_outputs={},
        run_inputs_snapshot={"_execution_options": {"reconciliation_projection": True}},
    )
    assert outcome.status == "ready"
    assert outcome.projected_steps == ("step-a:reconcile-a",)


class _Repository:
    def __init__(self):
        self.ready = []
        self.failed = []

    def begin(self, key):
        return {"status": "building"}

    def mark_ready(self, key, value):
        self.ready.append((key, value))
        return True

    def mark_failed(self, key, code):
        self.failed.append((key, code))
        return True


def test_hook_projects_all_reconcile_ops_and_keeps_core_outputs_untouched():
    repo = _Repository()
    frame = pd.DataFrame([{"id": "x", "amount_left": 2, "amount_right": 1, "_match": "mismatch"}])
    op_outputs = {"r1": frame, "transform": pd.DataFrame()}
    outcome = persist_reconciliation_projections(
        repository=repo, tenant_id="tenant", run_id="run", execution_step_id="agent",
        operations=[
            {"id": "r1", "kind": "reconcile", "params": {"key": ["id"], "compare_fields": ["amount"]}},
            {"id": "transform", "kind": "transform", "params": {}},
        ], op_outputs=op_outputs,
        run_inputs_snapshot={"_execution_options": {"reconciliation_projection": True}},
    )
    assert outcome.status == "ready"
    assert outcome.projected_steps == ("agent:r1",)
    assert len(repo.ready) == 1
    assert op_outputs["r1"] is frame


def test_hook_marks_typed_projection_failure_and_returns_degraded():
    repo = _Repository()
    outcome = persist_reconciliation_projections(
        repository=repo, tenant_id="tenant", run_id="run", execution_step_id="agent",
        operations=[{"id": "r1", "kind": "reconcile", "params": {"key": ["id"], "compare_fields": ["amount"]}}],
        op_outputs={"r1": pd.DataFrame([{"id": "x", "_match": "match"}])},
        run_inputs_snapshot={"_execution_options": {"reconciliation_projection": True}},
    )
    assert outcome.status == "degraded"
    assert repo.failed[0][1] == "invalid_projection"


def test_store_adapter_reads_authoritative_durable_snapshot(monkeypatch):
    class Store:
        dsn = "postgresql://unused"

        def get_run(self, run_id):
            return {
                "tenant_id": "tenant", "inputs": {
                    "_execution_options": {"reconciliation_projection": True},
                },
            }

    captured = {}

    def fake_persist(**kwargs):
        captured.update(kwargs)
        from services.runtime.reconciliation.hook import ProjectionTrustOutcome
        return ProjectionTrustOutcome("ready", ("agent:r1",))

    monkeypatch.setattr(
        "services.runtime.reconciliation.hook.persist_reconciliation_projections",
        fake_persist,
    )
    outcome = persist_step_reconciliation(
        store=Store(), run_id="run", execution_step_id="agent",
        operations=[{"id": "r1", "kind": "reconcile"}], op_outputs={},
    )
    assert outcome.status == "ready"
    assert captured["tenant_id"] == "tenant"
    assert captured["run_inputs_snapshot"]["_execution_options"]["reconciliation_projection"]


@pytest.mark.asyncio
async def test_shared_executor_calls_projection_before_output_copy(monkeypatch):
    import services.runtime.reconciliation.hook as hook_module
    import services.runtime.specs.interpreter as interpreter_module
    import services.runtime.specs.run_agent_spec_exec as execution_module

    frame = pd.DataFrame([
        {"id": "x", "amount_left": 1, "amount_right": 1, "_match": "match"},
    ])

    class Result:
        outputs = {"result": frame}
        op_outputs = {"r1": frame}
        warnings = []
        trace = []

    class Interpreter:
        async def run_agent_spec(self, *args, **kwargs):
            return Result()

    seen = {}

    def capture_hook(**kwargs):
        seen.update(kwargs)

    monkeypatch.setattr(interpreter_module, "Interpreter", Interpreter)
    monkeypatch.setattr(hook_module, "persist_step_reconciliation", capture_hook)
    monkeypatch.setattr(execution_module, "_record_invocation_start", lambda *a, **k: None)
    monkeypatch.setattr(execution_module, "_record_invocation_finish", lambda *a, **k: None)
    monkeypatch.setattr(execution_module, "_materialize_report_artifacts", lambda *a, **k: [])
    monkeypatch.setattr(
        "services.runtime.specs.upload_data.materialize_upload_inputs",
        lambda spec, inputs, **kwargs: inputs,
    )

    # The shared executor also runs the ER-3 unverified-question hook, which reads
    # ``store.get_run(run_id)`` to check the opt-in flags. A bare ``object()`` has no
    # ``get_run`` → AttributeError; a stub returning None makes the ER-3 hook a clean
    # no-op (opt-in absent) so this test stays focused on projection-before-copy order.
    class _NoQuestionsStore:
        dsn = None

        def get_run(self, run_id):
            return None

    output = await execution_module.execute_agent_spec_step(
        {"agent_id": "agent", "operations": [{"id": "r1", "kind": "reconcile"}]},
        {}, run_id="run", step_id="step", store=_NoQuestionsStore(), tenant_id="tenant",
    )
    assert output["result"] is frame
    assert seen["op_outputs"]["r1"] is frame
    assert seen["operations"][0]["kind"] == "reconcile"
