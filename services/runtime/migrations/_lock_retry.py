"""Bounded DDL lock waits for ``migrations.apply``: short ``lock_timeout`` + whole-sweep retry (#2666).

THE PROBLEM
===========
Idempotent DDL (``CREATE INDEX IF NOT EXISTS``, ``ALTER … DROP DEFAULT``) takes a strong
table lock even when it changes nothing (see ``_apply_guard``). A queued ``ACCESS EXCLUSIVE``
request blocks EVERY later reader/writer of that table behind it, so with ``lock_timeout =
60s`` one migration waiting on two ``idle in transaction`` worker sessions parked the whole
api pool's ``INSERT INTO run_steps / tool_invocations`` for 60s → pool exhausted → liveness
killed the pod (dev EKS, 2026-12-02).

THE RULE
========
* ``lock_timeout`` is SHORT (:data:`LOCK_TIMEOUT_SECONDS`): a DDL never keeps the queue
  parked longer than that, so the traffic behind it drains between attempts.
* A lock timeout (``psycopg.errors.LockNotAvailable``, SQLSTATE 55P03) rolls the sweep back
  and runs the WHOLE ``_apply_all`` again after an exponential, jittered backoff. That is
  safe: every step is idempotent and the session advisory lock (held by the caller) keeps
  other migrators out. The total is bounded by ``budget_seconds`` (``apply``'s
  ``lock_wait_seconds``: the operator's one "how long may a migration be blocked" knob);
  when it runs out the error is RAISED, naming how to find the blocker — never swallowed.
* Any OTHER error propagates at once, untouched, without a retry.
* ``lock_timeout`` is a SESSION setting and the pool does not reset it, so it is restored
  to the session default before the connection goes back (else every later borrower would
  inherit a 3s row-lock timeout). The RESET is committed on its own, on success and failure,
  because a RESET left in an open transaction is undone by a later rollback (e.g. a failed
  ``assert_required_schema``) while the committed SET stays.
* ONE wrapper (:func:`run_with_lock_retry`) serves every boot DDL path: ``migrations.apply``
  and the phase-4b/4c helpers (migrate Job, API lifespan ``ensure_phase4*``, CLIs).
"""
from __future__ import annotations

import logging
import random
import time
from typing import Callable

from psycopg.errors import LockNotAvailable

logger = logging.getLogger(__name__)

# Per-statement ceiling on a DDL's lock wait. 3s mirrors ``ai/kb_answer_store.py`` (the same
# "stuck DDL must never hold up traffic" bound); short enough that the queue parked behind a
# waiting ACCESS EXCLUSIVE drains within a request's patience, long enough to win an ordinary
# short transaction without a retry.
LOCK_TIMEOUT_SECONDS = 3
DEFAULT_BUDGET_SECONDS = 120   # = ``migrations.apply``'s default ``lock_wait_seconds``
_BACKOFF_BASE_S = 0.5   # first retry waits 0.25-0.5s ("equal jitter"), then doubles per attempt
_BACKOFF_CAP_S = 8.0    # ceiling of the doubling: waits stay a fraction of a typical budget

_BLOCKER_HINT = (
    "Inspect: SELECT pid, state, wait_event_type, xact_start, left(query, 120) AS q, "
    "pg_blocking_pids(pid) AS blocked_by FROM pg_stat_activity "
    "WHERE cardinality(pg_blocking_pids(pid)) > 0; the blocker is usually an 'idle in "
    "transaction' session — end it with pg_terminate_backend(<blocker pid>)."
)


def _sleep(seconds: float) -> None:   # module-level so tests can drop the real wait
    time.sleep(seconds)


def _backoff(attempt: int) -> float:
    """Exponential backoff with equal jitter: half fixed, half random, so replicas that
    were blocked together do not retry in lockstep."""
    ceiling = min(_BACKOFF_CAP_S, _BACKOFF_BASE_S * 2 ** (attempt - 1))
    return ceiling / 2 + random.random() * ceiling / 2


def _blocked_where(exc: BaseException) -> str:
    """Best-effort 'which step was blocked': the table the server named (if any) and the
    deepest migration frame on the traceback. Empty when neither is known."""
    parts: list[str] = []
    table = getattr(getattr(exc, "diag", None), "table_name", None)
    if table:
        parts.append(f"table {table}")
    frame = None
    tb = exc.__traceback__
    while tb is not None:
        mod = tb.tb_frame.f_globals.get("__name__", "")
        if mod.startswith("services.runtime.migrations") and mod != __name__:
            frame = f"{mod}.{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}"
        tb = tb.tb_next
    if frame:
        parts.append(f"in {frame}")
    return " ".join(parts)


def _restore_lock_timeout(conn, *, aborted: bool) -> None:
    """``RESET lock_timeout`` + its OWN commit, so a pooled connection never carries the
    migration's value, on success AND failure. ``SET``/``RESET`` are transactional: a RESET left
    in an open transaction is lost by any later rollback while the earlier SET (committed) stays,
    so the connection would return to the pool with the short timeout. After a failure the
    aborted transaction is rolled back first. Never raises (the caller sees the migration's own
    outcome); a connection too broken to reset is closed by the lock release."""
    try:
        if aborted:
            conn.rollback()
        with conn.cursor() as cur:
            cur.execute("RESET lock_timeout")
        conn.commit()
    except Exception as exc:  # noqa: BLE001 - best-effort; the migration's outcome wins
        logger.warning("migration: RESET lock_timeout failed (%s: %s)", type(exc).__name__, exc)


def run_with_lock_retry(
    conn, apply_all: Callable[[], None], *, budget_seconds: int = DEFAULT_BUDGET_SECONDS,
) -> None:
    """THE one wrapper for boot DDL (``migrations.apply``, ``migrations_phase4b/4c``): run
    ``apply_all`` under a short ``lock_timeout``, re-running it whole on a lock timeout until
    ``budget_seconds`` is spent (then raise ``RuntimeError`` from the last one). Always ends
    with ``RESET lock_timeout`` committed on its own; a success also commits ``apply_all``'s
    pending writes (same commit)."""
    with conn.cursor() as cur:
        cur.execute(f"SET lock_timeout = '{LOCK_TIMEOUT_SECONDS}s'")
    conn.commit()
    started = time.monotonic()
    deadline = started + max(1, budget_seconds)
    attempt = 0
    ok = False
    try:
        while True:
            attempt += 1
            try:
                apply_all()
                ok = True
                return
            except LockNotAvailable as exc:
                conn.rollback()   # the sweep is idempotent; drop the aborted transaction
                delay = _backoff(attempt)
                where = _blocked_where(exc)
                if deadline - time.monotonic() <= delay:
                    raise RuntimeError(
                        f"migration DDL blocked by a lock: {attempt} attempt(s) over "
                        f"{time.monotonic() - started:.0f}s (lock_timeout "
                        f"{LOCK_TIMEOUT_SECONDS}s each, budget {budget_seconds}s)"
                        f"{' — ' + where if where else ''}. {_BLOCKER_HINT}"
                    ) from exc
                logger.warning(
                    "migration DDL blocked by a lock (attempt %d, lock_timeout %ss)%s — "
                    "retrying the whole sweep in %.1fs", attempt, LOCK_TIMEOUT_SECONDS,
                    f" at {where}" if where else "", delay)
                _sleep(delay)
    finally:
        _restore_lock_timeout(conn, aborted=not ok)
