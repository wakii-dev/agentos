#!/usr/bin/env python3
"""Measure the AgentOS product funnel — R-29 / T-40, closes board P0 **B-P0-6**.

Prints the six ``agentos_*`` product metrics plus the "funnel hôm nay" baseline that
R-29 requires be captured **BEFORE** chặng 2 starts (manual uploads per week,
recordings blocked at a live OTP gate, time-to-first-published-workflow). Measured
after chặng 2 ships, those three numbers prove nothing — there is no "before".

The numbers come from the SAME readers the ``/metrics`` exporter uses
(``services.runtime.metrics.product_funnel_queries.READERS``), so this report and
the Grafana dashboard can never drift apart.

Usage::

    # all tenants with activity in the last 7 days
    python scripts/measure-product-funnel.py

    # one tenant, 14-day window, write the pre-chặng-2 baseline artifact
    python scripts/measure-product-funnel.py --tenant fptshop --days 14 \\
        --cohort-size 10 --json docs/_handoff/product-funnel-baseline.json

    # gate: non-zero exit when the three baseline items cannot be measured
    python scripts/measure-product-funnel.py --require-baseline

The DSN comes from the central config (``AGENTOS_DB_URL`` via
``services.api.config.get_db_url``) unless ``--db-url`` overrides it — no scattered
env read lives in this script (rules §6.3).

An *unavailable* metric prints ``n/a`` with the reason, never ``0``: a zero would be
indistinguishable from a real measurement of zero (rules §0 invariant 4).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.runtime.metrics.product_funnel import (  # noqa: E402
    EXPORTED_SERIES,
    FUNNEL_BASELINE_IDS,
    PRODUCT_FUNNEL_CATALOG,
    MetricSample,
    ProductMetricId,
    SampleSource,
    default_window,
)
from services.runtime.metrics.product_funnel_queries import measure_all  # noqa: E402
from services.runtime.metrics.product_funnel_sql import active_tenants  # noqa: E402

#: Metric ids that carry a Prometheus series — "the 6 numbers" of the R-29 gate.
SERIES_IDS: tuple[ProductMetricId, ...] = tuple(
    mid for mid, meta in PRODUCT_FUNNEL_CATALOG.items() if meta.series
)


def _format_value(sample: MetricSample) -> str:
    """Render one value in its unit, or ``n/a`` when it could not be measured."""
    if not sample.available or sample.value is None:
        return "n/a"
    unit = sample.meta.unit
    if unit == "ratio":
        return f"{sample.value * 100:.1f} %"
    if unit == "seconds":
        return f"{sample.value / 60:.1f} phút (p50)"
    if unit == "per_100_runs":
        return f"{sample.value:.2f} / 100 run"
    if unit == "per_week":
        return f"{sample.value:.1f} / tuần"
    return f"{sample.value:.0f}"


def _print_group(
    title: str,
    ids: tuple[ProductMetricId, ...],
    samples: dict[ProductMetricId, MetricSample],
    *,
    cohort_size: int | None,
) -> None:
    print(f"\n{title}")
    for metric_id in ids:
        sample = samples[metric_id]
        meta = sample.meta
        tag = {
            SampleSource.DB: "db",
            SampleSource.PROXY: "PROXY",
            SampleSource.UNAVAILABLE: "n/a",
        }[sample.source]
        series = meta.series or "(baseline, không có series)"
        print(f"  {metric_id.value:<5} {series}")
        print(
            f"        {_format_value(sample):<22} [{tag}] n={sample.sample_size}"
            f"  · mục tiêu: {meta.target}"
        )
        if sample.note:
            print(f"        ↳ {sample.note}")
        if (
            metric_id is ProductMetricId.ADOPTION_WORKSTATION
            and cohort_size
            and sample.available
            and sample.value is not None
        ):
            print(
                f"        ↳ cohort {cohort_size} → "
                f"{sample.value / cohort_size * 100:.1f} % (ngưỡng ≥ 60 %)"
            )


def _resolve_db_url(explicit: str | None) -> str:
    """CLI override, else the central config's DSN. Fails loud when neither is set."""
    if explicit:
        return explicit
    from services.api.config import get_db_url

    url = get_db_url()
    if not url:
        raise SystemExit(
            "Thiếu DSN: đặt AGENTOS_DB_URL hoặc truyền --db-url postgresql://…"
        )
    return url


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Đo product funnel R-29 (6 số đo agentos_* + baseline trước chặng 2)"
    )
    parser.add_argument("--db-url", default=None, help="DSN Postgres (mặc định: AGENTOS_DB_URL)")
    parser.add_argument("--tenant", action="append", default=None,
                        help="tenant cần đo (lặp lại được; mặc định: mọi tenant có hoạt động)")
    parser.add_argument("--days", type=int, default=7, help="độ rộng cửa sổ, ngày (mặc định 7)")
    parser.add_argument("--cohort-size", type=int, default=None,
                        help="cỡ cohort pilot để quy P-1 ra tỉ lệ (OQ-25)")
    parser.add_argument("--json", dest="json_out", default=None,
                        help="ghi artifact baseline JSON ra đường dẫn này")
    parser.add_argument("--require-baseline", action="store_true",
                        help="exit 1 nếu 3 mục funnel baseline (P-6, P-7, P-2) không đo được")
    args = parser.parse_args()

    from services.runtime.store import Store

    store = Store(_resolve_db_url(args.db_url))
    window = default_window(args.days)
    tenants = args.tenant or active_tenants(store, window=window)

    print("AgentOS · Product funnel (R-29 / T-40)")
    print(
        f"cửa sổ: {window[0].isoformat(timespec='seconds')} → "
        f"{window[1].isoformat(timespec='seconds')}  ({args.days} ngày)"
    )
    if not tenants:
        print("\nKhông có tenant nào hoạt động trong cửa sổ — không có gì để đo.")
        print("(Truyền --tenant <id> để đo một tenant cụ thể.)")
        return 1 if args.require_baseline else 0

    report: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": {
            "start": window[0].isoformat(),
            "end": window[1].isoformat(),
            "days": args.days,
        },
        "exported_series": list(EXPORTED_SERIES),
        "cohort_size": args.cohort_size,
        "tenants": {},
    }
    baseline_gaps: list[str] = []

    for tenant in tenants:
        samples = measure_all(store, tenant_id=tenant, window=window)
        print(f"\n{'=' * 72}\ntenant: {tenant}")
        _print_group(
            f"6 số đo R-29 (series agentos_*, gate ≥ {len(EXPORTED_SERIES)})",
            SERIES_IDS,
            samples,
            cohort_size=args.cohort_size,
        )
        _print_group(
            "Funnel hôm nay — phải đo TRƯỚC chặng 2",
            FUNNEL_BASELINE_IDS,
            samples,
            cohort_size=args.cohort_size,
        )
        report["tenants"][tenant] = {
            mid.value: sample.as_dict() for mid, sample in samples.items()
        }
        baseline_gaps += [
            f"{tenant}/{mid.value}"
            for mid in FUNNEL_BASELINE_IDS
            if not samples[mid].available
        ]

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nBaseline JSON: {out}")

    if baseline_gaps:
        print(f"\nChưa đo được (baseline): {', '.join(baseline_gaps)}")
        if args.require_baseline:
            print("--require-baseline ⇒ chặng 2 CHƯA được bắt đầu (R-29).")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
