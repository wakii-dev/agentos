"""Read-only SQL that measures the five R-29 product metrics (P-1…P-5, T-40).

Companion to :mod:`services.runtime.metrics.product_funnel`, which owns the ``P-n``
identities, series names and targets. This module is the *measurement*: one reader
per metric, every one parameterized, every one tenant-scoped, none of them writing
anything. The two *funnel hôm nay* baseline items (P-6, P-7) live in
:mod:`.product_funnel_baseline`; shared plumbing in :mod:`.product_funnel_sql`.

Khuôn: :mod:`services.runtime.metrics.value_queries` — take a live ``Store``, probe
for schema drift instead of assuming it, aggregate in SQL, return plain values.
PostgreSQL only (rules §5), ``psycopg`` via ``store._conn()``, no ORM.

Availability (verified against the live v3 schema, 2026-10-16)
-------------------------------------------------------------
``edge_devices``, ``issues``, ``runs``, ``run_steps.device_id`` and the ``degraded``
member of ``chk_run_steps_status`` all exist, so P-1, P-3, P-4a and P-4b measure for
real today. ``intent_event`` (SDD ch.3.3, owned by T-15) does **not** exist yet, so
P-2 falls back to a labelled proxy and P-5 reports *unavailable with a reason* rather
than ``0`` (rules §0 invariant 4).
"""
from __future__ import annotations

from typing import Any

from services.runtime.ai.kb_clarify import ASK_BACK_VERDICTS

from .product_funnel import (
    MetricSample,
    ProductMetricId,
    SampleSource,
    Window,
    unavailable,
)
from .product_funnel_baseline import manual_uploads_per_week, recordings_otp_blocked_ratio
from .product_funnel_sql import (
    RUN_TENANT,
    as_int,
    col,
    median,
    ratio_sample,
    run_count,
    table_exists,
)


# ── P-1 · linked machines active this week ──────────────────────────────────


def edge_devices_active_weekly(store: Any, *, tenant_id: str, window: Window) -> MetricSample:
    """P-1 — linked machines that reported in during the window.

    ``status='active'`` excludes pending pairings and revoked/expired credentials, so
    the number means "machines that could actually run a step", not "rows ever
    created". The ≥ 60 % target is a ratio against the pilot cohort, and the cohort is
    an operator input (OQ-25) — so the series stays a COUNT and the division happens
    in the report / dashboard. That way the exporter never needs a guessed cohort
    size, and a wrong cohort can be corrected without re-measuring.
    """
    if not table_exists(store, "edge_devices"):
        return unavailable(
            ProductMetricId.ADOPTION_WORKSTATION, "bảng chưa có: edge_devices"
        )
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT COUNT(DISTINCT device_id) AS n FROM edge_devices "
            "WHERE tenant_id = %s AND status = 'active' "
            "AND last_seen_at >= %s AND last_seen_at < %s",
            (tenant_id, window[0], window[1]),
        )
    n = as_int(row, "n")
    return MetricSample(
        metric_id=ProductMetricId.ADOPTION_WORKSTATION,
        value=float(n),
        available=True,
        source=SampleSource.DB,
        note="edge_devices.status='active' + last_seen_at trong cửa sổ",
        sample_size=n,
    )


# ── P-2 · time to the first published personal workflow ─────────────────────

# Real definition: the user's first "I want a new piece of work" turn → that same
# user's first published personal workflow version.
_TTFW_REAL = """
WITH first_intent AS (
    SELECT principal_sub AS sub, MIN(created_at) AS intent_at
    FROM intent_event
    WHERE tenant_id = %s AND created_at >= %s AND created_at < %s
    GROUP BY principal_sub
), first_pub AS (
    SELECT w.owner_sub AS sub, MIN(wv.published_at) AS published_at
    FROM workflow_versions wv
    JOIN workflows w ON w.id = wv.workflow_id
    WHERE COALESCE(w.tenant_id, '') = %s AND w.visibility = 'personal'
    GROUP BY w.owner_sub
)
SELECT EXTRACT(EPOCH FROM (p.published_at - i.intent_at)) AS seconds
FROM first_intent i
JOIN first_pub p ON p.sub = i.sub
WHERE p.published_at >= i.intent_at
"""

# Proxy: start the clock at the moment the personal workflow row was created (the
# earliest durable trace of "the user started") instead of the intent turn. Ranked so
# each owner contributes exactly their FIRST publish — "time to first", not "time to
# every".
_TTFW_PROXY = """
WITH ranked AS (
    SELECT w.owner_sub AS sub, w.created_at AS created_at, wv.published_at AS published_at,
           ROW_NUMBER() OVER (PARTITION BY w.owner_sub ORDER BY wv.published_at ASC) AS rn
    FROM workflow_versions wv
    JOIN workflows w ON w.id = wv.workflow_id
    WHERE COALESCE(w.tenant_id, '') = %s AND w.visibility = 'personal'
      AND COALESCE(w.owner_sub, '') <> ''
      AND wv.published_at >= %s AND wv.published_at < %s
)
SELECT EXTRACT(EPOCH FROM (published_at - created_at)) AS seconds
FROM ranked
WHERE rn = 1 AND published_at >= created_at
"""


def time_to_first_workflow(store: Any, *, tenant_id: str, window: Window) -> MetricSample:
    """P-2 — seconds from "I want a new piece of work" to the first published one.

    Real definition (SDD §10.3): ``intent_event.created_at`` → the same user's first
    ``workflow_versions.published_at``. Until T-15 lands ``intent_event`` we measure
    the same *behaviour* from the step that does exist — when the personal workflow
    row was created — and label the sample ``proxy`` so the baseline number is never
    read as the real series.

    ``value`` is the p50 (the quantity R-29 puts the 30-minute target on); the raw
    per-user durations ride along in ``values`` so the exporter can publish a real
    histogram instead of a pre-aggregated point.
    """
    if table_exists(store, "intent_event"):
        sql, params = _TTFW_REAL, (tenant_id, window[0], window[1], tenant_id)
        source = SampleSource.DB
        note = "intent_event.created_at → publish đầu tiên"
    else:
        sql, params = _TTFW_PROXY, (tenant_id, window[0], window[1])
        source = SampleSource.PROXY
        note = "proxy: workflows.created_at → publish đầu tiên (intent_event chưa có)"
    with store._conn() as c:
        rows = store._fetchall(c, sql, params)
    seconds = [float(s) for s in (col(r, "seconds") for r in rows) if s is not None]
    if not seconds:
        return unavailable(
            ProductMetricId.TIME_TO_FIRST_WORKFLOW,
            f"{note} — không user nào phát hành quy trình cá nhân trong cửa sổ",
        )
    return MetricSample(
        metric_id=ProductMetricId.TIME_TO_FIRST_WORKFLOW,
        value=median(seconds),
        available=True,
        source=source,
        note=f"{note} — p50 trên {len(seconds)} user",
        sample_size=len(seconds),
        values=tuple(seconds),
    )


# ── P-3 · reported issues per 100 runs ──────────────────────────────────────


def issues_per_100_runs(store: Any, *, tenant_id: str, window: Window) -> MetricSample:
    """P-3 — reported issues ÷ runs × 100, i.e. R-23's "Báo sai" loop made measurable.

    The target is a *trend* ("two consecutive weeks down"), not a level, so the reader
    returns the level and the comparison lives in the report / dashboard.
    """
    if not table_exists(store, "issues"):
        return unavailable(ProductMetricId.ISSUES_PER_100_RUNS, "bảng chưa có: issues")
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT COUNT(*) AS n FROM issues "
            "WHERE tenant_id = %s AND created_at >= %s AND created_at < %s",
            (tenant_id, window[0], window[1]),
        )
    issues_n = as_int(row, "n")
    runs_n = run_count(store, tenant_id=tenant_id, window=window)
    if runs_n <= 0:
        return unavailable(
            ProductMetricId.ISSUES_PER_100_RUNS, "không có run trong cửa sổ (mẫu số = 0)"
        )
    return MetricSample(
        metric_id=ProductMetricId.ISSUES_PER_100_RUNS,
        value=issues_n * 100.0 / runs_n,
        available=True,
        source=SampleSource.DB,
        note=f"{issues_n} issue / {runs_n} run",
        sample_size=runs_n,
    )


# ── P-4a / P-4b · work that happens on the user's machine ───────────────────


def runs_with_device_step_ratio(store: Any, *, tenant_id: str, window: Window) -> MetricSample:
    """P-4a — share of runs with ≥ 1 step executed on a linked machine.

    ``run_steps.device_id`` is a typed column in the v3 schema (ch.5), so this is a
    real measurement from day one: no JSON digging, no step-type guessing. ``EXISTS``
    (not a join) keeps it one run = one row, so a run with five machine steps does not
    count five times.
    """
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT COUNT(*) AS total, "
            "COUNT(*) FILTER (WHERE EXISTS ("
            "  SELECT 1 FROM run_steps rs "
            "  WHERE rs.run_id = r.run_id AND rs.device_id IS NOT NULL)) AS with_device "
            f"FROM runs r WHERE {RUN_TENANT} = %s "
            "AND r.started_at >= %s AND r.started_at < %s",
            (tenant_id, window[0], window[1]),
        )
    return ratio_sample(
        ProductMetricId.RUNS_WITH_DEVICE_STEP,
        as_int(row, "with_device", 1),
        as_int(row, "total", 0),
        source=SampleSource.DB,
        note="runs có ≥1 run_steps.device_id IS NOT NULL",
    )


def device_steps_degraded_ratio(store: Any, *, tenant_id: str, window: Window) -> MetricSample:
    """P-4b — share of machine steps that end ``degraded``.

    ``degraded`` is a legal ``run_steps.status`` in v3 (``migrations/_status_vocab``):
    the step fell back off the user's machine and the run continued in a resolvable
    state. Scoped to steps that actually targeted a machine, so a tenant with no edge
    work reports *unavailable* instead of a flattering 0 %.
    """
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT COUNT(*) AS total, "
            "COUNT(*) FILTER (WHERE rs.status = 'degraded') AS degraded "
            "FROM run_steps rs JOIN runs r ON r.run_id = rs.run_id "
            f"WHERE {RUN_TENANT} = %s AND rs.device_id IS NOT NULL "
            "AND rs.started_at >= %s AND rs.started_at < %s",
            (tenant_id, window[0], window[1]),
        )
    return ratio_sample(
        ProductMetricId.DEVICE_STEPS_DEGRADED,
        as_int(row, "degraded", 1),
        as_int(row, "total", 0),
        source=SampleSource.DB,
        note="run_steps(device_id IS NOT NULL).status='degraded'",
    )


# ── P-5 · how often the gateway has to ask back ─────────────────────────────


def intent_clarify_ratio(store: Any, *, tenant_id: str, window: Window) -> MetricSample:
    """P-5 — share of turns that had to ask the user to clarify.

    Real source is ``intent_event.decision='clarify'`` (SDD ch.3.3). Until T-15 lands
    that table we measure the same behaviour on the conversational surface that does
    exist: assistant turns in ``kb_message`` whose verdict is an *ask-back*
    (:data:`services.runtime.ai.kb_clarify.ASK_BACK_VERDICTS` — the canonical tuple,
    imported rather than re-listed) over all assistant turns carrying a verdict.
    Labelled ``proxy``: it is not R-29(e) until the gateway writes its own events.
    """
    if table_exists(store, "intent_event"):
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT COUNT(*) AS total, "
                "COUNT(*) FILTER (WHERE decision = 'clarify') AS clarify "
                "FROM intent_event "
                "WHERE tenant_id = %s AND created_at >= %s AND created_at < %s",
                (tenant_id, window[0], window[1]),
            )
        return ratio_sample(
            ProductMetricId.INTENT_CLARIFY,
            as_int(row, "clarify", 1),
            as_int(row, "total", 0),
            source=SampleSource.DB,
            note="intent_event.decision='clarify'",
        )
    if not table_exists(store, "kb_message"):
        return unavailable(
            ProductMetricId.INTENT_CLARIFY, "bảng chưa có: intent_event, kb_message"
        )
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT COUNT(*) AS total, "
            "COUNT(*) FILTER (WHERE verdict = ANY(%s)) AS clarify "
            "FROM kb_message WHERE tenant_id = %s AND role = 'assistant' "
            "AND verdict IS NOT NULL AND created_at >= %s AND created_at < %s",
            (list(ASK_BACK_VERDICTS), tenant_id, window[0], window[1]),
        )
    return ratio_sample(
        ProductMetricId.INTENT_CLARIFY,
        as_int(row, "clarify", 1),
        as_int(row, "total", 0),
        source=SampleSource.PROXY,
        note=f"proxy: kb_message.verdict ∈ {ASK_BACK_VERDICTS} (intent_event chưa có)",
    )


# ── orchestration ───────────────────────────────────────────────────────────

#: Reader per metric id — the ONE dispatch table both the exporter and the baseline
#: script iterate, so the two can never measure a different set (the drift that makes
#: a dashboard disagree with a report).
READERS: dict[ProductMetricId, Any] = {
    ProductMetricId.ADOPTION_WORKSTATION: edge_devices_active_weekly,
    ProductMetricId.TIME_TO_FIRST_WORKFLOW: time_to_first_workflow,
    ProductMetricId.ISSUES_PER_100_RUNS: issues_per_100_runs,
    ProductMetricId.RUNS_WITH_DEVICE_STEP: runs_with_device_step_ratio,
    ProductMetricId.DEVICE_STEPS_DEGRADED: device_steps_degraded_ratio,
    ProductMetricId.INTENT_CLARIFY: intent_clarify_ratio,
    ProductMetricId.MANUAL_UPLOADS_PER_WEEK: manual_uploads_per_week,
    ProductMetricId.RECORDINGS_OTP_BLOCKED: recordings_otp_blocked_ratio,
}


def measure_all(
    store: Any, *, tenant_id: str, window: Window
) -> dict[ProductMetricId, MetricSample]:
    """Measure every ``P-n`` for one tenant, in catalog order.

    A reader that raises is NOT swallowed — a broken query must fail loud here so it
    gets fixed, rather than quietly turning into a missing panel. Whether a *scrape*
    may degrade is a separate decision, made by the exporter (``/metrics`` must never
    500 because of a measurement fault).
    """
    return {
        metric_id: reader(store, tenant_id=tenant_id, window=window)
        for metric_id, reader in READERS.items()
    }


__all__ = [
    "READERS",
    "device_steps_degraded_ratio",
    "edge_devices_active_weekly",
    "intent_clarify_ratio",
    "issues_per_100_runs",
    "measure_all",
    "runs_with_device_step_ratio",
    "time_to_first_workflow",
]
