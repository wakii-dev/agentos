"""#2711 — the api's event loop never waits for the DB pool, and a burst of MCP "choices"
loads cannot drain it.

Root cause (reproduced at unit level by ``test_legacy_sync_acquire_blocks_the_loop``): an
``async def`` did ``with store._conn()`` — a SYNC pool acquire ON the loop — and held the
connection across the MCP ``await``. With the pool drained the acquire blocked the whole loop
(the holders run on that same loop, so they could not release): ``/health`` stalled, then
``pool acquire failed`` and unbounded direct-connect fallbacks.

Fix under test (``services/runtime/db_async.py``): ``async_connection`` acquires/releases in a
worker thread; ``options_connection`` adds ONE shared limit (half the pool); the nested
``worker_of_run`` acquire is gone; the approvals read/decide path runs its sync DB off the loop.

Pure unit tests with a fake pool shaped like ``psycopg_pool`` (blocking acquire in the CALLER
thread, ``PoolTimeout``-class error when drained); no PostgreSQL, no cluster.

Red when the fix is reverted:
  * ``test_choices_burst_does_not_block_the_loop`` / ``..._no_fallback`` — call sites back on
    ``with store._conn()``;
  * ``test_options_load_concurrency_is_bounded_and_shared`` — the limit removed or per-door;
  * ``test_acquire_and_release_run_off_the_loop_thread`` / ``test_cancel_*`` — helper back on
    the loop / unshielded;
  * ``test_release_does_not_wait_behind_blocked_acquires`` / ``test_release_runs_on_the_
    dedicated_executor`` — release back on the default (acquire-shared) executor;
  * ``test_connection_acquired_after_the_loop_closed_is_returned`` — give-back that needs
    the loop (a closed loop leaks the connection);
  * ``test_no_nested_acquire_*`` — ``worker_of_run`` back on the store while a conn is held;
  * ``test_no_sync_store_acquire_in_async_defs`` — AST guard over the four doors;
  * ``test_approvals_routes_run_their_sync_db_off_the_loop`` — a route back on the loop.
"""
from __future__ import annotations

import ast
import asyncio
import sys
import threading
import time
import types
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from services.runtime import db_async, db_pool
from services.runtime.tools import mcp_options
from services.runtime.tools.mcp_options import Choice

DSN = "postgresql://u:p@h:5432/db"
SOURCE = {"server": "srv", "tool": "search", "items": "/items", "value": "k", "label": "n"}
LAG_MAX_S = 0.35      # the loop may not be held longer than this by any DB wait
POOL_WAIT_S = 0.8     # how long a drained fake pool blocks the acquiring thread


class FakeConn:
    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass


class FakePool:
    """``psycopg_pool``-shaped: ``connection()`` -> CM whose ``__enter__`` BLOCKS the calling
    thread while drained and raises an acquire-class error after ``wait_s`` (``PoolTimeout``)."""

    def __init__(self, size: int, wait_s: float = POOL_WAIT_S) -> None:
        self.size, self.wait_s = size, wait_s
        self._free = threading.Semaphore(size)
        self._lock = threading.Lock()
        self.in_use = self.max_in_use = self.enters = self.fallbacks = 0
        self.enter_threads: set[int] = set()
        self.exit_threads: set[int] = set()
        self._err = db_pool._pool_acquire_errors()[0]

    def connection(self) -> Any:
        pool = self

        class _CM:
            def __enter__(self) -> FakeConn:
                if not pool._free.acquire(timeout=pool.wait_s):
                    raise pool._err("pool acquire timeout")
                with pool._lock:
                    pool.enters += 1
                    pool.in_use += 1
                    pool.max_in_use = max(pool.max_in_use, pool.in_use)
                    pool.enter_threads.add(threading.get_ident())
                return FakeConn()

            def __exit__(self, *exc: Any) -> bool:
                with pool._lock:
                    pool.in_use -= 1
                    pool.exit_threads.add(threading.get_ident())
                pool._free.release()
                return False

        return _CM()


class _Store:
    """The one store door the code under test uses: ``_conn()`` via the canonical pool path."""

    @contextmanager
    def _conn(self):
        with db_pool.pooled_connection(DSN) as con:
            yield con


@pytest.fixture
def pool(monkeypatch):
    """A 2-connection fake pool behind ``pooled_connection`` (+ counting direct fallback)."""
    fake = FakePool(2)
    monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
    monkeypatch.setenv("AGENTOS_DB_POOL_MAX_SIZE", "2")
    monkeypatch.setattr(db_async, "_slots", None)  # the limiter is rebuilt per test/loop
    monkeypatch.setattr(db_pool, "get_pool", lambda dsn: fake)

    @contextmanager
    def _direct(dsn):
        fake.fallbacks += 1  # = the unbounded fallback of the incident (logged as "pool acquire failed")
        yield FakeConn()

    monkeypatch.setattr(db_pool, "_direct_connection", _direct)
    return fake


def _slow_load(delay: float = 0.05, probe: dict | None = None):
    async def load_options(*_a: Any, **_k: Any) -> list[Choice]:
        if probe is not None:
            probe["active"] += 1
            probe["peak"] = max(probe["peak"], probe["active"])
        try:
            await asyncio.sleep(delay)  # the slow "dial" to the MCP gateway, conn held
        finally:
            if probe is not None:
                probe["active"] -= 1
        return [Choice("a", "A")]

    return load_options


async def _under_health_probe(work) -> tuple[Any, float]:
    """Run ``work()`` while a coroutine measures the longest stall of the event loop."""
    lags: list[float] = []
    stop = asyncio.Event()

    async def health() -> None:
        last = time.perf_counter()
        while not stop.is_set():
            await asyncio.sleep(0.005)
            now = time.perf_counter()
            lags.append(now - last - 0.005)
            last = now

    probe = asyncio.create_task(health())
    try:
        return await work(), max(lags or [0.0])
    finally:
        stop.set()
        await probe


def _burst(n: int = 8):
    # first-call imports are not DB waits: do them before the loop-lag probe starts
    import services.runtime.intent.slot_values  # noqa: F401
    import services.runtime.tools.mcp_client_hub  # noqa: F401
    import services.runtime.tools.option_exclusions  # noqa: F401
    from services.api import _approval_options as ao

    async def work():
        return await asyncio.gather(*[
            ao._tool_choices(_Store(), SOURCE, tenant_id="t", query="", token=None, sub="u")
            for _ in range(n)])

    return work


# ── (a) the loop is never blocked; no fallback storm ─────────────────────────

def test_choices_burst_does_not_block_the_loop(pool, monkeypatch):
    monkeypatch.setattr(mcp_options, "load_options", _slow_load())
    got, worst_lag = asyncio.run(_under_health_probe(_burst()))
    assert all(r == [Choice("a", "A")] for r in got)
    assert worst_lag < LAG_MAX_S, f"event loop stalled {worst_lag:.2f}s by the DB pool"


def test_choices_burst_makes_no_direct_fallback_and_stays_in_the_pool(pool, monkeypatch):
    monkeypatch.setattr(mcp_options, "load_options", _slow_load())
    asyncio.run(_under_health_probe(_burst(12)))
    assert pool.fallbacks == 0  # no 'pool acquire failed' -> direct_connect
    assert pool.max_in_use <= db_async.options_concurrency() <= pool.size
    assert pool.in_use == 0  # every connection came back


def test_legacy_sync_acquire_blocks_the_loop(pool, monkeypatch):
    """Control (the root cause): the SAME burst with the old ``with store._conn()`` on the loop
    stalls it for the whole pool wait and falls back — proves this harness sees the bug."""
    from services.api import _approval_options as ao

    @asynccontextmanager
    async def legacy(store):
        with store._conn() as conn:  # the removed pattern: sync acquire on the loop
            yield conn

    monkeypatch.setattr(ao, "options_connection", legacy)
    monkeypatch.setattr(mcp_options, "load_options", _slow_load())
    _got, worst_lag = asyncio.run(_under_health_probe(_burst(6)))
    assert worst_lag >= POOL_WAIT_S * 0.8
    assert pool.fallbacks >= 1


# ── (b) one shared, bounded limit ────────────────────────────────────────────

def test_options_load_concurrency_is_bounded_and_shared(pool, monkeypatch):
    from services.api import _approval_actor_ready as ready
    from services.api import _approval_options as ao

    monkeypatch.setenv("AGENTOS_DB_POOL_MAX_SIZE", "8")
    assert db_async.OPTIONS_POOL_SHARE == 0.5 and db_async.options_concurrency() == 4
    monkeypatch.setenv("AGENTOS_DB_POOL_MAX_SIZE", "1")
    assert db_async.options_concurrency() == 1  # never zero
    monkeypatch.setenv("AGENTOS_DB_POOL_MAX_SIZE", "8")
    pool.size, pool._free = 8, threading.Semaphore(8)  # room for the limit to be what binds
    probe = {"active": 0, "peak": 0}
    monkeypatch.setattr(mcp_options, "load_options", _slow_load(0.02, probe))

    async def call_read(*_a: Any, **_k: Any):  # the ``_read_field`` door counts on the SAME probe
        probe["active"] += 1
        probe["peak"] = max(probe["peak"], probe["active"])
        try:
            await asyncio.sleep(0.02)
        finally:
            probe["active"] -= 1
        return SimpleNamespace(output={"f": "v"})

    monkeypatch.setattr(mcp_options, "call_read", call_read)
    monkeypatch.setattr(mcp_options, "server_serving_read", lambda *a, **k: "srv")
    monkeypatch.setattr(mcp_options, "owner_usage", lambda *a, **k: None)
    monkeypatch.setattr("services.runtime.workers.membership.worker_of_run", lambda t, r: "w")

    def decision(i: int):
        return ready._Decision(store=_Store(), appr={"step_id": "s"}, run={"run_id": "r"},
                               definition={}, token=None, sub="u", answers={})

    async def work():
        loads = [ao._tool_choices(_Store(), SOURCE, tenant_id="t", query="", token=None, sub="u")
                 for _ in range(16)]
        reads = [ready._read_field(decision(i), "w", "tool", {"a": str(i)}, "f") for i in range(16)]
        return await asyncio.gather(*loads, *reads)

    asyncio.run(work())
    assert probe["peak"] == 4  # two doors, ONE limit: half of the pool of 8
    assert pool.max_in_use <= 4 and pool.in_use == 0


# ── observability: a pool acquire ON the loop thread is measured ──────────────

def _loop_acquires(outcome: str) -> float:
    from prometheus_client import REGISTRY

    return REGISTRY.get_sample_value(
        "agentos_db_pool_loop_acquire_seconds_count", {"outcome": outcome}) or 0.0


def test_pool_acquire_on_the_loop_thread_is_measured_and_off_loop_is_not(pool):
    before = _loop_acquires("ok")

    def use() -> None:
        with db_pool.pooled_connection(DSN):
            pass

    async def main():
        await asyncio.to_thread(use)  # off the loop (what db_async does): not counted
        assert _loop_acquires("ok") == before
        use()  # a sync caller ON the loop: counted, so a remaining one is visible
        assert _loop_acquires("ok") == before + 1

    asyncio.run(main())
    use()  # plain thread, no loop: not counted
    assert _loop_acquires("ok") == before + 1
    assert pool.fallbacks == 0


# ── (c) the helper itself ────────────────────────────────────────────────────

def test_acquire_and_release_run_off_the_loop_thread(pool):
    seen: dict[str, Any] = {}

    async def main():
        seen["loop"] = threading.get_ident()
        async with db_async.async_connection(_Store()) as conn:
            seen["body"] = threading.get_ident()
            assert isinstance(conn, FakeConn)
            assert pool.in_use == 1

    asyncio.run(main())
    assert seen["body"] == seen["loop"]  # the body keeps using conn on the loop, as before
    assert seen["loop"] not in pool.enter_threads and seen["loop"] not in pool.exit_threads
    assert pool.enters == 1 and pool.in_use == 0


def test_async_connection_accepts_a_dsn_and_keeps_the_sync_contract(pool):
    async def main():
        async with db_async.async_connection(DSN):
            pass
        with pytest.raises(ValueError, match="boom"):  # a body error propagates, conn returned
            async with db_async.async_connection(DSN):
                raise ValueError("boom")

    asyncio.run(main())
    assert pool.enters == 2 and pool.in_use == 0 and pool.fallbacks == 0


class _BlockingCM:
    """A store door whose acquire blocks in the worker thread until released."""

    def __init__(self) -> None:
        self.inside = threading.Event()
        self.go = threading.Event()
        self.exits: list[Any] = []

    def __enter__(self) -> str:
        self.inside.set()
        assert self.go.wait(5)
        return "conn"

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.exits.append(exc_type)
        return False


def test_cancel_during_acquire_still_returns_the_connection():
    cm = _BlockingCM()
    store = SimpleNamespace(_conn=lambda: cm)

    async def main():
        async def user():
            async with db_async.async_connection(store):
                await asyncio.sleep(5)

        task = asyncio.create_task(user())
        assert await asyncio.to_thread(cm.inside.wait, 2)  # worker thread is inside __enter__
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        cm.go.set()  # the acquire completes AFTER the caller is gone
        for _ in range(200):
            if cm.exits:
                break
            await asyncio.sleep(0.01)

    asyncio.run(main())
    assert cm.exits == [asyncio.CancelledError]  # given back (rolled back), never leaked


def test_cancel_while_the_connection_is_held_releases_it():
    cm = _BlockingCM()
    cm.go.set()
    store = SimpleNamespace(_conn=lambda: cm)

    async def main():
        async def user():
            async with db_async.async_connection(store):
                await asyncio.sleep(5)  # e.g. the MCP dial; wait_for cancels it

        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(user(), timeout=0.05)

    asyncio.run(main())
    assert len(cm.exits) == 1 and cm.exits[0] is not None  # released with the error: rolled back


def test_release_does_not_wait_behind_blocked_acquires():
    """Pool drained: every default-executor thread sits in an acquire. A holder's release must
    NOT queue behind them (it would wait for their pool timeout: self-lock)."""
    from concurrent.futures import ThreadPoolExecutor

    holder = _BlockingCM()
    holder.go.set()
    blockers = [_BlockingCM(), _BlockingCM()]

    async def main():
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=2))
        gates: list[asyncio.Task] = []
        try:
            async def use():
                async with db_async.async_connection(SimpleNamespace(_conn=lambda: holder)):
                    gates.extend(asyncio.create_task(_hold(b)) for b in blockers)
                    await _wait_inside(blockers)  # default executor fully taken

            await asyncio.wait_for(use(), timeout=3)
            assert len(holder.exits) == 1  # released while both acquires are STILL blocked
            assert not any(b.go.is_set() for b in blockers)
        finally:
            for b in blockers:
                b.go.set()
            await asyncio.gather(*gates, return_exceptions=True)

    asyncio.run(main())


async def _hold(cm: "_BlockingCM") -> None:
    async with db_async.async_connection(SimpleNamespace(_conn=lambda: cm)):
        pass


async def _wait_inside(cms: "list[_BlockingCM]") -> None:
    for _ in range(300):
        if all(c.inside.is_set() for c in cms):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("acquires never reached the worker threads")


def test_release_runs_on_the_dedicated_executor():
    names: list[str] = []

    class _CM(_BlockingCM):
        def __exit__(self, exc_type, exc, tb) -> bool:
            names.append(threading.current_thread().name)
            return False

    cm = _CM()
    cm.go.set()

    async def main():
        async with db_async.async_connection(SimpleNamespace(_conn=lambda: cm)):
            pass

    asyncio.run(main())
    assert len(names) == 1 and names[0].startswith(db_async.RELEASE_THREAD_PREFIX)


def test_connection_acquired_after_the_loop_closed_is_returned():
    """The caller is cancelled mid-acquire and the loop is closed before the worker thread
    gets its connection: it must still be given back (no loop needed to do it)."""
    cm = _BlockingCM()
    store = SimpleNamespace(_conn=lambda: cm)
    loop = asyncio.new_event_loop()

    async def main():
        async def user():
            async with db_async.async_connection(store):
                pass

        task = asyncio.create_task(user())
        assert await asyncio.to_thread(cm.inside.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    try:
        loop.run_until_complete(main())
    finally:
        loop.close()  # does not wait for the still-blocked worker thread
    cm.go.set()  # the acquire completes AFTER the loop is gone
    for _ in range(300):
        if cm.exits:
            break
        time.sleep(0.01)
    assert cm.exits == [asyncio.CancelledError]


# ── (d) no nested acquire ────────────────────────────────────────────────────

def _patch_read_door(monkeypatch, nested: list[Any]) -> None:
    def worker_of_run(target: Any, run_id: str) -> str:
        nested.append(target)
        if hasattr(target, "_conn"):  # the old call: a SECOND acquire while one is held
            with target._conn():
                pass
        return "w1"

    async def call_read(conn, **kw: Any):
        return SimpleNamespace(output={"f": "v", "key": "K"})

    monkeypatch.setattr("services.runtime.workers.membership.worker_of_run", worker_of_run)
    monkeypatch.setattr(mcp_options, "call_read", call_read)
    monkeypatch.setattr(mcp_options, "server_serving_read", lambda *a, **k: "srv")
    monkeypatch.setattr(mcp_options, "owner_usage", lambda *a, **k: {"usage_id": "u"})


def test_no_nested_acquire_in_read_field(pool, monkeypatch):
    from services.api import _approval_actor_ready as ready

    pool.size, pool._free = 1, threading.Semaphore(1)  # one connection: a nested acquire starves
    nested: list[Any] = []
    _patch_read_door(monkeypatch, nested)
    d = ready._Decision(store=_Store(), appr={"step_id": "s"}, run={"run_id": "r"},
                        definition={}, token=None, sub="u", answers={})
    got = asyncio.run(ready._read_field(d, "w", "tool", {"a": "b"}, "f"))
    assert got == "v"
    assert pool.enters == 1 and pool.fallbacks == 0  # ONE getconn for the whole read
    assert [isinstance(t, FakeConn) for t in nested] == [True]  # worker read on the held conn


def test_no_nested_acquire_in_ticket_read(pool, monkeypatch):
    from services.runtime import approval_ticket_read as atr

    pool.size, pool._free = 1, threading.Semaphore(1)
    nested: list[Any] = []
    _patch_read_door(monkeypatch, nested)
    monkeypatch.setattr(atr, "_gated_servers", lambda definition, step: ["wsrv"])
    read = atr.build_reader(_Store(), {"tenant_id": "t", "workflow_id": "wf"}, "r", "s", {})
    out = asyncio.run(read("K-1"))
    assert out["key"] == "K"
    assert pool.enters == 1 and pool.fallbacks == 0
    assert [isinstance(t, FakeConn) for t in nested] == [True]


def _async_defs_with_sync_acquire(path: Path) -> list[int]:
    """Line numbers of ``with <x>._conn():`` / ``with pooled_connection(..)`` inside an
    ``async def`` (a sync pool acquire ON the event loop)."""
    bad: list[int] = []
    for fn in ast.walk(ast.parse(path.read_text("utf-8"))):
        if not isinstance(fn, ast.AsyncFunctionDef):
            continue
        for node in ast.walk(fn):
            if not isinstance(node, ast.With):
                continue
            for item in node.items:
                call = item.context_expr
                name = getattr(call.func, "attr", getattr(call.func, "id", "")) \
                    if isinstance(call, ast.Call) else ""
                if name in ("_conn", "pooled_connection"):
                    bad.append(node.lineno)
    return bad


@pytest.mark.parametrize("rel", [
    "api/_approval_options.py", "api/_approval_actor_ready.py", "api/_run_form_options.py",
    "runtime/approval_ticket_read.py"])
def test_no_sync_store_acquire_in_async_defs(rel):
    path = Path(__file__).resolve().parents[1] / rel
    assert _async_defs_with_sync_acquire(path) == []


# ── (e) approvals read/decide path: sync DB off the loop, same results ───────

def test_approvals_routes_run_their_sync_db_off_the_loop(monkeypatch):
    from services.api import _approval_actor_ready as ready
    from services.api import _approval_list as al
    from services.api import _approval_options as ao
    from services.api import _approval_visibility as vis
    from services.api import authz_evaluator, routes_approvals as ra

    loop_thread: list[int] = []
    ran_on: dict[str, int] = {}

    def spy(name: str, ret: Any = None):
        def _fn(*a: Any, **k: Any) -> Any:
            ran_on[name] = threading.get_ident()
            return ret(*a) if callable(ret) else ret
        return _fn

    rows = [{"approval_id": "a1", "status": "pending"}]
    store = SimpleNamespace(
        decide_approval=spy("decide", {"terminal": False, "approvals": 1, "required": 2}))
    monkeypatch.setattr(ra, "_get_store", lambda: store)
    monkeypatch.setattr(ra, "_visible_rows", spy("visible", rows))
    monkeypatch.setattr(ra, "_decidable", spy("decidable", {"approval_id": "a1", "run_id": "r"}))
    monkeypatch.setattr(ra, "_assert_required_filled", spy("required"))
    monkeypatch.setattr(ra, "refuse_if_run_ended", spy("ended"))
    monkeypatch.setattr(vis, "with_scan_labels", spy("scan", lambda s, p, r: r))
    monkeypatch.setattr(ao, "with_editable_inputs", spy("editable", lambda s, r: r))
    monkeypatch.setattr(ready, "with_actor_readiness", spy("readiness", lambda s, r: r))
    monkeypatch.setattr("services.runtime.approval_step_policy.audit_self_decided", spy("audit"))
    monkeypatch.setattr(authz_evaluator, "authorize",
                        lambda *a, **k: SimpleNamespace(allow=False))  # skip the label lookups

    async def refuse_ok(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(ra, "refuse_if_actor_not_ready", refuse_ok)
    # ``decide`` lazy-imports the signal helper from app (which boots the store); not under test
    app_stub = types.ModuleType("services.api.app")
    app_stub._deliver_approval_signal = refuse_ok
    monkeypatch.setitem(sys.modules, "services.api.app", app_stub)

    async def choices(*a: Any, **k: Any) -> dict:
        return {"items": [], "has_more": False, "reason": None}

    monkeypatch.setattr(ao, "choices", choices)
    principal = SimpleNamespace(username="u", is_admin=True)

    async def main():
        loop_thread.append(threading.get_ident())
        listed = await ra.list_approvals(
            status=None, p=principal, priority=None, project=None, sort=None, decided_by=None,
            created_from=None, created_to=None, ticket=None, state=None, limit=None, cursor=None,
            creds=None)
        opts = await ra.options("a1", "grp", q="", limit=5, values="", p=principal, creds=None)
        body = ra.ApprovalDecision(status="approved")
        decided = await ra.decide("a1", body, p=principal, creds=None)
        return listed, opts, decided

    listed, opts, decided = asyncio.run(main())
    # the response shape is unchanged
    assert [r["approval_id"] for r in listed] == ["a1"]
    assert opts == {"items": [], "has_more": False, "reason": None}
    assert decided == {"approval_id": "a1", "status": "pending", "approvals": 1,
                       "required": 2, "escalated": False}
    for name in ("visible", "decidable", "required", "decide", "audit", "ended",
                 "scan", "editable", "readiness"):
        assert ran_on[name] != loop_thread[0], f"{name} ran on the event loop"
