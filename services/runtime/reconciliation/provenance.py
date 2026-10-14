"""Compact row-provenance sidecar and generic propagation helpers.

The carrier uses ``DataFrame.attrs`` so technical metadata never becomes a user
column. Public serializers do not include attrs; only the opt-in projector reads it.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Iterable

import pandas as pd

from .masking import sanitized_basename

ATTR_KEY = "_agentops_row_provenance_v1"
REF_KEY = "_row_provenance_seed"
DEFAULT_MAX_SOURCES = 16


@dataclass(frozen=True, slots=True, order=True)
class SourcePointer:
    source_id: str
    source_file: str | None = None
    sheet: str | None = None
    row_number: int | None = None

    def __post_init__(self) -> None:
        if not self.source_id:
            raise ValueError("source_id must be non-empty")
        if self.row_number is not None and self.row_number < 1:
            raise ValueError("row_number must be >= 1")

    def public_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "source_file": sanitized_basename(self.source_file),
            "sheet": self.sheet,
            "row_number": self.row_number,
        }


@dataclass(frozen=True, slots=True)
class RowLineage:
    sources: tuple[SourcePointer, ...] = ()
    matched_count: int = 0
    date_range: tuple[str, str] | None = None
    truncated: bool = False


def attach_source_rows(
    frame: pd.DataFrame,
    *,
    source_id: str,
    source_file: str | None = None,
    sheet: str | None = None,
    first_row_number: int = 1,
) -> pd.DataFrame:
    """Attach one source pointer per row without mutating the caller's frame."""
    if first_row_number < 1:
        raise ValueError("first_row_number must be >= 1")
    result = frame.copy()
    result.attrs[ATTR_KEY] = tuple(
        RowLineage((SourcePointer(source_id, source_file, sheet, first_row_number + i),), 1)
        for i in range(len(result))
    )
    return result


def opaque_source_id(value: str) -> str:
    """Return a stable opaque id without exposing an object key or local path."""
    return "src_" + sha256(value.encode("utf-8")).hexdigest()[:24]


def attach_ref_source(
    ref: dict,
    *,
    source_id: str,
    source_file: str | None = None,
    sheet: str | None = None,
    first_row_number: int = 1,
) -> dict:
    """Attach one compact sequential-source seed to an internal TableRef."""
    if first_row_number < 1:
        raise ValueError("first_row_number must be >= 1")
    result = dict(ref)
    result[REF_KEY] = {
        "source_id": source_id,
        "source_file": sanitized_basename(source_file),
        "sheet": sheet,
        "first_row_number": first_row_number,
    }
    return result


def attach_ref_rows(ref: dict, frame: pd.DataFrame, *, row_offset: int = 0) -> pd.DataFrame:
    """Expand a compact TableRef seed only for the currently materialized rows."""
    seed = ref.get(REF_KEY)
    if not isinstance(seed, dict):
        return frame
    return attach_source_rows(
        frame,
        source_id=str(seed.get("source_id") or ""),
        source_file=seed.get("source_file"),
        sheet=seed.get("sheet"),
        first_row_number=int(seed.get("first_row_number", 1)) + row_offset,
    )


def compact_source_seed(frame: pd.DataFrame) -> dict | None:
    """Encode sequential single-source lineage; return None for richer mappings."""
    rows = lineage_rows(frame)
    if not rows:
        return None
    first = rows[0]
    if len(first.sources) != 1 or first.truncated:
        return None
    pointer = first.sources[0]
    start = pointer.row_number
    if start is None:
        return None
    for offset, row in enumerate(rows):
        if row.matched_count != 1 or row.truncated or len(row.sources) != 1:
            return None
        current = row.sources[0]
        if (
            current.source_id != pointer.source_id
            or current.source_file != pointer.source_file
            or current.sheet != pointer.sheet
            or current.row_number != start + offset
        ):
            return None
    return {
        "source_id": pointer.source_id,
        "source_file": pointer.source_file,
        "sheet": pointer.sheet,
        "first_row_number": start,
    }


def lineage_rows(frame: pd.DataFrame) -> tuple[RowLineage, ...]:
    raw = frame.attrs.get(ATTR_KEY)
    if not isinstance(raw, tuple) or len(raw) != len(frame):
        return tuple(RowLineage() for _ in range(len(frame)))
    if not all(isinstance(item, RowLineage) for item in raw):
        return tuple(RowLineage() for _ in range(len(frame)))
    return raw


def attach_lineage(frame: pd.DataFrame, rows: Iterable[RowLineage]) -> pd.DataFrame:
    result = frame.copy()
    materialized = tuple(rows)
    if len(materialized) != len(result):
        raise ValueError("lineage row count must match frame row count")
    result.attrs[ATTR_KEY] = materialized
    return result


def select_lineage(source: pd.DataFrame, result: pd.DataFrame) -> pd.DataFrame:
    """Propagate lineage for filter/stable selection using preserved index labels."""
    if not source.index.is_unique:
        raise ValueError("cannot preserve selected-row lineage from a non-unique index")
    by_index = dict(zip(source.index.tolist(), lineage_rows(source)))
    try:
        rows = [by_index[index] for index in result.index]
    except KeyError as exc:
        raise ValueError("result contains an index absent from source") from exc
    return attach_lineage(result, rows)


def derive_lineage(source: pd.DataFrame, result: pd.DataFrame) -> pd.DataFrame:
    """A row-local derive keeps provenance aligned by preserved index label."""
    return select_lineage(source, result)


def union_lineage(
    *rows: RowLineage, max_sources: int = DEFAULT_MAX_SOURCES
) -> RowLineage:
    if max_sources < 1:
        raise ValueError("max_sources must be >= 1")
    sources = sorted(
        {source for row in rows for source in row.sources},
        key=lambda source: (
            source.source_id, source.source_file or "", source.sheet or "",
            source.row_number or 0,
        ),
    )
    kept = tuple(sources[:max_sources])
    dates = [date for row in rows if row.date_range for date in row.date_range]
    matched_count = sum(row.matched_count for row in rows)
    return RowLineage(
        sources=kept,
        matched_count=matched_count,
        date_range=(min(dates), max(dates)) if dates else None,
        truncated=len(sources) > max_sources or any(row.truncated for row in rows),
    )


def aggregate_lineage(
    rows: Iterable[RowLineage], *, max_sources: int = DEFAULT_MAX_SOURCES
) -> RowLineage:
    return union_lineage(*tuple(rows), max_sources=max_sources)


def concat_lineage(frames: Iterable[pd.DataFrame], result: pd.DataFrame) -> pd.DataFrame:
    rows = tuple(row for frame in frames for row in lineage_rows(frame))
    return attach_lineage(result, rows)


def grouped_lineage(
    source: pd.DataFrame,
    result: pd.DataFrame,
    group_by: list[str],
    *,
    max_sources: int = DEFAULT_MAX_SOURCES,
) -> pd.DataFrame:
    """Attach a bounded union of contributing rows to each aggregate row."""
    source_rows = lineage_rows(source)
    if not group_by:
        return attach_lineage(result, [aggregate_lineage(source_rows, max_sources=max_sources)])
    def normalized_key(values: tuple) -> tuple:
        return tuple("__agentops_null_group__" if pd.isna(value) else value for value in values)

    grouped: dict[tuple, list[RowLineage]] = {}
    for position, key in enumerate(source[group_by].itertuples(index=False, name=None)):
        grouped.setdefault(normalized_key(tuple(key)), []).append(source_rows[position])
    output = []
    for key in result[group_by].itertuples(index=False, name=None):
        contributors = grouped.get(normalized_key(tuple(key)))
        if contributors is None:
            raise ValueError("aggregate result contains a group absent from source")
        output.append(aggregate_lineage(contributors, max_sources=max_sources))
    return attach_lineage(result, output)


def strip_lineage(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a public-output copy with the technical carrier removed."""
    result = frame.copy()
    result.attrs.pop(ATTR_KEY, None)
    return result
