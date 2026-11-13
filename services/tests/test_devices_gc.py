"""TD-0481 — the device housekeeping reaper calls all three sweeps, survives a failing
one, and is started by the app lifespan (pattern: ``recording_gc``)."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager

import pytest


class _Store:
    def __init__(self):
        self.opened = 0

    @contextmanager
    def _conn(self):
        self.opened += 1
        yield object()


@pytest.fixture
def calls(monkeypatch):
    from services.runtime.devices import denylist, jobs, pairings

    seen: list[tuple] = []
    monkeypatch.setattr(pairings, "expire_overdue",
                        lambda store, c, *, tenant_id: seen.append(("pairings", tenant_id)) or 2)
    monkeypatch.setattr(jobs, "expire_overdue",
                        lambda store, c, *, tenant_id: seen.append(("jobs", tenant_id)) or 1)
    monkeypatch.setattr(denylist, "purge_expired",
                        lambda store, c: seen.append(("denylist",)) or 3)
    from services.runtime import session_scheduled_gate

    # spec teach-recorded-workflow-e2e R-13: the pre-firing machine login check rides
    # the same loop (its own behaviour is pinned in test_teach_rec_probe*.py).
    # The reaper's tenant scope reaches the sweep (review DEV-6 / PE R-1; None = all).
    monkeypatch.setattr(session_scheduled_gate, "probe_upcoming_firings",
                        lambda store, tenant_ids=None: seen.append(
                            ("session_probes", tenant_ids)) or 0)
    from services.runtime import run_stream_events, teach_events

    # review NE-3: the 30-day retention of both live-stream logs rides the same loop.
    monkeypatch.setattr(teach_events, "purge_expired",
                        lambda c: seen.append(("teach_events",)) or 0)
    monkeypatch.setattr(run_stream_events, "purge_expired",
                        lambda c: seen.append(("run_stream",)) or 0)
    return seen


def test_one_pass_runs_every_sweep_for_every_tenant(calls):
    from services.api import devices_gc

    store = _Store()
    out = devices_gc.reap_once(store, ["fptshop", "long_chau"])
    assert out == {"ok": True, "failed": []}
    assert calls == [("pairings", "fptshop"), ("jobs", "fptshop"),
                     ("pairings", "long_chau"), ("jobs", "long_chau"), ("denylist",),
                     ("session_probes", ["fptshop", "long_chau"]), ("teach_events",),
                     ("run_stream",)]
    assert store.opened == 8  # one transaction per sweep


def test_a_failing_sweep_does_not_stop_the_others(calls, monkeypatch):
    from services.api import devices_gc
    from services.runtime.devices import jobs

    def boom(store, c, *, tenant_id):
        raise RuntimeError("db hiccup")

    monkeypatch.setattr(jobs, "expire_overdue", boom)
    before = devices_gc.DEVICES_GC_ERRORS.labels(sweep="jobs_degraded:fptshop")._value.get()
    out = devices_gc.reap_once(_Store(), ["fptshop"])
    assert out == {"ok": False, "failed": ["jobs_degraded:fptshop"]}
    assert ("pairings", "fptshop") in calls and ("denylist",) in calls
    after = devices_gc.DEVICES_GC_ERRORS.labels(sweep="jobs_degraded:fptshop")._value.get()
    assert after == before + 1


def test_rows_settled_are_counted_per_sweep(calls):
    from services.api import devices_gc

    metric = devices_gc.DEVICES_GC_ROWS.labels(sweep="denylist_purged")
    before = metric._value.get()
    devices_gc.reap_once(_Store(), [])
    assert metric._value.get() == before + 3


def test_the_app_lifespan_starts_the_devices_reaper(monkeypatch):
    from fastapi.testclient import TestClient

    from services.api import devices_gc
    import services.api.app as app_mod

    started = []

    async def fake_loop(*_a, **_k):
        started.append(True)
        await asyncio.Event().wait()

    monkeypatch.setattr(devices_gc, "reaper_loop", fake_loop)
    with TestClient(app_mod.app):
        pass
    assert started == [True]


def test_one_pass_runs_clean_on_migrated_postgres(pg_store):
    """The real sweeps' SQL runs on the real schema (no fakes)."""
    from services.api import devices_gc

    assert devices_gc.reap_once(pg_store, ["fptshop"]) == {"ok": True, "failed": []}
