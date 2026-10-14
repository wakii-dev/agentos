"""Persisted dry-run must not green-light a source-less synthetic execution."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.api import _intake_dry_run_persisted as subject
from services.api._source_sample_resolver import SourceSampleResolutionError


def test_persisted_dry_run_requires_real_source_data(monkeypatch):
    monkeypatch.setattr(subject, "load_persisted_samples", lambda *_args, **_kwargs: (
        SimpleNamespace(source_files={}, source_values={})
    ))
    with pytest.raises(SourceSampleResolutionError, match="MISSING_SOURCE_SAMPLE"):
        subject.dry_run_persisted_samples({"intake": {}}, "tenant", "session", "Team")
