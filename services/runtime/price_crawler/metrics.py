"""Prometheus observability for the price crawler (W5 T-5.1, code-health §4.1).

One latency histogram + one error counter, labelled ONLY by bounded dimensions:
``adapter`` (mock|live) and ``host`` (the competitor host — a small, curated set
gated by the ToS allowlist, never per-URL so cardinality stays bounded). Module-
level instances ride the default Prometheus registry, exposed via the API's
existing ``/metrics`` endpoint (prometheus-fastapi-instrumentator).

``prometheus_client`` is a transitive dependency (via
prometheus-fastapi-instrumentator). If it is somehow absent (a stripped test env),
this degrades to no-op metric stand-ins so the crawler — which must run in the
worker — never fails to import on an observability dependency.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

try:
    from prometheus_client import Counter, Histogram

    PRICE_CRAWL_LATENCY = Histogram(
        "agentops_price_crawl_seconds",
        "Latency of one competitor price fetch (per host, per adapter)",
        ["adapter", "host"],
        buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60],
    )
    PRICE_CRAWL_ERRORS = Counter(
        "agentops_price_crawl_errors_total",
        "Errors raised while fetching a competitor price (per host, per reason)",
        ["adapter", "host", "reason"],
    )
    PRICE_CRAWL_REJECTED = Counter(
        "agentops_price_crawl_rejected_total",
        "Targets rejected before any request (allowlist / robots disallow)",
        ["host", "reason"],
    )
    _HAS_PROM = True
except Exception:  # noqa: BLE001 - observability must never block the crawl path
    _HAS_PROM = False

    class _NoopMetric:
        def labels(self, *_a, **_k) -> "_NoopMetric":
            return self

        def observe(self, *_a, **_k) -> None:
            return None

        def inc(self, *_a, **_k) -> None:
            return None

    PRICE_CRAWL_LATENCY = _NoopMetric()  # type: ignore[assignment]
    PRICE_CRAWL_ERRORS = _NoopMetric()  # type: ignore[assignment]
    PRICE_CRAWL_REJECTED = _NoopMetric()  # type: ignore[assignment]


@contextmanager
def measure_fetch(adapter: str, host: str) -> Iterator[None]:
    """Time ONE price fetch and count any exception it raises.

    Always records latency (success or failure); on an exception also bumps the
    error counter (labelled by exception class as the bounded ``reason``) and
    re-raises — observability NEVER swallows the error.
    """
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - re-raised below after counting
        PRICE_CRAWL_ERRORS.labels(
            adapter=adapter, host=host, reason=type(exc).__name__
        ).inc()
        raise
    finally:
        PRICE_CRAWL_LATENCY.labels(adapter=adapter, host=host).observe(
            time.perf_counter() - start
        )


def count_rejected(host: str, reason: str) -> None:
    """Count a target rejected BEFORE any request (allowlist / robots disallow)."""
    PRICE_CRAWL_REJECTED.labels(host=host, reason=reason).inc()
