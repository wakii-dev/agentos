"""tk_b6e112b9cc — intake retry/backoff: expand fail-1-then-OK attempts=2,
fail-all → 502 registry failed, timeout path, cleanup block T2."""

from __future__ import annotations

import asyncio

import anyio
import pytest
from fastapi.testclient import TestClient
from services.api.orca_rpc import OrcaRpcError

from services.api import harness, harness_expand, orgs
from services.tests.harness_mocks import _mock_expander
from services.tests.test_harness import client, org_setup  # noqa: F401 — fixtures chung


def test_expand_fail_1_roi_ok_attempts_2(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Expand fail 1 lần (ConnectionReset) rồi thành công → 200 attempts=2."""
    counter: list = []
    _mock_expander(monkeypatch, counter)

    async def fake_wt(_org, _ticket, _repo, _bot=""):
        return "wt_fake"
    monkeypatch.setattr(harness, "_ensure_worktree", fake_wt)

    orig_create = harness_expand._create_phase_tasks
    calls: list[int] = []

    async def flaky_create(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OrcaRpcError("runtime socket closed")
        return await orig_create(*args, **kwargs)

    sleeps: list[float] = []

    async def fake_sleep(s):
        sleeps.append(s)

    monkeypatch.setattr(harness_expand, "_create_phase_tasks", flaky_create)
    monkeypatch.setattr(harness_expand.asyncio, "sleep", fake_sleep)

    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Retry OK", "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 200, r.text
    assert r.json()["attempts"] == 2
    assert sleeps == [2]
    assert len(calls) == 2


def test_expand_fail_het_attempts_502_sach(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """Fail cả 3 attempts → 502 kèm attempts, registry status failed, không DAG."""
    from services.tests.harness_mocks import _mock_expander

    counter: list = []
    _mock_expander(monkeypatch, counter)

    async def fake_wt(_org, _ticket, _repo, _bot=""):
        return "wt_fake"
    monkeypatch.setattr(harness, "_ensure_worktree", fake_wt)

    async def always_fail(*args, **kwargs):
        raise OrcaRpcError("runtime socket closed")

    async def fake_sleep(s):
        pass

    monkeypatch.setattr(harness_expand, "_create_phase_tasks", always_fail)
    monkeypatch.setattr(harness_expand.asyncio, "sleep", fake_sleep)

    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Retry Fail", "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 502
    assert "3 lần" in r.json()["detail"] or "attempts" in r.json()["detail"]
    rows = orgs._rows(
        "SELECT status FROM tickets WHERE title='Retry Fail' AND org_id=%s",
        (org_setup,))
    assert rows and rows[0]["status"] == "failed"


def test_expand_timeout_path_retry(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, org_setup: str
) -> None:
    """TimeoutError (dispatch chờ 30s) cũng thuộc retry path."""
    counter: list = []
    _mock_expander(monkeypatch, counter)

    async def fake_wt(_org, _ticket, _repo, _bot=""):
        return "wt_fake"
    monkeypatch.setattr(harness, "_ensure_worktree", fake_wt)

    orig_create = harness_expand._create_phase_tasks
    calls: list[int] = []

    async def timeout_once(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise asyncio.TimeoutError()
        return await orig_create(*args, **kwargs)

    async def fake_sleep(s):
        pass

    monkeypatch.setattr(harness_expand, "_create_phase_tasks", timeout_once)
    monkeypatch.setattr(harness_expand.asyncio, "sleep", fake_sleep)

    r = client.post("/harness/tickets", json={
        "orgId": org_setup, "route": "quickfix", "title": "Retry TO", "spec": "s\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"], "botId": "sess_bot1"})
    assert r.status_code == 200
    assert r.json()["attempts"] == 2
