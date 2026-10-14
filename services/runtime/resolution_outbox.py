"""Narrow transactional-outbox contract for ER-3 dispatch.

Persistence owns the SQL implementation.  This module owns only claim/dispatch
semantics so API acceptance and Temporal start never rely on a crash-prone direct
post-commit call.
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Protocol

from temporalio.exceptions import WorkflowAlreadyStartedError


@dataclass(frozen=True)
class ResolutionDispatch:
    resolution_id: str
    attempt: int


class ResolutionOutbox(Protocol):
    def claim_outbox(self, limit: int) -> list[ResolutionDispatch]: ...
    def complete_outbox(self, resolution_id: str, attempt: int) -> None: ...
    def release_outbox(self, resolution_id: str, attempt: int, error_code: str) -> None: ...


async def dispatch_claimed(
    outbox: ResolutionOutbox, temporal_client: Any, *, limit: int, task_queue: str
) -> int:
    """Start claimed rows idempotently and acknowledge only successful starts."""
    if limit < 1:
        raise ValueError("outbox claim limit must be positive")
    dispatched = 0
    for item in outbox.claim_outbox(limit):
        started = time.perf_counter()
        try:
            await temporal_client.start_workflow(
                "ResolutionWorkflow",
                item.resolution_id,
                id=f"resolution:{item.resolution_id}",
                task_queue=task_queue,
            )
        except WorkflowAlreadyStartedError:
            # A crash after Temporal accepted the start but before the DB ack is
            # recovered by the stable workflow id. "Already started" is success,
            # not an endlessly released poison row.
            outbox.complete_outbox(item.resolution_id, item.attempt)
            dispatched += 1
            from .resolution_metrics import DISPATCH_SECONDS
            DISPATCH_SECONDS.labels(outcome="already_started").observe(time.perf_counter() - started)
            continue
        except Exception as exc:
            outbox.release_outbox(item.resolution_id, item.attempt, type(exc).__name__)
            from .resolution_metrics import DISPATCH_SECONDS
            DISPATCH_SECONDS.labels(outcome="failed").observe(time.perf_counter() - started)
            continue
        outbox.complete_outbox(item.resolution_id, item.attempt)
        dispatched += 1
        from .resolution_metrics import DISPATCH_SECONDS
        DISPATCH_SECONDS.labels(outcome="started").observe(time.perf_counter() - started)
    return dispatched
