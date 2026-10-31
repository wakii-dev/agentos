"""Download→DataFrame bridge (T2a).

``recording_fetch`` replays a taught browser recording and returns evidence with
``downloads = [{filename, artifact_id/minio_key, size_bytes}]`` — MinIO file
pointers, NOT a parsed table. The ``fetch`` operation
(``services/runtime/operations/fetch.py``) needs
``ctx.extra["fetch_data"][op_id]`` to be a concrete :class:`pandas.DataFrame`.

This module is the missing read+parse bridge: given a MinIO key (or an artifact
id / filename it can resolve to a key), it reads the object bytes through the
SAME S3/MinIO gateway the rest of the runtime uses
(``services.infra.s3_client.get_s3_client`` + the configured bucket) and parses
them into a DataFrame, dispatching by file extension / content-type.

Design notes
------------
* **Mirrors the read path** of ``GET /artifacts/{id}/download``
  (``services/api/routes_runs_views.py``): ``s3.get_object(Bucket, Key)["Body"].read()``,
  ContentType from the object metadata.
* **Mirrors the write path** of ``_MinIOArtifactWriter.upload``
  (``services/runtime/browser_worker.py``): the object key is whatever was stored
  in ``artifacts.path`` (tenant/run-scoped), so an ``artifact_id`` is resolved to
  its ``path`` via the store.
* **Fail-CLOSED**: an unknown / unparseable type RAISES
  :class:`~services.runtime.operations.base.OperationError` — it never returns a
  silent empty frame (which would surface a false green downstream).
* **Pure of run-state**: it takes only the object ``store`` (for key resolution +
  bucket) and the key — no ctx, no run lifecycle coupling.
"""

from __future__ import annotations

import io
import json
import logging
import os
import tempfile
from pathlib import PurePosixPath

import pandas as pd

from services.runtime.csv_io import read_csv_robust
from services.runtime.operations.base import OperationError

logger = logging.getLogger(__name__)

# Extensions we can parse into a DataFrame. content-type is a secondary signal
# (some MinIO objects carry a generic application/octet-stream), so the file
# extension drives dispatch and the content-type is a fallback.
_CSV_EXTS = {".csv"}
_TSV_EXTS = {".tsv"}
# ``.txt`` is a delimited tabular export everywhere else in teams/new — the intake column
# sampler, join-inference, dry-run, and ``runtime.preview`` all route ``.txt`` through the
# SAME ``read_csv_robust`` (which detects the real delimiter). Treat it as a csv-kind here
# too so a portal whose export is a ``.txt`` (directly OR as the single member of a ``.zip``)
# parses through the one robust reader instead of fail-closing as "unknown type" — the zip
# extractor already accepts ``.txt`` (it is in ``SAMPLE_ALLOWED_EXTENSIONS``), so without
# this an unwrapped ``.txt`` member would be extracted then rejected at re-dispatch.
_TXT_EXTS = {".txt"}
_EXCEL_EXTS = {".xlsx", ".xls", ".xlsm"}
_JSON_EXTS = {".json"}
_ZIP_EXTS = {".zip"}

# Every leaf (non-container) extension we can parse — the dispatch-hint guard set. ``.zip``
# is deliberately EXCLUDED (it is a container resolved by reading bytes, not a leaf suffix).
_LEAF_EXTS = _CSV_EXTS | _TSV_EXTS | _TXT_EXTS | _EXCEL_EXTS | _JSON_EXTS

# A portal/recording export is routinely a single tabular file wrapped in a ``.zip``
# (a month of reconcile data — here a 113 MB zip → ~600 MB CSV). We unwrap it through
# the SAME hardened extractor the intake-upload path uses, but with a PORTAL-scale
# per-member cap: the 64 MB *sample-upload* cap would reject the legitimate export, while
# leaving the member unbounded would let a crafted archive OOM the pod. 1 GiB comfortably
# covers a month's export and still bounds the decompression.
_PORTAL_ZIP_MEMBER_MAX = 1024 * 1024 * 1024  # 1 GiB per unwrapped member

# content-type → logical kind, used only when the key has no informative suffix.
_CONTENT_TYPE_KIND = {
    "text/csv": "csv",
    "application/csv": "csv",
    "text/tab-separated-values": "tsv",
    "application/json": "json",
    "text/json": "json",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "excel",
    "application/vnd.ms-excel": "excel",
}


def _resolve_key(
    store,
    *,
    minio_key: str | None,
    artifact_id: int | None,
    filename: str | None,
) -> tuple[str, str | None]:
    """Resolve the caller's locator to an ``(object_key, content_type)`` pair.

    Precedence: explicit ``minio_key`` → ``artifact_id`` (looked up in the store's
    ``artifacts`` table) → ``filename`` (treated as a literal object key, last
    resort). ``content_type`` is returned only when the store knows it (artifact
    row); otherwise ``None`` and dispatch falls back to the extension.

    Fail-closed: a locator that resolves to nothing raises ``OperationError``
    rather than silently producing an empty key.
    """
    if minio_key:
        return minio_key, None

    if artifact_id is not None:
        if store is None:
            raise OperationError(
                f"artifact_id={artifact_id} given but no store to resolve it",
                kind="fetch",
            )
        row = store.get_artifact(artifact_id)
        if not row:
            raise OperationError(f"artifact {artifact_id} not found", kind="fetch")
        key = row.get("path")
        if not key:
            raise OperationError(
                f"artifact {artifact_id} has no object key (path)", kind="fetch"
            )
        return key, row.get("content_type")

    if filename:
        # No key and no artifact id — treat the filename as a literal object key.
        # This is the weakest locator; callers that have a real key should pass it.
        return filename, None

    raise OperationError(
        "no locator supplied: pass minio_key, artifact_id, or filename", kind="fetch"
    )


def resolve_artifact_bytes(
    store, key: str, *, max_bytes: int | None = None
) -> tuple[bytes, str | None]:
    """Read an object's raw bytes from the S3/MinIO bucket via the shared gateway.

    Returns ``(body, content_type)`` where ``content_type`` is the object's stored
    ContentType (or ``None`` if MinIO reports none). Mirrors the streaming read in
    ``GET /artifacts/{id}/download``: ``get_object(Bucket, Key)["Body"].read()``.

    The bucket comes from ``get_s3_bucket_if_set`` — the SAME presence-gated
    accessor the upload path requires — so a misconfigured deployment (no bucket)
    fails closed here instead of reading from an implicit default. ``max_bytes`` bounds
    the read: a larger object raises instead of being held in memory whole.
    """
    if not key:
        raise OperationError("empty object key", kind="fetch")

    from services.api.config_infra import get_s3_bucket_if_set
    from services.infra.s3_client import get_s3_client

    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise OperationError(
            "S3 bucket not configured (AGENTOS_S3_BUCKET unset) — cannot read "
            f"download {key!r}",
            kind="fetch",
        )

    client = get_s3_client()
    try:
        obj = client.get_object(Bucket=bucket, Key=key)
        body = obj["Body"].read() if max_bytes is None else obj["Body"].read(max_bytes + 1)
    except OperationError:
        raise
    except Exception as exc:  # boto/botocore ClientError, network, etc.
        raise OperationError(
            f"failed to read object {key!r} from bucket {bucket!r}: {exc}", kind="fetch"
        ) from exc
    if max_bytes is not None and len(body) > max_bytes:
        raise OperationError(
            f"object {key!r} is larger than the {max_bytes}-byte limit", kind="fetch")

    content_type = obj.get("ContentType") if isinstance(obj, dict) else None
    return body, content_type


def _stream_object_to_file(store, key: str, dest_path: str) -> int:
    """Stream an S3/MinIO object to ``dest_path`` in bounded 1 MB chunks — NEVER holding
    the full bytes in RAM (the large-read precondition) — and return the bytes written.

    Mirrors :func:`resolve_artifact_bytes` (same presence-gated bucket gateway) but writes
    to disk instead of returning a whole ``bytes`` object. FAIL-CLOSED on a misconfigured
    bucket / read error."""
    if not key:
        raise OperationError("empty object key", kind="fetch")

    from services.api.config_infra import get_s3_bucket_if_set
    from services.infra.s3_client import get_s3_client

    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise OperationError(
            "S3 bucket not configured (AGENTOS_S3_BUCKET unset) — cannot read "
            f"download {key!r}",
            kind="fetch",
        )

    client = get_s3_client()
    written = 0
    try:
        obj = client.get_object(Bucket=bucket, Key=key)
        body = obj["Body"]
        with open(dest_path, "wb") as f:
            for chunk in iter(lambda: body.read(1 << 20), b""):
                f.write(chunk)
                written += len(chunk)
    except OperationError:
        raise
    except Exception as exc:  # boto/botocore ClientError, network, etc.
        raise OperationError(
            f"failed to stream object {key!r} from bucket {bucket!r}: {exc}", kind="fetch"
        ) from exc
    return written


def _read_csv_run_path(
    store, key: str, kind: str, *, run_id: str, step_id: str
) -> "pd.DataFrame | dict":
    """Run-path read of a csv/tsv object: stream it to a temp file ONCE, then either

      * stream it to columnar **Parquet** and return a ``TableRef`` when it is LARGE
        (>= ``table_io.read_large_threshold_bytes``) and an object store is configured —
        so the fetch never builds the full pandas frame; OR
      * read it with :func:`read_csv_robust` into a frame (parity with the bytes path —
        the SAME robust reader, just from the temp file) when it is small.

    A large-read failure degrades to the full pandas read (loud only if THAT also fails) —
    never a silent partial. The temp download file is always removed."""
    from services.runtime.perf import table_io, table_transport

    fd, tmp = tempfile.mkstemp(suffix=".dl")
    os.close(fd)
    try:
        _stream_object_to_file(store, key, tmp)
        size = os.path.getsize(tmp)
        if size >= table_io.read_large_threshold_bytes() and table_transport._s3_available():
            try:
                ref = table_io.read_large_table(
                    tmp, kind=kind, run_id=run_id, step_id=step_id, name="fetch")
                logger.info(
                    "load_download_frame: large %s (%d bytes) → TableRef %s",
                    kind, size, ref.get("uri"))
                return ref
            except Exception as exc:  # noqa: BLE001 - degrade to full read, never silent
                logger.warning(
                    "read_large_table failed for %s (%s) — full pandas read fallback",
                    key, exc)
        return read_csv_robust(tmp)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _kind_for(key: str, content_type: str | None) -> str:
    """Decide how to parse an object: extension first, content-type as fallback."""
    suffix = PurePosixPath(key).suffix.lower()
    if suffix in _CSV_EXTS or suffix in _TXT_EXTS:
        # ``.txt`` → "csv": the ONE robust reader auto-detects the real delimiter, so a
        # tab/semicolon/comma ``.txt`` export reads correctly (consistent with the intake
        # picker / dry-run, which also treat ``.txt`` as a delimited table).
        return "csv"
    if suffix in _TSV_EXTS:
        return "tsv"
    if suffix in _EXCEL_EXTS:
        return "excel"
    if suffix in _JSON_EXTS:
        return "json"
    if suffix in _ZIP_EXTS:
        # A ``.zip`` is a CONTAINER, not a leaf type: dispatch resolves it to "zip" and
        # ``load_download_frame`` unwraps the single tabular member, then re-dispatches on
        # the inner name. (Unlike the leaf types this MUST read the bytes to resolve, so
        # the no-I/O fail-closed shortcut does not apply to a zip.)
        return "zip"

    if content_type:
        # Strip any ``; charset=…`` parameter before matching.
        base = content_type.split(";", 1)[0].strip().lower()
        kind = _CONTENT_TYPE_KIND.get(base)
        if kind:
            return kind

    raise OperationError(
        f"cannot parse download {key!r}: unknown/unsupported type "
        f"(suffix={suffix or 'none'!r}, content_type={content_type or 'none'!r}); "
        "supported: .csv .tsv .txt .xlsx/.xls .json (or a .zip wrapping one of these)",
        kind="fetch",
    )


def _parse_json_bytes(body: bytes) -> pd.DataFrame:
    """Parse JSON bytes to a DataFrame.

    A top-level list of objects → ``json_normalize`` (one row per object); any
    other shape → ``pd.read_json`` (handles a dict-of-columns / records string).
    Fail-closed on malformed JSON.
    """
    text = body.decode("utf-8")
    try:
        parsed = json.loads(text)
    except (ValueError, UnicodeDecodeError) as exc:
        raise OperationError(f"invalid JSON download: {exc}", kind="fetch") from exc

    if isinstance(parsed, list):
        return pd.json_normalize(parsed)
    return pd.read_json(io.StringIO(text))


def _unwrap_single_zip_member(body: bytes, outer_name: str) -> tuple[str, bytes]:
    """Unwrap a single-member ``.zip`` portal export to its inner ``(name, bytes)``.

    Reuses the already-hardened ``services.api._intake_archive`` extractor (zip-slip-proof,
    zip-bomb-capped, encrypted-reject, basename-only) so the security review that module
    passed is not re-implemented here. Two run-path adaptations vs the intake-upload path:

      * a PORTAL-scale per-member cap (:data:`_PORTAL_ZIP_MEMBER_MAX`) — a month's reconcile
        export is legitimately far past the 64 MB *sample* cap, but still bounded so a
        crafted member cannot OOM the pod;
      * the extractor raises FastAPI :class:`HTTPException` (it was written for an HTTP
        request); in the runtime fetch/replay path there is no request, so convert it to
        :class:`OperationError` (``kind="fetch"``) to honour ``artifact_data``'s fail-CLOSED
        contract. The caller (``_test_run_fetch_data`` / ``recording_fetch``) already
        swallows a per-op error into an HONEST "simulated", never a false green.

    A zip with 0 (``ZIP_NO_TABULAR``) or >1 (``ZIP_MULTIPLE``) tabular members fails closed.
    """
    from fastapi import HTTPException

    from services.api._intake_archive import expand_zip_single

    try:
        inner_name, inner_bytes = expand_zip_single(
            outer_name,
            body,
            per_entry_cap=_PORTAL_ZIP_MEMBER_MAX,
            total_cap=_PORTAL_ZIP_MEMBER_MAX,
        )
    except HTTPException as exc:
        detail = exc.detail
        if isinstance(detail, dict):
            detail = detail.get("detail") or detail.get("error") or str(detail)
        raise OperationError(
            f"cannot unwrap .zip download {outer_name!r}: {detail}", kind="fetch"
        ) from exc
    return (inner_name or outer_name), inner_bytes


def load_download_frame(
    store,
    *,
    minio_key: str | None = None,
    artifact_id: int | None = None,
    filename: str | None = None,
    max_rows: int | None = None,
    run_id: str | None = None,
    step_id: str | None = None,
    sheet: str | None = None,
    sheet_pattern: str | None = None,
    dtype: "type | str | None" = None,
    header_names: "list[str] | None" = None,
    page_reader: str | None = None,
    map_row: dict | None = None,
) -> "pd.DataFrame | dict":
    """Read a downloaded object from MinIO and parse it into a DataFrame.

    ``page_reader`` (the fetch op's ``params.page_reader``, a profile id) reads a
    captured ``.html``/``.htm`` page into the 1-row table of spec cowork-sheet-row-enrich
    H4 (``page_readers.frame``); ``map_row`` is the map item ``{row_key, values{url}}``.

    Exactly one logical locator is needed; precedence is
    ``minio_key`` > ``artifact_id`` > ``filename`` (see :func:`_resolve_key`).
    ``filename`` is also used as a parse hint when ``minio_key`` carries no
    informative suffix (e.g. a presigned/opaque key).

    Dispatch by extension / content-type:
      * ``.csv``         → :func:`pandas.read_csv`
      * ``.tsv``         → :func:`pandas.read_csv` with ``sep='\\t'``
      * ``.xlsx/.xls``   → :func:`pandas.read_excel`
      * ``.json``        → ``json_normalize`` (list) / :func:`pandas.read_json`
      * ``.zip``         → unwrap the single tabular member, then re-dispatch on it

    ``max_rows`` caps the parsed rows (a sample). ``None`` (default) reads the whole
    object — the production run path. A PREVIEW caller (the Mode-B trial,
    ``trial_recording._test_run_fetch_data``) passes a bound so a large portal export
    (e.g. a ~600 MB monthly CSV) is sampled, not parsed 16× in full by the robust
    reader's encoding×delimiter detection grid — which would OOM/timeout the trial.
    ``dtype=str`` is the robust readers' text mode (cells as written; the run default
    ``None`` keeps native dtypes).

    Fail-CLOSED: an unknown/unparseable type raises
    :class:`~services.runtime.operations.base.OperationError`; it never returns an
    empty frame.
    """
    key, content_type = _resolve_key(
        store, minio_key=minio_key, artifact_id=artifact_id, filename=filename
    )

    # Decide the parse kind BEFORE the network read so an unsupported type fails
    # closed without an I/O round-trip. Prefer the explicit ``filename`` suffix as
    # the dispatch hint when the object key itself is opaque (no/unknown suffix);
    # the store/object content-type remains the fallback.
    dispatch_key = key
    if filename and PurePosixPath(key).suffix.lower() not in _LEAF_EXTS:
        dispatch_key = filename
    if page_reader:  # H4: fail-loud on a non-HTML file / bad profile BEFORE the read
        from services.runtime.page_readers import frame as page_frame

        profile = page_frame.page_reader_profile(page_reader, dispatch_key)
        body, _ = resolve_artifact_bytes(store, key, max_bytes=page_frame.MAX_PAGE_BYTES)
        return page_frame.page_frame_from_bytes(profile, body, key, map_row)

    kind = _kind_for(dispatch_key, content_type)

    # LARGE-CSV/TSV FAST PATH (run path only): stream a big delimited export to columnar
    # Parquet via the shared gateway and return a compact ``TableRef`` — so the fetch
    # NEVER materializes the full ~2–5× pandas frame (the 516MB-report OOM). Gated on a
    # CONFIDENT csv/tsv kind (from suffix / store content-type, decided ABOVE without a
    # read), the RUN path (``max_rows is None`` — a capped trial sample stays the small
    # pandas read), and a run/step scope to spill under. Below the size threshold (or if
    # the large read can't run) it transparently reads the SAME bytes as a full frame
    # (parity). ``.zip`` / json / excel keep the existing bytes path unchanged.
    if kind in ("csv", "tsv") and max_rows is None and run_id and step_id and dtype is None:
        return _read_csv_run_path(store, key, kind, run_id=run_id, step_id=step_id)

    body, obj_content_type = resolve_artifact_bytes(store, key)
    # The store row may not know the content-type but the object might — if our
    # extension-based dispatch already succeeded we keep it; the object
    # content-type is only consulted by _kind_for when no suffix matched.
    if obj_content_type and content_type is None:
        # Re-dispatch only if the suffix gave us nothing (kind came purely from a
        # fallback); cheap + keeps the unknown-type fail-closed guarantee aligned
        # with what the object actually is.
        if PurePosixPath(dispatch_key).suffix.lower() not in (_LEAF_EXTS | _ZIP_EXTS):
            kind = _kind_for(dispatch_key, obj_content_type)

    if kind == "zip":
        # Unwrap the container to its single tabular member and re-dispatch on the inner
        # name (fail-closed if the inner type is itself unsupported). The bytes had to be
        # read first (above) — a zip cannot be classified without them.
        inner_name, body = _unwrap_single_zip_member(body, dispatch_key)
        kind = _kind_for(inner_name, None)

    try:
        if kind in ("csv", "tsv"):
            # Route BOTH csv and tsv through the ONE robust reader so the Mode-B/portal
            # RUN path detects encoding+delimiter exactly like the picker/join/dry-run —
            # no bare ``pd.read_csv``/``sep='\t'`` that mis-reads a UTF-16 BI export or a
            # ';'-delimited file. ``kind`` already told us it's tabular; ``read_csv_robust``
            # picks the real delimiter (the ``_kind_for`` csv/tsv split is only a dispatch
            # hint, not a hard delimiter contract).
            return read_csv_robust(body, max_rows=max_rows, dtype=dtype)
        if kind == "excel":
            # calamine + header-row detection, consistent with the api excel readers — on the
            # CONFIGURED sheet (spec excel-multi-sheet-selection R-6/R-7): a missing sheet is
            # a fail-loud error, never a silent first-sheet read.
            from services.runtime.excel_sheets import read_sheet_table, resolve_workbook_sheet

            sheet_name = resolve_workbook_sheet(
                body, sheet=sheet, pattern=sheet_pattern, label=PurePosixPath(dispatch_key).name,
            )
            return read_sheet_table(body, max_rows=max_rows, sheet_name=sheet_name, dtype=dtype,
                                    header_names=header_names)
        if kind == "json":
            frame = _parse_json_bytes(body)
            if dtype is not None:  # text mode: every present cell as text, gaps stay NaN
                frame = frame.where(frame.isna(), frame.astype(str))
            return frame.head(max_rows) if max_rows is not None else frame
    except OperationError:
        raise
    except Exception as exc:  # malformed payload for the declared type
        raise OperationError(
            f"failed to parse {kind} download {key!r}: {exc}", kind="fetch"
        ) from exc

    # Unreachable: _kind_for only returns the kinds handled above. Fail-closed.
    raise OperationError(
        f"unsupported parse kind {kind!r} for download {key!r}", kind="fetch"
    )


# Stable canonical import surface; implementation is split for the 500-LOC guardrail.
from .artifact_binary import is_binary_ref, load_download_blob, resolve_download_data  # noqa: E402,F401
