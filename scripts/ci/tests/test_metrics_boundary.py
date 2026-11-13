"""Contracts for the dashboard ↔ producer metrics boundary gate (TD-0432)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/scan_metrics_boundary.py"

_spec = importlib.util.spec_from_file_location("scan_metrics_boundary", SCRIPT)
scan = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(scan)


def _dashboard(*exprs: str) -> dict:
    return {
        "title": "fixture",
        "panels": [
            {"title": f"panel {i}", "targets": [{"expr": e, "refId": "A"}]}
            for i, e in enumerate(exprs)
        ]
        + [{"title": "sql", "targets": [{"rawSql": "SELECT 1 FROM orphan_table"}]}],
    }


def _fixture_repo(tmp_path: Path, *exprs: str) -> Path:
    (tmp_path / "services/runtime").mkdir(parents=True)
    (tmp_path / "services/runtime/metrics.py").write_text(
        "from prometheus_client import Counter as _C, Histogram\n"
        "PREFIX = 'agentos'\n"
        "A = _C('fixture_requests_total', 'doc', ['tenant_id'])\n"
        "B = Histogram('latency_seconds', 'doc', namespace=PREFIX)\n",
        encoding="utf-8",
    )
    (tmp_path / "services/tests").mkdir()
    (tmp_path / "services/tests/test_x.py").write_text(
        "from prometheus_client import Gauge\nG = Gauge('only_in_tests', 'doc')\n",
        encoding="utf-8",
    )
    dash_dir = tmp_path / "infra/grafana/dashboards"
    dash_dir.mkdir(parents=True)
    (dash_dir / "fixture.json").write_text(json.dumps(_dashboard(*exprs)), encoding="utf-8")
    return tmp_path


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root)],
        capture_output=True, text=True, check=False,
    )


def test_repo_dashboards_have_producers() -> None:
    result = _run(ROOT)
    assert result.returncode == 0, result.stdout + result.stderr


def test_fixture_with_only_produced_metrics_passes(tmp_path: Path) -> None:
    root = _fixture_repo(
        tmp_path,
        'sum by (tenant_id) (rate(fixture_requests_total{tenant_id=~"$tenant"}[5m]))',
        "histogram_quantile(0.95, sum by (le) (rate(agentos_latency_seconds_bucket[5m])))",
        "sum(up) / count(process_cpu_seconds_total offset 1h)",
    )
    result = _run(root)
    assert result.returncode == 0, result.stdout + result.stderr


def test_orphan_dashboard_metric_fails(tmp_path: Path) -> None:
    root = _fixture_repo(
        tmp_path,
        "sum(rate(fixture_requests_total[5m])) / sum(rate(agentos_ghost_total[5m]))",
        "only_in_tests",  # a definition under tests/ is not a producer
    )
    result = _run(root)
    assert result.returncode == 1
    assert "agentos_ghost_total" in result.stdout
    assert "only_in_tests" in result.stdout
    assert "fixture_requests_total" not in result.stdout


def test_wrong_suffix_for_kind_is_an_orphan(tmp_path: Path) -> None:
    # a counter exposes _total, never _bucket — a histogram query on it is silent-wrong
    root = _fixture_repo(tmp_path, "rate(fixture_requests_bucket[5m])")
    result = _run(root)
    assert result.returncode == 1
    assert "fixture_requests_bucket" in result.stdout


def test_promql_extraction_skips_functions_labels_and_variables() -> None:
    names = scan.promql_metric_names(
        'histogram_quantile(0.95, sum by (le, tenant) (rate(foo_bucket{a="b", c=~"$x"}'
        "[$__rate_interval]))) / on (tenant) group_left bar_total * ${cohort} > 1e3"
    )
    assert names == {"foo_bucket", "bar_total"}
