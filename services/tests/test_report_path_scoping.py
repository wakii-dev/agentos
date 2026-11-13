"""R-10 (teams-unified-flow Lane G1) — ``report`` output PATH is scoped by step.

The executor materializes a ``ReportArtifact`` to an object key. Under the parallel
frontier, two co-ready sibling workers that each emit a ``report`` with the SAME
``filename`` (the common default ``report.csv``) would RACE to the same key and
clobber one another. R-10 fixes this by scoping the STORAGE KEY per step
(``make_report_key`` → ``runs/{run_id}/{step}/{base}``) — while the artifact's
``filename`` stays the user's LOGICAL, human-meaningful name (so the same spec
yields the same filename on every run path, execute or activate; the older golden
``test_golden_e2e[e_report_after_clean]`` asserts exactly this logical name).

Contract under test:
  1. ``report.execute`` returns the LOGICAL filename verbatim (no scope prefix),
     regardless of ctx (the op is pure + does no I/O).
  2. ``make_report_key`` namespaces the key by step → two siblings with the SAME
     filename but different step ids → DISTINCT keys (collision-free).
  3. ``run_id`` is in the key prefix.
  4. Path-traversal-safe: a crafted step id can't escape the run prefix.
  5. The base (downloadable) name is preserved; an explicit dir in the filename is
     collapsed to its base under the step dir (can't widen the key).
  6. No filename on the artifact → stays None (the executor names it by output).
"""
from __future__ import annotations

import asyncio

import pandas as pd

from services.runtime.operations import report
from services.runtime.operations.base import OpContext, ReportArtifact
from services.runtime.operations.report import make_report_key
from services.runtime.specs.expr_engine import ExprEngine


def _run(params: dict, data, extra: dict) -> ReportArtifact:
    ctx = OpContext(expr=ExprEngine(), extra=dict(extra))
    return asyncio.run(report.execute(params, data, ctx))


def _df() -> pd.DataFrame:
    return pd.DataFrame({"a": [1, 2], "b": [3, 4]})


# 1. The op is pure: filename is the user's logical name, never scoped (any ctx).
def test_execute_keeps_logical_filename():
    art = _run({"filename": "cqt_report.csv"}, _df(), {"run_id": "r", "step_id": "worker_A"})
    assert art.filename == "cqt_report.csv"


def test_execute_logical_filename_independent_of_step():
    a = _run({"filename": "report.csv"}, _df(), {"run_id": "r", "step_id": "worker_A"})
    b = _run({"filename": "report.csv"}, _df(), {"run_id": "r", "step_id": "worker_B"})
    # Same spec → same logical filename on every path (execute/activate parity).
    assert a.filename == b.filename == "report.csv"


def test_no_filename_is_left_none():
    art = _run({}, _df(), {"run_id": "r", "step_id": "worker_A"})
    assert art.filename is None


# 2-3. The collision-free scoping lives in the storage KEY, not the filename.
def test_make_report_key_scopes_by_step():
    assert make_report_key("run1", "worker_A", "result.csv") == "runs/run1/worker_A/result.csv"


def test_parallel_siblings_same_filename_get_distinct_keys():
    a = make_report_key("r", "worker_A", "report.csv")
    b = make_report_key("r", "worker_B", "report.csv")
    # The whole point: same intended filename, distinct object keys → no clobber.
    assert a != b
    assert a == "runs/r/worker_A/report.csv"
    assert b == "runs/r/worker_B/report.csv"


# 4. Path-traversal-safe: only the final step-id segment is used.
def test_key_is_path_traversal_safe():
    key = make_report_key("r", "../../etc", "y.csv")
    assert ".." not in key
    assert key == "runs/r/etc/y.csv"


# 5. An explicit dir in the filename collapses to its base under the step dir.
def test_explicit_filename_dir_collapses_to_base():
    assert make_report_key("r", "A", "sub/out.csv") == "runs/r/A/out.csv"


def test_report_still_selects_columns_and_counts_rows():
    # Regression: the layering change must not disturb the op's core behaviour.
    art = _run({"filename": "r.csv", "columns": ["a"]}, _df(), {"run_id": "r", "step_id": "A"})
    assert art.columns == ["a"]
    assert art.row_count == 2
    assert list(art.frame.columns) == ["a"]
