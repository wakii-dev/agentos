"""Worker graceful shutdown + long-activity heartbeats (TD-0278).

The ledger symptom: an HPA scale-down (``agentops-worker`` 2–5 @ CPU 70%) or a
rollout killed the pod mid-activity — embedding a 900-row workbook, generating
FAQ — and the activity restarted from scratch. Three gaps, all covered here:

1. **No SIGTERM handler.** The Deployment overrides the image ENTRYPOINT with
   ``command:``, so python is PID 1, and PID 1 IGNORES a signal with no handler
   installed. SIGTERM did nothing; the kubelet SIGKILLed after the grace period.
2. **No graceful shutdown window.** ``Worker(graceful_shutdown_timeout=...)``
   defaults to ``timedelta()`` → outstanding activities are cancelled at once.
3. **No heartbeats.** Work runs in ``asyncio.to_thread``, so Temporal could not
   distinguish "busy" from "worker died" until ``start_to_close_timeout``
   (30 min for ingest).
"""
from __future__ import annotations

import asyncio
import os
import signal
from datetime import timedelta

import pytest

from services.api.config_flags_extra import (
    WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT,
    get_activity_heartbeat_interval_s,
    get_worker_graceful_shutdown_timeout_s,
)
from services.runtime import worker as worker_mod
from services.runtime.activities import _heartbeat
from services.runtime.kb_ingest_workflow import (
    DERIVE_HEARTBEAT_TIMEOUT,
    DERIVE_TIMEOUT,
    INGEST_HEARTBEAT_TIMEOUT,
    INGEST_TIMEOUT,
    KB_DERIVE_ACTIVITY_NAME,
    KB_INGEST_ACTIVITY_NAME,
    KbIngestWorkflow,
)

# ── Config accessors ────────────────────────────────────────────────────────


def test_graceful_shutdown_timeout_default_and_env(monkeypatch):
    monkeypatch.delenv("AGENTOPS_WORKER_GRACEFUL_SHUTDOWN_S", raising=False)
    assert get_worker_graceful_shutdown_timeout_s() == WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT
    assert WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT > 0  # the SDK default (0) is the bug

    monkeypatch.setenv("AGENTOPS_WORKER_GRACEFUL_SHUTDOWN_S", "45")
    assert get_worker_graceful_shutdown_timeout_s() == 45
    # Junk / negative must fall back (never silently shorten the drain window).
    monkeypatch.setenv("AGENTOPS_WORKER_GRACEFUL_SHUTDOWN_S", "abc")
    assert get_worker_graceful_shutdown_timeout_s() == WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT
    monkeypatch.setenv("AGENTOPS_WORKER_GRACEFUL_SHUTDOWN_S", "-5")
    assert get_worker_graceful_shutdown_timeout_s() == WORKER_GRACEFUL_SHUTDOWN_S_DEFAULT


def test_heartbeat_interval_is_well_below_the_kb_heartbeat_timeout(monkeypatch):
    monkeypatch.delenv("AGENTOPS_ACTIVITY_HEARTBEAT_INTERVAL_S", raising=False)
    interval = get_activity_heartbeat_interval_s()
    assert 0 < interval
    # Even after the SDK's own throttling (max 60s) the window must not expire.
    assert interval * 3 <= INGEST_HEARTBEAT_TIMEOUT.total_seconds()


# ── SIGTERM reaches the event loop ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_sigterm_sets_the_shutdown_event():
    """Without an installed handler this signal is a no-op for PID 1."""
    loop = asyncio.get_running_loop()
    stop = worker_mod._install_shutdown_signals()
    try:
        assert not stop.is_set()
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(stop.wait(), timeout=5)
        assert stop.is_set()
    finally:
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(sig)


# ── Drain semantics ─────────────────────────────────────────────────────────


class _FakeWorker:
    """Stands in for temporalio Worker's async-context protocol."""

    def __init__(self) -> None:
        self.entered = False
        self.exited = False

    async def __aenter__(self):
        self.entered = True
        return self

    async def __aexit__(self, *exc):
        self.exited = True
        return False


@pytest.mark.asyncio
async def test_serve_until_shutdown_drains_workers_and_cancels_background(monkeypatch):
    stop = asyncio.Event()
    monkeypatch.setattr(worker_mod, "_install_shutdown_signals", lambda: stop)

    workers = [_FakeWorker(), _FakeWorker()]
    bg_state = {"cancelled": False}

    async def _dispatcher():
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            bg_state["cancelled"] = True
            raise

    async def _signal_soon():
        await asyncio.sleep(0.05)
        stop.set()

    await asyncio.gather(
        worker_mod._serve_until_shutdown(workers, [_dispatcher()]),
        _signal_soon(),
    )

    assert all(w.entered and w.exited for w in workers)
    assert bg_state["cancelled"] is True


@pytest.mark.asyncio
async def test_serve_until_shutdown_still_drains_on_worker_failure(monkeypatch):
    """A fatal worker error must not leave the other workers un-drained."""
    stop = asyncio.Event()
    monkeypatch.setattr(worker_mod, "_install_shutdown_signals", lambda: stop)

    healthy = _FakeWorker()

    class _Boom(_FakeWorker):
        async def __aenter__(self):
            self.entered = True
            raise RuntimeError("worker fatal")

    with pytest.raises(RuntimeError):
        await worker_mod._serve_until_shutdown([healthy, _Boom()], [])
    assert healthy.exited is True


# ── Heartbeat pump ──────────────────────────────────────────────────────────


@pytest.fixture()
def fake_activity(monkeypatch):
    """Pretend we are inside a Temporal activity and record heartbeats."""
    from temporalio import activity

    beats: list[dict] = []
    monkeypatch.setattr(activity, "in_activity", lambda: True)
    monkeypatch.setattr(activity, "heartbeat", lambda *d: beats.append(d[0] if d else {}))
    return beats


@pytest.mark.asyncio
async def test_heartbeating_beats_immediately_and_periodically(fake_activity):
    async with _heartbeat.heartbeating("kb_ingest", detail={"object_key": "k"},
                                      interval_s=0.01):
        await asyncio.sleep(0.08)

    assert len(fake_activity) >= 3          # immediate + several pumped beats
    assert fake_activity[0]["stage"] == "kb_ingest"
    assert fake_activity[0]["object_key"] == "k"
    assert fake_activity[-1]["beats"] >= 1  # pumped beats carry a counter


@pytest.mark.asyncio
async def test_heartbeating_stops_pumping_after_the_block(fake_activity):
    async with _heartbeat.heartbeating("kb_derive", interval_s=0.01):
        await asyncio.sleep(0.03)
    count = len(fake_activity)
    await asyncio.sleep(0.05)
    assert len(fake_activity) == count  # no task outliving the activity


@pytest.mark.asyncio
async def test_heartbeating_is_a_noop_outside_an_activity():
    """Direct calls in tests / local scripts must not blow up."""
    async with _heartbeat.heartbeating("kb_ingest", interval_s=0.01):
        await asyncio.sleep(0.03)
    assert _heartbeat.heartbeat_once("kb_ingest") is False


@pytest.mark.asyncio
async def test_heartbeat_once_swallows_sdk_errors(monkeypatch):
    from temporalio import activity

    monkeypatch.setattr(activity, "in_activity", lambda: True)

    def _raise(*_a):
        raise RuntimeError("not in activity context")

    monkeypatch.setattr(activity, "heartbeat", _raise)
    assert _heartbeat.heartbeat_once("kb_ingest") is False


# ── Workflow wiring: heartbeat_timeout on both activities ───────────────────


@pytest.mark.asyncio
async def test_kb_ingest_workflow_sets_heartbeat_timeout(monkeypatch):
    calls: list[dict] = []

    async def fake_execute_activity(name, arg, **kwargs):
        calls.append({"name": name, **kwargs})
        if name == KB_INGEST_ACTIVITY_NAME:
            return {"document_id": 7, "status": "ready"}
        return {"published": 1}

    from services.runtime import kb_ingest_workflow as wf_mod

    monkeypatch.setattr(wf_mod.workflow, "execute_activity", fake_execute_activity)

    out = await KbIngestWorkflow().run({"tenant_id": "t1", "object_key": "kb/t1/x/f.pdf"})

    assert out["document_id"] == 7
    assert out["derive"] == {"published": 1}
    by_name = {c["name"]: c for c in calls}
    assert by_name[KB_INGEST_ACTIVITY_NAME]["heartbeat_timeout"] == INGEST_HEARTBEAT_TIMEOUT
    assert by_name[KB_DERIVE_ACTIVITY_NAME]["heartbeat_timeout"] == DERIVE_HEARTBEAT_TIMEOUT
    # A heartbeat window must be far SHORTER than start_to_close — that is the
    # whole point: worker loss is detected in minutes, not after the full budget.
    assert INGEST_HEARTBEAT_TIMEOUT < INGEST_TIMEOUT
    assert DERIVE_HEARTBEAT_TIMEOUT < DERIVE_TIMEOUT
    assert INGEST_HEARTBEAT_TIMEOUT >= timedelta(seconds=60)
