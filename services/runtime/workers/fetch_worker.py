"""Fetch worker that drives the browser worker.

STATUS (Stage 3I audit): this class + ``BrowserWorker``'s queue/recording-replay
branch currently have NO production submitter — the live tax-reconciliation fetch
path is the ``services/runtime/activities/live_fetch.py`` activities (which read
sessions via the runtime service-principal endpoint). This module is exercised by
tests only; the recording-replay runtime loop (R-06..R-08) is wired end-to-end at
the capture/bind side but its replay submitter is a future deliverable. Do not
treat this as a live code path until that submitter lands.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from ..browser_worker import BrowserWorker, FetchJob


@dataclass(frozen=True)
class FetchRequest:
    url: str
    auth_key: str
    extract: dict[str, Any]
    actor: str
    roles: list[str]
    task_id: str


class FetchWorker:
    skill_type: str = "fetch"  # AgentKind removed

    def __init__(self, worker: BrowserWorker) -> None:
        self.worker = worker

    async def fetch_invoice(self, request: FetchRequest) -> dict[str, Any]:
        job = FetchJob(
            job_id=f"fetch_{uuid4().hex[:12]}",
            url=request.url,
            auth_key=request.auth_key,
            extract=request.extract,
            actor=request.actor,
            roles=request.roles,
            task_id=request.task_id,
        )
        return await self.worker._handle(job)  # noqa: SLF001 - sync path for CI-safe mock worker
