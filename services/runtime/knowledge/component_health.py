"""Health of the KB model endpoints — reranker + embedding (kb-learning-loop R-6/R-7).

**Why this exists.** On 2026-10-29 the CI reranker had been answering 404 on every
turn for days: :func:`rerank.rerank_hits` degraded to the fused order exactly as
designed (V-18), but the only trace was a per-turn WARNING and a counter nobody
watched. Degrade-to-resolvable is only *resolvable* if someone can see it, so this
module turns those faults into a STATE an admin surface can show (the Dashboard AI
tab, through ``GET /kb/quality/health``) and a gauge an alert can fire on
(``agentos_kb_component_healthy``). Harness component: Observability (§0 #6).

**Two sources, latest wins.**

* *turn* — :func:`rerank.rerank_hits` reports every real call (ok or fault), so a
  broken reranker is visible after the first affected turn;
* *probe* — :func:`snapshot` runs one tiny fixed call per component when the last
  observation is older than :data:`PROBE_TTL_S` (or on ``refresh``), so a deployment
  with no traffic, or one that has never been probed, still reports a real state.
  The probe sends fixed literals only — never user text, so nothing to redact.

**Status vocabulary** (:data:`STATUSES`, closed): ``ok`` · ``degraded`` (transient:
timeout / connection / 5xx) · ``misconfigured`` (deploy fault: missing or wrong base
URL, a 4xx such as 400/404/422 = wrong route / model / wire shape, an unreadable 2xx
body) · ``off`` (tier disabled by config) · ``unknown`` (not observable from this
process, e.g. an in-process embedding model that is not loaded here).

**Process-local by design.** Each API pod reports what IT sees with ITS env; the
probe makes every replica converge within :data:`PROBE_TTL_S`. Nothing is persisted
(no file state, rules §5.1) and nothing here ever raises into a caller.
The state carries reason codes and the HTTP status only — never a URL or host
(``ModelEndpointError`` messages contain the endpoint URL; they are not exposed).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

COMPONENTS = ("rerank", "embedding")
STATUSES = ("ok", "degraded", "misconfigured", "off", "unknown")

#: Seconds an observation stays fresh before :func:`snapshot` probes again. 60 s keeps
#: the R-6 acceptance ("dashboard red within 5 minutes of a bad rerank config") with a
#: wide margin while costing at most one tiny call per component per minute per pod.
PROBE_TTL_S = 60.0

#: Fixed probe payload (no user data). Two passages: the TEI/vLLM contracts are only
#: exercised meaningfully with more than one document to order.
PROBE_QUERY = "kiểm tra kết nối"
PROBE_PASSAGES = ("kiểm tra kết nối máy chủ", "nội dung khác")

#: 4xx statuses that are NOT a config fault (timeout / rate limit are transient).
_TRANSIENT_4XX = frozenset({408, 429})


@dataclass(frozen=True)
class ComponentState:
    component: str
    status: str = "unknown"
    reason: str = "not_observed"
    http_status: int | None = None
    backend: str = ""
    model: str = ""
    source: str = ""
    checked_at: float | None = None
    last_ok_at: float | None = None
    consecutive_failures: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"component": self.component, "status": self.status,
                "reason": self.reason, "http_status": self.http_status,
                "backend": self.backend, "model": self.model, "source": self.source,
                "checked_at": _iso(self.checked_at), "last_ok_at": _iso(self.last_ok_at),
                "consecutive_failures": self.consecutive_failures}


def _iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).isoformat()


_lock = threading.Lock()
_probe_locks = {c: threading.Lock() for c in COMPONENTS}
_states: dict[str, ComponentState] = {c: ComponentState(c) for c in COMPONENTS}


def classify_fault(exc: BaseException) -> tuple[str, str, int | None]:
    """``(status, reason, http_status)`` for an endpoint/config fault."""
    from .embedding import EmbeddingDimensionError, EmbeddingWireError
    from .rerank import RerankConfigError
    from .rerank_adapters import ModelEndpointError, RerankWireError

    if isinstance(exc, RerankConfigError):
        return "misconfigured", "config", None
    if isinstance(exc, (RerankWireError, EmbeddingWireError)):
        return "misconfigured", "shape", None
    if isinstance(exc, EmbeddingDimensionError):
        return "misconfigured", "dimension", None
    if isinstance(exc, ModelEndpointError):
        status = exc.status
        if status is not None and 400 <= status < 500 and status not in _TRANSIENT_4XX:
            return "misconfigured", f"http_{status}", status
        if exc.reason == "blocked":  # SSRF policy refused the configured host
            return "misconfigured", "blocked", status
        return "degraded", exc.reason, status
    if isinstance(exc, ValueError):  # provider factories raise ValueError on bad config
        return "misconfigured", "config", None
    return "degraded", "error", None


def _publish(state: ComponentState) -> None:
    from ..ai.metrics import KB_COMPONENT_HEALTHY

    with _lock:
        _states[state.component] = state
    if state.status in ("ok", "off"):
        KB_COMPONENT_HEALTHY.labels(component=state.component).set(1)
    elif state.status in ("degraded", "misconfigured"):
        KB_COMPONENT_HEALTHY.labels(component=state.component).set(0)


def note_ok(component: str, *, backend: str, model: str, source: str) -> None:
    """Record a successful call. Never raises."""
    try:
        now = time.time()
        _publish(ComponentState(component, "ok", "ok", None, backend, model, source,
                                now, now, 0))
    except Exception:  # noqa: BLE001 - observability must never break a turn
        logger.exception("component health: could not record ok for %s", component)


def note_status(component: str, status: str, reason: str, *, backend: str = "",
                model: str = "", source: str) -> None:
    """Record a non-call state (``off`` / ``unknown``). Never raises."""
    try:
        prev = state(component)
        _publish(ComponentState(component, status, reason, None, backend, model, source,
                                time.time(), prev.last_ok_at, 0))
    except Exception:  # noqa: BLE001
        logger.exception("component health: could not record %s for %s", status, component)


def note_fault(component: str, exc: BaseException, *, backend: str = "", model: str = "",
               source: str) -> None:
    """Record a fault; consecutive faults accumulate until the next ok. Never raises."""
    try:
        status, reason, http_status = classify_fault(exc)
        prev = state(component)
        failures = prev.consecutive_failures + 1 if prev.status not in ("ok", "off") else 1
        _publish(ComponentState(component, status, reason, http_status, backend, model,
                                source, time.time(), prev.last_ok_at, failures))
    except Exception:  # noqa: BLE001
        logger.exception("component health: could not record a fault for %s", component)


def state(component: str) -> ComponentState:
    with _lock:
        return _states[component]


def reset() -> None:
    """Test hook: forget every observation."""
    with _lock:
        for c in COMPONENTS:
            _states[c] = ComponentState(c)


def _timed_probe(component: str, call) -> None:
    from ..ai.metrics import KB_COMPONENT_PROBE, KB_COMPONENT_PROBE_SECONDS

    start = time.perf_counter()
    try:
        call()
    finally:
        KB_COMPONENT_PROBE_SECONDS.labels(component=component).observe(
            time.perf_counter() - start)
        KB_COMPONENT_PROBE.labels(component=component,
                                  outcome=state(component).status).inc()


def probe_rerank() -> ComponentState:
    """One fixed rerank call through the configured provider (R-7 config check)."""
    from ..kb_settings_store import effective
    from .rerank import get_rerank_provider

    def _call() -> None:
        backend, model = str(effective("kb.rerank.backend")), str(effective("kb.rerank.model"))
        try:
            provider = get_rerank_provider()
        except Exception as exc:  # noqa: BLE001 - recorded as misconfigured
            note_fault("rerank", exc, backend=backend, model=model, source="probe")
            return
        if provider is None:
            note_status("rerank", "off", "backend_off", backend="off", source="probe")
            return
        try:
            scores = provider.score(PROBE_QUERY, list(PROBE_PASSAGES))
            if len(scores) != len(PROBE_PASSAGES):
                from .rerank_adapters import RerankWireError

                raise RerankWireError(f"{len(scores)} scores for {len(PROBE_PASSAGES)}")
        except Exception as exc:  # noqa: BLE001 - recorded, never raised
            note_fault("rerank", exc, backend=provider.backend, model=provider.model_id,
                       source="probe")
            return
        note_ok("rerank", backend=provider.backend, model=provider.model_id, source="probe")

    _timed_probe("rerank", _call)
    return state("rerank")


def probe_embedding() -> ComponentState:
    """One fixed query embedding — HTTP and mock backends only.

    The ``local`` backend loads a sentence-transformers model in-process; probing it
    from an admin read could pull a large model into a pod that never embeds, so it
    is reported ``unknown`` (``not_probed_local``) and left to its own fail-loud path."""
    from services.api.config import get_embedding_backend, get_embedding_model

    def _call() -> None:
        backend, model = get_embedding_backend(), get_embedding_model()
        if backend == "local":
            note_status("embedding", "unknown", "not_probed_local", backend=backend,
                        model=model, source="probe")
            return
        from .embedding import get_embedding_provider

        try:
            vectors = get_embedding_provider().embed([PROBE_QUERY], kind="query")
            if len(vectors) != 1:
                from .embedding import EmbeddingWireError

                raise EmbeddingWireError(f"{len(vectors)} vectors for 1 input")
        except Exception as exc:  # noqa: BLE001 - recorded, never raised
            note_fault("embedding", exc, backend=backend, model=model, source="probe")
            return
        note_ok("embedding", backend=backend, model=model, source="probe")

    _timed_probe("embedding", _call)
    return state("embedding")


_PROBES = {"rerank": probe_rerank, "embedding": probe_embedding}


def _overall(states: list[ComponentState]) -> str:
    statuses = {s.status for s in states}
    if statuses & {"degraded", "misconfigured"}:
        return "degraded"
    if "ok" in statuses:
        return "ok"
    return "off" if statuses == {"off"} else "unknown"


def snapshot(*, refresh: bool = False) -> dict[str, Any]:
    """Every component's state, probing those older than :data:`PROBE_TTL_S`.

    Blocking (a probe is a network call bounded by the endpoint timeout): call it from
    a worker thread, never on an event loop. Never raises."""
    now = time.time()
    for component, probe in _PROBES.items():
        current = state(component)
        stale = current.checked_at is None or now - current.checked_at >= PROBE_TTL_S
        if not (refresh or stale):
            continue
        lock = _probe_locks[component]
        if not lock.acquire(blocking=False):  # another request is probing right now
            continue
        try:
            probe()
        except Exception:  # noqa: BLE001 - a broken probe is reported, not raised
            logger.exception("component health: %s probe crashed", component)
            note_status(component, "unknown", "probe_error", source="probe")
        finally:
            lock.release()
    states = [state(c) for c in COMPONENTS]
    return {"status": _overall(states), "ttl_s": PROBE_TTL_S,
            "components": [s.as_dict() for s in states]}


__all__ = ["COMPONENTS", "PROBE_TTL_S", "STATUSES", "ComponentState", "classify_fault",
           "note_fault", "note_ok", "note_status", "probe_embedding", "probe_rerank",
           "reset", "snapshot", "state"]
