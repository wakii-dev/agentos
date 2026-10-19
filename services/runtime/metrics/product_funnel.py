"""Product-funnel metric identity — the ``P-n`` registry behind R-29 / T-40.

Closes board finding **B-P0-6** ("no product metrics, no plan with milestones") by
giving every number a *name*, a *source*, a *target* and a *milestone*, in ONE
place. Three consumers read this registry and nothing re-declares it:

* :mod:`services.runtime.metrics.product_funnel_queries` — measures each ``P-n``
  on the real database (read-only SQL).
* :mod:`services.runtime.metrics.product_funnel_exporter` — publishes the six
  ``agentos_*`` series on ``/metrics``.
* ``scripts/measure-product-funnel.py`` — prints / exports the baseline JSON that
  R-29 requires **before** chặng 2 starts.

Naming contract
---------------
Series names are the exact strings spec R-29 pins, under the ``agentos_`` namespace
mandated by ADR-0069 §6. The v2 prefix must never appear on a v3 series: both
systems are scraped side by side, so a shared name would make the source
unattributable.  naming-ignore: names the forbidden v2 prefix to forbid it
The R-29 gate is ``curl -s $API/metrics | grep -c agentos_`` ≥ 6;
:data:`EXPORTED_SERIES` is that six, and a test asserts the exporter yields exactly
them.

Numbering
---------
``P-1…P-5`` are the five metrics spec R-29 lists as (a)–(e); ``P-6``/``P-7`` are the
two *funnel-hôm-nay* baseline items R-29 demands be measured before chặng 2. This is
SDD §10.3's grouping — "5 metrics" and "8 rows" are the same set (``P-8`` is R-30's
ETL reconciliation, owned by the ETL stage, deliberately NOT here).

Availability is part of the answer
----------------------------------
A metric whose source does not exist yet is reported as *unavailable with a reason*,
never as ``0`` — a zero is indistinguishable from a real measurement of zero and
would make the dashboard lie (rules §0 invariant 4: fail-loud or
degrade-to-resolvable). Verified against the live v3 schema on 2026-10-16:

* ``edge_devices``, ``issues``, ``runs``, ``run_steps.device_id``,
  ``v2_upload_objects``, ``human_tasks`` **exist** → P-1, P-3, P-4a, P-4b, P-6, P-7
  measure for real. ``run_steps.status`` already admits ``degraded``
  (``migrations/_status_vocab.py``), so P-4b has a legal numerator.
* ``intent_event`` does **not** exist yet (T-15 owns its DDL, SDD ch.3.3) → P-2 falls
  back to a *labelled proxy* and P-5 reports unavailable until the table lands.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum

#: A ``[start, end)`` pair of timezone-aware datetimes (TIMESTAMPTZ, rules §5.3).
Window = tuple[datetime, datetime]

#: Bucket edges for P-2, in SECONDS. Chosen around the 30-minute target so the
#: histogram can answer "is p50 ≤ 30 min?" without interpolating across a bucket
#: that straddles the threshold: 1800 s is an exact edge.
TIME_TO_FIRST_WORKFLOW_BUCKETS: tuple[float, ...] = (
    300.0, 600.0, 900.0, 1800.0, 3600.0, 7200.0, 21600.0, 86400.0, 604800.0,
)


class MetricDirection(str, Enum):
    """Whether a larger value is better (``UP``) or worse (``DOWN``)."""

    UP = "up"
    DOWN = "down"


class ProductMetricId(str, Enum):
    """Canonical ``P-n`` ids. The strings are stable (persisted in baseline JSON)."""

    ADOPTION_WORKSTATION = "P-1"
    TIME_TO_FIRST_WORKFLOW = "P-2"
    ISSUES_PER_100_RUNS = "P-3"
    RUNS_WITH_DEVICE_STEP = "P-4a"
    DEVICE_STEPS_DEGRADED = "P-4b"
    INTENT_CLARIFY = "P-5"
    MANUAL_UPLOADS_PER_WEEK = "P-6"
    RECORDINGS_OTP_BLOCKED = "P-7"


class SampleSource(str, Enum):
    """Where a sample's number came from — printed next to every value.

    ``PROXY`` is the honest middle ground: measurable *behaviour* that stands in for
    a definition whose table has not landed. It is labelled, never hidden, so a
    baseline number is not later mistaken for the real series.
    """

    DB = "db"
    PROXY = "proxy"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class ProductMetricMeta:
    """Identity of one product metric.

    Attributes:
        metric_id: the ``P-n`` this answers.
        series: Prometheus series name (``""`` for funnel-only baseline items that
            R-29 does not pin a series for).
        unit: ``count`` · ``ratio`` · ``seconds`` · ``per_100_runs`` · ``per_week``.
        direction: whether higher is better (drives the dashboard threshold side).
        target: the R-29 acceptance target, as written in the spec.
        milestone: SDD §10.3 milestone that owns the target (M0…M3).
        source: the verified DB definition.
        description: Vietnamese one-liner for the report / dashboard panel.
    """

    metric_id: ProductMetricId
    series: str
    unit: str
    direction: MetricDirection
    target: str
    milestone: str
    source: str
    description: str


# ── The registry (order = report + dashboard order) ─────────────────────────
PRODUCT_FUNNEL_CATALOG: dict[ProductMetricId, ProductMetricMeta] = {
    ProductMetricId.ADOPTION_WORKSTATION: ProductMetricMeta(
        metric_id=ProductMetricId.ADOPTION_WORKSTATION,
        series="agentos_edge_devices_active_weekly",
        unit="count",
        direction=MetricDirection.UP,
        target="≥ 60 % cohort (chia cohort ở báo cáo/dashboard)",
        milestone="M2",
        source="edge_devices: status='active' AND last_seen_at trong cửa sổ",
        description="Máy đã liên kết còn hoạt động trong tuần",
    ),
    ProductMetricId.TIME_TO_FIRST_WORKFLOW: ProductMetricMeta(
        metric_id=ProductMetricId.TIME_TO_FIRST_WORKFLOW,
        series="agentos_time_to_first_workflow_seconds",
        unit="seconds",
        direction=MetricDirection.DOWN,
        target="p50 ≤ 30 phút (1800 s)",
        milestone="M1",
        source=(
            "intent_event.created_at → workflow_versions.published_at đầu tiên "
            "của cùng user; proxy hôm nay: workflows.created_at (visibility="
            "'personal') → published_at đầu tiên"
        ),
        description="Từ lúc người dùng nói muốn việc mới tới quy trình đầu tiên phát hành",
    ),
    ProductMetricId.ISSUES_PER_100_RUNS: ProductMetricMeta(
        metric_id=ProductMetricId.ISSUES_PER_100_RUNS,
        series="agentos_issues_per_100_runs",
        unit="per_100_runs",
        direction=MetricDirection.DOWN,
        target="giảm liên tiếp 2 tuần sau khi có 'Báo sai' (R-23)",
        milestone="M1→M3",
        source="issues ÷ runs × 100 (cùng tenant, cùng cửa sổ)",
        description="Số lần báo sai trên 100 ca làm",
    ),
    ProductMetricId.RUNS_WITH_DEVICE_STEP: ProductMetricMeta(
        metric_id=ProductMetricId.RUNS_WITH_DEVICE_STEP,
        series="agentos_runs_with_device_step_ratio",
        unit="ratio",
        direction=MetricDirection.UP,
        target="≥ 30 %",
        milestone="M2",
        source="runs có ≥1 run_steps.device_id IS NOT NULL ÷ tổng runs",
        description="Tỉ lệ ca làm có ít nhất một bước chạy trên máy người dùng",
    ),
    ProductMetricId.DEVICE_STEPS_DEGRADED: ProductMetricMeta(
        metric_id=ProductMetricId.DEVICE_STEPS_DEGRADED,
        series="agentos_edge_steps_degraded_ratio",
        unit="ratio",
        direction=MetricDirection.DOWN,
        target="< 10 %",
        milestone="M2",
        source="run_steps có device_id: status='degraded' ÷ tổng bước-máy",
        description="Tỉ lệ bước-máy kết thúc ở trạng thái degraded",
    ),
    ProductMetricId.INTENT_CLARIFY: ProductMetricMeta(
        metric_id=ProductMetricId.INTENT_CLARIFY,
        series="agentos_intent_clarify_ratio",
        unit="ratio",
        direction=MetricDirection.DOWN,
        target="≤ 15 % thật, ≤ 10 % trên golden",
        milestone="M1",
        source=(
            "intent_event.decision='clarify' ÷ tổng lượt; proxy hôm nay: "
            "kb_message.verdict ∈ ASK_BACK_VERDICTS ÷ lượt assistant có verdict"
        ),
        description="Tỉ lệ lượt phải hỏi lại người dùng",
    ),
    ProductMetricId.MANUAL_UPLOADS_PER_WEEK: ProductMetricMeta(
        metric_id=ProductMetricId.MANUAL_UPLOADS_PER_WEEK,
        series="",  # funnel baseline only — R-29 pins no series for it
        unit="per_week",
        direction=MetricDirection.DOWN,
        target="giảm ≥ 50 % trong cohort sau chặng 2",
        milestone="M2",
        source="v2_upload_objects.created_at trong cửa sổ, chuẩn hoá về 7 ngày",
        description="Số file người dùng còn phải tự tải lên mỗi tuần (nỗi đau gốc)",
    ),
    ProductMetricId.RECORDINGS_OTP_BLOCKED: ProductMetricMeta(
        metric_id=ProductMetricId.RECORDINGS_OTP_BLOCKED,
        series="",  # funnel baseline only
        unit="ratio",
        direction=MetricDirection.DOWN,
        target="giảm ≥ 70 % (chế độ B dùng phiên user)",
        milestone="M2",
        source=(
            "human_tasks task_type ∈ ('otp_input','captcha_solve'): "
            "status='expired' ÷ tổng task cùng loại"
        ),
        description="Tỉ lệ recording chết giữa đường vì cổng OTP/captcha",
    ),
}

#: The six series R-29 pins, in spec order. The R-29 gate counts these on /metrics.
EXPORTED_SERIES: tuple[str, ...] = tuple(
    m.series for m in PRODUCT_FUNNEL_CATALOG.values() if m.series
)

#: Funnel baseline ids that must be measured BEFORE chặng 2 (R-29 "funnel hôm nay").
FUNNEL_BASELINE_IDS: tuple[ProductMetricId, ...] = (
    ProductMetricId.MANUAL_UPLOADS_PER_WEEK,
    ProductMetricId.RECORDINGS_OTP_BLOCKED,
    ProductMetricId.TIME_TO_FIRST_WORKFLOW,
)


@dataclass(frozen=True)
class MetricSample:
    """One measured — or explicitly unmeasurable — product metric.

    Attributes:
        metric_id: which ``P-n`` this answers.
        value: the number, or ``None`` when ``available`` is False. For P-2 this is
            the p50; the raw durations ride along in ``values`` for the histogram.
        available: whether the sources needed actually exist in this database.
        source: :class:`SampleSource` — ``db`` / ``proxy`` / ``unavailable``.
        note: why it is a proxy, or why it is unavailable. Always surfaced.
        sample_size: the denominator (runs, turns, users…). A ratio from 3 rows is
            not evidence; printing n makes that visible.
        values: raw observations, only for the P-2 histogram (seconds).
    """

    metric_id: ProductMetricId
    value: float | None
    available: bool
    source: SampleSource
    note: str = ""
    sample_size: int = 0
    values: tuple[float, ...] = ()

    @property
    def meta(self) -> ProductMetricMeta:
        """Identity of this sample's metric (series name, target, milestone…)."""
        return PRODUCT_FUNNEL_CATALOG[self.metric_id]

    def as_dict(self) -> dict:
        """Serialize for the baseline JSON artifact (R-29 pre-chặng-2 evidence)."""
        meta = self.meta
        return {
            "metric_id": self.metric_id.value,
            "series": meta.series,
            "description": meta.description,
            "unit": meta.unit,
            "direction": meta.direction.value,
            "target": meta.target,
            "milestone": meta.milestone,
            "definition": meta.source,
            "value": self.value,
            "available": self.available,
            "source": self.source.value,
            "note": self.note,
            "sample_size": self.sample_size,
        }


def default_window(days: int = 7, *, now: datetime | None = None) -> Window:
    """A ``[start, end)`` window ending now. 7 days = R-29's "per week" unit."""
    end = now or datetime.now(timezone.utc)
    return (end - timedelta(days=days), end)


def unavailable(
    metric_id: ProductMetricId, note: str, *, sample_size: int = 0
) -> MetricSample:
    """An explicitly-unmeasurable sample — never a zero (rules §0 invariant 4)."""
    return MetricSample(
        metric_id=metric_id,
        value=None,
        available=False,
        source=SampleSource.UNAVAILABLE,
        note=note,
        sample_size=sample_size,
    )


def metric_meta(metric_id: ProductMetricId) -> ProductMetricMeta:
    """Look up one metric's identity. Raises ``KeyError`` on an unknown id."""
    return PRODUCT_FUNNEL_CATALOG[metric_id]


__all__ = [
    "EXPORTED_SERIES",
    "FUNNEL_BASELINE_IDS",
    "PRODUCT_FUNNEL_CATALOG",
    "TIME_TO_FIRST_WORKFLOW_BUCKETS",
    "MetricDirection",
    "MetricSample",
    "ProductMetricId",
    "ProductMetricMeta",
    "SampleSource",
    "Window",
    "default_window",
    "metric_meta",
    "unavailable",
]
