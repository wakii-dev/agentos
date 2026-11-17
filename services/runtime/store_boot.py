"""Boot-time Store construction with bounded, jittered backoff (shared helper).

P1-C consistency fix: the API hardened its boot against a TRANSIENT Postgres
unavailability window (PG OOM / restart) with a bounded-retry loop, but the
Temporal WORKER built its boot ``Store()`` (and seeded the registry) with a bare
constructor — so the SAME shared-Postgres incident that the API now rides out
would crash-loop the worker identically to the pre-fix API.

This module extracts that retry loop into ONE place so BOTH the API
(``services/api/app.py``) and the worker (``services/runtime/worker.py``) share a
single, tested implementation (DRY — no inline copy in either entrypoint).

P2-A: the backoff is JITTERED (repo convention — ``keycloak_client.py`` and
CLAUDE.md §4.1 "External API: retry with exponential backoff + jitter. KHÔNG
fixed sleep."). With up to 6 processes (api + worker replicas + their init
containers) all reconnecting the instant a recovering Postgres accepts again, a
deterministic backoff would synchronize them into a thundering herd against the
just-recovered DB. A per-attempt random jitter de-syncs the retries.
"""
from __future__ import annotations

import logging
import random
import time
from contextlib import contextmanager
from typing import Callable, Iterator

import psycopg

logger = logging.getLogger("agentos.store_boot")


def jittered_delay(delay: float) -> float:
    """The P2-A jittered sleep for one attempt: ``delay + U(0, min(1.0, delay))``.

    The bounded exponential ``delay`` still dominates the wait, but a per-attempt
    random component de-synchronizes concurrent processes (api + worker replicas +
    their init containers) so they don't stampede a just-recovered Postgres /
    Temporal in lockstep. Mirrors the repo convention (``keycloak_client.py`` &
    CLAUDE.md §4.1). Factored out so the sync (Store) and async (Temporal) boot
    backoffs share ONE jitter formula.
    """
    return delay + random.uniform(0, min(1.0, delay))


def boot_step_begin(name: str) -> float:
    """Log ``boot_step=<name> phase=start`` and return the monotonic start time.

    Issue #2230: a boot that stalls (a silent wait on a lock / the network) used to
    leave ``DB connection pool ready`` as its last line, so the stalled step had to be
    guessed. Every boot step now logs its START, so the last ``phase=start`` without a
    matching ``phase=done`` names the step that is waiting.
    """
    logger.info("boot_step=%s phase=start", name)
    return time.monotonic()


def boot_step_end(name: str, started: float, error: BaseException | None = None) -> float:
    """Log the end of a boot step with its duration (``phase=done`` / ``phase=failed``)."""
    duration = time.monotonic() - started
    if error is None:
        logger.info("boot_step=%s phase=done duration_s=%.2f", name, duration)
    else:
        logger.error("boot_step=%s phase=failed duration_s=%.2f error=%s: %s",
                     name, duration, type(error).__name__, error)
    return duration


@contextmanager
def boot_step(name: str) -> Iterator[None]:
    """Time one boot step: :func:`boot_step_begin` / :func:`boot_step_end` around the
    body. A failure is logged with its duration and RE-RAISED (never swallowed).
    Usable as ``with boot_step(...)`` and as a function decorator."""
    started = boot_step_begin(name)
    try:
        yield
    except BaseException as exc:  # logged, then re-raised unchanged
        boot_step_end(name, started, exc)
        raise
    boot_step_end(name, started)


def assert_boot_config() -> None:
    """Config guards every api/worker boot must pass BEFORE the Store connects.

    ``store_with_retry`` is the ONE boot step the api (``app.py``) and the worker
    (``worker.py``) share, so the guard lives here instead of being copied into both
    entrypoints. Prod-readiness R-2: production refuses the dev S3 fallbacks (the
    error names the key, never the value). Not retried — a config fault is not transient.
    """
    from services.api.config import settings
    from services.api.config_infra import assert_no_dev_s3_fallback, get_deploy_environment

    assert_no_dev_s3_fallback(get_deploy_environment(), endpoint=settings.s3_endpoint,
                              access_key=settings.s3_access_key,
                              secret_key=settings.s3_secret_key)


@boot_step("store.connect_migrate")
def store_with_retry(
    dsn: str | None = None,
    *,
    attempts: int = 8,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    store_factory: Callable[..., object] | None = None,
    sleep: Callable[[float], None] = time.sleep,
):
    """Build the :class:`Store` (connect + migrate) with bounded, jittered
    exponential backoff on a TRANSIENT Postgres unavailability.

    A ``psycopg.OperationalError`` (Postgres down / refusing connections during an
    OOM / restart window) makes the caller WAIT and retry instead of raising at
    import and crash-looping. Any OTHER error — a bad DSN (``RuntimeError`` from
    ``Store.__init__``), an auth failure, a real migration bug — is re-raised
    IMMEDIATELY (not a transient condition; retrying would just mask a real fault).
    The hard ``attempts`` cap still surfaces a permanently-dead database (the last
    ``OperationalError`` propagates) rather than hanging forever.

    Args:
        dsn: the Postgres URL. ``None`` lets the factory resolve it from config
            (the worker constructs ``Store()`` with no arg; the api passes the
            already-resolved DSN). Passed positionally to ``store_factory`` only
            when not ``None`` — so a no-arg ``Store()`` is preserved.
        attempts: max total tries (incl. the first). Default 8.
        base_delay: initial sleep before the 2nd try (seconds). Default 1.0.
        max_delay: ceiling for the exponential base delay (seconds). Default 30.0.
        store_factory: callable that builds the store (default :class:`Store`).
            Injectable so a unit test can supply a double without a live DB.
        sleep: sleep function (injectable for fast deterministic tests).

    Returns:
        The constructed store instance.

    Raises:
        psycopg.OperationalError: after ``attempts`` exhausted (PG never recovered).
        Exception: any non-``OperationalError`` from the factory, re-raised at once.
        RuntimeError: :func:`assert_boot_config` refused the configuration.
    """
    assert_boot_config()
    if store_factory is None:
        # Lazy import: avoids a circular import (store imports config which may
        # transitively import this) and keeps module import cheap.
        from .store import Store

        store_factory = Store

    delay = base_delay
    for attempt in range(1, attempts + 1):
        try:
            return store_factory(dsn) if dsn is not None else store_factory()
        except psycopg.OperationalError as exc:
            if attempt == attempts:
                logger.error(
                    "Postgres unreachable after %d attempts — giving up: %s",
                    attempts, exc,
                )
                raise
            # P2-A jitter (shared formula): the bounded exponential delay still
            # dominates, but a random component de-synchronizes concurrent
            # processes (no thundering herd against a recovering PG).
            jittered = jittered_delay(delay)
            logger.warning(
                "Postgres not ready (attempt %d/%d): %s — retrying in %.2fs",
                attempt, attempts, exc, jittered,
            )
            sleep(jittered)
            delay = min(max_delay, delay * 2)
    raise RuntimeError("unreachable")  # pragma: no cover
