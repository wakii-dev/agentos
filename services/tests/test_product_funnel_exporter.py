"""Tests for the product-funnel Prometheus exporter (R-29 / T-40).

Two layers, deliberately:

* **Rendering / caching / failure** are exercised against stubbed readers. That is
  the exporter's real contract — "given these samples, what lands on ``/metrics``" —
  and the readers themselves already have PG tests
  (``test_product_funnel_queries.py``).
* **One PG smoke test** renders the collector over a real ``Store`` with real seeded
  rows, so the wiring (store → readers → series) is proven end to end and not just
  against a double.

The headline assertions are the two that R-29 hangs on:
``grep -c agentos_`` ≥ 6 holds even on an empty database, and an unmeasurable metric
emits **no sample** rather than a fabricated ``0``.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from prometheus_client import CollectorRegistry, generate_latest

from services.runtime.metrics import product_funnel_exporter as exporter_mod
from services.runtime.metrics.product_funnel import (
    EXPORTED_SERIES,
    MetricSample,
    ProductMetricId,
    SampleSource,
)
from services.runtime.metrics.product_funnel_exporter import (
    ProductFunnelCollector,
    install_product_funnel_collector,
)

TENANT = "fptshop"
NOW = datetime(2026, 10, 16, 12, 0, 0, tzinfo=timezone.utc)


def _render(collector) -> str:
    registry = CollectorRegistry()
    registry.register(collector)
    return generate_latest(registry).decode()


def _help_names(payload: str) -> set[str]:
    return {line.split()[2] for line in payload.splitlines() if line.startswith("# HELP")}


def _sample_lines(payload: str, series: str) -> list[str]:
    return [
        line
        for line in payload.splitlines()
        if line.startswith(series) and not line.startswith("#")
    ]


def _stub(monkeypatch, samples: dict[ProductMetricId, MetricSample], *, tenants=(TENANT,)):
    """Point the exporter at fixed samples instead of the database."""
    monkeypatch.setattr(exporter_mod, "active_tenants", lambda store, window: list(tenants))
    monkeypatch.setattr(
        exporter_mod, "measure_all", lambda store, tenant_id, window: dict(samples)
    )


def _ok(metric_id: ProductMetricId, value: float, **kw) -> MetricSample:
    return MetricSample(
        metric_id=metric_id, value=value, available=True, source=SampleSource.DB,
        sample_size=kw.pop("sample_size", 10), **kw,
    )


def _na(metric_id: ProductMetricId) -> MetricSample:
    return MetricSample(
        metric_id=metric_id, value=None, available=False,
        source=SampleSource.UNAVAILABLE, note="bảng chưa có",
    )


# ── the R-29 gate ───────────────────────────────────────────────────────────


def test_all_six_series_are_present_even_when_nothing_is_measurable(monkeypatch):
    """R-29 gate: the six names appear on /metrics on an EMPTY database.

    Prometheus emits ``# HELP``/``# TYPE`` for a family with zero samples, which is
    what lets the series be discoverable before any data exists — without publishing
    a single fake number.
    """
    _stub(monkeypatch, {mid: _na(mid) for mid in ProductMetricId}, tenants=())

    payload = _render(ProductFunnelCollector(lambda: object()))

    names = _help_names(payload)
    for series in EXPORTED_SERIES:
        assert series in names, f"{series} missing from /metrics"
    assert len([n for n in names if n.startswith("agentos_")]) >= 6


def test_unavailable_metric_emits_no_sample_line(monkeypatch):
    """An absent series is honest; a 0 would be a fabricated measurement."""
    _stub(monkeypatch, {mid: _na(mid) for mid in ProductMetricId})

    payload = _render(ProductFunnelCollector(lambda: object()))

    for series in EXPORTED_SERIES:
        assert _sample_lines(payload, series) == [], f"{series} fabricated a value"


# ── rendering ───────────────────────────────────────────────────────────────


def test_gauges_carry_the_value_and_the_tenant_label(monkeypatch):
    _stub(monkeypatch, {
        ProductMetricId.ADOPTION_WORKSTATION: _ok(ProductMetricId.ADOPTION_WORKSTATION, 7.0),
        ProductMetricId.ISSUES_PER_100_RUNS: _ok(ProductMetricId.ISSUES_PER_100_RUNS, 2.5),
        ProductMetricId.RUNS_WITH_DEVICE_STEP: _ok(ProductMetricId.RUNS_WITH_DEVICE_STEP, 0.4),
        ProductMetricId.DEVICE_STEPS_DEGRADED: _ok(ProductMetricId.DEVICE_STEPS_DEGRADED, 0.05),
        ProductMetricId.INTENT_CLARIFY: _ok(ProductMetricId.INTENT_CLARIFY, 0.12),
        ProductMetricId.TIME_TO_FIRST_WORKFLOW: _na(ProductMetricId.TIME_TO_FIRST_WORKFLOW),
        ProductMetricId.MANUAL_UPLOADS_PER_WEEK: _na(ProductMetricId.MANUAL_UPLOADS_PER_WEEK),
        ProductMetricId.RECORDINGS_OTP_BLOCKED: _na(ProductMetricId.RECORDINGS_OTP_BLOCKED),
    })

    payload = _render(ProductFunnelCollector(lambda: object()))

    assert f'agentos_edge_devices_active_weekly{{tenant="{TENANT}"}} 7.0' in payload
    assert f'agentos_issues_per_100_runs{{tenant="{TENANT}"}} 2.5' in payload
    assert f'agentos_intent_clarify_ratio{{tenant="{TENANT}"}} 0.12' in payload


def test_baseline_only_metrics_are_not_exported_as_series(monkeypatch):
    """P-6 / P-7 are a pre-chặng-2 baseline artifact, not a Prometheus series."""
    _stub(monkeypatch, {
        mid: _ok(mid, 3.0) for mid in ProductMetricId
    })

    payload = _render(ProductFunnelCollector(lambda: object()))

    assert "manual_uploads" not in payload
    assert "otp_blocked" not in payload


def test_time_to_first_workflow_renders_a_real_histogram(monkeypatch):
    """P-2 is a histogram: cumulative buckets + _sum + _count, from raw durations."""
    sample = MetricSample(
        metric_id=ProductMetricId.TIME_TO_FIRST_WORKFLOW,
        value=1200.0, available=True, source=SampleSource.PROXY,
        sample_size=3, values=(600.0, 1200.0, 7200.0),
    )
    _stub(monkeypatch, {ProductMetricId.TIME_TO_FIRST_WORKFLOW: sample})

    payload = _render(ProductFunnelCollector(lambda: object()))

    assert 'agentos_time_to_first_workflow_seconds_count{tenant="fptshop"} 3.0' in payload
    assert 'agentos_time_to_first_workflow_seconds_sum{tenant="fptshop"} 9000.0' in payload
    # Cumulative: ≤600 → 1, ≤1800 → 2 (600 + 1200), ≤7200 → all 3.
    # prometheus_client renders ``le`` BEFORE the user labels.
    assert 'le="600.0",tenant="fptshop"} 1.0' in payload
    assert 'le="1800.0",tenant="fptshop"} 2.0' in payload
    assert 'le="7200.0",tenant="fptshop"} 3.0' in payload
    assert 'le="+Inf",tenant="fptshop"} 3.0' in payload


def test_multiple_tenants_each_get_their_own_sample(monkeypatch):
    monkeypatch.setattr(
        exporter_mod, "active_tenants", lambda store, window: ["fptshop", "longchau"]
    )
    monkeypatch.setattr(
        exporter_mod, "measure_all",
        lambda store, tenant_id, window: {
            ProductMetricId.ADOPTION_WORKSTATION: _ok(
                ProductMetricId.ADOPTION_WORKSTATION, 1.0 if tenant_id == "fptshop" else 2.0
            )
        },
    )

    payload = _render(ProductFunnelCollector(lambda: object()))

    assert 'agentos_edge_devices_active_weekly{tenant="fptshop"} 1.0' in payload
    assert 'agentos_edge_devices_active_weekly{tenant="longchau"} 2.0' in payload


# ── caching + degradation ───────────────────────────────────────────────────


def test_second_scrape_inside_the_ttl_does_not_requery(monkeypatch):
    """A 15 s scrape interval must not run eight aggregate queries every time."""
    calls = {"n": 0}

    def _factory():
        calls["n"] += 1
        return object()

    _stub(monkeypatch, {ProductMetricId.ADOPTION_WORKSTATION:
                        _ok(ProductMetricId.ADOPTION_WORKSTATION, 1.0)})
    clock = {"t": 1000.0}
    collector = ProductFunnelCollector(
        _factory, ttl_seconds=300.0, now=lambda: clock["t"]
    )

    _render(collector)
    _render(collector)
    assert calls["n"] == 1, "cache not used"

    clock["t"] += 301.0
    _render(collector)
    assert calls["n"] == 2, "cache not refreshed after the TTL"


def test_measurement_failure_degrades_and_counts_instead_of_raising(monkeypatch):
    """/metrics must stay up: count the fault, re-serve the last good numbers."""
    state = {"fail": False}

    def _factory():
        if state["fail"]:
            raise RuntimeError("db down")
        return object()

    _stub(monkeypatch, {ProductMetricId.ADOPTION_WORKSTATION:
                        _ok(ProductMetricId.ADOPTION_WORKSTATION, 5.0)})
    clock = {"t": 1000.0}
    collector = ProductFunnelCollector(_factory, ttl_seconds=10.0, now=lambda: clock["t"])

    first = _render(collector)
    assert 'agentos_edge_devices_active_weekly{tenant="fptshop"} 5.0' in first
    assert "agentos_product_funnel_scrape_errors_total 0.0" in first

    state["fail"] = True
    clock["t"] += 11.0
    second = _render(collector)  # must NOT raise

    assert "agentos_product_funnel_scrape_errors_total 1.0" in second
    assert 'agentos_edge_devices_active_weekly{tenant="fptshop"} 5.0' in second, \
        "last good measurement should still be served"


def test_first_scrape_failure_yields_headers_without_values(monkeypatch):
    collector = ProductFunnelCollector(
        lambda: (_ for _ in ()).throw(RuntimeError("db down")), ttl_seconds=10.0
    )

    payload = _render(collector)

    assert _help_names(payload) >= set(EXPORTED_SERIES)
    assert "agentos_product_funnel_scrape_errors_total 1.0" in payload
    for series in EXPORTED_SERIES:
        assert _sample_lines(payload, series) == []


def test_cache_age_is_exported_so_staleness_is_visible(monkeypatch):
    _stub(monkeypatch, {ProductMetricId.ADOPTION_WORKSTATION:
                        _ok(ProductMetricId.ADOPTION_WORKSTATION, 1.0)})
    clock = {"t": 500.0}
    collector = ProductFunnelCollector(lambda: object(), ttl_seconds=600.0,
                                       now=lambda: clock["t"])
    _render(collector)
    clock["t"] += 42.0

    payload = _render(collector)

    assert "agentos_product_funnel_cache_age_seconds 42.0" in payload


# ── installation ────────────────────────────────────────────────────────────


def test_install_registers_on_the_given_registry_and_refuses_duplicates():
    registry = CollectorRegistry()

    first = install_product_funnel_collector(lambda: object(), registry=registry)
    assert isinstance(first, ProductFunnelCollector)
    assert set(EXPORTED_SERIES) <= _help_names(generate_latest(registry).decode())

    second = install_product_funnel_collector(lambda: object(), registry=registry)
    assert second is None, "a duplicate install must fail safe, not raise"


def test_registration_announces_series_without_touching_the_database():
    """``describe()`` must answer, so startup never runs eight aggregate queries.

    The process-wide REGISTRY is ``auto_describe=True``: without ``describe()``,
    ``register()`` falls back to ``collect()`` and the app would query the DB while
    booting. A store factory that explodes proves registration never calls it.
    """
    calls = {"n": 0}

    def _exploding_factory():
        calls["n"] += 1
        raise AssertionError("registration must not open a DB connection")

    registry = CollectorRegistry()
    collector = install_product_funnel_collector(_exploding_factory, registry=registry)

    assert collector is not None
    assert calls["n"] == 0, "describe() should not measure"
    assert set(EXPORTED_SERIES) <= {m.name for m in collector.describe()}


# ── end-to-end over a real database ─────────────────────────────────────────


def test_collector_renders_real_values_from_a_real_store(pg_store):
    """Wiring proof: seeded PG rows → readers → the exported series."""
    now = datetime.now(timezone.utc)
    with pg_store._conn() as c:
        pg_store._exec(
            c,
            "INSERT INTO edge_devices (device_id, tenant_id, user_sub, pubkey_ed25519, "
            "pubkey_fp, status, last_seen_at) "
            "VALUES ('dev-1',%s,'u1','pk','fp-1','active',%s)",
            (TENANT, now - timedelta(hours=1)),
        )
        pg_store._exec(
            c,
            "INSERT INTO workflows (id, tenant_id, name, owner_sub, visibility, status, "
            "created_at) VALUES ('wf-1',%s,'wf','alice','personal','published',%s)",
            (TENANT, now - timedelta(hours=2)),
        )
        # P-2 measures from the INTENT turn now that migrations create intent_event
        # (handoff metrics IR #2): without a turn the real definition has nothing to
        # measure, so the series would be absent rather than wrong.
        pg_store._exec(
            c,
            "INSERT INTO intent_event (tenant_id, principal_sub, surface, turn_id, "
            "text_redacted, decision, created_at) "
            "VALUES (%s,'alice','cowork','turn-1','<redacted>','route',%s)",
            (TENANT, now - timedelta(hours=2)),
        )
        pg_store._exec(
            c,
            "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
            "published_at) VALUES ('ver-1','wf-1',%s,'1.0.0',%s)",
            (TENANT, now - timedelta(hours=1)),
        )
        pg_store._exec(
            c,
            "INSERT INTO runs (run_id, tenant_id, workflow_id, status, started_at) "
            "VALUES ('run-1',%s,'wf-1','succeeded',%s)",
            (TENANT, now - timedelta(hours=1)),
        )
        pg_store._exec(
            c,
            "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, device_id, status, "
            "started_at) VALUES ('run-1',%s,'s1','activity','dev-1','degraded',%s)",
            (TENANT, now - timedelta(hours=1)),
        )

    payload = _render(ProductFunnelCollector(lambda: pg_store))

    assert f'agentos_edge_devices_active_weekly{{tenant="{TENANT}"}} 1.0' in payload
    assert f'agentos_runs_with_device_step_ratio{{tenant="{TENANT}"}} 1.0' in payload
    assert f'agentos_edge_steps_degraded_ratio{{tenant="{TENANT}"}} 1.0' in payload
    # One user published one personal workflow ~1 h after creating it.
    assert f'agentos_time_to_first_workflow_seconds_count{{tenant="{TENANT}"}} 1.0' in payload
    # No issues reported → P-3 is unmeasured (0 issues / 1 run is a real 0.0 though).
    assert f'agentos_issues_per_100_runs{{tenant="{TENANT}"}} 0.0' in payload
    # One routed turn and no clarify → P-5 is a REAL 0.0, not an absent series.
    assert f'agentos_intent_clarify_ratio{{tenant="{TENANT}"}} 0.0' in payload


def test_exporter_defaults_match_the_spec_window():
    assert exporter_mod.DEFAULT_WINDOW_DAYS == 7, "R-29 measures per week"
    assert exporter_mod.DEFAULT_TTL_SECONDS == pytest.approx(300.0)
