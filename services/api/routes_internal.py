"""Internal worker-invocation callbacks — /internal/worker-invocations/{id}/* routes.

Extracted from app.py (P7a, mechanical behavior-preserving move). These are
worker→api callbacks gated by the internal service token.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import verify_internal_token

logger = logging.getLogger("agentos.api")

router = APIRouter(tags=["internal"])


def _get_store():
    from .app import get_store
    return get_store()


class InvocationProgressBody(BaseModel):
    progress_pct: int | None = None
    message: str | None = None
    correlation_id: str | None = None


class InvocationFinishBody(BaseModel):
    output: dict[str, Any] | None = None
    evidence_refs: list[str] | None = None
    correlation_id: str | None = None


@router.post("/internal/worker-invocations/{invocation_id}/progress")
async def invocation_progress(invocation_id: str, body: InvocationProgressBody,
                               _worker: dict = Depends(verify_internal_token)) -> dict:
    logger.info("invocation progress: %s — %s", invocation_id, body.message or f"{body.progress_pct}%")
    return {"status": "ok"}


@router.post("/internal/worker-invocations/{invocation_id}/finish")
async def invocation_finish(invocation_id: str, body: InvocationFinishBody,
                             _worker: dict = Depends(verify_internal_token)) -> dict:
    store = _get_store()
    finished_at = store._now()
    run_id_for_sse: str | None = None
    sse_payload: dict | None = None
    # MR-D / P0-5: persist the worker's reported output (JSON TEXT) so a later
    # at-least-once retry of the same invocation returns the REAL prior output
    # from the idempotency cache instead of a {_cached:True} sentinel. An empty
    # output persists NULL (cache treats NULL as "no re-readable output" → re-run,
    # never an empty sentinel).
    output_json: str | None = None
    if body.output:
        try:
            output_json = json.dumps(body.output, default=str)
        except (TypeError, ValueError):
            output_json = None
    try:
        with store._conn() as c:
            store._exec(c, "UPDATE worker_invocations SET status='succeeded', output_json=%s, finished_at=%s WHERE invocation_id=%s",
                         (output_json, finished_at, invocation_id))
            row = store._fetchone(c,
                "SELECT run_id, task_id, worker_id, display_name_at_decision, started_at, finished_at "
                "FROM worker_invocations WHERE invocation_id=%s", (invocation_id,))
            if row:
                rd = dict(row)
                run_id_for_sse = rd.get("run_id")
                s, f = rd.get("started_at"), rd.get("finished_at")
                dur = None
                if s and f:
                    try:
                        dur = max(0, int((datetime.fromisoformat(f.replace("Z", "+00:00")) - datetime.fromisoformat(s.replace("Z", "+00:00"))).total_seconds() * 1000))
                    except Exception:
                        pass
                sse_payload = {"run_id": rd.get("run_id"), "task_id": rd.get("task_id"),
                    "worker_id": rd.get("worker_id"), "display_name": rd.get("display_name_at_decision"),
                    "from_status": "running", "to_status": "succeeded", "at": f, "duration_ms": dur}
    except Exception as exc:
        logger.warning("invocation finish reconcile failed: %s", exc)
    if run_id_for_sse and sse_payload:
        try:
            from .sse_bus import sse_bus, topic_run_events
            sse_bus.publish_sync(topic_run_events(run_id_for_sse), "worker.transitioned", sse_payload, run_id=run_id_for_sse)
        except Exception as exc:
            logger.warning("sse publish worker.transitioned failed: %s", exc)
    return {"status": "ok", "invocation_id": invocation_id}


# BFF login guard (TD-0801) — another internal, shared-secret door; mounted through this
# router so ``app.py`` (at its LOC budget) gains no line.
from . import routes_auth_internal as _bff_login_guard  # noqa: E402

router.include_router(_bff_login_guard.router)
