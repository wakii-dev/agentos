"""Acceptance e2e — drives the runtime over the published tax DSL with mock data.

Verifies all 6 Acceptance Criteria from the MVP plan in a single test.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from services.runtime import Executor, load_workflow
from services.runtime.bus import bus
from services.api.auth import login

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_full_acceptance(tmp_path, pg_store):
    # AC1 — login
    token = login("finance.lead", "demo")
    assert token["access_token"]
    assert "finance.tax_lead" in token["user"]["roles"]

    # Generate sample data
    sample_dir = tmp_path / "sample"
    sample_dir.mkdir()
    from services.tests.fixtures.generate_mock_data import generate_mock_data
    # One invoice with a logic error, so the resubmit approval gate (guard
    # ``logic_result.total_flagged > 0``) actually asks a human. With clean data the gate is
    # cleanly skipped and leaves NO approvals row (approval_skip, 2026-10-27) — AC5 then has
    # nothing to check (#1611).
    files = generate_mock_data(output_dir=str(sample_dir), logic_error_count=1)

    # AC2 — open template
    wf = load_workflow(ROOT / "templates" / "finance.tax_reconciliation.v1.json")
    assert wf.id == "finance.tax_reconciliation.v1"

    # AC3 — run pipeline
    store = pg_store
    # Seed the workflows FK parent (runs.workflow_id REFERENCES workflows(id)).
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                    "ON CONFLICT (id) DO NOTHING", (wf.id, wf.name))
    ex = Executor(store, tmp_path / "ws")
    run_id = await ex.start(wf, inputs={
        "chain": "fptshop",
        "tu_ngay": "07/05/2026",
        "den_ngay": "07/05/2026",
        "cqt_files": [str(files["cqt1"]), str(files["cqt2"])],
        "bi_file": str(files["bi"]),
    }, initiator="finance.lead")

    # Wait until either succeeded or awaiting approval
    run = None
    for _ in range(200):
        await asyncio.sleep(0.1)
        run = store.get_run(run_id)
        if run and run["status"] in ("awaiting_approval", "succeeded", "failed"):
            break
    assert run is not None
    assert run["status"] in ("awaiting_approval", "succeeded"), \
        f"unexpected: {run['status']}, error={run.get('error')}"

    # AC4 — 3 reports must exist as artifacts
    artifacts = store.list_artifacts(run_id)
    names = {a["name"] for a in artifacts}
    assert {"DS_HD_Lech", "HD_CQT_Loi", "HD_BCBH_Loi"}.issubset(names), \
        f"missing artifacts: {names}"
    for a in artifacts:
        if a["name"] in {"DS_HD_Lech", "HD_CQT_Loi", "HD_BCBH_Loi"}:
            assert Path(a["path"]).exists(), f"missing file for {a['name']}: {a['path']}"

    # AC5 — approval gate
    approvals = store.list_approvals(run_id=run_id)
    assert approvals, "expected at least one approval task"
    pending = [a for a in approvals if a["status"] == "pending"]
    if pending:
        appr_id = pending[0]["approval_id"]
        store.decide_approval(appr_id, "approved", decided_by="finance.approver",
                              comment="acceptance")
        await bus.signal(f"approval:{appr_id}",
                         {"status": "approved", "decided_by": "finance.approver"})
        # let it finish
        for _ in range(60):
            await asyncio.sleep(0.1)
            run = store.get_run(run_id)
            if run["status"] in ("succeeded", "failed"):
                break

    # AC6 — correlated audit/log/artifact
    audit = store.list_audit_for_run(run_id)
    types = {e["event_type"] for e in audit}
    assert {"run.created", "step.started", "step.succeeded", "artifact.created"}.issubset(types), \
        f"missing audit events: {types}"
    # All artifact rows share the run_id
    assert all(a["run_id"] == run_id for a in artifacts)
