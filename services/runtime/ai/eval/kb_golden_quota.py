"""Per-user quota pacing for the golden runner (kb-golden-90 R-8, TD-0351).

Split out of :mod:`.kb_golden_run` to keep that module inside the 500-LOC
guardrail (rules §6.2) — the same reason :mod:`.kb_golden_probes` was split out
of the builder. One cohesive unit: the mirrored quota numbers, the per-user
pacer, and "how long did the server say to wait".

Why it exists at all: the API enforces a shared per-user quota
(``rate_limit_redis.quota_guard``), and the golden runner drives **one account
per tenant** for thousands of turns, so an unpaced run spends most of its turns
being rejected (112 of 200 in the first CI attempt, TD-0351). The two
alternatives were both worse — disabling the quota on the environment under test
measures a configuration nobody runs, and the stop-gap wrapper that
monkey-patched ``KbChatClient.ask`` from ``tmp/`` could silently drift away from
the runner it wrapped.
"""
from __future__ import annotations

import asyncio
import json
import time

import httpx

#: Per-user request quota the API enforces (``AGENTOS_QUOTA_USER_RPM``, default
#: 20/min — ``services/api/kb_serving_settings.py``). Mirrored as a code constant
#: exactly like ``rate_limit_redis._DEFAULT_USER_RPM``: the limit that matters is
#: the SERVER's, so reading this process's env would answer the wrong question,
#: and the eval tier does not read config (rules §6.3). ``--min-interval-s``
#: overrides the pace when an environment runs a different quota.
QUOTA_USER_RPM = 20

#: Headroom: the server counts in a FIXED minute window, so pacing at exactly
#: 20/min still lands 21 requests inside some window and gets a 429.
QUOTA_HEADROOM = 0.9

#: Derived per-user gap: 60 / (20 × 0.9) = 3.33 s ⇒ ~18 req/min/user.
DEFAULT_MIN_INTERVAL_S = round(60.0 / (QUOTA_USER_RPM * QUOTA_HEADROOM), 2)

#: Quota rejection + extra attempts per turn. Bounded on purpose: a run that keeps
#: being throttled must end up REPORTING the 429 instead of retrying forever, so
#: the release gate still sees it (``kb_release_check_steps`` fails a lane on any
#: turn left with this status).
QUOTA_STATUS = 429
MAX_QUOTA_RETRIES = 2

#: Wait when a 429 carries neither ``Retry-After`` nor ``detail.retry_after``; the
#: server's own value is honoured whenever present.
QUOTA_RETRY_FALLBACK_S = 5.0

#: Ceiling on an honoured ``Retry-After``, in seconds.
#:
#: The retry COUNT is bounded by :data:`MAX_QUOTA_RETRIES`, which is not the same as
#: the WAIT being bounded: the value is chosen by whoever answered 429. The API's own
#: ``quota_guard`` can never exceed one fixed window (``rate_limit_redis._WINDOW_S``
#: = 60 — it returns the seconds left in the current one), but a 429 from something
#: in FRONT of it (an ingress ``limit_req``, a CDN, a WAF) routinely carries minutes
#: or hours, and honouring that would park a 200-conversation run with no way to tell
#: it apart from a slow model. Clamping keeps the pacing honest where the server is
#: the quota and keeps a stranger's header from becoming a hang: a run that is still
#: throttled after the capped attempts REPORTS its 429, which is what the release
#: gate reads.
QUOTA_MAX_WAIT_S = 60.0


class UserPacer:
    """Per-user minimum interval between requests.

    The quota is per user, so the pace is per user: one lock + one "last sent"
    stamp per username. Two turns of the SAME user stay ``interval_s`` apart while
    conversations of DIFFERENT users keep running concurrently — which is what
    makes ``--concurrency`` still worth having under a per-user limit.
    """

    def __init__(self, interval_s: float):
        self._interval = max(0.0, interval_s)
        self._last: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    @property
    def interval_s(self) -> float:
        return self._interval

    async def wait(self, username: str) -> None:
        """Block until ``username`` is allowed to send again (no-op if disabled)."""
        if self._interval <= 0:
            return
        lock = self._locks.setdefault(username, asyncio.Lock())
        async with lock:
            last = self._last.get(username)
            if last is not None:
                gap = self._interval - (time.monotonic() - last)
                if gap > 0:
                    await asyncio.sleep(gap)
            self._last[username] = time.monotonic()


def retry_after_s(response: httpx.Response) -> float:
    """Seconds to wait after a 429, as told by the server — clamped.

    ``Retry-After`` header first (``rate_limit_redis.quota_guard`` sets it to the
    seconds left in the fixed window), then the ``detail.retry_after`` the same
    handler puts in the body, and only then :data:`QUOTA_RETRY_FALLBACK_S`:
    guessing when the server stated a number is the difference between resuming at
    the window edge and hammering it.

    Every path is bounded by :data:`QUOTA_MAX_WAIT_S`, because the number comes from
    whoever answered 429 and that is not always the quota this pacing mirrors.
    """
    return min(QUOTA_MAX_WAIT_S, _stated_retry_after_s(response))


def _stated_retry_after_s(response: httpx.Response) -> float:
    """What the response ASKS for, unclamped (header → body → fallback)."""
    header = response.headers.get("Retry-After")
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            pass
    try:
        detail = (response.json() or {}).get("detail")
    except (ValueError, json.JSONDecodeError):
        detail = None
    if isinstance(detail, dict):
        try:
            return max(0.0, float(detail.get("retry_after")))
        except (TypeError, ValueError):
            pass
    return QUOTA_RETRY_FALLBACK_S


__all__ = [
    "DEFAULT_MIN_INTERVAL_S", "MAX_QUOTA_RETRIES", "QUOTA_HEADROOM",
    "QUOTA_MAX_WAIT_S", "QUOTA_RETRY_FALLBACK_S", "QUOTA_STATUS",
    "QUOTA_USER_RPM", "UserPacer", "retry_after_s",
]
