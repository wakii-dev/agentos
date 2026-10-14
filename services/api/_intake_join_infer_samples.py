"""Resolve the two explicit source samples used for join-key inference."""
from __future__ import annotations

from typing import Any

from ._source_sample_resolver import SourceSampleResolutionError, load_persisted_samples


def load_join_source_frames(
    spec: dict | None, tenant_id: str, session_id: str,
    left_source: str, right_source: str,
) -> list[Any]:
    """Return exactly one tabular frame per named source, in requested side order."""
    if not isinstance(spec, dict) or not left_source or not right_source:
        raise SourceSampleResolutionError("MISSING_SOURCE_BINDING", left_source or right_source)
    if left_source == right_source:
        raise SourceSampleResolutionError("AMBIGUOUS_SOURCE_SAMPLE", left_source)
    bundle = load_persisted_samples(
        spec, tenant_id, session_id, source_names={left_source, right_source},
    )
    frames: list[Any] = []
    for source_name in (left_source, right_source):
        files = bundle.source_files.get(source_name) or []
        if len(files) != 1 or not hasattr(files[0].value, "columns"):
            raise SourceSampleResolutionError("AMBIGUOUS_SOURCE_SAMPLE", source_name)
        frames.append(files[0].value)
    return frames
