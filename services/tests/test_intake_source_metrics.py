"""Focused tests for Teams intake source fallback telemetry."""
from __future__ import annotations

from unittest.mock import MagicMock

from services.api import intake_source_metrics as metrics


def _counter_value(reason: str) -> float:
    child = metrics.TEAMS_INTAKE_SOURCE_FALLBACK.labels(reason=reason)
    return float(child._value.get())


def test_records_uploaded_document_unavailable() -> None:
    reason = metrics.UPLOADED_DOCUMENT_UNAVAILABLE
    before = _counter_value(reason)

    metrics.record_intake_source_fallback(reason)

    assert _counter_value(reason) == before + 1


def test_unknown_reason_is_rejected_without_new_label(caplog) -> None:
    labels = MagicMock(wraps=metrics.TEAMS_INTAKE_SOURCE_FALLBACK.labels)
    original = metrics.TEAMS_INTAKE_SOURCE_FALLBACK.labels
    metrics.TEAMS_INTAKE_SOURCE_FALLBACK.labels = labels
    try:
        metrics.record_intake_source_fallback("session-specific-error")
    finally:
        metrics.TEAMS_INTAKE_SOURCE_FALLBACK.labels = original

    labels.assert_not_called()
    assert "rejected unknown reason" in caplog.text


def test_metric_failure_never_breaks_intake(monkeypatch, caplog) -> None:
    labels = MagicMock(side_effect=RuntimeError("registry unavailable"))
    monkeypatch.setattr(metrics.TEAMS_INTAKE_SOURCE_FALLBACK, "labels", labels)

    metrics.record_intake_source_fallback(metrics.UPLOADED_DOCUMENT_UNAVAILABLE)

    assert "metric write failed" in caplog.text
