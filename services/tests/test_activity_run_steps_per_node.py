"""The direct-execution activity path writes ONE ``run_steps`` row PER NODE.

RED when ``worker_activities`` keys the legacy (direct-execution) path's
``step_started`` on the activity NAME again: a workflow with several steps of one
activity — four ``edge_dispatch`` machine steps (spec tax-reconciliation-onboarding
T-5) — then UPSERTs them all into a single ``run_steps`` row (``UNIQUE(run_id,
step_id)``), and the run page shows one machine step whose status the others
overwrite.
"""
from __future__ import annotations

import asyncio


def test_two_nodes_of_one_unmapped_activity_get_two_run_steps_rows(tmp_path, pg_store):
    from services.runtime.activities import REGISTRY
    from services.runtime.worker import all_activities

    from ._de_support import seed_run

    async def _act(ctx, **kw):
        return {"ok": True}

    REGISTRY["_e2e_per_node_act"] = _act
    try:
        store = pg_store
        run_id = seed_run(pg_store, run_id="run_per_node_steps")
        (wrapped,) = all_activities(name_filter=lambda n: n == "_e2e_per_node_act",
                                    store=pg_store)
        for node in ("node_a__device", "node_b__device"):
            asyncio.run(wrapped({"_run_id": run_id, "_task_id": node,
                                 "_workspace": str(tmp_path)}))
        with store._conn() as c:
            rows = store._fetchall(
                c, "SELECT step_id, status FROM run_steps WHERE run_id=? ORDER BY id",
                (run_id,))
        assert [(r["step_id"], r["status"]) for r in rows] == [
            ("node_a__device", "succeeded"), ("node_b__device", "succeeded")]
    finally:
        REGISTRY.pop("_e2e_per_node_act", None)
