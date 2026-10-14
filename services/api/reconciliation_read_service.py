"""Bounded, storage-agnostic reader for persisted reconciliation projections."""
from __future__ import annotations

import json
import heapq
from collections.abc import Iterable, Iterator
from typing import Any

from services.runtime.perf.table_io import iter_ref_batches
from services.runtime.perf.table_transport import is_table_ref
from services.runtime.reconciliation.cursor import RowPosition, decode_cursor, encode_cursor
from services.runtime.reconciliation.models import ProjectedRow

STATUS_RANK = {"match": 0, "missing_right": 1, "missing_left": 2, "mismatch": 3}


class ProjectionStorageError(RuntimeError):
    """A persisted projection is malformed or its detail object is unavailable."""


def _mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return parsed
    raise ProjectionStorageError("projected row is not an object")


def _rows(projection: dict[str, Any]) -> Iterator[dict[str, Any]]:
    inline = projection.get("rows_inline_json")
    if inline is not None:
        for row in inline:
            yield _mapping(row)
        return
    ref = projection.get("rows_object_ref")
    if ref is None:
        if int(projection.get("row_count") or 0) == 0:
            return
        raise ProjectionStorageError("projection detail storage is missing")
    if not is_table_ref(ref) or ref.get("format") != "parquet":
        raise ProjectionStorageError("projection detail must be a Parquet TableRef")
    try:
        for batch in iter_ref_batches(ref):
            for row in batch.to_dict(orient="records"):
                yield _mapping(row)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        raise ProjectionStorageError("projection detail object is unavailable") from exc


def _position(row: dict[str, Any]) -> RowPosition:
    status = str(row.get("status"))
    if status not in STATUS_RANK:
        raise ProjectionStorageError("projected row has an invalid status")
    key_token = json.dumps(row.get("key") or {}, sort_keys=True, default=str, separators=(",", ":"))
    return RowPosition(STATUS_RANK[status], key_token, str(row.get("row_id") or ""))


def read_page(
    projections: Iterable[dict[str, Any]], *, page_size: int, cursor: str | None,
    statuses: frozenset[str], cursor_secret: bytes,
) -> tuple[list[ProjectedRow], str | None]:
    """Scan immutable, pre-sorted rows while retaining at most page_size + 1 rows."""
    after = decode_cursor(cursor, cursor_secret) if cursor else None
    found: list[tuple[RowPosition, ProjectedRow]] = []

    def positioned(projection: dict[str, Any]):
        for raw in _rows(projection):
            position = _position(raw)
            yield position, raw

    streams = [positioned(p) for p in projections if p.get("status") == "ready"]
    try:
        for position, raw in heapq.merge(*streams, key=lambda item: item[0]):
            if after is not None and position <= after:
                continue
            if statuses and raw.get("status") not in statuses:
                continue
            found.append((position, ProjectedRow.model_validate(raw)))
            if len(found) > page_size:
                break
    finally:
        for stream in streams:
            stream.close()
    page = found[:page_size]
    next_cursor = encode_cursor(page[-1][0], cursor_secret) if len(found) > page_size else None
    return [row for _, row in page], next_cursor
