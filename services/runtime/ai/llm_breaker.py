"""Per-tenant circuit breaker for the LLM gateway (Redis-backed, in-memory fallback).

Extracted from ``llm_service`` (500-LOC guardrail). Re-exported there so
``llm_service._check_breaker`` / ``_breakers`` / ``_breaker_lock`` (and the
``svc.*`` references in ``llm_streaming``) keep resolving unchanged.
"""
from __future__ import annotations

import threading
import time

from .llm_errors import BreakerOpenError

_breaker_lock = threading.Lock()
_breakers: dict[str, tuple[int, float]] = {}  # tenant_id -> (fail_count, open_until)

_BREAKER_THRESHOLD = 5
_BREAKER_COOLDOWN = 60.0

_redis_breaker_client: object | None = None  # None = not tried, False = tried & failed


def _get_breaker_redis():
    global _redis_breaker_client
    if _redis_breaker_client is None:
        from services.api.config import get_redis_url
        url = get_redis_url()
        if url:
            try:
                import redis as _redis_mod
                c = _redis_mod.from_url(url, decode_responses=True, socket_timeout=1)
                c.ping()
                _redis_breaker_client = c
            except Exception:
                _redis_breaker_client = False
        else:
            _redis_breaker_client = False
    return _redis_breaker_client if _redis_breaker_client is not False else None


def _check_breaker(tenant_id: str) -> None:
    r = _get_breaker_redis()
    if r:
        try:
            open_until = r.get(f"llm:breaker:{tenant_id}:open_until")
            if open_until and time.time() < float(open_until):
                raise BreakerOpenError(f"Circuit open for tenant {tenant_id}")
            elif open_until:
                # Cooldown expired — clean up
                r.delete(f"llm:breaker:{tenant_id}:fails", f"llm:breaker:{tenant_id}:open_until")
            return
        except BreakerOpenError:
            raise
        except Exception:
            pass  # Fall through to in-memory
    with _breaker_lock:
        state = _breakers.get(tenant_id)
        if state is None:
            return
        fail_count, open_until = state
        if fail_count >= _BREAKER_THRESHOLD:
            if time.time() < open_until:
                raise BreakerOpenError(f"Circuit open for tenant {tenant_id}")
            _breakers.pop(tenant_id, None)


def _record_failure(tenant_id: str) -> None:
    r = _get_breaker_redis()
    if r:
        try:
            fails_key = f"llm:breaker:{tenant_id}:fails"
            count = r.incr(fails_key)
            r.expire(fails_key, int(_BREAKER_COOLDOWN) * 2)
            if count >= _BREAKER_THRESHOLD:
                r.set(f"llm:breaker:{tenant_id}:open_until", str(time.time() + _BREAKER_COOLDOWN), ex=int(_BREAKER_COOLDOWN) * 2)
                try:
                    from .metrics import BREAKER_STATE
                    BREAKER_STATE.labels(tenant_id=tenant_id).set(1)
                except Exception:
                    pass
            return
        except Exception:
            pass  # Fall through to in-memory
    with _breaker_lock:
        state = _breakers.get(tenant_id)
        count = (state[0] if state else 0) + 1
        open_until = time.time() + _BREAKER_COOLDOWN if count >= _BREAKER_THRESHOLD else 0.0
        _breakers[tenant_id] = (count, open_until)
        if count >= _BREAKER_THRESHOLD:
            try:
                from .metrics import BREAKER_STATE
                BREAKER_STATE.labels(tenant_id=tenant_id).set(1)
            except Exception:
                pass


def _record_success(tenant_id: str) -> None:
    r = _get_breaker_redis()
    if r:
        try:
            r.delete(f"llm:breaker:{tenant_id}:fails", f"llm:breaker:{tenant_id}:open_until")
            try:
                from .metrics import BREAKER_STATE
                BREAKER_STATE.labels(tenant_id=tenant_id).set(0)
            except Exception:
                pass
            return
        except Exception:
            pass  # Fall through to in-memory
    with _breaker_lock:
        _breakers.pop(tenant_id, None)
    try:
        from .metrics import BREAKER_STATE
        BREAKER_STATE.labels(tenant_id=tenant_id).set(0)
    except Exception:
        pass


__all__ = [
    "_breaker_lock", "_breakers", "_BREAKER_THRESHOLD", "_BREAKER_COOLDOWN",
    "_get_breaker_redis", "_check_breaker", "_record_failure", "_record_success",
]
