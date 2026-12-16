"""Chat input and output decided by the Guard Plane in enforce; the legacy guard otherwise."""
from __future__ import annotations

import logging
import time

from prometheus_client import Counter

from . import engine, guard_plane_data
from .engine import GuardVerdict
from .guard_plane_client import GuardPlaneError

logger = logging.getLogger("agentos.runtime.ai.guard.guard_plane_input")

_INPUT_FALLBACKS = Counter(
    "agentos_guard_plane_input_fallback",
    "Guard Plane input checks that fell back to the legacy guard, by surface and code",
    ["surface", "code"],
)
_OUTPUT_FALLBACKS = Counter(
    "agentos_guard_plane_output_fallback",
    "Guard Plane output checks that fell back to the legacy guard, by surface and code",
    ["surface", "code"],
)


def input_mode() -> str:
    from services.api.config import settings

    return settings.guard_plane_input_mode


def output_mode() -> str:
    from services.api.config import settings

    return settings.guard_plane_output_mode


def _fallback(counter: Counter, surface: str, exc: Exception | None) -> None:
    code = "no_url" if exc is None else getattr(exc, "code", type(exc).__name__)
    counter.labels(surface=surface, code=code).inc()
    logger.warning("guard plane fell back to the legacy guard: surface=%s code=%s", surface, code)


def _deadline_ms() -> int | None:
    """The legacy guard's timeout as the engine's deadline, only under the opt-in cap."""
    from services.api.config import settings

    cap = settings.guard_plane_max_deadline_ms
    timeout_s = engine._guard_timeout_s()
    if cap is None or timeout_s is None:
        return None
    return min(int(timeout_s * 1000), cap)


def _provoked_by_request(exc: Exception) -> bool:
    """Whether the request itself causes this refusal: Guardian's own size/shape codes, or a 413.

    ``http_400`` and ``bad_response`` are NOT in the set: a gateway answering with its own
    error page gives both for every request, so they fall back to the legacy guard."""
    if not isinstance(exc, GuardPlaneError):
        return False
    return exc.code in {
        "text_too_large", "too_many_segments", "body_too_large", "invalid_request",
        "http_413",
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


def _fallback_verdict(legacy, direction: str, *, conn, surface: str, tenant_id: str | None,
                      turn_id: str | None, text: str, started: float) -> GuardVerdict:
    """The legacy verdict, or its fail-closed error verdict when the legacy guard raises."""
    try:
        return legacy()
    except Exception as exc:  # noqa: BLE001 - enforce never raises to the caller
        logger.warning(
            "guard plane legacy fallback failed: surface=%s code=legacy_fallback_error error=%s",
            surface, type(exc).__name__,
        )
        return _refusal(GuardPlaneError("legacy_fallback_error"), direction, conn=conn,
                        surface=surface, tenant_id=tenant_id, turn_id=turn_id, text=text,
                        started=started)


def _decide(hook: str, text: str, context: str | None, direction: str, legacy, fallback_counter,
            *, conn, surface: str, tenant_id: str | None, turn_id: str | None,
            event_text: str | None = None) -> GuardVerdict:
    """``text`` is what the engine judges; ``event_text`` (default ``text``) is what the audit row stores."""
    t0 = time.perf_counter()
    stored = text if event_text is None else event_text
    try:
        client = guard_plane_data.get_client()
        call = dict(surface=surface, hook=hook, text=text, context=context or None)
        deadline = _deadline_ms()
        if deadline is not None:
            call["deadline_ms"] = deadline
        got = None if client is None else client.check(**call)
    except Exception as exc:  # noqa: BLE001 - a request-caused refusal keeps the engine's verdict
        if _provoked_by_request(exc):
            return _refusal(exc, direction, conn=conn, surface=surface, tenant_id=tenant_id,
                            turn_id=turn_id, text=stored, started=t0)
        _fallback(fallback_counter, surface, exc)
        return _fallback_verdict(legacy, direction, conn=conn, surface=surface,
                                 tenant_id=tenant_id, turn_id=turn_id, text=stored, started=t0)
    if got is None:
        _fallback(fallback_counter, surface, None)
        return _fallback_verdict(legacy, direction, conn=conn, surface=surface,
                                 tenant_id=tenant_id, turn_id=turn_id, text=stored, started=t0)
    if got.source == "error":
        _fallback(fallback_counter, surface, GuardPlaneError("guard_plane"))
        return _fallback_verdict(legacy, direction, conn=conn, surface=surface,
                                 tenant_id=tenant_id, turn_id=turn_id, text=stored, started=t0)
    action = got.action if got.action in ("allow", "block", "escalate") else "block"
    source = got.source if got.source in ("fastpath", "cache") else "model"
    verdict = GuardVerdict(action, got.category, direction, source, got.policy_version)  # type: ignore[arg-type]
    return engine._finalize(verdict, conn=conn, surface=surface, tenant_id=tenant_id, turn_id=turn_id,
                            text=stored, model="guard_plane", elapsed=time.perf_counter() - t0)


def check_input(text: str, *, conn, surface: str, tenant_id: str | None,
                turn_id: str | None, context: str | None = None,
                raw_text: str | None = None) -> GuardVerdict:
    """Return the Guard Plane verdict in enforce; the legacy verdict when off or no verdict came.

    ``raw_text`` is the question as typed: the engine judges it in enforce, while
    the legacy fallback always gets the sanitised ``text``."""
    def legacy() -> GuardVerdict:
        return engine.check_input(text, conn=conn, surface=surface, tenant_id=tenant_id,
                                  turn_id=turn_id, context=context)

    if input_mode() != "enforce":
        return legacy()
    return _decide("input", text if raw_text is None else raw_text, context, "input", legacy, _INPUT_FALLBACKS, conn=conn,
                   surface=surface, tenant_id=tenant_id, turn_id=turn_id)


def check_output(question: str, answer: str, *, conn, surface: str,
                 tenant_id: str | None, turn_id: str | None,
                 shown: str | None = None) -> GuardVerdict:
    """Return the Guard Plane verdict for chat output in output enforce; the legacy verdict otherwise.

    Outbound-write surfaces (``external_publish``) keep following the input mode."""
    def legacy() -> GuardVerdict:
        return engine.check_output(question, answer, conn=conn, surface=surface,
                                   tenant_id=tenant_id, turn_id=turn_id,
                                   **({} if shown is None else {"shown": shown}))

    from . import OUTPUT_ONLY_SURFACES

    from .shadow import judged_output

    if surface in OUTPUT_ONLY_SURFACES:
        if input_mode() != "enforce":
            return legacy()
        fallback_counter = _INPUT_FALLBACKS
    else:
        if output_mode() != "enforce":
            return legacy()
        fallback_counter = _OUTPUT_FALLBACKS
    return _decide("output", judged_output(answer, shown), question, "output", legacy,
                   fallback_counter, conn=conn, surface=surface, tenant_id=tenant_id,
                   turn_id=turn_id, event_text=answer)
