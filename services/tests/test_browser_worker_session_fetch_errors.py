"""TD-0513 — the recording-replay session read maps ONLY operational failures to
``SESSION_FETCH_ERROR``; programming errors propagate instead of being mislabelled.

``fetch_session`` is the sync runtime-session client (httpx + Keycloak). Its
operational failures (transport / status errors, socket errors, missing secret or
failed client-credentials → ``RuntimeError``, undecodable body → ``ValueError``) become
a clean job error. A ``TypeError`` (e.g. a signature mismatch) is a bug: it must
surface loudly rather than look like an infra outage on the alert dashboard.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest

from services.runtime.browser_worker import BrowserWorker, FetchJob


def _job() -> FetchJob:
    return FetchJob(
        job_id="job_sf_001", url="https://example.com/invoices", auth_key="k",
        extract={}, actor="finance.lead", roles=["finance.tax_lead"],
        task_id="task_sf_001", run_id="run_sf_001",
        access_method="browser_recording", recording_id="rec1",
        worker_id="ag1", tenant_id="fptshop",
    )


def _patch_fetch(monkeypatch, exc: BaseException) -> None:
    import services.runtime.runtime_session_client as rsc

    def _raise(*_a, **_k):
        raise exc

    monkeypatch.setattr(rsc, "fetch_session", _raise, raising=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [
    httpx.ConnectTimeout("connect timed out"),
    ConnectionRefusedError("refused"),
    RuntimeError("no secret for runtime client agentos-runtime-fptshop"),
    ValueError("Expecting value: line 1 column 1"),
])
async def test_operational_failures_map_to_session_fetch_error(monkeypatch, exc):
    _patch_fetch(monkeypatch, exc)
    worker = BrowserWorker(MagicMock(), store=MagicMock())
    out = await worker._handle(_job())
    assert out == {"job_id": "job_sf_001", "ok": False, "mode": "recording",
                   "error": "session fetch failed", "code": "SESSION_FETCH_ERROR"}


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [
    TypeError("fetch_session() takes 3 positional arguments but 4 were given"),
    AttributeError("'NoneType' object has no attribute 'get'"),
    KeyError("storage_state"),
])
async def test_programming_errors_propagate(monkeypatch, exc):
    _patch_fetch(monkeypatch, exc)
    worker = BrowserWorker(MagicMock(), store=MagicMock())
    with pytest.raises(type(exc)):
        await worker._handle(_job())
