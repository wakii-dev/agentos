"""The pure part of the platform summary (spec platform-overview-dashboard §Design): runs already
classified (:class:`Run`) in, the numbers of the screen out. No statement here, no store.

Own file to keep ``insights_platform`` under its 500-LOC budget. The outcome of a run is decided
ONCE, by ``insights_platform.outcome_of``; every number below counts those outcomes.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Sequence

from .insights_tickets_period import TZ, Period

FULL_AUTO, HUMAN, FAILED, RUNNING = "full_auto", "human", "failed", "running"
OUTCOMES = (FULL_AUTO, HUMAN, FAILED, RUNNING)
#: The department of a process whose department cannot be told (R-6) — never a guess.
UNASSIGNED = "unassigned"
UNASSIGNED_NAME = "Chưa gắn phòng"
GROWTH_MONTHS = 12
HEATMAP_DAYS, HEATMAP_HOURS = 7, 24
RATE_DIGITS, SECONDS_DIGITS = 4, 1


@dataclass(frozen=True)
class Run:
    """One run of the period. ``total_s`` / ``wait_s`` / ``machine_s`` are ``None`` unless the run
    ended with a usable time (R-5)."""

    workflow_id: str
    tenant_id: str
    worker_id: str | None
    outcome: str
    started_at: datetime
    total_s: float | None = None
    wait_s: float | None = None
    machine_s: float | None = None


# ── small statistics ─────────────────────────────────────────────────────────

def percentile(values: Iterable[float | None], q: float) -> float | None:
    """The ``q`` quantile (0–1) with linear interpolation (PostgreSQL ``percentile_cont``);
    ``None`` for no value, so "no data" is never shown as 0."""
    xs = sorted(v for v in values if v is not None)
    if not xs:
        return None
    pos = (len(xs) - 1) * q
    low = int(pos)
    high = min(low + 1, len(xs) - 1)
    return round(xs[low] + (xs[high] - xs[low]) * (pos - low), SECONDS_DIGITS)


def rate(part: int, whole: int) -> float | None:
    """``part / whole`` (``None`` when there is no ``whole``)."""
    return round(part / whole, RATE_DIGITS) if whole else None


def tally(runs: Iterable[Run]) -> dict[str, int]:
    """``{outcome: count}`` with every outcome present."""
    out = dict.fromkeys(OUTCOMES, 0)
    for run in runs:
        out[run.outcome] += 1
    return out


def p50_of(runs: Iterable[Run], field: str) -> float | None:
    return percentile((getattr(r, field) for r in runs), 0.5)


def by_bucket(runs: Iterable[Run], period: Period, buckets: Sequence[str]) -> dict[str, list[Run]]:
    """The runs of ``period`` per bucket (day, or hour for ``today``), every bucket present. A run
    outside the buckets is a bug of the caller and raises ``KeyError`` — never dropped."""
    out: dict[str, list[Run]] = {b: [] for b in buckets}
    for run in runs:
        out[period.bucket_of(run.started_at)].append(run)
    return out


# ── the screen's series ──────────────────────────────────────────────────────

def series_blocks(grouped: dict[str, list[Run]]) -> dict[str, Any]:
    """The per-bucket numbers: run counts, the three rates and the time series."""
    buckets = list(grouped)
    counts = {b: tally(grouped[b]) for b in buckets}
    return {
        "runs": [len(grouped[b]) for b in buckets],
        "full_auto_rate": [rate(counts[b][FULL_AUTO], len(grouped[b])) for b in buckets],
        "error_rate": [rate(counts[b][FAILED], len(grouped[b])) for b in buckets],
        "duration": [p50_of(grouped[b], "total_s") for b in buckets],
        "runs_by_bucket": [{"bucket": b, **counts[b]} for b in buckets],
        "timing_by_bucket": [{"bucket": b, "machine_p50_s": p50_of(grouped[b], "machine_s"),
                              "wait_p50_s": p50_of(grouped[b], "wait_s"),
                              "total_p90_s": percentile((r.total_s for r in grouped[b]), 0.9)}
                             for b in buckets]}


def heatmap(runs: Iterable[Run]) -> list[list[int]]:
    """Runs by weekday (0 = Monday) × hour of start, in Asia/Ho_Chi_Minh (R-7)."""
    grid = [[0] * HEATMAP_HOURS for _ in range(HEATMAP_DAYS)]
    for run in runs:
        local = run.started_at.astimezone(TZ)
        grid[local.weekday()][local.hour] += 1
    return grid


def month_labels(now: datetime) -> list[str]:
    """The ``GROWTH_MONTHS`` months ending with the one of ``now`` (``YYYY-MM``, Vietnam time)."""
    local = now.astimezone(TZ)
    index = local.year * 12 + local.month - 1
    return [f"{(i // 12):04d}-{(i % 12) + 1:02d}" for i in range(index - GROWTH_MONTHS + 1,
                                                                    index + 1)]


def cumulative(per_month: dict[str, int], labels: Sequence[str]) -> list[int]:
    """The running total at the end of each month of ``labels`` (everything before the first
    month included; ``YYYY-MM`` text sorts like time)."""
    total = sum(n for month, n in per_month.items() if month < labels[0])
    out = []
    for label in labels:
        total += per_month.get(label, 0)
        out.append(total)
    return out


# ── per department / per process ─────────────────────────────────────────────

def department_rows(known: dict[str, Any], order: Sequence[str], runs: Sequence[Run],
                    dept_of: dict[str, str], buckets: Sequence[str], period: Period,
                    published: dict[str, list[dict]], active_workers: set[str]
                    ) -> list[dict[str, Any]]:
    """One entry per department of ``order`` (a department with no run stays), ``known`` = the
    loaded packs ``{id: insights_tickets.Department}``; ``dept_of`` = workflow id → department id;
    ``published`` = department id → its published process rows. A department's digital workers =
    the active ones (``active_workers``) that own one of those processes."""
    mine: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        mine[dept_of[run.workflow_id]].append(run)
    out = []
    for dept in order:
        rows, wfs = mine[dept], published.get(dept, [])
        counts = tally(rows)
        grouped = by_bucket(rows, period, buckets)
        out.append({
            "id": dept, "name": known[dept].name if dept in known else UNASSIGNED_NAME,
            "has_dashboard": dept in known and known[dept].configured,
            "tenants": sorted({r.tenant_id for r in rows}),
            "workers": len({w["worker_id"] for w in wfs} & active_workers),
            "workflows": len(wfs), "runs": len(rows), "full_auto": counts[FULL_AUTO],
            "human": counts[HUMAN], "failed": counts[FAILED], "p50_s": p50_of(rows, "total_s"),
            "series": [len(grouped[b]) for b in buckets]})
    return out


def top_workflows(runs: Sequence[Run], wfs: dict[str, dict], dept_of: dict[str, str],
                  limit: int) -> list[dict[str, Any]]:
    """The ``limit`` processes with most runs (ties: name, id), with their outcomes and times."""
    mine: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        mine[run.workflow_id].append(run)
    ranked = sorted(mine, key=lambda wf: (-len(mine[wf]), str(wfs[wf]["name"]), wf))[:limit]
    out = []
    for wf in ranked:
        rows, counts = mine[wf], tally(mine[wf])
        out.append({"id": wf, "name": wfs[wf]["name"], "department": dept_of[wf],
                    "tenant": wfs[wf].get("tenant_id"), "runs": len(rows),
                    "full_auto": counts[FULL_AUTO], "human": counts[HUMAN],
                    "failed": counts[FAILED], "machine_p50_s": p50_of(rows, "machine_s"),
                    "wait_p50_s": p50_of(rows, "wait_s")})
    return out


def attention(published: Sequence[dict], runs: Sequence[Run], departments: Sequence[dict],
              known: Iterable[str], names: dict[str, str], min_runs: int, min_rate: float
              ) -> list[dict[str, Any]]:
    """"Cần chú ý" (R-8), deterministic: a published process with no run in the period; a
    department (a loaded pack) with no run; a process (``names`` = id → name) with at least
    ``min_runs`` runs of which ``min_rate`` or more failed."""
    mine: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        mine[run.workflow_id].append(run)
    out: list[dict[str, Any]] = [
        {"kind": "idle_workflow", "id": w["id"], "name": w["name"], "value": 0}
        for w in sorted(published, key=lambda w: (str(w["name"]), w["id"])) if w["id"] not in mine]
    packs = set(known)
    out += [{"kind": "idle_department", "id": d["id"], "name": d["name"], "value": 0}
            for d in departments if d["id"] in packs and d["runs"] == 0]
    flagged = []
    for wf, rows in mine.items():
        failed = sum(1 for r in rows if r.outcome == FAILED)
        if len(rows) >= min_runs and failed / len(rows) >= min_rate:
            flagged.append((wf, rate(failed, len(rows))))
    out += [{"kind": "high_error", "id": wf, "name": names.get(wf, wf), "value": value}
            for wf, value in sorted(flagged, key=lambda f: (-(f[1] or 0), f[0]))]
    return out


__all__ = ["FAILED", "FULL_AUTO", "GROWTH_MONTHS", "HUMAN", "OUTCOMES", "RUNNING", "Run",
           "UNASSIGNED", "UNASSIGNED_NAME", "attention", "by_bucket", "cumulative",
           "department_rows", "heatmap", "month_labels", "p50_of", "percentile", "rate",
           "series_blocks", "tally", "top_workflows"]
