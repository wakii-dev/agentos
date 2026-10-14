"""Large-table I/O — read a big CSV/TSV WITHOUT materializing the full frame, and
iterate a spilled Parquet ``TableRef`` in bounded row-group batches.

The OOM this fixes (``docs/design/large-file-read-architecture.html``): the run-path
fetch read every byte of a 516 MB report into ONE pandas frame (``read_csv_robust`` →
``pd.read_csv`` whole-file) that expanded ~2–5× in RAM and OOM-killed a 2 Gi worker.
Each downstream transform also materialized its full input frame.

This module is the shared INPUT-read tier (the OUTPUT-transport tier is
``perf.table_transport``, which it reuses for the columnar Parquet spill + the
run/step key convention + the S3 gateway):

  * :func:`read_large_table` — a CSV/TSV at/above a size threshold is converted to
    columnar **Parquet** in BOUNDED memory (peak ~ one chunk, regardless of file size)
    and returned as a compact ``TableRef``. The file is read in fixed-size row CHUNKS
    (a chunked ``pandas`` reader: ``chunksize=…, dtype=str``) and each chunk is appended to a single
    ``pyarrow.parquet.ParquetWriter`` under ONE locked all-string schema — so the whole
    frame is NEVER materialized. (The old polars ``scan_csv(infer_schema_length=None)
    .sink_parquet`` did NOT truly stream at 500MB+: whole-file schema inference / a
    non-streaming collect blew past a 2Gi worker — exit137 on a real 516MB report.) The
    detected ``(encoding, separator)`` comes from the ONE shared detector
    (``csv_io.detect_csv_format``); pandas decodes the native encoding directly (utf-8 /
    utf-8-sig / utf-16 / latin-1 — no utf-8 transcode pass needed). Every value is read as
    TEXT (``dtype=str``): the schema needs no whole-file inference (chunks never conflict),
    and data fidelity is preserved exactly (a leading-zero code / 20-digit id is NOT
    mangled to an int; a locale number ``"4,428.57"`` is kept verbatim) — downstream ops
    coerce a number locale-aware (``to_numeric_locale`` / ``num()``) exactly when one is
    required, the SAME coercion the small ``read_csv_robust`` path's columns also undergo.
    A small file keeps the exact ``read_csv_robust`` pandas path (parity, no change).

  * :func:`iter_ref_batches` — the SINGLE DRY row-group iterator. Downloads the spilled
    Parquet once to a temp file (streamed from S3) then yields it in ``batch_rows``-sized
    pandas frames via ``pyarrow.ParquetFile.iter_batches`` — peak memory ~ one batch,
    independent of total rows.

  * :class:`ParquetStreamWriter` — append pandas batches to a temp Parquet under a
    LOCKED schema, then spill once to a ``TableRef`` (via ``table_transport``). The
    streaming output side of the chunked filter/derive ops.

  * :func:`is_chunkable_ref` — a Parquet ``TableRef`` big enough to be processed in
    row-group chunks by the ops (threshold-gated; below it a ref resolves inline).

GENERIC: no column names, no use-case markers. Heavy imports (pandas, pyarrow, boto via
``_s3``) are FUNCTION-LOCAL so importing this module stays cheap + sandbox-safe.
"""
from __future__ import annotations

import logging
import os
import tempfile
from typing import Any, Iterator

from services.runtime.perf import table_transport

logger = logging.getLogger("agentops.perf.table_io")


# ── settings knobs (one owner: services.api.config.Settings) ──────────────────

def _setting(name: str, default: int) -> int:
    try:
        from services.api.config import settings
        return int(getattr(settings, name, default))
    except Exception:  # noqa: BLE001 - config optional in pure-unit contexts
        return default


def read_large_threshold_bytes() -> int:
    """Source-byte size at/above which a CSV/TSV is read via the large (Parquet) path."""
    return _setting("table_read_large_threshold_bytes", 8_000_000)


def chunk_threshold_bytes() -> int:
    """Spilled-Parquet size at/above which a ``TableRef`` is processed chunked."""
    return _setting("table_chunk_threshold_bytes", 4_000_000)


def chunk_rows() -> int:
    """Row-group batch size for the chunked read/op path (peak ~ one batch)."""
    n = _setting("table_chunk_rows", 50_000)
    return n if n > 0 else 50_000


# ── chunkability of a spilled ref ─────────────────────────────────────────────

def is_chunkable_ref(value: Any) -> bool:
    """True iff ``value`` is a **Parquet** ``TableRef`` big enough (serialized bytes
    at/above :func:`chunk_threshold_bytes`) to warrant row-group chunked op processing.

    Pickle-format refs (the rare parquet-can't-represent fallback) are NOT chunkable —
    pickle is not row-group seekable — so they resolve whole (the existing path). A
    small ref also resolves inline (parity). Pure/light: only dict + settings, no heavy
    deps — safe for the interpreter's per-op resolve seam to call."""
    if not table_transport.is_table_ref(value):
        return False
    if value.get("format") != "parquet":
        return False
    try:
        return int(value.get("bytes", 0)) >= chunk_threshold_bytes()
    except (TypeError, ValueError):
        return False


def resolve_ref_full(ref: dict, *, columns: "list[str] | None" = None):
    """Materialize a ``TableRef`` to a full DataFrame — the explicit fallback an op
    takes when its params are NOT chunkable for an (otherwise chunkable) ref."""
    return table_transport.resolve_ref(ref, columns=columns)


# ── DRY row-group iterator over a spilled Parquet ref ─────────────────────────

def iter_ref_batches(
    ref: dict, *, columns: "list[str] | None" = None, batch_rows: int | None = None
) -> Iterator[Any]:
    """Yield a spilled Parquet ``TableRef`` as a sequence of pandas DataFrames, one
    ``batch_rows``-sized row-group batch at a time — the SINGLE shared chunked reader.

    Peak memory ~ one batch (the Parquet schema is fixed, so each batch's dtypes equal a
    whole-file ``read_parquet`` — exact parity with the materialized path). The object is
    downloaded once to a temp file (streamed from S3, bounded); the temp is removed when
    the generator is exhausted or closed. A non-Parquet ref (pickle fallback) can't be
    row-group streamed -> it resolves whole and is yielded as a single frame. FAIL-LOUD on
    a missing/forged ref (shared ``_assert_spill_uri`` guard)."""
    if table_transport.is_frame_envelope(ref):
        # A 0-row column-preserving envelope — never large, but accept it for symmetry.
        yield table_transport.frame_from_envelope(ref)
        return
    if not table_transport.is_table_ref(ref):
        # Already a frame (dev/in-process) — yield as-is so callers can be ref-agnostic.
        yield ref
        return

    uri = table_transport._assert_spill_uri(ref)  # noqa: SLF001 - shared guard
    fmt = ref.get("format") or ("pickle" if uri.endswith(".pkl") else "parquet")
    if fmt != "parquet":
        # Pickle holds the whole frame — no row-group streaming possible. Resolve once.
        yield table_transport.resolve_ref(ref, columns=columns)
        return

    import pyarrow.parquet as pq
    from services.runtime.activities._s3 import download_from_s3

    fd, tmp = tempfile.mkstemp(suffix=".parquet")
    os.close(fd)
    try:
        download_from_s3(uri, tmp)  # fail-loud on miss; streams to disk
        try:
            from services.runtime.perf import metrics as _m
            _m.record_resolve()
        except Exception:  # noqa: BLE001 - metrics never break a run
            pass
        pf = pq.ParquetFile(tmp)
        bs = batch_rows if (batch_rows and batch_rows > 0) else chunk_rows()
        row_offset = 0
        for batch in pf.iter_batches(batch_size=bs, columns=columns):
            # to_pandas() per batch — same dtypes as a whole-file read_parquet (fixed
            # Parquet schema), so a per-batch op == the materialized op (parity).
            frame = batch.to_pandas()
            from services.runtime.reconciliation.provenance import attach_ref_rows
            yield attach_ref_rows(ref, frame, row_offset=row_offset)
            row_offset += len(frame)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def ref_row_count(ref: dict) -> int:
    """Rows declared by a ``TableRef`` (cheap — no read)."""
    try:
        return int(ref.get("rows", 0))
    except (TypeError, ValueError):
        return 0


# ── streaming Parquet writer -> TableRef (chunked filter/derive output) ───────

class ParquetStreamWriter:
    """Append pandas batches to a temp Parquet file under a LOCKED Arrow schema, then
    spill the whole file once to a ``TableRef`` (``table_transport.spill_table_file``).

    The schema is locked up front (the op derives it from a 0-row probe of its own
    transform applied to the real input schema), so EVERY batch — including an all-empty
    result (e.g. a filter that dropped every row of a batch) — writes under the SAME
    columns + dtypes. An output with 0 rows still persists its column schema (the
    empty-frame-columns invariant), and dtypes never drift between batches."""

    def __init__(self, *, run_id: str, step_id: str, name: str, schema: Any) -> None:
        if schema is None:
            raise ValueError("ParquetStreamWriter requires a locked pyarrow schema")
        self._run_id = run_id
        self._step_id = step_id
        self._name = name
        self._schema = schema
        self._columns = [f.name for f in schema]
        self._rows = 0
        fd, self._tmp = tempfile.mkstemp(suffix=".parquet")
        os.close(fd)
        self._writer = None

    def write(self, df) -> None:
        """Write one pandas batch, cast to the locked schema (fail-loud on a genuine
        type conflict)."""
        import pyarrow as pa
        import pyarrow.parquet as pq

        # Order columns to the locked schema; cast via from_pandas(schema=) so an empty
        # batch (filtered to 0 rows) still writes with the right typed columns.
        ordered = df[self._columns] if list(df.columns) != self._columns else df
        table = pa.Table.from_pandas(ordered, schema=self._schema, preserve_index=False)
        if self._writer is None:
            self._writer = pq.ParquetWriter(self._tmp, self._schema)
        self._writer.write_table(table)
        self._rows += len(df)

    def finalize(self) -> dict:
        """Close the Parquet and spill it to a ``TableRef``. If NOTHING was written (no
        batches), still emit a valid 0-row Parquet carrying the locked schema so the
        output ref preserves its columns."""
        import pyarrow.parquet as pq

        try:
            if self._writer is None:
                self._writer = pq.ParquetWriter(self._tmp, self._schema)  # 0-row, schema only
            self._writer.close()
            return table_transport.spill_table_file(
                self._tmp, run_id=self._run_id, step_id=self._step_id,
                name=self._name, rows=self._rows, columns=self._columns,
            )
        finally:
            try:
                os.unlink(self._tmp)
            except OSError:
                pass

    def abort(self) -> None:
        """Discard the temp file without spilling (error path)."""
        try:
            if self._writer is not None:
                self._writer.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            os.unlink(self._tmp)
        except OSError:
            pass


def arrow_schema_of(df) -> Any:
    """Arrow schema of a (typically 0-row probe) pandas frame — the locked output schema
    for a chunked writer. Centralizes the from_pandas schema derivation.

    A 0-ROW OBJECT/text column infers as Arrow ``null`` (no values to type from), which a
    later non-empty string batch could not be cast into. Coerce any ``null`` field to
    ``string`` — the correct type for an empty text column (numeric/typed columns keep
    their dtype on an empty slice, so only object columns are affected)."""
    import pyarrow as pa

    schema = pa.Table.from_pandas(df, preserve_index=False).schema
    fields = []
    changed = False
    for f in schema:
        if pa.types.is_null(f.type):
            fields.append(pa.field(f.name, pa.string()))
            changed = True
        else:
            fields.append(f)
    return pa.schema(fields) if changed else schema


# ── the large-file read gateway ───────────────────────────────────────────────

def _csv_to_parquet_bounded(
    source_path: str,
    parquet_out: str,
    *,
    sep: str,
    encoding: str,
    chunk_n: int | None = None,
) -> "tuple[int, list[str]]":
    """Convert a (possibly very large) CSV/TSV to columnar **Parquet** with PEAK MEMORY
    BOUNDED to ~one chunk — regardless of total file size. The core of the 516MB OOM fix.

    Reads ``source_path`` in ``chunk_n``-row pandas batches
    (``read_csv(chunksize=…, dtype=str)``) and appends each batch to a SINGLE
    ``pyarrow.parquet.ParquetWriter`` under ONE locked all-``string`` Arrow schema (derived
    from the header on the first batch). Because every column is read as TEXT:

      * NO whole-file schema inference is needed — that was the unbounded step the old
        polars ``scan_csv(infer_schema_length=None).sink_parquet`` took (it read/held the
        whole 516MB file to infer + collect, OOM-killing a 2Gi worker, exit137). A fixed
        string schema can never conflict across chunks, so the file is never buffered to
        reconcile late-widening types.
      * Data fidelity is exact — a leading-zero code / 20-digit id is kept verbatim (NOT
        silently coerced to an int that drops the zeros or overflows), and a locale number
        (``"4,428.57"``) is preserved as text. Downstream ops coerce a number locale-aware
        (``to_numeric_locale`` / ``num()``) precisely when one is required — the SAME
        coercion the small ``read_csv_robust`` path's columns also undergo (parity).

    ``na_filter=False`` keeps every field verbatim (an empty cell stays ``""``, never a
    float ``NaN``), so the all-string columns cast cleanly with no per-chunk dtype drift.
    Returns ``(total_rows, columns)``. Does NOT touch S3 (the caller spills the file), so
    it is unit-testable for memory bounds WITHOUT MinIO. FAIL-LOUD: a parse error
    (``on_bad_lines='error'``) propagates — never a silent partial."""
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pq

    n = chunk_n if (chunk_n and chunk_n > 0) else chunk_rows()
    total_rows = 0
    columns: "list[str] | None" = None
    schema = None
    writer = None
    try:
        with pd.read_csv(  # guardrail-ignore: bounded chunked large-file perf read — read_csv_robust is whole-file detection (no chunksize); format detected via csv_io.detect_csv_format
            source_path,
            sep=sep,
            encoding=encoding,
            dtype=str,
            chunksize=n,
            on_bad_lines="error",
            keep_default_na=False,  # an empty cell stays "" (no float NaN in a str column)
            na_filter=False,        # read every field verbatim — max fidelity + faster
        ) as reader:
            for chunk in reader:
                if writer is None:
                    columns = [str(c) for c in chunk.columns]
                    schema = pa.schema([(c, pa.string()) for c in columns])
                    writer = pq.ParquetWriter(parquet_out, schema)
                # cast each batch to the LOCKED string schema (column order pinned to the
                # header), so a 50k-row batch is the only frame held at any moment.
                table = pa.Table.from_pandas(
                    chunk[columns], schema=schema, preserve_index=False)
                writer.write_table(table)
                total_rows += len(chunk)
        if writer is None:
            # Header-only / 0-data-row file: lock the schema from the header alone (a
            # bounded nrows=0 read) and emit a valid 0-row Parquet so the column schema
            # survives (the empty-frame-columns invariant) and ``pq.ParquetFile`` opens it.
            head = pd.read_csv(  # guardrail-ignore: bounded header-only schema read (nrows=0); format via csv_io.detect_csv_format
                source_path, sep=sep, encoding=encoding, dtype=str, nrows=0,
                keep_default_na=False, na_filter=False)
            columns = [str(c) for c in head.columns]
            schema = pa.schema([(c, pa.string()) for c in columns])
            writer = pq.ParquetWriter(parquet_out, schema)
            writer.write_table(
                pa.Table.from_pandas(head[columns], schema=schema, preserve_index=False))
    finally:
        if writer is not None:
            writer.close()
    return total_rows, (columns or [])


def read_large_table(
    source_path: str,
    *,
    kind: str,
    run_id: str,
    step_id: str,
    name: str = "fetch",
    encoding: str | None = None,
    sep: str | None = None,
) -> dict:
    """Convert a LARGE CSV/TSV file at ``source_path`` to columnar Parquet in BOUNDED
    memory and return a ``TableRef`` — WITHOUT ever materializing the full pandas frame.

    The ``(encoding, separator)`` is the ONE shared detection (``csv_io.detect_csv_format``)
    unless the caller already knows it. The file is then written to Parquet a row-CHUNK at
    a time (:func:`_csv_to_parquet_bounded`) so peak memory stays ~ one chunk no matter the
    file size — the 516MB-report OOM fix (the prior polars ``sink_parquet`` did NOT truly
    stream at this size). The Parquet is spilled to a run/step ``TableRef`` for
    column-projected / row-group-chunked downstream reads.

    Requires S3 (to spill) + a run/step scope (the spill key); the caller falls back to the
    small pandas path when those are absent. Raises on a parse failure (fail-closed — never
    a silent partial)."""
    if kind not in ("csv", "tsv"):
        raise ValueError(f"read_large_table supports csv/tsv only, got {kind!r}")

    if encoding is None or sep is None:
        from services.runtime.csv_io import detect_csv_format
        det_enc, det_sep = detect_csv_format(source_path)
        encoding = encoding or det_enc
        sep = sep or det_sep

    fd, parquet_tmp = tempfile.mkstemp(suffix=".parquet")
    os.close(fd)
    try:
        rows, columns = _csv_to_parquet_bounded(
            source_path, parquet_tmp, sep=sep, encoding=encoding)
        ref = table_transport.spill_table_file(
            parquet_tmp, run_id=run_id, step_id=step_id, name=name,
            rows=rows, columns=columns,
        )
        logger.info(
            "read_large_table ok (kind=%s rows=%d cols=%d sep=%r enc=%r key=%s)",
            kind, rows, len(columns), sep, encoding, ref.get("uri"))
        return ref
    finally:
        try:
            os.unlink(parquet_tmp)
        except OSError:
            pass


__all__ = [
    "read_large_table",
    "iter_ref_batches",
    "ParquetStreamWriter",
    "arrow_schema_of",
    "is_chunkable_ref",
    "resolve_ref_full",
    "ref_row_count",
    "read_large_threshold_bytes",
    "chunk_threshold_bytes",
    "chunk_rows",
]
