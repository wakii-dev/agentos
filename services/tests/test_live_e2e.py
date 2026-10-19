"""Tests for live E2E wiring — verifies template guard logic and resolve_inputs merge."""
from __future__ import annotations

import json
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from services.runtime.dsl import load_workflow
from services.runtime.executor import Executor, _eval_guard
from services.runtime.session_vault import SessionVault
from services.runtime.activities.live_fetch import fetch_bi_source, fetch_cqt_sources, resolve_tax_inputs


TEMPLATE = Path(__file__).resolve().parents[2] / "templates" / "finance.tax_reconciliation.v1.json"


@pytest.fixture
def store(pg_store):
    # PG-only harness: real PgStore on an isolated cloned cluster-PG DB.
    return pg_store


@pytest.fixture
def vault(tmp_path):
    v = SessionVault(tmp_path / "vault")
    v.put("live-session", json.dumps({"cookies": [{"name": "sid", "value": "abc"}]}).encode(), actor="tester")
    return v


@pytest.fixture
def executor(tmp_path, store):
    return Executor(store, tmp_path / "workspaces")


class TestGuardLogic:
    def test_live_mode_false_skips_fetch(self):
        """Guard 'live_mode == true' evaluates false when live_mode is False."""
        vars_ = {"live_mode": False}
        assert _eval_guard("live_mode == true", vars_) is False

    def test_live_mode_true_passes_guard(self):
        """Guard passes when live_mode is True."""
        vars_ = {"live_mode": True}
        assert _eval_guard("live_mode == true", vars_) is True


class TestTemplateStructure:
    def test_template_loads(self):
        wf = load_workflow(TEMPLATE)
        assert wf.id == "finance.tax_reconciliation.v1"

    def test_fetch_source_steps_have_guard(self):
        wf = load_workflow(TEMPLATE)
        fetch_steps = [s for s in wf.steps if s.id.startswith("fetch_")]
        assert {s.activity for s in fetch_steps} == {
            "fetch_cqt_sources",
            "fetch_bi_source",
            "fetch_einvoice_sources",
        }
        assert all(s.guard == "live_mode == true" for s in fetch_steps)

    def test_resolve_inputs_step_exists(self):
        wf = load_workflow(TEMPLATE)
        resolve_step = next(s for s in wf.steps if s.id == "resolve_inputs")
        assert resolve_step.activity == "resolve_tax_inputs"

    def test_fetch_before_transform(self):
        wf = load_workflow(TEMPLATE)
        ids = [s.id for s in wf.steps]
        assert ids.index("fetch_cqt_sources") < ids.index("transform_cqt")
        assert ids.index("fetch_einvoice_sources") < ids.index("fetch_bi_source")
        assert ids.index("fetch_bi_source") < ids.index("transform_bi")
        assert ids.index("resolve_inputs") < ids.index("transform_cqt")


class TestResolveInputsMerge:
    @pytest.mark.asyncio
    async def test_uploaded_wins(self):
        ctx = {"run_id": "r1", "workspace": "/tmp", "store": None}
        result = await resolve_tax_inputs(
            ctx, run_id="r1",
            inputs={"cqt_files": ["/up/cqt.xlsx"], "bi_file": "/up/bi.csv"},
            fetched_sources={"cqt_files": ["/fetched/cqt.xlsx"], "bi_file": "/fetched/bi.csv"},
        )
        assert result["cqt_files"] == ["/up/cqt.xlsx"]
        assert result["bi_file"] == "/up/bi.csv"
        assert result["source"] == "uploaded"

    @pytest.mark.asyncio
    async def test_fetched_fallback(self):
        ctx = {"run_id": "r2", "workspace": "/tmp", "store": None}
        result = await resolve_tax_inputs(
            ctx, run_id="r2", inputs={},
            fetched_sources={"cqt_files": ["/fetched/cqt.xlsx"], "bi_file": "/fetched/bi.csv"},
        )
        assert result["cqt_files"] == ["/fetched/cqt.xlsx"]
        assert result["bi_file"] == "/fetched/bi.csv"
        assert result["source"] == "fetched"

    @pytest.mark.asyncio
    async def test_empty_sources(self):
        ctx = {"run_id": "r3", "workspace": "/tmp", "store": None}
        result = await resolve_tax_inputs(ctx, run_id="r3", inputs={}, fetched_sources={})
        assert result["cqt_files"] == []
        assert result["bi_file"] is None


class TestLiveE2EExecution:
    @pytest.mark.asyncio
    async def test_live_mode_false_skips_fetch_step(self, executor, store):
        """With live_mode=false, fetch_sources step is skipped."""
        wf = load_workflow(TEMPLATE)
        # PG enforces runs.workflow_id → workflows.id FK (SQLite ignored it):
        # seed the workflow parent before run_sync/create_run.
        with store._conn() as c:
            c.execute(
                "INSERT INTO workflows (id, name, status) VALUES (%s,%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                (wf.id, wf.id, "published"),
            )
        # Mock all activities to avoid real execution
        mock_activities = {
            "resolve_tax_inputs": AsyncMock(return_value={"cqt_files": ["/f.xlsx"], "bi_file": "/b.csv", "source": "uploaded"}),
            "transform_cqt": AsyncMock(return_value={"df_cqt": "mock"}),
            "transform_bi": AsyncMock(return_value={"df_bi": "mock"}),
            "detect_anomalies": AsyncMock(return_value={"gap_result": {}, "logic_result": {"total_flagged": 0}, "unissued_result": {}}),
            "reconcile_bi_cqt": AsyncMock(return_value={"recon_result": {}}),
            "write_reports": AsyncMock(return_value={"artifacts": []}),
        }
        with patch("services.runtime.executor.get_activity", side_effect=lambda n: mock_activities[n]):
            run_id = await executor.run_sync(
                wf,
                inputs={"chain": "fptshop", "tu_ngay": "01/01/2024", "den_ngay": "31/01/2024",
                        "cqt_files": ["/f.xlsx"], "bi_file": "/b.csv", "live_mode": False},
                initiator="tester",
            )
        # Live fetch activities should NOT have been called.
        assert "fetch_cqt_sources" not in mock_activities or not mock_activities.get("fetch_cqt_sources", AsyncMock()).called
        assert "fetch_bi_source" not in mock_activities or not mock_activities.get("fetch_bi_source", AsyncMock()).called
        run = store.get_run(run_id)
        assert run["status"] == "succeeded"

    @pytest.mark.asyncio
    async def test_live_mode_true_runs_fetch(self, executor, store, vault):
        """With live_mode=true, fetch_sources step runs and produces evidence."""
        wf = load_workflow(TEMPLATE)
        # PG enforces runs.workflow_id → workflows.id FK: seed the parent first.
        with store._conn() as c:
            c.execute(
                "INSERT INTO workflows (id, name, status) VALUES (%s,%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                (wf.id, wf.id, "published"),
            )
        mock_activities = {
            "fetch_cqt_sources": AsyncMock(return_value={"cqt_files": ["/fetched/cqt.xlsx"]}),
            "fetch_bi_source": AsyncMock(return_value={"bi_file": "/fetched/bi.csv"}),
            "fetch_einvoice_sources": AsyncMock(return_value={"einvoice_results": None}),
            "resolve_tax_inputs": AsyncMock(return_value={"cqt_files": ["/fetched/cqt.html"], "bi_file": "/fetched/bi.html", "source": "fetched"}),
            "transform_cqt": AsyncMock(return_value={"df_cqt": "mock"}),
            "transform_bi": AsyncMock(return_value={"df_bi": "mock"}),
            "detect_anomalies": AsyncMock(return_value={"gap_result": {}, "logic_result": {"total_flagged": 0}, "unissued_result": {}}),
            "reconcile_bi_cqt": AsyncMock(return_value={"recon_result": {}}),
            "write_reports": AsyncMock(return_value={"artifacts": []}),
        }
        with patch("services.runtime.executor.get_activity", side_effect=lambda n: mock_activities[n]):
            run_id = await executor.run_sync(
                wf,
                inputs={"chain": "fptshop", "tu_ngay": "01/01/2024", "den_ngay": "31/01/2024",
                        "live_mode": True, "session_key": "live-session",
                        "date_range": {"from": "2024-01-01", "to": "2024-01-31"}},
                initiator="tester",
            )
        mock_activities["fetch_cqt_sources"].assert_called_once()
        mock_activities["fetch_bi_source"].assert_called_once()
        mock_activities["fetch_einvoice_sources"].assert_called_once()
        run = store.get_run(run_id)
        assert run["status"] == "succeeded"
