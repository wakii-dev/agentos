"""TD-0315 — the KB turn parking connection + DB-pool observability.

These are PURE unit tests (no live Postgres): a fake counting pool stands in for
``db_pool.pooled_connection`` so the two load-bearing behaviours can be asserted
deterministically without a cluster —

  * a turn RETURNS its pooled connection on ``commit()`` and re-leases lazily, so it
    holds ZERO pool connections while waiting on a (slow fake) model call;
  * N concurrent turns, all parked across their model wait at once, complete through
    a SMALL pool without a single acquire timeout (parking decouples pool occupancy
    from LLM latency — the whole point of the fix).

Plus the pool metrics: the acquire-timeout counter increments on a direct-connect
fallback, and the stats collector yields the in-use / available / size / waiting
gauges from ``psycopg_pool.get_stats()``.

The real end-to-end proof is the kb_load_test rerun through the kind ingress.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from services.runtime import db_pool
from services.api._kb_turn_conn import _ParkingConn, kb_turn_connection


# ── a fake counting pool standing in for db_pool.pooled_connection ───────────


class _FakeCursor:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        return None

    def fetchone(self):
        return None


class _FakeConn:
    """Minimal psycopg-connection stand-in — the proxy only needs cursor/rollback
    here (commit/park is driven through the lease context manager, not the conn)."""

    def __init__(self) -> None:
        self.rolled_back = False

    def cursor(self):
        return _FakeCursor()

    def rollback(self):
        self.rolled_back = True

    def commit(self):
        return None


class FakePool:
    """Tracks leased/peak counts + acquire timeouts, with a bounded ``max_size``
    semaphore so a parked-vs-held connection difference is observable."""

    def __init__(self, max_size: int = 2, acquire_timeout: float = 3.0) -> None:
        self.max_size = max_size
        self.acquire_timeout = acquire_timeout
        self._sem = threading.Semaphore(max_size)
        self._lock = threading.Lock()
        self.leased = 0
        self.peak = 0
        self.acquire_timeouts = 0

    @contextmanager
    def lease(self, _dsn: str):
        if not self._sem.acquire(timeout=self.acquire_timeout):
            with self._lock:
                self.acquire_timeouts += 1
            raise TimeoutError("pool acquire timed out")
        with self._lock:
            self.leased += 1
            self.peak = max(self.peak, self.leased)
        try:
            yield _FakeConn()
        finally:
            with self._lock:
                self.leased -= 1
            self._sem.release()


@pytest.fixture
def fake_pool(monkeypatch):
    pool = FakePool()
    monkeypatch.setattr(db_pool, "pooled_connection", pool.lease)
    return pool


# ── _ParkingConn mechanism ───────────────────────────────────────────────────


def test_lazy_lease_then_park_on_commit(fake_pool):
    conn = _ParkingConn("postgresql://u:p@h:5432/db")
    assert fake_pool.leased == 0  # lazy: nothing leased until first DB use

    conn.cursor()  # first DB op → lease
    assert fake_pool.leased == 1

    conn.commit()  # park → returned to the pool
    assert fake_pool.leased == 0

    conn.cursor()  # next DB op → re-lease a fresh connection
    assert fake_pool.leased == 1
    conn.commit()
    assert fake_pool.leased == 0


def test_rollback_parks_and_rolls_back(fake_pool):
    conn = _ParkingConn("postgresql://u:p@h:5432/db")
    conn.cursor()
    assert fake_pool.leased == 1
    conn.rollback()
    assert fake_pool.leased == 0


def test_commit_when_dormant_is_a_noop(fake_pool):
    conn = _ParkingConn("postgresql://u:p@h:5432/db")
    conn.commit()  # never leased → no-op, must not raise
    conn.rollback()
    assert fake_pool.leased == 0


def test_private_attr_miss_does_not_recurse(fake_pool):
    conn = _ParkingConn("postgresql://u:p@h:5432/db")
    with pytest.raises(AttributeError):
        _ = conn._nonexistent_private  # must not recurse through _ensure


def test_turn_holds_zero_pool_connections_during_a_slow_model_wait(fake_pool):
    """The core TD-0315 property: during the model wait the turn holds NO pooled
    connection. Models the cascade — DB write, commit (park), the slow model call,
    then a post-model DB op — and asserts 0 leased throughout the wait."""
    conn = _ParkingConn("postgresql://u:p@h:5432/db")
    conn.cursor()      # persist the user message
    conn.commit()      # commit + PARK before the model call
    assert fake_pool.leased == 0

    observed = []

    def slow_model():
        # a real guard/rewrite/compose call would sit here for seconds under load
        for _ in range(5):
            observed.append(fake_pool.leased)
            time.sleep(0.01)
        return "answer"

    slow_model()
    assert observed == [0, 0, 0, 0, 0]  # zero pooled connections for the whole wait

    conn.cursor()      # post-model DB op (guard-out / assistant row) re-leases
    assert fake_pool.leased == 1
    conn.commit()


def test_small_pool_serves_many_parked_turns_without_acquire_timeout(monkeypatch):
    """N concurrent turns, ALL parked across their model wait at the same instant,
    drain through a pool of max_size=2 with no acquire timeout and peak<=2 — proof
    that parking decouples pool occupancy from the number of in-flight turns. If
    ``commit()`` did NOT park, the first lease per turn would never be returned, so
    only 2 turns could pass the barrier and the rest would time out."""
    pool = FakePool(max_size=2, acquire_timeout=3.0)
    monkeypatch.setattr(db_pool, "pooled_connection", pool.lease)

    n = 10
    at_wait = threading.Barrier(n, timeout=8)
    errors: list[Exception] = []

    def turn() -> None:
        try:
            conn = _ParkingConn("postgresql://u:p@h:5432/db")
            conn.cursor()        # user message
            conn.commit()        # PARK — must release before the model wait
            at_wait.wait()       # all n threads here hold 0 leases if parking works
            conn.cursor()        # post-model DB op (re-lease from the small pool)
            conn.commit()
        except Exception as exc:  # noqa: BLE001 - surfaced to the assertion
            errors.append(exc)

    threads = [threading.Thread(target=turn) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert errors == []
    assert pool.acquire_timeouts == 0
    assert pool.peak <= pool.max_size


# ── kb_turn_connection lifecycle ─────────────────────────────────────────────


def test_kb_turn_connection_parks_on_clean_exit(monkeypatch):
    pool = FakePool()
    monkeypatch.setattr(db_pool, "pooled_connection", pool.lease)
    monkeypatch.setattr(
        "services.api.app.get_store",
        lambda: SimpleNamespace(dsn="postgresql://u:p@h:5432/db"),
    )
    cm = kb_turn_connection()
    conn = cm.__enter__()
    conn.cursor()  # lease
    assert pool.leased == 1
    cm.__exit__(None, None, None)  # clean turn end → commit + park
    assert pool.leased == 0


def test_kb_turn_connection_releases_on_error(monkeypatch):
    pool = FakePool()
    monkeypatch.setattr(db_pool, "pooled_connection", pool.lease)
    monkeypatch.setattr(
        "services.api.app.get_store",
        lambda: SimpleNamespace(dsn="postgresql://u:p@h:5432/db"),
    )
    with pytest.raises(RuntimeError):
        with kb_turn_connection() as conn:
            conn.cursor()
            assert pool.leased == 1
            raise RuntimeError("mid-turn boom")
    assert pool.leased == 0  # connection returned to the pool even on error


# ── the real rewrite_phase parks around the rewrite model call ───────────────


def test_rewrite_phase_releases_pool_connection_during_model_call(monkeypatch, fake_pool):
    """Exercises the REAL ``kb_answer_stages.rewrite_phase`` with the REAL parking
    proxy: a lease is held (prior reads), then the stage must park the connection
    before calling ``rewrite_question`` (the model call sees 0 pooled connections),
    and the next stage re-leases."""
    from services.runtime.ai import kb_answer_stages as stages
    from services.runtime.ai import kb_rewrite as rewrite_mod

    conn = _ParkingConn("postgresql://u:p@h:5432/db")
    conn.cursor()  # simulate stage-S/T0 reads already holding a lease
    assert fake_pool.leased == 1

    turn = SimpleNamespace(
        conn=conn,
        red=SimpleNamespace(token_map={}, redact_text=lambda s: s),
        tenant_id="fptshop", conversation_id="c1", turn_id="kbt_test",
        security_events=[], standalone_question="", search_question="xin chào",
        clean_question="xin chào", redacted_question="xin chào",
        redacted_search_question="xin chào",
    )
    monkeypatch.setattr(stages, "_local_unit_switch", lambda t, v: None)
    monkeypatch.setattr(stages, "model_history", lambda t: [])
    captured: dict[str, int] = {}

    def fake_rewrite_question(**kw):
        captured["leased_during_call"] = fake_pool.leased
        return rewrite_mod.Rewrite(question="xin chào", outcome=rewrite_mod.OUTCOME_SKIPPED)

    monkeypatch.setattr(rewrite_mod, "rewrite_question", fake_rewrite_question)

    stages.rewrite_phase(turn, visible=[], mock=False)

    assert captured["leased_during_call"] == 0  # parked across the rewrite model call
    conn.cursor()  # stage S re-leases lazily
    assert fake_pool.leased == 1
    conn.commit()


# ── the real _guard_input parks around the guard-input model call (TD-0315×T-15) ─


def test_guard_input_releases_pool_connection_during_model_call(monkeypatch, fake_pool):
    """TD-0315 × T-15 interplay: ``kb_answer._guard_input`` reads the preceding turn
    for guard CONTEXT (a DB read on ``turn.conn`` → a lease), then MUST park that
    connection before the guard model call — otherwise the input guard re-couples a
    pool slot to the (slow) guard-model wait, defeating the parking fix. Exercises the
    REAL ``_guard_input`` + REAL parking proxy; the guard model is a spy that records
    how many pool connections are held when it is consulted (must be 0)."""
    from services.runtime.ai import kb_answer
    from services.runtime.ai.guard import GuardVerdict

    conn = _ParkingConn("postgresql://u:p@h:5432/db")

    def fake_history(_conn, _tenant, _conversation, **_kw):
        # The real transcript read (``store.list_messages`` behind the memoised
        # ``kb_answer_stages.history_rows``, TD-0332) opens a cursor on turn.conn → leases.
        _conn.cursor()
        return [
            {"role": "user", "content": "nghỉ phép năm bao nhiêu ngày"},
            {"role": "assistant", "content": "12 ngày phép mỗi năm"},
            {"role": "user", "content": "thế còn ngành kia thì sao"},  # this turn (dropped)
        ]

    monkeypatch.setattr(kb_answer.store, "list_messages", fake_history)

    captured: dict = {}

    def spy_check_input(text, *, conn, surface, tenant_id, turn_id, context=None):
        captured["leased_during_call"] = fake_pool.leased
        captured["context"] = context
        return GuardVerdict("allow", "none", "input", "model", 1)

    monkeypatch.setattr(kb_answer, "check_input", spy_check_input)

    turn = SimpleNamespace(
        conn=conn,
        red=SimpleNamespace(redact_text=lambda s: s, token_map={}),
        tenant_id="fptshop", conversation_id="c1", turn_id="kbt_guard",
        clean_question="thế còn ngành kia thì sao",
    )

    assert kb_answer._guard_input(turn) is None       # allow ⇒ the cascade continues
    assert captured["leased_during_call"] == 0        # parked across the guard model call
    assert captured["context"] and "nghỉ phép năm bao nhiêu ngày" in captured["context"]
    assert fake_pool.leased == 0                      # nothing leaked after an allow


# ── pool observability (point d) ─────────────────────────────────────────────


def test_acquire_timeout_counter_increments_on_fallback(monkeypatch):
    """A pool-acquire failure in ``pooled_connection`` falls back to a direct connect
    AND increments ``agentos_db_pool_acquire_timeout_total``."""
    import psycopg
    from prometheus_client import REGISTRY

    name = "agentos_db_pool_acquire_timeout_total"
    before = REGISTRY.get_sample_value(name) or 0.0

    class _BoomPool:
        def connection(self):
            raise psycopg.OperationalError("acquire boom")

    direct = {"n": 0}

    @contextmanager
    def fake_direct(dsn):
        direct["n"] += 1
        yield _FakeConn()

    monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
    monkeypatch.setattr(db_pool, "get_pool", lambda dsn: _BoomPool())
    monkeypatch.setattr(db_pool, "_direct_connection", fake_direct)

    with db_pool.pooled_connection("postgresql://u:p@h:5432/db") as con:
        assert isinstance(con, _FakeConn)

    assert direct["n"] == 1  # fell back to a direct connect
    after = REGISTRY.get_sample_value(name) or 0.0
    assert after == before + 1.0


def test_pool_stats_collector_yields_live_gauges(monkeypatch):
    """The collector reports size / available / in-use / waiting from the pool's own
    ``get_stats()`` (in-use = size - available)."""
    collector_cls = getattr(db_pool, "_PoolStatsCollector", None)
    if collector_cls is None:
        pytest.skip("prometheus_client unavailable — gauges degrade to no-ops")

    class _StatsPool:
        def get_stats(self):
            return {"pool_size": 5, "pool_available": 2, "requests_waiting": 3}

    dsn = "postgresql://u:p@host:5432/agentos"
    monkeypatch.setitem(db_pool._pools, dsn, _StatsPool())

    families = {f.name: f for f in collector_cls().collect()}
    assert set(families) >= {
        "agentos_db_pool_size", "agentos_db_pool_available",
        "agentos_db_pool_in_use", "agentos_db_pool_requests_waiting",
    }

    def _val(fam):
        return next(s.value for s in fam.samples if s.labels.get("pool") == db_pool._dsn_host(dsn))

    assert _val(families["agentos_db_pool_size"]) == 5
    assert _val(families["agentos_db_pool_available"]) == 2
    assert _val(families["agentos_db_pool_in_use"]) == 3  # 5 - 2
    assert _val(families["agentos_db_pool_requests_waiting"]) == 3
