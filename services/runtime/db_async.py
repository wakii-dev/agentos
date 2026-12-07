"""Event-loop-safe DB connections for ``async def`` code (#2711).

Harness component: **Orchestration** (durable, bounded use of the ONE shared resource).

Root cause this closes: an ``async def`` that did ``with store._conn()`` acquired the pool
connection SYNCHRONOUSLY on the event loop. When the pool was drained, the acquire blocked
the whole loop (up to ``AGENTOS_DB_POOL_TIMEOUT_S``) — and the coroutines holding the
connections run on that same loop, so they could not run on to release them: a self-lock,
then ``direct_connect`` fallbacks and a ``/health`` probe that never answered.

THE one door (``pooled_connection`` / ``store._conn()`` stay the only pool path — no second
pool, no flag):

* :func:`async_connection` — ``async with async_connection(store_or_dsn) as conn``: the acquire
  AND the release (commit/rollback + the pool's reset) run in a worker thread
  (``asyncio.to_thread``), so the loop never waits for the pool. Cancellation-safe: a task
  cancelled mid-acquire still gives its connection back; the release is shielded.
* :func:`options_connection` — the same, behind ONE process-wide limit on how many MCP
  "choices" loads may hold a connection at once (:data:`OPTIONS_POOL_SHARE` of the pool), so a
  burst of pickers cannot take the whole pool however slow the system of record is.
* :func:`open_timed` — the pool acquire ``db_pool.pooled_connection`` uses; it only adds a
  histogram of the time a pool acquire took ON the loop thread (should stay ~0: a non-zero
  tail names a remaining sync caller).

Out of scope here: the ~190 sync-DB ``async def`` routes outside the approvals path and the
worker side (see ``docs/_handoff/2711-design.md`` §5).

Threads: the ACQUIRE runs on the loop's default executor and may wait there up to
``AGENTOS_DB_POOL_TIMEOUT_S``. Every RELEASE / give-back runs on its OWN small executor
(:data:`_RELEASE_EXECUTOR`), never the default one: with the pool drained every default thread
can sit in an acquire, and a release queued behind them would wait for the very timeout it is
meant to prevent (self-lock in the thread pool).
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

logger = logging.getLogger("agentos.runtime.db_async")

#: Share of the pool (``get_db_pool_max_size``) that MCP choices loads (approval pickers, run
#: form, ticket read) may hold at once. One half: the other half stays for everything else
#: the api does (list/decide queries, chat, KB) so a picker burst cannot starve them.
OPTIONS_POOL_SHARE = 0.5

#: Threads of the dedicated release executor. A release is a commit/rollback + a pool return
#: (milliseconds) and never waits on anything but the DB socket, so a handful serves the whole
#: pool; it only has to be > 0 and independent of the acquire threads.
RELEASE_WORKERS = 8
RELEASE_THREAD_PREFIX = "db-async-release"
_RELEASE_EXECUTOR = ThreadPoolExecutor(
    max_workers=RELEASE_WORKERS, thread_name_prefix=RELEASE_THREAD_PREFIX)

try:
    from prometheus_client import Histogram as _Histogram

    _LOOP_ACQUIRE_SECONDS = _Histogram(
        "agentos_db_pool_loop_acquire_seconds",
        "Time a pool acquire took while running ON an event-loop thread (loop blocked for "
        "this long; ~0 once every async caller goes through db_async)",
        ["outcome"],  # ok | error
        buckets=(0.001, 0.005, 0.025, 0.1, 0.25, 1.0, 2.5, 5.0, 10.0),
    )
except Exception:  # noqa: BLE001 - prometheus_client unavailable: metrics are no-ops
    _LOOP_ACQUIRE_SECONDS = None  # type: ignore[assignment]


def _on_loop_thread() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _observe(outcome: str, seconds: float) -> None:
    if _LOOP_ACQUIRE_SECONDS is not None:
        try:
            _LOOP_ACQUIRE_SECONDS.labels(outcome).observe(seconds)
        except Exception:  # noqa: BLE001 - a metric must never break DB access
            pass


def open_timed(pool: Any) -> tuple[Any, Any]:
    """``(cm, conn)``: ``pool.connection()`` entered. Behaves exactly like the two plain
    calls; additionally records the wait when this runs on an event-loop thread."""
    cm = pool.connection()  # context manager that commits/rollbacks on exit
    if not _on_loop_thread():
        return cm, cm.__enter__()
    started, outcome = time.perf_counter(), "ok"
    try:
        return cm, cm.__enter__()
    except BaseException:
        outcome = "error"
        raise
    finally:
        _observe(outcome, time.perf_counter() - started)


def _open(target: Any) -> Any:
    """The connection context manager of ``target``: a DSN string (the canonical
    ``pooled_connection``) or a store (its own ``_conn()``)."""
    if isinstance(target, str):
        from .db_pool import pooled_connection

        return pooled_connection(target)
    return target._conn()  # noqa: SLF001 - runtime store boundary


def _exit(cm: Any, exc: BaseException | None) -> None:
    if exc is None:
        cm.__exit__(None, None, None)
    else:
        cm.__exit__(type(exc), exc, exc.__traceback__)


def _exit_quiet(cm: Any, exc: BaseException) -> None:
    try:
        _exit(cm, exc)
    except Exception:  # noqa: BLE001 - nobody is waiting on this teardown
        logger.warning("db_async: connection teardown after a cancelled acquire failed")


class _Acquire:
    """Hand-off between the acquiring worker thread and a caller that may be cancelled:
    exactly ONE of them returns a connection nobody will use (decided under ``lock``)."""

    def __init__(self, cm: Any) -> None:
        self.cm = cm
        self.lock = threading.Lock()
        self.abandoned = False  # the caller was cancelled
        self.entered = False  # the acquire completed in the worker thread

    def enter(self) -> Any:
        conn = self.cm.__enter__()
        with self.lock:
            self.entered = True
            give_back = self.abandoned
        if give_back:  # the caller is gone: return it from this (already off-loop) thread
            _exit_quiet(self.cm, asyncio.CancelledError())
            return None
        return conn

    def abandon(self) -> None:
        """Caller cancelled. If the acquire already completed nobody else will return the
        connection: do it on the release executor. No event loop involved, so this also holds
        when the loop is closing or closed."""
        with self.lock:
            self.abandoned = True
            give_back = self.entered
        if give_back:
            _RELEASE_EXECUTOR.submit(_exit_quiet, self.cm, asyncio.CancelledError())


async def _acquire(cm: Any) -> Any:
    state = _Acquire(cm)
    task = asyncio.ensure_future(asyncio.to_thread(state.enter))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        task.add_done_callback(lambda t: t.cancelled() or t.exception())  # mark retrieved
        state.abandon()
        raise


async def _release(cm: Any, exc: BaseException | None) -> None:
    """Hand the connection back in a thread of the dedicated release executor (never behind a
    waiting acquire). Shielded: a cancelled caller must not leave the connection checked out.
    On the error path a failing teardown never masks ``exc``."""
    task = asyncio.get_running_loop().run_in_executor(_RELEASE_EXECUTOR, _exit, cm, exc)
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        task.add_done_callback(lambda t: t.cancelled() or t.exception())  # mark retrieved
        raise
    except Exception:  # guardrail-ignore: clean exit re-raises; on the error path the ORIGINAL error must win
        if exc is None:
            raise  # clean exit: a failed commit/return is the caller's to see (as sync)
        logger.warning("db_async: connection teardown failed after %s", type(exc).__name__)


@asynccontextmanager
async def async_connection(target: Any) -> AsyncIterator[Any]:
    """``async with async_connection(store_or_dsn) as conn``: same contract as
    ``with store._conn() as conn`` (commit on clean exit, rollback on error, always returned)
    but the acquire and the release run off the loop. Use ``conn`` itself as before; do not
    keep it past the block."""
    cm = _open(target)
    conn = await _acquire(cm)
    try:
        yield conn
    except BaseException as exc:
        await _release(cm, exc)
        raise
    await _release(cm, None)


_slots_lock = threading.Lock()
_slots: tuple[Any, asyncio.Semaphore] | None = None  # (loop, semaphore) of the running loop


def options_concurrency() -> int:
    """How many choices loads may hold a connection at once: :data:`OPTIONS_POOL_SHARE` of
    the configured pool size (read from the existing pool config), at least one."""
    from services.api.config import get_db_pool_max_size

    return max(1, int(get_db_pool_max_size() * OPTIONS_POOL_SHARE))


def _options_slots() -> asyncio.Semaphore:
    """The ONE limiter of this process (one per event loop: an ``asyncio.Semaphore`` belongs
    to the loop that contends on it; production has a single loop)."""
    global _slots
    loop = asyncio.get_running_loop()
    with _slots_lock:
        if _slots is None or _slots[0] is not loop:
            _slots = (loop, asyncio.Semaphore(options_concurrency()))
        return _slots[1]


@asynccontextmanager
async def options_connection(target: Any) -> AsyncIterator[Any]:
    """:func:`async_connection` behind the shared MCP-choices limit. The slot is taken BEFORE
    the connection, so a queued load holds nothing while it waits."""
    async with _options_slots():
        async with async_connection(target) as conn:
            yield conn


__all__ = ["OPTIONS_POOL_SHARE", "async_connection", "open_timed", "options_concurrency",
           "options_connection"]
