"""Quota / rate-limit component tests (spec enterprise-scale-25k R-8).

Proves the shared Redis fixed-window quota (``services.api.rate_limit_redis``):

* N requests over the limit ⇒ a block with ``retry_after`` (component) and a 429
  with a ``Retry-After`` header + a Vietnamese ``message_vi`` (HTTP, both routes);
* two app instances sharing ONE Redis do NOT multiply the limit (the whole point
  of moving off the per-process limiter);
* Redis down ⇒ a per-pod in-process fallback (documented: limits become per-pod);
* a Redis op error ⇒ the SAME fail-safe fallback (never a 5xx);
* per-tenant and per-user buckets are independent (tenant isolation + fairness:
  a user over their own limit does not consume the shared tenant budget).

Redis is simulated with a minimal protocol double (there is no ``fakeredis`` in
the repo; the canonical approach — see ``test_rate_limiter_tenant_config`` — runs
with Redis unavailable). The double emulates the ONE command the limiter issues
(``eval`` of the INCR+EXPIRE-on-first script); the real-Redis multi-pod proof runs
in the Stage-2 kind E2E.
"""
from __future__ import annotations

import time

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from services.api import rate_limit_redis as rl
from services.api.auth import Principal, make_dev_token
from services.api.rate_limit_redis import QuotaLimiter, _LocalCounter, quota_guard, quota_key


@pytest.fixture(autouse=True)
def _reset_quota():
    """Isolate the module singleton's in-process counter per test (mirrors the
    ``_reset_rate_limits`` autouse fixtures used by the teams-limiter tests)."""
    rl.reset()
    yield
    rl.reset()


# ── test doubles ──────────────────────────────────────────────────────────────


class _FakeRedis:
    """Shared in-memory Redis double for the ONE command the limiter uses:
    ``eval(_INCR_EXPIRE_LUA, 1, key, ttl)``. Emulates INCR + EXPIRE-on-first on a
    dict with per-key expiry. ONE instance shared by two ``QuotaLimiter`` objects
    models two pods pointed at one Redis."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.expiry: dict[str, float] = {}
        self.eval_calls = 0

    def eval(self, _script: str, _numkeys: int, key: str, ttl: int) -> int:  # noqa: D401
        self.eval_calls += 1
        now = time.time()
        if self.expiry.get(key, 0.0) <= now:
            self.counts[key] = 0
            self.expiry[key] = now + float(ttl)
        self.counts[key] += 1
        return self.counts[key]


class _BoomRedis:
    """A client whose command always fails — proves fail-safe degrade to local."""

    def eval(self, *_a, **_k):  # noqa: D401
        raise RuntimeError("redis boom")


def _local_limiter() -> QuotaLimiter:
    """A limiter with Redis OFF and its OWN local counter (one isolated pod)."""
    return QuotaLimiter(redis_client=None, local=_LocalCounter())


# ── component: over-limit ⇒ block + retry_after ────────────────────────────────


def test_n_requests_over_user_limit_block_with_retry_after():
    lim = _local_limiter()
    results = [lim.check("fptshop", "alice", user_rpm=3, tenant_rpm=1000) for _ in range(5)]
    assert [r.allowed for r in results] == [True, True, True, False, False]
    blocked = results[3]
    assert blocked.scope == "user"
    assert blocked.limit == 3
    assert 1 <= blocked.retry_after <= 60


def test_tenant_limit_blocks_across_distinct_users():
    """Many distinct users (so no USER bucket trips) saturate the tenant bucket."""
    lim = _local_limiter()
    decisions = [
        lim.check("fptshop", f"user{i}", user_rpm=1000, tenant_rpm=4)
        for i in range(6)
    ]
    assert [d.allowed for d in decisions] == [True, True, True, True, False, False]
    assert decisions[4].scope == "tenant"
    assert decisions[4].limit == 4


# ── component: shared Redis ⇒ limit NOT multiplied across pods ─────────────────


def test_two_pods_share_one_redis_do_not_multiply_the_limit():
    shared = _FakeRedis()
    pod_a = QuotaLimiter(redis_client=shared)
    pod_b = QuotaLimiter(redis_client=shared)

    # user_rpm=4: three requests hit pod A, the next hit pod B — the limit is the
    # SUM across pods, not 4-per-pod. The 5th (on B) is blocked.
    assert pod_a.check("fptshop", "bob", user_rpm=4, tenant_rpm=1000).allowed
    assert pod_a.check("fptshop", "bob", user_rpm=4, tenant_rpm=1000).allowed
    assert pod_a.check("fptshop", "bob", user_rpm=4, tenant_rpm=1000).allowed
    assert pod_b.check("fptshop", "bob", user_rpm=4, tenant_rpm=1000).allowed
    blocked = pod_b.check("fptshop", "bob", user_rpm=4, tenant_rpm=1000)
    assert not blocked.allowed and blocked.scope == "user"
    assert shared.eval_calls >= 5  # both pods drove the SAME Redis counter


def test_redis_down_falls_back_to_local_and_is_per_pod():
    """Redis down ⇒ each pod enforces its OWN local counter (documented tradeoff:
    with N pods the effective limit is N×)."""
    pod_a = _local_limiter()
    pod_b = _local_limiter()  # distinct local counter = distinct pod
    # Each pod independently allows up to user_rpm=2 then blocks (per-pod).
    assert [pod_a.check("fptshop", "carol", user_rpm=2, tenant_rpm=1000).allowed
            for _ in range(3)] == [True, True, False]
    # The second pod is NOT affected by the first (per-pod, so 2× total) — this is
    # the explicit degradation, verified so the tradeoff is not a silent surprise.
    assert [pod_b.check("fptshop", "carol", user_rpm=2, tenant_rpm=1000).allowed
            for _ in range(3)] == [True, True, False]


def test_redis_op_error_degrades_to_local_never_raises():
    lim = QuotaLimiter(redis_client=_BoomRedis(), local=_LocalCounter())
    # Despite every eval() raising, checks succeed via the local fallback.
    results = [lim.check("fptshop", "dave", user_rpm=2, tenant_rpm=1000) for _ in range(3)]
    assert [r.allowed for r in results] == [True, True, False]


# ── component: isolation + fairness ────────────────────────────────────────────


def test_tenant_isolation_buckets_are_independent():
    lim = _local_limiter()
    # Exhaust fptshop's user bucket.
    for _ in range(3):
        lim.check("fptshop", "eve", user_rpm=3, tenant_rpm=1000)
    assert not lim.check("fptshop", "eve", user_rpm=3, tenant_rpm=1000).allowed
    # The SAME username under a different tenant is unaffected (hard key separation).
    assert lim.check("long_chau", "eve", user_rpm=3, tenant_rpm=1000).allowed


def test_user_over_limit_does_not_consume_tenant_budget():
    """Fairness (R-5): a user hammering past their own limit must not drain the
    shared tenant budget and starve their tenant-mates."""
    lim = _local_limiter()
    # noisy_user floods well past user_rpm=2 (10 attempts). Only the first 2 count
    # toward the tenant bucket; the rest are rejected at the user gate first.
    for _ in range(10):
        lim.check("fptshop", "noisy", user_rpm=2, tenant_rpm=5)
    # tenant bucket consumed = 2 (noisy's allowed) → 3 budget left. Three other
    # users still get through (would be impossible if blocked attempts counted).
    assert lim.check("fptshop", "u1", user_rpm=2, tenant_rpm=5).allowed
    assert lim.check("fptshop", "u2", user_rpm=2, tenant_rpm=5).allowed
    assert lim.check("fptshop", "u3", user_rpm=2, tenant_rpm=5).allowed
    # Now the tenant bucket (2 + 3 = 5) is full → the next distinct user is blocked
    # on the TENANT scope.
    blocked = lim.check("fptshop", "u4", user_rpm=2, tenant_rpm=5)
    assert not blocked.allowed and blocked.scope == "tenant"


# ── component: key convention (R-17) + window rollover ─────────────────────────


def test_quota_key_follows_r17_convention():
    assert quota_key("fptshop", "user", "alice", 29073612) == \
        "quota:v1:fptshop:user:alice:29073612"
    assert quota_key("long_chau", "tenant", "long_chau", 1) == \
        "quota:v1:long_chau:tenant:long_chau:1"


def test_window_rollover_resets_the_counter(monkeypatch):
    """A new minute uses a new key, so the count resets (fixed window)."""
    clock = {"t": 1_000_000.0}

    class _Clock:
        @staticmethod
        def time() -> float:
            return clock["t"]

    monkeypatch.setattr(rl, "time", _Clock)
    lim = _local_limiter()
    for _ in range(3):
        lim.check("fptshop", "fred", user_rpm=3, tenant_rpm=1000)
    assert not lim.check("fptshop", "fred", user_rpm=3, tenant_rpm=1000).allowed
    # Advance past the window → fresh bucket → allowed again.
    clock["t"] += 61
    assert lim.check("fptshop", "fred", user_rpm=3, tenant_rpm=1000).allowed


# ── component: metrics ──────────────────────────────────────────────────────────


def test_decisions_metric_records_scope_and_result():
    def _val(scope: str, result: str) -> float:
        return rl.QUOTA_DECISIONS.labels(scope, result)._value.get()

    before_allow = _val("user", "allow")
    before_block = _val("user", "block")
    lim = _local_limiter()
    lim.check("fptshop", "gina", user_rpm=1, tenant_rpm=1000)   # allow (user), allow (tenant)
    lim.check("fptshop", "gina", user_rpm=1, tenant_rpm=1000)   # block (user)
    assert _val("user", "allow") == before_allow + 1
    assert _val("user", "block") == before_block + 1


# ── HTTP dependency: 429 envelope + Retry-After (both routes) ──────────────────


def _probe_app() -> TestClient:
    app = FastAPI()

    @app.get("/probe")
    def probe(p: Principal = Depends(quota_guard)):  # noqa: ANN202
        return {"ok": True, "user": p.username}

    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def test_dependency_returns_429_with_retry_after_and_vietnamese_message(monkeypatch):
    monkeypatch.setattr(rl, "_user_rpm", lambda: 3)
    client = _probe_app()
    for _ in range(3):
        assert client.get("/probe", headers=_hdr("finance.approver")).status_code == 200
    resp = client.get("/probe", headers=_hdr("finance.approver"))
    assert resp.status_code == 429
    assert int(resp.headers["Retry-After"]) >= 1
    detail = resp.json()["detail"]
    assert detail["error"] == "RATE_LIMITED"
    assert detail["scope"] == "user"
    assert detail["retry_after"] >= 1
    # Friendly Vietnamese copy for the FE (not raw "429 Too Many Requests").
    assert "Vui lòng thử lại" in detail["message_vi"]


def test_dependency_is_a_noop_when_quota_disabled(monkeypatch):
    monkeypatch.setattr(rl, "_quota_enabled", lambda: False)
    monkeypatch.setattr(rl, "_user_rpm", lambda: 1)
    client = _probe_app()
    # Well past the (disabled) limit — never blocks.
    for _ in range(5):
        assert client.get("/probe", headers=_hdr("finance.approver")).status_code == 200


# ── HTTP wiring: the real /kb/chat and /ai/chat carry the guard ────────────────


def test_kb_chat_route_is_quota_guarded(monkeypatch):
    """``user_rpm=0`` blocks the FIRST request, so the 429 fires BEFORE the KB turn
    runs — proving the guard is wired without needing the LLM/retrieval machinery."""
    monkeypatch.setattr(rl, "_user_rpm", lambda: 0)
    from services.api.app import app

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post("/kb/chat", headers=_hdr("finance.approver"),
                       json={"message": "chính sách nghỉ phép"})
    assert resp.status_code == 429
    assert int(resp.headers["Retry-After"]) >= 1
    assert resp.json()["detail"]["error"] == "RATE_LIMITED"
    assert "Vui lòng thử lại" in resp.json()["detail"]["message_vi"]


def test_ai_chat_route_is_quota_guarded(monkeypatch):
    """``/ai/chat`` with no Anthropic key returns a 200 'not configured' body while
    under quota; the (rpm+1)th request is 429 from the shared guard (which replaced
    the former in-memory limiter)."""
    monkeypatch.setattr(rl, "_user_rpm", lambda: 3)
    from services.api.app import app

    client = TestClient(app, raise_server_exceptions=False)
    for _ in range(3):
        r = client.post("/ai/chat", headers=_hdr("finance.lead"),
                        json={"message": "xin chào"})
        assert r.status_code == 200
    blocked = client.post("/ai/chat", headers=_hdr("finance.lead"),
                          json={"message": "xin chào"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json()["detail"]["error"] == "RATE_LIMITED"
