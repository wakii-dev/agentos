"""MR-Q / G-1 — RUNTIME proof: cancelling a run awaiting an activity leaves the
run ``cancelled``, NOT clobbered to ``failed`` (P3-1 / MR-F Hazard-2).

Fix under proof
---------------
Temporal surfaces cancellation in the workflow body as
``temporalio.exceptions.CancelledError`` — an ``Exception`` subclass the generic
``except Exception`` WOULD catch and write ``failed``, CLOBBERING the
``cancelled`` row the cancel route already set. The fix: a dedicated
``except CancelledError`` branch (re-raise, no ``failed`` write) + the store-layer
guard (``set_run_status`` refuses a terminal→different-terminal downgrade).

What this proves AT RUNTIME
---------------------------
The REAL ``RunWorkflow`` body parks at awaiting_approval (a guard-false approval
whose ``approval_is_terminal`` never resolves), the cancel route writes
``cancelled`` to the REAL store, then the durable workflow is cancelled. The final
SoT row stays ``cancelled`` — the workflow's CancelledError-driven unwind did NOT
downgrade it to ``failed``. Reuses the shared ``_drive_cancel_proof`` helper so the
proof exercises the SAME end-to-end scenario as the MR-F suite, here on the
proof-lane ``temporal_env``.
"""
from __future__ import annotations

import pytest

from services.tests.test_mr_f_hitl_idempotency import _drive_cancel_proof

from .conftest import seed_workflow

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_proof_cancel_run_stays_cancelled(temporal_env, proof_store):
    """A run cancelled while awaiting approval stays ``cancelled`` on the real
    engine — never clobbered to ``failed`` (P3-1)."""
    seed_workflow(proof_store, "wf-cancel")  # runs.workflow_id FK parent (PG-enforced)
    run_id = proof_store.create_run(
        workflow_id="wf-cancel", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace="/tmp/proof-cancel",
        initiator="tester")  # created as 'running'

    final = await _drive_cancel_proof(temporal_env, proof_store, run_id)

    assert final["status"] == "cancelled", (
        f"expected cancelled, got {final['status']!r}")
    assert final["error"] == "Cancelled by user"
