"""Pass-by-reference transport for bulk tabular step data — the core OOM fix.

Generic-tier generalization of ``activities/tax.py:_stash/_load``. Instead of
serializing a large DataFrame to JSON ``records`` across the Temporal activity
boundary (which exploded ~10-25x and OOM-killed the worker even at 16Gi on a
516MB report), a large frame is spilled ONCE to columnar **Parquet** in the
object store and a compact ``TableRef`` handle crosses the boundary. The
consuming step lazily reads it back (column-projected). Small frames stay inline
as records — parity-preserving and no S3 round-trip on tiny steps.

Invariants (architecture-conformance + the perf review):
  * GENERIC: one door for every lane (ai_generated, tax, intake), no per-usecase.
  * DETERMINISM: the spill WRITE and the resolve READ both run INSIDE the
    ``run_skill_spec`` activity (never the deterministic workflow body); the
    ``TableRef`` is opaque JSON the body passes through unchanged. The object key
    is CONTENT-ADDRESSED so an at-least-once retry re-spills to the SAME key
    (replay-stable).
  * PARITY: the consuming seam (``interpreter._records_to_frame``) resolves a
    ``TableRef`` to a DataFrame, so BOTH engines feed the ops an equivalent frame
    (dev keeps the live frame; Temporal spills+resolves).
  * FAIL-LOUD: a spill that cannot be verified-persisted RAISES (never silently
    inline the megabytes back into history → re-OOM); a resolve of a missing/
    unreadable ref RAISES (``download_from_s3`` is fail-loud).

Heavy imports (pandas, boto3 via _s3) are FUNCTION-LOCAL so this module is safe to
import from the Temporal workflow sandbox (which restricts boto/urllib3 imports).
"""
from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from typing import Any

logger = logging.getLogger("agentos.perf.table_transport")

TABLE_REF_KIND = "agentos.table_ref/v1"

# Inline frame-envelope: carries a 0-ROW frame's column SCHEMA alongside its
# (empty) records across the inline-records activity boundary. A frame WITH rows
# round-trips its columns for free (the record dict keys ARE the columns); a 0-row
# frame serialized with ``df.to_dict('records')`` collapses to ``[]`` and DROPS the
# schema, so a downstream op rebuilding ``pd.DataFrame([])`` sees 0 columns and
# raises "column X not found". The envelope is the inline-path analogue of the
# TableRef's ``columns`` list (which already preserves schema for SPILLED frames),
# so BOTH transports — inline and pass-by-reference — keep columns on empty frames.
FRAME_ENVELOPE_KIND = "agentos.frame_envelope/v1"


def is_table_ref(v: Any) -> bool:
    """True iff ``v`` is a TableRef handle (a small JSON dict, not a frame)."""
    return isinstance(v, dict) and v.get("__kind__") == TABLE_REF_KIND


def is_frame_envelope(v: Any) -> bool:
    """True iff ``v`` is an inline frame-envelope — a 0-row frame's column schema
    carried as ``{__kind__, columns, records}``. Pure (no heavy deps), so a consumer
    seam can TEST a value without importing pandas/boto. Distinct ``__kind__`` from a
    TableRef, so the two transports never collide."""
    return (
        isinstance(v, dict)
        and v.get("__kind__") == FRAME_ENVELOPE_KIND
        and isinstance(v.get("columns"), list)
    )


def frame_to_inline(df) -> Any:
    """Serialize ``df`` to its inline JSON form for the activity boundary, PRESERVING
    the column schema of an empty frame.

    * A frame WITH rows and no transport sidecar → plain ``records``
      (``list[dict]``): the UNCHANGED legacy wire shape. An EMPTY lineage snapshot
      counts as NO sidecar (``lineage_payload``), so a workflow that carries no
      formula provenance keeps byte-identical output to before the feature.
    * A frame carrying NON-EMPTY column-lineage → a frame-envelope even when
      non-empty, so the generic one-op-per-worker DAG does not lose provenance at the
      activity boundary.
    * A 0-ROW frame that still declares columns → a compact ``frame-envelope``
      ``{__kind__, columns, records: []}`` so the schema survives a bare ``[]`` that
      would otherwise drop it. GENERIC: keyed ONLY on (rows == 0 and columns present)
      — no per-usecase / column-name logic.
    * A truly schema-less empty frame (0 rows AND 0 columns) → ``[]`` (nothing to
      preserve)."""
    records = df.to_dict(orient="records")
    from services.runtime.specs.formula_lineage import FRAME_ATTR, lineage_payload
    lineage = lineage_payload(df.attrs.get(FRAME_ATTR))
    if lineage is not None or (not records and len(df.columns) > 0):
        envelope = {
            "__kind__": FRAME_ENVELOPE_KIND,
            "columns": [str(c) for c in df.columns],
            "records": records,
        }
        if lineage is not None:
            envelope["_column_lineage"] = lineage
        return envelope
    return records


def frame_from_envelope(value: dict):
    """Rebuild a DataFrame WITH its columns from an inline frame-envelope. Gate the
    call with :func:`is_frame_envelope`. Envelopes may carry zero rows (schema only)
    or non-empty records plus a transport sidecar; both round-trip order-stably."""
    import pandas as pd

    cols = [str(c) for c in (value.get("columns") or [])]
    records = value.get("records") or []
    frame = pd.DataFrame.from_records(records, columns=cols or None) if records else pd.DataFrame(columns=cols)
    from services.runtime.specs.formula_lineage import attach_lineage, lineage_from_dict
    if value.get("_column_lineage") is not None:
        attach_lineage(frame, lineage_from_dict(value.get("_column_lineage")))
    return frame


def _spill_threshold_bytes() -> int:
    try:
        from services.api.config import settings
        return int(getattr(settings, "table_spill_threshold_bytes", 1_000_000))
    except Exception:  # noqa: BLE001 - config optional in pure-unit contexts
        return 1_000_000


def _s3_available() -> bool:
    """True iff an object store is configured. Without it (a local-only dev/pytest
    run with no MinIO) we CANNOT spill — fall back to inline records rather than
    fail the run, mirroring the artifact path's presence-gated skip (both endpoint
    AND bucket must be set)."""
    try:
        from services.api.config_infra import get_s3_bucket_if_set, get_s3_endpoint
        return bool(get_s3_endpoint() and get_s3_bucket_if_set())
    except Exception:  # noqa: BLE001
        return False


def _frame_nbytes(df) -> int:
    """Cheap (deep=False) in-memory size estimate. RETAINED for callers/metrics that
    want the in-memory footprint; NOT used for the spill decision anymore — that now
    uses ``_estimated_serialized_bytes`` (the true wire cost)."""
    try:
        return int(df.memory_usage(index=True, deep=False).sum())
    except Exception:  # noqa: BLE001
        return 0


def _estimated_serialized_bytes(df) -> int:
    """Estimate the JSON-**records** byte size the frame becomes at the Temporal
    boundary — the quantity Temporal's 2 MiB payload limit actually enforces.

    Root cause of the [TMPRL1103] class (run_6a19141aba3147a1): the spill decision
    used ``memory_usage(deep=False)`` (8-byte pointers for object columns) which
    UNDER-counts string data ~2-3x and has no relation to the serialized size. A
    frame measuring 991,700 B deep=False serialized to 2,404,822 B JSON → crossed
    inline → exceeded 2 MiB. We now measure the wire cost directly.

    Cheap + accurate: serialize a bounded SAMPLE of rows the same way the boundary
    coerces them (``to_dict('records')`` → JSON) and extrapolate linearly by row
    count. O(sample), never explodes a huge frame.
    """
    try:
        import json
        n = int(len(df))
        if n == 0:
            return 0
        sample_n = min(n, 200)
        sample = df.head(sample_n).to_dict("records")
        # Match Temporal's JSON payload encoding so the estimate reflects the true WIRE
        # bytes: ensure_ascii=True (non-ASCII — e.g. Vietnamese finance text — escapes to
        # \uXXXX, up to 6 B/char, NOT the 2-3 B of raw UTF-8) + compact separators.
        # Under-counting non-ASCII was exactly how a crossing frame could stay inline.
        sample_bytes = len(json.dumps(
            sample, default=str, ensure_ascii=True, separators=(",", ":")).encode("utf-8"))
        return int(sample_bytes * (n / sample_n))
    except Exception:  # noqa: BLE001 - estimate only; on failure prefer an OVER-count (deep=True)
        try:
            return int(df.memory_usage(index=True, deep=True).sum())
        except Exception:  # noqa: BLE001
            return _frame_nbytes(df)


def _safe_name(name: str) -> str:
    return "".join(c if (c.isalnum() or c in "-_.") else "_" for c in str(name))[:48] or "out"


def _serialize_frame_to_file(df, path: str) -> str:
    """Serialize ``df`` to ``path`` and return the format. Prefer columnar **Parquet**
    (pyarrow: dtype-faithful + column projection on read); FALL BACK to pickle on ANY
    parquet failure — a missing engine OR data parquet can't represent (e.g. a real
    report column with a Python int wider than int64: an MST/20-digit code parsed
    huge → ``OverflowError``/pyarrow conversion error). Pickle handles arbitrary
    Python objects with the same fidelity as tax.py:_stash. Writing to a FILE (not an
    in-RAM buffer) keeps the spill's peak memory near the frame itself, not 2× it."""
    try:
        df.to_parquet(path, engine="pyarrow", index=False)
        return "parquet"
    except Exception as exc:  # noqa: BLE001 - parquet is best-effort; pickle is the universal fallback
        logger.warning("parquet spill failed (%s) — falling back to pickle", exc)
        df.to_pickle(path)
        return "pickle"


def _persist_spill_file(
    path: str, *, fmt: str, rows: int, columns: "list", run_id: str, step_id: str, name: str
) -> dict:
    """Content-address ``path``, upload it under the run/step spill key, verify it
    persisted (FAIL-LOUD), record the metric, and return a compact ``TableRef``.

    Does NOT delete ``path`` — the caller owns the temp file lifecycle. Shared by
    :func:`spill_frame` (serialize a live frame, then persist) and
    :func:`spill_table_file` (an already-written Parquet from the chunked/streaming
    op path, which was NEVER materialized whole in memory). The key is CONTENT-ADDRESSED
    so an at-least-once retry re-spills to the SAME key (replay-stable)."""
    from services.runtime.activities._s3 import upload_to_s3, _s3_object_exists

    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    content_hash = h.hexdigest()[:16]
    size = os.path.getsize(path)
    suffix = ".parquet" if fmt == "parquet" else ".pkl"
    key = f"runs/{run_id}/spill/{step_id}/{_safe_name(name)}-{content_hash}{suffix}"
    upload_to_s3(key, path)  # str path → upload_file (multipart, streams from disk)
    if not _s3_object_exists(key):
        raise RuntimeError(
            f"perf.table_transport: spill failed to persist (key={key}); refusing "
            f"to inline {size} bytes back into history")
    try:
        from services.runtime.perf import metrics as _m
        _m.record_spill(size)
    except Exception:  # noqa: BLE001 - metrics must never break a run
        pass
    ref = {
        "__kind__": TABLE_REF_KIND,
        "uri": key,
        "format": fmt,
        "rows": int(rows),
        "columns": [str(c) for c in columns],
        "bytes": int(size),
        "content_hash": content_hash,
    }
    logger.info("table spill ok (rows=%d cols=%d bytes=%d fmt=%s key=%s)",
                ref["rows"], len(ref["columns"]), ref["bytes"], fmt, key)
    return ref


def spill_frame(df, *, run_id: str, step_id: str, name: str = "out") -> dict:
    """Write ``df`` to the object store under a content-addressed run/step key and
    return a compact ``TableRef``. Serializes to a temp FILE then uploads it
    (streaming from disk), so peak memory stays near the frame. FAIL-LOUD on a
    non-persisting spill."""
    fd, tmp = tempfile.mkstemp(suffix=".spill")
    os.close(fd)
    try:
        # Row provenance is a transport sidecar, not Parquet schema metadata. Strip it
        # from a shallow view before serialization (no data-buffer copy), then encode a
        # compact sequential seed on the TableRef below. Otherwise pyarrow attempts to
        # JSON-encode RowLineage dataclasses and needlessly falls back to pickle.
        from services.runtime.reconciliation.provenance import ATTR_KEY, REF_KEY, compact_source_seed
        row_seed = compact_source_seed(df)
        serializable = df
        if ATTR_KEY in df.attrs:
            serializable = df.copy(deep=False)
            serializable.attrs.pop(ATTR_KEY, None)
        fmt = _serialize_frame_to_file(serializable, tmp)
        ref = _persist_spill_file(
            tmp, fmt=fmt, rows=len(df), columns=[str(c) for c in df.columns],
            run_id=run_id, step_id=step_id, name=name,
        )
        from services.runtime.specs.formula_lineage import FRAME_ATTR, lineage_payload
        lineage = lineage_payload(df.attrs.get(FRAME_ATTR))
        if lineage is not None:
            ref["_column_lineage"] = lineage
        if row_seed is not None:
            ref[REF_KEY] = row_seed
        return ref
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def spill_table_file(
    path: str, *, run_id: str, step_id: str, name: str, rows: int, columns: "list"
) -> dict:
    """Spill an ALREADY-WRITTEN columnar **Parquet** file (the chunked/streaming op
    output) to the run/step spill key and return a ``TableRef`` — the pass-by-reference
    twin of :func:`spill_frame` for a frame that was streamed to disk in row-group
    batches and so was NEVER held whole in memory. The caller owns ``path`` (deletes it).
    """
    return _persist_spill_file(
        path, fmt="parquet", rows=rows, columns=columns,
        run_id=run_id, step_id=step_id, name=name,
    )


def _assert_spill_uri(ref: dict) -> str:
    """Validate + return a TableRef's object key. Defense-in-depth: a TableRef is
    producer-generated (it travels only through the run's own blackboard, never from
    user input), but VALIDATE the key shape anyway so a malformed/forged ref can NEVER
    read an arbitrary object — the key MUST be the run/step-scoped spill key this module
    writes (no path traversal, no cross-run/source read). Cheap + fail-loud; never silent.
    Shared by :func:`resolve_ref` and the chunked row-group reader (``perf.table_io``)."""
    uri = ref.get("uri")
    if not isinstance(uri, str) or not uri:
        raise ValueError(f"perf.table_transport: TableRef has no uri ({ref!r})")
    if not uri.startswith("runs/") or "/spill/" not in uri or ".." in uri:
        raise ValueError(
            f"perf.table_transport: refusing to resolve out-of-scope TableRef uri "
            f"{uri!r} (must be a runs/<run>/spill/<step>/… key)")
    return uri


def resolve_ref(ref: dict, *, columns: "list[str] | None" = None):
    """Read a ``TableRef`` back into a DataFrame (optionally column-projected).
    FAIL-LOUD: a missing/unreadable object raises (``download_from_s3``)."""
    import pandas as pd
    from services.runtime.activities._s3 import download_from_s3

    uri = _assert_spill_uri(ref)

    fmt = ref.get("format") or ("pickle" if uri.endswith(".pkl") else "parquet")
    fd, tmp = tempfile.mkstemp(suffix=(".pkl" if fmt == "pickle" else ".parquet"))
    os.close(fd)
    try:
        download_from_s3(uri, tmp)  # fail-loud on miss
        if fmt == "pickle":
            frame = pd.read_pickle(tmp)
            if columns is not None:
                frame = frame[columns]  # projection (pickle reads the whole frame)
        else:
            frame = pd.read_parquet(tmp, columns=columns, engine="pyarrow")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    try:
        from services.runtime.perf import metrics as _m
        _m.record_resolve()
    except Exception:  # noqa: BLE001
        pass
    from services.runtime.specs.formula_lineage import attach_lineage, lineage_from_dict
    if ref.get("_column_lineage") is not None:
        attach_lineage(frame, lineage_from_dict(ref.get("_column_lineage")))
    from services.runtime.reconciliation.provenance import attach_ref_rows
    frame = attach_ref_rows(ref, frame)
    return frame


def maybe_resolve(value, *, columns: "list[str] | None" = None):
    """Resolve ``value`` to a DataFrame if it is a TableRef OR an inline
    frame-envelope, else return it as-is. The single consumer-side door (used by the
    interpreter's records→frame seam and the merge/join leaf resolve). An envelope
    rebuilds a 0-row frame WITH its columns so a downstream op never sees a 0-column
    frame; column projection is moot on an empty frame, so it is ignored there."""
    if is_table_ref(value):
        return resolve_ref(value, columns=columns)
    if is_frame_envelope(value):
        return frame_from_envelope(value)
    return value


#: Largest total (JSON bytes) of the spilled tables held by the cells of one input table
#: (#1887). A cell cannot be streamed like a table input (``table_chunk_threshold_bytes``): all
#: of it stays in memory and every per-row expression walks it, so a table this size is the
#: wrong shape for a cell. 16 × the default spill threshold, far below the worker's memory limit.
MAX_TABLES_IN_CELLS_BYTES = 8_000_000


def table_cells_too_large(message: str) -> Exception:
    """The ONE error for "too much of a spilled table for this use". Non-retryable: the next
    attempt reads the same table, so the run stops on the real cause."""
    from temporalio.exceptions import ApplicationError
    return ApplicationError(message, type="TableCellsTooLarge", non_retryable=True)


def _holds_table_ref(value: Any) -> bool:
    if isinstance(value, dict):
        return is_table_ref(value) or any(_holds_table_ref(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_holds_table_ref(v) for v in value)
    return False


def _table_as_cell(ref: dict, spent: int) -> tuple[list, int]:
    """``ref``'s rows as the ``list[dict]`` they are inline, and the bytes they add. The size
    is checked twice: the stored size spares reading a table that cannot fit, the JSON size is
    what the cap means (a Parquet file is smaller than its rows)."""
    import json

    from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs

    def _check(size: int) -> None:
        if spent + size > MAX_TABLES_IN_CELLS_BYTES:
            raise table_cells_too_large(
                f"spilled table {ref.get('uri')} ({ref.get('rows')} rows, {size} bytes) does not "
                f"fit in a row cell: the tables in this input's cells would total {spent + size} "
                f"bytes, over the cap of {MAX_TABLES_IN_CELLS_BYTES}; filter it or keep only the "
                f"columns needed in an earlier step, or give the step the table as its own input")

    _check(int(ref.get("bytes") or 0))
    rows = jsonsafe_outputs({"t": resolve_ref(ref)})["t"]
    if is_frame_envelope(rows):  # a table with lineage: a cell holds its rows, not the sidecar
        rows = rows["records"]
    size = len(json.dumps(rows, default=str))
    _check(size)
    return rows, size


def inline_cell_tables(records: list[dict]) -> list[dict]:
    """``records`` with every ``TableRef`` in a row's cells replaced by that table's rows (#1887).

    ``rows: [{actions: ${s.rows}}]`` puts a whole table into one cell. Small, the cell is the
    list of rows; spilled, it is the handle, which an expression reading the cell cannot use,
    so whether a step worked depended on the data size. Rows go through ``jsonsafe_outputs``,
    the conversion an inline table gets, so a Parquet list cell is a list (nested shape:
    #1891). A table named twice is read once. No handle ⇒ ``records`` itself, unchanged. A
    missing object raises (``resolve_ref``); too much data: :func:`table_cells_too_large`."""
    if not any(_holds_table_ref(cell) for row in records for cell in row.values()):
        return records
    read: dict[Any, list] = {}
    spent = 0

    def _inline(value: Any) -> Any:
        nonlocal spent
        if is_table_ref(value):
            uri = value.get("uri")
            if uri not in read:
                read[uri], size = _table_as_cell(value, spent)
                spent += size
            return read[uri]
        if isinstance(value, dict):
            return {k: _inline(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [_inline(v) for v in value]
        return value

    return [{k: _inline(v) for k, v in row.items()} for row in records]


def spill_if_large(value, *, run_id: str, step_id: str, name: str = "out"):
    """Recursively replace large-DataFrame leaves in ``value`` with TableRefs;
    everything else (small frames, dicts, lists, scalars) passes through. Small
    frames are LEFT for the caller's records coercion (parity). Returns the
    (possibly ref-substituted) structure.

    A ``ReportArtifact``-like object (a dataclass carrying a heavy
    ``frame: DataFrame`` — the TERMINAL report output) is the OTHER 516MB path: the
    caller's ``_coerce`` would expand ``vars(artifact)['frame']`` to records and
    re-explode at the boundary. So descend into such an object too — spill its large
    ``frame`` and return a NEW dict mirror (NEVER mutate the live object: the dev
    engine keeps that same instance in vars_). Parity with ``_coerce`` is ENFORCED by
    using the object's own ``public_dict()`` projection when it offers one, not
    assumed from a ``vars()`` mirror."""
    if not run_id or not step_id or not _s3_available():
        return value
    import pandas as pd

    threshold = _spill_threshold_bytes()

    def _walk(v, path):
        if isinstance(v, pd.DataFrame):
            if _estimated_serialized_bytes(v) >= threshold:
                return spill_frame(v, run_id=run_id, step_id=step_id, name=path)
            return v
        if isinstance(v, dict):
            return {k: _walk(val, f"{path}.{k}" if path else str(k)) for k, val in v.items()}
        if isinstance(v, (list, tuple)):
            return [_walk(item, f"{path}[{i}]") for i, item in enumerate(v)]
        # ReportArtifact-like: a non-dict/list object whose ``frame`` attr is a heavy
        # DataFrame. Mirror it to a dict with the frame spilled (a downstream that
        # reads ``${report.frame}`` resolves the ref; the report is already
        # materialized to its CSV artifact, so this boundary copy is pure overhead).
        frame_attr = getattr(v, "frame", None)
        if isinstance(frame_attr, pd.DataFrame) and not isinstance(v, type):
            # Prefer the object's OWN public projection so this mirror and the
            # caller's ``_coerce`` cannot drift: a raw ``vars()`` mirror silently
            # publishes every private field an object later grows (that is exactly how
            # the in-process formula sidecar reached persisted ``outputs_json``).
            public = getattr(v, "public_dict", None)
            src = public() if callable(public) else getattr(v, "__dict__", None)
            if isinstance(src, dict):
                return {k: _walk(val, f"{path}.{k}" if path else str(k))
                        for k, val in src.items()}
        return v

    return _walk(value, name)
