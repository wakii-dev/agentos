"""ValueMetricsService — pure-compute, tenant-scoped ROI pipeline (R-01..R-05).

No HTTP knowledge. Construct with a ``store`` (PgStore) and an
:class:`AssumptionsProvider`. Every read goes through the parameterized,
tenant-scoped helpers in :mod:`value_queries`.

Metric definitions are the load-bearing contract — they are documented inline
(docstrings) and surfaced machine-readably via the /definitions API + the
:mod:`catalog` registry.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from . import ops_metrics, value_queries
from .catalog import MetricKey, catalog_as_dicts
from .value_compute import (
    _bucket_boundaries,
    _ms_to_s,
    _percentile,
    _to_float,
)

logger = logging.getLogger("agentos.runtime.metrics.value")

# DB-layer errors we tolerate when an optional table is absent (pre-migration).
# Narrowed from a bare ``except Exception`` so genuine bugs still surface (§4.1).
_db_error_types: list[type[BaseException]] = []
try:  # psycopg (Postgres) — always present for the real store.
    import psycopg as _psycopg
    _db_error_types.append(_psycopg.Error)
except ImportError:  # pragma: no cover - psycopg is a hard dependency in prod
    pass
_DB_ERRORS: tuple[type[BaseException], ...] = tuple(_db_error_types)

# Cold-start baseline: number of earliest runs whose p50 cycle-time seeds the
# baseline when no explicit one is configured (R-02 tier 2).
COLD_START_BASELINE_N = 10


@dataclass(frozen=True)
class AutomationRate:
    auto_steps: int
    decision_steps: int
    rate: float | None  # None when decision_steps == 0


@dataclass(frozen=True)
class EscalationStats:
    approvals_raised: int
    decision_steps: int
    rate: float | None  # None when decision_steps == 0
    approved: int = 0
    rejected: int = 0
    pending: int = 0
    avg_time_to_decide_ms: float | None = None


@dataclass(frozen=True)
class CycleTime:
    count: int
    p50_seconds: float | None
    p90_seconds: float | None
    p95_seconds: float | None
    mean_seconds: float | None
    baseline_seconds: float | None
    baseline_tier: str  # "explicit" | "cold_start" | "none"
    reduction: float | None  # (baseline - p50) / baseline, None when no baseline


#: Stable machine code (+ the legacy English text kept in ``warnings`` for old clients)
#: of every value-metrics warning. Clients translate the CODE (``warning_codes``), never
#: the text (#1676).
WARNING_ASSUMPTIONS_NOT_CONFIGURED = "assumptions_not_configured"
WARNING_TEXT = {WARNING_ASSUMPTIONS_NOT_CONFIGURED: "assumptions not configured"}


@dataclass(frozen=True)
class CostValue:
    cost_usd: float
    input_tokens: int
    output_tokens: int
    hours_saved: float | None
    value_usd: float | None
    net_value_usd: float | None
    roi_ratio: float | None
    assumptions: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)  # legacy text, one per code
    warning_codes: list[str] = field(default_factory=list)


# ── Assumptions (D1) ─────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Assumptions:
    """Snapshot of the ROI assumptions used for a single computation (D1).

    The values are captured at compute time so historical reports never shift
    when rates change. ``configured`` is False when the tenant has set NO ROI
    assumptions at all — in that case value_usd is propagated as None rather
    than fabricated (R-04 acceptance).
    """

    manual_minutes_per_step: float
    loaded_labor_rate_usd: float
    token_price_per_1k_usd: float
    configured: bool

    def as_dict(self) -> dict:
        return {
            "manual_minutes_per_step": self.manual_minutes_per_step,
            "loaded_labor_rate_usd": self.loaded_labor_rate_usd,
            "token_price_per_1k_usd": self.token_price_per_1k_usd,
            "configured": self.configured,
            "note": "estimate",
        }


class AssumptionsProvider:
    """Reads ROI assumptions from ``tenant_config`` with dev-only fallbacks.

    Keys (per tenant):
      * ``roi.manual_minutes_per_step`` (optionally ``roi.manual_minutes_per_step.<wf>``)
      * ``roi.loaded_labor_rate_usd``
      * ``roi.token_price_per_1k``

    When NONE of the keys are set for the tenant, ``configured`` is False so the
    service surfaces "assumptions not configured" instead of inventing a number.
    The defaults come from the central Settings object (no scattered os.environ).
    """

    def __init__(self, store: Any, *, defaults: dict | None = None):
        self._store = store
        d = defaults or {}
        # Defaults are sourced from Settings by the caller (config-driven). The
        # literals here are last-resort, dev-only, and only used as the *shape*
        # of a fallback — they never override a configured value.
        self._default_minutes = float(d.get("manual_minutes_per_step", 15.0))
        self._default_rate = float(d.get("loaded_labor_rate_usd", 25.0))
        self._default_token_price = float(d.get("token_price_per_1k", 0.003))

    def _read(self, tenant_id: str, key: str) -> str | None:
        sql = "SELECT value FROM tenant_config WHERE tenant_id = %s AND key = %s"
        try:
            with self._store._conn() as c:
                row = self._store._fetchone(c, sql, (tenant_id, key))
        except _DB_ERRORS:
            # tenant_config table absent (pre-migration) → treat as unconfigured.
            # Only DB-layer errors are swallowed; an unexpected error surfaces.
            return None
        if not row:
            return None
        rd = dict(row)
        val = rd.get("value")
        return val if val not in (None, "") else None

    def get(self, tenant_id: str, *, workflow_id: str | None = None) -> Assumptions:
        minutes_raw = None
        if workflow_id:
            minutes_raw = self._read(tenant_id, f"roi.manual_minutes_per_step.{workflow_id}")
        if minutes_raw is None:
            minutes_raw = self._read(tenant_id, "roi.manual_minutes_per_step")
        rate_raw = self._read(tenant_id, "roi.loaded_labor_rate_usd")
        token_raw = self._read(tenant_id, "roi.token_price_per_1k")

        configured = any(v is not None for v in (minutes_raw, rate_raw, token_raw))
        return Assumptions(
            manual_minutes_per_step=_to_float(minutes_raw, self._default_minutes),
            loaded_labor_rate_usd=_to_float(rate_raw, self._default_rate),
            token_price_per_1k_usd=_to_float(token_raw, self._default_token_price),
            configured=configured,
        )


class ValueMetricsService:
    """Compute McKinsey-style value metrics, tenant-scoped (R-01..R-05)."""

    def __init__(self, store: Any, assumptions_provider: AssumptionsProvider):
        self._store = store
        self._assumptions = assumptions_provider

    # ── R-01 automation ──────────────────────────────────────────────────
    def automation_rate(self, *, tenant_id: str, window: value_queries.Window,
                        workflow_id: str | None = None,
                        domain: str | None = None) -> AutomationRate:
        """automation_rate = auto_completed_steps / decision_steps.

        decision_steps = approval|worker steps + any step with an escalate/deny
        policy decision. auto_completed = completed with no approval raised and
        no escalate/deny. An approved approval step is NOT auto.
        """
        with ops_metrics.measure("automation_rate"):
            rows = value_queries.step_outcomes(
                self._store, tenant_id=tenant_id, window=window,
                workflow_id=workflow_id, domain=domain)
            decision = sum(1 for r in rows if r["is_decision"])
            auto = sum(1 for r in rows if r["is_decision"] and r["auto_completed"])
            rate = (auto / decision) if decision else None
            return AutomationRate(auto_steps=auto, decision_steps=decision, rate=rate)

    # ── R-03 escalation ──────────────────────────────────────────────────
    def escalation_rate(self, *, tenant_id: str, window: value_queries.Window,
                        workflow_id: str | None = None,
                        domain: str | None = None) -> EscalationStats:
        """escalation_rate = approvals_raised / decision_steps.

        Invariant: auto_steps + escalated_steps (+ other) <= decision_steps.
        """
        with ops_metrics.measure("escalation_rate"):
            rows = value_queries.step_outcomes(
                self._store, tenant_id=tenant_id, window=window,
                workflow_id=workflow_id, domain=domain)
            decision = sum(1 for r in rows if r["is_decision"])
            raised = sum(1 for r in rows if r["is_decision"] and r["escalated"])
            rate = (raised / decision) if decision else None
            stats = value_queries.approval_stats(
                self._store, tenant_id=tenant_id, window=window,
                workflow_id=workflow_id, domain=domain)
            return EscalationStats(
                approvals_raised=raised, decision_steps=decision, rate=rate,
                approved=stats["approved"], rejected=stats["rejected"],
                pending=stats["pending"],
                avg_time_to_decide_ms=stats["avg_time_to_decide_ms"])

    # ── R-02 cycle time ──────────────────────────────────────────────────
    def cycle_time(self, *, tenant_id: str, window: value_queries.Window,
                   workflow_id: str | None = None,
                   domain: str | None = None) -> CycleTime:
        """Run-duration percentiles + reduction vs baseline (3-tier precedence).

        Tier 1: explicit ``manual_cycle_time_ms`` in business_outcomes.
        Tier 2: cold-start p50 of the earliest COLD_START_BASELINE_N runs.
        Tier 3: none → reduction None.
        """
        with ops_metrics.measure("cycle_time"):
            durations = value_queries.run_durations_ms(
                self._store, tenant_id=tenant_id, window=window,
                workflow_id=workflow_id, domain=domain)
            p50 = _percentile(durations, 50)
            p90 = _percentile(durations, 90)
            p95 = _percentile(durations, 95)
            mean = (sum(durations) / len(durations)) if durations else None

            baseline_ms, tier = self._baseline_ms(
                tenant_id=tenant_id, window=window, workflow_id=workflow_id,
                domain=domain, current_p50_ms=p50, sample_count=len(durations))
            reduction = None
            if baseline_ms and baseline_ms > 0 and p50 is not None:
                reduction = (baseline_ms - p50) / baseline_ms
            return CycleTime(
                count=len(durations),
                p50_seconds=_ms_to_s(p50), p90_seconds=_ms_to_s(p90),
                p95_seconds=_ms_to_s(p95), mean_seconds=_ms_to_s(mean),
                baseline_seconds=_ms_to_s(baseline_ms), baseline_tier=tier,
                reduction=reduction)

    def _baseline_ms(self, *, tenant_id: str, window: value_queries.Window,
                     workflow_id: str | None, current_p50_ms: float | None,
                     sample_count: int, domain: str | None = None,
                     ) -> tuple[float | None, str]:
        explicit = value_queries.explicit_baseline_ms(
            self._store, tenant_id=tenant_id, workflow_id=workflow_id, domain=domain)
        if explicit is not None and explicit > 0:
            return explicit, "explicit"
        # Cold-start: p50 of the earliest N runs in the window. Only meaningful
        # once we have a few samples — otherwise reduction is not credible.
        if sample_count >= COLD_START_BASELINE_N:
            earliest = self._earliest_run_durations(
                tenant_id=tenant_id, window=window, workflow_id=workflow_id,
                domain=domain, limit=COLD_START_BASELINE_N)
            cs = _percentile(earliest, 50)
            if cs is not None and cs > 0:
                return cs, "cold_start"
        return None, "none"

    def _earliest_run_durations(self, *, tenant_id: str, window: value_queries.Window,
                                workflow_id: str | None, limit: int,
                                domain: str | None = None) -> list[float]:
        rows = value_queries.run_started_rows(
            self._store, tenant_id=tenant_id, window=window,
            workflow_id=workflow_id, domain=domain)
        rows = [r for r in rows if r.get("finished_at") and (r.get("status") == "succeeded")]
        rows.sort(key=lambda r: str(r.get("started_at") or ""))
        out: list[float] = []
        for r in rows[:limit]:
            d = value_queries._duration_ms(r.get("started_at"), r.get("finished_at"))
            if d is not None and d >= 0:
                out.append(d)
        return out

    # ── R-04 cost / value ────────────────────────────────────────────────
    def cost_value(self, *, tenant_id: str, window: value_queries.Window,
                   workflow_id: str | None = None,
                   domain: str | None = None,
                   automation: AutomationRate | None = None) -> CostValue:
        """Token cost → labor-hours saved → value_usd → net/ROI.

        When the tenant has not configured assumptions, value_usd / hours_saved /
        net / roi are None and a warning is attached — never fabricated.
        """
        with ops_metrics.measure("cost_value"):
            assumptions = self._assumptions.get(tenant_id, workflow_id=workflow_id)
            usage = value_queries.token_usage(
                self._store, tenant_id=tenant_id, window=window,
                workflow_id=workflow_id, domain=domain)
            total_tokens = usage["input_tokens"] + usage["output_tokens"]
            cost_usd = (total_tokens / 1000.0) * assumptions.token_price_per_1k_usd

            if automation is None:
                automation = self.automation_rate(
                    tenant_id=tenant_id, window=window,
                    workflow_id=workflow_id, domain=domain)

            codes: list[str] = []
            hours_saved = value_usd = net_value = roi = None
            if assumptions.configured:
                hours_saved = automation.auto_steps * assumptions.manual_minutes_per_step / 60.0
                value_usd = hours_saved * assumptions.loaded_labor_rate_usd
                net_value = value_usd - cost_usd
                roi = (value_usd / cost_usd) if cost_usd > 0 else None
            else:
                codes.append(WARNING_ASSUMPTIONS_NOT_CONFIGURED)

            return CostValue(
                cost_usd=round(cost_usd, 4),
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                hours_saved=round(hours_saved, 3) if hours_saved is not None else None,
                value_usd=round(value_usd, 2) if value_usd is not None else None,
                net_value_usd=round(net_value, 2) if net_value is not None else None,
                roi_ratio=round(roi, 3) if roi is not None else None,
                assumptions=assumptions.as_dict(),
                warnings=[WARNING_TEXT[c] for c in codes], warning_codes=codes)

    # ── Summary (R-08) ───────────────────────────────────────────────────
    def summary(self, *, tenant_id: str, window: value_queries.Window,
                workflow_id: str | None = None,
                domain: str | None = None) -> dict:
        """Combined 4-metric summary for the window/scope (R-08 /summary)."""
        automation = self.automation_rate(
            tenant_id=tenant_id, window=window, workflow_id=workflow_id, domain=domain)
        escalation = self.escalation_rate(
            tenant_id=tenant_id, window=window, workflow_id=workflow_id, domain=domain)
        cycle = self.cycle_time(
            tenant_id=tenant_id, window=window, workflow_id=workflow_id, domain=domain)
        cost = self.cost_value(
            tenant_id=tenant_id, window=window, workflow_id=workflow_id,
            domain=domain, automation=automation)
        return {
            "tenant_id": tenant_id,
            "window": {"from": window[0], "to": window[1]},
            "workflow_id": workflow_id,
            "domain": domain,
            "automation": {
                "auto_steps": automation.auto_steps,
                "decision_steps": automation.decision_steps,
                "rate": automation.rate,
            },
            "escalation": {
                "approvals_raised": escalation.approvals_raised,
                "decision_steps": escalation.decision_steps,
                "rate": escalation.rate,
                "approved": escalation.approved,
                "rejected": escalation.rejected,
                "pending": escalation.pending,
                "avg_time_to_decide_ms": escalation.avg_time_to_decide_ms,
            },
            "cycle_time": {
                "count": cycle.count,
                "p50_seconds": cycle.p50_seconds,
                "p90_seconds": cycle.p90_seconds,
                "p95_seconds": cycle.p95_seconds,
                "mean_seconds": cycle.mean_seconds,
                "baseline_seconds": cycle.baseline_seconds,
                "baseline_tier": cycle.baseline_tier,
                "reduction": cycle.reduction,
            },
            "cost_value": {
                "cost_usd": cost.cost_usd,
                "input_tokens": cost.input_tokens,
                "output_tokens": cost.output_tokens,
                "hours_saved": cost.hours_saved,
                "value_usd": cost.value_usd,
                "net_value_usd": cost.net_value_usd,
                "roi_ratio": cost.roi_ratio,
            },
            "assumptions": cost.assumptions,
            "warnings": cost.warnings,
            "warning_codes": cost.warning_codes,
        }

    # ── R-05 trend ───────────────────────────────────────────────────────
    def trend(self, *, tenant_id: str, window: value_queries.Window,
              bucket: str = "day", metric: str = MetricKey.AUTOMATION_RATE.value,
              workflow_id: str | None = None) -> dict:
        """Time-bucketed series for a single metric (R-05).

        Bucket boundaries are computed in Asia/Ho_Chi_Minh. Empty buckets are
        emitted explicitly (value None) so the chart never collapses gaps.
        """
        with ops_metrics.measure("trend"):
            if bucket not in ("day", "week", "month"):
                raise ValueError("bucket must be day|week|month")
            if metric not in _TREND_METRICS:
                raise ValueError(f"unsupported trend metric: {metric}")
            boundaries = _bucket_boundaries(window[0], window[1], bucket)
            series = []
            for b_start, b_end, label in boundaries:
                sub = (b_start, b_end)
                series.append({"bucket": label, "value": self._point(metric, tenant_id, sub, workflow_id)})
            return {"metric": metric, "bucket": bucket, "tenant_id": tenant_id,
                    "workflow_id": workflow_id, "series": series}

    def _point(self, metric: str, tenant_id: str, window: value_queries.Window,
               workflow_id: str | None) -> float | None:
        if metric == MetricKey.AUTOMATION_RATE.value:
            return self.automation_rate(tenant_id=tenant_id, window=window, workflow_id=workflow_id).rate
        if metric == MetricKey.ESCALATION_RATE.value:
            return self.escalation_rate(tenant_id=tenant_id, window=window, workflow_id=workflow_id).rate
        if metric == MetricKey.CYCLE_TIME_P50_SECONDS.value:
            return self.cycle_time(tenant_id=tenant_id, window=window, workflow_id=workflow_id).p50_seconds
        if metric in (MetricKey.NET_VALUE_USD.value, MetricKey.VALUE_USD.value, MetricKey.COST_USD.value):
            cv = self.cost_value(tenant_id=tenant_id, window=window, workflow_id=workflow_id)
            return {MetricKey.NET_VALUE_USD.value: cv.net_value_usd,
                    MetricKey.VALUE_USD.value: cv.value_usd,
                    MetricKey.COST_USD.value: cv.cost_usd}[metric]
        return None  # pragma: no cover - guarded by _TREND_METRICS

    # ── R-07 breakdown ───────────────────────────────────────────────────
    def breakdown(self, *, tenant_id: str, window: value_queries.Window,
                  group_by: str = "workflow_id") -> dict:
        """Per-flow or per-domain breakdown sorted by net_value (R-07)."""
        with ops_metrics.measure("breakdown"):
            if group_by not in ("workflow_id", "domain"):
                raise ValueError("group_by must be workflow_id|domain")
            rows = value_queries.run_started_rows(
                self._store, tenant_id=tenant_id, window=window)
            keys = sorted({(r.get(group_by) or "—") for r in rows})
            groups = []
            for key in keys:
                real = key if key != "—" else None
                wf = real if group_by == "workflow_id" else None
                dom = real if group_by == "domain" else None
                summary = self.summary(
                    tenant_id=tenant_id, window=window, workflow_id=wf, domain=dom)
                groups.append({
                    "group": key,
                    "automation_rate": summary["automation"]["rate"],
                    "escalation_rate": summary["escalation"]["rate"],
                    "cycle_time_p50_seconds": summary["cycle_time"]["p50_seconds"],
                    "net_value_usd": summary["cost_value"]["net_value_usd"],
                    "cost_usd": summary["cost_value"]["cost_usd"],
                })
            groups.sort(key=lambda g: (g["net_value_usd"] is None, -(g["net_value_usd"] or 0)))
            return {"tenant_id": tenant_id, "group_by": group_by, "groups": groups}

    def definitions(self) -> dict:
        """Machine-readable metric definitions + catalog (R-08 /definitions)."""
        return {"metrics": catalog_as_dicts(),
                "baseline_tiers": ["explicit", "cold_start", "none"],
                "cold_start_n": COLD_START_BASELINE_N}


_TREND_METRICS = {
    MetricKey.AUTOMATION_RATE.value,
    MetricKey.ESCALATION_RATE.value,
    MetricKey.CYCLE_TIME_P50_SECONDS.value,
    MetricKey.NET_VALUE_USD.value,
    MetricKey.VALUE_USD.value,
    MetricKey.COST_USD.value,
}
