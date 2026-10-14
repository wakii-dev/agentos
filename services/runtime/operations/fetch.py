"""``fetch`` operation — the I/O boundary (spec R-03, R-07).

``fetch`` brings external data in (a replayed browser recording, a live portal
pull, an uploaded file, an API). It is the one operation that **cannot run
during a pre-activation trial** — so it is fail-closed: if no concrete data has
been supplied for it, it raises :class:`FetchNotAvailable` (distinct from a hard
error) and the trial surfaces "Mô phỏng (dữ liệu mẫu)" instead of a silent green.

Data is supplied via ``ctx.extra["fetch_data"][op_id]`` (a DataFrame) — set by
the executor for a real run (after replay/upload) or by the trial runner from a
fixture. ``source="upload"`` additionally reads ``ctx.extra["uploads"][name]``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .base import OpContext, OperationError, register


class FetchNotAvailable(OperationError):
    """No concrete data for this fetch (pre-activation / no live capability)."""


@register("fetch", accepted_content_kinds=frozenset({"table", "document", "binary"}))
async def execute(params: dict, data, ctx: OpContext) -> Any:
    # Returns a ``pandas.DataFrame`` for a tabular source, a spilled ``TableRef``
    # (large table passed through), or a ``DocumentEnvelope`` dict (source="url"/
    # document upload) — the interpreter's content-kind gate routes each downstream.
    op_id = ctx.extra.get("_current_op_id")
    fetch_data = ctx.extra.get("fetch_data") or {}
    if op_id and op_id in fetch_data:
        frame = fetch_data[op_id]
        # A LARGE downloaded table was streamed to a columnar Parquet TableRef by the
        # fetch read gateway (perf.table_io.read_large_table) instead of a full pandas
        # frame — pass the ref THROUGH so the downstream op resolves/streams it (the
        # interpreter's resolve seam chunks a large ref, resolves a small one). The
        # fetch op is the I/O boundary; it does not itself read the bytes.
        from services.runtime.perf import table_transport
        if table_transport.is_table_ref(frame):
            return frame
        from services.runtime.document_content import is_document
        if is_document(frame):
            return frame
        from services.runtime.specs.artifact_data import is_binary_ref
        if is_binary_ref(frame):
            return frame
        if not isinstance(frame, pd.DataFrame):
            raise OperationError(
                f"fetch_data[{op_id}] is not table, document, or binary", kind="fetch"
            )
        return frame

    source = params.get("source")
    if source == "upload":
        uploads = ctx.extra.get("uploads") or {}
        name = params.get("name") or op_id
        from services.runtime.document_content import is_document
        if name in uploads and (isinstance(uploads[name], pd.DataFrame) or is_document(uploads[name])):
            return uploads[name]
        raise FetchNotAvailable(f"no uploaded data for {name!r}", op_id=op_id, kind="fetch")

    # recording / live / api: cannot execute without a live capability or a
    # supplied snapshot. Fail-closed — never fabricate an empty green frame.
    raise FetchNotAvailable(
        f"fetch source={source!r} requires live capability or a fixture snapshot; "
        f"none supplied (pre-activation)",
        op_id=op_id,
        kind="fetch",
    )
