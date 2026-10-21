"""Activity-only trial execution and DataFrame boundary parity (RD-12/RD-17)."""
from __future__ import annotations

from contextlib import contextmanager

import pandas as pd


class _Connection:
    def __init__(self) -> None:
        self.rollbacks = 0

    def rollback(self) -> None:
        self.rollbacks += 1


class _Store:
    def __init__(self) -> None:
        self.connection = _Connection()

    @contextmanager
    def _conn(self):
        yield self.connection


def _activity_team_and_graph():
    team = {"skills": [
        {"id": "register", "name": "Register", "config_draft": {"portal": "p"}},
        {"id": "read", "name": "Read", "config_draft": {}},
        {"id": "consume", "name": "Consume", "config_draft": {}},
    ]}
    graph = {
        "nodes": [
            {"id": "register", "data": {"_activity": "trial_register", "_inputs": {}}},
            {"id": "read", "data": {
                "_activity": "trial_read",
                "_inputs": {"dataset_id": "${register.dataset_id}"},
            }},
            {"id": "consume", "data": {
                "_activity": "trial_consume",
                "_inputs": {"frame": "${read.frame}"},
            }},
        ],
        "edges": [
            {"source": "register", "target": "read"},
            {"source": "read", "target": "consume"},
        ],
    }
    return team, graph


def test_mode_b_activity_chain_uses_one_uow_runtime_id_and_rolls_back(monkeypatch):
    from services.runtime import activities
    from services.runtime.ai.trial_activity import run_trial_with_optional_sandbox
    from services.runtime.ai.trial_runner import run_real_trial

    seen_connections = []
    seen_as_of = []

    async def register(ctx, **_kwargs):
        seen_connections.append(ctx["activity_uow"].connection)
        seen_as_of.append(ctx["now"])
        return {"dataset_id": "runtime-generated-id"}

    async def read(ctx, *, dataset_id, **_kwargs):
        seen_connections.append(ctx["activity_uow"].connection)
        seen_as_of.append(ctx["now"])
        assert dataset_id == "runtime-generated-id"
        return {"frame": pd.DataFrame({"amount": [10, 20]})}

    async def consume(ctx, *, frame, **_kwargs):
        seen_connections.append(ctx["activity_uow"].connection)
        seen_as_of.append(ctx["now"])
        assert isinstance(frame, pd.DataFrame)
        assert frame["amount"].sum() == 30
        return {"total": 30}

    monkeypatch.setitem(activities.REGISTRY, "trial_register", register)
    monkeypatch.setitem(activities.REGISTRY, "trial_read", read)
    monkeypatch.setitem(activities.REGISTRY, "trial_consume", consume)
    store = _Store()
    team, graph = _activity_team_and_graph()

    result = run_trial_with_optional_sandbox(
        run_real_trial, team, graph, mode="B", store=store,
        run_id="trial-1", tenant_id="tenant-1",
    )

    assert result["data"]["real_pass"] is True
    assert [r["mode"] for r in result["data"]["results"]] == ["executed"] * 3
    assert seen_connections == [store.connection] * 3
    assert len(seen_as_of) == 3 and len(set(seen_as_of)) == 1
    assert store.connection.rollbacks == 1


def test_mode_b_activity_failure_is_red_and_still_rolls_back(monkeypatch):
    from services.runtime import activities
    from services.runtime.ai.trial_activity import run_trial_with_optional_sandbox
    from services.runtime.ai.trial_runner import run_real_trial

    async def broken(_ctx, **_kwargs):
        raise ValueError("invalid dataset")

    monkeypatch.setitem(activities.REGISTRY, "trial_register", broken)
    store = _Store()
    team, graph = _activity_team_and_graph()
    result = run_trial_with_optional_sandbox(
        run_real_trial, team, graph, mode="B", store=store,
        run_id="trial-2", tenant_id="tenant-1",
    )

    assert result["data"]["overall_status"] == "fail"
    assert result["data"]["real_pass"] is False
    assert store.connection.rollbacks == 1


def test_dataset_read_frame_has_local_temporal_consumer_parity():
    from services.runtime.specs.interpreter import _records_to_frame
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    local = pd.DataFrame({"id": ["A", "B"], "amount": [10, 20]})
    receipt = {"frame": local, "dataset_id": "runtime-id", "rows_read": 2}
    temporal_wire = jsonsafe_outputs(receipt)
    temporal = _records_to_frame(temporal_wire["frame"])

    assert isinstance(temporal, pd.DataFrame)
    pd.testing.assert_frame_equal(temporal, local)
    assert temporal_wire["dataset_id"] == receipt["dataset_id"]


def test_empty_dataset_read_frame_keeps_columns_across_temporal_boundary():
    from services.runtime.specs.interpreter import _records_to_frame
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    local = pd.DataFrame(columns=["business_date", "amount"])
    temporal = _records_to_frame(jsonsafe_outputs({"frame": local})["frame"])
    pd.testing.assert_frame_equal(temporal, local)


def test_mode_a_dataset_source_publishes_downstream_fixture_without_db():
    from services.runtime.ai.trial_activity import (
        TrialActivityStep, execute_sample_activity_skill,
    )

    expected = pd.DataFrame({"merchant": ["A"], "amount": [10]})
    blackboard = {}
    outcome = execute_sample_activity_skill(
        {"name": "Reader"}, "read",
        TrialActivityStep("dataset_read", {}, {"dataset_ref": {"mode": "catalog", "dataset_id": "d"}, "period": "mtd"}),
        candidate_fixtures=[{"inputs": {"frame": expected}}], blackboard=blackboard,
        run_id="trial", tenant_id="tenant", activity_now=pd.Timestamp("2026-09-09", tz="UTC"),
    )
    assert outcome and outcome[0]["status"] == "simulated"
    pd.testing.assert_frame_equal(blackboard["read"]["frame"], expected)
    assert blackboard["read"] == {
        **blackboard["read"], "period_start": "2026-09-01", "period_end": "2026-09-09",
        "version_policy": "latest_then_active", "tenant_id": "tenant", "run_id": "trial",
        "redaction_applied": False, "pii_columns": [], "pii_policy_verified": False,
    }


def test_mode_a_dataset_store_coverage_drives_read_completeness():
    from services.runtime.ai.trial_activity import (
        TrialActivityStep, execute_sample_activity_skill,
    )

    blackboard = {"date_range": {"from": "2026-09-07", "to": "2026-09-09"}}
    stored = execute_sample_activity_skill(
        {"name": "Store"}, "store",
        TrialActivityStep(
            "dataset_store", {},
            {"business_date_field": "day", "coverage_mode": "run_input_range"},
        ),
        candidate_fixtures=[], blackboard=blackboard, run_id="trial",
        tenant_id="tenant", activity_now=pd.Timestamp("2026-09-09", tz="UTC"),
    )
    assert stored and stored[1] is True
    assert blackboard["covered_dates_count"] == 3

    read = execute_sample_activity_skill(
        {"name": "Read"}, "read",
        TrialActivityStep(
            "dataset_read", {},
            {"dataset_ref": {"mode": "upstream", "from_step": "store"}, "period": "wtd"},
        ),
        candidate_fixtures=[], blackboard=blackboard, run_id="trial",
        tenant_id="tenant", activity_now=pd.Timestamp("2026-09-09", tz="UTC"),
    )
    assert read and read[1] is True
    assert blackboard["read"]["missing_dates"] == []


def test_mode_a_dataset_read_is_red_when_synthetic_coverage_has_a_gap():
    from services.runtime.ai.trial_activity import (
        TrialActivityStep, execute_sample_activity_skill,
    )

    outcome = execute_sample_activity_skill(
        {"name": "Read"}, "read",
        TrialActivityStep(
            "dataset_read", {},
            {"dataset_ref": {"mode": "catalog", "dataset_id": "d"}, "period": "wtd"},
        ),
        candidate_fixtures=[],
        blackboard={"daily_coverage": [
            {"business_date": "2026-09-07"}, {"business_date": "2026-09-09"},
        ]},
        run_id="trial", tenant_id="tenant",
        activity_now=pd.Timestamp("2026-09-09", tz="UTC"),
    )
    assert outcome and outcome[1] is False
    assert "2026-09-08" in outcome[0]["output_summary"]


def test_mode_a_dataset_read_bad_period_is_a_step_error_not_a_crash():
    # TD-0501: an invalid ``period`` used to raise ValueError out of the trial (only the
    # dataset_store branch caught it). Every sample branch now yields one error envelope.
    from services.runtime.ai.trial_activity import (
        TrialActivityStep, execute_sample_activity_skill,
    )

    outcome = execute_sample_activity_skill(
        {"name": "Read"}, "read",
        TrialActivityStep("dataset_read", {}, {"dataset_ref": {"mode": "catalog"},
                                               "period": "quarter_bogus"}),
        candidate_fixtures=[], blackboard={}, run_id="trial", tenant_id="tenant",
        activity_now=pd.Timestamp("2026-09-09", tz="UTC"),
    )
    assert outcome is not None
    envelope, ok = outcome
    assert ok is False
    assert envelope["status"] == "error" and envelope["error"] == "ValueError"
    assert "invalid period" in envelope["output_summary"]
