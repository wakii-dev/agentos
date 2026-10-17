"""Publish the six R-29 product-funnel series on ``/metrics`` (T-40).

The R-29 gate is ``curl -s $API/metrics | grep -c agentos_`` ≥ 6, and the six names
are pinned in :data:`services.runtime.metrics.product_funnel.EXPORTED_SERIES`.

Why a custom collector instead of module-level Gauges
-----------------------------------------------------
These numbers are *derived from the database*, not incremented inline by request
handlers. A Gauge would need a writer somewhere to keep it current, and that writer
would be a second source of truth that can silently stop. A collector computes at
scrape time from the one set of readers (``product_funnel_queries.READERS``), so the
dashboard can never disagree with ``scripts/measure-product-funnel.py``.

Khuôn: ``services.runtime.db_pool._PoolStatsCollector`` — same collector protocol,
same "a stats fault must never break ``/metrics``" rule, registered on the default
``REGISTRY`` that the API's ``/metrics`` endpoint exposes.

Three deliberate behaviours
---------------------------
1. **TTL cache.** A scrape every 15 s must not run eight aggregate queries every
   time. Measurements are cached for :data:`DEFAULT_TTL_SECONDS` and served from
   cache in between; the cache age is itself exported so a stale panel is visible.
2. **An unavailable metric emits no sample — but still emits its series header.**
   Prometheus renders ``# HELP``/``# TYPE`` for a family with zero samples, so the
   six names are always present (the R-29 gate holds on an empty database) while no
   fabricated ``0`` is ever published (rules §0 invariant 4).
3. **A measurement fault degrades, it does not 500.** The exception is counted and
   logged, and the previous good families are re-served. ``/metrics`` staying up is
   what lets an operator see *that* something broke.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Iterable, Iterator

from .product_funnel import (
    EXPORTED_SERIES,
    TIME_TO_FIRST_WORKFLOW_BUCKETS,
    MetricSample,
    ProductMetricId,
    default_window,
    metric_meta,
)
from .product_funnel_queries import measure_all
from .product_funnel_sql import active_tenants

logger = logging.getLogger("agentos.metrics.product_funnel")

#: How long a measurement is reused before the next scrape re-queries.
DEFAULT_TTL_SECONDS = 300.0

#: Window the series describe. 7 days = R-29's "per week" unit.
DEFAULT_WINDOW_DAYS = 7

#: Ids exported as a plain gauge, in spec order. P-2 is a histogram, handled apart.
_GAUGE_IDS: tuple[ProductMetricId, ...] = (
    ProductMetricId.ADOPTION_WORKSTATION,
    ProductMetricId.ISSUES_PER_100_RUNS,
    ProductMetricId.RUNS_WITH_DEVICE_STEP,
    ProductMetricId.DEVICE_STEPS_DEGRADED,
    ProductMetricId.INTENT_CLARIFY,
)

StoreFactory = Callable[[], Any]


def _histogram_buckets(values: Iterable[float]) -> tuple[list[tuple[str, float]], float]:
    """Cumulative bucket counts + sum for a list of observations.

    Prometheus histogram buckets are cumulative and must end with ``+Inf``; building
    them by hand (rather than feeding a ``Histogram``) is what lets a *derived*
    distribution be exported without a writer keeping state between scrapes.
    """
    observations = [float(v) for v in values]
    counts: list[tuple[str, float]] = []
    for edge in TIME_TO_FIRST_WORKFLOW_BUCKETS:
        counts.append((repr(edge), float(sum(1 for v in observations if v <= edge))))
    counts.append(("+Inf", float(len(observations))))
    return counts, float(sum(observations))


class ProductFunnelCollector:
    """Yield the six R-29 series from the product-funnel readers at scrape time.

    Labelled by ``tenant`` only — a low-cardinality enterprise dimension, capped by
    :func:`product_funnel_sql.active_tenants` so the series count stays bounded even
    if tenant rows multiply.

    Args:
        store_factory: returns a live ``Store``. Passed in (never read from the
            environment here) so the owner of the DB handle stays the caller —
            the API passes its ``get_store``, the baseline script passes its own.
        window_days: width of the measurement window.
        ttl_seconds: how long one measurement is reused across scrapes.
        now: monotonic clock injection point for the cache test.
    """

    def __init__(
        self,
        store_factory: StoreFactory,
        *,
        window_days: int = DEFAULT_WINDOW_DAYS,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store_factory = store_factory
        self._window_days = window_days
        self._ttl = ttl_seconds
        self._now = now
        self._cached: dict[str, dict[ProductMetricId, MetricSample]] | None = None
        self._cached_at: float | None = None
        self._errors = 0.0

    # ── measurement ─────────────────────────────────────────────────────────

    def _measure(self) -> dict[str, dict[ProductMetricId, MetricSample]]:
        """Measure every metric for every active tenant (uncached)."""
        store = self._store_factory()
        window = default_window(self._window_days)
        return {
            tenant: measure_all(store, tenant_id=tenant, window=window)
            for tenant in active_tenants(store, window=window)
        }

    def _samples(self) -> dict[str, dict[ProductMetricId, MetricSample]]:
        """Cached measurement, refreshed when older than the TTL.

        A refresh failure is counted and the previous good result is reused — a
        transient DB blip must not blank the dashboard, and the error counter plus
        the exported cache age make the staleness visible rather than silent.
        """
        now = self._now()
        if self._cached is not None and self._cached_at is not None:
            if now - self._cached_at < self._ttl:
                return self._cached
        try:
            self._cached = self._measure()
            self._cached_at = now
        except Exception:  # noqa: BLE001 — /metrics must stay up; see module docstring
            self._errors += 1.0
            logger.warning("product-funnel measurement failed", exc_info=True)
            if self._cached is None:
                return {}
        return self._cached or {}

    # ── prometheus collector protocol ───────────────────────────────────────

    @staticmethod
    def _empty_families() -> tuple[dict[ProductMetricId, Any], Any, Any, Any]:
        """Build every family with no samples yet — the series headers.

        ONE builder shared by :meth:`describe` and :meth:`collect`, so the set of
        names announced at registration can never drift from the set actually
        exported (the drift that makes a panel query a series that is never emitted).
        """
        from prometheus_client.core import (
            CounterMetricFamily,
            GaugeMetricFamily,
            HistogramMetricFamily,
        )

        gauges: dict[ProductMetricId, Any] = {}
        for metric_id in _GAUGE_IDS:
            meta = metric_meta(metric_id)
            gauges[metric_id] = GaugeMetricFamily(
                meta.series,
                f"{meta.description} ({metric_id.value}, mục tiêu: {meta.target})",
                labels=["tenant"],
            )
        ttfw = metric_meta(ProductMetricId.TIME_TO_FIRST_WORKFLOW)
        histogram = HistogramMetricFamily(
            ttfw.series,
            f"{ttfw.description} (P-2, mục tiêu: {ttfw.target})",
            labels=["tenant"],
        )
        errors = CounterMetricFamily(
            "agentos_product_funnel_scrape_errors",
            "Lần đo product funnel thất bại khi scrape (giá trị cũ được dùng lại)",
        )
        age = GaugeMetricFamily(
            "agentos_product_funnel_cache_age_seconds",
            "Tuổi của phép đo product funnel đang phục vụ (0 = vừa đo lại)",
        )
        return gauges, histogram, errors, age

    def describe(self) -> Iterator[Any]:  # noqa: D401 - prometheus collector protocol
        """Announce the series WITHOUT measuring.

        The process-wide ``REGISTRY`` is built with ``auto_describe=True``: without
        this method ``register()`` would call :meth:`collect` and run eight aggregate
        queries during application startup — and duplicate-name detection would
        silently not work. Describing is therefore both a correctness and a
        startup-cost fix.
        """
        gauges, histogram, errors, age = self._empty_families()
        yield from gauges.values()
        yield histogram
        yield errors
        yield age

    def collect(self) -> Iterator[Any]:  # noqa: D401 - prometheus collector protocol
        per_tenant = self._samples()
        gauges, histogram, errors, age = self._empty_families()

        for metric_id, family in gauges.items():
            for tenant, samples in per_tenant.items():
                sample = samples.get(metric_id)
                # An unavailable metric contributes NO sample: an absent series is
                # honest ("not measurable"), a 0 would be a fabricated measurement.
                if sample is not None and sample.available and sample.value is not None:
                    family.add_metric([tenant], float(sample.value))
            yield family

        for tenant, samples in per_tenant.items():
            sample = samples.get(ProductMetricId.TIME_TO_FIRST_WORKFLOW)
            if sample is None or not sample.available or not sample.values:
                continue
            buckets, total = _histogram_buckets(sample.values)
            histogram.add_metric([tenant], buckets, sum_value=total)
        yield histogram

        errors.add_metric([], self._errors)
        yield errors

        age.add_metric([], 0.0 if self._cached_at is None else self._now() - self._cached_at)
        yield age


def install_product_funnel_collector(
    store_factory: StoreFactory,
    *,
    registry: Any = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    ttl_seconds: float = DEFAULT_TTL_SECONDS,
) -> ProductFunnelCollector | None:
    """Register the collector on ``registry`` (default: the process-wide REGISTRY).

    Returns the collector on success, ``None`` when ``prometheus_client`` is absent or
    the registration is refused (a duplicate install). Observability must never break
    the process it observes — same fail-safe posture as ``db_pool``.
    """
    try:
        from prometheus_client.core import REGISTRY as _DEFAULT_REGISTRY
    except Exception:  # noqa: BLE001 — prometheus_client unavailable → no-op
        logger.debug("product-funnel: prometheus_client unavailable", exc_info=True)
        return None
    target = registry if registry is not None else _DEFAULT_REGISTRY
    collector = ProductFunnelCollector(
        store_factory, window_days=window_days, ttl_seconds=ttl_seconds
    )
    try:
        target.register(collector)
    except Exception:  # noqa: BLE001 — duplicate/registry fault → skip the series
        logger.warning("product-funnel: collector not registered", exc_info=True)
        return None
    logger.info("product-funnel: exporting %d series", len(EXPORTED_SERIES))
    return collector


__all__ = [
    "DEFAULT_TTL_SECONDS",
    "DEFAULT_WINDOW_DAYS",
    "ProductFunnelCollector",
    "install_product_funnel_collector",
]
