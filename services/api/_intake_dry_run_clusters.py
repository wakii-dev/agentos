"""Opt-in ER-1 enrichment wrapper around the unchanged dry-run compute lane."""
from __future__ import annotations

from time import perf_counter
from typing import Any

from ._intake_dry_run import dry_run_for_session
from .discrepancy_cluster_metrics import record_discrepancy_clusters
from .discrepancy_clusters import classify_discrepancies


def apply_discrepancy_clusters(
    data: dict[str, Any], *, include_clusters: bool = False,
) -> dict[str, Any]:
    """Opt-in ER-1 enrichment: merge discrepancy clusters into the dry-run's golden diff.

    Pure post-process on ``data["preview"]["golden"]`` — it does NOT care HOW the dry-run
    produced ``data`` (uploaded multipart samples OR persisted source artifacts), so BOTH
    lanes get the same ``golden.clusters[]`` enrichment. A no-op when clusters were not
    requested or there is no golden diff to classify. Mutates ``golden`` in place and
    returns ``data`` for call chaining."""
    if not include_clusters:
        return data
    golden = (data.get("preview") or {}).get("golden")
    if not isinstance(golden, dict):
        return data
    started = perf_counter()
    result = classify_discrepancies(golden)
    golden.update(result)
    record_discrepancy_clusters(result, perf_counter() - started)
    return data


def dry_run_for_session_with_clusters(
    spec: dict | None,
    tenant_id: str,
    name: str,
    files: list[tuple[str | None, bytes]],
    expected: tuple[str | None, bytes] | None = None,
    golden_keys: list[str] | None = None,
    golden_tolerance: float | None = None,
    *,
    include_clusters: bool = False,
) -> dict[str, Any]:
    data = dry_run_for_session(
        spec, tenant_id, name, files, expected, golden_keys, golden_tolerance,
    )
    return apply_discrepancy_clusters(data, include_clusters=include_clusters)


__all__ = ["apply_discrepancy_clusters", "dry_run_for_session_with_clusters"]
