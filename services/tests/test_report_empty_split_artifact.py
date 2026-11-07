"""A ``report`` deliverable that yields NO file must not fall back to ``<op>.csv``
(spec hr-16-work-assignment-decision AD-13, GitLab #1931).

``split_by`` over an empty table returns a ``bundle`` artifact with ``deliveries=()``. The
materializer used to treat "no deliveries" as the legacy frame-only artifact and invented a
``report.csv`` for it; the legacy path is only for the csv/xlsx frame artifact.
"""

from __future__ import annotations

import asyncio

import pandas as pd

from services.runtime.operations import report
from services.runtime.operations.base import OpContext, ReportArtifact
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.report_artifact_output import materialize_report_artifacts


class _Store:
    def __init__(self) -> None:
        self.rows: list[tuple] = []

    def add_artifact(self, run_id, name, path, content_type=None, size_bytes=None):
        self.rows.append((run_id, name, path, content_type, size_bytes))
        return len(self.rows)


def _split_report(frame: pd.DataFrame) -> ReportArtifact:
    params = {"deliverables": [{"channel": "download", "format": "csv", "split_by": "shop",
                                "filename": "QD_{{shop}}.csv"}]}
    ctx = OpContext(expr=ExprEngine(), extra={})
    return asyncio.run(report.execute(params, frame, ctx))


def _materialize(artifact, monkeypatch):
    # Object storage "configured": every frame stream reports a size, so a fallback file WOULD
    # be recorded as an artifact.
    monkeypatch.setattr(
        "services.runtime.perf.artifact_streamer.stream_frame_to_csv", lambda *a, **k: 10)
    store, warnings = _Store(), []
    written = materialize_report_artifacts(
        {"report": artifact}, run_id="run-1", step_id="s03", store=store,
        warnings_out=warnings, tenant_id="long_chau")
    return written, store, warnings


def test_empty_split_by_registers_no_fallback_file(monkeypatch):
    artifact = _split_report(pd.DataFrame())
    assert artifact.format == "bundle" and artifact.deliveries == ()
    written, store, _ = _materialize(artifact, monkeypatch)
    assert written == [] and store.rows == []


def test_empty_typed_split_by_registers_no_fallback_file(monkeypatch):
    artifact = _split_report(pd.DataFrame({"shop": []}))
    written, store, _ = _materialize(artifact, monkeypatch)
    assert written == [] and store.rows == []


def test_legacy_frame_artifact_still_gets_its_default_file(monkeypatch):
    frame = pd.DataFrame({"a": [1]})
    artifact = ReportArtifact(format="csv", filename=None, columns=["a"], row_count=1, frame=frame)
    written, store, _ = _materialize(artifact, monkeypatch)
    assert written == ["report.csv"] and [r[1] for r in store.rows] == ["report.csv"]
