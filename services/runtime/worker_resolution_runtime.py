"""Worker-owned construction and bounded dispatch loop for ER-3."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .resolution_backend import CanonicalResolutionBackend
from .resolution_outbox import dispatch_claimed
from .resolution_workflow import configure_resolution_backend
from .session_vault import SessionVault
from .unverified_execution_repository import ExecutionResolutionRepository

logger = logging.getLogger("agentops.worker.resolution")


def configure_worker_resolution(store: Any) -> ExecutionResolutionRepository:
    """Bind activities to the worker's already-bootstrapped canonical Store."""
    from services.api.unverified_resolution_config import settings

    repository = ExecutionResolutionRepository(
        store.dsn, vault=SessionVault(),
        max_attempts=settings.resolution_attempts_max,
        max_concurrency=settings.resolution_concurrency_max,
    )
    configure_resolution_backend(CanonicalResolutionBackend(repository, store))
    return repository


async def run_resolution_dispatcher(
    repository: ExecutionResolutionRepository, temporal_client: Any, *,
    task_queue: str = "agentops-default", claim_limit: int = 10,
    poll_seconds: float = 1.0,
) -> None:
    """Continuously drain the transactional outbox with bounded claims."""
    if claim_limit < 1 or poll_seconds <= 0:
        raise ValueError("dispatcher bounds must be positive")
    while True:
        try:
            dispatched = await dispatch_claimed(
                repository, temporal_client, limit=claim_limit, task_queue=task_queue,
            )
        except Exception as exc:  # worker remains available; row leases make retry safe
            logger.error("resolution outbox poll failed: %s", type(exc).__name__)
            dispatched = 0
        if dispatched == 0:
            await asyncio.sleep(poll_seconds)


__all__ = ["configure_worker_resolution", "run_resolution_dispatcher"]
