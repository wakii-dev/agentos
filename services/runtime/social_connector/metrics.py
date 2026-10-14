"""Prometheus observability for the social connector (W6 T-6.1, code-health §4.1).

One latency histogram + one error counter, labelled ONLY by bounded dimensions:
``adapter`` (mock|live) and ``platform`` (facebook|zalo — a fixed, tiny set, never
per-page so cardinality stays bounded). Module-level instances ride the default
Prometheus registry, exposed via the API's existing ``/metrics`` endpoint
(prometheus-fastapi-instrumentator).

``prometheus_client`` is a transitive dependency (via
prometheus-fastapi-instrumentator). If it is somehow absent (a stripped test env),
this degrades to no-op metric stand-ins so the connector — which must run in the
worker — never fails to import on an observability dependency.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

try:
    from prometheus_client import Counter, Histogram

    SOCIAL_PUBLISH_LATENCY = Histogram(
        "agentops_social_publish_seconds",
        "Latency of one social-post publish (per platform, per adapter)",
        ["adapter", "platform"],
        buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60],
    )
    SOCIAL_PUBLISH_ERRORS = Counter(
        "agentops_social_publish_errors_total",
        "Errors raised while publishing a social post (per platform, per reason)",
        ["adapter", "platform", "reason"],
    )
    _HAS_PROM = True
except Exception:  # noqa: BLE001 - observability must never block the publish path
    _HAS_PROM = False

    class _NoopMetric:
        def labels(self, *_a, **_k) -> "_NoopMetric":
            return self

        def observe(self, *_a, **_k) -> None:
            return None

        def inc(self, *_a, **_k) -> None:
            return None

    SOCIAL_PUBLISH_LATENCY = _NoopMetric()  # type: ignore[assignment]
    SOCIAL_PUBLISH_ERRORS = _NoopMetric()  # type: ignore[assignment]


@contextmanager
def measure_publish(adapter: str, platform: str) -> Iterator[None]:
    """Time ONE publish and count any exception it raises.

    Always records latency (success or failure); on an exception also bumps the
    error counter (labelled by exception class as the bounded ``reason``) and
    re-raises — observability NEVER swallows the error.
    """
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - re-raised below after counting
        SOCIAL_PUBLISH_ERRORS.labels(
            adapter=adapter, platform=platform, reason=type(exc).__name__
        ).inc()
        raise
    finally:
        SOCIAL_PUBLISH_LATENCY.labels(adapter=adapter, platform=platform).observe(
            time.perf_counter() - start
        )
