"""Heartbeat pump for long-running activities (TD-0278).

Why: the KB activities do their real work in ``asyncio.to_thread`` (parse + chunk
+ embed a 900-row workbook; one LLM call per section). While that thread runs, the
activity sends NOTHING to the Temporal server, so

* the server cannot tell "busy" from "the worker died" until
  ``start_to_close_timeout`` (30 / 20 minutes here) expires — a pod killed by an
  HPA scale-down or a rollout leaves the activity invisible for that whole window
  before it is retried;
* the activity never learns that the worker began a graceful shutdown, so it
  cannot stop early.

``activity.heartbeat`` fixes both: the server sees progress, and an activity that
heartbeats is eligible for prompt retry on worker loss (``heartbeat_timeout``
instead of ``start_to_close_timeout``).

Usage (inside an ``async def`` activity)::

    async with heartbeating("kb_ingest", detail={"key": object_key}):
        result = await asyncio.to_thread(_blocking_work)

Safe OUTSIDE a Temporal worker (direct call in tests, a local script): the pump
detects ``activity.in_activity() is False`` and does nothing. The pump task is
created from the activity coroutine, so it inherits the activity contextvars —
``temporalio.activity`` calls work from it (a NEW THREAD would need
``copy_context()``; a task does not).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from typing import Any

logger = logging.getLogger(__name__)


def heartbeat_once(label: str, detail: dict[str, Any] | None = None) -> bool:
    """Send ONE heartbeat; ``False`` when not running inside an activity.

    Never raises: a heartbeat is observability, and losing it must not fail work
    that is otherwise fine. (A heartbeat on a CANCELLED activity raises inside the
    SDK — that cancellation is surfaced by the awaited work itself, not here.)
    """
    from temporalio import activity

    if not activity.in_activity():
        return False
    try:
        activity.heartbeat({"stage": label, **(detail or {})})
        return True
    except Exception:  # noqa: BLE001 — never let telemetry break the activity
        logger.debug("heartbeat failed for %s", label, exc_info=True)
        return False


async def _pump(label: str, detail: dict[str, Any] | None, interval_s: float) -> None:
    """Heartbeat every ``interval_s`` until cancelled."""
    beats = 0
    while True:
        await asyncio.sleep(interval_s)
        beats += 1
        heartbeat_once(label, {**(detail or {}), "beats": beats})


@contextlib.asynccontextmanager
async def heartbeating(
    label: str, *, detail: dict[str, Any] | None = None,
    interval_s: float | None = None,
) -> AsyncIterator[None]:
    """Heartbeat in the background for the duration of the block.

    ``interval_s`` defaults to ``config_flags_extra.get_activity_heartbeat_interval_s``
    (``AGENTOPS_ACTIVITY_HEARTBEAT_INTERVAL_S``, 20s). One heartbeat is sent
    immediately so the server records progress even for a short run.
    """
    from services.api.config_flags_extra import get_activity_heartbeat_interval_s

    interval = float(interval_s or get_activity_heartbeat_interval_s())
    heartbeat_once(label, detail)
    task = asyncio.create_task(_pump(label, detail, interval), name=f"heartbeat-{label}")
    try:
        yield
    finally:
        task.cancel()
        # Await the cancellation so the task cannot outlive the block (a dangling
        # task would heartbeat for an activity that already returned).
        with contextlib.suppress(asyncio.CancelledError):
            await task


__all__ = ["heartbeat_once", "heartbeating"]
