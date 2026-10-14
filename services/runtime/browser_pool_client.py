"""Browser-server pool client (spec browser-record-multiuser-isolation, T-4).

When recording isolation is enabled, record/replay browsers run on the Playwright
``run-server`` pool (a scalable Deployment behind a Service, T-3) instead of being
launched IN the API event loop. The API ``chromium.connect()``s to the pool and runs
each session in an ISOLATED browser context there — so N users record concurrently
without the in-process single-event-loop contention that forced the global cap of 1.

This module is the single door to that decision. ``pool_endpoint()`` returns the
pool ws endpoint ONLY when the feature is enabled AND configured; otherwise ``None``
→ the caller falls back to the legacy in-process ``chromium.launch()`` path
(fail-safe: any config-read error → None → in-process, never a hard failure).

Reliability (post-functional-hardening #3). Two pool failure modes are addressed
WITHOUT changing the one-door API:

* **Wedged connect (symptom a).** ``playwright run-server`` accepts the TCP/WS
  upgrade in ~60ms but then launches a fresh Chromium per connection; if that
  server-side launch hangs (zombie-degraded pool, exhausted ``/dev/shm``, or
  max-clients saturation) the client ``connect()`` future never resolves. The
  timeout is now CONFIGURABLE (``settings.browser_pool_connect_timeout_ms``) so a
  wedge surfaces in N seconds instead of a hard-coded 30s stall, and ``health_check``
  actively probes the launch path (the k8s tcpSocket probe cannot — TCP accepts even
  when the handshake is hung). The connect outcome is logged + metered, never
  swallowed; the in-process fallback stays as a LAST RESORT with a loud warning
  (it launches a ~1.3GB browser in-pod and OOM-kills a low-RAM worker).
* **Zombie chromium (symptom b).** Fixed at the image/pod layer (tini as PID1 reaps
  the ``[chrome-headless] <defunct>`` orphans run-server leaves) — see
  infra/docker/worker.Dockerfile + infra/helm/agentops-worker browser-deployment.
"""
from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from playwright.async_api import Browser, Playwright

logger = logging.getLogger(__name__)

# Fail-safe defaults used when settings cannot be read. The live values come from
# ``settings.browser_pool_connect_timeout_ms`` / ``browser_pool_health_timeout_ms``
# (env AGENTOPS_BROWSER_POOL_CONNECT_TIMEOUT_MS / _HEALTH_TIMEOUT_MS) — kept in
# services/api/config.py so there is no scattered env access (code-health guardrail).
DEFAULT_CONNECT_TIMEOUT_MS = 30_000
DEFAULT_HEALTH_TIMEOUT_MS = 10_000

# Back-compat: this module-level constant WAS the only connect knob before it became
# configurable. Kept as the documented fail-safe default so any importer still works;
# the live timeout is read per-call via ``connect_timeout_ms()``.
CONNECT_TIMEOUT_MS = DEFAULT_CONNECT_TIMEOUT_MS


def _setting_positive_int(name: str, default: int) -> int:
    """Read a positive int setting, fail-safe to ``default`` (config read must never
    crash a recording start; a non-positive override is treated as unset)."""
    try:
        from services.api.config import settings

        val = int(getattr(settings, name, default) or default)
        return val if val > 0 else default
    except Exception:  # noqa: BLE001 - never let a config glitch break the connect
        return default


def connect_timeout_ms() -> int:
    """Configured pool ``connect()`` timeout in ms (fail-safe to the default)."""
    return _setting_positive_int("browser_pool_connect_timeout_ms", DEFAULT_CONNECT_TIMEOUT_MS)


def health_timeout_ms() -> int:
    """Configured pool health-probe timeout in ms (fail-safe to the default)."""
    return _setting_positive_int("browser_pool_health_timeout_ms", DEFAULT_HEALTH_TIMEOUT_MS)


class BrowserPoolConfigError(RuntimeError):
    """Recording isolation is ENABLED but no browser-pool ws endpoint is configured.

    TD-0051: ``recording_isolation_enabled=true`` + ``browser_pool_ws_endpoint==''``
    is dangerous CONFIG DRIFT (a half-applied deploy), NOT the isolation-OFF design
    intent. ``pool_endpoint()`` fails FAST with this instead of silently returning
    ``None`` — a silent ``None`` would ride the LAST-RESORT in-process launch path
    (a ~1.3GB Chromium in-pod, OOM risk on a 2Gi worker) and MASK the
    misconfiguration behind an apparently-working recording."""


def pool_endpoint() -> str | None:
    """The pool ws endpoint when isolation is ON + a pool URL is configured, else
    ``None`` (caller launches in-process).

    Three DISTINCT outcomes — no longer conflating design-intent with drift (TD-0051):

      * isolation OFF                 → ``None`` (intended in-process; design intent).
      * isolation ON  + endpoint set  → the endpoint (pooled).
      * isolation ON  + endpoint ''   → raise :class:`BrowserPoolConfigError`
        (config drift — fail-fast, never a silent in-process degrade).

    A genuine config-READ failure still fail-safes to ``None`` (in-process): a
    transient settings-import glitch must not crash a recording start. Only the
    unambiguous DRIFT (isolation ON, endpoint empty) fails loud — the raise is
    OUTSIDE the read guard so it is never swallowed back into ``None``."""
    try:
        from services.api.config import settings

        isolation_on = bool(getattr(settings, "recording_isolation_enabled", False))
        endpoint = (getattr(settings, "browser_pool_ws_endpoint", "") or "").strip()
    except Exception:  # noqa: BLE001 - a config-read glitch must never crash a start
        logger.warning("browser pool endpoint resolve failed — using in-process launch", exc_info=True)
        return None
    if not isolation_on:
        return None  # design intent: isolation OFF → in-process (not drift)
    if not endpoint:  # TD-0051: isolation ON + endpoint EMPTY = drift → fail-fast
        raise BrowserPoolConfigError(
            "recording_isolation_enabled=true but browser_pool_ws_endpoint is empty "
            "(AGENTOPS_BROWSER_POOL_WS_ENDPOINT unset). Refusing to silently launch an "
            "in-process ~1.3GB Chromium (OOM risk) under an isolation-ON config. Set "
            "the pool endpoint, or disable recording isolation."
        )
    return endpoint


def is_pooled() -> bool:
    """``True`` when recording isolation is ON *and* a pool endpoint is configured.

    The single source of truth for the "are we running on the multi-pod pool?" question —
    admission-control and registry/heartbeat call sites read this instead of inlining
    ``pool_endpoint() is not None`` (one door, no drift)."""
    return pool_endpoint() is not None


def _looks_like_timeout(exc: BaseException) -> bool:
    """``True`` when an exception looks like a connect timeout. Playwright raises a
    ``TimeoutError`` subclass; match defensively by type-name/message so we do not
    hard-import playwright just to classify (and so asyncio.TimeoutError matches too)."""
    name = type(exc).__name__.lower()
    return "timeout" in name or "timeout" in str(exc).lower()


def _record_connect(status: str, started: float) -> None:
    """Best-effort metric: pool connect outcome (ok|timeout|error) + latency. Reuses
    the shared external-call metrics (observability guardrail: every external call has
    a status counter + latency). Never raises — metrics must not break a connect."""
    try:
        from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY

        EXTERNAL_CALLS.labels(service="browser_pool", operation="connect", status=status).inc()
        EXTERNAL_LATENCY.labels(service="browser_pool", operation="connect").observe(
            max(0.0, time.monotonic() - started)
        )
    except Exception:  # pragma: no cover - metrics are advisory, never load-bearing
        pass


def _record_fallback(reason: str) -> None:
    """Best-effort metric: an in-process Chromium fallback happened (alert signal)."""
    try:
        from services.infra.metrics import BROWSER_POOL_FALLBACK

        BROWSER_POOL_FALLBACK.labels(reason=reason).inc()
    except Exception:  # pragma: no cover
        pass


async def connect(playwright):
    """Connect to the pool and return a Browser, or ``None`` if pooling is OFF/unset.

    Raises on a real connect failure (pool down / wedged handshake) so the caller can
    decide whether to fall back to in-process — we do NOT swallow it here, because a
    silent fallback to launching Chromium in the API event loop would re-introduce the
    very contention this feature removes; the caller logs + falls back explicitly.

    The timeout is configurable (``settings.browser_pool_connect_timeout_ms``) so a
    wedged pool (TCP accepts but the browser-launch handshake hangs) surfaces in N
    seconds instead of a hard-coded 30s stall. The outcome (ok|timeout|error) is
    logged + metered."""
    endpoint = pool_endpoint()
    if not endpoint:
        return None
    timeout = connect_timeout_ms()
    started = time.monotonic()
    logger.info("connecting to browser pool %s (timeout=%dms)", endpoint, timeout)
    try:
        browser = await playwright.chromium.connect(endpoint, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - classify + surface, then re-raise
        status = "timeout" if _looks_like_timeout(exc) else "error"
        _record_connect(status, started)
        logger.warning(
            "browser pool connect %s after %dms (endpoint=%s): %s",
            status, timeout, endpoint, exc,
        )
        raise
    _record_connect("ok", started)
    logger.info("browser pool connected (endpoint=%s) in %.2fs", endpoint, time.monotonic() - started)
    return browser


async def health_check(playwright, *, timeout_ms: int | None = None) -> bool:
    """Active readiness probe: connect to the pool with a SHORT timeout and close.

    Returns ``True`` iff the pool accepted the connection AND handed back a Browser
    within the (short) health timeout. This is the wedge detector the bare k8s
    ``tcpSocket`` probe cannot be — TCP accepts in ~60ms even when the server-side
    browser-launch handshake is hung, so tcpSocket reports a wedged pool as healthy.
    This probe exercises the real launch path.

    Never raises: returns ``False`` (logged) when pooling is OFF or the pool is
    unreachable/wedged. Suitable for an ops/monitoring endpoint or a periodic task."""
    endpoint = pool_endpoint()
    if not endpoint:
        return False
    timeout = timeout_ms if (timeout_ms and timeout_ms > 0) else health_timeout_ms()
    started = time.monotonic()
    try:
        browser = await playwright.chromium.connect(endpoint, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - a probe never raises; it reports
        status = "timeout" if _looks_like_timeout(exc) else "error"
        _record_connect(status, started)
        logger.warning(
            "browser pool health-check %s after %dms (endpoint=%s): %s",
            status, timeout, endpoint, exc,
        )
        return False
    _record_connect("ok", started)
    try:
        await browser.close()
    except Exception:  # noqa: BLE001 - close is best-effort; connect already proved health
        logger.debug("health-check browser close failed (endpoint=%s)", endpoint, exc_info=True)
    return True


async def health_check_standalone(*, timeout_ms: int | None = None) -> bool:
    """``health_check`` that manages its OWN Playwright lifecycle, for a caller that
    does not already hold a Playwright handle (ops/monitoring endpoint, periodic task).

    Returns ``False`` (never raises) when pooling is OFF or Playwright is unavailable."""
    if not is_pooled():
        return False
    try:
        from playwright.async_api import async_playwright
    except Exception:  # pragma: no cover - playwright is always present in the worker image
        logger.warning("playwright unavailable — cannot health-check the browser pool")
        return False
    async with async_playwright() as pw:
        return await health_check(pw, timeout_ms=timeout_ms)


async def acquire_browser(
    playwright: "Playwright",
    *,
    launch_args: "list[str] | None" = None,
    proxy: "dict | None" = None,
) -> "tuple[Browser, bool]":
    """The ONE door for browser acquisition — shared by the live-record path
    (``BrowserSession.start``) and the test-run / library-replay path (``_run_replay_job``).

    Connect to the run-server pool when isolation is ON; on a pool connect failure OR when
    pooling is OFF, fall back to an in-process ``chromium.launch()`` (the flag-OFF behaviour).
    Returns ``(browser, pooled)``. A pool hiccup degrades to in-process, never a hard failure —
    so neither caller re-implements the connect+fallback dance (it drifted before; one copy now).

    The fallback is a LAST RESORT, not steady state: an in-process launch starts a
    ~1.3GB Chromium in THIS pod and OOM-kills a low-RAM (2Gi) worker. When pooling is
    configured but connect fails we log LOUDLY (ERROR) + meter the fallback so a wedged
    pool is alertable, rather than silently riding the OOM-risk path.
    """
    endpoint = pool_endpoint()
    pooled_browser = None
    try:
        pooled_browser = await connect(playwright)
    except Exception as exc:  # noqa: BLE001 - degrade to in-process, never hard-fail
        # connect() returns None only when pooling is OFF (endpoint unset); when an
        # endpoint IS configured it returns a browser or raises. So reaching here with
        # an exception means the pool was configured but unreachable/wedged → LOUD.
        _record_fallback("connect_failed")
        logger.error(
            "browser pool connect FAILED (endpoint=%s): %s — FALLING BACK to in-process "
            "Chromium launch. This launches a ~1.3GB browser in THIS pod and can OOM a "
            "2Gi worker; it is a LAST-RESORT degrade, NOT steady state. Investigate the "
            "pool pod (zombie/defunct chromium? wedged run-server? /dev/shm exhausted? "
            "max-clients saturated?) and AGENTOPS_BROWSER_POOL_WS_ENDPOINT.",
            endpoint, exc,
        )
    if pooled_browser is not None:
        return pooled_browser, True
    browser = await playwright.chromium.launch(
        headless=True, args=launch_args or [], proxy=proxy,
    )
    return browser, False
