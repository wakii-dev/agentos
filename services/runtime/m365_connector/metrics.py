"""Prometheus observability for the M365 connector (spec R-13, code-health §6.7).

One latency histogram + one error counter (+ a token-refresh counter by ``outcome``), labelled ONLY by bounded dimensions:
``adapter`` (mock|graph), ``op`` (a fixed handful of operation names) and, for errors,
``reason`` (one of ``connector.REASONS`` or ``unexpected``). Never a mailbox, message
id, subject or address — those are personal data and unbounded cardinality.

``prometheus_client`` is optional here: if it is absent (a stripped or embedded
environment) this degrades to no-op stand-ins, so observability can never stop the
connector from importing or running.
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from .connector import M365Error

try:
    from prometheus_client import Counter, Histogram

    M365_CALL_LATENCY = Histogram(
        "agentos_m365_call_seconds",
        "Latency of one M365 connector call (per adapter, per operation)",
        ["adapter", "op"],
        buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60],
    )
    M365_CALL_ERRORS = Counter(
        "agentos_m365_errors_total",
        "Errors raised by an M365 connector call (per adapter, operation, reason)",
        ["adapter", "op", "reason"],
    )
    M365_TOKEN_REFRESH = Counter(
        "agentos_m365_token_refresh_total",
        "OAuth2 refresh-token grants of the M365 connector (per outcome)",
        ["outcome"],
    )
except Exception:  # noqa: BLE001 - observability must never block the connector

    class _NoopMetric:
        def labels(self, *_a: object, **_k: object) -> "_NoopMetric":
            return self

        def observe(self, *_a: object, **_k: object) -> None:
            return None

        def inc(self, *_a: object, **_k: object) -> None:
            return None

    M365_CALL_LATENCY = _NoopMetric()  # type: ignore[assignment]
    M365_CALL_ERRORS = _NoopMetric()  # type: ignore[assignment]
    M365_TOKEN_REFRESH = _NoopMetric()  # type: ignore[assignment]


@contextmanager
def measure_call(adapter: str, op: str) -> Iterator[None]:
    """Time ONE connector call and count any exception it raises.

    Latency is always recorded. On an exception the error counter is bumped with the
    bounded ``reason`` (``M365Error.reason``, else ``unexpected``) and the exception
    is re-raised — observability never swallows the error.
    """
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - re-raised below after counting
        reason = exc.reason if isinstance(exc, M365Error) else "unexpected"
        M365_CALL_ERRORS.labels(adapter=adapter, op=op, reason=reason).inc()
        raise
    finally:
        M365_CALL_LATENCY.labels(adapter=adapter, op=op).observe(time.perf_counter() - start)
