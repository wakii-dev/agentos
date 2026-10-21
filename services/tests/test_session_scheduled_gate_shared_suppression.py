"""TD-0141 — the scheduled-lane owner-alert suppression window is SHARED across worker
pods (a Redis key claimed SET NX EX), not a per-process dict.

With N worker pods each holding its own table, one dead login on a cron schedule alerted
up to N times per window (and again after every pod restart). These pins use an in-test
Redis double (fakeredis is not a dependency) and simulate a second pod by clearing the
per-process table between firings.
"""
from __future__ import annotations

import logging

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from services.runtime import redis_keys as rk
from services.runtime import session_scheduled_gate as gate
from services.runtime.session_probe_types import ProbeReason
from services.tests.test_session_scheduled_gate_alert import _TENANT, _WF_ID, _row, _Verdict


class _FakeRedis:
    """The two commands the gate uses: ``SET NX EX`` and ``DEL``."""

    def __init__(self, *, fail: bool = False):
        self.store: dict[str, tuple[str, int]] = {}
        self.fail = fail

    def set(self, key, value, *, nx=False, ex=None):
        if self.fail:
            raise RedisConnectionError("redis down")
        if nx and key in self.store:
            return None
        self.store[key] = (value, ex)
        return True

    def delete(self, *keys):
        for key in keys:
            self.store.pop(key, None)
        return len(keys)


@pytest.fixture(autouse=True)
def _clean():
    gate._alerted_at.clear()
    yield
    gate._alerted_at.clear()


@pytest.fixture
def redis_client(monkeypatch):
    client = _FakeRedis()
    monkeypatch.setattr(gate, "_suppression_client", lambda: client)
    return client


@pytest.fixture
def sent(monkeypatch):
    calls: list = []
    monkeypatch.setattr(
        "services.runtime.session_gate.alert_sessions_dead",
        lambda dead, *, workflow_name: calls.append(dead),
    )
    monkeypatch.setattr(
        "services.runtime.session_reconcile.session_owner",
        lambda vault, key, tenant_id: "owner@example.com",
    )
    monkeypatch.setattr(
        "services.runtime.session_run_gate.required_session_keys",
        lambda store, inputs, defn, *, tenant_id: {"sess_a"},
    )
    return calls


async def _fire(monkeypatch, rows):
    from temporalio.exceptions import ApplicationError

    async def _evaluate(vault, keys, *, tenant_id, lane):
        return _Verdict(rows)

    monkeypatch.setattr("services.runtime.session_run_gate.evaluate_session_gate", _evaluate)
    with pytest.raises(ApplicationError):
        await gate.assert_scheduled_sessions_live(
            object(), {}, {}, tenant_id=_TENANT, workflow_def_id=_WF_ID, vault=object()
        )


def _probe_error_count(kind: str) -> float:
    from prometheus_client import REGISTRY

    return REGISTRY.get_sample_value(
        "agentos_session_probe_errors_total",
        {"phase": "scheduled_alert_suppression", "kind": kind},
    ) or 0.0


@pytest.mark.asyncio
async def test_two_pods_share_one_window(monkeypatch, sent, redis_client):
    rows = [_row("sess_a", ProbeReason.EXPIRED)]
    await _fire(monkeypatch, rows)
    gate._alerted_at.clear()  # a second worker pod: its own process memory is empty
    await _fire(monkeypatch, rows)

    assert len(sent) == 1, "the window must be shared across pods, not per-process"
    key = rk.scheduled_alert_suppression_key(
        _TENANT, _WF_ID, "sess_a", ProbeReason.EXPIRED.value)
    assert redis_client.store[key][1] == rk.SCHEDULED_ALERT_SUPPRESSION_TTL_S
    assert "sess_a" not in key, "the session key must be hashed, never raw in the keyspace"
    assert gate._alerted_at == {}, "Redis mode does not also fill the per-process table"


@pytest.mark.asyncio
async def test_a_failed_alert_releases_its_claim(monkeypatch, sent, redis_client):
    def _boom(dead, *, workflow_name):
        raise RuntimeError("FPTChat down")

    monkeypatch.setattr("services.runtime.session_gate.alert_sessions_dead", _boom)
    await _fire(monkeypatch, [_row("sess_a", ProbeReason.EXPIRED)])
    assert redis_client.store == {}, "an unsent alert must retry on the next firing"


@pytest.mark.asyncio
async def test_no_redis_degrades_loudly_to_the_per_process_window(monkeypatch, sent, caplog):
    monkeypatch.setattr(gate, "_suppression_client", lambda: None)
    before = _probe_error_count("redis_unavailable")
    rows = [_row("sess_a", ProbeReason.EXPIRED)]
    with caplog.at_level(logging.WARNING, logger=gate.logger.name):
        await _fire(monkeypatch, rows)
        await _fire(monkeypatch, rows)

    assert len(sent) == 1, "the degraded window still bounds one pod"
    assert _probe_error_count("redis_unavailable") == before + 2
    assert any("degraded to a per-process window" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_a_redis_error_degrades_without_losing_the_alert(monkeypatch, sent):
    monkeypatch.setattr(gate, "_suppression_client", lambda: _FakeRedis(fail=True))
    before = _probe_error_count("redis_error")
    await _fire(monkeypatch, [_row("sess_a", ProbeReason.EXPIRED)])

    assert len(sent) == 1, "a Redis fault must never suppress a first alert"
    assert _probe_error_count("redis_error") == before + 1
