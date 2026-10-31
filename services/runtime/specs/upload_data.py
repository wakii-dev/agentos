"""Upload→DataFrame bridge — the run-side twin of the browser download bridge.

The browser-recording flow downloads a portal file to MinIO and parses it into a
``DataFrame`` via ``artifact_data.load_download_frame`` BEFORE the op runs
(``resolve_browser_recording_fetch_data`` in ``workflow.py``). A user UPLOAD had
NO equivalent step: ``POST /uploads`` stored the file and the run received only an
OBJECT KEY / path (a ``str``), which flowed untouched through
``interpreter._coerce_table_inputs`` straight into the ingest ``merge`` op — raising
``merge cannot interpret input of type str``. The uploaded bytes were also
unreachable from the worker pod (its ``/tmp`` is a separate emptyDir from the API
pod), so the run could never see the file at all.

This module is that missing bridge for the upload path: given an ``skill_spec`` and
the run inputs, it materializes every declared ``source:"upload"`` input from its
MinIO object key (or a local path in the single-process dev/test engine) into the
``DataFrame`` shape the operations expect, keeping shape by declared type:

  * ``file[]`` / folder  → ``list[DataFrame]``  (the ingest ``merge`` concats parts);
  * ``table`` / single   → one ``DataFrame``.

Fail-LOUD: an upload ref that resolves to nothing readable raises ``OperationError``
with an actionable message, instead of letting a bare string reach ``merge`` and
crash with the opaque "cannot interpret input of type str".
"""
from __future__ import annotations

import logging
import os
from pathlib import PurePosixPath
from typing import Any

logger = logging.getLogger("agentos.specs.upload_data")


def _attach_upload_provenance(value: Any, ref: str):
    """Seed tabular upload lineage while the private storage reference is available."""
    import pandas as pd
    from services.runtime.perf import table_transport
    from services.runtime.reconciliation.provenance import (
        attach_ref_source, attach_source_rows, opaque_source_id,
    )
    source_id = opaque_source_id(ref)
    source_file = PurePosixPath(ref.replace("\\", "/")).name
    if table_transport.is_table_ref(value):
        return attach_ref_source(value, source_id=source_id, source_file=source_file)
    if not isinstance(value, pd.DataFrame):
        return value
    return attach_source_rows(
        value,
        source_id=source_id,
        source_file=source_file,
    )


def _upload_input_names(spec: dict) -> dict[str, bool]:
    """Map ``{input_name: is_multi}`` for every declared ``source:"upload"`` input.

    ``is_multi`` is True for a ``file[]`` (or any ``…[]``) declaration → the op
    receives a ``list[DataFrame]``; otherwise the op receives a single frame."""
    out: dict[str, bool] = {}
    for decl in spec.get("inputs") or []:
        if not isinstance(decl, dict) or decl.get("source") != "upload":
            continue
        name = decl.get("name")
        if not name:
            continue
        itype = (decl.get("type") or "").lower()
        out[name] = itype.endswith("[]") or itype.startswith("file[")
    return out


def _upload_input_sheets(spec: dict) -> dict[str, tuple[str | None, str | None]]:
    """``{input_name: (sheet, sheet_pattern)}`` for upload inputs that configure a workbook
    sheet (spec excel-multi-sheet-selection R-6/R-7). Inputs without one are absent.

    The sheet is fixed on the input declaration, else (spec hr-12-bhxh-decrease-resigned
    R-20) named PER STEP by the ``sheet`` / ``sheet_pattern`` params of the op that reads the
    input (``input_ref`` = the input) — a usage parameter, so one skill reads any sheet. Two
    ops naming different sheets for one input fail loud (the sheet is read once)."""
    from services.runtime.operations.base import OperationError

    out: dict[str, tuple[str | None, str | None]] = {}
    for decl in spec.get("inputs") or []:
        if not isinstance(decl, dict) or decl.get("source") != "upload" or not decl.get("name"):
            continue
        sheet, pattern = decl.get("sheet"), decl.get("sheet_pattern")
        if sheet or pattern:
            out[decl["name"]] = (sheet or None, pattern or None)
    for name, params in _reading_ops(spec):
        sheet, pattern = params.get("sheet"), params.get("sheet_pattern")
        if not ((isinstance(sheet, str) and sheet) or (isinstance(pattern, str) and pattern)):
            continue
        facet = (sheet or None, pattern or None)
        if out.setdefault(name, facet) != facet:
            raise OperationError(
                f"upload input {name!r}: hai cấu hình sheet khác nhau {out[name]} và {facet}",
                kind="fetch")
    return out


def _reading_ops(spec: dict) -> list[tuple[str, dict]]:
    """``(upload input, op params)`` of every op whose ``input_ref`` is an upload input."""
    uploads = _upload_input_names(spec)
    out = []
    for op in spec.get("operations") or []:
        params = op.get("params") if isinstance(op, dict) else None
        name = op.get("input_ref") if isinstance(params, dict) else None
        if isinstance(name, str) and name in uploads:
            out.append((name, params))
    return out


def _upload_input_text_dtypes(spec: dict) -> dict[str, dict[str, type]]:
    """``{input_name: {column: str}}`` — the ``text_columns`` the op reading an upload input
    declares (R-19/R-20) are READ as text: a cell typed ``00791`` keeps its leading zero (a
    native read would infer the number 791 before any op could see it) and an Excel number
    ``57013`` reads ``"57013"``. Columns the file lacks are ignored by the reader; the op's
    ``required`` check names them."""
    out: dict[str, dict[str, type]] = {}
    for name, params in _reading_ops(spec):
        columns = params.get("text_columns")
        if isinstance(columns, list):
            out.setdefault(name, {}).update({str(c): str for c in columns if c})
    return out


def _upload_input_header_names(spec: dict) -> dict[str, list[str]]:
    """``{input_name: required_columns}`` of the op reading an upload input: the sheet's
    header is the first row carrying all of them (``excel_sheets.read_sheet_table``)."""
    out: dict[str, list[str]] = {}
    for name, params in _reading_ops(spec):
        columns = params.get("required_columns")
        if isinstance(columns, list):
            out.setdefault(name, []).extend(str(c) for c in columns if c)
    return out


def _read_local(
    path: str, *, run_id: str = "unscoped", step_id: str = "fetch",
    sheet: str | None = None, sheet_pattern: str | None = None, dtype: Any = None,
    header_names: list[str] | None = None,
):
    """Read a LOCAL upload file (single-process dev/test engine) through the SAME
    robust readers the rest of the runtime uses — never a bare ``pd.read_*``. ``dtype=str``
    is the readers' text mode (cells as written, e.g. a leading-zero code)."""
    from services.runtime.csv_io import read_csv_robust
    from services.runtime.excel_sheets import read_sheet_table
    from services.runtime.operations.base import OperationError

    from services.runtime.content_formats import classify_content
    from services.runtime.document_content import materialize_document

    descriptor = classify_content(path)
    suffix = PurePosixPath(path).suffix.lower()
    if descriptor.shape == "document":
        with open(path, "rb") as handle:
            return materialize_document(
                handle.read(), format_id=descriptor.id, filename=PurePosixPath(path).name,
                run_id=run_id, step_id=step_id,
            )
    if suffix in (".csv", ".tsv", ".txt"):
        return read_csv_robust(path, dtype=dtype)
    if suffix in (".xlsx", ".xls"):
        from services.runtime.excel_sheets import SheetNotFoundError, resolve_workbook_sheet

        try:
            sheet_name = resolve_workbook_sheet(
                path, sheet=sheet, pattern=sheet_pattern, label=PurePosixPath(path).name,
            )
        except SheetNotFoundError as exc:
            raise OperationError(f"upload {PurePosixPath(path).name!r}: {exc}", kind="fetch") from exc
        return read_sheet_table(path, sheet_name=sheet_name, dtype=dtype,
                                header_names=header_names)
    raise OperationError(
        f"unsupported upload type {suffix!r} for {path!r} "
        "(supported: .csv .tsv .txt .xlsx .xls)",
        kind="fetch",
    )


def _is_safe_local_upload(path: str) -> bool:
    """True iff ``path`` resolves to a real file UNDER the upload base dir.

    LFI defense: the local-file branch below reads a path taken from a RUN INPUT (user-
    controllable). Without a bound, a crafted value (e.g. ``/etc/…​.csv`` or a symlink)
    could read an arbitrary file off the worker/API pod and leak it into the run output.
    A legitimate uploaded file only ever lives under ``UPLOAD_DIR`` (the single-process
    dev/test engine path); anything else must go through the MinIO-key branch (which
    fail-closes on a bogus key). ``realpath`` collapses ``..`` and resolves symlinks, so a
    symlink planted inside ``UPLOAD_DIR`` pointing outside is rejected. Any resolution
    error → not a safe local file (fail-closed)."""
    try:
        from services.api.config import UPLOAD_DIR  # lazy runtime→api config (existing pattern)

        base = os.path.realpath(str(UPLOAD_DIR))
        real = os.path.realpath(path)
        return (real == base or real.startswith(base + os.sep)) and os.path.isfile(real)
    except Exception:  # noqa: BLE001 — any resolution failure ⇒ treat as unsafe/non-local
        return False


def _read_one_ref(
    ref: Any, *, store, input_name: str, run_id: str = "unscoped", step_id: str = "fetch",
    sheet: str | None = None, sheet_pattern: str | None = None, tenant_id: str | None = None,
    dtype: Any = None, header_names: list[str] | None = None,
) -> Any:
    """Read ONE upload ref into a ``DataFrame`` (``dtype=str``: the readers' text mode).

    Precedence: an already-materialized ``DataFrame`` (in-process engine / tests) passes
    through; a LOCAL existing path UNDER ``UPLOAD_DIR`` is read directly (LFI-bounded — see
    ``_is_safe_local_upload``); otherwise the value is a MinIO object key read via the
    shared download bridge (dispatch by suffix/content-type, ``.zip`` unwrap, large-CSV
    streaming).

    A run value that is a LOCAL FS path the worker cannot read (an older-UI run, before the
    FE sent the object key) FAILS LOUD with an actionable message — the correct authoring
    path (POST /uploads returning a key + the FE sending it) is enforced at the SOURCE, so
    the bridge does not guess/reconstruct keys here (garbage-in is rejected, not tolerated)."""
    import pandas as pd

    from services.runtime.operations.base import OperationError
    from .artifact_data import load_download_frame, resolve_artifact_bytes
    from services.runtime.content_formats import classify_content
    from services.runtime.document_content import materialize_document

    from services.runtime.perf import table_transport
    if isinstance(ref, pd.DataFrame) or table_transport.is_table_ref(ref):
        return ref
    if not isinstance(ref, str) or not ref.strip():
        # Not an upload ref we can read — leave it; the op fails-closed on it.
        return ref

    # 1) Local path — single-process dev/test engine, BOUNDED to UPLOAD_DIR (LFI defense:
    # a crafted run-input path outside the upload dir is NOT read locally).
    if _is_safe_local_upload(ref):
        logger.info("upload input %r: reading local file %s", input_name, ref)
        return _attach_upload_provenance(
            _read_local(
                ref, run_id=run_id, step_id=step_id, sheet=sheet, sheet_pattern=sheet_pattern,
                dtype=dtype, header_names=header_names,
            ),
            ref,
        )

    # 2) A LOCAL FS path not readable here (older-UI run stored the path, not the object
    # key). The worker cannot read the API pod's filesystem — fail LOUD + actionable rather
    # than mis-using the path as a MinIO key (opaque NoSuchKey) or guessing the key.
    if ref.startswith("/"):
        raise OperationError(
            f"upload input {input_name!r}: tệp tải lên chưa đồng bộ lên kho lưu trữ "
            f"(chỉ có đường dẫn cục bộ, worker không đọc được) — hãy tải lại tệp rồi chạy lại.",
            kind="fetch",
        )

    # 3) MinIO object key — the production run path (worker pod reads object storage).
    # The key came from the client (run form), so it must sit under the RUN's tenant
    # before a single byte is read (TD-0198 IDOR; one shared helper, fail-closed).
    from services.infra.object_key_scope import ObjectKeyScopeError, require_tenant_scoped_key
    try:
        require_tenant_scoped_key(ref, tenant_id)
    except ObjectKeyScopeError as exc:
        raise OperationError(
            f"upload input {input_name!r}: tệp không thuộc tenant của lần chạy này ({exc})",
            kind="fetch",
        ) from exc
    logger.info("upload input %r: reading object-store key %s", input_name, ref)
    try:
        descriptor = classify_content(PurePosixPath(ref).name)
        if descriptor.shape == "document":
            body, content_type = resolve_artifact_bytes(store, ref)
            descriptor = classify_content(PurePosixPath(ref).name, content_type, body[:512])
            return materialize_document(
                body, format_id=descriptor.id, filename=PurePosixPath(ref).name,
                store=store, run_id=run_id, step_id=step_id,
            )
        return _attach_upload_provenance(
            load_download_frame(
                store, minio_key=ref, filename=PurePosixPath(ref).name,
                sheet=sheet, sheet_pattern=sheet_pattern, dtype=dtype, header_names=header_names,
            ),
            ref,
        )
    except OperationError as exc:
        raise OperationError(
            f"upload input {input_name!r}: cannot read uploaded file {ref!r} "
            f"— not found in object storage ({exc})",
            kind="fetch",
        ) from exc


def materialize_upload_inputs(
    spec: dict, inputs: dict[str, Any], *, store=None,
    run_id: str = "unscoped", step_id: str = "fetch", tenant_id: str | None = None,
) -> dict[str, Any]:
    """Return a COPY of ``inputs`` with every declared ``source:"upload"`` input read
    from its object key / path into ``DataFrame`` shape.

    No-op when the spec declares no upload input, or the value is already
    materialized (a ``DataFrame`` / list of them — the in-process engine). Shape is
    set by the declared type: ``file[]`` → ``list[DataFrame]``; otherwise one
    ``DataFrame`` (a multi-file value is concatenated so a single-frame consumer
    still gets one table).

    Fail-LOUD (``OperationError``) when an upload input resolves to nothing readable
    — this is the guard that turns the opaque ``merge cannot interpret input of type
    str`` into an actionable "uploaded file not found" at the correct layer.

    ``tenant_id`` is the RUN's tenant: an object-key ref outside ``tenants/{tenant_id}/``
    (or any key when the tenant is unknown) is refused before any read (TD-0198).

    Stored inputs (spec hr-12-bhxh-decrease-resigned R-20): when the run's step binds the
    input WHOLE to a workflow input declared ``{"type": "file", "stored": true}``
    (``"${name}"`` / ``"${name?}"``) and the owner saved a version, a run without a file reads
    the newest saved version; a run with a file uses that file. Both audited
    (``workflow_template.used``); nothing saved ⇒ exactly the path above."""
    import pandas as pd

    from services.runtime.operations.base import OperationError

    upload_names = _upload_input_names(spec)
    if not upload_names:
        return inputs
    sheet_facets = _upload_input_sheets(spec)
    text_dtypes = _upload_input_text_dtypes(spec)
    header_names = _upload_input_header_names(spec)
    from services.runtime.report_delivery.template_store import SOURCE_STORED

    out = dict(inputs)
    for name, is_multi in upload_names.items():
        sheet, sheet_pattern = sheet_facets.get(name, (None, None))
        dtype = text_dtypes.get(name) or None
        # R-20: a workflow input declared ``"stored": true`` that this step reads — no file
        # this run ⇒ the owner's newest saved version; a file ⇒ that file (audited).
        stored = _stored_choice(store, run_id=run_id, tenant_id=tenant_id, step_id=step_id,
                                input_name=name, value=out.get(name))
        if stored is not None and stored[1] == SOURCE_STORED:
            frame = _read_stored_frame(store, stored[0], input_name=name, sheet=sheet,
                                       sheet_pattern=sheet_pattern, dtype=dtype,
                                       header_names=header_names.get(name))
            out[name] = [frame] if is_multi else frame
            _record_stored_use(store, run_id, tenant_id, stored)
            continue
        if name not in out:
            continue
        val = out[name]

        # Already materialized by the caller (in-process engine / tests) → keep it.
        from services.runtime.document_content import is_document
        from services.runtime.perf import table_transport
        if isinstance(val, pd.DataFrame) or table_transport.is_table_ref(val) or is_document(val):
            continue
        if isinstance(val, list) and val and all(
            isinstance(v, pd.DataFrame) or table_transport.is_table_ref(v) for v in val
        ):
            continue

        refs = list(val) if isinstance(val, (list, tuple)) else [val]
        frames = [
            _read_one_ref(
                r, store=store, input_name=name, run_id=run_id, step_id=step_id,
                sheet=sheet, sheet_pattern=sheet_pattern, tenant_id=tenant_id, dtype=dtype,
                header_names=header_names.get(name),
            )
            for r in refs
        ]
        materialized = [
            f for f in frames
            if isinstance(f, pd.DataFrame) or table_transport.is_table_ref(f) or is_document(f)
        ]
        if not materialized:
            raise OperationError(
                f"upload input {name!r}: no readable file resolved from {val!r}",
                kind="fetch",
            )

        if is_multi:
            out[name] = materialized
        else:
            if any(is_document(item) for item in materialized):
                if len(materialized) != 1:
                    raise OperationError(f"upload input {name!r}: multiple documents require a file[] input", kind="fetch")
                out[name] = materialized[0]
            else:
                if len(materialized) > 1 and any(
                    table_transport.is_table_ref(item) for item in materialized
                ):
                    raise OperationError(
                        f"upload input {name!r}: multiple large tables require a file[] input",
                        kind="fetch",
                    )
                if len(materialized) == 1:
                    out[name] = materialized[0]
                else:
                    combined = pd.concat(materialized, ignore_index=True)
                    from services.runtime.reconciliation.provenance import concat_lineage
                    out[name] = concat_lineage(materialized, combined)
        if stored is not None:  # a run file overriding a saved version: record which one
            _record_stored_use(store, run_id, tenant_id, stored)
    return out


# ── stored data inputs (spec hr-12-bhxh-decrease-resigned R-20, T-18) ─────────────


def _no_file(value: Any) -> bool:
    """The run sent nothing for this input (absent / ``None`` / blank / empty list)."""
    if isinstance(value, (list, tuple)):
        return all(_no_file(v) for v in value)
    return value is None or (isinstance(value, str) and not value.strip())


def _stored_choice(store, *, run_id: str, tenant_id: str | None, step_id: str,
                   input_name: str, value: Any) -> tuple[dict, str, str] | None:
    """``(row, source, workflow_input)`` when the run's step binds ``input_name`` to a
    workflow input declared ``"stored": true`` that has a saved version, else ``None``
    (today's path). The version rule is ``template_store.choose_for_run`` — the SAME one
    report templates use. No database (unit fakes) / no tenant ⇒ ``None``."""
    from services.runtime.report_delivery import template_store

    if not (template_store.has_database(store) and tenant_id):
        return None
    # The definition the run executes, loaded once; unresolvable ⇒ ``None`` ⇒ no stored
    # input (choose_for_run fails closed, GitLab #1629).
    definition = template_store.run_definition(store, run_id=run_id, tenant_id=tenant_id)
    workflow_input = template_store.stored_input_bound(definition, step_id, input_name)
    if workflow_input is None:
        return None
    row, source = template_store.choose_for_run(
        store, run_id=run_id, tenant_id=tenant_id, input_name=workflow_input,
        client_supplied=not _no_file(value), definition=definition)
    return None if row is None else (row, str(source), workflow_input)


def _read_stored_frame(store, row: dict, *, input_name: str, sheet: str | None,
                       sheet_pattern: str | None, dtype: Any = None,
                       header_names: list[str] | None = None):
    """The saved workbook (tenant-scoped key, sha256 checked) read into a table on the
    configured sheet — through the canonical readers (``csv_io`` + ``excel_sheets``)."""
    from services.runtime.excel_sheets import read_sheet_table, resolve_workbook_sheet
    from services.runtime.operations.base import OperationError
    from services.runtime.report_delivery.template_store import read_stored

    label = f"tệp đã lưu '{row.get('filename')}' (phiên bản {row.get('version')})"
    try:
        body = read_stored(store, row)
        sheet_name = resolve_workbook_sheet(body, sheet=sheet, pattern=sheet_pattern,
                                            label=label)
        frame = read_sheet_table(body, sheet_name=sheet_name, dtype=dtype,
                                 header_names=header_names)
    except ValueError as exc:  # sheet gone / tampered object / unreadable workbook
        raise OperationError(f"upload input {input_name!r}: {label}: {exc}",
                             kind="fetch") from exc
    logger.info("upload input %r: reading stored version %s", input_name, row.get("version"))
    return _attach_upload_provenance(frame, str(row["object_key"]))


def _record_stored_use(store, run_id: str, tenant_id: str | None,
                       stored: tuple[dict, str, str]) -> None:
    from services.runtime.report_delivery.template_store import record_use

    row, source, _workflow_input = stored
    record_use(store, run_id=run_id, tenant_id=tenant_id, row=row, source=source)


__all__ = ["materialize_upload_inputs"]
