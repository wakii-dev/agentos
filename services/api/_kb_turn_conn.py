"""Parking DB connection for ONE KB chat turn (TD-0315).

A KB chat turn is a long SSE stream dominated by LLM waits (guard-input, rewrite,
compose stream, output-guard). The route used to hold ONE pooled connection for the
whole turn, which coupled DB-pool occupancy to LLM latency: a dozen concurrent turns
exhausted the pool (``agentops_db_pool_acquire_timeout_total`` → direct-connect
fallback → single-event-loop starvation → ``/healthz`` timeouts, p95 blow-up).

:func:`kb_turn_connection` hands the turn a :class:`_ParkingConn` that leases a pooled
connection LAZILY and RETURNS it to the pool on every ``commit()`` / ``rollback()``.
A ``turn.conn.commit()`` placed before a model call
(``kb_answer_stages.rewrite_phase`` reads history then commits; ``_compose_once``
commits before the stream) therefore frees the slot for the whole wait, and the next
DB op transparently re-leases a fresh connection. Guard input/output hold no slot
either: ``get_guard_policy`` is cached, so an allowed verdict touches no DB and the
lazy proxy never leases during the guard model call.

Correctness: the user message is committed (and the connection parked) BEFORE any
model call, and the assistant row is committed when the turn ends. Because every
write is committed before the connection is returned, read-your-writes still holds
across re-leases (committed data is visible to any pool connection) — the turn no
longer needs to pin one physical connection.

Kept OUT of ``_kb_db`` so that module stays within its 500-LOC budget; the short KB
CRUD/admin routes keep using ``_kb_db.kb_connection`` (holding a connection for their
brief request is fine).
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

logger = logging.getLogger("agentops.api.kb_turn_conn")


class _ParkingConn:
    """A KB-turn DB handle that NEVER holds a pooled connection across a model call.

    Only ``commit`` / ``rollback`` are overridden (to park); every other connection
    member (``cursor``, ``transaction``, ``execute``, …) is delegated to the leased
    connection via ``__getattr__``, leasing one first. Driven by one turn at a time,
    sequentially, by the SSE loop (never two threads at once) — the same access
    pattern as the single connection it replaces, so it needs no internal lock.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._cm: Any | None = None
        self._conn: Any | None = None
        # Defence in depth (TD-0320): the route serialises steps, but lease/park must
        # still never interleave if a cleanup path runs on another thread.
        import threading

        self._lock = threading.RLock()

    def _ensure(self) -> Any:
        """Lease a pooled connection if dormant, else return the live one."""
        with self._lock:
            if self._conn is None:
                from services.runtime.db_pool import pooled_connection

                self._cm = pooled_connection(self._dsn)
                self._conn = self._cm.__enter__()
            return self._conn

    def _park(self, *, commit: bool) -> None:
        """Return the leased connection to the pool. ``commit=True`` drives the pooled
        context manager's clean exit (commit-on-exit); otherwise roll back first, then
        clean-exit (an empty txn ⇒ the pool's commit is a harmless no-op). The pooled
        CM's error path (which re-raises) is never driven, so parking never raises."""
        with self._lock:
            if self._cm is None:
                return
            cm, conn, self._cm, self._conn = self._cm, self._conn, None, None
        if not commit:
            try:
                conn.rollback()
            except Exception:  # noqa: BLE001 - best-effort; still return the connection
                logger.debug("kb turn conn: rollback before park failed", exc_info=True)
        try:
            cm.__exit__(None, None, None)  # commit (or no-op) + return to pool
        except Exception:  # noqa: BLE001 - returning to the pool must never raise
            logger.warning("kb turn conn: releasing to pool failed", exc_info=True)

    def commit(self) -> None:
        """Commit the open transaction AND return the connection to the pool, so a
        following model call holds no pool slot. No-op when dormant."""
        self._park(commit=True)

    def rollback(self) -> None:
        """Roll back AND return the connection to the pool. No-op when dormant."""
        self._park(commit=False)

    def __getattr__(self, name: str) -> Any:
        # Private attrs are set in __init__ / defined on the class; a leading-underscore
        # miss must NOT recurse through _ensure (which reads self._conn).
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._ensure(), name)


@contextmanager
def kb_turn_connection() -> Iterator[Any]:
    """Parking DB handle for ONE KB chat turn (the long SSE stream, TD-0315).

    Yields a :class:`_ParkingConn` that releases its pooled connection on every
    ``commit()`` and re-leases lazily, so the turn never holds a pool slot while
    waiting on the LLM. On a clean turn end the pending assistant row is committed; on
    an error the pending work is rolled back. Either way any leased connection is
    returned to the pool. The DSN is the app store's — the same pooled door as
    :func:`services.api._kb_db.kb_connection`, only with release-around-model-call."""
    from .app import get_store

    proxy = _ParkingConn(get_store().dsn)
    try:
        yield proxy
    except BaseException:
        proxy._park(commit=False)  # owner of the handle
        raise
    else:
        proxy._park(commit=True)  # persist the pending assistant row


__all__ = ["kb_turn_connection"]
