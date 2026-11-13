"""Tests for the funnel report surfaces — the CLI and the Grafana dashboard (T-40).

These are *boundary* tests (rules §8.5): the exporter, the baseline script and the
dashboard are three sides of one contract, and the failure mode is silent — a panel
querying a series nobody emits renders "No data" forever and nobody notices. So the
dashboard is parsed and checked against :data:`EXPORTED_SERIES` rather than trusted.

The CLI is additionally run end-to-end as a subprocess against a real cloned test
database, which is the exit-gate claim "script chạy được trên DB test và in 6 số"
turned into an automated check.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from services.runtime.metrics.product_funnel import (
    EXPORTED_SERIES,
    FUNNEL_BASELINE_IDS,
    MetricSample,
    ProductMetricId,
    SampleSource,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "measure-product-funnel.py"
DASHBOARD = REPO_ROOT / "infra" / "grafana" / "dashboards" / "product-funnel.json"


@pytest.fixture(scope="module")
def script_mod():
    """Import the hyphenated CLI by path (it is not an importable module name)."""
    spec = importlib.util.spec_from_file_location("measure_product_funnel", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ── the dashboard ↔ exporter boundary ───────────────────────────────────────


def _panel_expressions(dashboard: dict) -> str:
    return " ".join(
        t.get("expr", "")
        for panel in dashboard["panels"]
        for t in panel.get("targets", [])
    )


def test_dashboard_is_valid_json_with_a_stable_uid():
    dashboard = json.loads(DASHBOARD.read_text(encoding="utf-8"))
    assert dashboard["uid"] == "agentos-product-funnel"
    assert dashboard["panels"], "a dashboard with no panels measures nothing"
    ids = [p["id"] for p in dashboard["panels"]]
    assert len(ids) == len(set(ids)), "duplicate panel ids"


def test_every_exported_series_is_actually_charted():
    """A series with no panel is invisible; a panel with no series shows 'No data'."""
    dashboard = json.loads(DASHBOARD.read_text(encoding="utf-8"))
    exprs = _panel_expressions(dashboard)
    for series in EXPORTED_SERIES:
        # The histogram is queried through its _bucket child series.
        needle = f"{series}_bucket" if series.endswith("_seconds") else series
        assert needle in exprs, f"{series} has no panel"


def test_dashboard_queries_no_series_the_exporter_never_emits():
    dashboard = json.loads(DASHBOARD.read_text(encoding="utf-8"))
    exprs = _panel_expressions(dashboard) + " " + json.dumps(dashboard["templating"])
    emitted = set(EXPORTED_SERIES) | {
        "agentos_product_funnel_scrape_errors_total",
        "agentos_product_funnel_cache_age_seconds",
    }
    referenced = set(re.findall(r"agentos_[a-z0-9_]+", exprs))
    unknown = {
        s
        for s in referenced
        if s not in emitted and s.rsplit("_", 1)[0] not in emitted
    }
    assert not unknown, f"panels query series nothing emits: {sorted(unknown)}"


def test_dashboard_uses_the_agentos_namespace_only():
    """ADR-0069 §6: v2 and v3 are scraped side by side, so no v2-prefixed series."""
    raw = DASHBOARD.read_text(encoding="utf-8")
    assert "agentops_" not in raw  # naming-ignore: the literal IS the thing forbidden


def test_dashboard_thresholds_match_the_spec_targets():
    """The acceptance numbers R-29 pins must be the ones coloured on the panels."""
    raw = DASHBOARD.read_text(encoding="utf-8")
    dashboard = json.loads(raw)
    thresholds = {
        panel["title"]: [
            step.get("value")
            for step in panel["fieldConfig"]["defaults"]
            .get("thresholds", {})
            .get("steps", [])
        ]
        for panel in dashboard["panels"]
        if "thresholds" in panel.get("fieldConfig", {}).get("defaults", {})
    }
    joined = json.dumps(thresholds)
    assert "0.6" in joined, "P-1 cohort target ≥ 60 %"
    assert "1800" in joined, "P-2 target p50 ≤ 30 phút"
    assert "0.3" in joined, "P-4a target ≥ 30 %"
    assert "0.1" in joined, "P-4b target < 10 %"
    assert "0.15" in joined, "P-5 target ≤ 15 %"


# ── the CLI's own logic ─────────────────────────────────────────────────────


def test_cli_reports_exactly_the_six_series_metrics(script_mod):
    assert len(script_mod.SERIES_IDS) == 6
    assert set(script_mod.SERIES_IDS) == {
        mid for mid in ProductMetricId if mid.value not in ("P-6", "P-7")
    }


def test_cli_baseline_group_is_the_three_pre_chang2_items(script_mod):
    assert FUNNEL_BASELINE_IDS == (
        ProductMetricId.MANUAL_UPLOADS_PER_WEEK,
        ProductMetricId.RECORDINGS_OTP_BLOCKED,
        ProductMetricId.TIME_TO_FIRST_WORKFLOW,
    )


@pytest.mark.parametrize(
    "metric_id,value,expected",
    [
        (ProductMetricId.INTENT_CLARIFY, 0.125, "12.5 %"),
        (ProductMetricId.TIME_TO_FIRST_WORKFLOW, 1800.0, "30.0 phút (p50)"),
        (ProductMetricId.ISSUES_PER_100_RUNS, 12.5, "12.50 / 100 run"),
        (ProductMetricId.MANUAL_UPLOADS_PER_WEEK, 6.0, "6.0 / tuần"),
        (ProductMetricId.ADOPTION_WORKSTATION, 2.0, "2"),
    ],
)
def test_cli_formats_each_unit_in_its_own_terms(script_mod, metric_id, value, expected):
    sample = MetricSample(
        metric_id=metric_id, value=value, available=True, source=SampleSource.DB
    )
    assert script_mod._format_value(sample) == expected


def test_cli_prints_na_for_an_unmeasurable_metric(script_mod):
    sample = MetricSample(
        metric_id=ProductMetricId.INTENT_CLARIFY, value=None, available=False,
        source=SampleSource.UNAVAILABLE, note="bảng chưa có",
    )
    assert script_mod._format_value(sample) == "n/a", "never print 0 for 'unknown'"


def test_cli_without_a_dsn_fails_loud(script_mod, monkeypatch):
    """No DSN must raise, never fall back to a guessed localhost database.

    Exercised through the environment rather than by patching ``get_db_url``:
    patching that symbol makes any later import of ``services.api.app`` read the
    double and exit, which is a test artefact, not the behaviour under test.
    """
    monkeypatch.delenv("AGENTOS_DB_URL", raising=False)
    with pytest.raises(SystemExit) as excinfo:
        script_mod._resolve_db_url(None)
    assert "AGENTOS_DB_URL" in str(excinfo.value)


def test_cli_prefers_an_explicit_dsn_over_the_environment(script_mod, monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", "postgresql://from-env/db")
    assert script_mod._resolve_db_url("postgresql://explicit/db") == "postgresql://explicit/db"


# ── the CLI end to end on a real database ──────────────────────────────────


def test_cli_runs_on_a_real_database_and_prints_all_six_numbers(pg_store, tmp_path):
    """Exit-gate check: the script runs on the test DB and reports the 6 metrics."""
    json_out = tmp_path / "baseline.json"
    proc = subprocess.run(
        [
            sys.executable, str(SCRIPT),
            "--db-url", pg_store.dsn,
            "--tenant", "fptshop",
            "--cohort-size", "5",
            "--json", str(json_out),
        ],
        capture_output=True, text=True, cwd=str(REPO_ROOT), check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    for series in EXPORTED_SERIES:
        assert series in proc.stdout, f"{series} missing from the report"
    for metric_id in ProductMetricId:
        assert metric_id.value in proc.stdout, f"{metric_id.value} missing"

    report = json.loads(json_out.read_text(encoding="utf-8"))
    assert report["exported_series"] == list(EXPORTED_SERIES)
    assert report["cohort_size"] == 5
    assert set(report["tenants"]["fptshop"]) == {m.value for m in ProductMetricId}
    # An empty database must yield explicit unavailability, never a fabricated 0.
    clarify = report["tenants"]["fptshop"]["P-5"]
    assert clarify["available"] is False and clarify["value"] is None
    assert clarify["note"], "an unavailable metric must carry its reason"


def test_cli_require_baseline_exits_nonzero_when_the_baseline_is_unmeasurable(pg_store):
    """R-29 gate: chặng 2 may not start until the three baseline items are measured."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--db-url", pg_store.dsn,
         "--tenant", "fptshop", "--require-baseline"],
        capture_output=True, text=True, cwd=str(REPO_ROOT), check=False,
    )
    assert proc.returncode == 1, "an unmeasured baseline must block, not warn"
    assert "chặng 2 CHƯA được bắt đầu" in proc.stdout
