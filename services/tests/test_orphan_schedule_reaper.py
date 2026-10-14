"""Harness-hardening (plan: docs/plans/harness-hardening-2026-06-19.html) — permanent
errors become NON-RETRYABLE + an orphan schedule self-heals on fire.

Covers:
  D1a  load_workflow_def(missing) -> ApplicationError(WorkflowDefNotFound, non_retryable)
  D1b  create_scheduled_run(missing wf) -> reaps + ApplicationError(WorkflowNotFound),
       NOT a psycopg FK error and NOT a create_run (no phantom run row)
  D2   _reap_orphan_schedule deletes the deterministic schedule id (mock client),
       is best-effort (never raises), and a no-op without a Temporal host
  D1c  _retry_policy_for lists the new permanent-error types as non_retryable
  +    regression guard: a SEEDED workflow still mints the run

DB-touching tests run on REAL PostgreSQL via ``Store()`` — the activities instantiate
their OWN ``Store()`` (reads AGENTOPS_DB_URL), so we seed through the SAME per-test PG
clone conftest binds (identical to the sibling ``test_scheduled_run_dispatch.py``).
The Temporal client is MOCKED for the reaper. No commit/push; no sqlite.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from temporalio.exceptions import ApplicationError


def _seed_workflow(store, wf_id: str, tenant_id: str | None) -> None:
    """Seed a minimal active workflow row (idempotent) — mirrors
    test_scheduled_run_dispatch._seed_workflow so the bootstrap can resolve a tenant."""
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflows WHERE id=?", (wf_id,))
        store._exec(
            c,
            "INSERT INTO workflows (id, name, version, status, created_by, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (wf_id, "Sched WF", "1.0.0", "active", "seed", tenant_id),
        )


# ═══════════════════════════════════════════════════════════════════════════
# D1a — load_workflow_def(missing) raises a NON-RETRYABLE ApplicationError
# ═══════════════════════════════════════════════════════════════════════════
def test_load_workflow_def_missing_raises_non_retryable():
    from services.runtime.workflow import load_workflow_def

    # The id exists in neither the DB (empty clone) nor any on-disk template, so the
    # activity hits the terminal raise. A missing def is PERMANENT — fail once.
    with pytest.raises(ApplicationError) as ei:
        asyncio.run(load_workflow_def("wf_definitely_missing_d1a"))
    exc = ei.value
    assert exc.type == "WorkflowDefNotFound", exc.type
    assert exc.non_retryable is True, "a missing def must be non-retryable (fail once, not 3592x)"


# ═══════════════════════════════════════════════════════════════════════════
# D1b + D2 — create_scheduled_run(missing) reaps the orphan + raises non-retryable
# WorkflowNotFound; it must NOT FK-violate and NOT create a run row.
# ═══════════════════════════════════════════════════════════════════════════
def test_create_scheduled_run_orphan_reaps_and_raises(monkeypatch):
    from services.runtime import workflow as wf
    from services.runtime.store import Store

    # Patch the reaper so this test does not touch Temporal; assert it is invoked.
    reaper = AsyncMock()
    monkeypatch.setattr(wf, "_reap_orphan_schedule", reaper)

    missing_id = "wf_orphan_missing_d1b"
    store = Store()
    # Be explicit that the workflow is absent (the per-test clone starts empty).
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflows WHERE id=?", (missing_id,))

    with pytest.raises(ApplicationError) as ei:
        asyncio.run(wf.create_scheduled_run(
            missing_id, {"department_scope": ["finance"]}))
    exc = ei.value

    # (1) the orphan schedule was reaped (self-heal), keyed on the workflow id.
    reaper.assert_awaited_once_with(missing_id)
    # (2) typed + non-retryable WorkflowNotFound — NOT a psycopg FK IntegrityError.
    assert exc.type == "WorkflowNotFound", exc.type
    assert exc.non_retryable is True
    # (3) NO run row was minted for the missing workflow (the FK insert was avoided).
    with store._conn() as c:
        cnt = store._fetchone(
            c, "SELECT COUNT(*) AS n FROM runs WHERE workflow_id=?", (missing_id,))
    n = (dict(cnt).get("n") if cnt else 0) or 0
    assert n == 0, f"orphan firing must not create a run row (would FK-violate); got {n}"


# ═══════════════════════════════════════════════════════════════════════════
# Regression guard — a SEEDED workflow still mints the run (no behaviour change
# on the happy path).
# ═══════════════════════════════════════════════════════════════════════════
def test_create_scheduled_run_seeded_workflow_still_mints_run():
    from services.runtime.workflow import create_scheduled_run
    from services.runtime.store import Store

    store = Store()
    _seed_workflow(store, "wf_sched_ok_d1b", "fptshop")

    boot = asyncio.run(create_scheduled_run(
        "wf_sched_ok_d1b", {"department_scope": ["finance"]}))

    assert set(boot.keys()) >= {"run_id", "workflow_def_id", "inputs"}, boot
    assert boot["workflow_def_id"] == "wf_sched_ok_d1b", boot
    assert boot["inputs"]["chain"] == "fptshop", boot
    run = store.get_run(boot["run_id"])
    assert run is not None and run["tenant_id"] == "fptshop", run
    assert run["status"] == "running", run


# ═══════════════════════════════════════════════════════════════════════════
# D1c — _retry_policy_for marks the permanent-error types non-retryable
# (belt-and-suspenders with the non_retryable=True flag on the raise). Pure, no DB.
# ═══════════════════════════════════════════════════════════════════════════
def test_retry_policy_marks_permanent_errors_non_retryable():
    from services.runtime.workflow import _retry_policy_for

    default = _retry_policy_for("some_generic_activity")
    assert "WorkflowNotFound" in (default.non_retryable_error_types or []), default
    assert "WorkflowDefNotFound" in (default.non_retryable_error_types or []), default
    # Legacy entries preserved.
    assert "PermissionError" in default.non_retryable_error_types
    assert "ValueError" in default.non_retryable_error_types

    fetch = _retry_policy_for("fetch_cqt_sources")
    assert "WorkflowNotFound" in (fetch.non_retryable_error_types or []), fetch
    assert "WorkflowDefNotFound" in (fetch.non_retryable_error_types or []), fetch


# ═══════════════════════════════════════════════════════════════════════════
# D2 — the reaper helper itself (Temporal client mocked).
# ═══════════════════════════════════════════════════════════════════════════
def test_reap_orphan_schedule_deletes_deterministic_id(monkeypatch):
    from services.runtime import workflow as wf

    monkeypatch.setenv("AGENTOPS_TEMPORAL_HOST", "localhost:7233")

    handle = MagicMock()
    handle.delete = AsyncMock()
    client = MagicMock()
    client.get_schedule_handle = MagicMock(return_value=handle)
    monkeypatch.setattr(
        "temporalio.client.Client.connect", AsyncMock(return_value=client))

    asyncio.run(wf._reap_orphan_schedule("wf_abc123"))

    # The schedule id is the DETERMINISTIC sched_<workflow_id> activate_flow mints.
    client.get_schedule_handle.assert_called_once_with("sched_wf_abc123")
    handle.delete.assert_awaited_once_with()


def test_reap_orphan_schedule_is_best_effort_never_raises(monkeypatch):
    from services.runtime import workflow as wf

    monkeypatch.setenv("AGENTOPS_TEMPORAL_HOST", "localhost:7233")
    # delete() blows up — the reaper must swallow it (a reaper failure must not mask
    # the non-retryable WorkflowNotFound the caller raises).
    handle = MagicMock()
    handle.delete = AsyncMock(side_effect=RuntimeError("temporal down"))
    client = MagicMock()
    client.get_schedule_handle = MagicMock(return_value=handle)
    monkeypatch.setattr(
        "temporalio.client.Client.connect", AsyncMock(return_value=client))

    # Must NOT raise.
    asyncio.run(wf._reap_orphan_schedule("wf_boom"))
    handle.delete.assert_awaited_once()


def test_reap_orphan_schedule_noop_without_temporal_host(monkeypatch):
    from services.runtime import workflow as wf

    monkeypatch.delenv("AGENTOPS_TEMPORAL_HOST", raising=False)
    connect = AsyncMock()
    monkeypatch.setattr("temporalio.client.Client.connect", connect)

    asyncio.run(wf._reap_orphan_schedule("wf_no_host"))
    # No host configured → no client connect, no delete attempt.
    connect.assert_not_awaited()
