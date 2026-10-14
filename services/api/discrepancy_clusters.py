"""Pure deterministic ER-1 classifier over the bounded golden-diff contract."""
from __future__ import annotations

import json
import math
import statistics
from collections import defaultdict
from typing import Any, TypedDict

from .config_validation import (
    DEFAULT_DISCREPANCY_CLUSTER_POLICY,
    DiscrepancyClusterPolicy,
)

_REASON_ORDER = ("systematic_ratio", "unmatched_key", "tolerance")
_BUCKET_ORDER = {"missing": 0, "extra": 1, "value_differs": 2}


class SuggestedFix(TypedDict):
    op: str
    params: dict[str, Any]
    requires_user_input: bool


class DiscrepancyCluster(TypedDict):
    cluster_id: str
    reason_code: str
    rows: list[dict[str, Any]]
    evidence: dict[str, Any]
    suggested_fix: SuggestedFix
    message_key: str


class ClassificationResult(TypedDict):
    clusters: list[DiscrepancyCluster]
    unclassified_count: int
    classification_complete: bool


def classify_discrepancies(
    golden: dict[str, Any],
    policy: DiscrepancyClusterPolicy = DEFAULT_DISCREPANCY_CLUSTER_POLICY,
) -> ClassificationResult:
    """Return the additive ER-1 fields without mutating ``golden``.

    Classification stops on a weak/incomplete oracle. ``unclassified_count`` always
    counts surfaced discrepancy records, never data hidden by the existing bucket cap.
    """
    entries = _entries(golden)
    if golden.get("key_error") or bool(golden.get("truncated")):
        return _result([], len(entries), complete=False)
    if not entries:
        return _result([], 0, complete=True)

    assigned: set[tuple[str, int]] = set()
    clusters: list[DiscrepancyCluster] = []
    clusters.extend(_ratio_clusters(entries, assigned, policy))
    unmatched = [e for e in entries if e["bucket"] in ("missing", "extra")]
    if unmatched:
        assigned.update(_entry_id(e) for e in unmatched)
        clusters.append({
            "cluster_id": "",
            "reason_code": "unmatched_key",
            "rows": [_public_row(e) for e in unmatched],
            "evidence": {
                "missing_count": sum(e["bucket"] == "missing" for e in unmatched),
                "extra_count": sum(e["bucket"] == "extra" for e in unmatched),
                "deterministic_pairing": False,
            },
            "suggested_fix": {"op": "derive", "params": {}, "requires_user_input": True},
            "message_key": "team_creation.intake.golden.cluster.unmatched_key",
        })
    clusters.extend(_tolerance_clusters(entries, assigned, golden, policy))
    ordered = _ordered_clusters(clusters)
    unclassified = sum(_entry_id(e) not in assigned for e in entries)
    return _result(ordered, unclassified, complete=True)


def _entries(golden: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for bucket in ("missing", "extra", "value_differs"):
        rows = golden.get(bucket) or []
        if not isinstance(rows, list):
            continue
        for index, row in enumerate(rows):
            if isinstance(row, dict):
                entries.append({**row, "bucket": bucket, "_index": index})
    return sorted(entries, key=_row_sort_key)


def _ratio_clusters(
    entries: list[dict[str, Any]],
    assigned: set[tuple[str, int]],
    policy: DiscrepancyClusterPolicy,
) -> list[DiscrepancyCluster]:
    by_column = _value_rows_by_column(entries)
    clusters: list[DiscrepancyCluster] = []
    for column in sorted(by_column, key=_norm):
        column_rows = by_column[column]
        candidates: list[tuple[dict[str, Any], float]] = []
        for entry in column_rows:
            actual, expected = _finite_number(entry.get("actual")), _finite_number(entry.get("expected"))
            if actual is not None and expected not in (None, 0.0):
                ratio = _finite_number(actual / expected)
                if ratio is not None:
                    candidates.append((entry, ratio))
        if len(candidates) < policy.ratio_min_observations:
            continue
        center = statistics.median(ratio for _, ratio in candidates)
        inliers = [
            entry for entry, ratio in candidates
            if abs(ratio - center) <= policy.ratio_epsilon
        ]
        coverage = len(inliers) / len(column_rows)
        if (
            len(inliers) < policy.ratio_min_observations
            or coverage < policy.ratio_min_coverage
            or abs(center - 1.0) < policy.ratio_min_effect
        ):
            continue
        assigned.update(_entry_id(entry) for entry in inliers)
        clusters.append({
            "cluster_id": "",
            "reason_code": "systematic_ratio",
            "rows": [_public_row(entry) for entry in inliers],
            "evidence": {
                "column": column,
                "observations": len(inliers),
                "coverage": round(coverage, 6),
                "ratio": round(center, 12),
            },
            "suggested_fix": {"op": "derive", "params": {}, "requires_user_input": True},
            "message_key": "team_creation.intake.golden.cluster.systematic_ratio",
        })
    return clusters


def _tolerance_clusters(
    entries: list[dict[str, Any]],
    assigned: set[tuple[str, int]],
    golden: dict[str, Any],
    policy: DiscrepancyClusterPolicy,
) -> list[DiscrepancyCluster]:
    tolerance = _finite_number(golden.get("tolerance"))
    if tolerance is None or tolerance <= 0:
        return []
    ceiling = tolerance * policy.tolerance_band_multiplier
    by_column = _value_rows_by_column(entries)
    clusters: list[DiscrepancyCluster] = []
    for column in sorted(by_column, key=_norm):
        rows: list[tuple[dict[str, Any], float]] = []
        for entry in by_column[column]:
            if _entry_id(entry) in assigned:
                continue
            actual, expected = _finite_number(entry.get("actual")), _finite_number(entry.get("expected"))
            if actual is None or expected is None:
                continue
            delta = abs(actual - expected)
            if tolerance < delta <= ceiling:
                rows.append((entry, delta))
        if len(rows) < policy.tolerance_min_observations:
            continue
        assigned.update(_entry_id(entry) for entry, _ in rows)
        proposed = max(delta for _, delta in rows)
        clusters.append({
            "cluster_id": "",
            "reason_code": "tolerance",
            "rows": [_public_row(entry) for entry, _ in rows],
            "evidence": {
                "column": column,
                "observations": len(rows),
                "current_tolerance": tolerance,
                "max_delta": proposed,
                "ceiling": ceiling,
            },
            "suggested_fix": {
                "op": "reconcile",
                "params": {"tolerance": proposed},
                "requires_user_input": True,
            },
            "message_key": "team_creation.intake.golden.cluster.tolerance",
        })
    return clusters


def _value_rows_by_column(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in entries:
        column = entry.get("col")
        if entry["bucket"] == "value_differs" and isinstance(column, str) and column:
            grouped[column].append(entry)
    return grouped


def _ordered_clusters(clusters: list[DiscrepancyCluster]) -> list[DiscrepancyCluster]:
    reason_rank = {reason: index for index, reason in enumerate(_REASON_ORDER)}
    clusters.sort(key=lambda c: (reason_rank[c["reason_code"]], _norm(c["evidence"].get("column", ""))))
    ordinal: dict[str, int] = defaultdict(int)
    for cluster in clusters:
        reason = cluster["reason_code"]
        cluster["cluster_id"] = f"{reason}:{ordinal[reason]:03d}"
        ordinal[reason] += 1
    return clusters


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _entry_id(entry: dict[str, Any]) -> tuple[str, int]:
    return str(entry["bucket"]), int(entry["_index"])


def _public_row(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in entry.items() if key != "_index"}


def _row_sort_key(entry: dict[str, Any]) -> tuple[int, str, str, int]:
    return (
        _BUCKET_ORDER.get(str(entry["bucket"]), 99),
        _norm(entry.get("col", "")),
        json.dumps(entry.get("key", {}), sort_keys=True, ensure_ascii=True, default=str),
        int(entry["_index"]),
    )


def _norm(value: Any) -> str:
    return str(value).casefold()


def _result(
    clusters: list[DiscrepancyCluster], unclassified: int, *, complete: bool
) -> ClassificationResult:
    return {
        "clusters": clusters,
        "unclassified_count": unclassified,
        "classification_complete": complete,
    }


__all__ = ["classify_discrepancies"]
