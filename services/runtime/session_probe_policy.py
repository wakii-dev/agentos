"""The ONE numeric session-probe timing policy + its monotonic budget.

Harness component: **Validation** (deterministic timing is what makes a
non-deterministic browser observation trustworthy). Every number the probe obeys lives
here — in code, as a single source of truth. There is deliberately **no environment
read**: a per-pod override would make the verdict environment-dependent, and the whole
point of the policy is that the same portal behaviour yields the same verdict
everywhere.

Policy (all values in milliseconds, all measured on a MONOTONIC clock):

===========================  =======  =====================================================
constant                     value    meaning
===========================  =======  =====================================================
``POOL_ACQUIRE_TIMEOUT_MS``   3 000   max wait to acquire a browser from the pool
``NAVIGATION_TIMEOUT_MS``    10 000   max wait for ``goto(wait_until="domcontentloaded")``
``SETTLE_MIN_MS``             3 000   settle floor: no browser-derived verdict before it
``SETTLE_POLL_MS``              250   sample cadence, from t=0
``SETTLE_CAP_MS``            10 000   last (final) sample; unresolved ⇒ unknown/cap
``PROBE_OUTER_TIMEOUT_MS``   25 000   all-inclusive deadline for ONE session probe
===========================  =======  =====================================================

Two rules bind them together:

1. **The outer budget starts BEFORE pool/context creation** and covers acquisition,
   navigation, the whole settle loop, the final sample and cleanup. Every await is
   bounded by ``min(phase_limit, remaining_outer)`` (:meth:`ProbeBudget.phase_ms`), so
   no phase can borrow time it does not have and the probe can never exceed 25 s.
2. **Settle time starts when ``domcontentloaded`` returns**, not when the probe began —
   pool/navigation slowness must not eat the settle floor that protects live SPAs.

``SETTLE_MIN_MS`` exists because an SPA whose seed target IS a login page legitimately
paints a login shell for a few hundred milliseconds while client-side JS decides
whether to SSO-redirect, and an OIDC code exchange (report.frt.vn) takes ~3 s to settle
on an app URL. Concluding before the floor flipped live sessions to ``expired``.
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Awaitable, Protocol, TypeVar

# ── the six numbers (single source of truth; no env override) ─────────────────
POOL_ACQUIRE_TIMEOUT_MS = 3_000
NAVIGATION_TIMEOUT_MS = 10_000
SETTLE_MIN_MS = 3_000
SETTLE_POLL_MS = 250
SETTLE_CAP_MS = 10_000
PROBE_OUTER_TIMEOUT_MS = 25_000

T = TypeVar("T")


class InvalidSessionPolicy(ValueError):
    """A session's probe policy (target / success pattern) is empty or invalid.

    Raised by the creation lane so an empty/uncompilable pattern is REJECTED at write
    time instead of being persisted and silently degrading every later probe.
    """


class ProbeClock(Protocol):
    """Time seam for the probe. Production uses :class:`MonotonicProbeClock`; tests
    inject a virtual clock so every boundary (2999 / 3000 / 3250 / 10000 / 25000 ms)
    is asserted exactly and no test sleeps."""

    def now_ms(self) -> int:
        """Monotonic milliseconds. Only differences are meaningful."""

    async def sleep_ms(self, ms: int) -> None:
        """Advance by ``ms`` (no-op for ms <= 0)."""

    async def wait_for(self, awaitable: Awaitable[T], *, timeout_ms: int) -> T:
        """Await with a bound; raise :class:`TimeoutError` when the bound is hit."""


class MonotonicProbeClock:
    """Real clock: ``time.monotonic_ns`` + asyncio. Immune to wall-clock jumps/NTP."""

    __slots__ = ()

    def now_ms(self) -> int:
        return time.monotonic_ns() // 1_000_000

    async def sleep_ms(self, ms: int) -> None:
        if ms > 0:
            await asyncio.sleep(ms / 1000.0)

    async def wait_for(self, awaitable: Awaitable[T], *, timeout_ms: int) -> T:
        if timeout_ms <= 0:
            # No budget left: close the coroutine so it is never left un-awaited, then
            # report the timeout the caller must type as ``unknown``.
            close = getattr(awaitable, "close", None)
            if callable(close):
                close()
            raise TimeoutError("no remaining probe budget")
        return await asyncio.wait_for(awaitable, timeout=timeout_ms / 1000.0)


class ProbeBudget:
    """The all-inclusive outer deadline for ONE session probe.

    Constructed BEFORE pool acquisition/context creation, so acquisition, navigation,
    settle, final sample and cleanup all draw from the same 25 s.
    """

    __slots__ = ("_clock", "_outer_ms", "_started_ms")

    def __init__(self, clock: ProbeClock, *, outer_ms: int = PROBE_OUTER_TIMEOUT_MS) -> None:
        self._clock = clock
        self._outer_ms = outer_ms
        self._started_ms = clock.now_ms()

    @property
    def started_ms(self) -> int:
        return self._started_ms

    @property
    def elapsed_ms(self) -> int:
        return self._clock.now_ms() - self._started_ms

    @property
    def remaining_ms(self) -> int:
        return self._outer_ms - self.elapsed_ms

    @property
    def exhausted(self) -> bool:
        return self.remaining_ms <= 0

    def phase_ms(self, phase_limit_ms: int) -> int:
        """``min(phase_limit, remaining_outer)`` — the bound for the next await."""
        return min(phase_limit_ms, self.remaining_ms)

    async def wait_for(self, awaitable: Awaitable[T], *, phase_limit_ms: int) -> T:
        """Await ``awaitable`` under ``min(phase_limit, remaining_outer)``."""
        return await self._clock.wait_for(awaitable, timeout_ms=self.phase_ms(phase_limit_ms))


def compile_success_pattern(pattern: str | None) -> re.Pattern[str] | None:
    """Compile a portal success pattern, or ``None`` when it is missing/blank/invalid.

    ``None`` is the *read-path* signal that a session carries no usable policy; the
    caller types that as ``unknown``/``INVALID_POLICY`` (never "alive by default").
    """
    if not pattern or not pattern.strip():
        return None
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error:
        return None


def matches_success_pattern(url: str | None, pattern: str | None) -> bool:
    """True when a portal success pattern matches ``url``. Missing/blank/invalid
    pattern or URL → ``False`` (the caller must then type the outcome, never assume
    life). Never raises."""
    compiled = compile_success_pattern(pattern)
    if compiled is None or not url:
        return False
    return compiled.search(url) is not None


def validate_success_pattern(pattern: str | None) -> str:
    """Write-path guard: return the stripped pattern or raise
    :class:`InvalidSessionPolicy`. A blank or uncompilable pattern is never persisted."""
    if pattern is None or not pattern.strip():
        raise InvalidSessionPolicy("success_pattern must be a non-empty regex")
    candidate = pattern.strip()
    try:
        re.compile(candidate)
    except re.error as exc:
        raise InvalidSessionPolicy(f"success_pattern is not a valid regex: {exc}") from exc
    return candidate


def validate_target_url(target_url: str | None) -> str:
    """Write-path guard for the probe target: non-blank with an http(s) scheme.

    A bare slug (``"cqt_portal"``) or a blank string is not navigable, so persisting it
    as the probe target would guarantee a navigation error later.
    """
    if target_url is None or not target_url.strip():
        raise InvalidSessionPolicy("target_url must be non-empty")
    candidate = target_url.strip()
    if not candidate.lower().startswith(("http://", "https://")):
        raise InvalidSessionPolicy("target_url must be an http(s) URL")
    return candidate


def is_navigable_target(target_url: Any) -> bool:
    """Read-path counterpart of :func:`validate_target_url` (never raises)."""
    if not isinstance(target_url, str):
        return False
    try:
        validate_target_url(target_url)
    except InvalidSessionPolicy:
        return False
    return True


__all__ = [
    "InvalidSessionPolicy",
    "MonotonicProbeClock",
    "NAVIGATION_TIMEOUT_MS",
    "POOL_ACQUIRE_TIMEOUT_MS",
    "PROBE_OUTER_TIMEOUT_MS",
    "ProbeBudget",
    "ProbeClock",
    "SETTLE_CAP_MS",
    "SETTLE_MIN_MS",
    "SETTLE_POLL_MS",
    "compile_success_pattern",
    "is_navigable_target",
    "matches_success_pattern",
    "validate_success_pattern",
    "validate_target_url",
]
