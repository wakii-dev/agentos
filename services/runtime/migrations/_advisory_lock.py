"""Release of the boot-migration SESSION advisory lock (#2625).

A session advisory lock survives ``rollback()`` and a return to the connection pool; it is
freed only by ``pg_advisory_unlock`` or by closing the session. After a failed DDL the
transaction is aborted, so a bare ``pg_advisory_unlock`` raises ``InFailedSqlTransaction``;
swallowing that left the lock on an idle pooled backend, and every later migrate
(``migrate-db`` init container) polled 120s, crashed and restarted while the old pod kept
the rollout from finishing. The rule here: never hand the connection back still holding it.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def release_session_lock(conn, key: int, *, failed: bool = False) -> None:
    """Unlock ``key``, CHECK the result, then ``commit()``. On any failure to unlock, close
    the connection (which drops the lock) and log ERROR naming the key. Never raises, so the
    migration's own exception keeps propagating from the caller's ``finally``.

    ``failed`` is decided by the caller's except path: only then is the transaction rolled
    back first (an aborted one rejects every statement, unlock included, and its pending
    work must not persist). A successful apply keeps the old order, unlock then commit: that
    commit also makes durable the pending writes ``_apply_all`` leaves uncommitted.

    A close after a SUCCESSFUL apply can surface in the caller as ``OperationalError`` (the
    pool's ``commit()`` on the closed connection). That is fail-loud by design: a lock that
    cannot be released must not pass as a clean migrate."""
    if failed:
        try:
            conn.rollback()
        except Exception as exc:  # noqa: BLE001 - a broken connection is closed below
            logger.warning("migration advisory lock %#x: rollback before unlock failed (%s)",
                           key, exc)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s) AS released", (key,))
            row = cur.fetchone()
        conn.commit()
        if bool(row["released"] if isinstance(row, dict) else row[0]):
            return
        reason = "pg_advisory_unlock returned false"
    except Exception as exc:  # noqa: BLE001 - any unlock failure ends in closing the session
        reason = f"{type(exc).__name__}: {exc}"
    logger.error("migration advisory lock %#x NOT released (%s) — closing the connection "
                 "so the session drops it", key, reason)
    try:
        conn.close()
    except Exception as exc:  # noqa: BLE001 - nothing left to try; the server reaps the session
        logger.error("migration advisory lock %#x: closing the connection failed (%s)", key, exc)
