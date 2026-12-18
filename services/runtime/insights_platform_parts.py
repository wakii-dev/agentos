"""The pure part of the platform summary (spec platform-overview-dashboard §Design; R-3…R-8, R-12): the
GROUP rows ``insights_platform_sql.SUMMARY_SQL`` returns (one row per period, bucket, process,
department … — never one per run) in, the numbers of the screen out. No statement here, no store.

Own file to keep ``insights_platform`` under its 500-LOC budget. The outcome of a run is decided
ONCE (``insights_platform.outcome_of`` in Python, the same status sets in SQL); every number below
counts those outcomes. The bucket granularity (R-12 b) lives here, next to ``Period``, so the
ticket dashboard's periods are untouched.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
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

# ── the bucket granularity (R-12 b) ──────────────────────────────────────────

HOUR, DAY, WEEK, MONTH = "hour", "day", "week", "month"
GRANULARITIES = (HOUR, DAY, WEEK, MONTH)
#: A period of at most this many days is by day; at most ``WEEK_MAX_DAYS`` by week (Monday
#: start); longer by month. ``today`` (an hourly period) is by hour.
DAY_MAX_DAYS, WEEK_MAX_DAYS = 92, 731
#: ``granularity`` → (``date_trunc`` unit, ``to_char`` format) of the bucket key in SQL; the keys
#: are ``YYYY-MM-DDTHH:00`` (hour), ``YYYY-MM-DD`` (day; week = its Monday), ``YYYY-MM`` (month).
_SQL_KEY = {HOUR: ("hour", 'YYYY-MM-DD"T"HH24:MI'), DAY: ("day", "YYYY-MM-DD"),
            WEEK: ("week", "YYYY-MM-DD"), MONTH: ("month", "YYYY-MM")}


def granularity_of(period: Period) -> str:
    """The bucket granularity of a period: hour / day / week / month."""
    if period.hourly:
        return HOUR
    days = (period.last - period.first).days + 1
    if days <= DAY_MAX_DAYS:
        return DAY
    return WEEK if days <= WEEK_MAX_DAYS else MONTH


def bucket_params(granularity: str) -> dict[str, str]:
    """The SQL parameters (``unit``, ``fmt``) that make ``SUMMARY_SQL`` key a run's bucket."""
    unit, fmt = _SQL_KEY[granularity]
    return {"unit": unit, "fmt": fmt}


def bucket_keys(period: Period, granularity: str, now: datetime) -> list[str]:
    """Every bucket of the period that has begun by ``now``, oldest first, keyed like the SQL.
    A week is named by its Monday (the first may begin before the period), a month by ``YYYY-MM``;
    hour and day are ``Period.buckets``."""
    if granularity not in GRANULARITIES:
        raise ValueError(f"unknown granularity {granularity!r}")
    if granularity in (HOUR, DAY):
        return period.buckets(now)
    if period.start > now:
        return []
    last = min(period.last, now.astimezone(TZ).date())
    out: list[str] = []
    if granularity == WEEK:
        day: date = period.first - timedelta(days=period.first.weekday())
        while day <= last:
            out.append(day.isoformat())
            day += timedelta(days=7)
        return out
    year, month = period.first.year, period.first.month
    while (year, month) <= (last.year, last.month):
        out.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


# ── small statistics ─────────────────────────────────────────────────────────

def percentile(values: Iterable[float | None], q: float) -> float | None:
    """The ``q`` quantile (0–1) with linear interpolation — the definition SQL's
    ``percentile_cont`` follows (the tests hold the two together); ``None`` for no value, so
    "no data" is never shown as 0."""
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


def _secs(value: Any) -> float | None:
    return None if value is None else round(float(value), SECONDS_DIGITS)


# ── the group rows ───────────────────────────────────────────────────────────

Row = dict[str, Any]
#: The ``kind`` of a group row: what ``SUMMARY_SQL`` grouped it by.
KINDS = frozenset({"period", "workflow", "bucket", "dept", "dept_bucket", "dept_tenant", "heat"})
#: A group that has no row (no run in it): zero everywhere, "no data" for the times.
EMPTY: Row = {"n": 0, FULL_AUTO: 0, HUMAN: 0, FAILED: 0, RUNNING: 0, "unknown": 0, "orphans": 0,
              "workers": 0, "total_q": None, "machine_q": None, "wait_q": None}


def split(rows: Iterable[Row]) -> dict[str, list[Row]]:
    """The group rows by ``kind`` (every kind present); a kind this module does not know raises."""
    out: dict[str, list[Row]] = {k: [] for k in KINDS}
    for row in rows:
        out[row["kind"]].append(row)
    return out


def period_pair(rows: Iterable[Row]) -> tuple[Row, Row]:
    """``(current, previous)`` of the ``period`` rows (a period with no run has no row)."""
    by = {bool(r["cur"]): r for r in rows}
    return by.get(True, EMPTY), by.get(False, EMPTY)


def tally(row: Row) -> dict[str, int]:
    """``{outcome: count}`` of a group, every outcome present."""
    return {o: int(row[o]) for o in OUTCOMES}


def p50_total(row: Row) -> float | None:
    return _secs(row["total_q"][0]) if row["total_q"] else None


def p90_total(row: Row) -> float | None:
    return _secs(row["total_q"][1]) if row["total_q"] else None


def p50_machine(row: Row) -> float | None:
    return _secs(row["machine_q"])


def p50_wait(row: Row) -> float | None:
    return _secs(row["wait_q"])


def by_bucket(rows: Iterable[Row], buckets: Sequence[str]) -> dict[str, Row]:
    """``{bucket: group}``. A group outside the buckets is a bug of the caller (the SQL and
    ``bucket_keys`` disagree) and raises ``KeyError`` — never dropped."""
    out = {r["b"]: r for r in rows}
    stray = sorted(set(out) - set(buckets))
    if stray:
        raise KeyError(f"runs in bucket(s) {stray} outside the period's buckets")
    return out


# ── the screen's series ──────────────────────────────────────────────────────

def series_blocks(buckets: Sequence[str], grouped: dict[str, Row]) -> dict[str, Any]:
    """The per-bucket numbers: run counts, the three rates and the time series."""
    rows = [grouped.get(b, EMPTY) for b in buckets]
    return {
        "runs": [r["n"] for r in rows],
        "full_auto_rate": [rate(r[FULL_AUTO], r["n"]) for r in rows],
        "error_rate": [rate(r[FAILED], r["n"]) for r in rows],
        "duration": [p50_total(r) for r in rows],
        "runs_by_bucket": [{"bucket": b, **tally(r)} for b, r in zip(buckets, rows)],
        "timing_by_bucket": [{"bucket": b, "machine_p50_s": p50_machine(r),
                              "wait_p50_s": p50_wait(r), "total_p90_s": p90_total(r)}
                             for b, r in zip(buckets, rows)]}


def heatmap(rows: Iterable[Row]) -> list[list[int]]:
    """Runs by weekday (0 = Monday) × hour of start, in Asia/Ho_Chi_Minh (R-7)."""
    grid = [[0] * HEATMAP_HOURS for _ in range(HEATMAP_DAYS)]
    for row in rows:
        grid[row["dow"]][row["hr"]] += row["n"]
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

def department_rows(known: dict[str, Any], order: Sequence[str], groups: dict[str, list[Row]],
                    buckets: Sequence[str], published: dict[str, list[dict]],
                    active_workers: set[str]) -> list[dict[str, Any]]:
    """One entry per department of ``order`` (a department with no run stays), ``known`` = the
    loaded packs ``{id: insights_tickets.Department}``; ``groups`` = :func:`split` of the SQL
    rows; ``published`` = department id → its published process rows. A department's digital
    workers = the active ones (``active_workers``) that own one of those processes. A group of a
    department outside ``order`` raises ``KeyError``."""
    dept = {r["cdept"]: r for r in groups["dept"]}
    in_bucket = {(r["cdept"], r["b"]): r for r in groups["dept_bucket"]}
    tenants: dict[str, set[str]] = defaultdict(set)
    for r in groups["dept_tenant"]:
        tenants[r["cdept"]].add(r["ctenant"])
    stray = sorted({*dept, *tenants, *(d for d, _ in in_bucket)} - set(order))
    if stray:
        raise KeyError(f"runs of department(s) {stray} outside the departments of the summary")
    out = []
    for d in order:
        row, wfs = dept.get(d, EMPTY), published.get(d, [])
        out.append({
            "id": d, "name": known[d].name if d in known else UNASSIGNED_NAME,
            "has_dashboard": d in known and known[d].configured,
            "tenants": sorted(tenants.get(d, ())),
            "workers": len({w["worker_id"] for w in wfs} & active_workers),
            "workflows": len(wfs), "runs": row["n"], "full_auto": row[FULL_AUTO],
            "human": row[HUMAN], "failed": row[FAILED], "p50_s": p50_total(row),
            "series": [in_bucket.get((d, b), EMPTY)["n"] for b in buckets]})
    return out


def top_workflows(per_wf: dict[str, Row], wfs: dict[str, dict], dept_of: dict[str, str],
                  limit: int) -> list[dict[str, Any]]:
    """The ``limit`` processes with most runs (ties: name, id), with their outcomes and times;
    ``per_wf`` = process id → its group of the current period."""
    ranked = sorted(per_wf, key=lambda wf: (-per_wf[wf]["n"], str(wfs[wf]["name"]), wf))[:limit]
    return [{"id": wf, "name": wfs[wf]["name"], "department": dept_of[wf],
             "tenant": wfs[wf].get("tenant_id"), "runs": per_wf[wf]["n"],
             "full_auto": per_wf[wf][FULL_AUTO], "human": per_wf[wf][HUMAN],
             "failed": per_wf[wf][FAILED], "machine_p50_s": p50_machine(per_wf[wf]),
             "wait_p50_s": p50_wait(per_wf[wf])} for wf in ranked]


def attention(published: Sequence[dict], per_wf: dict[str, Row], departments: Sequence[dict],
              known: Iterable[str], names: dict[str, str], min_runs: int, min_rate: float
              ) -> list[dict[str, Any]]:
    """"Cần chú ý" (R-8), deterministic: a published process with no run in the period; a
    department (a loaded pack) with no run; a process (``names`` = id → name) with at least
    ``min_runs`` runs of which ``min_rate`` or more failed. ``per_wf`` = process id → its group
    of the current period (a process with no run has none)."""
    out: list[dict[str, Any]] = [
        {"kind": "idle_workflow", "id": w["id"], "name": w["name"], "value": 0}
        for w in sorted(published, key=lambda w: (str(w["name"]), w["id"])) if w["id"] not in per_wf]
    packs = set(known)
    out += [{"kind": "idle_department", "id": d["id"], "name": d["name"], "value": 0}
            for d in departments if d["id"] in packs and d["runs"] == 0]
    flagged = [(wf, rate(row[FAILED], row["n"])) for wf, row in per_wf.items()
               if row["n"] >= min_runs and row[FAILED] / row["n"] >= min_rate]
    out += [{"kind": "high_error", "id": wf, "name": names.get(wf, wf), "value": value}
            for wf, value in sorted(flagged, key=lambda f: (-(f[1] or 0), f[0]))]
    return out


__all__ = ["DAY", "EMPTY", "FAILED", "FULL_AUTO", "GRANULARITIES", "GROWTH_MONTHS", "HOUR", "HUMAN",
           "KINDS", "MONTH", "OUTCOMES", "RUNNING", "UNASSIGNED", "UNASSIGNED_NAME", "WEEK",
           "attention", "bucket_keys", "bucket_params", "by_bucket", "cumulative", "department_rows",
           "granularity_of", "heatmap", "month_labels", "p50_machine", "p50_total", "p50_wait",
           "p90_total", "percentile", "period_pair", "rate", "series_blocks", "split", "tally",
           "top_workflows"]
