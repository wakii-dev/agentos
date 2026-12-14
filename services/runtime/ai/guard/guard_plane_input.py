"""Chat input decided by the Guard Plane when the input mode is enforce; the legacy guard otherwise."""
from __future__ import annotations

import logging
import time

from prometheus_client import Counter

from . import engine, guard_plane_data
from .engine import GuardVerdict
from .guard_plane_client import GuardPlaneError

logger = logging.getLogger("agentos.runtime.ai.guard.guard_plane_input")

_FALLBACKS = Counter(
    "agentos_guard_plane_input_fallback",
    "Guard Plane input checks that fell back to the legacy guard, by surface and code",
    ["surface", "code"],
)


def input_mode() -> str:
    from services.api.config import settings

    return settings.guard_plane_input_mode


def _fallback(surface: str, exc: Exception | None) -> None:
    code = "no_url" if exc is None else getattr(exc, "code", type(exc).__name__)
    _FALLBACKS.labels(surface=surface, code=code).inc()
    logger.warning("guard plane input fell back to the legacy guard: surface=%s code=%s", surface, code)


def _deadline_ms() -> int | None:
    """The legacy guard's timeout as the engine's deadline, only under the opt-in cap."""
    from services.api.config import settings

    cap = settings.guard_plane_max_deadline_ms
    timeout_s = engine._guard_timeout_s()
    if cap is None or timeout_s is None:
        return None
    return min(int(timeout_s * 1000), cap)


def _provoked_by_request(exc: Exception) -> bool:
    """Whether the request itself can cause this refusal: a size/shape 4xx or an unreadable answer."""
    if not isinstance(exc, GuardPlaneError):
        return False
    return exc.code in {
        "text_too_large", "too_many_segments", "body_too_large", "invalid_request",
        "http_413", "http_400", "bad_response",
    }


def _refusal(exc: Exception, direction: str, *, conn, surface: str, tenant_id: str | None,
             turn_id: str | None, text: str, started: float) -> GuardVerdict:
    """The surface's own error verdict, as when the legacy guard's model call fails."""
    policy = engine.get_guard_policy(conn, tenant_id, surface)
    version = int(policy.get("version", 0) or 0)
    verdict = engine._error_verdict(policy, direction, version)
    code = getattr(exc, "code", type(exc).__name__)
    return engine._finalize(verdict, conn=conn, surface=surface, tenant_id=tenant_id,
                            turn_id=turn_id, text=text, model="guard_plane",
                            elapsed=time.perf_counter() - started, error_code=code)


def _decide(hook: str, text: str, context: str | None, direction: str, legacy, *, conn, surface: str,
            tenant_id: str | None, turn_id: str | None) -> GuardVerdict:
    t0 = time.perf_counter()
    try:
        client = guard_plane_data.get_client()
        call = dict(surface=surface, hook=hook, text=text, context=context or None)
        deadline = _deadline_ms()
        if deadline is not None:
            call["deadline_ms"] = deadline
        got = None if client is None else client.check(**call)
    except Exception as exc:
        if _provoked_by_request(exc):
            return _refusal(exc, direction, conn=conn, surface=surface, tenant_id=tenant_id,
                            turn_id=turn_id, text=text, started=t0)
        _fallback(surface, exc)
        return legacy()
    if got is None:
        _fallback(surface, None)
        return legacy()
    if got.source == "error":
        _fallback(surface, GuardPlaneError("guard_plane"))
        return legacy()
    action = got.action if got.action in ("allow", "block", "escalate") else "block"
    source = got.source if got.source in ("fastpath", "cache") else "model"
    verdict = GuardVerdict(action, got.category, direction, source, got.policy_version)  # type: ignore[arg-type]
    return engine._finalize(verdict, conn=conn, surface=surface, tenant_id=tenant_id, turn_id=turn_id,
                            text=text, model="guard_plane", elapsed=time.perf_counter() - t0)


def check_input(text: str, *, conn, surface: str, tenant_id: str | None,
                turn_id: str | None, context: str | None = None) -> GuardVerdict:
    """Return the Guard Plane verdict in enforce; the legacy verdict when off or no verdict came."""
    def legacy() -> GuardVerdict:
        return engine.check_input(text, conn=conn, surface=surface, tenant_id=tenant_id,
                                  turn_id=turn_id, context=context)

    if input_mode() != "enforce":
        return legacy()
    return _decide("input", text, context, "input", legacy, conn=conn, surface=surface,
                   tenant_id=tenant_id, turn_id=turn_id)


def check_output(question: str, answer: str, *, conn, surface: str,
                 tenant_id: str | None, turn_id: str | None,
                 shown: str | None = None) -> GuardVerdict:
    """Return the Guard Plane verdict for outbound-write text in enforce; the legacy verdict otherwise."""
    def legacy() -> GuardVerdict:
        return engine.check_output(question, answer, conn=conn, surface=surface,
                                   tenant_id=tenant_id, turn_id=turn_id,
                                   **({} if shown is None else {"shown": shown}))

    from . import OUTPUT_ONLY_SURFACES

    if input_mode() != "enforce" or surface not in OUTPUT_ONLY_SURFACES:
        return legacy()
    return _decide("output", answer, question, "output", legacy, conn=conn, surface=surface,
                   tenant_id=tenant_id, turn_id=turn_id)
