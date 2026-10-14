"""Join inference binds exact persisted source identities, never filenames."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.api import _intake_join_infer_samples as subject
from services.api._source_sample_resolver import SourceSampleResolutionError


def test_join_inference_preserves_requested_side_order(monkeypatch):
    left_frame = SimpleNamespace(columns=["left_key"])
    right_frame = SimpleNamespace(columns=["right_key"])

    def load(_spec, _tenant, _session, *, source_names):
        assert source_names == {"B", "A"}
        return SimpleNamespace(source_files={
            "A": [SimpleNamespace(filename="same.csv", value=left_frame)],
            "B": [SimpleNamespace(filename="same.csv", value=right_frame)],
        })

    monkeypatch.setattr(subject, "load_persisted_samples", load)
    assert subject.load_join_source_frames({}, "t", "s", "B", "A") == [
        right_frame, left_frame,
    ]


def test_join_inference_refuses_ambiguous_multi_file_source(monkeypatch):
    frame = SimpleNamespace(columns=["key"])
    monkeypatch.setattr(subject, "load_persisted_samples", lambda *_args, **_kwargs: (
        SimpleNamespace(source_files={
            "A": [SimpleNamespace(value=frame), SimpleNamespace(value=frame)],
            "B": [SimpleNamespace(value=frame)],
        })
    ))
    with pytest.raises(SourceSampleResolutionError, match="AMBIGUOUS_SOURCE_SAMPLE: A"):
        subject.load_join_source_frames({}, "t", "s", "A", "B")
