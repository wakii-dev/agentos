"""Fail-loud replay surfacing (TD-0162).

A recording replay that reports ``status == 'failed'`` must NOT be dressed up as a
success evidence bundle. ``_fetch_via_recording`` raises a typed ``RecordingReplayError``
(reason + failing step, NO secrets); the ``_handle`` boundary maps it to
``{ok: False, mode: 'recording', code: 'REPLAY_FAILED', ...}``.

No real Playwright browser or MinIO is needed — all externals are stubbed.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.runtime.browser_worker import BrowserWorker, FetchJob, RecordingReplayError
from services.runtime.session_vault import SessionVault


# ---------------------------------------------------------------------------
# Helpers (mirror test_browser_worker_evidence.py)
# ---------------------------------------------------------------------------
def _make_vault(tmp_path: Path) -> SessionVault:
    vault = SessionVault(tmp_path / "vault")
    payload = json.dumps({"cookies": [{"name": "s", "value": "t", "domain": "example.com"}]})
    vault.put("test_key", payload.encode(), actor="finance.lead")
    return vault


def _make_job(**overrides) -> FetchJob:
    defaults = dict(
        job_id="job_ff_001",
        url="https://example.com/invoices",
        auth_key="test_key",
        extract={},
        actor="finance.lead",
        roles=["finance.tax_lead"],
        task_id="task_ff_001",
        run_id="run_ff_001",
    )
    defaults.update(overrides)
    return FetchJob(**defaults)


class _RecStore:
    def add_artifact(self, *a, **kw):
        return 7

    def _conn(self):
        class _C:
            def __enter__(self_):
                return self_

            def __exit__(self_, *a):
                return False

        return _C()

    def _fetchone(self, c, sql, params):
        return {"recorded_steps": "[]", "session_phase_end": 0}


def _stub_playwright(monkeypatch):
    class _Page:
        async def screenshot(self, **kw):
            return b"png"

    class _Ctx:
        async def new_page(self):
            return _Page()

    class _Browser:
        async def new_context(self, **kw):
            return _Ctx()

        async def close(self):
            pass

    class _Chromium:
        async def launch(self, **kw):
            return _Browser()

    class _PW:
        chromium = _Chromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr("playwright.async_api.async_playwright", lambda: _PW(), raising=False)


# ---------------------------------------------------------------------------
# 1. status == 'failed'  ⇒  fail loud
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_fetch_via_recording_fails_loud_on_failed_status(tmp_path, monkeypatch):
    import services.runtime.replay_engine as re_mod

    async def _fake_replay_failed(page, steps, **kwargs):
        return SimpleNamespace(
            status="failed", steps_completed=3, failed_step_seq=7,
            error="Selector not found at step 7", downloads=[],
        )

    monkeypatch.setattr(re_mod, "replay", _fake_replay_failed, raising=False)
    _stub_playwright(monkeypatch)

    worker = BrowserWorker(_make_vault(tmp_path), store=_RecStore())
    job = _make_job(tenant_id="fptshop", recording_id="rec1", worker_id="ag1")

    with pytest.raises(RecordingReplayError) as ei:
        await worker._fetch_via_recording(job, {"cookies": []}, "corr_fail")
    assert ei.value.failed_step_seq == 7
    assert "step 7" in ei.value.reason
    # NO secret leakage — the reason is a selector/status string only.
    assert "cookie" not in ei.value.reason.lower()


# ---------------------------------------------------------------------------
# 2. success control  ⇒  no raise, returns a bundle
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_fetch_via_recording_success_control(tmp_path, monkeypatch):
    import services.runtime.replay_engine as re_mod

    async def _fake_replay_ok(page, steps, **kwargs):
        return SimpleNamespace(status="success", steps_completed=3, downloads=[])

    monkeypatch.setattr(re_mod, "replay", _fake_replay_ok, raising=False)
    _stub_playwright(monkeypatch)

    worker = BrowserWorker(_make_vault(tmp_path), store=_RecStore())
    job = _make_job(tenant_id="fptshop", recording_id="rec1", worker_id="ag1")

    evidence = await worker._fetch_via_recording(job, {"cookies": []}, "corr_ok")
    assert evidence.action_log[0]["status"] == "success"
    assert evidence.action_log[0]["action"] == "replay"


# ---------------------------------------------------------------------------
# 3. _handle boundary maps the fail-loud error to ok:False / REPLAY_FAILED
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_handle_maps_replay_failure_to_ok_false(tmp_path, monkeypatch):
    import services.runtime.runtime_session_client as rsc

    # BYOT O-5 (handoff v3-teach-byot-byot-done.md §3): the 4th argument is the
    # person the run acts for. Accept it — a 3-argument double raises TypeError
    # inside _handle and the result turns into SESSION_FETCH_ERROR, which would
    # hide the REPLAY_FAILED mapping this test exists to pin.
    monkeypatch.setattr(
        rsc, "fetch_session",
        lambda auth_key, worker_id, tenant_id, on_behalf_of=None: {
            "storage_state": {"cookies": []}},
        raising=False,
    )

    worker = BrowserWorker(MagicMock(), store=_RecStore())

    async def _boom(job, session_payload, correlation_id):
        raise RecordingReplayError("Selector not found at step 7", failed_step_seq=7)

    monkeypatch.setattr(worker, "_fetch_via_recording", _boom)

    job = _make_job(
        access_method="browser_recording", recording_id="rec1",
        worker_id="ag1", tenant_id="fptshop",
    )
    out = await worker._handle(job)

    assert out["ok"] is False
    assert out["mode"] == "recording"
    assert out["code"] == "REPLAY_FAILED"
    assert out["error"] == "Selector not found at step 7"
    assert out["failed_step_seq"] == 7
    # NOT a success-looking bundle.
    assert "evidence" not in out


# ---------------------------------------------------------------------------
# 4. control: a successful replay through _handle still returns ok:True + evidence
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_handle_success_still_returns_evidence(tmp_path, monkeypatch):
    import services.runtime.runtime_session_client as rsc
    from services.runtime.browser_worker import EvidenceBundle

    # Same BYOT O-5 contract as above, and here the double RECORDS the identity so
    # the happy path proves it is threaded (not merely tolerated).
    seen: dict = {}

    def _fetch(auth_key, worker_id, tenant_id, on_behalf_of=None):
        seen["on_behalf_of"] = on_behalf_of
        return {"storage_state": {"cookies": []}}

    monkeypatch.setattr(rsc, "fetch_session", _fetch, raising=False)

    worker = BrowserWorker(MagicMock(), store=_RecStore())

    async def _ok(job, session_payload, correlation_id):
        return EvidenceBundle(correlation_id=correlation_id, timestamp="t",
                              action_log=[{"action": "replay", "status": "success"}])

    monkeypatch.setattr(worker, "_fetch_via_recording", _ok)

    job = _make_job(
        access_method="browser_recording", recording_id="rec1",
        worker_id="ag1", tenant_id="fptshop", on_behalf_of="finance.lead",
    )
    out = await worker._handle(job)
    assert out["ok"] is True
    assert out["mode"] == "recording"
    assert "evidence" in out
    assert "code" not in out
    assert seen["on_behalf_of"] == "finance.lead"
