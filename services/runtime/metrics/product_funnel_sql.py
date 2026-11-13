"""Shared SQL plumbing for the product-funnel readers (R-29 / T-40).

Extracted so the two reader modules — :mod:`.product_funnel_queries` (the five
R-29 metrics P-1…P-5) and :mod:`.product_funnel_baseline` (the two *funnel hôm nay*
items P-6, P-7) — share ONE probe, ONE row accessor, ONE ratio builder, instead of
each growing its own (rules §6.4 DRY, §6.2 file budget).

PostgreSQL only (rules §5): every function takes a live ``Store`` and uses
``store._conn()`` / ``store._fetchone`` / ``store._fetchall``. All SQL is
parameterized — no value is ever f-string interpolated.
"""
from __future__ import annotations

from typing import Any

from .product_funnel import MetricSample, ProductMetricId, SampleSource, Window, unavailable

#: Default cap on the number of tenant labels the exporter will publish.
MAX_TENANT_LABELS = 20

#: Tenant of a run. ``runs.tenant_id`` is ``NOT NULL DEFAULT ''`` in the v3 schema,
#: so an un-backfilled row carries ``''`` rather than ``NULL`` and a bare ``COALESCE``
#: would never reach the fallback — hence ``NULLIF`` first. The fallback is the chain
#: claim recorded at run start, the same authoritative source ``value_queries`` and
#: ``bottleneck_queries`` read.
RUN_TENANT = "COALESCE(NULLIF(r.tenant_id, ''), r.inputs_json->>'chain')"


def table_exists(store: Any, table: str) -> bool:
    """Whether ``table`` exists, via ``to_regclass``.

    ``to_regclass`` returns NULL instead of raising for an absent relation, so this
    is a clean boolean probe rather than a try/except around a failing query.
    """
    with store._conn() as c:
        row = store._fetchone(c, "SELECT to_regclass(%s) IS NOT NULL AS present", (table,))
    return bool(col(row, "present", 0))


def col(row: Any, key: str, idx: int = 0) -> Any:
    """Read one column from a row that may be a dict (``dict_row``) or a tuple."""
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get(key)
    return row[idx]


def as_int(row: Any, key: str, idx: int = 0) -> int:
    """Read one column as an int, treating NULL/absent as 0."""
    return int(col(row, key, idx) or 0)


def ratio_sample(
    metric_id: ProductMetricId,
    numerator: int,
    denominator: int,
    *,
    source: SampleSource,
    note: str,
) -> MetricSample:
    """Build a ratio sample; an empty denominator is *unmeasured*, not zero.

    Reporting ``0.0`` for "nothing happened in the window" would be indistinguishable
    from a real measurement of zero and would make the dashboard lie (rules §0
    invariant 4) — so the sample comes back unavailable, carrying the reason.
    """
    if denominator <= 0:
        return unavailable(metric_id, f"{note} — mẫu số = 0 trong cửa sổ")
    return MetricSample(
        metric_id=metric_id,
        value=numerator / float(denominator),
        available=True,
        source=source,
        note=f"{note} — {numerator}/{denominator}",
        sample_size=denominator,
    )


def median(values: list[float]) -> float:
    """p50 of a non-empty list (mean of the two middles for an even count)."""
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def run_count(store: Any, *, tenant_id: str, window: Window) -> int:
    """Runs started in the window for the tenant — the shared P-3/P-4a denominator."""
    with store._conn() as c:
        row = store._fetchone(
            c,
            f"SELECT COUNT(*) AS n FROM runs r WHERE {RUN_TENANT} = %s "
            "AND r.started_at >= %s AND r.started_at < %s",
            (tenant_id, window[0], window[1]),
        )
    return as_int(row, "n")


def active_tenants(store: Any, *, window: Window, limit: int = MAX_TENANT_LABELS) -> list[str]:
    """Tenants with activity in the window — the exporter's bounded label set.

    Union of tenants that ran something and tenants with a linked machine, busiest
    first, capped at ``limit``. A tenant label is a low-cardinality enterprise
    dimension, but an unbounded ``SELECT DISTINCT`` would still be a cardinality
    footgun (``ops_metrics`` docstring), so the cap is explicit rather than assumed.
    """
    sql = (
        "WITH acts AS ("
        f"  SELECT {RUN_TENANT} AS tenant_id, COUNT(*) AS n FROM runs r "
        "   WHERE r.started_at >= %s AND r.started_at < %s GROUP BY 1"
        "  UNION ALL"
        "  SELECT tenant_id, COUNT(*) AS n FROM edge_devices "
        "   WHERE last_seen_at >= %s AND last_seen_at < %s GROUP BY 1"
        ") SELECT tenant_id, SUM(n) AS n FROM acts "
        "WHERE COALESCE(tenant_id, '') <> '' GROUP BY tenant_id "
        "ORDER BY n DESC, tenant_id ASC LIMIT %s"
    )
    params = (window[0], window[1], window[0], window[1], int(limit))
    with store._conn() as c:
        rows = store._fetchall(c, sql, params)
    return [str(col(r, "tenant_id")) for r in rows if col(r, "tenant_id")]


__all__ = [
    "MAX_TENANT_LABELS",
    "RUN_TENANT",
    "active_tenants",
    "as_int",
    "col",
    "median",
    "ratio_sample",
    "run_count",
    "table_exists",
]
