"""Lane-found (T-11, ``teach_recorded``): a direct-execution activity must know its NODE.

``notify_send`` keys its recipients (``notify_recipients.step_id``) and its idempotency
claim (``notify_sends`` PK ``(run_id, step_id)``) on ``ctx["task_id"]``. On the
direct-execution path (no registered worker for the activity) the wrapper threaded the
node id only into ``run_steps`` — ``ctx`` carried none, so every notify step saw the
activity NAME ("notify_send"): recipients added for the real step were never found and
two notify steps of one run would share one idempotency claim.
"""
from __future__ import annotations

import asyncio


def test_the_direct_execution_ctx_carries_the_node_id(tmp_path, pg_store):
    from services.runtime.activities import REGISTRY
    from services.runtime.worker import all_activities

    from ._de_support import seed_run

    seen: list = []

    async def _act(ctx, **kw):
        seen.append(ctx.get("task_id"))
        return {"ok": True}

    REGISTRY["_s3k_node_act"] = _act
    try:
        run_id = seed_run(pg_store, run_id="run_s3k_node_ctx")
        (wrapped,) = all_activities(name_filter=lambda n: n == "_s3k_node_act", store=pg_store)
        asyncio.run(wrapped({"_run_id": run_id, "_task_id": "notify_0",
                             "_workspace": str(tmp_path)}))
        asyncio.run(wrapped({"_run_id": run_id, "_workspace": str(tmp_path)}))
    finally:
        REGISTRY.pop("_s3k_node_act", None)
    # the threaded node id; without one the activity name (the legacy fallback)
    assert seen == ["notify_0", "_s3k_node_act"]
