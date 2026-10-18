"""Stage 3B: recording-replay reads its bound session via the runtime endpoint.

The recording-replay branch of BrowserWorker._handle no longer reads the vault
directly — it calls runtime_session_client.fetch_session (service principal →
API → worker-binding enforced). These tests mock that client (no Keycloak/API in
unit context) and verify the wiring + error mapping.
"""
from __future__ import annotations

import pytest

from services.runtime.browser_worker import BrowserWorker, FetchJob, EvidenceBundle, _now_iso
from services.runtime.runtime_session_client import RuntimeSessionError


def _job(**kw):
    base = dict(
        job_id="j", url="https://report.frt.vn", auth_key="sess_x", extract={},
        actor="u", roles=[], task_id="tk",
        access_method="browser_recording", recording_id="rec1", worker_id="an_truy",
    )
    base.update(kw)
    return FetchJob(**base)


@pytest.fixture
def worker():
    # vault is unused on the recording path; store must be non-None to pass the guard.
    return BrowserWorker(vault=object(), store=object())


@pytest.mark.asyncio
async def test_recording_reads_session_via_endpoint(worker, monkeypatch):
    seen = {}

    # BYOT O-5 (docs/specs/v3-teach-byot.html, handoff v3-teach-byot-byot-done.md
    # §3): fetch_session grew a 4th argument — WHO the run acts for. The double
    # takes it and the assertions below prove it is actually threaded, because a
    # double that silently ignored it would let the gap come back unnoticed.
    def fake_fetch(session_key, worker_id, chain=None, on_behalf_of=None):
        seen["key"], seen["worker"], seen["chain"] = session_key, worker_id, chain
        seen["on_behalf_of"] = on_behalf_of
        return {"session": {"cookies": [{"name": "sid", "value": "RV"}], "origins": []}}

    async def fake_replay(job, payload, corr):
        seen["payload"] = payload
        return EvidenceBundle(correlation_id=corr, timestamp=_now_iso())

    # _handle imports fetch_session lazily from runtime_session_client, so patch
    # it at the source module.
    monkeypatch.setattr("services.runtime.runtime_session_client.fetch_session", fake_fetch)
    worker._fetch_via_recording = fake_replay

    result = await worker._handle(_job(tenant_id="fptshop", on_behalf_of="finance.lead"))
    assert result["ok"] is True and result["mode"] == "recording"
    assert seen["key"] == "sess_x" and seen["worker"] == "an_truy"
    assert seen["chain"] == "fptshop"  # run's chain selects the per-chain runtime credential
    # The person the run acts for reaches the read — RED if the job field stops
    # being passed, which is how B could replay A's portal session.
    assert seen["on_behalf_of"] == "finance.lead"
    assert seen["payload"]["cookies"][0]["value"] == "RV"


@pytest.mark.asyncio
async def test_recording_requires_worker_id(worker):
    result = await worker._handle(_job(worker_id=None))
    assert result["ok"] is False
    assert "worker_id" in result["error"]


@pytest.mark.asyncio
async def test_recording_session_forbidden_maps_to_code(worker, monkeypatch):
    def boom(session_key, worker_id, chain=None, on_behalf_of=None):
        raise RuntimeSessionError(403, "SESSION_FORBIDDEN")

    monkeypatch.setattr("services.runtime.runtime_session_client.fetch_session", boom)
    result = await worker._handle(_job(worker_id="other"))
    assert result["ok"] is False
    assert result["code"] == "SESSION_FORBIDDEN"
    assert result["mode"] == "recording"
