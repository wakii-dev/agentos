"""Bounded-label Prometheus metrics for deterministic report rendering."""

from prometheus_client import Counter, Histogram


REPORT_RENDER_SECONDS = Histogram(
    "report_render_seconds",
    "Time spent rendering one report delivery.",
    ["format"],
)
REPORT_RENDER_ERRORS = Counter(
    "report_render_errors_total",
    "Report delivery render failures.",
    ["format"],
)


__all__ = ["REPORT_RENDER_ERRORS", "REPORT_RENDER_SECONDS"]
