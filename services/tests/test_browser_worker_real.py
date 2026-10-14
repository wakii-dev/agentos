"""Real-mode Playwright browser worker smoke test.

Skipped unless AGENTOPS_BROWSER_MODE=real and Playwright is importable.
Designed to be invoked once via ``kubectl exec`` against the in-cluster
browser-worker pod (or a developer with Playwright installed locally).
"""
from __future__ import annotations

import json
import os

import pytest

from services.runtime.browser_worker import BrowserWorker, FetchJob
from services.runtime.session_vault import SessionVault


pytestmark = pytest.mark.real


@pytest.mark.asyncio
async def test_real_browser_fetch_returns_evidence(tmp_path, monkeypatch):
    if os.environ.get("AGENTOPS_BROWSER_MODE", "mock").lower() != "real":
        pytest.skip("AGENTOPS_BROWSER_MODE != real")
    pytest.importorskip("playwright.async_api")

    vault = SessionVault(tmp_path / "vault")
    vault.put("cqt", json.dumps({"cookies": []}).encode(), actor="finance.lead")

    worker = BrowserWorker(vault)
    monkeypatch.setattr(worker, "mode", "real")

    result = await worker._handle(FetchJob(
        job_id="job_real_1",
        url="https://example.com/",
        auth_key="cqt",
        extract={"title": "h1"},
        actor="finance.lead",
        roles=["finance.tax_lead"],
        task_id="task_real_1",
        run_id="run_real_test",
    ))
    assert result["ok"] is True
    assert result["mode"] == "real"
    evidence = result["evidence"]
    assert evidence["correlation_id"] == "task_real_1"
    # action_log always populated even if artifact upload skipped.
    assert evidence["action_log"]
