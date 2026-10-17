"""The two *funnel hôm nay* baseline readers — P-6, P-7 (R-29 / T-40).

R-29 demands these be measured **before** chặng 2 starts, because they are the
"before" half of chặng 2's own claim: files a human still carries in by hand (P-6)
and recordings that die at a live OTP gate (P-7). Measured after the fact they prove
nothing.

They are separated from :mod:`.product_funnel_queries` (the five R-29 metrics that
carry Prometheus series) because that is R-29's own grouping — "5 số đo + funnel hôm
nay" — and because these two have no series: they are a one-shot baseline artifact
that ``scripts/measure-product-funnel.py`` writes to JSON.

Plumbing (probe / row access / ratio) comes from :mod:`.product_funnel_sql`.
"""
from __future__ import annotations

from typing import Any

from services.runtime.human_inbox import TASK_TYPES as _HUMAN_TASK_TYPES

from .product_funnel import (
    MetricSample,
    ProductMetricId,
    SampleSource,
    Window,
    unavailable,
)
from .product_funnel_sql import as_int, ratio_sample, table_exists

#: Human-task types that mean "a replay stopped at a LIVE gate it cannot satisfy".
#: A recorded OTP/captcha is always stale on replay, so each such task is a recording
#: that needed a human. ``manual_data_entry`` / ``confirmation`` are by-design human
#: steps, not failures, and are deliberately excluded. The vocabulary owner is
#: ``services.runtime.human_inbox.TASK_TYPES``, imported (not re-listed) so a rename
#: there shrinks this tuple loudly instead of leaving a stale literal behind.
LIVE_GATE_TASK_TYPES: tuple[str, ...] = tuple(
    t for t in _HUMAN_TASK_TYPES if t in ("otp_input", "captcha_solve")
)


def manual_uploads_per_week(store: Any, *, tenant_id: str, window: Window) -> MetricSample:
    """P-6 — user-initiated uploads in the window, normalised to 7 days.

    ``v2_upload_objects`` is the per-object ownership registry the Portal writes on
    every upload (``services/api/_v2_upload_access.py``), so one row = one file a
    human carried into the platform by hand. That is exactly the "dữ liệu kẹt trên
    máy" pain chặng 2 claims to remove.

    SDD §10.3 also sketches a ``runs.inputs_json`` ``manual``-vs-``device`` split; no
    writer sets that key yet (grep 2026-10-16), so it is deliberately not used here —
    the ``device`` source arrives with chặng 2, and reading an unwritten key would
    report 0 uploads for a tenant that uploads daily.
    """
    if not table_exists(store, "v2_upload_objects"):
        return unavailable(
            ProductMetricId.MANUAL_UPLOADS_PER_WEEK, "bảng chưa có: v2_upload_objects"
        )
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT COUNT(*) AS n FROM v2_upload_objects "
            "WHERE tenant_id = %s AND created_at >= %s AND created_at < %s",
            (tenant_id, window[0], window[1]),
        )
    n = as_int(row, "n")
    span_days = max((window[1] - window[0]).total_seconds() / 86400.0, 1e-9)
    return MetricSample(
        metric_id=ProductMetricId.MANUAL_UPLOADS_PER_WEEK,
        value=n * 7.0 / span_days,
        available=True,
        source=SampleSource.DB,
        note=f"{n} upload trong {span_days:.1f} ngày (chuẩn hoá 7 ngày)",
        sample_size=n,
    )


def recordings_otp_blocked_ratio(
    store: Any, *, tenant_id: str, window: Window
) -> MetricSample:
    """P-7 — share of live-gate human tasks that expired instead of being answered.

    An expired ``otp_input`` / ``captcha_solve`` task is a replay that stopped and was
    never rescued: the recording died mid-way. A ratio rather than a raw count, so the
    number stays comparable as replay volume grows.
    """
    if not table_exists(store, "human_tasks"):
        return unavailable(
            ProductMetricId.RECORDINGS_OTP_BLOCKED, "bảng chưa có: human_tasks"
        )
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT COUNT(*) AS total, "
            "COUNT(*) FILTER (WHERE status = 'expired') AS expired "
            "FROM human_tasks WHERE tenant_id = %s AND task_type = ANY(%s) "
            "AND created_at >= %s AND created_at < %s",
            (tenant_id, list(LIVE_GATE_TASK_TYPES), window[0], window[1]),
        )
    sample = ratio_sample(
        ProductMetricId.RECORDINGS_OTP_BLOCKED,
        as_int(row, "expired", 1),
        as_int(row, "total", 0),
        source=SampleSource.DB,
        note=f"human_tasks.task_type ∈ {LIVE_GATE_TASK_TYPES}, status='expired'",
    )
    if sample.available:
        return sample
    # An empty denominator is ambiguous here: either no replay hit a gate, or the
    # replay engine labelled the gate differently. Name the known gap rather than
    # leave a bare "no data" — replay_engine.py:452 creates 'manual_data_entry' for
    # EVERY wait_manual step, so a real OTP wait may not be typed as otp_input.
    return unavailable(
        ProductMetricId.RECORDINGS_OTP_BLOCKED,
        sample.note
        + " · lưu ý: replay_engine.py ghi 'manual_data_entry' cho mọi bước wait_manual "
        "nên cổng OTP thật có thể chưa được gắn nhãn otp_input (nợ ghi trong handoff)",
    )


__all__ = [
    "LIVE_GATE_TASK_TYPES",
    "manual_uploads_per_week",
    "recordings_otp_blocked_ratio",
]
