"""Read-side intake endpoints — restore IntakeSpec (R-09) + detect columns (R-05).

Split out of ``routes_intake.py`` as a sub-``APIRouter`` to hold that endpoint file
under the 400-LOC guardrail. This carries the two NON-build handlers (the cohesive
"restore + column-detect" cluster); ``routes_intake`` mounts it with
``router.include_router(read_router)`` so the public paths are UNCHANGED:

  * ``GET  /teach/{session_id}/intake`` — restore the persisted IntakeSpec;
  * ``POST /teach/{session_id}/intake/sample-columns`` — detect columns from an upload.

Same prefix/tags + same flag-gate + tenant/owner enforcement as the main router.
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from .auth import Principal, current_principal
from ._intake_archive import expand_zip_single
from ._intake_column_gate import apply_column_gate as _apply_column_gate, promote_sheet_columns
from ._intake_helpers import user_facing_readiness as _user_facing_readiness
from ._intake_join_infer_samples import load_join_source_frames
from ._intake_routes_helpers import _INTAKE_SPEC_KEY, _require_intake_session
from ._intake_sampling import (
    SAMPLE_MAX_FILE_SIZE,
    detect_columns_from_bytes,
    read_frame_from_bytes,
    sanitize_sample_filename,
)
from ._teams_helpers import _record_audit
from ._source_sample_manifest import public_source_samples
from ._source_sample_resolver import SourceSampleResolutionError
from ._source_sample_storage import (
    SourceSampleStorageError, delete_source_sample_objects, put_source_sample,
)
from ._source_sample_writer import (
    choose_source_sample_sheet, persist_uploaded_sample, remove_source_sample,
)

# NO prefix: the parent ``routes_intake.router`` already supplies ``/teach`` and
# mounts this via ``include_router(read_router)``, which CONCATENATES prefixes — so a
# prefix here would double the path (``/teach/teach/…``). Paths below carry the
# full sub-path so the public URLs are IDENTICAL to before the split.
read_router = APIRouter(tags=["teach-intake"])


# ── 3. GET /{session_id}/intake — restore the persisted IntakeSpec (R-09) ─────


@read_router.get("/{session_id}/intake")
async def get_intake(
    session_id: str, p: Principal = Depends(current_principal)
) -> dict:
    """R-09: return the persisted IntakeSpec so re-entering intake restores every
    locked mapping + the last built definition. ``data.intake`` is None when intake
    has not been run yet. Behind the ``intake.structured`` flag (404 when OFF)."""
    _tenant_id, _store, sess = _require_intake_session(session_id, p)
    spec = sess.get(_INTAKE_SPEC_KEY)
    if not isinstance(spec, dict):
        return {"ok": True, "data": {"intake": None}}
    # P0-A: re-apply the ALWAYS-ON column-fidelity gate on restore so a re-open reflects a
    # phantom-column blocker even if the sample was uploaded AFTER the last build (the gate
    # is idempotent — a clean chain or a no-sample-yet session passes through unchanged).
    # spec excel-multi-sheet-selection: a workbook sampled BEFORE its sheet was picked is
    # stored with ``columns: []`` + the per-sheet headers. Once the sheet is picked, resolve
    # the slot's columns from it so the pickers come back populated on re-open — without this
    # the user must re-upload the same file, and the column gate below cannot judge at all.
    spec = promote_sheet_columns(spec) or spec
    restored_readiness = _apply_column_gate(spec.get("readiness") or {}, spec)
    return {
        "ok": True,
        "data": {
            "intake": spec.get("intake"),
            "mapped": spec.get("mapped"),
            "overrides": spec.get("overrides") or {},
            "definition": spec.get("definition"),
            # Issue-1: scrub the technical ``where`` off restored readiness (defensive).
            "readiness": _user_facing_readiness(restored_readiness),
            # R-05: detected columns per input name so re-opening restores the pickers.
            "sample_columns": spec.get("sample_columns") or {},
            "test_inputs": spec.get("test_inputs") or {},
            "source_samples": public_source_samples(spec),
            "source_sample_revision": spec.get("source_sample_revision", 0),
            # spec intake-resolvable-inputs R-4: restore the DRAFT's pending resolvable gaps
            # (source_choice / op_param) so a resumed session re-shows "Cần bạn xác nhận" +
            # keeps activation blocked until they are resolved (R-5). [] for a clean build.
            "unresolved": spec.get("unresolved") or [],
        },
    }


# ── 4. POST /{session_id}/intake/sample-columns — detect columns from an upload ─


@read_router.post("/{session_id}/intake/sample-columns")
async def sample_columns(
    session_id: str,
    file: UploadFile = File(...),
    input_name: str = Form(""),
    slot_id: str = Form(""),
    sheet: str = Form(""),
    p: Principal = Depends(current_principal),
) -> dict:
    """R-05: read an uploaded CSV/XLSX's headers + a few sample rows so the later
    join_key / group_by / column-mapping pickers list REAL columns. Sanitizes the
    filename (``Path(name).name`` + reject traversal → ext + size gate), runs
    ``preview.detect_columns`` on a SAFE temp file (always cleaned up), and persists the
    detected columns under ``intake_spec.sample_columns`` keyed by ``slot_id`` (stable
    per skill/op) or fallback ``input_name`` (intake lane back-compat) for re-open.
    Behind the ``intake.structured`` flag (404 when OFF).

    CHANGED: accept optional ``slot_id`` to prevent stale-column accumulation when
    re-uploading — the slot becomes the stable key, files managed as a list."""
    tenant_id, store, sess = _require_intake_session(session_id, p)

    # Read bounded (cap+1) so an oversized upload is caught WITHOUT re-buffering a spooled
    # part. A .zip is then expanded to its SINGLE tabular member (RZ-05) BEFORE the tabular
    # gate — otherwise the .zip name itself would 400 on sanitize_sample_filename.
    content = await file.read(SAMPLE_MAX_FILE_SIZE + 1)
    if len(content) > SAMPLE_MAX_FILE_SIZE:
        raise HTTPException(413, {"error": "FILE_TOO_LARGE", "detail": "Tối đa 64MB"})
    raw_name, content = expand_zip_single(file.filename, content)
    # Sanitize filename + gate ext (Path(name).name + reject traversal/hidden/empty),
    # the SAME guards from-requirement uses — see ``sanitize_sample_filename``.
    filename = sanitize_sample_filename(raw_name)

    # Run detection on a SAFE temp file. ``Path(filename).name`` is already stripped of
    # any directory component above, and the temp DIR is process-controlled — the user
    # cannot influence the parent directory. ALWAYS clean up (finally) even on error.
    detected = await asyncio.to_thread(
        detect_columns_from_bytes, filename, content, sheet.strip() or None
    )

    columns = detected.get("columns") or []
    payload: dict[str, Any] = {
        "filename": filename,
        "columns": [str(c) for c in columns],
    }
    row_sample = detected.get("row_sample")
    if row_sample is not None:
        payload["row_sample"] = row_sample
    # spec excel-multi-sheet-selection R-1/R-4: sheet inventory + the sheet the columns came from.
    # ``sheet_row_samples`` / ``sheet_column_meta`` (spec trial-sample-grounding R-1, TD-0191)
    # MUST travel with them: they are the per-sheet rows + real-date flags that
    # ``_intake_column_gate._entry_for_sheet`` promotes when the user later picks the sheet.
    # The projection must follow the selected sheet across reload/resume. Keep this tuple == the keys
    # ``_intake_sampling.detect_columns_from_bytes`` emits (``test_sample_columns_persists_
    # per_sheet_rows_for_a_later_sheet_pick`` pins it end-to-end).
    for key in ("sheets", "sheet_used", "sheet_columns", "sheet_row_samples",
                "sheet_column_meta"):
        if key in detected:
            payload[key] = detected[key]
    # Excel source formulas per column (xlsx only) — forwarded into the per-file payload so
    # ``merge_sample_columns`` lifts them to slot level (first-file-wins) and they persist
    # for GET /intake restore. Absent for CSV / non-formula sheets (additive field).
    column_formulas = detected.get("column_formulas")
    if column_formulas:
        payload["column_formulas"] = column_formulas

    # CHANGED: use slot_id if provided (stable per skill/op), fallback to input_name
    # (intake lane) or filename (legacy). The slot becomes the stable key so re-upload
    # doesn't accumulate orphan entries.
    key = (slot_id or input_name or "").strip() or filename
    source_name = (input_name or "").strip() or (
        key[len("intake:"):] if key.startswith("intake:") else ""
    )
    if not source_name:
        raise HTTPException(422, {"error": "MISSING_SOURCE_IDENTITY"})
    payload["source_name"] = source_name
    try:
        artifact = await asyncio.to_thread(
            put_source_sample, tenant_id, session_id, source_name,
            filename, content, file.content_type,
        )
    except SourceSampleStorageError as exc:
        raise HTTPException(exc.status_code, {"error": exc.code}) from exc
    artifact["sheet_used"] = payload.get("sheet_used")
    try:
        spec, obsolete = await asyncio.to_thread(
            persist_uploaded_sample, store, tenant_id, session_id,
            source_name=source_name, slot_id=key, file_entry=artifact,
            projection=payload, content_kind="table",
        )
    except BaseException:
        await asyncio.to_thread(
            delete_source_sample_objects, tenant_id, session_id, source_name, [artifact],
        )
        raise
    if obsolete:
        await asyncio.to_thread(
            delete_source_sample_objects, tenant_id, session_id, source_name, obsolete,
        )

    _record_audit(
        tenant_id, session_id, p, action="intake.sample_columns", phase="intake",
        after_state={"slot_id": key, "columns": len(payload["columns"])},
    )

    # TD-0004: return the merged slot so FE can skip the extra GET /intake round-trip.
    slot_data = (spec.get("sample_columns") or {}).get(key)
    return {
        "ok": True, "data": payload, "slot": slot_data,
        "source_samples": public_source_samples(spec),
        "source_sample_revision": spec["source_sample_revision"],
    }


# ── 4b. POST /{session_id}/intake/sample-columns/sheet — pick the sheet post-upload ──


@read_router.post("/{session_id}/intake/sample-columns/sheet")
async def choose_sample_sheet(
    session_id: str,
    slot_id: str = Form(...),
    sheet: str = Form(""),
    sheets: list[str] = Form(default=[]),
    filename: str = Form(""),
    p: Principal = Depends(current_principal),
) -> dict:
    """Pick which SHEET of an already-uploaded workbook the columns come from (spec
    excel-multi-sheet-selection R-2), WITHOUT re-uploading the file.

    The upload already stored every sheet's header, so the pick is resolved from the
    session: the slot gets that sheet's ``columns`` + ``sheet_used`` and the choice is
    mirrored onto ``intake.sources[i].sheets`` (the builder's source of truth). Lets the
    user choose right where the file was dropped instead of waiting for the draft-build to
    ask. An unknown slot / sheet is a 400 naming what exists — never a guessed sheet."""
    tenant_id, store, _sess = _require_intake_session(session_id, p)
    # ``sheets`` (repeated field) picks SEVERAL sheets of one workbook — each becomes its own
    # producer; the single ``sheet`` field is the original one-sheet form (back-compat).
    # The source-sample writer wraps ``apply_sheet_choice`` (the multi-sheet engine) so the
    # pick is bound AND the manifest revision bumps under one locked invalidation.
    picked = [s.strip() for s in (sheets or [sheet]) if s and s.strip()]
    new_spec = await asyncio.to_thread(
        choose_source_sample_sheet, store, tenant_id, session_id,
        slot_id=slot_id, sheets=picked, filename=filename.strip(),
    )
    _record_audit(
        tenant_id, session_id, p, action="intake.sheet_choice", phase="intake",
        after_state={"slot_id": slot_id, "sheets": picked},
    )
    slot = ((new_spec or {}).get("sample_columns") or {}).get(slot_id)
    return {
        "ok": True, "slot": slot,
        "data": {"sheet_used": picked[0], "sheets_used": picked},
        "source_samples": public_source_samples(new_spec),
        "source_sample_revision": new_spec.get("source_sample_revision", 0),
    }


# ── 5. POST /{session_id}/intake/infer-join — value-based join-key discovery ───


@read_router.post("/{session_id}/intake/infer-join")
async def infer_join(
    session_id: str,
    left: UploadFile | None = File(None),
    right: UploadFile | None = File(None),
    left_source: str = Form(""),
    right_source: str = Form(""),
    left_sheet: str = Form(""),
    right_sheet: str = Form(""),
    p: Principal = Depends(current_principal),
) -> dict:
    """Discover the JOIN KEY between two uploaded sample files by VALUE overlap — the #1
    real-BRD gap (validated on 7 customer đối-soát cases): the join-key column NAMES differ
    across sources (Số RSA↔OrderCode) and values often need a normalize (Excel-TEXT
    apostrophe → raw overlap 0) that the LLM cannot infer. Returns ranked
    ``candidates`` (left_col, right_col, normalize, overlap, score, …) the OpChainEditor
    pre-fills the join_key picker with — turning "user must figure it out" into "user
    confirms" — plus a ``pre_join_aggregate`` suggestion per side when the key repeats
    (group-by-sum is MANDATORY before a one-to-many join or amounts inflate). Deterministic,
    no LLM, no PII leaves the process. Behind the ``intake.structured`` flag (404 when OFF).
    Raw-file mode reads ONE sheet per workbook: ``left_sheet``/``right_sheet`` name it, and a
    workbook with several visible sheets and no name is a 400 ``SHEET_REQUIRED`` (TD-0195)."""
    tenant_id, store, sess = _require_intake_session(session_id, p)

    from services.runtime.ai._intake_join_inference import (
        infer_join_candidates,
        suggest_pre_join_aggregate,
    )

    if left_source or right_source:
        if left or right or left_sheet or right_sheet:
            raise HTTPException(422, {"error": "MIXED_SAMPLE_MODES"})
        try:
            frames = await asyncio.to_thread(
                load_join_source_frames, sess.get(_INTAKE_SPEC_KEY), tenant_id,
                session_id, left_source, right_source,
            )
        except SourceSampleResolutionError as exc:
            raise HTTPException(exc.status_code, {"error": exc.code, "source_name": exc.source_name}) from exc
    elif left and right:
        frames = []
        for up, sheet in ((left, left_sheet), (right, right_sheet)):
            content = await up.read(SAMPLE_MAX_FILE_SIZE + 1)
            if len(content) > SAMPLE_MAX_FILE_SIZE:
                raise HTTPException(413, {"error": "FILE_TOO_LARGE", "detail": "Tối đa 64MB"})
            raw_name, content = expand_zip_single(up.filename, content)
            filename = sanitize_sample_filename(raw_name)
            frames.append(await asyncio.to_thread(
                read_frame_from_bytes, filename, content, sheet=sheet.strip() or None,
            ))
    else:
        raise HTTPException(422, {"error": "MISSING_SOURCE_BINDING"})

    candidates = await asyncio.to_thread(infer_join_candidates, frames[0], frames[1])
    aggregate = None
    if candidates:
        top = candidates[0]
        aggregate = {
            "left": await asyncio.to_thread(suggest_pre_join_aggregate, frames[0], top["left_col"]),
            "right": await asyncio.to_thread(suggest_pre_join_aggregate, frames[1], top["right_col"]),
        }

    _record_audit(
        tenant_id, session_id, p, action="intake.infer_join", phase="intake",
        after_state={"candidates": len(candidates),
                     "top": (candidates[0]["left_col"] + "↔" + candidates[0]["right_col"]) if candidates else None},
    )
    return {"ok": True, "data": {"candidates": candidates, "pre_join_aggregate": aggregate}}


# ── 6. DELETE /{session_id}/intake/sample-columns — remove uploaded samples ────
# TD-0003: ``slot_id`` moved from path-param to query-param — a slot_id like
# ``intake:tên/nguồn`` contains ``/`` which Starlette's path matcher rejects even
# when percent-encoded (``%2F``), causing a spurious 404. Query params avoid this.


@read_router.delete("/{session_id}/intake/sample-columns")
async def delete_sample_file(
    session_id: str,
    slot_id: str = Query(..., description="The slot key to delete from"),
    filename: str = Query("", description="File to remove; omit to clear entire slot"),
    p: Principal = Depends(current_principal),
) -> dict:
    """Delete one file or an entire slot from sample_columns.

    - ``DELETE ...?slot_id=X&filename=Y.xlsx`` → remove Y.xlsx from slot X's files
    - ``DELETE ...?slot_id=X``                 → remove entire slot X (clear all)

    Returns ``{ok, slot}`` where ``slot`` is the remaining slot data after the delete
    (``null`` when the slot was removed entirely). This lets the FE update its state
    from the response without a second GET /intake round-trip (TD-0004).

    Idempotent — deleting a non-existent slot/file succeeds silently.
    Handles legacy slot shapes (dict with ``columns`` but no ``files[]``) (TD-0005)."""
    tenant_id, store, _sess = _require_intake_session(session_id, p)
    source_name = slot_id[len("intake:"):] if slot_id.startswith("intake:") else ""
    spec, obsolete, source_name = await asyncio.to_thread(
        remove_source_sample, store, tenant_id, session_id,
        slot_id=slot_id, filename=filename, source_name=source_name,
    )
    if obsolete:
        await asyncio.to_thread(
            delete_source_sample_objects, tenant_id, session_id, source_name, obsolete,
        )

    _record_audit(
        tenant_id, session_id, p, action="intake.delete_sample", phase="intake",
        after_state={"slot_id": slot_id, "filename": filename or "all"},
    )
    # TD-0004: return the remaining slot so FE skips the extra GET /intake.
    remaining_slot = (spec.get("sample_columns") or {}).get(slot_id)
    return {
        "ok": True, "slot": remaining_slot,
        "source_samples": public_source_samples(spec),
        "source_sample_revision": spec.get("source_sample_revision", 0),
    }
