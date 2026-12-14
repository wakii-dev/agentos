"""Shadow checks that log the engine verdict beside the legacy one."""

from __future__ import annotations

import json
import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .client_transport import GuardPlaneClient
from .client_wire import GuardPlaneError, Verdict

log = logging.getLogger("guard_plane.shadow")
warn = logging.getLogger("guard_plane.client")


class Shadow:
    def __init__(self, client: GuardPlaneClient, *, allow_rate: float, slots: int = 4) -> None:
        self._client = client
        self._allow_rate = allow_rate
        self._slots = threading.BoundedSemaphore(slots)
        self._pool = ThreadPoolExecutor(max_workers=slots, thread_name_prefix="guard-shadow")

    def submit(
        self,
        *,
        check_id: str,
        surface: str,
        hook: str,
        text: str,
        context: str | None,
        legacy: Verdict,
    ) -> None:
        try:
            if legacy.action == "allow" and random.random() >= self._allow_rate:
                return
            if not self._slots.acquire(blocking=False):
                _log_line(check_id, surface, legacy, None, "skipped", 0)
                return
            try:
                self._pool.submit(self._run, check_id, surface, hook, text, context, legacy)
            except BaseException:
                self._slots.release()
                raise
        except Exception:
            warn.warning("shadow submit failed; check dropped")

    def _run(
        self,
        check_id: str,
        surface: str,
        hook: str,
        text: str,
        context: str | None,
        legacy: Verdict,
    ) -> None:
        start = time.monotonic()
        engine, error = None, None
        try:
            engine = self._client.check(surface=surface, hook=hook, text=text, context=context)
        except GuardPlaneError as exc:
            error = exc.code
        except Exception:
            error = "client_error"
        finally:
            self._slots.release()
        latency_ms = round((time.monotonic() - start) * 1000)
        _log_line(check_id, surface, legacy, engine, error, latency_ms)


def _log_line(
    check_id: str,
    surface: str,
    legacy: Verdict,
    engine: Verdict | None,
    error: str | None,
    latency_ms: int,
) -> None:
    line = {
        "event": "guard_plane.shadow",
        "check_id": check_id,
        "surface": surface,
        "direction": legacy.direction,
        "legacy": {"action": legacy.action, "category": legacy.category, "source": legacy.source},
        "engine": engine
        and {
            "action": engine.action,
            "category": engine.category,
            "source": engine.source,
            "policy_version": engine.policy_version,
        },
        "error": error,
        "latency_ms": latency_ms,
    }
    log.info(json.dumps(line))
